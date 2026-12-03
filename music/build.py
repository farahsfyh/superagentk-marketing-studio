"""Rebuild the original loop library with Python and FFmpeg."""
import argparse
from array import array
import json
import math
from pathlib import Path
import subprocess
import tempfile
import wave

ROOT = Path(__file__).parent
RATE = 24000
TRACKS = (
    ('soft-keys', 'gentle', 80, (60, 57, 53, 55), (0, 4, 7, 12)),
    ('evening-light', 'gentle', 96, (62, 58, 53, 60), (0, 3, 7, 10)),
    ('bright-steps', 'uplifting', 112, (65, 60, 62, 58), (0, 7, 12, 16)),
    ('open-window', 'uplifting', 120, (55, 59, 60, 62), (0, 4, 12, 19)),
    ('on-the-move', 'energetic', 128, (57, 60, 55, 62), (0, 7, 12, 15)),
    ('forward-motion', 'energetic', 136, (64, 60, 67, 62), (0, 3, 10, 12)),
)


def loop(bpm, roots, voicing, lively):
    step = 30 / bpm
    length = round(RATE * step * 32)
    samples = [0.] * length
    melody = (0, 2, 1, 3, 2, 1, 3, 1)
    for bar, root in enumerate(roots):
        for beat, note in enumerate(melody):
            start = round((bar * 8 + beat) * step * RATE)
            pitch = 440 * 2 ** ((root + voicing[note] - 69) / 12)
            bass = 440 * 2 ** ((root - 24 - 69) / 12)
            for n in range(round(step * RATE)):
                if start + n >= length:
                    break
                t = n / RATE
                envelope = min(t / .014, 1, (step - t) / .035) * math.exp(-3 * t)
                angle = math.tau * pitch * t
                primary = math.sin(angle) + .22 * math.sin(angle * 2) + .08 * math.sin(angle * 3)
                pulse = (math.sin(math.tau * bass * t) * (.11 if beat % 2 == 0 else .045)
                         + .11 * lively * math.sin(math.tau * (50 * t - .25 * math.exp(-22 * t)))
                         * math.exp(-24 * t))
                samples[start + n] += envelope * (.20 * primary + pulse)
    return array('h', (round(sample * 32767) for sample in samples))


def main(ffmpeg):
    index = []
    with tempfile.TemporaryDirectory() as folder:
        wav = Path(folder) / 'loop.wav'
        for name, mood, bpm, roots, voicing in TRACKS:
            file = name + '.ogg'
            samples = loop(bpm, roots, voicing, mood == 'energetic')
            with wave.open(str(wav), 'wb') as output:
                output.setparams((1, 2, RATE, 0, 'NONE', ''))
                output.writeframes(samples.tobytes())
            subprocess.run([ffmpeg, '-v', 'error', '-y', '-i', str(wav), '-c:a', 'libvorbis',
                            '-q:a', '3', str(ROOT / file)], check=True)
            index.append(dict(file=file, mood=mood, bpm=bpm, length=round(len(samples) / RATE, 6),
                              licence='CC0-1.0'))
    (ROOT / 'index.json').write_text(json.dumps(index, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ffmpeg', default='ffmpeg')
    main(parser.parse_args().ffmpeg)
