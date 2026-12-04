"""Server adapter for the supplied Showcase Tour carousel skill."""
import copy
import importlib.util
import json
import os
from pathlib import Path
import subprocess

from PIL import Image, ImageOps

from .plan import PlanError, require
from .render import ffmpeg
from .timeline import fonts

SKILL=Path(__file__).resolve().parents[1]/'skills/showcase-reel/scripts/showcase_reel.py'
_ENGINE=None


def engine():
    global _ENGINE
    if _ENGINE is None:
        spec=importlib.util.spec_from_file_location('showcase_skill',SKILL)
        module=importlib.util.module_from_spec(spec)
        try:spec.loader.exec_module(module)
        except ImportError as error:
            raise PlanError('Install editor/reel-requirements.txt to render Showcase tour.') from error
        _ENGINE=module
    return _ENGINE


def seconds_per_photo(count,shorter=False):
    return 4 if shorter or count>=10 else 5


def recipe_config(plan,brand,inputs):
    scenes=plan['scenes'];n=len(scenes);step=scenes[-1]['out']/n
    require(3<=n<=12 and 4<=step<=7,'Choose three to twelve photos, four to seven seconds each.')
    photos=[{'asset_key':s['asset_key'],'text':s['headline']} for s in scenes]
    photos[0]['text']=plan['title']
    photos[-1]['text']=brand.get('default_cta') or {'en':'Take a closer look','ms':'Lihat lebih dekat','zh':'近距离看看'}[plan['language']]
    return {'version':1,'photos':photos,'seconds_per_photo':step,'safe_fit':True,'plain_copy':True,
            'language':plan['language'],'brand_profile':{
                'business_name':brand.get('business_name',''),'default_cta':brand.get('default_cta',''),
                'contact':{k:v for k,v in brand.get('contact',{}).items() if k in ('website','whatsapp','phone')}}}


def prepare(timeline, store, root):
    root=Path(root);root.mkdir(parents=True,exist_ok=True)
    cfg=copy.deepcopy(timeline['showcase_reel'])
    require(cfg.get('version')==1 and 12<=timeline['duration']<=84,
            'Regenerate this Showcase tour to use the current carousel edit.')
    require(abs(len(cfg['photos'])*cfg['seconds_per_photo']-timeline['duration'])<.001,'Showcase duration must match the photo pacing.')
    for i,item in enumerate(cfg['photos']):
        with Image.open(store.path(item.pop('asset_key'))) as source:
            require(source.width*source.height<=40_000_000,'Use photos below 40 megapixels.')
            image=ImageOps.exif_transpose(source).convert('RGB');image.thumbnail((2000,2000),Image.Resampling.LANCZOS)
            path=root/f'photo-{i}.png';image.save(path);item['file']=str(path.resolve())
    cfg['brand_profile']['colours']=timeline['style']['palette']
    cfg['brand_profile']['font']='Editorial serif' if timeline['style']['font']=='editorial' else 'Clean sans'
    selected=timeline['style']['font']
    if cfg['language']=='zh' or selected not in ('clean','editorial'):
        cfg['font_path']=str(fonts().get(selected,{}).get('path') or store.path(selected))
    path=root/'showcase.json';path.write_text(json.dumps(cfg,ensure_ascii=False),encoding='utf-8')
    return engine().Reel(str(path))


def contact_sheet(reel,path):
    import math
    sheet=Image.new('RGB',(1280,180*math.ceil(reel.n/4)),reel.bgc)
    for i in range(reel.n):sheet.paste(reel.frame(i*reel.step+reel.step*.6).resize((320,180)),((i%4)*320,(i//4)*180))
    sheet.save(path)


def render(timeline,store,root,quality='export'):
    from .timeline_render import finish_timeline
    root=Path(root);reel=prepare(timeline,store,root);contact_sheet(reel,root/'stills.jpg')
    wav=root/'showcase-score.wav'
    engine().make_audio(reel,str(wav))
    width,height=timeline['width'],timeline['height']
    if quality=='preview':
        factor=360/min(width,height);width,height=round(width*factor/2)*2,round(height*factor/2)*2
    process=subprocess.Popen([os.getenv('FFMPEG','ffmpeg'),'-y','-loglevel','error','-f','rawvideo','-pix_fmt','rgb24',
                              '-s',f'{width}x{height}','-r','30','-i','-','-an','-c:v','libx264','-preset','veryfast',
                              '-crf','18','-threads','2','-pix_fmt','yuv420p',str(root/'reel.mp4')],
                             stdin=subprocess.PIPE,stderr=subprocess.DEVNULL)
    try:
        for i in range(round(reel.total*30)):
            frame=reel.frame(i/30)
            if frame.size!=(width,height):
                photo=ImageOps.contain(frame,(width,height),Image.Resampling.LANCZOS)
                frame=Image.new('RGB',(width,height),timeline['style']['palette']['background'])
                frame.paste(photo,((width-photo.width)//2,(height-photo.height)//2))
            process.stdin.write(frame.tobytes())
            if i%90==0:print(f'Showcase {timeline["ratio"]}: {i}/{round(reel.total*30)} frames',flush=True)
        process.stdin.close();require(process.wait(timeout=120)==0,'Showcase tour encoding failed.')
    except Exception:
        process.kill();process.wait();raise
    ffmpeg(['-i','reel.mp4','-i',str(wav),'-map','0:v','-map','1:a','-c:v','copy','-c:a','aac','-t',str(reel.total),'assembled.mp4'],root)
    finished=copy.deepcopy(timeline);finished['tracks']['text']=[];finished['tracks']['audio']=[]
    for clip in finished['tracks']['image']:clip['caption']=''
    finished['layout']='showcase-reel';finished['normalize_audio']=True
    finished['style'].update(logo_corner='top-left',logo_size=min(.07,finished['style'].get('logo_size',.07)))
    result=finish_timeline(finished,store,root,width,height)
    result['review_required'].extend(['Verify each line matches its photo and the brand facts','Add a default CTA and contact to Brand profile if wanted'])
    return result
