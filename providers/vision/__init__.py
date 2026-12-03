"""Describe a single uploaded photo through the selected model adapter."""
from io import BytesIO
import json

from PIL import Image, ImageOps

from editor.brand_profiles import PHOTO_TAGS
from editor.plan import require, text
from providers.llm import ModelError


PHOTO_SCHEMA = {
    'title': 'photo_description',
    'type': 'object', 'additionalProperties': False, 'required': ['description', 'tags'],
    'properties': {'description': {'type': 'string'},
                   'tags': {'type': 'array', 'items': {'type': 'string', 'enum': list(PHOTO_TAGS)}}},
}


def validate_description(result):
    require(isinstance(result, dict) and result.keys() == PHOTO_SCHEMA['properties'].keys()
            and text(result['description'], 240), 'Expected a short factual photo description.')
    tags = result['tags']
    require(isinstance(tags, list) and all(tag in PHOTO_TAGS for tag in tags)
            and len(set(tags)) == len(tags), 'Expected distinct supported photo tags.')


def image_payload(path):
    """Normalize uploaded formats and strip metadata before sending a photo."""
    try:
        with Image.open(path) as original:
            require(original.width * original.height <= 40_000_000, 'Photo is too large.')
            image = ImageOps.exif_transpose(original).convert('RGB')
            image.thumbnail((1024, 1024))
            buffer = BytesIO()
            image.save(buffer, format='JPEG', quality=82)
            return buffer.getvalue()
    except (OSError, ValueError, Image.DecompressionBombError):
        raise ModelError('unreadable_photo') from None


def describe(state, workspace, adapter, asset, path):
    filename = asset.get('name') or path.name
    filename = ''.join(c for c in filename if ord(c) >= 32).strip()[:240] or path.name
    system = ('Describe directly visible content in one sentence. Do not identify people or infer '
              'business facts, relationships, or endorsements. Select only clearly applicable tags.')
    images = None if adapter.provider == 'mock' else [image_payload(path)]
    return state.generate(workspace, adapter, 'vision', system, json.dumps({'filename': filename}),
                          PHOTO_SCHEMA, validate_description, images)
