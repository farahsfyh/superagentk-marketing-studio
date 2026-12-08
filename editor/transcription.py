"""Local Whisper adapter. Speech stays on the operator's machine."""
import math
import os
import re
import threading
from .plan import require

LANGUAGES = {'ms': 'Malay', 'en': 'English', 'zh': 'Chinese (Mandarin)'}
_model = None
_model_lock = threading.Lock()


def spoken_tokens(value):
    # Chinese characters need boundaries even when the transcript has no spaces.
    return re.findall(r'[\u3400-\u9fff]|[^\W_\u3400-\u9fff]+', value.casefold())


def join_words(words):
    return re.sub(r'(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff，。！？、])', '', ' '.join(words)).strip()


def caption_rows(cues):
    return '\n'.join(f"{c['start']:.3f} | {c['end']:.3f} | {c['text']}" for c in cues)


def timed_cues(segments, duration):
    """Group recognised word timestamps, never invent proportional timings."""
    cues = []
    for segment in segments:
        words = list(segment.words or [])
        if not words:
            continue
        group = []
        def flush():
            if not group:
                return
            start = max(0, float(group[0].start), cues[-1]['end'] if cues else 0)
            end = min(duration, float(group[-1].end))
            value = join_words([w.word.strip().replace('|', ' ').replace('\n', ' ') for w in group])
            if value and math.isfinite(start) and math.isfinite(end) and end > start:
                cues.append({'start': round(start, 3), 'end': round(end, 3), 'text': value})
            group.clear()
        for word in words:
            if group and (sum(len(spoken_tokens(w.word)) for w in group) + len(spoken_tokens(word.word)) > 4
                          or word.start - group[-1].end > .5 or word.end - group[0].start > 2.5):
                flush()
            group.append(word)
            if re.search(r'[.!?。！？]$', word.word.strip()):
                flush()
        flush()
    return cues


def transcribe_audio(path, language, duration, progress=lambda status: None):
    require(language in LANGUAGES, 'Choose Malay, English or Chinese.')
    progress('loading_model')
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        raise ValueError('Install editor/transcription-requirements.txt on the local server, then retry.') from None
    global _model
    with _model_lock:
        if _model is None:
            progress('loading_model')
            # A host can provision a larger multilingual model or a local model directory.
            _model = WhisperModel(os.environ.get('EDITOR_WHISPER_MODEL', 'small'), device='cpu',
                                  compute_type='int8', cpu_threads=4)
    progress('transcribing')
    segments, info = _model.transcribe(str(path), language=language, task='transcribe',
                                     word_timestamps=True, vad_filter=True, beam_size=5,
                                     condition_on_previous_text=False)
    cues = timed_cues(segments, duration)
    require(cues, 'No clear speech was detected. Check the selected range and language, or enter the transcript manually.')
    return {'language': language, 'text': join_words([c['text'] for c in cues]), 'cues': cues,
            'captions': caption_rows(cues), 'reviewed': False, 'engine': 'faster-whisper',
            'model': os.environ.get('EDITOR_WHISPER_MODEL', 'small')}


def source_captions(timeline, draft, assets, for_export):
    """Place corrected, timed source captions on template clips, without stretching."""
    from .interviews import parse_captions
    transcripts = draft.get('transcripts', {})
    require(isinstance(transcripts, dict), 'Invalid project transcripts.')
    for clip in timeline['tracks']['video']:
        target = transcripts.get(clip['key'])
        require(target is None or isinstance(target,dict), 'Invalid source transcript.')
        if not target or target.get('enabled') is not True:
            continue
        start, end = target.get('in'), target.get('out')
        require(all(type(v) in (int, float) and math.isfinite(v) for v in (start,end)), 'Set the transcript speech range.')
        require(0 <= start < end <= assets[clip['key']]['duration']+.001, 'Transcript speech range exceeds its source.')
        require(not for_export or target.get('reviewed') is True, 'Review the transcript and caption timings before export.')
        validate_source(target, clip['key'], start, end)
        cues = target.get('cues', [])
        require(isinstance(cues,list) and len(cues)<=6000 and all(isinstance(c,dict) for c in cues), 'Invalid transcript rows.')
        text = target.get('transcript','')
        require(isinstance(text,str) and len(text)<=100000, 'Transcript is too long.')
        rows = parse_captions(caption_rows(cues),text,end-start)
        for cue in rows:
            cue_start = clip['start'] + start + cue['start'] - clip['in']
            cue_end = clip['start'] + start + cue['end'] - clip['in']
            left, right = max(clip['start'],cue_start), min(clip['start']+clip['duration'],clip['start']+clip['out']-clip['in'],cue_end)
            if left < right:
                timeline['tracks']['text'].append({'text':cue['text'],'start':left,'end':right,'position':'timed-caption'})


def validate_source(target, key, start, end):
    source = target.get('transcription_source')
    require(source is None or isinstance(source,dict), 'Invalid transcription source.')
    if source:
        require(isinstance(source,dict) and source.get('key') == key and source.get('in') == start and source.get('out') == end,
                'The source or speech range changed. Transcribe again, or switch to a manual transcript.')


def word_transcript(path,language):
 from . import transcription
 from faster_whisper import WhisperModel
 with transcription._model_lock:
  if transcription._model is None:transcription._model=WhisperModel(os.getenv('EDITOR_WHISPER_MODEL','small'),device='cpu',compute_type='int8',cpu_threads=4)
 segments,_=transcription._model.transcribe(str(path),language=language if language!='bilingual' else None,word_timestamps=True,vad_filter=True,condition_on_previous_text=False)
 words=[]
 for segment in segments:
  for word in segment.words or []:
   if word.word.strip():words.append({'w':word.word.strip(),'t':round(word.start,3),'end':round(word.end,3)})
 require(words,'No clear speech was detected. Choose the matching language or another clip.')
 return words
