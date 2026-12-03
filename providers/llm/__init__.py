"""JSON-producing text and vision adapters."""
import json
import os
import re
from dataclasses import dataclass
from typing import Protocol

from .http import OpenAI, Anthropic, Gemini
from .types import ModelError, Usage


class Adapter(Protocol):
    provider: str
    model: str

    def generate_json(self, system, user, schema, images=None, *, usage: Usage | None = None) -> dict:
        """Return a JSON object and populate the optional usage receipt."""


class Mock:
    provider = 'mock'
    model = 'deterministic'

    def generate_json(self, system, user, schema, images=None, *, usage=None):
        if usage is not None:
            usage.input_tokens = usage.output_tokens = 0
        request = json.loads(user)
        if schema['title'] == 'photo_description':
            return {'description': request['filename'], 'tags': []}
        return request['default_plan']


ADAPTERS = {
    'openai': (OpenAI, 'OPENAI_API_KEY'),
    'anthropic': (Anthropic, 'ANTHROPIC_API_KEY'),
    'gemini': (Gemini, 'GEMINI_API_KEY'),
}


@dataclass(frozen=True)
class Selection:
    provider: str
    model: str

    @classmethod
    def from_env(cls, role):
        provider = os.getenv(f'AUTOPILOT_{role}_PROVIDER', 'mock').strip().lower()
        if provider == 'mock':
            return cls('mock', Mock.model)
        model = os.getenv(f'AUTOPILOT_{role}_MODEL', '').strip()
        return cls(provider, model)

    def adapter(self):
        if self.provider == 'mock':
            return Mock()
        if self.provider not in ADAPTERS:
            raise ModelError('unsupported_provider')
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,149}', self.model):
            raise ModelError('invalid_model_setting')
        adapter, key_var = ADAPTERS[self.provider]
        secret = os.getenv(key_var, '').strip()
        if not secret:
            raise ModelError('missing_api_key')
        return adapter(self.model, secret)
