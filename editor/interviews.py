"""Reviewed transcript -> question-led interview edit, without invented speech."""
import re
from .plan import require
from .transcription import spoken_tokens


def text(value, label, maximum=160):
    require(isinstance(value,str) and len(value)<=maximum and not any(ord(c)<32 for c in value),f'Invalid {label}.')
    return value.strip()


def seconds(value, label):
    import math
    require(type(value) in (int,float) and math.isfinite(value),f'Enter numeric {label}.')
    return value


def parse_captions(value, transcript, duration):
    require(isinstance(value,str) and len(value)<=200000,'Caption rows must be text.')
    words=' '+' '.join(spoken_tokens(transcript))+' '
    result=[]
    for line in value.splitlines():
        if not line.strip():continue
        pieces=[p.strip() for p in line.split('|')]
        require(len(pieces) in (3,4),'Caption rows use start | end | words | optional keyword.')
        try:start,end=float(pieces[0]),float(pieces[1])
        except ValueError:raise ValueError('Caption rows need numeric start/end times.') from None
        seconds(start,'caption start');seconds(end,'caption end')
        require(0<=start<end<=duration+.001,'Caption times must fit inside the answer, relative to speech start.')
        phrase=text(pieces[2],'caption',80)
        tokens=spoken_tokens(phrase)
        limit=24 if re.search(r'[\u3400-\u9fff]',phrase) else 4
        require(1<=len(tokens)<=limit,'Use up to four spoken words or 24 Chinese characters per caption row.')
        require(' '+' '.join(tokens)+' ' in words,'Caption words must occur in the reviewed transcript.')
        require(not result or start>=result[-1]['end'],'Caption rows must be in order without overlap.')
        keyword=pieces[3] if len(pieces)==4 else ''
        require(not keyword or keyword.casefold() in tokens,'Highlight one word already in that caption.')
        result.append({'start':start,'end':end,'text':phrase,'highlight':keyword})
    return result


