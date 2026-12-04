"""Run the supplied Countdown skill with registered client photos and facts."""
import copy
from datetime import date
import importlib.util
import json
import os
from pathlib import Path
import subprocess

from PIL import Image, ImageOps

from .plan import PlanError, require
from .render import ffmpeg
from .timeline import fonts

SKILL = Path(__file__).resolve().parents[1] / 'skills/countdown-reel/scripts/countdown_reel.py'
_ENGINE = None
MONTHS = {
    'en': ('January February March April May June July August September October November December').split(),
    'ms': ('Januari Februari Mac April Mei Jun Julai Ogos September Oktober November Disember').split(),
    'zh': [f'{number}月' for number in range(1, 13)],
}


def engine():
    global _ENGINE
    if _ENGINE is None:
        spec = importlib.util.spec_from_file_location('countdown_skill', SKILL)
        module = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(module)
        except ImportError as error:
            raise PlanError('Install editor/reel-requirements.txt to render Countdown.') from error
        _ENGINE = module
    return _ENGINE


def validate_inputs(inputs, language):
    event = inputs.get('event', '').strip()
    require(event and len(event) <= (36 if language == 'zh' else 72)
            and (language == 'zh' or len(event.split()) <= 12),
            'Describe the upcoming occasion in up to 12 words (36 Chinese characters).')
    try:
        target = date.fromisoformat(inputs.get('date', ''))
    except (TypeError, ValueError) as error:
        raise PlanError('Choose a valid event date, including the year.') from error
    return event.replace('*', ''), target


def two_lines(value):
    words = value.split()
    if len(words) > 3:
        middle = min(range(1, len(words)), key=lambda i: abs(len(' '.join(words[:i])) - len(' '.join(words[i:]))))
        return ' '.join(words[:middle]) + '\n' + ' '.join(words[middle:])
    if len(words) == 1 and len(value) > 12:
        middle = len(value) // 2
        return value[:middle] + '\n' + value[middle:]
    return value


def recipe_config(plan, brand, inputs):
    language = plan['language']
    event, target = validate_inputs(inputs, language)
    hook, label, lead, generic_cta = {
        'en': ('Something\n*to look forward to?*', 'THE DATE', 'On', 'Save the date'),
        'ms': ('Ada sesuatu\n*untuk dinantikan?*', 'TARIKH', 'Pada', 'Catat tarikh ini'),
        'zh': ('有什么\n*值得期待？*', '日期', '日期', '记下日期'),
    }[language]
    cta = plan['cta'].replace('*', '')
    if not cta or len(cta) > 64 or len(cta.split()) > 12:
        cta = generic_cta
    place = brand.get('business_name', '').replace('*', '')
    if len(place) > 32:
        place = ''
    return {'version': 1, 'asset_keys': [scene['asset_key'] for scene in plan['scenes']],
            'language': language, 'target_date': target.isoformat(),
            'date': {'day': target.day, 'month': (f'{target.year}年{target.month}月' if language == 'zh'
                                                else f'{MONTHS[language][target.month - 1]} {target.year}')},
            'place': place, 'counter_label': label, 'safe_fit': True,
            'titles': [{'headline': hook}, {'headline': two_lines(event)}, {'headline': two_lines(cta)}],
            'end': {'line': lead, 'cta': cta, 'date_text': (f'{target.year}年{target.month}月{target.day}日'
                                                         if language == 'zh' else f'{target.day} {MONTHS[language][target.month - 1]} {target.year}')}}


