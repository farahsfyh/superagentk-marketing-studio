"""Phase-one template recipes and the shared browser/worker timeline contract."""
import copy
import math
import re
import uuid
from pathlib import Path

from .plan import require, object_key, FORMATS
from .template_recipes import load_recipes
PALETTES = [
    {'id': 'midnight', 'name': 'Midnight', 'background': '#10263d', 'text': '#ffffff', 'accent': '#73e0c1'},
    {'id': 'paper', 'name': 'Paper', 'background': '#f6f1e8', 'text': '#172b35', 'accent': '#d85839'},
    {'id': 'berry', 'name': 'Berry', 'background': '#391f3e', 'text': '#fff0fa', 'accent': '#f7a5c7'},
    {'id': 'forest', 'name': 'Forest', 'background': '#163e34', 'text': '#fff6df', 'accent': '#cde69f'},
    {'id': 'cobalt', 'name': 'Cobalt', 'background': '#183bad', 'text': '#ffffff', 'accent': '#e8f283'},
    {'id': 'sunset', 'name': 'Sunset', 'background': '#592b32', 'text': '#fff4e3', 'accent': '#ffb176'},
    {'id': 'mono', 'name': 'Mono', 'background': '#171717', 'text': '#ffffff', 'accent': '#bcbcbc'},
    {'id': 'lavender', 'name': 'Lavender', 'background': '#393751', 'text': '#ffffff', 'accent': '#c6bbff'},
    {'id': 'ocean', 'name': 'Ocean', 'background': '#103d53', 'text': '#eaffff', 'accent': '#71d4ee'},
    {'id': 'clay', 'name': 'Clay', 'background': '#714736', 'text': '#fff7eb', 'accent': '#e0bf91'},
]
MODES = [
    {'id': 'mix', 'name': 'Mix & match', 'description': 'A story from your photos and clips.', 'media': ['image', 'video']},
    {'id': 'song', 'name': 'With song', 'description': 'Set the pace with your own music.', 'media': ['image', 'video']},
    {'id':'interview','name':'Interview reel','description':'Different voices, one question at a time.','media':['video']},
    {'id': 'soft', 'name': 'Soft background music', 'description': 'Keep voices clear over a quiet music bed.', 'media': ['video']},
]


def recipes():
    """Return the recipes supported by the existing Advanced editor."""
    return [recipe for recipe in load_recipes() if recipe['audience'] == 'advanced']


