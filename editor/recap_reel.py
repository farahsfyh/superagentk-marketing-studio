"""Fact-grounded server adapter for the supplied Event Recap compositor."""
import copy
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess

from PIL import Image, ImageOps

from .plan import require, PlanError
from .render import ffmpeg
from .timeline import fonts

SKILL = Path(__file__).resolve().parents[1] / 'skills/recap-reel/scripts/recap_reel.py'
_ENGINE = None


def engine():
    global _ENGINE
    if _ENGINE is None:
        spec = importlib.util.spec_from_file_location('recap_skill', SKILL)
        module = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(module)
        except ImportError as error:
            raise PlanError('Install editor/reel-requirements.txt to render Event recap.') from error
        _ENGINE = module
    return _ENGINE


def validate_inputs(inputs):
    require(isinstance(inputs.get('event'), str) and 0 < len(inputs['event'].strip()) <= 96,
            'Keep the event name and purpose to 96 characters or fewer.')


def recipe_config(plan, brand, inputs):
    validate_inputs(inputs)
    language = plan['language']
    recap, highlights, audience, closing, feedback = {
        'en': ('Event recap', 'Highlights', 'Who took part', 'Take a closer look', 'Participant'),
        'ms': ('Sorotan acara', 'Sorotan', 'Peserta', 'Lihat lebih dekat', 'Peserta'),
        'zh': ('活动回顾', '精彩时刻', '参与者', '了解更多', '参与者'),
    }[language]
    clean = lambda value: value.strip().replace('*', '')
    event = clean(inputs['event'])
    happened = clean(inputs.get('highlights', ''))
    helped = clean(inputs.get('audience', ''))
    count = len(plan['scenes'])
    scenes = [{'type': 'title', 'media': [0], 'kicker': recap, 'headline': event, 'beats': 6}]
    quote = re.search(r'(?:participant said|participant quote|peserta berkata|参与者说)\s*:\s*["“\']([^"”\']{1,220})["”\']', happened, re.I)
    if quote:
        # No unverified speaker/photo pairing: quote lives on a brand-only card.
        scenes.append({'type': 'quote', 'media': [], 'quote': quote[1], 'by': feedback, 'beats': 6})
    cursor = 1
    while cursor < count:
        take = min(3 if count-cursor == 3 else 2, count-cursor)
        indices = list(range(cursor, cursor+take))
        scene = {'type': 'full' if take == 1 else 'duo' if take == 2 else 'trio',
                 'media': indices, 'caption': highlights, 'beats': 5}
        scenes.append(scene)
        cursor += take
    parts = re.split(r';\s*|(?<=[.!?])\s+', happened)
    items = [piece for piece in parts if 0 < len(piece) <= 44 and len(piece.split()) <= 8
             and not re.search(r'(?:said|quote|berkata|参与者说)', piece, re.I)][:5]
    if items:
        scenes.append({'type': 'list', 'media': [], 'headline': highlights, 'items': items, 'beats': 7})
    stat = re.search(r'(?:^|[.;。]\s*)([\d,]+\+?)\s*(?:(?:participants|attendees|people|professionals|customers|peserta|orang|pelanggan)\b|名?参与者|人|名客户)', helped, re.I)
    if stat and len(helped) <= 96:
        scenes.append({'type': 'stat', 'media': [count-1], 'number': stat[1],
                       'line': helped.replace(stat[1], '', 1).strip(), 'beats': 7})
    elif helped and len(helped) <= 96:
        scenes.append({'type': 'statement', 'media': [count-1], 'kicker': audience, 'headline': helped, 'beats': 5})
    cta = clean(plan['cta'])
    scenes.append({'type': 'end', 'kicker': recap, 'headline': cta if 0 < len(cta) <= 72 else closing,
                   'sub': clean(brand.get('business_name', '')) if len(brand.get('business_name',''))<=96 else '', 'beats': 7})
    # Retain 120 BPM beats and the existing 30-second template duration.
    while sum(s['beats'] for s in scenes) < 60:
        for scene in scenes:
            if sum(s['beats'] for s in scenes) >= 60: break
            scene['beats'] += 1
    require(sum(s['beats'] for s in scenes) <= 60, 'Use fewer recap scenes to fit 30 seconds.')
    return {'version': 1, 'asset_keys': [scene['asset_key'] for scene in plan['scenes']],
            'language': language, 'safe_media': True, 'scenes': scenes,
            'brand': {'name': brand.get('business_name', ''), 'url': brand.get('contact', {}).get('website', '')},
            'context': dict(inputs)}