def prepare(timeline, store, root):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    cfg = copy.deepcopy(timeline['countdown_reel'])
    require(cfg.get('version') == 1 and abs(timeline['duration'] - 15) < .001,
            'Regenerate this Countdown plan to use the current 15-second beat edit.')
    keys = cfg.pop('asset_keys')
    require(1 <= len(keys) <= 4, 'Choose one to four photos for Countdown.')
    cfg['images'] = []
    for i, key in enumerate(keys):
        with Image.open(store.path(key)) as source:
            require(source.width * source.height <= 40_000_000, 'Use photos below 40 megapixels.')
            image = ImageOps.exif_transpose(source).convert('RGB')
            image.thumbnail((2000, 2000), Image.Resampling.LANCZOS)
            path = root / f'photo-{i}.png'
            image.save(path)
            cfg['images'].append(str(path.resolve()))
    palette = timeline['style']['palette']
    cfg['colors'] = {'background': palette['background'], 'ink': palette['text'],
                     'accent': palette['accent'], 'accent_light': palette['accent'],
                     'on_accent': '#ffffff'}
    # Keep the CTA readable on any brand accent.
    from PIL import ImageColor
    r, g, b = ImageColor.getrgb(palette['accent'])
    cfg['colors']['on_accent'] = '#101810' if .2126*r + .7152*g + .0722*b > 155 else '#ffffff'
    selected = timeline['style']['font']
    if cfg['language'] == 'zh' or selected not in ('clean', 'editorial'):
        cfg['font_path'] = str(fonts().get(selected, {}).get('path') or store.path(selected))
    path = root / 'countdown.json'
    path.write_text(json.dumps(cfg, ensure_ascii=False), encoding='utf-8')
    return engine().Reel(str(path), timeline['ratio'])


def contact_sheet(reel, path):
    times = (1.5, 3.3, 4.6, 6.5, 8.6, 10.0, 11.5, 14.5)
    height = round(320 * reel.H / reel.W)
    sheet = Image.new('RGB', (1280, height * 2), reel.bg)
    for i, t in enumerate(times):
        sheet.paste(reel.frame(t).resize((320, height)), ((i % 4) * 320, (i // 4) * height))
    sheet.save(path)


def render(timeline, store, root, quality='export'):
    from .timeline_render import finish_timeline
    root = Path(root)
    reel = prepare(timeline, store, root)
    contact_sheet(reel, root / 'stills.jpg')
    wav = root / 'countdown-score.wav'
    engine().make_audio(reel.day, str(wav))
    width, height = reel.W, reel.H
    if quality == 'preview':
        factor = 360 / min(width, height)
        width, height = round(width * factor / 2) * 2, round(height * factor / 2) * 2
    process = subprocess.Popen([os.getenv('FFMPEG', 'ffmpeg'), '-y', '-loglevel', 'error',
                                '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{width}x{height}',
                                '-r', '30', '-i', '-', '-an', '-c:v', 'libx264', '-preset', 'veryfast',
                                '-crf', '18', '-threads', '2', '-pix_fmt', 'yuv420p', str(root / 'reel.mp4')],
                               stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        for i in range(450):
            frame = reel.frame(i / 30)
            if frame.size != (width, height):
                frame = frame.resize((width, height), Image.Resampling.LANCZOS)
            process.stdin.write(frame.tobytes())
            if i % 90 == 0:
                print(f'Countdown {timeline["ratio"]}: {i}/450 frames', flush=True)
        process.stdin.close()
        require(process.wait(timeout=120) == 0, 'Countdown encoding failed.')
    except Exception:
        process.kill()
        process.wait()
        raise
    ffmpeg(['-i', 'reel.mp4', '-i', str(wav), '-map', '0:v', '-map', '1:a', '-c:v', 'copy',
            '-c:a', 'aac', '-t', '15', 'assembled.mp4'], root)
    finished = copy.deepcopy(timeline)
    finished['tracks']['text'] = []
    finished['tracks']['audio'] = []
    for clip in finished['tracks']['image']:
        clip['caption'] = ''
    finished['layout'] = 'countdown-reel'
    finished['normalize_audio'] = True
    result = finish_timeline(finished, store, root, width, height)
    result['review_required'].append('Check the event date, photo order and calendar-day counter')
    return result
