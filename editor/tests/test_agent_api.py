import io
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from PIL import Image

from editor import agent_api
from editor.local import Demo, handler
from editor.plan import PlanError
from editor.workspaces import REGISTRY, Workspaces, provision, update_profile
from providers.llm import ModelError


class QuietServer(ThreadingHTTPServer):
    def finish_request(self, request, address):
        self.RequestHandlerClass.log_message = lambda *args: None
        super().finish_request(request, address)


class AgentAPITest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.store = self.root / 'data'
        env = patch.dict(os.environ, {'AUTOPILOT_TEXT_PROVIDER': 'mock', 'AUTOPILOT_VISION_PROVIDER': 'mock',
                                      'EDITOR_PUBLISHER_CONFIG': ''})
        env.start()
        self.addCleanup(env.stop)
        self.keys = {}
        for name in ('orchid', 'lotus'):
            profile = self.root / (name + '.json')
            profile.write_text(json.dumps({'business_name': name.title() + ' Studio',
                                          'one_line_description': 'Ceramics workshops',
                                          'languages': ['en'], 'default_cta': 'See our studio'}),
                               encoding='utf-8')
            secret = self.root / (name + '.machine-key')
            provision(self.store, name, profile, secret, Demo)
            self.keys[name] = secret.read_text(encoding='ascii').strip()
        self.tick = 0
        self.directory = Workspaces(self.store, Demo, now=lambda: self.tick)
        for demo in self.directory.demos.values():
            self.addCleanup(demo.transcription_pool.shutdown)
            self.addCleanup(demo.pool.shutdown)
        self.server = self.serve(handler(None, workspaces=self.directory))
        self.queue_time = datetime.now(timezone.utc).replace(microsecond=0)
        for demo in self.directory.demos.values():
            demo.post_queue.now = lambda: self.queue_time.isoformat()

    def serve(self, request_handler):
        server = QuietServer(('127.0.0.1', 0), request_handler)
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        def stop():
            server.shutdown()
            server.server_close()
            worker.join()
        self.addCleanup(stop)
        return server

    def call(self, route, name='orchid', *, data=None, key=None, headers=None, server=None, curl=False):
        server = server or self.server
        auth = key if key is not None else self.keys.get(name)
        headers = dict(headers or {})
        if auth:
            headers['Authorization'] = 'Bearer ' + auth
        if isinstance(data, dict):
            data = json.dumps(data).encode()
            headers['Content-Type'] = 'application/json'
        url = f'http://127.0.0.1:{server.server_port}{route}'
        if curl and os.getenv('EDITOR_AGENT_TEST_CURL'):
            executable = shutil.which('curl.exe') or shutil.which('curl')
            self.assertIsNotNone(executable, 'Install curl or unset EDITOR_AGENT_TEST_CURL.')
            # Credentials are written only to curl stdin, not its arguments or logs.
            settings = ''.join(f'header = {json.dumps(f"{key}: {value}")}\n'
                               for key, value in headers.items())
            with tempfile.TemporaryDirectory() as scratch:
                args = [executable, '--config', '-', '--silent', '--max-time', '10',
                        '--write-out', '\n%{http_code}', url]
                if data is not None:
                    body = Path(scratch) / 'body'
                    body.write_bytes(data)
                    args += ['--data-binary', '@' + str(body)]
                completed = subprocess.run(args, input=settings.encode(), capture_output=True, check=True)
            raw, code = completed.stdout.rsplit(b'\n', 1)
            status = int(code)
        else:
            req = Request(url, data=data, headers=headers)
            try:
                response = urlopen(req, timeout=10)
            except HTTPError as error:
                response = error
            with response:
                status, raw = response.status, response.read()
        return status, json.loads(raw) if raw.startswith(b'{') else raw

    def upload(self, name='orchid', *, count=1, curl=False):
        keys = []
        for index in range(count):
            image = io.BytesIO()
            Image.new('RGB', (160, 120), (50 + index * 25, 150, 100)).save(image, format='PNG')
            status, result = self.call(f'/api/assets?name=sample-{index}.png', name, data=image.getvalue(), curl=curl)
            self.assertEqual(status, 201, result)
            self.assertNotIn('local/', json.dumps(result))
            keys.append(result)
        return keys

    @staticmethod
    def draft(**changes):
        return {'template_id': 'before-after', 'inputs': {'change': 'New shelves'},
                'formats': ['9:16'], 'asset_keys': 'auto', 'permission': True, **changes}

    def test_credentials_rate_limit_and_operator_routes(self):
        reg = (self.store / REGISTRY).read_text(encoding='utf-8')
        for key in self.keys.values():
            self.assertNotIn(key.split('.')[1], reg)
        self.assertEqual(self.call('/api/agent/templates', None)[0], 401)
        self.assertEqual(self.call('/api/agent/templates', key='lotus.' + self.keys['orchid'].split('.')[1])[0], 401)
        self.assertEqual(self.call('/api/assets?name=photo.png', None, data=b'invalid')[0], 401)
        status, templates = self.call('/api/agent/templates')
        self.assertEqual(status, 200)
        self.assertNotIn('caption_prompt', json.dumps(templates))
        self.assertNotIn('"prompt"', json.dumps(templates))
        self.assertNotIn('4:5', json.dumps(templates))
        legacy = Demo(self.store)
        self.addCleanup(legacy.transcription_pool.shutdown)
        self.addCleanup(legacy.pool.shutdown)
        operator = self.serve(handler(legacy))
        for endpoint, body in [('/api/state', None), ('/api/projects', {}), ('/api/brand-profiles', {}),
                               ('/api/exports', {}), ('/api/transcriptions', {}), ('/api/content/rewrite-caption', {}),
                               ('/media/local/assets/no.png', None), ('/', None)]:
            self.assertEqual(self.call(endpoint, data=body, headers={'X-Editor-Request': '1'})[0], 404)
            self.assertEqual(self.call(endpoint, None, data=body, headers={'X-Editor-Request': '1'})[0], 401)
            self.assertEqual(self.call(endpoint, data=body, headers={'X-Editor-Request': '1'}, server=operator)[0], 401)
        self.assertEqual(self.call('/api/state', None, server=operator)[0], 200)
        self.directory.limit = len(self.directory.calls['orchid'])
        self.assertEqual(self.call('/api/agent/templates')[0], 429)
        self.assertEqual(self.call('/api/agent/templates', 'lotus')[0], 200)
        self.tick = 60
        self.assertEqual(self.call('/api/agent/templates')[0], 200)

    def test_assets_campaigns_and_callbacks_are_isolated(self):
        local_photos = self.upload(count=3)
        other = self.upload('lotus')[0]
        self.assertEqual(self.call(local_photos[0]['url'], 'lotus')[0], 404)
        self.assertEqual(self.call(local_photos[0]['url'], None)[0], 401)
        self.assertEqual(self.call(local_photos[0]['url'], headers={'Range': 'bytes=0-7'})[0], 206)
        self.assertEqual(self.call('/api/assets?name=clip.mp4', data=b'fake video')[0], 400)
        self.assertEqual(self.call('/api/assets?name=bad.png', data=b'invalid')[0], 400)
        with patch.object(agent_api, 'MAX_AGENT_PHOTOS', 3):
            self.assertEqual(self.call('/api/assets?name=bad.png', data=b'invalid')[0], 400)
        self.assertEqual(self.call('/api/agent/assets', 'lotus')[1]['assets'], [other])
        self.assertEqual(self.call('/api/agent/content', data=self.draft(
            asset_keys=[local_photos[0]['asset_key'], other['asset_key']]))[0], 404)

        start = (self.queue_time + timedelta(days=2)).date().isoformat()
        status, plan = self.call('/api/agent/campaigns', data={'brief': 'Show the studio', 'start': start,
                                 'end': start, 'platforms': ['IG'], 'permission': True})
        self.assertEqual(status, 201, plan)
        self.assertEqual(len(plan['items']), 1)
        path = '/api/agent/campaigns/' + plan['campaign_id']
        self.assertEqual(self.call(path, 'lotus')[0], 404)
        self.assertEqual(self.call(path)[1], plan)
        acceptance = {'accepted': [plan['items'][0]['content_id']], 'reviewed': True}
        self.assertEqual(self.call(path + '/accept', 'lotus', data=acceptance)[0], 404)
        self.assertEqual(self.call(path + '/accept', data={'accepted': ['f'*32], 'reviewed': True})[0], 400)
        self.assertEqual(self.call(path + '/accept', data=acceptance)[0], 202)
        self.assertNotIn('local/', json.dumps(plan))
        self.assertFalse((self.directory.demos['lotus'].store.root / 'director.sqlite3').exists())

        two_keys = {}
        for name, demo in self.directory.demos.items():
            config = {'publisher': 'webhook', 'platforms': ['IG'], 'callback_token': self.keys[name] + '.callback'}
            demo.post_queue.config = {name: config}
            delivery_key = demo.state['queue_installation'] + '-A000001'
            two_keys[name] = delivery_key
            demo.state['content_items'][name] = {
                'id': name, 'workspace_id': name, 'post_id': 'A000001', 'publisher': 'webhook', 'status': 'submitted',
                'platforms': ['IG'], 'post_attempts': 1, 'delivery_key': delivery_key,
                'destination': demo.post_queue.destination(config),
            }
        receipt = {'Post ID': 'A000001', 'Posted At': self.queue_time.isoformat(), 'Result': {'IG': {'status': 'posted'}}}
        target = '/api/agent/callbacks/orchid'
        self.assertEqual(self.call(target, key=self.keys['orchid'], data=receipt,
                                  headers={'Idempotency-Key': two_keys['orchid']})[0], 400)
        self.assertEqual(self.call(target, key=self.keys['lotus'] + '.callback', data=receipt,
                                  headers={'Idempotency-Key': two_keys['lotus']})[0], 400)
        self.assertEqual(self.call(target, key=self.keys['orchid'] + '.callback', data=receipt,
                                  headers={'Idempotency-Key': two_keys['lotus']})[0], 400)
        self.assertEqual(self.call(target, key=self.keys['orchid'] + '.callback', data=receipt,
                                  headers={'Idempotency-Key': two_keys['orchid']})[0], 200)
        self.assertEqual(self.directory.demos['lotus'].state['content_items']['lotus']['status'], 'submitted')

    def test_mock_render_poll_approve_and_publish(self):
        ffmpeg = os.getenv('FFMPEG', 'ffmpeg')
        if not shutil.which(ffmpeg):
            self.skipTest('FFmpeg is required for the real render.')
        self.directory.now = time.monotonic
        original = self.queue_time
        planned = original + timedelta(minutes=10)
        self.upload(count=2, curl=True)
        self.assertEqual(self.call('/api/agent/content', 'lotus', data=self.draft())[0], 400)
        self.assertEqual(self.call('/api/agent/content', data=self.draft(permission=False))[0], 400)
        status, accepted = self.call('/api/agent/content', data=self.draft(schedule_at=planned.isoformat()), curl=True)
        self.assertEqual(status, 202, accepted)
        route = '/api/agent/content/' + accepted['content_id']
        self.assertEqual(self.call(route, 'lotus')[0], 404)
        self.assertEqual(self.call(route + '/approve', 'lotus', data={})[0], 404)
        deadline = time.monotonic() + 360
        while time.monotonic() < deadline:
            status, result = self.call(route, curl=True)
            self.assertEqual(status, 200, result)
            if result['progress'] in ('ready', 'failed'):
                break
            time.sleep(2)
        self.assertEqual(result['progress'], 'ready', result)
        self.assertEqual(result['status'], 'draft')
        self.assertEqual(result['schedule_at'], planned.isoformat())
        self.assertIn('New shelves', result['captions']['caption_long'])
        self.assertIn('See our studio', result['captions']['caption_long'])
        self.assertNotIn('local/', json.dumps(result))
        url = result['videos']['9:16']
        self.assertEqual(self.call(url, 'lotus')[0], 404)
        self.assertEqual(self.call(url, None)[0], 401)
        download, prefix = self.call(url, headers={'Range': 'bytes=0-63'}, curl=True)
        self.assertEqual(download, 206)
        self.assertIn(b'ftyp', prefix)
        demo = self.directory.demos['orchid']
        demo.post_queue.tick()
        self.assertFalse((demo.store.root / 'local' / 'outbox').exists())
        status, result = self.call(route + '/approve', data={}, curl=True)
        self.assertEqual(status, 200, result)
        self.assertEqual(result['status'], 'scheduled')
        demo.post_queue.tick()
        self.assertEqual(self.call(route, curl=True)[1]['status'], 'scheduled')
        self.queue_time = planned + timedelta(seconds=1)
        demo.post_queue.tick()
        result = self.call(route, curl=True)[1]
        self.assertEqual(result['status'], 'posted')
        self.assertEqual(result['post_results']['IG']['status'], 'posted')
        rows = list((demo.store.root / 'local' / 'outbox').glob('*.json'))
        self.assertEqual(len(rows), 1)
        self.assertFalse((self.directory.demos['lotus'].store.root / 'local' / 'outbox').exists())

    def test_campaign_status_waits_for_all_delivery_groups(self):
        demo = self.directory.demos['orchid']
        identifier = 'a' * 32
        item = {'id': identifier, 'status': 'posted', 'progress': 'ready', 'render_job_ids': {},
                'captions': {}, 'platforms': ['IG'], 'post_results': {'IG': {'status': 'posted'}},
                'campaign': {'deliveries': [{}, {}]}}
        later = {'id': identifier + '-1', 'status': 'scheduled', 'progress': 'ready',
                 'delivery_copy': True, 'platforms': ['FB'], 'post_results': {}}
        demo.state['content_items'].update({item['id']: item, later['id']: later})
        route = '/api/agent/content/' + identifier
        status, result = self.call(route)
        self.assertEqual(status, 200)
        self.assertEqual(result['status'], 'scheduled')
        self.assertEqual(result['post_results'], {'IG': {'status': 'posted'}, 'FB': {'status': 'pending'}})
        later.update(status='submitted', post_results={'FB': {'status': 'submitted'}})
        self.assertEqual(self.call(route)[1]['status'], 'submitted')
        later.update(status='posted', post_results={'FB': {'status': 'posted'}})
        self.assertEqual(self.call(route)[1]['status'], 'posted')

    def test_profile_and_usage_cap_are_workspace_local(self):
        orchid, lotus = (self.directory.demos[name] for name in ('orchid', 'lotus'))
        uploaded = self.upload('lotus')[0]
        profile = self.root / 'revised.json'
        profile.write_text(json.dumps({'business_name': 'Orchid Updated',
                                       'logo_asset_key': uploaded['asset_key']}), encoding='utf-8')
        with self.assertRaisesRegex(PlanError, 'from this workspace'):
            update_profile(self.store, 'orchid', profile, Demo)
        self.assertEqual(orchid.brand_context('orchid')['business_name'], 'Orchid Studio')
        self.assertEqual(lotus.brand_context('lotus')['business_name'], 'Lotus Studio')

        estimate = SimpleNamespace(provider='estimated-test', model='no-network')
        with patch.dict(os.environ, {'AUTOPILOT_TEXT_CALL_ESTIMATE_USD': '0.01'}):
            for demo in (orchid, lotus):
                name = demo.workspace_id
                demo.post_queue.config = {name: {'generation_cap_usd': '0.01'}}
                demo.director.state.initialize()
                demo.director.state.reserve(name, estimate, 'text')
                with self.assertRaisesRegex(ModelError, 'workspace_cap'):
                    demo.director.state.reserve(name, estimate, 'text')
                with demo.director.state.connection() as database:
                    rows = database.execute('SELECT workspace, estimated_cost_microusd FROM usage').fetchall()
                    self.assertEqual(rows, [(name, 10000)])

    def test_legacy_scope_migration_keeps_records_in_place(self):
        legacy = Demo(self.store)
        self.addCleanup(legacy.transcription_pool.shutdown)
        self.addCleanup(legacy.pool.shutdown)
        old = {**legacy.state, 'projects': {'old': {'id': 'old'}},
               'assets': [{'key': 'local/assets/old.jpg', 'kind': 'image'}],
               'content_items': {'old': {'id': 'old', 'progress': 'ready', 'status': 'scheduled', 'captions': {}}},
               'template_previews': {'before-after': {'video_key': 'local/template-previews/old.mp4'}}}
        old.pop('workspace_scope')
        legacy.record.write_text(json.dumps(old), encoding='utf-8')
        restored = Demo(self.store)
        self.addCleanup(restored.transcription_pool.shutdown)
        self.addCleanup(restored.pool.shutdown)
        for field in ('projects', 'assets', 'template_previews', 'content_items'):
            self.assertEqual(restored.state[field], old[field])
            self.assertFalse(self.directory.demos['orchid'].state.get(field))
        self.assertEqual(restored.state['workspace_scope'], {'version': 1, 'id': 'local'})
        with self.assertRaises(PlanError):
            Demo(self.store, workspace_id='orchid')
