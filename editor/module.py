"""Host-independent preview rendering boundary for future SuperAgentK embedding."""
from pathlib import Path
from typing import Protocol

from .plan import validate, require
from .render import render, checksum


class AssetStore(Protocol):
    def download(self, key: str, destination: Path): ...
    def upload(self, key: str, source: Path, mime: str): ...


def render_preview(plan, format_name, store: AssetStore, scratch: Path, job_id: str):
    validate(plan)
    require(format_name in plan['formats'], 'Format is not in this plan.')
    require(job_id.isalnum(), 'Invalid job ID.')
    keys = {plan['style']['font_key'], plan['style']['logo_key']}
    keys.update(clip['original_key'] for clip in plan['clips'].values())
    require(all(key.startswith(plan['workspace_id'] + '/') for key in keys), 'Assets must belong to this workspace.')
    scratch.mkdir(parents=True, exist_ok=True)
    files = {}
    for index, key in enumerate(sorted(keys)):
        path = scratch / ('input-' + str(index) + Path(key).suffix)
        store.download(key, path)
        files[key] = path
    result = render(plan, files, scratch / 'render', format_name, 'preview')
    prefix = f"{plan['workspace_id']}/outputs/{job_id}"
    output = {}
    for label, mime, suffix in [('path', 'video/mp4', '.mp4'), ('thumbnail', 'image/jpeg', '.jpg')]:
        key = prefix + suffix
        store.upload(key, result[label], mime)
        verified = scratch / ('verified' + suffix)
        store.download(key, verified)
        require(checksum(verified) == checksum(result[label]), 'Published media checksum did not match.')
        output['video_key' if label == 'path' else 'thumbnail_key'] = key
    output.update({key: value for key, value in result.items() if key not in ('path', 'thumbnail')})
    output['status'] = 'ready_for_review'
    return output
