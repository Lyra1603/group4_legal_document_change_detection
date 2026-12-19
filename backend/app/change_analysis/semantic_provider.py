"""Server-only transport and limits for semantic model calls."""
import asyncio
import json
from dataclasses import dataclass, field
from time import monotonic, sleep

import httpx

from ..context.provider_settings import GROQ_URL, groq_demo_options, provider_url


ENDPOINTS = {'groq': GROQ_URL, 'openai': 'https://api.openai.com/v1'}
# 'custom' is any OpenAI-compatible chat API; its address comes from POCS_SEMANTIC_BASE_URL.
CUSTOM_PROVIDER = 'custom'


# A provider that reports itself unavailable is worth one more try inside the same
# deadline; Gemini answers 503 while a model is overloaded and then serves the retry.
TRANSIENT_STATUS = frozenset({500, 502, 503, 504})
RETRY_PAUSE = 0.4


class _Unavailable(Exception):
    """The provider answered a transient status; not a public code."""


class ModelError(ValueError):
    """Carries a stable public code and safe diagnostic, never provider content."""

    def __init__(self, code, detail=''):
        super().__init__(code)
        self.detail = detail


@dataclass(frozen=True)
class SemanticModel:
    mode: str = 'LOCAL_BASELINE'
    provider: str = ''
    model: str = ''
    key: str = field(default='', repr=False)
    max_calls: int = 100
    input_bytes: int = 16000
    output_tokens: int = 1200
    timeout: int = 60
    base_url: str = ''
    workers: int = 3
    max_retries: int = 6

    @classmethod
    def from_settings(cls, settings):
        mode = settings.get('POCS_SEMANTIC_MODE', 'local').strip().lower()
        if mode == 'local':
            return cls()
        if mode == 'mock':
            return cls(mode='LLM_MOCK')
        provider = settings.get('POCS_SEMANTIC_PROVIDER', '').strip().lower()
        model = settings.get('POCS_SEMANTIC_MODEL', '').strip()
        key = settings.get('POCS_SEMANTIC_API_KEY', '').strip()
        base_url = (provider_url(settings.get('POCS_SEMANTIC_BASE_URL')) if provider == CUSTOM_PROVIDER
                    else ENDPOINTS.get(provider, ''))
        if mode != 'live' or not base_url or not model or not key:
            return cls(mode='LLM_CONFIG_MISSING')
        try:
            bounds = [(int(settings.get(f'POCS_SEMANTIC_{name}', default)), low, high)
                      for name, default, low, high in [('MAX_CALLS', 100, 1, 200),
                          ('INPUT_BYTES', 16000, 2500, 16000), ('OUTPUT_TOKENS', 1200, 200, 1200),
                          ('TIMEOUT_SECONDS', 60, 1, 60), ('WORKERS', 3, 1, 8), ('MAX_RETRIES', 6, 0, 30)]]
        except ValueError:
            return cls(mode='LLM_CONFIG_MISSING')
        if any(not low <= value <= high for value, low, high in bounds) or not key.isascii() or any(
            char.isspace() for char in key
        ):
            return cls(mode='LLM_CONFIG_MISSING')
        max_calls, input_bytes, output_tokens, timeout, workers, max_retries = (value for value, _, _ in bounds)
        return cls('LLM_LIVE', provider, model, key, max_calls, input_bytes, output_tokens,
                   timeout, base_url=base_url, workers=workers, max_retries=max_retries)

    def request(self, instruction, payload, deadline, *, transport=None, retry_transient=True):
        prompt = json.dumps(payload, ensure_ascii=False, separators=(',', ':'))
        if len((instruction + prompt).encode('utf-8')) > self.input_bytes:
            raise ModelError('LLM_INPUT_LIMIT', 'PROMPT_BYTES_LIMIT')
        body = {'model': self.model, 'messages': [{'role': 'system', 'content': instruction},
                    {'role': 'user', 'content': prompt}], 'response_format': {'type': 'json_object'},
                'max_completion_tokens': self.output_tokens}
        if self.provider == 'groq':
            effort = groq_demo_options(self.model).get('OPENAI_LLM_REASONING_EFFORT')
            if effort:
                body['reasoning_effort'] = effort

        async def send(timeout):
            async with asyncio.timeout(timeout), httpx.AsyncClient(
                timeout=timeout, follow_redirects=False, trust_env=False, transport=transport
            ) as client:
                async with client.stream('POST', (self.base_url or ENDPOINTS[self.provider]) + '/chat/completions',
                        json=body, headers={'Authorization': 'Bearer ' + self.key}) as response:
                    if response.status_code in TRANSIENT_STATUS:
                        raise _Unavailable
                    if response.status_code != 200:
                        raise ModelError({401: 'LLM_ACCESS_DENIED', 403: 'LLM_ACCESS_DENIED',
                                          429: 'LLM_RATE_LIMITED'}.get(response.status_code, 'LLM_PROVIDER_ERROR'),
                                         f'HTTP_{response.status_code}')
                    raw = bytearray()
                    async for part in response.aiter_bytes():
                        if len(raw) + len(part) > 32000:
                            raise ModelError('LLM_OUTPUT_LIMIT', 'RESPONSE_BYTES_LIMIT')
                        raw.extend(part)
                    return bytes(raw)

        # The comparison runs in FastAPI's synchronous worker thread.
        for attempt in range(1, 3 if retry_transient else 2):
            timeout = min(self.timeout, deadline - monotonic())
            if timeout <= 0:
                raise ModelError('LLM_BUDGET_EXHAUSTED')
            try:
                raw = asyncio.run(send(timeout))
                break
            except _Unavailable:
                if not retry_transient or attempt == 2 or deadline - monotonic() <= RETRY_PAUSE:
                    raise ModelError('LLM_PROVIDER_ERROR', 'TRANSIENT_HTTP') from None
                sleep(RETRY_PAUSE)
            except httpx.ConnectTimeout:
                raise ModelError('LLM_TIMEOUT', 'CONNECT_TIMEOUT') from None
            except httpx.ReadTimeout:
                raise ModelError('LLM_TIMEOUT', 'READ_TIMEOUT') from None
            except (TimeoutError, httpx.TimeoutException):
                raise ModelError('LLM_TIMEOUT', 'REQUEST_DEADLINE') from None
            except httpx.RequestError:
                raise ModelError('LLM_PROVIDER_ERROR', 'NETWORK_ERROR') from None
        try:
            parsed = json.loads(raw)
        except (ValueError, TypeError):
            raise ModelError('LLM_INVALID_RESPONSE', 'ENVELOPE_JSON') from None
        try:
            choice = parsed['choices'][0]
            finish = choice['finish_reason']
            if finish == 'length':
                raise ModelError('LLM_OUTPUT_LIMIT', 'FINISH_LENGTH')
            if finish != 'stop':
                raise ModelError('LLM_INVALID_RESPONSE', 'FINISH_NOT_STOP')
            content = choice['message']['content']
            if isinstance(content, str) and content.strip():
                return content
            raise ModelError('LLM_INVALID_RESPONSE', 'CONTENT_NOT_TEXT')
        except (KeyError, IndexError, TypeError):
            raise ModelError('LLM_INVALID_RESPONSE', 'ENVELOPE_SCHEMA') from None
