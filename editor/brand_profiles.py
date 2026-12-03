"""Persistent workspace profiles and their generation-facing context."""
import re

from .branding import validate_brand
from .plan import require
from .timeline import PALETTES, fonts

LANGUAGES = ('ms', 'en', 'zh')
TONES = ('friendly', 'professional', 'playful', 'premium', 'bold')
PHOTO_TAGS = ('product', 'team', 'event', 'location', 'customer')
CONTACT_FIELDS = ('website', 'whatsapp', 'phone', 'email', 'address')
COLOUR_FIELDS = ('background', 'text', 'accent')
PROFILE_VERSION = 1

EXAMPLE = {
    'business_name': 'AITraining2U',
    'one_line_description': 'Malaysian AI training company',
    'languages': ['ms', 'en'],
    'contact': {'website': 'www.aitraining2u.com'},
    'claims': ['HRDC claimable (user-provided example claim, independently unverified)'],
}


def filled(value):
    """Remove empty containers and blank fields recursively, preserving list order."""
    if isinstance(value, dict):
        return {key: clean for key, item in value.items() if (clean := filled(item))}
    if isinstance(value, list):
        return [clean for item in value if (clean := filled(item))]
    return value.strip() if isinstance(value, str) else value


def profile_from_kit(kit):
    brand = kit.get('brand', {})
    settings = kit.get('settings', {})
    palette = next((p for p in PALETTES if p['id'] == settings.get('palette')), {})
    colours = settings.get('custom_palette') or palette
    return filled({
        'business_name': brand.get('name'),
        'contact': {'website': brand.get('website')},
        'default_cta': brand.get('cta'),
        'logo_asset_key': settings.get('logo'),
        'font_id': settings.get('font'),
        'colours': {key: colours.get(key) for key in COLOUR_FIELDS},
        'approval': 'review',
    })


def migrate_brand_profiles(state):
    """Upgrade unversioned kits without replacing any legacy editor fields."""
    version = state.get('brand_profile_version', 0)
    require(version in (0, PROFILE_VERSION), 'Unsupported brand profile state version.')
    if version == 0:
        for kit in state.setdefault('brand_kits', {}).values():
            kit.setdefault('profile', profile_from_kit(kit))
        state['brand_profile_version'] = PROFILE_VERSION


def text_field(obj, key, limit):
    value = obj.get(key, '')
    require(isinstance(value, str) and len(value) <= limit
            and all(ord(c) >= 32 for c in value), f'Invalid {key.replace("_", " ")}.')
    return value.strip()


def object_field(obj, key):
    value = obj.get(key, {})
    require(isinstance(value, dict), f'Invalid {key.replace("_", " ")}.')
    return value


def list_field(obj, key, limit):
    value = obj.get(key, [])
    require(isinstance(value, list) and len(value) <= limit, f'Invalid {key.replace("_", " ")}.')
    return value


def choices(obj, key, allowed):
    values = list_field(obj, key, len(allowed))
    require(all(value in allowed for value in values), f'Invalid {key}.')
    return list(dict.fromkeys(values))


def validate_profile(profile, assets):
    require(isinstance(profile, dict), 'Choose a brand profile to save.')
    contact = object_field(profile, 'contact')
    brand = validate_brand({
        'name': profile.get('business_name', ''),
        'website': contact.get('website', ''),
        'cta': profile.get('default_cta', ''),
    })
    require(brand['name'], 'Enter your business name.')
    tone = text_field(profile, 'tone', 20)
    approval = profile.get('approval', 'review')
    require(not tone or tone in TONES, 'Choose an available tone.')
    require(approval in ('review', 'auto'), 'Choose a posting approval rule.')

    offers = []
    for offer in list_field(profile, 'products_or_services', 100):
        require(isinstance(offer, dict), 'Invalid product or service.')
        offer = {key: text_field(offer, key, limit) for key, limit in
                 [('name', 120), ('short_description', 300), ('price_optional', 100)]}
        if filled(offer):
            require(offer['name'], 'Name each product or service.')
            offers.append(offer)

    by_key = {asset['key']: asset['kind'] for asset in assets}
    photos = []
    seen = set()
    for photo in list_field(profile, 'photo_library', 500):
        require(isinstance(photo, dict), 'Invalid library photo.')
        key = text_field(photo, 'asset_key', 200)
        require(by_key.get(key) == 'image' and key not in seen, 'Choose distinct uploaded photos.')
        photos.append({'asset_key': key, 'tags': choices(photo, 'tags', PHOTO_TAGS)})
        seen.add(key)
    logo = text_field(profile, 'logo_asset_key', 200)
    font = text_field(profile, 'font_id', 200)
    require(not logo or by_key.get(logo) in ('image', 'logo'), 'Choose an uploaded logo.')
    require(not font or font in fonts() or by_key.get(font) == 'font', 'Choose an available font.')
    colours = object_field(profile, 'colours')
    colours = {key: text_field(colours, key, 7) for key in COLOUR_FIELDS}
    require(all(not value or re.fullmatch(r'#[0-9a-fA-F]{6}', value)
                for value in colours.values()), 'Use six-digit hex colours such as #10263d.')
    return filled({
        'business_name': brand['name'],
        'one_line_description': text_field(profile, 'one_line_description', 300),
        'products_or_services': offers,
        'target_audience': text_field(profile, 'target_audience', 300),
        'areas_served': text_field(profile, 'areas_served', 300),
        'languages': choices(profile, 'languages', LANGUAGES),
        'tone': tone,
        'contact': {key: text_field(contact, key, 200) for key in CONTACT_FIELDS},
        'default_cta': brand['cta'],
        'hashtags': [text_field({'hashtag': item}, 'hashtag', 100)
                     for item in list_field(profile, 'hashtags', 50)],
        'claims': [text_field({'claim': item}, 'claim', 300)
                   for item in list_field(profile, 'claims', 20)],
        'logo_asset_key': logo,
        'colours': colours,
        'font_id': font,
        'photo_library': photos,
        'approval': approval,
    })


def apply_profile_to_kit(kit, profile):
    """Keep the legacy editor's brand and visual settings compatible."""
    kit['profile'] = profile
    kit['brand'].update(
        name=profile['business_name'],
        website=profile.get('contact', {}).get('website', ''),
        cta=profile.get('default_cta', ''),
    )
    settings = kit['settings']
    for profile_key, setting in [('logo_asset_key', 'logo'), ('font_id', 'font')]:
        if profile_key in profile:
            settings[setting] = profile[profile_key]
        elif setting in settings:
            settings[setting] = '' if setting == 'logo' else 'clean'
    if profile.get('colours'):
        base = next((p for p in PALETTES if p['id'] == settings.get('palette')), PALETTES[0])
        settings['custom_palette'] = {key: profile['colours'].get(key, base[key]) for key in COLOUR_FIELDS}
    else:
        settings['custom_palette'] = None
