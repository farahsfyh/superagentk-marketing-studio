"""Loopback-only, single-user demo. Run with python -m editor.local."""
import argparse
import json
import mimetypes
import os
import shutil
import tempfile
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs, unquote

from .module import render_preview
from .plan import object_key, require, validate


class LocalStore:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def path(self, key):
        require(object_key(key), 'Invalid asset key.')
        path = (self.root / key).resolve()
        require(path.is_relative_to(self.root), 'Asset is outside this workspace.')
        return path

    def download(self, key, destination):
        shutil.copyfile(self.path(key), destination)

    def upload(self, key, source, mime):
        path = self.path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, path)


class Demo:
    def __init__(self, root):
        self.store = LocalStore(root)
        self.lock = threading.RLock()
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.record = self.store.root / 'state.json'
        self.state = json.loads(self.record.read_text()) if self.record.exists() else {'assets': [], 'jobs': []}
        for job in self.state['jobs']:
            if job['status'] in ('queued', 'rendering'):
                job.update(status='failed', error='Local server stopped. Submit a new version to retry.')
        self.save()

    def save(self):
        temporary = self.record.with_suffix('.tmp')
        temporary.write_text(json.dumps(self.state, indent=2), encoding='utf-8')
        temporary.replace(self.record)

    def submit(self, plan):
        validate(plan)
        require(plan['workspace_id'] == 'local', 'Use the local workspace.')
        keys = {asset['key'] for asset in self.state['assets']}
        require(all(clip['original_key'] in keys for clip in plan['clips'].values()), 'Upload the selected footage first.')
        require(all(plan['style'][field] in keys for field in ('font_key', 'logo_key')), 'Upload a font and logo first.')
        with self.lock:
            previous = [j for j in self.state['jobs'] if j['plan']['project_id'] == plan['project_id'] and j['plan']['version'] == plan['version']]
            if previous:
                require(previous[0]['plan'] == plan, 'This version is saved. Increase the version number to change it.')
                return previous
            jobs = []
            for fmt in plan['formats']:
                job = {'id': uuid.uuid4().hex, 'format': fmt, 'status': 'queued', 'plan': plan}
                self.state['jobs'].append(job)
                jobs.append(job)
            self.save()
            for job in jobs:
                self.pool.submit(self.run, job)
            return jobs

    def run(self, job):
        try:
            with self.lock:
                job['status'] = 'rendering'
                self.save()
            with tempfile.TemporaryDirectory(prefix='editor-') as directory:
                result = render_preview(job['plan'], job['format'], self.store, Path(directory), job['id'])
            with self.lock:
                job.update(status='ready_for_review', result=result)
                self.save()
        except Exception as error:
            with self.lock:
                job.update(status='failed', error=str(error))
                self.save()


def handler(demo):
    class Handler(BaseHTTPRequestHandler):
        def reply(self, status, value):
            body = json.dumps(value).encode()
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            route = unquote(urlsplit(self.path).path)
            try:
                require(self.headers.get('Host') == f'127.0.0.1:{self.server.server_port}', 'Open this demo using its 127.0.0.1 address.')
                if route == '/api/state':
                    with demo.lock:
                        return self.reply(200, demo.state)
                if route.startswith('/media/'):
                    key = route[7:]
                    with demo.lock:
                        allowed = {a['key'] for a in demo.state['assets']}
                        for job in demo.state['jobs']:
                            allowed.update(job.get('result', {}).get(k, '') for k in ('video_key', 'thumbnail_key'))
                    require(key in allowed, 'Unknown media.')
                    path = demo.store.path(key)
                else:
                    require(route in ('/', '/app.js', '/style.css'), 'Unknown page.')
                    path = Path(__file__).parent / 'local_ui' / ('index.html' if route == '/' else route[1:])
                self.send_response(200)
                self.send_header('Content-Type', mimetypes.guess_type(path.name)[0] or 'application/octet-stream')
                self.send_header('Content-Length', str(path.stat().st_size))
                self.end_headers()
                with path.open('rb') as source:
                    shutil.copyfileobj(source, self.wfile)
            except (ValueError, OSError) as error:
                self.reply(404, {'error': str(error)})

        def do_POST(self):
            try:
                require(self.headers.get('Host') == f'127.0.0.1:{self.server.server_port}', 'Invalid local host.')
                require(self.headers.get('X-Editor-Request') == '1', 'Missing local request header.')
                origin = self.headers.get('Origin')
                require(not origin or origin == 'http://' + self.headers['Host'], 'Cross-origin requests are blocked.')
                length = int(self.headers.get('Content-Length', '0'))
                route = urlsplit(self.path)
                if route.path == '/api/assets':
                    require(0 < length <= 100 * 1024 * 1024, 'Upload a file up to 100 MB.')
                    name = parse_qs(route.query).get('name', ['upload'])[0]
                    suffix = Path(name).suffix.lower()
                    require(suffix in ('.mp4', '.mov', '.png', '.ttf', '.otf'), 'Use MP4, MOV, PNG, TTF or OTF.')
                    key = 'local/assets/' + uuid.uuid4().hex + suffix
                    path = demo.store.path(key)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    remaining = length
                    with path.open('wb') as target:
                        while remaining:
                            chunk = self.rfile.read(min(remaining, 1024 * 1024))
                            require(chunk, 'Upload was interrupted.')
                            target.write(chunk)
                            remaining -= len(chunk)
                    asset = {'key': key, 'name': name, 'kind': 'footage' if suffix in ('.mp4', '.mov') else 'logo' if suffix == '.png' else 'font'}
                    with demo.lock:
                        demo.state['assets'].append(asset)
                        demo.save()
                    return self.reply(201, asset)
                require(route.path == '/api/previews', 'Unknown operation.')
                require(0 < length <= 1024 * 1024, 'Plan is too large.')
                plan = json.loads(self.rfile.read(length))
                return self.reply(202, demo.submit(plan))
            except (ValueError, TypeError, KeyError, OSError) as error:
                self.reply(400, {'error': str(error)})

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--data', type=Path, default=Path('.editor-local'))
    parser.add_argument('--ffmpeg')
    parser.add_argument('--ffprobe')
    args = parser.parse_args()
    for name in ('ffmpeg', 'ffprobe'):
        if getattr(args, name):
            os.environ[name.upper()] = getattr(args, name)
    demo = Demo(args.data)
    server = ThreadingHTTPServer(('127.0.0.1', args.port), handler(demo))
    print(f'Local Video Editor: http://127.0.0.1:{args.port}', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        demo.pool.shutdown(wait=True)


if __name__ == '__main__':
    main()
