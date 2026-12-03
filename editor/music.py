"""Select an original, licensed music loop and install it in private storage."""
import json
from pathlib import Path

from .plan import require

LIBRARY = Path(__file__).resolve().parents[1] / 'music'


def choose(mood, previous):
    tracks = json.loads((LIBRARY / 'index.json').read_text(encoding='utf-8'))
    track = next((track for track in tracks if track['mood'] == mood
                  and track['file'] != previous), None)
    require(track, 'No licensed music is available for this mood.')
    return track


def install(store, track):
    file = track['file']
    key = 'local/music/' + file
    if not store.path(key).is_file():
        store.upload(key, LIBRARY / file, 'audio/ogg')
    return key