def build_interview(timeline, draft, by_key, for_export):
    interview=draft.get('interview',{})
    require(isinstance(interview,dict),'Set up the interview edit first.')
    questions=interview.get('questions',[]);answers=interview.get('answers',[])
    require(isinstance(questions,list) and 1<=len(questions)<=12,'Add one to twelve questions.')
    require(isinstance(answers,list) and 1<=len(answers)<=40,'Add at least one reviewed answer.')
    question_map={}
    for q in questions:
        require(isinstance(q,dict) and isinstance(q.get('id'),str) and q['id'] not in question_map,'Questions need unique IDs.')
        question_map[q['id']]=text(q.get('text',''),'question',120)
        require(question_map[q['id']],'Write every question shown on screen.')
    validated=[]
    for index,answer in enumerate(answers):
        require(isinstance(answer,dict),'Invalid answer.')
        key=answer.get('key');source=by_key.get(key)
        require(key in {m['key'] for m in draft['media']} and source and source['kind']=='video' and source.get('audio'),'Interview answers need uploaded clips with original audio.')
        require(answer.get('question') in question_map,'Assign every answer to a question.')
        start=seconds(answer.get('in'),'speech start');end=seconds(answer.get('out'),'speech end')
        require(0<=start<end<=source['duration']+.001,'Speech boundaries must fit the source clip.')
        from .transcription import validate_source
        validate_source(answer,key,start,end)
        transcript=text(answer.get('transcript',''),'transcript',2000)
        role=text(answer.get('role',''),'speaker role',100)
        name=text(answer.get('name',''),'speaker name',100)
        company=text(answer.get('company',''),'speaker company',100)
        require(transcript and role,'Add the verbatim answer and confirmed speaker role.')
        captions=parse_captions(answer.get('captions',''),transcript,end-start)
        subtitles=interview.get('subtitles',True)
        require(type(subtitles) is bool,'Choose whether captions are included.')
        if for_export:
            require(answer.get('reviewed') is True,'Review each transcript, word boundary and caption timing before export.')
            require(not subtitles or captions,'Add timed caption rows or turn interview captions off explicitly.')
        focus=answer.get('focus',.5)
        require(type(focus) in (int,float) and 0<=focus<=1,'Choose a valid speaker framing position.')
        validated.append({**answer,'key':key,'source':source,'in':start,'out':end,'transcript':transcript,'role':role,'name':name,'company':company,'captions':captions,'focus':focus,'index':index})
    require(not for_export or len({a['key'] for a in validated})>=2,'Interview reel needs at least two source interviews; use a regular clip template for one talking head.')
    # Names are shown consistently: a single unknown name switches every shot to role-only.
    show_names=interview.get('show_names') is True and all(a['name'] and a.get('name_confirmed') is True for a in validated)
    clips=[];overlays=[];cursor=0;ordered=[];cards=[]
    def card(ident,start,duration):
        return {'id':ident,'key':None,'kind':'card','start':start,'duration':duration,'in':0,'out':duration,
                'audio':False,'transition':{'type':'cut','seconds':0},'effects':[],'caption':''}
    if draft.get('title','').strip():
        cards.append(card('intro',0,1.5));overlays.append({'text':draft['title'].strip(),'start':0,'end':1.5,'position':'poster'});cursor=1.5
    for q in questions:
        group=[a for a in validated if a['question']==q['id']]
        if not group:continue
        question_start=cursor
        for answer in group:
            start=max(0,answer['in']-.08);end=min(answer['source']['duration'],answer['out']+.08)
            length=round((end-start)*30)/30
            pad=answer['in']-start
            speaker_card=' · '.join(p for p in [answer['name'],answer['role'],answer['company']] if p) if show_names else answer['role']
            clip={'id':answer.get('id') or f'answer-{answer["index"]}','key':answer['key'],'kind':'video','start':round(cursor,6),'duration':length,
                  'in':start,'out':min(end,start+length),'audio':True,'transition':{'type':'cut','seconds':0},'effects':[],
                  'caption':'','focus_x':answer['focus'],'focus_y':.42,'interview':True}
            if answer['source'].get('render_key'):clip['render_key']=answer['source']['render_key']
            clips.append(clip)
            overlays.append({'text':speaker_card,'start':cursor,'end':cursor+min(3,length),'position':'speaker'})
            if interview.get('subtitles',True):
                for caption in answer['captions']:
                    overlays.append({'text':caption['text'],'start':cursor+pad+caption['start'],
                                     'end':min(cursor+length,cursor+pad+caption['end']),'position':'caption','highlight':caption['highlight']})
            ordered.append({**{k:answer[k] for k in ('transcript','role','name','company')},'attribution':speaker_card})
            cursor+=length
        overlays.append({'text':question_map[q['id']],'start':question_start,'end':min(cursor,question_start+2),'position':'question'})
    if draft.get('cta','').strip() or (draft.get('brand') or {}).get('website'):
        cards.append(card('endcard',cursor,3));cursor+=3
    require(cursor<=draft.get('duration',60)+.04,'Selected answers exceed your maximum length. Shorten the paper edit.')
    require(not for_export or cursor>=5,'Add at least five seconds of selected answers.')
    # Reuse confirmed project cards, never invent course/client claims.
    if draft.get('cta','').strip():overlays.append({'text':draft['cta'].strip(),'start':max(0,cursor-3),'end':cursor,'position':'endcard'})
    brand=draft.get('brand') or {}
    if brand.get('website'):overlays.append({'text':brand['website'],'start':max(0,cursor-3),'end':cursor,'position':'footer'})
    timeline.update(duration=round(cursor,6),interview=True,attribution='names-and-roles' if show_names else 'roles-only',
                    verification={'transcripts':'user-reviewed' if all(a.get('reviewed') is True for a in validated) else 'pending-review','caption_timing':'user-reviewed' if for_export else 'pending-review','automatic_asr':any(a.get('transcription_source',{}).get('engine')=='faster-whisper' for a in validated),'render_retranscription':False})
    timeline['tracks']['video']=clips;timeline['tracks']['image']=cards;timeline['tracks']['text']=overlays
    for track in timeline['tracks']['audio']:track.update(duration=cursor,volume=.14,duck=True)
    caption_rows=sorted((o for o in overlays if o['position']=='caption'),key=lambda o:o['start'])
    def clock(t):
        ms=round(t*1000);return f'{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}'
    timeline['captions_srt']='\n\n'.join(f'{i+1}\n{clock(c["start"])} --> {clock(c["end"])}\n{c["text"]}' for i,c in enumerate(caption_rows))
    hook=draft.get('title','').strip()
    if not hook or len(hook)>140:hook='Different voices. Shared perspectives.'
    paragraphs=[hook]+[f'“{a["transcript"]}”\n— {a["attribution"]}' for a in ordered]
    paragraphs += [v for v in (draft.get('cta','').strip(),brand.get('website','')) if v]
    paragraphs.append('#Interview #RealVoices #Stories #Perspectives #Feedback #Conversations')
    timeline['social_caption']='\n\n'.join(paragraphs)
    return timeline