def fonts():
    """Use fonts installed by the operator; never redistribute OS font files."""
    candidates = [
        ('clean', 'Clean sans', ['C:/Windows/Fonts/arial.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf']),
        ('editorial', 'Editorial serif', ['C:/Windows/Fonts/georgia.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf']),
        ('friendly', 'Friendly sans', ['C:/Windows/Fonts/verdana.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf']),
        ('modern', 'Modern sans', ['C:/Windows/Fonts/segoeui.ttf', '/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf']),
        ('classic', 'Classic serif', ['C:/Windows/Fonts/times.ttf', '/usr/share/fonts/truetype/liberation2/LiberationSerif-Regular.ttf']),
        ('display', 'Display bold', ['C:/Windows/Fonts/ariblk.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf']),
        ('cjk', 'Chinese sans', ['C:/Windows/Fonts/msyh.ttc', '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc']),
    ]
    return {key: {'id': key, 'name': name, 'path': next((Path(p) for p in paths if Path(p).is_file()), None)}
            for key, name, paths in candidates if any(Path(p).is_file() for p in paths)}


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def compile_timeline(draft, assets, for_export=True, *, starter_recipe=None, scene_lengths=None):
    """Fill a recipe without changing source IDs, user text or explicit trims."""
    require(isinstance(draft, dict), 'Project must be an object.')
    by_key = {a['key']: a for a in assets}
    recipe = starter_recipe or next((r for r in recipes() if r['id'] == draft.get('template')), None)
    require(recipe is not None, 'Choose a template.')
    mode = draft.get('mode', 'mix')
    require(mode in recipe['modes'], 'This template does not support that mode.')
    selected = draft.get('media', [])
    require(isinstance(selected, list) and 1 <= len(selected) <= 40, 'Add between 1 and 40 photos or clips.')
    require(all(isinstance(item, dict) and item.get('key') in by_key for item in selected), 'Choose uploaded media.')
    media = [by_key[item['key']] for item in selected]
    require(all(a['kind'] in recipe['media'] for a in media), 'This template needs a different media type.')
    require(mode != 'soft' or any(a['kind'] == 'video' for a in media), 'Soft music mode needs a video clip.')
    duration = draft.get('duration', recipe['duration'])
    require(finite(duration) and 5 <= duration <= 90, 'Choose a length between 5 and 90 seconds.')
    ratio = draft.get('ratio', '9:16')
    require(isinstance(ratio, str) and ratio in FORMATS, 'Choose 9:16, 4:5, 1:1 or 16:9.')
    width, height = FORMATS[ratio]
    palette = next((p for p in PALETTES if p['id'] == draft.get('palette', 'midnight')), None)
    require(palette is not None, 'Choose a colour theme.')
    palette = copy.deepcopy(palette)
    custom = draft.get('custom_palette')
    if custom is not None:
        require(isinstance(custom,dict), 'Invalid custom colours.')
        for field in ('background','text','accent'):
            require(isinstance(custom.get(field),str) and re.fullmatch(r'#[0-9a-fA-F]{6}',custom[field]), 'Use six-digit hex colours.')
            palette[field]=custom[field]
        palette['name']='Custom colours'
    text_preset=draft.get('text_preset','label')
    require(text_preset in ('label','clean','outline','lower-third'), 'Choose a text style.')
    font_scale=draft.get('font_scale',1)
    require(finite(font_scale) and .7<=font_scale<=1.5, 'Text size must be 70 to 150 percent.')
    font_weight=draft.get('font_weight',400)
    require(type(font_weight) is int and font_weight in (400,700), 'Choose regular or bold text.')
    text_shadow=draft.get('text_shadow',True)
    require(type(text_shadow) is bool, 'Invalid text shadow setting.')
    logo_size=draft.get('logo_size',.16)
    logo_opacity=draft.get('logo_opacity',1)
    logo_corner=draft.get('logo_corner','top-right')
    logo_cleanup=draft.get('logo_remove_background',True)
    require(finite(logo_size) and .08<=logo_size<=.3, 'Logo size must be 8 to 30 percent.')
    require(finite(logo_opacity) and .2<=logo_opacity<=1, 'Logo opacity must be 20 to 100 percent.')
    require(logo_corner in ('top-left','top-right','bottom-left','bottom-right'), 'Choose a logo corner.')
    require(type(logo_cleanup) is bool, 'Invalid logo background setting.')
    font = draft.get('font', 'clean')
    require(font in fonts() or (font in by_key and by_key[font]['kind'] == 'font'), 'Choose an available font.')
    logo = draft.get('logo') or None
    require(not logo or (logo in by_key and by_key[logo]['kind'] in ('logo', 'image')), 'Choose an uploaded logo.')
    caption_font=draft.get('caption_font',font)
    require(caption_font in fonts() or (caption_font in by_key and by_key[caption_font]['kind']=='font'),'Choose a caption font.')
    highlight=draft.get('caption_highlight',palette['accent'])
    require(isinstance(highlight,str) and re.fullmatch(r'#[0-9a-fA-F]{6}',highlight),'Choose a caption highlight colour.')
    from .branding import validate_brand
    brand=validate_brand(draft.get('brand') or {})
    prepared_logo = by_key[logo].get('transparent_key',logo) if logo and logo_cleanup else logo
    music = draft.get('music') or None
    require(not music or (music in by_key and by_key[music]['kind'] == 'audio'), 'Choose an uploaded music track.')
    require(not for_export or mode not in ('song', 'soft') or music, 'Add a music track to use this mode.')
    for field in ('title', 'cta', 'name'):
        require(isinstance(draft.get(field, ''), str) and len(draft.get(field, '')) <= 160
                and not any(ord(c) < 32 for c in draft.get(field, '')), f'Keep {field} to one short line.')
    transition = recipe['transition']
    if scene_lengths is not None:
        require(starter_recipe is not None and len(scene_lengths) == len(selected)
                and all(type(length) is int and length >= 30 for length in scene_lengths)
                and sum(scene_lengths) == round(duration * 30), 'Invalid Director scene lengths.')
    shortest = min(scene_lengths) / 30 if scene_lengths else duration / len(selected)
    overlap = min(transition['seconds'], shortest / 4) if len(selected) > 1 else 0
    # Quantize once so many short slots cannot accumulate encoder frame rounding.
    overlap_frames = round(overlap * 30)
    overlap = overlap_frames / 30
    if scene_lengths:
        lengths = [(length + (overlap_frames if index < len(selected) - 1 else 0)) / 30
                   for index, length in enumerate(scene_lengths)]
    else:
        total_frames = round(duration * 30) + overlap_frames * (len(selected) - 1)
        base_frames, extra = divmod(total_frames, len(selected))
        lengths = [(base_frames + (1 if index < extra else 0)) / 30 for index in range(len(selected))]
    tracks = {'video': [], 'image': [], 'text': [], 'audio': []}
    cursor = 0
    for index, (item, asset, length) in enumerate(zip(selected, media, lengths)):
        start = item.get('in', 0)
        require(finite(start) and start >= 0, 'Invalid source trim.')
        source_end = item.get('out', asset.get('duration', start + 1))
        require(finite(source_end) and source_end > start, 'Invalid source trim.')
        if asset['kind'] == 'video':
            require(source_end <= asset['duration'] + .03, 'A trim goes past the source clip.')
        caption = item.get('caption', '')
        require(isinstance(caption, str) and len(caption) <= 160 and '\n' not in caption, 'Shorten the scene caption.')
        clip = {'id': item.get('id', f'clip-{index}'), 'key': asset['key'], 'kind': asset['kind'],
                'start': round(cursor, 6), 'duration': round(length, 6), 'in': start, 'out': source_end,
                'audio': bool(asset.get('audio')) and mode != 'song', 'transition': {'type': transition['type'], 'seconds': overlap if index else 0},
                'effects': copy.deepcopy(recipe['effects']), 'caption': caption}
        if asset.get('render_key'):
            require(object_key(asset['render_key']) and asset['render_key'].startswith('local/'), 'Invalid working media key.')
            clip['render_key'] = asset['render_key']
        tracks[asset['kind']].append(clip)
        cursor += length - overlap
    title, cta = draft.get('title', '').strip(), draft.get('cta', '').strip()
    if title:
        tracks['text'].append({'text': title, 'start': 0, 'end': min(3, duration), 'position': 'title'})
    if cta:
        tracks['text'].append({'text': cta, 'start': max(0, duration - 3), 'end': duration, 'position': 'cta'})
    if brand.get('website'):
        tracks['text'].append({'text':brand['website'],'start':max(0,duration-3),'end':duration,'position':'footer'})
    if music:
        tracks['audio'].append({'key': music, 'start': 0, 'duration': duration, 'volume': .14 if mode == 'soft' else .65,
                                'duck': mode == 'soft', 'loop': True})
    timeline={'schema_version': 1, 'project_id': draft.get('id') or uuid.uuid4().hex, 'name': draft.get('name', '') or 'Untitled video',
            'template': recipe['id'], 'mode': mode, 'duration': duration, 'ratio': ratio, 'width': width, 'height': height,
            'style': {'palette': palette, 'font': font, 'caption_font':caption_font, 'caption_highlight':highlight, 'brand':brand, 'logo': prepared_logo, 'logo_original':logo, 'logo_size':logo_size, 'logo_opacity':logo_opacity, 'logo_corner':logo_corner,
                      'text_style': recipe['text_style'], 'text_preset':text_preset, 'font_scale':font_scale, 'font_weight':font_weight, 'text_shadow':text_shadow},
            'tracks': tracks}
    if mode=='interview':
        from .interviews import build_interview
        return build_interview(timeline,draft,by_key,for_export)
    from .transcription import source_captions
    source_captions(timeline,draft,by_key,for_export)
    return timeline
