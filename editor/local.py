"""Loopback editor and dedicated agent workspace listener."""
import argparse
import copy
import re
import json
import math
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

from . import agent_api
from .workspaces import Workspaces, migrate_workspace, provision, update_profile
from .module import render_preview
from .director import Director
from .campaigns import Campaigns, migrate_campaigns
from .content import Content, migrate_content
from .post_queue import PostQueue, migrate_queue
from .timeline import compile_timeline, fonts, MODES, PALETTES
from .template_recipes import load_recipes, public_recipe
from .timeline_render import render_timeline
from .render import probe, ffmpeg, checksum
from .ingest import prepare_video
from .branding import prepare_logo, validate_brand
from .brand_profiles import (EXAMPLE, apply_profile_to_kit, filled, migrate_brand_profiles,
                             profile_from_kit, validate_profile)
from .transcription import LANGUAGES, transcribe_audio
from PIL import Image, ImageOps, ImageFont, UnidentifiedImageError
from .plan import PlanError, object_key, require, validate

STARTER_PREVIEW_FALLBACKS = {'event-recap': 'class-recap'}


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
    def __init__(self, root, *, workspace_id="local"):
        self.workspace_id = workspace_id
        self.upload_lock = threading.Lock()
        self.store = LocalStore(root)
        self.lock = threading.RLock()
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.transcription_pool = ThreadPoolExecutor(max_workers=1)
        self.director = Director(self)
        self.record = self.store.root / 'state.json'
        self.state = json.loads(self.record.read_text(encoding='utf-8')) if self.record.exists() else {'assets': [], 'jobs': []}
        migrate_workspace(self.state, workspace_id)
        self.state.setdefault('projects', {})
        self.state.setdefault('brand_kits', {})
        migrate_brand_profiles(self.state)
        self.state.setdefault('transcriptions', {})
        for task in self.state['transcriptions'].values():
            if task['status'] in ('queued', 'extracting', 'loading_model', 'transcribing'):
                task.update(status='failed', error='Local server stopped. Transcribe again to retry.')
        for asset in self.state['assets']:
            if asset.get('kind') == 'logo' and not asset.get('transparent_key'):
                try:
                    asset.update(prepare_logo(self.store, asset['key']))
                except (OSError, ValueError):
                    asset['background_cleanup'] = 'kept-original'
            if asset.get('kind') == 'footage':
                asset['kind'] = 'video'
            if asset.get('kind') == 'video' and 'duration' not in asset:
                try:
                    info = probe(self.store.path(asset['key']))
                    asset.update(duration=info['duration'], audio=info['audio'])
                except ValueError:
                    asset['unavailable'] = True
            if asset.get('kind') == 'video' and not asset.get('thumbnail') and not asset.get('unavailable'):
                try:
                    thumb_key = asset['key'] + '-thumb.jpg'
                    ffmpeg(['-i', str(self.store.path(asset['key'])), '-vf', 'scale=360:-2', '-frames:v', '1', str(self.store.path(thumb_key))], self.store.root)
                    asset['thumbnail'] = thumb_key
                except ValueError:
                    pass
        for job in self.state['jobs']:
            if job['status'] in ('queued', 'rendering'):
                job.update(status='failed', error='Local server stopped. Submit a new version to retry.')
        migrate_content(self.state)
        migrate_queue(self.state)
        self.post_queue = PostQueue(self)
        self.content = Content(self)
        from .source_templates import migrate
        from .source_content import SourceContent
        migrate(self.state)
        self.source_content = SourceContent(self)
        from .custom_studio import CustomStudio, migrate as migrate_custom
        migrate_custom(self.state)
        self.custom_studio = CustomStudio(self)
        migrate_campaigns(self.state)
        self.campaigns = Campaigns(self)
        self.save()

    def save(self):
        temporary = self.record.with_suffix('.tmp')
        temporary.write_text(json.dumps(self.state, indent=2), encoding='utf-8')
        temporary.replace(self.record)

    def save_settings(self, payload):
        require(isinstance(payload, dict) and type(payload.get('advanced_editor')) is bool,
                'Choose whether to show Advanced edit.')
        with self.lock:
            settings = self.state['settings']
            previous = settings['advanced_editor']
            settings['advanced_editor'] = payload['advanced_editor']
            try:
                self.save()
            except OSError:
                settings['advanced_editor'] = previous
                raise
            return copy.deepcopy(settings)

    def install_template_previews(self, source):
        """Register private rendered examples; never add user media to the repo."""
        source = Path(source).resolve()
        installed = {}
        for recipe in load_recipes():
            name = recipe['id']
            movie, poster = source / (name + '.mp4'), source / (name + '.jpg')
            if not movie.is_file() and not poster.is_file():
                continue
            require(movie.is_file() and poster.is_file(), f'Missing rendered preview file for {name}.')
            installed[name] = movie, poster
        require(installed, 'No recognised template preview pairs found.')
        for movie, _ in installed.values():
            info = probe(movie)
            require(0 < info['duration'] <= 95, 'Invalid template preview length.')
        with self.lock:
            previews = self.state.setdefault('template_previews', {})
            for name, (movie, poster) in installed.items():
                keys = {'video_key': f'local/template-previews/{name}.mp4',
                        'thumbnail_key': f'local/template-previews/{name}.jpg'}
                self.store.upload(keys['video_key'], movie, 'video/mp4')
                self.store.upload(keys['thumbnail_key'], poster, 'image/jpeg')
                previews[name] = keys
            self.save()

    def template_catalog(self, advanced=False):
        with self.lock:
            audience = 'advanced' if advanced else 'starter'
            if not advanced:
                from .source_templates import catalog
                templates = catalog()
            else:
                templates = [public_recipe(recipe) for recipe in load_recipes() if recipe['audience'] == audience]
            previews = self.state.get('template_previews', {})
            for recipe in templates:
                if not advanced:
                    recipe.pop('modes', None)
                ids = [recipe['id']]
                if recipe['id'] in STARTER_PREVIEW_FALLBACKS:
                    ids.append(STARTER_PREVIEW_FALLBACKS[recipe['id']])
                for template_id in ids:
                    entry = previews.get(template_id, {})
                    keys = [entry.get(field) for field in ('video_key', 'thumbnail_key')]
                    if all(key and self.store.path(key).is_file() for key in keys):
                        recipe['preview'] = {'video': '/media/' + keys[0], 'poster': '/media/' + keys[1]}
                        break
            return templates

    def submit(self, plan):
        validate(plan)
        require(plan['workspace_id'] == 'local', 'Use the local workspace.')
        keys = {asset['key'] for asset in self.state['assets']}
        require(all(clip['original_key'] in keys for clip in plan['clips'].values()), 'Upload the selected footage first.')
        require(all(plan['style'][field] in keys for field in ('font_key', 'logo_key')), 'Upload a font and logo first.')
        with self.lock:
            previous = [j for j in self.state['jobs'] if j.get('plan', {}).get('project_id') == plan['project_id'] and j.get('plan', {}).get('version') == plan['version']]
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

    def save_project(self, draft):
        require(isinstance(draft, dict) and re.fullmatch(r'[a-zA-Z0-9_-]{1,80}', draft.get('id', '')), 'Invalid project.')
        with self.lock:
            self.state['projects'][draft['id']] = copy.deepcopy(draft)
            self.save()
        return draft

    def start_transcription(self, payload):
        require(isinstance(payload, dict), 'Choose footage to transcribe.')
        key, language = payload.get('key'), payload.get('language')
        require(isinstance(language,str) and language in LANGUAGES, 'Choose Malay, English or Chinese.')
        with self.lock:
            asset = next((a for a in self.state['assets'] if a['key'] == key), None)
            require(asset and asset['kind'] == 'video' and asset.get('audio'), 'Choose uploaded video with original audio.')
            start, end = payload.get('in', 0), payload.get('out', asset['duration'])
            require(all(type(v) in (int, float) and math.isfinite(v) for v in (start, end)), 'Enter numeric speech boundaries.')
            require(0 <= start < end <= asset['duration'] + .001 and end-start <= 900, 'Choose up to 15 minutes within the source clip.')
            active = [t for t in self.state['transcriptions'].values() if t['status'] in ('queued','extracting','loading_model','transcribing')]
            for task in active:
                if (task['key'],task['language'],task['in'],task['out']) == (key,language,start,end):
                    return copy.deepcopy(task)
            require(len(active) < 8, 'Let the queued transcripts finish before adding more.')
            task = {'id':uuid.uuid4().hex, 'key':key, 'language':language, 'in':start, 'out':end, 'status':'queued'}
            self.state['transcriptions'][task['id']] = task
            self.save()
            self.transcription_pool.submit(self.run_transcription, task)
            return copy.deepcopy(task)

    def run_transcription(self, task):
        def progress(status):
            with self.lock:
                task['status'] = status
                self.save()
        try:
            progress('extracting')
            with tempfile.TemporaryDirectory() as directory:
                audio = Path(directory)/'speech.wav'
                ffmpeg(['-ss',str(task['in']),'-i',str(self.store.path(task['key'])),'-t',str(task['out']-task['in']),
                        '-vn','-ac','1','-ar','16000',str(audio)],directory)
                result = transcribe_audio(audio,task['language'],task['out']-task['in'],progress)
            with self.lock:
                task.update(status='ready',result=result)
                self.save()
        except Exception:
            stage = task['status']
            # Do not leak backend paths, remote errors, or credential-bearing environment values.
            with self.lock:
                task.update(status='failed',error=('The local speech model could not load. Check the transcription installation and the first-download internet connection, then retry.' if stage=='loading_model' else 'No transcript could be completed. Check for clear speech, the selected language and source range, then retry or edit manually.'))
                self.save()

    def save_brand_kit(self, payload):
        require(isinstance(payload,dict) and isinstance(payload.get('draft'),dict),'Choose a project style to save.')
        name=str(payload.get('name','')).strip()
        require(0<len(name)<=100 and not any(ord(c)<32 for c in name),'Name this client brand kit.')
        draft=payload['draft']
        brand=validate_brand(draft.get('brand') or {})
        fields=('font','caption_font','palette','custom_palette','text_preset','font_scale','font_weight','text_shadow',
                'logo','logo_size','logo_opacity','logo_corner','logo_remove_background','caption_highlight')
        settings={field:copy.deepcopy(draft[field]) for field in fields if field in draft}
        # Validate style settings using an uploaded media item, without inventing business facts.
        probe_draft={**draft,'mode':'mix','template':'class-recap','brand':brand}
        compile_timeline(probe_draft,self.state['assets'],for_export=False)
        kit={'id':uuid.uuid4().hex,'name':name,'brand':brand,'settings':settings}
        kit['profile'] = profile_from_kit(kit)
        with self.lock:
            self.state['brand_kits'][kit['id']]=kit
            self.save()
        return kit

    def save_brand_profile(self, payload):
        require(isinstance(payload, dict), 'Choose a brand profile to save.')
        with self.lock:
            kits = self.state['brand_kits']
            workspace_id = payload.get('workspace_id')
            previous = None
            if workspace_id is not None:
                require(isinstance(workspace_id, str) and (workspace_id in kits
                        or workspace_id == self.workspace_id != 'local'), 'Unknown brand profile.')
                previous = kits.get(workspace_id)
            if payload.get('example') is True:
                require(workspace_id is None, 'Load the example as a separate profile.')
                workspace_id = 'example-aitraining2u'
                if workspace_id in kits:
                    return kits[workspace_id]
                profile = validate_profile(EXAMPLE, self.state['assets'])
            else:
                workspace_id = workspace_id or uuid.uuid4().hex
                profile = validate_profile(payload.get('profile'), self.state['assets'])
            kit = copy.deepcopy(previous) if previous else {
                'id': workspace_id, 'name': profile['business_name'], 'brand': {},
                'settings': {'palette': 'midnight', 'font': 'clean', 'caption_font': 'clean', 'logo': ''},
            }
            if previous and previous['name'] == previous['profile'].get('business_name'):
                kit['name'] = profile['business_name']
            apply_profile_to_kit(kit, profile)
            kits[workspace_id] = kit
            try:
                self.save()
            except OSError:
                if previous is None:
                    del kits[workspace_id]
                else:
                    kits[workspace_id] = previous
                raise
            return kit

    def brand_context(self, workspace_id) -> dict:
        """Read only the supplied facts and creative preferences for this workspace."""
        with self.lock:
            kit = self.state['brand_kits'].get(workspace_id)
            require(kit is not None, 'Unknown brand profile.')
            return filled({key: value for key, value in kit['profile'].items()
                           if key != 'approval'})

    def export(self, payload):
        require(isinstance(payload, dict), 'Invalid export request.')
        draft, consent = payload.get('draft'), payload.get('consent', {})
        require(isinstance(draft, dict), 'Choose a project to export.')
        require(isinstance(consent,dict),'Review export permissions.')
        brand=validate_brand(draft.get('brand') or {})
        if brand.get('name') or brand.get('website'):
            require(consent.get('brand') is True,'Confirm this project uses the correct client brand details.')
        require(isinstance(consent, dict) and consent.get('media') is True, 'Confirm permission to use your media and any visible people.')
        require(consent.get('music') is True or not draft.get('music'), 'Confirm permission to use this music.')
        require(consent.get('font') is True or (draft.get('font','clean') in fonts() and draft.get('caption_font',draft.get('font','clean')) in fonts()), 'Confirm permission to use your uploaded fonts.')
        self.save_project(draft)
        with self.lock:
            timeline = compile_timeline(draft, self.state['assets'])
            previous = [j for j in self.state['jobs'] if j.get('timeline', {}).get('project_id') == draft['id']]
            same = next((j for j in reversed(previous) if j['timeline'] == timeline and j['status'] != 'failed'), None)
            if same:
                return same
            job = {'id': uuid.uuid4().hex, 'status': 'queued', 'timeline': timeline, 'name': timeline['name'],
                   'version': len(previous) + 1, 'consent': consent}
            self.state['jobs'].append(job)
            self.save()
            self.pool.submit(self.run, job)
            return job

    def run(self, job):
        try:
            with self.lock:
                job['status'] = 'rendering'
                self.save()
            with tempfile.TemporaryDirectory(prefix='editor-') as directory:
                if 'timeline' in job:
                    rendered = render_timeline(job['timeline'], self.store, Path(directory), 'export')
                    result = {k: v for k, v in rendered.items() if k not in ('path', 'thumbnail')}
                    for source, field, suffix, mime in [('path', 'video_key', '.mp4', 'video/mp4'), ('thumbnail', 'thumbnail_key', '.jpg', 'image/jpeg')]:
                        key = 'local/outputs/' + job['id'] + suffix
                        self.store.upload(key, rendered[source], mime)
                        require(checksum(self.store.path(key)) == checksum(rendered[source]), 'Saved export did not match.')
                        result[field] = key
                else:
                    result = render_preview(job['plan'], job['format'], self.store, Path(directory), job['id'])
            with self.lock:
                job.update(status='ready_for_review', result=result)
                self.save()
        except Exception as error:
            with self.lock:
                job.update(status='failed', error=('This video could not render.' if job.get('content_id')
                                                   else str(error)))
                self.save()


