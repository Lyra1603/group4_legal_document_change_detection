"""A custom (OpenAI-compatible) provider is configured from the env file alone."""
import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
import unittest
from unittest.mock import patch

import httpx

from backend.app.change_analysis.semantic_provider import SemanticModel
from backend.app.context.lightrag_client import RetrievalError
from backend.app.context.owned_server import OwnedLightRAG, index_concurrency, index_limits
from backend.app.context.provider_settings import JINA_URL, check_custom, provider_environment
from backend.app.context.shared_service import pack_context_blocks


CUSTOM = {
    'LEGAL_AI_PROVIDER': 'custom',
    'AI_LLM_BASE_URL': 'https://llm.example.test/v1/',
    'AI_LLM_MODEL': 'chat-model',
    'AI_LLM_API_KEY': 'llm-test-key',
    'AI_EMBEDDING_MODEL': 'embed-model',
    'AI_EMBEDDING_DIM': '4',
    'OPENAI_API_KEY': 'unrelated-key',
}


class CustomLightRAGProfileTests(unittest.TestCase):
    def test_custom_profile_uses_configured_addresses_and_keys(self):
        env = provider_environment(CUSTOM)
        self.assertEqual(env['LLM_BINDING'], 'openai')
        self.assertEqual(env['LLM_BINDING_HOST'], 'https://llm.example.test/v1')
        self.assertEqual(env['LLM_BINDING_API_KEY'], 'llm-test-key')
        # Same vendor by default: embedding reuses the chat address and key.
        self.assertEqual(env['EMBEDDING_BINDING'], 'openai')
        self.assertEqual(env['EMBEDDING_BINDING_HOST'], 'https://llm.example.test/v1')
        self.assertEqual(env['EMBEDDING_BINDING_API_KEY'], 'llm-test-key')
        self.assertNotIn('unrelated-key', env.values())

    def test_separate_embedding_vendor(self):
        env = provider_environment({**CUSTOM, 'AI_EMBEDDING_BINDING': 'jina',
                                    'AI_EMBEDDING_API_KEY': 'jina-test-key'})
        self.assertEqual(env['EMBEDDING_BINDING'], 'jina')
        self.assertEqual(env['EMBEDDING_BINDING_HOST'], JINA_URL)
        self.assertEqual(env['EMBEDDING_BINDING_API_KEY'], 'jina-test-key')
        self.assertEqual(env['LLM_BINDING_API_KEY'], 'llm-test-key')

    def test_unsafe_or_missing_values_are_configuration_errors(self):
        for change in [{'AI_LLM_BASE_URL': 'http://llm.example.test/v1'},
                       {'AI_LLM_BASE_URL': 'https://user:pass@llm.example.test/v1'},
                       {'AI_LLM_BASE_URL': 'https://llm.example.test/v1?key=x'},
                       {'AI_LLM_BASE_URL': ''}, {'AI_LLM_MODEL': ''}, {'AI_LLM_API_KEY': ''},
                       {'AI_EMBEDDING_DIM': 'abc'}, {'AI_EMBEDDING_BINDING': 'ollama'},
                       {'AI_EMBEDDING_BASE_URL': 'ftp://embed.example.test'}]:
            with self.subTest(change=change), self.assertRaisesRegex(
                    RetrievalError, 'REAL_SERVICE_CONFIGURATION_REQUIRED'):
                provider_environment({**CUSTOM, **change})

    def test_container_gets_custom_bindings_and_configured_limits(self):
        settings = {**CUSTOM, 'POCS_CONTEXT_MAX_CHUNKS': '120', 'POCS_CONTEXT_MAX_CHUNK_CHARS': '6000'}

        def fake_docker(args, **_):
            if args[0] == 'run':
                path = Path(args[args.index('--env-file') + 1])
                config = dict(line.split('=', 1) for line in path.read_text().splitlines())
                self.assertEqual(config['LLM_BINDING_HOST'], 'https://llm.example.test/v1')
                self.assertEqual(config['LLM_BINDING_API_KEY'], 'llm-test-key')
                self.assertNotIn('unrelated-key', config.values())
                for name in ('MAX_ASYNC_LLM', 'EXTRACT_MAX_ASYNC_LLM', 'MAX_PARALLEL_INSERT'):
                    self.assertEqual(config[name], '4')
                self.assertEqual(config['EMBEDDING_FUNC_MAX_ASYNC'], '1')
            return '127.0.0.1:29999' if args[0] == 'port' else 'sha256:fake-image'

        with (TemporaryDirectory() as temp,
              patch('backend.app.context.owned_server.docker', side_effect=fake_docker),
              patch('backend.app.context.owned_server.LightRAGClient.verify_server')):
            server = OwnedLightRAG(temp, 'b' * 32, settings)
            client = server.start()
            try:
                self.assertEqual((client.config.max_chunks, client.config.max_chunk_chars), (120, 6000))
                self.assertEqual(server.profile['provider'], 'custom')
                self.assertEqual(server.profile['embedding_provider'], 'openai')
                self.assertNotIn('llm-test-key', json.dumps(server.profile))
            finally:
                client.close()

    def test_bad_limit_fails_before_any_container_starts(self):
        calls = []
        with (TemporaryDirectory() as temp,
              patch('backend.app.context.owned_server.docker', side_effect=lambda args, **_: calls.append(args))):
            server = OwnedLightRAG(temp, 'c' * 32, {**CUSTOM, 'POCS_CONTEXT_MAX_CHUNKS': '5000'})
            with self.assertRaisesRegex(RetrievalError, 'REAL_SERVICE_CONFIGURATION_REQUIRED'):
                server.start()
        self.assertEqual(calls, [])

    def test_limits_keep_existing_defaults(self):
        self.assertEqual(index_limits({}, False), (30, 5000))
        self.assertEqual(index_limits({}, True), (12, 2500))
        for value in ('0', '-1', 'x', '401'):
            with self.subTest(value=value), self.assertRaises(RetrievalError):
                index_limits({'POCS_CONTEXT_MAX_CHUNKS': value}, False)

    def test_indexing_runs_in_parallel_except_on_rate_limited_profiles(self):
        self.assertEqual([index_concurrency({}, p) for p in ('custom', 'openai', 'gemini', 'groq-jina')],
                         [4, 4, 1, 1])
        self.assertEqual(index_concurrency({'POCS_CONTEXT_CONCURRENCY': '2'}, 'groq-jina'), 2)
        for value in ('0', '-1', 'x', '17'):
            with self.subTest(value=value), self.assertRaises(RetrievalError):
                index_concurrency({'POCS_CONTEXT_CONCURRENCY': value}, 'custom')

    def test_packing_is_opt_in_outside_groq_jina(self):
        self.assertTrue(pack_context_blocks({'LEGAL_AI_PROVIDER': 'groq-jina'}))
        self.assertFalse(pack_context_blocks(CUSTOM))
        self.assertTrue(pack_context_blocks({**CUSTOM, 'POCS_CONTEXT_PACK_BLOCKS': 'true'}))

    def test_probe_reports_status_without_provider_bodies(self):
        def respond(request):
            self.assertEqual(request.url.host, 'llm.example.test')
            self.assertEqual(request.headers['authorization'], 'Bearer llm-test-key')
            if request.url.path.endswith('/chat/completions'):
                return httpx.Response(200, json={'choices': [{'message': {'content': '{"ok":true}'}}]})
            self.assertTrue(request.url.path.endswith('/embeddings'))
            return httpx.Response(200, json={'data': [{'embedding': [0.1, 0.2, 0.3, 0.4]}]})

        result = check_custom(CUSTOM, transport=httpx.MockTransport(respond))
        self.assertEqual(result['llm']['status'], 'OK')
        self.assertEqual(result['embedding'], {'status': 'OK', 'http_status': 200, 'dimensions': 4})
        wrong = check_custom(CUSTOM, transport=httpx.MockTransport(
            lambda request: httpx.Response(401, text='secret provider body')))
        self.assertEqual(wrong['llm']['status'], 'KEY_REJECTED')
        self.assertNotIn('secret', json.dumps(wrong))


