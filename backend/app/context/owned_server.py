"""Disposable Docker instance for one Context demo, never a shared-corpus client.

Reuses the existing upstream image, HTTP adapter and targeted-ID cleanup. No
model credentials are printed, persisted in reports or passed as CLI arguments.
"""
from pathlib import Path
import os
import re
import secrets
import subprocess
import time

from ..config import LightRAGConfig
from .lightrag_client import LightRAGClient, RetrievalError
from .provider_settings import groq_demo_options, provider_environment

IMAGE = 'pocs-lightrag:28ff1b05'
LABEL = 'pocs.context.session'


def read_provider_env(path=None):
    values = dict(os.environ)
    if path is not None:
        for line in Path(path).read_text(encoding='utf-8-sig').splitlines():
            line=line.strip()
            if not line or line.startswith('#'):
                continue
            if '=' not in line:
                raise ValueError('Expected KEY=VALUE provider configuration')
            key,value=line.split('=',1)
            if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',key):
                raise ValueError('Invalid environment key')
            if len(value)>=2 and value[0]==value[-1] and value[0] in {'"',"'"}:
                value=value[1:-1]
            values[key]=value
    return values


# Per-comparison index bounds: (default, lowest, highest). A larger S needs more
# blocks; raising them costs more provider calls, so they stay explicit settings.
INDEX_LIMITS = {'POCS_CONTEXT_MAX_CHUNKS': ((12, 30), 1, 400),
                'POCS_CONTEXT_MAX_CHUNK_CHARS': ((2500, 5000), 500, 12000)}


def index_limits(settings, mixed):
    """Chunk count and size for one comparison; an invalid value is a configuration error."""
    values = []
    for name, (defaults, low, high) in INDEX_LIMITS.items():
        raw = str(settings.get(name, '')).strip()
        if not raw:
            values.append(defaults[0] if mixed else defaults[1])
            continue
        if not raw.isascii() or not raw.isdecimal() or not low <= int(raw) <= high:
            raise RetrievalError('REAL_SERVICE_CONFIGURATION_REQUIRED')
        values.append(int(raw))
    return tuple(values)


def index_concurrency(settings, provider):
    """LLM calls LightRAG may run at once while indexing one comparison.

    Embedding calls stay serial: they are short, and Jina refuses a third concurrent
    request, which fails the whole index.
    Groq and Gemini profiles stay serial: their free tiers allow few calls a minute.
    """
    raw = str(settings.get('POCS_CONTEXT_CONCURRENCY', '')).strip()
    if not raw:
        return 1 if provider in ('groq-jina', 'gemini') else 4
    if not raw.isascii() or not raw.isdecimal() or not 1 <= int(raw) <= 16:
        raise RetrievalError('REAL_SERVICE_CONFIGURATION_REQUIRED')
    return int(raw)