def handler(demo, *, workspaces=None):
    class Handler(BaseHTTPRequestHandler):
        def reply(self, status, value, headers=None):
            body = json.dumps(value).encode()
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Cache-Control', 'no-store')
            for name, content in (headers or {}).items():
                self.send_header(name, content)
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_request(self, code='-', size='-'):
            if workspaces is None:
                super().log_request(code, size)
            else:
                self.log_message('Agent HTTP %s', code)

        def reject_agent_request(self, status, error, headers=None):
            # A small POST may already be in flight. Drain it with a short timeout so
            # closing a socket with unread bytes does not reset the error response.
            if self.command == 'POST' and not self.headers.get('Expect'):
                try:
                    length = int(self.headers.get('Content-Length', '0'))
                    if 0 < length <= 65536:
                        self.connection.settimeout(.25)
                        self.rfile.read(length)
                except (ValueError, OSError):
                    pass
                finally:
                    self.connection.settimeout(30)
            return self.reply(status, {'error': error}, headers)

        def agent_workspace(self):
            selected = workspaces.authenticate(self.headers.get('Authorization', '')) if workspaces else None
            if selected is None:
                self.reject_agent_request(401, 'A valid workspace bearer key is required.', {'WWW-Authenticate': 'Bearer'})
            elif not workspaces.allow(selected.workspace_id):
                self.reject_agent_request(429, 'Workspace rate limit reached.', {'Retry-After': '60'})
            else:
                return selected
            return None

        def agent_error(self, error):
            if isinstance(error, agent_api.Missing):
                return self.reply(404, {'error': 'Resource not found.'})
            if isinstance(error, (Image.DecompressionBombError, UnidentifiedImageError)):
                return self.reply(400, {'error': 'Upload a valid photo of at most 40 megapixels.'})
            if isinstance(error, PlanError):
                return self.reply(400, {'error': str(error)})
            if isinstance(error, (TypeError, ValueError, KeyError, OverflowError, RecursionError)):
                return self.reply(400, {'error': 'The request is invalid.'})
            return self.reply(500, {'error': 'The workspace operation could not be completed.'})

        def do_GET(self):
            route = unquote(urlsplit(self.path).path)
            try:
                require(self.headers.get('Host') == f'127.0.0.1:{self.server.server_port}', 'Open this demo using its 127.0.0.1 address.')
                if workspaces is not None or self.headers.get('Authorization') or route.startswith('/api/agent/'):
                    selected = self.agent_workspace()
                    if selected is None:
                        return
                    try:
                        media = agent_api.MEDIA_ROUTE.fullmatch(route)
                        if media is None:
                            return self.reply(200, agent_api.get(selected, route))
                        return self.send_file(agent_api.media(selected, media), ranged=True)
                    except (ValueError, TypeError, KeyError, OSError, OverflowError, RecursionError, Image.DecompressionBombError) as error:
                        return self.agent_error(error)
                if route == '/api/catalog':
                    return self.reply(200, {'templates': demo.template_catalog()})
                if route == '/api/catalog/legacy':
                    return self.reply(200, {'templates':[public_recipe(r) for r in load_recipes() if r['audience']=='starter']})
                if route == '/api/catalog/advanced':
                    return self.reply(200, {'templates': demo.template_catalog(advanced=True), 'modes': MODES, 'palettes': PALETTES,
                                            'fonts': [{'id': f['id'], 'name': f['name']} for f in fonts().values()],
                                            'transcription_languages': LANGUAGES})
                if route.startswith('/fonts/'):
                    selected_font = fonts().get(route[7:])
                    require(selected_font is not None, 'Unknown font.')
                    path = selected_font['path']
                elif route == '/api/state':
                    with demo.lock:
                        return self.reply(200, {**demo.state, 'publishing_options': demo.post_queue.workspace_options()})
                elif route.startswith('/media/'):
                    key = route[7:]
                    with demo.lock:
                        allowed = {a[field] for a in demo.state['assets'] for field in ('key', 'proxy', 'thumbnail', 'transparent_key') if a.get(field)}
                        for job in demo.state['jobs']:
                            allowed.update(job.get('result', {}).get(k, '') for k in ('video_key', 'thumbnail_key'))
                        for entry in demo.state.get('template_previews', {}).values():
                            allowed.update(entry.values())
                    require(key in allowed, 'Unknown media.')
                    path = demo.store.path(key)
                else:
                    require(route in ('/', '/app.js', '/brand-profile.js', '/content.js', '/campaigns.js', '/custom.js', '/style.css', '/brand-video-studio-logo.png'), 'Unknown page.')
                    path = Path(__file__).parent / 'local_ui' / ('index.html' if route == '/' else route[1:])
                return self.send_file(path, ranged=route.startswith('/media/'))
            except (ValueError, OSError) as error:
                self.reply(404, {'error': str(error)})

        def send_file(self, path, *, ranged):
            size = path.stat().st_size
            start, end = 0, size - 1
            range_header = self.headers.get('Range') if ranged else None
            if range_header:
                match = re.fullmatch(r'bytes=(\d+)-(\d*)', range_header)
                if not match or int(match[1]) >= size:
                    self.send_response(416)
                    self.send_header('Content-Range', f'bytes */{size}')
                    self.end_headers()
                    return
                start = int(match[1])
                end = min(int(match[2]) if match[2] else size - 1, size - 1)
                require(end >= start, 'Invalid media range.')
            self.send_response(206 if range_header else 200)
            self.send_header('Content-Type', mimetypes.guess_type(path.name)[0] or 'application/octet-stream')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Accept-Ranges', 'bytes')
            self.send_header('X-Content-Type-Options', 'nosniff')
            if range_header:
                self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
            self.send_header('Content-Length', str(end - start + 1))
            self.end_headers()
            with path.open('rb') as source:
                source.seek(start)
                remaining = end - start + 1
                while remaining:
                    chunk = source.read(min(remaining, 1024 * 1024))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)

        def do_POST(self):
            try:
                require(self.headers.get('Host') == f'127.0.0.1:{self.server.server_port}', 'Invalid local host.')
                route = urlsplit(self.path)
                if (workspaces is not None or route.path.startswith('/api/agent/')
                        or self.headers.get('Authorization') and route.path != '/api/queue/callback'):
                    self.connection.settimeout(30)
                    return self.agent_post(route)
                if route.path == '/api/queue/callback':
                    try:
                        length = int(self.headers.get('Content-Length', '0'))
                        require(0 < length <= 65536, 'Invalid callback size.')
                        receipt = json.loads(self.rfile.read(length))
                        return self.reply(200, demo.post_queue.callback(self.headers, receipt))
                    except (ValueError, TypeError, KeyError, OSError):
                        return self.reply(400, {'error': 'The posting callback was rejected.'})
                require(self.headers.get('X-Editor-Request') == '1', 'Missing local request header.')
                origin = self.headers.get('Origin')
                require(not origin or origin == 'http://' + self.headers['Host'], 'Cross-origin requests are blocked.')
                length = int(self.headers.get('Content-Length', '0'))
                route = urlsplit(self.path)
                if route.path == '/api/assets':
                    require(0 < length <= 100 * 1024 * 1024, 'Upload a file up to 100 MB.')
                    return self.upload(demo, route, length)
                require(route.path in ('/api/previews', '/api/projects', '/api/exports', '/api/timeline', '/api/brand-kits', '/api/brand-profiles', '/api/transcriptions',
                                       '/api/custom-content', '/api/source-content', '/api/content', '/api/content/approve', '/api/content/rewrite-caption',
                                       '/api/queue/schedule', '/api/queue/unschedule', '/api/queue/delete',
                                       '/api/campaigns', '/api/campaigns/suggest', '/api/campaigns/generate', '/api/campaigns/rule',
                                       '/api/campaigns/dry-run', '/api/settings'), 'Unknown operation.')
                require(0 < length <= 1024 * 1024, 'Plan is too large.')
                plan = json.loads(self.rfile.read(length))
                if route.path.startswith('/api/campaigns'):
                    operation = {'/api/campaigns': demo.campaigns.request,
                                 '/api/campaigns/generate': demo.campaigns.change,
                                 '/api/campaigns/suggest': demo.campaigns.interpret,
                                 '/api/campaigns/rule': demo.campaigns.rule,
                                 '/api/campaigns/dry-run': demo.campaigns.dry_run}[route.path]
                    return self.reply(200, operation(plan))
                if route.path == '/api/custom-content':
                    return self.reply(202, demo.custom_studio.request(plan))
                if route.path == '/api/source-content':
                    return self.reply(202, demo.source_content.request(plan))
                if route.path == '/api/content':
                    return self.reply(202, demo.content.request(plan))
                if route.path == '/api/content/rewrite-caption':
                    return self.reply(200, demo.content.rewrite_caption(plan))
                if route.path == '/api/content/approve':
                    return self.reply(200, demo.content.approve(plan))
                if route.path.startswith('/api/queue/'):
                    return self.reply(200, demo.post_queue.change(plan, route.path.rsplit('/', 1)[1]))
                if route.path == '/api/settings':
                    return self.reply(200, demo.save_settings(plan))
                if route.path == '/api/transcriptions':
                    return self.reply(202, demo.start_transcription(plan))
                if route.path == '/api/brand-profiles':
                    return self.reply(200, demo.save_brand_profile(plan))
                if route.path == '/api/brand-kits':
                    return self.reply(201,demo.save_brand_kit(plan))
                if route.path == '/api/timeline':
                    with demo.lock:
                        return self.reply(200, compile_timeline(plan, demo.state['assets'], for_export=False))
                if route.path == '/api/projects':
                    return self.reply(200, demo.save_project(plan))
                if route.path == '/api/exports':
                    return self.reply(202, demo.export(plan))
                return self.reply(202, demo.submit(plan))
            except (ValueError, TypeError, KeyError, OSError) as error:
                self.reply(400, {'error': str(error)})

        def json_body(self, maximum):
            length = int(self.headers.get('Content-Length', '0'))
            require(0 < length <= maximum, 'Request body size is invalid.')
            raw = self.rfile.read(length)
            require(len(raw) == length, 'The request body was interrupted.')
            return json.loads(raw)

        def agent_post(self, route):
            callback = re.fullmatch(r'/api/agent/callbacks/([a-z][a-z0-9-]{0,47})', route.path)
            if callback and workspaces is not None:
                selected = workspaces.demos.get(callback[1])
                if not selected or not selected.post_queue.callback_authorized(
                        callback[1], self.headers.get('Authorization', '')):
                    return self.reject_agent_request(400, 'The posting callback was rejected.')
                if not workspaces.allow(callback[1]):
                    return self.reject_agent_request(429, 'Workspace rate limit reached.', {'Retry-After': '60'})
                try:
                    receipt = self.json_body(65536)
                    return self.reply(200, selected.post_queue.callback(self.headers, receipt))
                except (ValueError, TypeError, KeyError, OSError, OverflowError, RecursionError):
                    return self.reply(400, {'error': 'The posting callback was rejected.'})
            selected = self.agent_workspace()
            if selected is None:
                return
            try:
                if route.path == '/api/assets':
                    length = int(self.headers.get('Content-Length', '0'))
                    require(0 < length <= agent_api.MAX_PHOTO_BYTES, 'Upload a photo up to 10 MiB.')
                    with selected.upload_lock:
                        return self.upload(selected, route, length, agent=True)
                status, result = agent_api.post(selected, route.path, self.json_body(1024 * 1024))
                return self.reply(status, result)
            except (ValueError, TypeError, KeyError, OSError, OverflowError, RecursionError, Image.DecompressionBombError) as error:
                return self.agent_error(error)

        def upload(self, selected, route, length, *, agent=False):
            name = parse_qs(route.query).get('name', ['upload'])[0]
            suffix = Path(name).suffix.lower()
            require(suffix in ('.mp4', '.mov', '.webm', '.pdf', '.docx', '.xlsx', '.csv', '.txt', '.jpg', '.jpeg', '.png', '.webp', '.ttf', '.otf', '.mp3', '.wav', '.m4a', '.ogg'), 'Use photos, MP4/MOV clips, music or a TTF/OTF font.')
            role = parse_qs(route.query).get('role')
            if agent:
                require(role in (None, ['photo']), 'Agent uploads only accept photos.')
                role = ['photo']
                name = Path(name.replace(chr(92), '/')).name
                require(name and len(name) <= 180 and not any(ord(c) < 32 for c in name), 'Choose a valid photo name.')
                require(len(selected.state['assets']) < agent_api.MAX_AGENT_PHOTOS, 'The workspace photo library is full.')
            if role in (['photo'], ['logo']):
                require(suffix in ('.jpg', '.jpeg', '.png', '.webp'), 'Choose an image.')
            key = 'local/assets/' + uuid.uuid4().hex + suffix
            path = selected.store.path(key)
            path.parent.mkdir(parents=True, exist_ok=True)
            try:
                remaining = length
                with path.open('wb') as target:
                    while remaining:
                        chunk = self.rfile.read(min(remaining, 1024 * 1024))
                        require(chunk, 'Upload was interrupted.')
                        target.write(chunk)
                        remaining -= len(chunk)
                kind = ('document' if suffix in ('.pdf','.docx','.xlsx','.csv','.txt') else 'video' if suffix in ('.mp4', '.mov', '.webm') else 'font' if suffix in ('.ttf', '.otf') else 'audio' if suffix in ('.mp3', '.wav', '.m4a', '.ogg') else 'image')
                if role == ['logo']:
                    kind = 'logo'
                asset = {'key': key, 'name': name[:180], 'kind': kind}
                if kind in ('image', 'logo'):
                    with Image.open(path) as image:
                        if agent:
                            require(not getattr(image, 'is_animated', False), 'Upload a still photo.')
                            expected = {'.jpg': 'JPEG', '.jpeg': 'JPEG', '.png': 'PNG', '.webp': 'WEBP'}
                            require(image.format == expected[suffix], 'Photo bytes must match the filename extension.')
                        require(image.width * image.height <= 40_000_000, 'Use photos smaller than 40 megapixels.')
                        thumb = ImageOps.exif_transpose(image).convert('RGB')
                        asset.update(width=thumb.width, height=thumb.height)
                        thumb.thumbnail((540, 960))
                        preview_key = key + '-thumb.jpg'
                        thumb.save(selected.store.path(preview_key))
                        asset.update(thumbnail=preview_key, proxy=preview_key)
                    if kind == 'logo':
                        asset.update(prepare_logo(selected.store, key))
                elif kind == 'video':
                    asset.update(prepare_video(selected.store, key))
                elif kind == 'document':
                    if suffix in ('.docx','.xlsx'):
                        import zipfile
                        with zipfile.ZipFile(path) as archive:
                            require(sum(i.file_size for i in archive.infolist()) <= 60*1024*1024, 'Document archive is too large.')
                    require(path.stat().st_size <= 20*1024*1024,'Upload a document up to 20 MB.')
                elif kind == 'font':
                    ImageFont.truetype(str(path), 24)
                else:
                    from .render import run
                    details = json.loads(run([os.environ.get('FFPROBE', 'ffprobe'), '-v', 'error', '-show_streams', '-show_format', '-of', 'json', str(path)], path.parent).stdout)
                    require(any(s['codec_type'] == 'audio' for s in details['streams']), 'This file has no audio.')
                    asset['duration'] = float(details['format']['duration'])
                    require(0 < asset['duration'] <= 3600, 'Choose a music track under one hour.')
                with selected.lock:
                    profile = selected.state['brand_kits'][selected.workspace_id]['profile'] if agent else None
                    library = profile.setdefault('photo_library', []) if agent else None
                    selected.state['assets'].append(asset)
                    if agent:
                        library.append({'asset_key': key, 'tags': []})
                    try:
                        selected.save()
                    except OSError:
                        selected.state['assets'].pop()
                        if agent:
                            library.pop()
                        raise
            except Exception:
                path.unlink(missing_ok=True)
                selected.store.path(key + '-thumb.jpg').unlink(missing_ok=True)
                raise
            return self.reply(201, agent_api.photo(asset) if agent else asset)

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--data', type=Path, default=Path('.editor-local'))
    parser.add_argument('--ffmpeg')
    parser.add_argument('--ffprobe')
    parser.add_argument('--custom-samples', type=Path, help='Install the supplied custom video preview locally.')
    parser.add_argument('--source-samples', type=Path, help='Install the seven supplied source template previews locally.')
    parser.add_argument('--template-previews', type=Path, help='Install local template MP4/JPG preview pairs at startup.')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--agent-only', action='store_true', help='Serve only authenticated agent workspace routes.')
    mode.add_argument('--provision-workspace', nargs=3, metavar=('ID', 'PROFILE_JSON', 'PRIVATE_KEY_FILE'))
    mode.add_argument('--workspace-profile', nargs=2, metavar=('ID', 'PROFILE_JSON'))
    args = parser.parse_args()
    if args.template_previews and (args.agent_only or args.provision_workspace or args.workspace_profile):
        parser.error('Install editor previews through the local editor server.')
    for name in ('ffmpeg', 'ffprobe'):
        if getattr(args, name):
            os.environ[name.upper()] = str(Path(getattr(args, name)).resolve())
    if args.provision_workspace:
        identifier, profile_file, key_file = args.provision_workspace
        try:
            provision(args.data, identifier, Path(profile_file), Path(key_file), Demo)
        except (ValueError, TypeError, KeyError, OSError):
            parser.exit(1, 'Workspace setup failed. Check the profile, ID, private key file and data directory.\n')
        print(f'Workspace {identifier} created. Read the one-time key from {Path(key_file).resolve()}.')
        return
    if args.workspace_profile:
        identifier, profile_file = args.workspace_profile
        try:
            update_profile(args.data, identifier, Path(profile_file), Demo)
        except (ValueError, TypeError, KeyError, OSError):
            parser.exit(1, 'Profile update failed. Check the workspace ID and profile JSON.\n')
        print(f'Workspace {identifier} profile updated.')
        return
    workspaces = Workspaces(args.data, Demo) if args.agent_only else None
    if args.agent_only:
        load_recipes()
    demo = None if args.agent_only else Demo(args.data)
    if args.custom_samples:
        demo.custom_studio.install_preview(args.custom_samples)
    if args.source_samples:
        from .source_templates import install_previews
        install_previews(demo, args.source_samples)
    if args.template_previews:
        demo.install_template_previews(args.template_previews)
    instances = workspaces.demos.values() if args.agent_only else [demo]
    server = ThreadingHTTPServer(('127.0.0.1', args.port), handler(demo, workspaces=workspaces))
    print(f'{"Agent API" if args.agent_only else "Local Video Editor"}: http://127.0.0.1:{args.port}', flush=True)
    for instance in instances:
        instance.post_queue.start()
        instance.campaigns.start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        for instance in instances:
            instance.campaigns.close()
            instance.post_queue.close()
            instance.pool.shutdown(wait=True)
            instance.transcription_pool.shutdown(wait=True)


if __name__ == '__main__':
    main()
