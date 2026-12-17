"""Server-only transport and limits for semantic model calls."""
import asyncio
import json
from dataclasses import dataclass, field
from time import monotonic

import httpx

from ..context.provider_settings import GROQ_URL, groq_demo_options


ENDPOINTS = {'groq': GROQ_URL, 'openai': 'https://api.openai.com/v1'}


class ModelError(ValueError):
    """Carries a stable public code, never a provider body or credential."""


@dataclass(frozen=True)
class SemanticModel:
    mode: str = 'LOCAL_BASELINE'
    provider: str = ''
    model: str = ''
    key: str = field(default='', repr=False)
    max_calls: int = 4
    input_bytes: int = 10000
    output_tokens: int = 700
    timeout: int = 10

    @classmethod
    def from_settings(cls, settings):
        mode = settings.get('HCI_SEMANTIC_MODE', 'local').strip().lower()
        if mode == 'local':
            return cls()
        if mode == 'mock':
            return cls(mode='LLM_MOCK')
        provider = settings.get('HCI_SEMANTIC_PROVIDER', '').strip().lower()
        model = settings.get('HCI_SEMANTIC_MODEL', '').strip()
        key = settings.get('HCI_SEMANTIC_API_KEY', '').strip()
        if mode != 'live' or provider not in ENDPOINTS or not model or not key:
            return cls(mode='LLM_CONFIG_MISSING')
        try:
            bounds = [(int(settings.get(f'HCI_SEMANTIC_{name}', default)), low, high)
                      for name, default, low, high in [('MAX_CALLS', 4, 1, 8),
                          ('INPUT_BYTES', 10000, 2500, 16000), ('OUTPUT_TOKENS', 700, 200, 1200),
                          ('TIMEOUT_SECONDS', 10, 1, 15)]]
        except ValueError:
            return cls(mode='LLM_CONFIG_MISSING')
        if any(not low <= value <= high for value, low, high in bounds) or not key.isascii() or any(
            char.isspace() for char in key
        ):
            return cls(mode='LLM_CONFIG_MISSING')
        return cls('LLM_LIVE', provider, model, key, *(value for value, _, _ in bounds))

    def request(self, instruction, payload, deadline, *, transport=None):
        prompt = json.dumps(payload, ensure_ascii=False, separators=(',', ':'))
        if len((instruction + prompt).encode('utf-8')) > self.input_bytes:
            raise ModelError('LLM_INPUT_LIMIT')
        timeout = min(self.timeout, deadline - monotonic())
        if timeout <= 0:
            raise ModelError('LLM_BUDGET_EXHAUSTED')
        body = {'model': self.model, 'messages': [{'role': 'system', 'content': instruction},
                    {'role': 'user', 'content': prompt}], 'response_format': {'type': 'json_object'},
                'max_completion_tokens': self.output_tokens}
        if self.provider == 'groq':
            effort = groq_demo_options(self.model).get('OPENAI_LLM_REASONING_EFFORT')
            if effort:
                body['reasoning_effort'] = effort

        async def send():
            async with asyncio.timeout(timeout), httpx.AsyncClient(
                timeout=timeout, follow_redirects=False, trust_env=False, transport=transport
            ) as client:
                async with client.stream('POST', ENDPOINTS[self.provider] + '/chat/completions',
                        json=body, headers={'Authorization': 'Bearer ' + self.key}) as response:
                    if response.status_code != 200:
                        raise ModelError({401: 'LLM_ACCESS_DENIED', 403: 'LLM_ACCESS_DENIED',
                                          429: 'LLM_RATE_LIMITED'}.get(response.status_code, 'LLM_PROVIDER_ERROR'))
                    raw = bytearray()
                    async for part in response.aiter_bytes():
                        if len(raw) + len(part) > 32000:
                            raise ModelError('LLM_OUTPUT_LIMIT')
                        raw.extend(part)
                    return bytes(raw)

        # The comparison runs in FastAPI's synchronous worker thread.
        try:
            raw = asyncio.run(send())
        except (TimeoutError, httpx.TimeoutException):
            raise ModelError('LLM_TIMEOUT') from None
        except httpx.RequestError:
            raise ModelError('LLM_PROVIDER_ERROR') from None
        try:
            choice = json.loads(raw)['choices'][0]
            if choice['finish_reason'] == 'length':
                raise ModelError('LLM_OUTPUT_LIMIT')
            if choice['finish_reason'] == 'stop' and isinstance(choice['message']['content'], str):
                return choice['message']['content']
        except ModelError:
            raise
        except (ValueError, KeyError, IndexError, TypeError):
            pass
        raise ModelError('LLM_INVALID_RESPONSE')
