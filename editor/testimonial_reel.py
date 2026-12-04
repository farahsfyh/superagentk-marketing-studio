"""Server adapter for the supplied Testimonial Quotes quote skill."""
import copy
import importlib.util
import json
import math
import re
import os
from pathlib import Path
import subprocess

from PIL import Image, ImageOps

from .plan import PlanError, require
from .render import ffmpeg
from .timeline import fonts

SKILL=Path(__file__).resolve().parents[1]/'skills/testimonial-reel/scripts/testimonial_reel.py'
_ENGINE=None


def engine():
    global _ENGINE
    if _ENGINE is None:
        spec=importlib.util.spec_from_file_location('testimonial_skill',SKILL)
        module=importlib.util.module_from_spec(spec)
        try:spec.loader.exec_module(module)
        except ImportError as error:
            raise PlanError('Install editor/reel-requirements.txt to render Testimonial quotes.') from error
        _ENGINE=module
    return _ENGINE


def validate_inputs(inputs):
    quotes=[]
    for i in range(1,4):
        value=inputs.get(f'quote_{i}','').strip();by=inputs.get(f'by_{i}','').strip()
        require(isinstance(value,str) and len(value)<=300 and len(value.split())<=30
                and len(re.findall(r'[\u3400-\u9fff]',value))<=90,
                'Use a genuine quote of at most 30 words, 300 characters (90 Chinese characters). Ask its author for a shorter version; quotes are never trimmed.')
        require(len(by)<=60,'Keep each supplied name or role within 60 characters.')
        require(not by or value,'Add a quote before its attribution.')
        if value:quotes.append({'text':value,'by':by})
    require(inputs.get('quote_1','').strip(),'Enter the first genuine customer quote.')
    return quotes


def segments(inputs):
    quotes=validate_inputs(inputs);result=[('intro',None,2.5)];cursor=75
    for i,q in enumerate(quotes):
        count=len(re.findall(r'[^\s\u3400-\u9fff]+',q['text']))+len(re.findall(r'[\u3400-\u9fff]',q['text']))/2
        beats=max(10,math.ceil((3.8+count*.33)/.625))
        end=round((cursor/30+beats*.625)*30);result.append(('quote',i,(end-cursor)/30));cursor=end
    end=round((cursor/30+3.75)*30);result.append(('end',None,(end-cursor)/30))
    require(sum(s[2] for s in result)<=90,'These quotes need more than 90 seconds. Obtain shorter genuine quotes or use fewer quotes.')
    return result


def recipe_config(plan,brand,inputs):
    quotes=validate_inputs(inputs);keys=[s['asset_key'] for s in plan['scenes']]
    require(1<=len(keys)<=len(quotes),'Choose one photo per quote, or fewer photos to reuse in order.')
    language=plan['language']
    return {'version':1,'asset_keys':keys,'quotes':quotes,'segments':segments(inputs),'safe_fit':True,
            'language':language,'title':{'en':'In their words','ms':'Kata mereka','zh':'他们的心声'}[language],
            'default_by':{'en':'Customer','ms':'Pelanggan','zh':'客户'}[language],
            'brand_profile':{k:copy.deepcopy(brand[k]) for k in ('business_name','default_cta','contact','claims') if k in brand}}


def prepare(timeline, store, root):
    root=Path(root);root.mkdir(parents=True,exist_ok=True)
    cfg=copy.deepcopy(timeline['testimonial_reel'])
    require(cfg.get('version')==1,'Regenerate this testimonial with the current quote skill.')
    require(abs(sum(s[2] for s in cfg['segments'])-timeline['duration'])<.001,'Testimonial duration must match the complete quotes.')
    cfg['photos']=[]
    for i,key in enumerate(cfg.pop('asset_keys')):
        with Image.open(store.path(key)) as source:
            require(source.width*source.height<=40_000_000,'Use photos below 40 megapixels.')
            image=ImageOps.exif_transpose(source).convert('RGB');image.thumbnail((2000,2000),Image.Resampling.LANCZOS)
            path=root/f'photo-{i}.png';image.save(path);cfg['photos'].append({'file':str(path.resolve())})
    palette=timeline['style']['palette'];cfg['brand_profile']['colours']={**palette,'accent_2':palette['accent']}
    cfg['brand_profile']['font']='Editorial serif' if timeline['style']['font']=='editorial' else 'Clean sans'
    if timeline['style'].get('logo'):cfg['brand_profile']['logo']=str(store.path(timeline['style']['logo']))
    selected=timeline['style']['font']
    if re.search(r'[\u3400-\u9fff]',str(cfg['quotes'])):
        require('cjk' in fonts(),'Install a Chinese font to display the original Chinese quote.')
        selected='cjk'
    if cfg['language']=='zh' or selected not in ('clean','editorial'):
        cfg['font_path']=str(fonts().get(selected,{}).get('path') or store.path(selected))
    path=root/'testimonial.json';path.write_text(json.dumps(cfg,ensure_ascii=False),encoding='utf-8')
    return engine().Reel(str(path))


def contact_sheet(reel,path):
    import math
    sheet=Image.new('RGB',(1280,180*math.ceil(len(reel.segs)/4)),reel.bg)
    for i,(start,seg) in enumerate(zip(reel.starts,reel.segs)):
        sheet.paste(reel.frame(start+seg[2]*.9).resize((320,180)),((i%4)*320,(i//4)*180))
    sheet.save(path)


def render(timeline,store,root,quality='export'):
    from .timeline_render import finish_timeline
    root=Path(root);reel=prepare(timeline,store,root);contact_sheet(reel,root/'stills.jpg')
    wav=root/'testimonial-score.wav'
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
            if i%90==0:print(f'Testimonial {timeline["ratio"]}: {i}/{round(reel.total*30)} frames',flush=True)
        process.stdin.close();require(process.wait(timeout=120)==0,'Testimonial quotes encoding failed.')
    except Exception:
        process.kill();process.wait();raise
    ffmpeg(['-i','reel.mp4','-i',str(wav),'-map','0:v','-map','1:a','-c:v','copy','-c:a','aac','-t',str(reel.total),'assembled.mp4'],root)
    finished=copy.deepcopy(timeline);finished['tracks']['text']=[];finished['tracks']['audio']=[]
    for clip in finished['tracks']['image']:clip['caption']=''
    finished['layout']='testimonial-reel';finished['normalize_audio']=True
    finished['style']['logo']=None
    result=finish_timeline(finished,store,root,width,height)
    result['review_required'].extend(['Check every quote and supplied attribution word for word','Confirm the person in each photo is the quote author, or use product/place photos','Add a default CTA or contact to Brand profile if wanted'])
    return result
