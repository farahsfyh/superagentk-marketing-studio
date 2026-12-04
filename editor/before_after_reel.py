"""Server adapter for the supplied before-after-reel skill (never browser code)."""
import copy
import importlib.util
import json
import os
from pathlib import Path
import subprocess
from threading import Lock

from PIL import Image, ImageOps

from .plan import require, PlanError
from .render import ffmpeg
from .timeline import fonts

SKILL = Path(__file__).resolve().parents[1] / 'skills/before-after-reel/scripts/before_after.py'
INTER = Path(__file__).resolve().parents[1] / 'assets/fonts/Inter.ttf'
DURATION = 469 / 30
_LOCK = Lock()  # The supplied compositor uses module-level output dimensions.
_ENGINE = None


def engine():
    global _ENGINE
    if _ENGINE is None:
        spec = importlib.util.spec_from_file_location('before_after_skill', SKILL)
        module = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(module)
        except ImportError as error:
            raise PlanError('Install editor/reel-requirements.txt to render Before and after.') from error
        _ENGINE = module
    return _ENGINE


def recipe_config(plan, brand, inputs):
    language = plan['language']
    change = validate_change(inputs, language)

    labels = {
        'en': ('BEFORE', 'AFTER', 'See the *before.*', 'See the *after.*', 'THE CHANGE', 'Compare the *two.*'),
        'ms': ('SEBELUM', 'SELEPAS', 'Lihat *sebelum.*', 'Lihat *selepas.*', 'PERUBAHAN', 'Bandingkan *keduanya.*'),
        'zh': ('之前', '之后', '看看*之前*', '看看*之后*', '变化', '对比*前后*'),
    }[language]
    before, after, hook_before, hook_after, kicker, compare = labels
    # Asterisks are emphasis syntax in this compositor, never executable instructions.
    change = change.replace('*', '')
    cta = plan['cta'].replace('*', '')
    if len(cta) > (24 if language == 'zh' else 72) or (language != 'zh' and len(cta.split()) > 8):
        cta = hook_after
    return {'version': 1, 'before_key': plan['scenes'][0]['asset_key'],
            'after_key': plan['scenes'][1]['asset_key'], 'language': language,
            'tags': [before, after], 'callouts': [], 'side_by_side': 'auto',
            'titles': [{'kicker': before, 'headline': hook_before, 'em': 'muted'},
                       {'kicker': after, 'headline': hook_after},
                       {'kicker': kicker, 'headline': change},
                       {'headline': compare}, {'kicker': after, 'headline': cta or hook_after}]}


def validate_change(inputs, language):
    change = inputs.get('change', '').strip()
    require(change and len(change) <= (24 if language == 'zh' else 72)
            and (language == 'zh' or len(change.split()) <= 8),
            'Summarise the before/after difference in up to 8 words (24 Chinese characters).')
    return change


def validate_pair(store, keys):
    sizes = []
    for key in keys:
        with Image.open(store.path(key)) as image:
            require(image.width * image.height <= 40_000_000, 'Use photos below 40 megapixels.')
            size = image.size
            if image.getexif().get(274) in (5, 6, 7, 8):
                size = size[::-1]
            sizes.append(size)
    require(len(sizes) == 2 and abs(sizes[0][0] / sizes[0][1] - sizes[1][0] / sizes[1][1]) < .015,
            'Use before and after photos with matching framing and aspect ratio. Align or crop them first.')


def render(timeline, store, root, quality='export'):
    """Render the fixed beat edit, then reuse the normal brand/audio/export finisher."""
    from .timeline_render import finish_timeline
    root = Path(root)
    cfg = copy.deepcopy(timeline['before_after_reel'])
    require(cfg.get('version') == 1 and abs(timeline['duration'] - DURATION) < .001,
            'Regenerate this Before and after plan to use the current fixed beat edit.')
    validate_pair(store, [cfg['before_key'], cfg['after_key']])
    images = []
    for name in ('before', 'after'):
        with Image.open(store.path(cfg.pop(name + '_key'))) as original:
            require(original.width * original.height <= 40_000_000, 'Use photos below 40 megapixels.')
            images.append(ImageOps.exif_transpose(original).convert('RGB'))
    a, b = images
    require(abs(a.width / a.height - b.width / b.height) < .015,
            'Use before and after photos with matching framing and aspect ratio. Align or crop them first.')
    if b.size != a.size:
        b = b.resize(a.size, Image.Resampling.LANCZOS)
    for name, image in zip(('before', 'after'), (a, b)):
        path = root / (name + '.png')
        image.save(path)
        cfg[name] = str(path.resolve())
    palette = timeline['style']['palette']
    cfg.update(subject_box=[0, 0, a.width, a.height], background_mode='solid',
               background=palette['background'], colors={
                   'ink': palette['text'], 'muted': '#68756e', 'accent': palette['text'],
                   'accent2': palette['accent'], 'light': palette['background']})
    selected = timeline['style']['font']
    cfg['font_path'] = str(fonts().get(selected, {}).get('path') or store.path(selected))
    if cfg['language'] != 'zh' and selected in ('clean', 'editorial'):
        cfg['font_path'] = str(INTER)
    config_path = root / 'before-after.json'
    config_path.write_text(json.dumps(cfg, ensure_ascii=False), encoding='utf-8')
    with _LOCK:
        compositor = engine()
        reel = compositor.Reel(str(config_path), timeline['ratio'])
        # Keep the subject and text clear of the vertical platform UI safe zone.
        width, height = reel.W, reel.H
        still_times = (1.2, 2.9, 4.8, 7.3, 10.8, 13.8)
        stills = [reel.frame(t).resize((320, round(320 * height / width))) for t in still_times]
        sheet = Image.new('RGB', (960, stills[0].height * 2), palette['background'])
        for i, still in enumerate(stills):
            sheet.paste(still, ((i % 3) * 320, (i // 3) * still.height))
        sheet.save(root / 'stills.jpg')
        wav = root / 'skill-music.wav'
        compositor.make_audio(str(wav))
        process = subprocess.Popen([os.environ.get('FFMPEG', 'ffmpeg'), '-y', '-loglevel', 'error',
                                    '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{width}x{height}',
                                    '-r', '30', '-i', '-', '-an', '-c:v', 'libx264', '-preset', 'veryfast',
                                    '-crf', '18', '-threads', '2', '-pix_fmt', 'yuv420p', str(root / 'reel.mp4')],
                                   stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
        try:
            for i in range(469):
                process.stdin.write(reel.frame(i / 30).tobytes())
            process.stdin.close()
            require(process.wait(timeout=120) == 0, 'Before and after encoding failed.')
        except Exception:
            process.kill()
            process.wait()
            raise
    ffmpeg(['-i', 'reel.mp4', '-i', str(wav), '-map', '0:v', '-map', '1:a', '-c:v', 'copy',
            '-c:a', 'aac', '-t', str(DURATION), 'assembled.mp4'], root)
    finished = copy.deepcopy(timeline)
    finished['tracks']['text'] = []
    finished['tracks']['audio'] = []  # The skill's original 96 BPM score is already synchronised.
    for clip in finished['tracks']['image']:
        clip['caption'] = ''
    finished['layout'] = 'before-after-reel'
    finished['normalize_audio'] = True
    result = finish_timeline(finished, store, root, width, height)
    result['review_required'].extend(['Check before/after image alignment', 'Check the comparison slider and labels'])
    return result
