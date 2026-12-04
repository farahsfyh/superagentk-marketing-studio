"""Server adapter for the supplied Promo Offer ticket-reveal skill."""
import copy
from datetime import date
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess

from PIL import Image, ImageOps, ImageColor

from .countdown_reel import MONTHS
from .plan import PlanError, require
from .render import ffmpeg
from .timeline import fonts

SKILL=Path(__file__).resolve().parents[1]/'skills/promo-reel/scripts/promo_reel.py'
_ENGINE=None
WEEKDAYS={'en':['MON','TUE','WED','THU','FRI','SAT','SUN'],
          'ms':['ISN','SEL','RAB','KHA','JUM','SAB','AHD'],
          'zh':['周一','周二','周三','周四','周五','周六','周日']}


def engine():
    global _ENGINE
    if _ENGINE is None:
        spec=importlib.util.spec_from_file_location('promo_skill',SKILL)
        module=importlib.util.module_from_spec(spec)
        try:spec.loader.exec_module(module)
        except ImportError as error:
            raise PlanError('Install editor/reel-requirements.txt to render Promo offer.') from error
        _ENGINE=module
    return _ENGINE


def validate_inputs(inputs, language):
    offer=inputs.get('offer','').strip();claim=inputs.get('cta','').strip()
    require(0<len(offer)<=(80 if language=='zh' else 180),
            'Keep the complete offer and conditions within 180 characters (80 Chinese characters).')
    steps=[s.strip() for s in re.split(r';\s*|(?<=[.!?。])\s+',claim) if s.strip()]
    require(0<len(claim)<=(72 if language=='zh' else 144) and 1<=len(steps)<=3
            and all(len(s)<=(32 if language=='zh' else 72) for s in steps),
            'Use one to three short claim steps, separated by semicolons; at most 72 characters per step and 144 total (32/72 for Chinese).')
    try:target=date.fromisoformat(inputs.get('date',''))
    except (TypeError,ValueError) as error:raise PlanError('Choose a valid featured offer date, including its year.') from error
    return offer,target,steps


def amount_from_offer(offer, fallback):
    if re.search(r'\b(?:not|no|bukan|tidak)\b|不是|并非',offer,re.I):return fallback
    tokens=re.findall(r'(?<![\w])(?:(?:up to|from|sehingga|高达)\s+)?(?:\b(?:RM|USD|SGD)\s*\d[\d,]*(?:\.\d{1,2})?|[$€£]\s*\d[\d,]*(?:\.\d{1,2})?|\d+(?:\.\d+)?\s*%)',offer,re.I)
    if len(tokens)==1 and len(tokens[0])<=24:return tokens[0]
    free=re.match(r'^(?:get\s+)?(free|percuma|免费)\b',offer,re.I)
    return free[1] if free else fallback


def recipe_config(plan, brand, inputs):
    language=plan['language'];offer,target,steps=validate_inputs(inputs,language)
    hook,offer_label,date_label,claim_label,fallback,button={
        'en':('Looking for\n*a new offer?*','Offer details','Featured date','How to claim','Offer','Claim offer'),
        'ms':('Mencari\n*tawaran baharu?*','Butiran tawaran','Tarikh','Cara menebus','Tawaran','Tebus tawaran'),
        'zh':('看看这份\n*优惠？*','优惠详情','日期','领取方式','优惠','领取优惠'),
    }[language]
    month=MONTHS[language][target.month-1]
    date_text=f'{target.year}年{target.month}月{target.day}日' if language=='zh' else f'{target.day} {month} {target.year}'
    headline=f'{target.year}年\n*{target.month}月{target.day}日*' if language=='zh' else f'{target.day}\n*{month}* {target.year}'
    short_month=month if language=='zh' else month[:3].upper()
    chip=f'{WEEKDAYS[language][target.weekday()]} {target.day} {short_month}'
    cta=steps[0] if len(steps[0])<=(16 if language=='zh' else 36) else button
    return {'version':1,'asset_keys':[s['asset_key'] for s in plan['scenes']],
            'language':language,'safe_fit':True,'plain_copy':True,'context':dict(inputs),
            'hook':{'kicker':date_text,'headline':hook},
            'offer':{'kicker':offer_label,'label':offer_label,'amount':amount_from_offer(offer,fallback),
                     'condition':offer,'stub':date_label},
            'date':{'kicker':date_label,'headline':headline,'chips':[chip]},
            'claim':{'kicker':'','headline':claim_label,'steps':steps,'cta':cta,'fine':date_text}}