def docker(args, timeout=60):
    try:
        result=subprocess.run(['docker',*args],capture_output=True,timeout=timeout,
                              creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    except (OSError,subprocess.TimeoutExpired):
        raise RetrievalError('DOCKER_UNAVAILABLE') from None
    if result.returncode:
        # Docker error bodies may include environment or provider configuration.
        raise RetrievalError('DOCKER_COMMAND_FAILED')
    return result.stdout.decode('utf-8',errors='replace').strip()


class OwnedLightRAG:
    def __init__(self, directory, session_id, settings, *, budget=600, groq_relay=None):
        if not re.fullmatch('[0-9a-f]{32}',session_id):
            raise ValueError('Use a fresh UUID session')
        if not 30 <= budget <= 1800:
            raise ValueError('Session budget must be 30..1800 seconds')
        self.session_id=session_id
        self.comparison_id=session_id
        self.directory=Path(directory).resolve()/session_id
        # A new instance must never attach to an existing directory/ledger.
        self.directory.mkdir(parents=True,exist_ok=False)
        self.settings=settings
        self.deadline=time.monotonic()+budget
        self.name='pocs-context-'+session_id
        self.started=False
        self.launch_attempted=False
        self.client=None
        self.image_id=None
        self.groq_relay = groq_relay
        self.relay_token = None

    def start(self):
        settings=self.settings
        provider = settings.get('LEGAL_AI_PROVIDER', 'gemini')
        provider_env = provider_environment(settings)
        mixed = provider == 'groq-jina'
        # Checked before docker run, so a bad bound never leaves a container behind.
        max_chunks, max_chunk_chars = index_limits(settings, mixed)
        parallel = str(index_concurrency(settings, provider))
        server_key=secrets.token_urlsafe(32)
        workspace='context_'+self.session_id
        self.image_id=docker(['image','inspect',IMAGE,'--format','{{.Id}}'])
        env={'HOST':'0.0.0.0','PORT':'9621','WORKSPACE':workspace,
             'LIGHTRAG_API_KEY':server_key, **provider_env,
             'WORKING_DIR':'/app/data/rag_storage','INPUT_DIR':'/app/data/inputs',
             'PROMPT_DIR':'/app/data/prompts','LOG_DIR':'/app/data/logs',
             'SUMMARY_LANGUAGE':'Vietnamese','MAX_ASYNC_LLM':parallel,'EXTRACT_MAX_ASYNC_LLM':parallel,
             'KEYWORD_MAX_ASYNC_LLM':'1','EMBEDDING_FUNC_MAX_ASYNC':'1','MAX_PARALLEL_INSERT':parallel,
             'CHUNK_SIZE':'3000','CHUNK_OVERLAP_SIZE':'0','LOG_LEVEL':'WARNING',
             'LLM_TIMEOUT':'180','EMBEDDING_TIMEOUT':'180',
             'LIGHTRAG_KV_STORAGE':'JsonKVStorage','LIGHTRAG_DOC_STATUS_STORAGE':'JsonDocStatusStorage',
             'LIGHTRAG_GRAPH_STORAGE':'NetworkXStorage','LIGHTRAG_VECTOR_STORAGE':'NanoVectorDBStorage'}
        if mixed:
            env.update(groq_demo_options(env['LLM_MODEL']))
        if mixed and self.groq_relay is not None:
            self.relay_token = secrets.token_urlsafe(32)
            self.groq_relay.register(self.relay_token, lambda: self.client.deadline if self.client else self.deadline,
                                     self.session_id)
            env.update(LLM_BINDING_HOST=self.groq_relay.docker_url, LLM_BINDING_API_KEY=self.relay_token)
        if any('\n' in str(v) or '\r' in str(v) for v in env.values()):
            raise ValueError('Multiline environment value rejected')
        self.profile = {
            'provider': provider, 'model': env['LLM_MODEL'],
            'embedding_provider': env['EMBEDDING_BINDING'],
            'embedding_model': env['EMBEDDING_MODEL'],
            'embedding_dim': int(env['EMBEDDING_DIM']),
        }
        env_file=self.directory/'.env'
        storage=self.directory/'data'
        storage.mkdir()
        with os.fdopen(os.open(env_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w', encoding='utf-8') as stream:
            stream.write('\n'.join(f'{k}={v}' for k,v in env.items())+'\n')
        try:
            self.launch_attempted=True
            docker(['run','--detach','--name',self.name,'--label',LABEL+'='+self.session_id,
                    '--publish','127.0.0.1::9621','--env-file',str(env_file),
                    '--mount',f'type=bind,source={storage},target=/app/data',self.image_id])
            self.started=True
        finally:
            # Only this generated credential file is removed; caller files stay intact.
            env_file.unlink(missing_ok=True)
        address=docker(['port',self.name,'9621/tcp'])
        if not re.fullmatch(r'127\.0\.0\.1:\d+',address):
            raise RetrievalError('SERVER_PORT_UNVERIFIED')
        config=LightRAGConfig('http://'+address,workspace,api_key=server_key,
                              timeout=180, top_k=8, max_tokens=3000 if mixed else 6000,
                              max_chunks=max_chunks, max_chunk_chars=max_chunk_chars,
                              mode=settings.get('POCS_LIGHTRAG_MODE', 'naive' if mixed else 'mix'))
        self.client=LightRAGClient(config,self.comparison_id,self.directory/'leases',deadline=self.deadline)
        startup=min(self.deadline,time.monotonic()+90)
        while time.monotonic()<startup:
            try:
                self.client.verify_server()
                return self.client
            except RetrievalError as exc:
                if exc.code not in {'RETRIEVAL_UNAVAILABLE','RETRIEVAL_HTTP_ERROR','RETRIEVAL_TIMEOUT'}:
                    raise
            time.sleep(1)
        raise RetrievalError('LIGHTRAG_STARTUP_TIMEOUT')

    def finish(self):
        issues=[]
        if self.client:
            try:
                code=self.client.cleanup(budget=30)
                if code: issues.append(code)
            except Exception:
                # Still stop our owned server when an unexpected protocol/storage
                # error occurs. Never log exception bodies containing credentials.
                issues.append('CLEANUP_PENDING')
            finally:
                try:
                    self.client.close()
                except Exception:
                    if 'CLEANUP_PENDING' not in issues:
                        issues.append('CLEANUP_PENDING')
        if self.relay_token is not None:
            self.groq_relay.unregister(self.relay_token)
            self.relay_token = None
        if self.started or self.launch_attempted:
            try:
                if not self.started:
                    # docker run may have created the container before losing ACK.
                    names=docker(['ps','--all','--filter','name=^/'+self.name+'$', '--format','{{.Names}}'])
                    if not names:
                        self.launch_attempted=False
                        return issues
                    if names != self.name:
                        raise RetrievalError('CLEANUP_SCOPE_MISMATCH')
                owner=docker(['inspect',self.name,'--format','{{index .Config.Labels "'+LABEL+'"}}'])
                if owner!=self.session_id:
                    raise RetrievalError('CLEANUP_SCOPE_MISMATCH')
                docker(['stop','--time','10',self.name],timeout=30)
                docker(['rm',self.name],timeout=30)
                self.started=False
                self.launch_attempted=False
            except RetrievalError as exc:
                issues.append(exc.code)
        return issues