class CustomSemanticProviderTests(unittest.TestCase):
    LIVE = {'POCS_SEMANTIC_MODE': 'live', 'POCS_SEMANTIC_PROVIDER': 'custom',
            'POCS_SEMANTIC_BASE_URL': 'https://chat.example.test/v1', 'POCS_SEMANTIC_MODEL': 'm',
            'POCS_SEMANTIC_API_KEY': 'semantic-test-key'}

    def test_custom_semantic_provider_calls_configured_address(self):
        model = SemanticModel.from_settings(self.LIVE)
        self.assertEqual(model.mode, 'LLM_LIVE')
        seen = []

        def respond(request):
            seen.append(str(request.url))
            return httpx.Response(200, json={'choices': [{'finish_reason': 'stop',
                                                          'message': {'content': '{"kind":"REVIEW"}'}}]})

        answer = model.request('x', {'a': 1}, monotonic() + 5, transport=httpx.MockTransport(respond))
        self.assertEqual(answer, '{"kind":"REVIEW"}')
        self.assertEqual(seen, ['https://chat.example.test/v1/chat/completions'])

    def test_custom_semantic_provider_needs_https_address(self):
        for base in ('', 'http://chat.example.test/v1', 'not a url'):
            with self.subTest(base=base):
                model = SemanticModel.from_settings({**self.LIVE, 'POCS_SEMANTIC_BASE_URL': base})
                self.assertEqual(model.mode, 'LLM_CONFIG_MISSING')

    def test_known_providers_ignore_base_url(self):
        model = SemanticModel.from_settings({**self.LIVE, 'POCS_SEMANTIC_PROVIDER': 'openai',
                                             'POCS_SEMANTIC_BASE_URL': 'https://elsewhere.example.test'})
        self.assertEqual(model.base_url, 'https://api.openai.com/v1')


if __name__ == '__main__':
    unittest.main()
