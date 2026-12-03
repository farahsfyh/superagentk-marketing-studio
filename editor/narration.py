"""Synthesize scene headlines and align their display with the spoken audio."""
from pathlib import Path
from tempfile import TemporaryDirectory
import wave

from providers.tts import RATE, adapter

from .plan import require


def render(store, item_id, plan, *, intro=0, outro=None):
    voice = adapter()
    duration = plan['scenes'][-1]['out']
    outro = duration if outro is None else outro
    pcm = bytearray(round(duration * RATE) * 2)
    subtitles = []
    with TemporaryDirectory(dir=store.root) as folder:
        root = Path(folder)
        for index, scene in enumerate(plan['scenes']):
            headline = scene['headline']
            if not headline:
                continue
            wav = root / f'scene-{index}.wav'
            voice.speak(headline, plan['language'], wav)
            with wave.open(str(wav), 'rb') as audio:
                require((audio.getframerate(), audio.getnchannels(), audio.getsampwidth()) == (RATE, 1, 2),
                        'Narration format is incompatible.')
                spoken = audio.readframes(audio.getnframes())
            start = round(max(scene['in'], intro) * RATE)
            end = start + len(spoken) // 2
            require(end <= round(min(scene['out'], outro) * RATE),
                    'Narration exceeds a scene. Use shorter headlines or a longer video.')
            pcm[start * 2:end * 2] = spoken
            subtitles.append({'position': 'story-headline', 'text': headline,
                              'start': start / RATE, 'end': end / RATE})
        output = root / 'narration.wav'
        with wave.open(str(output), 'wb') as audio:
            audio.setparams((1, 2, RATE, 0, 'NONE', ''))
            audio.writeframes(pcm)
        key = f'local/narration/{item_id}.wav'
        store.upload(key, output, 'audio/wav')
    return key, subtitles
