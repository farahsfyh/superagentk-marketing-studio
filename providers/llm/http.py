"""Vendor HTTP contracts. Provider payloads and errors stay out of local logs."""
import base64
import json
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .types import ModelError, Usage

MAX_OUTPUT_TOKENS = 8192


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def post_json(url, headers, body):
    request = Request(url, json.dumps(body).encode('utf-8'),
                      {**headers, 'Content-Type': 'application/json'}, method='POST')
    try:
        with build_opener(NoRedirect()).open(request, timeout=45) as response:
            result = json.loads(response.read(2_000_001))
    except HTTPError as error:
        error.close()
        raise ModelError(f'http_{error.code}') from None
    except (URLError, OSError):
        raise ModelError('transport_error') from None
    except (ValueError, UnicodeError):
        raise ModelError('invalid_response') from None
    if not isinstance(result, dict):
        raise ModelError('invalid_response')
    return result


def encoded(image):
    return base64.b64encode(image).decode('ascii')


def blocks_text(blocks):
    return ''.join(block['text'] for block in blocks if 'text' in block)


class HTTPAdapter:
    def __init__(self, model, secret):
        self.model = model
        self._secret = secret

    def generate_json(self, system, user, schema, images=None, *, usage=None):
        usage = usage if usage is not None else Usage()
        schema = {key: value for key, value in schema.items() if key != 'title'}
        try:
            raw = self.request(system, user, schema, images or (), usage)
            result = json.loads(raw)
        except (ValueError, TypeError, KeyError, IndexError, AttributeError):
            raise ModelError('invalid_json_or_incomplete_output') from None
        if not isinstance(result, dict):
            raise ModelError('invalid_json_or_incomplete_output')
        return result


class OpenAI(HTTPAdapter):
    provider = 'openai'

    def request(self, system, user, schema, images, usage):
        content = [{'type': 'text', 'text': user}, *[
            {'type': 'image_url', 'image_url': {'url': 'data:image/jpeg;base64,' + encoded(image)}}
            for image in images
        ]]
        response = post_json('https://api.openai.com/v1/chat/completions',
                             {'Authorization': 'Bearer ' + self._secret}, {
            'model': self.model, 'max_completion_tokens': MAX_OUTPUT_TOKENS,
            'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': content}],
            'response_format': {'type': 'json_schema', 'json_schema': {
                'name': 'autopilot_result', 'strict': True, 'schema': schema,
            }},
        })
        stats = response.get('usage', {})
        usage.set_counts(stats.get('prompt_tokens'), stats.get('completion_tokens'))
        choice = response['choices'][0]
        if choice['finish_reason'] != 'stop' or choice['message'].get('refusal'):
            raise ModelError('invalid_json_or_incomplete_output')
        return choice['message']['content']


class Anthropic(HTTPAdapter):
    provider = 'anthropic'

    def request(self, system, user, schema, images, usage):
        content = [{'type': 'text', 'text': user}, *[
            {'type': 'image', 'source': {'type': 'base64', 'media_type': 'image/jpeg', 'data': encoded(image)}}
            for image in images
        ]]
        response = post_json('https://api.anthropic.com/v1/messages',
                             {'x-api-key': self._secret, 'anthropic-version': '2023-06-01'}, {
            'model': self.model, 'max_tokens': MAX_OUTPUT_TOKENS, 'system': system,
            'messages': [{'role': 'user', 'content': content}],
            'output_config': {'format': {'type': 'json_schema', 'schema': schema}},
        })
        stats = response.get('usage', {})
        usage.set_counts(sum(stats.get(key, 0) for key in (
            'input_tokens', 'cache_read_input_tokens', 'cache_creation_input_tokens',
        )) if 'input_tokens' in stats else None, stats.get('output_tokens'))
        if response['stop_reason'] != 'end_turn':
            raise ModelError('invalid_json_or_incomplete_output')
        return blocks_text(block for block in response['content'] if block['type'] == 'text')


class Gemini(HTTPAdapter):
    provider = 'gemini'

    def request(self, system, user, schema, images, usage):
        parts = [{'text': user}, *[
            {'inlineData': {'mimeType': 'image/jpeg', 'data': encoded(image)}} for image in images
        ]]
        model = quote(self.model, safe='')
        response = post_json(f'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent',
                             {'x-goog-api-key': self._secret}, {
            'systemInstruction': {'parts': [{'text': system}]},
            'contents': [{'role': 'user', 'parts': parts}],
            'generationConfig': {'responseMimeType': 'application/json', 'responseJsonSchema': schema,
                                 'maxOutputTokens': MAX_OUTPUT_TOKENS},
        })
        stats = response.get('usageMetadata', {})
        output = stats.get('candidatesTokenCount')
        usage.set_counts(stats.get('promptTokenCount'),
                         output + stats.get('thoughtsTokenCount', 0) if type(output) is int else None)
        candidate = response['candidates'][0]
        if candidate['finishReason'] != 'STOP':
            raise ModelError('invalid_json_or_incomplete_output')
        return blocks_text(part for part in candidate['content']['parts'] if not part.get('thought'))