def prepare(timeline, store, root):
    root=Path(root);root.mkdir(parents=True,exist_ok=True)
    cfg=copy.deepcopy(timeline['promo_reel'])
    require(cfg.get('version')==1 and abs(timeline['duration']-15.5)<.001,
            'Regenerate this Promo offer to use the current 15.5-second edit.')
    keys=cfg.pop('asset_keys');require(1<=len(keys)<=4,'Choose one to four promo photos.')
    cfg['images']=[]
    for i,key in enumerate(keys):
        with Image.open(store.path(key)) as source:
            require(source.width*source.height<=40_000_000,'Use photos below 40 megapixels.')
            image=ImageOps.exif_transpose(source).convert('RGB')
            image.thumbnail((2000,2000),Image.Resampling.LANCZOS)
            path=root/f'photo-{i}.png';image.save(path);cfg['images'].append(str(path.resolve()))
    palette=timeline['style']['palette']
    accent=ImageColor.getrgb(palette['accent']);background=ImageColor.getrgb(palette['background'])
    tint=lambda weight:'#'+''.join(f'{round(a*weight+b*(1-weight)):02x}' for a,b in zip(accent,background))
    cfg['theme']={'background':palette['background'],'ink':palette['text'],'sub':palette['text'],
                  'accent':palette['accent'],'card':palette['text'],'on_card':palette['background'],
                  'gold':[tint(.35),tint(.1),tint(.35)]}
    selected=timeline['style']['font']
    if cfg['language']=='zh' or selected not in ('clean','editorial'):
        cfg['font_path']=str(fonts().get(selected,{}).get('path') or store.path(selected))
    path=root/'promo.json';path.write_text(json.dumps(cfg,ensure_ascii=False),encoding='utf-8')
    return engine().Reel(str(path))


def contact_sheet(reel,path):
    sheet=Image.new('RGB',(1280,360),reel.bg)
    for i,t in enumerate((1.8,3.3,4.4,5.2,7.3,8.5,12,15.2)):
        sheet.paste(reel.frame(t).resize((320,180)),((i%4)*320,(i//4)*180))
    sheet.save(path)


def render(timeline,store,root,quality='export'):
    from .timeline_render import finish_timeline
    root=Path(root);reel=prepare(timeline,store,root);contact_sheet(reel,root/'stills.jpg')
    wav=root/'promo-score.wav'
    engine().make_audio(str(wav),len(reel.cfg['claim']['steps']),len(reel.cfg['date']['chips']))
    width,height=timeline['width'],timeline['height']
    if quality=='preview':
        factor=360/min(width,height);width,height=round(width*factor/2)*2,round(height*factor/2)*2
    process=subprocess.Popen([os.getenv('FFMPEG','ffmpeg'),'-y','-loglevel','error','-f','rawvideo','-pix_fmt','rgb24',
                              '-s',f'{width}x{height}','-r','30','-i','-','-an','-c:v','libx264','-preset','veryfast',
                              '-crf','18','-threads','2','-pix_fmt','yuv420p',str(root/'reel.mp4')],
                             stdin=subprocess.PIPE,stderr=subprocess.DEVNULL)
    try:
        for i in range(465):
            frame=reel.frame(i/30)
            if frame.size!=(width,height):
                photo=ImageOps.contain(frame,(width,height),Image.Resampling.LANCZOS)
                frame=Image.new('RGB',(width,height),timeline['style']['palette']['background'])
                frame.paste(photo,((width-photo.width)//2,(height-photo.height)//2))
            process.stdin.write(frame.tobytes())
            if i%90==0:print(f'Promo {timeline["ratio"]}: {i}/465 frames',flush=True)
        process.stdin.close();require(process.wait(timeout=120)==0,'Promo offer encoding failed.')
    except Exception:
        process.kill();process.wait();raise
    ffmpeg(['-i','reel.mp4','-i',str(wav),'-map','0:v','-map','1:a','-c:v','copy','-c:a','aac','-t','15.5','assembled.mp4'],root)
    finished=copy.deepcopy(timeline);finished['tracks']['text']=[];finished['tracks']['audio']=[]
    for clip in finished['tracks']['image']:clip['caption']=''
    finished['layout']='promo-reel';finished['normalize_audio']=True
    finished['style'].update(logo_corner='top-left',logo_size=min(.07,finished['style'].get('logo_size',.07)))
    result=finish_timeline(finished,store,root,width,height)
    result['review_required'].extend(['Verify the exact offer amount and every condition','Verify the date and claim steps'])
    return result