def prepare(timeline, store, root):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    cfg = copy.deepcopy(timeline['recap_reel'])
    require(cfg.get('version') == 1 and abs(timeline['duration'] - 30) < .001,
            'Regenerate this Event recap to use the current 30-second beat edit.')
    keys = cfg.pop('asset_keys')
    clips = {c['key']: c for c in timeline['tracks']['image'] + timeline['tracks']['video']}
    require(2 <= len(keys) <= 10 and all(key in clips for key in keys), 'Choose two to ten recap media files.')
    cfg['media'] = []
    palette = timeline['style']['palette']
    for i, key in enumerate(keys):
        clip = clips[key]
        path = store.path(clip.get('render_key', key))
        if clip['kind'] == 'image':
            with Image.open(path) as source:
                require(source.width*source.height <= 40_000_000, 'Use photos below 40 megapixels.')
                image = ImageOps.exif_transpose(source).convert('RGB')
                image.thumbnail((2000,2000),Image.Resampling.LANCZOS)
                path = root/f'photo-{i}.png'
                image.save(path)
        cfg['media'].append({'file': str(path.resolve()), 'safe_fit': True, 'background': palette['background'],
                             **({'trim': [0, min(4,clip['out'])]} if clip['kind']=='video' else {})})
    cfg['theme'] = {'bg': [palette['background']]*2, 'glows': [palette['accent']]*3,
                    'ink': palette['text'], 'sub': palette['text'], 'hero': [palette['accent'],palette['text']],
                    'accent': palette['accent'], 'pill': '#17362f'}
    if timeline['style'].get('logo'):
        cfg['brand']['logo'] = str(store.path(timeline['style']['logo']).resolve())
    selected = timeline['style']['font']
    if cfg['language']=='zh' or selected not in ('clean','editorial'):
        cfg['font_path'] = str(fonts().get(selected,{}).get('path') or store.path(selected))
    path = root/'recap.json'
    path.write_text(json.dumps(cfg,ensure_ascii=False),encoding='utf-8')
    return engine().Reel(str(path))


def contact_sheet(reel, path):
    sheet = Image.new('RGB',(1280,180*((len(reel.scenes)+3)//4)),'white')
    try:
        for i,scene in enumerate(reel.scenes):
            t = scene['start'] + min(1.8,scene['dur']-.05)
            sheet.paste(reel.frame(t).resize((320,180)),((i%4)*320,(i//4)*180))
        sheet.save(path)
    finally:
        reel.close()  # Video readers must restart at frame zero for the final render.


def render(timeline, store, root, quality='export'):
    from .timeline_render import finish_timeline
    root=Path(root)
    reel=prepare(timeline,store,root)
    contact_sheet(reel,root/'stills.jpg')
    reel=engine().Reel(str(root/'recap.json'))
    width,height=timeline['width'],timeline['height']
    if quality=='preview':
        factor=360/min(width,height)
        width,height=round(width*factor/2)*2,round(height*factor/2)*2
    wav=root/'recap-score.wav'
    engine().make_audio(reel,str(wav))
    process=subprocess.Popen([os.getenv('FFMPEG','ffmpeg'),'-y','-loglevel','error','-f','rawvideo',
                              '-pix_fmt','rgb24','-s',f'{width}x{height}','-r','30','-i','-','-an',
                              '-c:v','libx264','-preset','veryfast','-crf','18','-threads','2',
                              '-pix_fmt','yuv420p',str(root/'reel.mp4')],stdin=subprocess.PIPE,stderr=subprocess.DEVNULL)
    try:
        for i in range(900):
            frame=reel.frame(i/30)
            if frame.size!=(width,height):
                fitted=ImageOps.contain(frame,(width,height),Image.Resampling.LANCZOS)
                frame=Image.new('RGB',(width,height),timeline['style']['palette']['background'])
                frame.paste(fitted,((width-fitted.width)//2,(height-fitted.height)//2))
            process.stdin.write(frame.tobytes())
            if i%150==0: print(f'Event recap {timeline["ratio"]}: {i}/900 frames',flush=True)
        process.stdin.close()
        require(process.wait(timeout=120)==0,'Event recap encoding failed.')
    except Exception:
        process.kill();process.wait();raise
    finally:
        reel.close()
    ffmpeg(['-i','reel.mp4','-i',str(wav),'-map','0:v','-map','1:a','-c:v','copy','-c:a','aac','-t','30','assembled.mp4'],root)
    finished=copy.deepcopy(timeline)
    finished['tracks']['text']=[];finished['tracks']['audio']=[]
    for clip in finished['tracks']['image']+finished['tracks']['video']: clip['caption']=''
    finished['layout']='recap-reel';finished['normalize_audio']=True
    finished['style']['logo']=None  # The skill places the registered logo on title/end cards.
    result=finish_timeline(finished,store,root,width,height)
    result['review_required'].extend(['Verify every quote and statistic','Review muted clips and any burned-in source graphics'])
    return result
