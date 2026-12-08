import copy
import os
import subprocess
import tempfile
import unittest
import io
import json
import threading
import urllib.request
import urllib.error
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from editor.local import Demo, LocalStore, handler
from editor.timeline import compile_timeline, recipes, fonts
from editor.timeline_render import render_timeline
from editor.render import probe
from editor.plan import PlanError
from editor.tests.test_engine import executable


def assets():
    return [{'key': 'local/photo.jpg', 'kind': 'image'},
            {'key': 'local/video.mp4', 'kind': 'video', 'duration': 3, 'audio': True},
            {'key': 'local/music.wav', 'kind': 'audio'}]


def draft():
    return {'id': 'timeline-test', 'name': 'My test', 'mode': 'mix', 'template': 'class-recap',
            'media': [{'id': 'one', 'key': 'local/photo.jpg', 'caption': 'A photo'},
                      {'id': 'two', 'key': 'local/video.mp4', 'in': .2, 'out': 2.5}],
            'duration': 5, 'font': next(iter(fonts())), 'palette': 'forest', 'title': 'Test title', 'cta': 'Test end'}


class TimelineTests(unittest.TestCase):
    def test_documented_timeline_matches_compiler(self):
        example_path = Path(__file__).resolve().parents[2] / 'docs' / 'render-timeline.example.json'
        example = json.loads(example_path.read_text(encoding='utf-8'))
        catalog = recipes()
        self.assertEqual(len(catalog), 6)
        recipe = next(item for item in catalog if item['id'] == example['template'])
        self.assertEqual(recipe['schema_version'], 2)

        key = 'local/assets/example.mp4'
        cues = [{field: overlay[field] for field in ('start', 'end', 'text')}
                for overlay in example['tracks']['text']]
        project = {
            'id': 'example-project', 'name': 'Example project', 'template': 'class-recap',
            'mode': 'mix', 'ratio': '16:9', 'duration': 15, 'palette': 'cobalt', 'font': 'clean',
            'media': [{'id': 'example-clip', 'key': key, 'in': 0, 'out': 7.698231}],
            'transcripts': {key: {
                'enabled': True, 'reviewed': True, 'in': 0, 'out': 7.698231,
                'transcript': ' '.join(cue['text'] for cue in cues), 'cues': cues,
            }},
        }
        uploaded = [{'key': key, 'kind': 'video', 'duration': 7.698231, 'audio': True}]
        with patch('editor.timeline.fonts', return_value={'clean': {}}):
            self.assertEqual(compile_timeline(project, uploaded), example)

    def test_rendered_template_examples_are_registered_and_served_privately(self):
        with tempfile.TemporaryDirectory() as root, tempfile.TemporaryDirectory() as source:
            for recipe in recipes():
                Path(source, recipe['id']+'.mp4').write_bytes(b'example-video-bytes')
                Image.new('RGB',(30,50),'green').save(Path(source,recipe['id']+'.jpg'))
            demo=Demo(root)
            with patch('editor.local.probe',return_value={'duration':15}):
                demo.install_template_previews(source)
            self.assertEqual(len(demo.template_catalog(advanced=True)),6)
            self.assertTrue(all(t.get('preview',{}).get('video','').startswith('/media/local/template-previews/') for t in demo.template_catalog(advanced=True)))
            server=ThreadingHTTPServer(('127.0.0.1',0),handler(demo))
            threading.Thread(target=server.serve_forever,daemon=True).start()
            base=f'http://127.0.0.1:{server.server_port}'
            try:
                with urllib.request.urlopen(base+'/api/catalog') as response:
                    starters = {t['id']: t for t in json.load(response)['templates']}
                self.assertNotIn('event-recap', starters)
                self.assertIn('recap-story-arc', starters)
                self.assertTrue(demo.store.path(demo.state['template_previews']['class-recap']['video_key']).is_file())
                with urllib.request.urlopen(base+'/api/catalog/advanced') as response:
                    catalog=json.load(response)
                self.assertTrue(all('preview' in t for t in catalog['templates']))
                request=urllib.request.Request(base+catalog['templates'][0]['preview']['video'],headers={'Range':'bytes=0-6'})
                with urllib.request.urlopen(request) as response:
                    self.assertEqual(response.status,206)
                    self.assertEqual(response.read(),b'example')
                with self.assertRaises(urllib.error.HTTPError) as failure:
                    urllib.request.urlopen(base+'/media/local/template-previews/unregistered.mp4')
                self.assertEqual(failure.exception.code,404)
            finally:
                server.shutdown();server.server_close();demo.pool.shutdown()
            reopened=Demo(root)
            self.assertTrue(all('preview' in t for t in reopened.template_catalog(advanced=True)))
            with tempfile.TemporaryDirectory() as additional:
                Path(additional, 'event-recap.mp4').write_bytes(b'new-example')
                Image.new('RGB', (30, 50), 'blue').save(Path(additional, 'event-recap.jpg'))
                with patch('editor.local.probe', return_value={'duration': 30}):
                    reopened.install_template_previews(additional)
                starters = {t['id']: t for t in reopened.template_catalog()}
                self.assertNotIn('event-recap', starters)
                self.assertTrue(reopened.state['template_previews']['event-recap']['video_key'].endswith('/event-recap.mp4'))
                self.assertTrue(all('preview' in t for t in reopened.template_catalog(advanced=True)))
            reopened.pool.shutdown()

    def test_supported_ratios_and_invalid_dimensions(self):
        expected = {'9:16': (1080,1920), '4:5': (1080,1350), '1:1': (1080,1080), '16:9': (1920,1080)}
        p = draft()
        original = copy.deepcopy(p['media'])
        for ratio, dimensions in expected.items():
            p['ratio'] = ratio
            timeline = compile_timeline(p, assets())
            self.assertEqual((timeline['width'],timeline['height']), dimensions)
            self.assertEqual(p['media'], original)
        for invalid in ('2:3', '', 123, []):
            p['ratio'] = invalid
            with self.assertRaises(PlanError):
                compile_timeline(p, assets())

    def test_six_data_templates_and_exact_length_with_transition_overlaps(self):
        self.assertEqual(len(recipes()), 6)
        timeline = compile_timeline(draft(), assets())
        clips = sorted(timeline['tracks']['image'] + timeline['tracks']['video'], key=lambda c: c['start'])
        self.assertAlmostEqual(clips[-1]['start'] + clips[-1]['duration'], 5, places=5)
        self.assertGreater(clips[1]['transition']['seconds'], 0)
        self.assertEqual((timeline['width'], timeline['height']), (1080, 1920))

    def test_template_swap_preserves_originals_trims_and_text(self):
        original = draft()
        before = copy.deepcopy(original)
        first = compile_timeline(original, assets())
        original['template'] = 'promo-countdown'
        second = compile_timeline(original, assets())
        for track in ('video', 'image'):
            self.assertEqual([(c['key'], c['in'], c['out'], c['caption']) for c in first['tracks'][track]],
                             [(c['key'], c['in'], c['out'], c['caption']) for c in second['tracks'][track]])
        self.assertEqual(original['media'], before['media'])
        self.assertEqual(first['tracks']['text'], second['tracks']['text'])

    def test_forty_slots_land_on_frames_without_duration_drift(self):
        p = draft()
        p.update(duration=15, media=[{'key': 'local/photo.jpg'} for _ in range(40)])
        timeline = compile_timeline(p, assets())
        clips = timeline['tracks']['image']
        for clip in clips:
            self.assertAlmostEqual(clip['duration'] * 30, round(clip['duration'] * 30), places=4)
        self.assertAlmostEqual(clips[-1]['start'] + clips[-1]['duration'], 15, places=5)

    def test_media_modes_and_source_limits(self):
        for mutate in (lambda p: p.update(template='photo-dump-beat'),
                       lambda p: p.update(mode='soft'),
                       lambda p: p['media'][1].update(out=4),
                       lambda p: p.update(duration=float('nan')),
                       lambda p: p['media'][0].update(key='../private.jpg')):
            p = draft()
            mutate(p)
            with self.assertRaises(PlanError):
                compile_timeline(p, assets())

    def test_export_consent_and_version_reuse(self):
        with tempfile.TemporaryDirectory() as root:
            demo = Demo(root)
            demo.state['assets'] = assets()
            with self.assertRaises(PlanError):
                demo.export({'draft': draft(), 'consent': {}})
            with patch.object(demo.pool, 'submit') as submit:
                first = demo.export({'draft': draft(), 'consent': {'media': True}})
                self.assertEqual(demo.export({'draft': draft(), 'consent': {'media': True}})['id'], first['id'])
                changed = draft()
                changed['title'] = 'Changed'
                second = demo.export({'draft': changed, 'consent': {'media': True}})
                self.assertEqual(second['version'], 2)
                self.assertEqual(submit.call_count, 2)
            demo.pool.shutdown()

    def test_local_photo_upload_proxy_range_and_preview_timeline(self):
        with tempfile.TemporaryDirectory() as root:
            demo = Demo(root)
            server = ThreadingHTTPServer(('127.0.0.1', 0), handler(demo))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base = f'http://127.0.0.1:{server.server_port}'
            try:
                photo = io.BytesIO()
                Image.new('RGB', (80, 120), '#529173').save(photo, format='JPEG')
                request = urllib.request.Request(base+'/api/assets?name=photo.jpg', data=photo.getvalue(),
                                                 headers={'X-Editor-Request': '1'}, method='POST')
                with urllib.request.urlopen(request) as response:
                    uploaded = json.load(response)
                self.assertEqual(uploaded['kind'], 'image')
                for index in range(20):
                    request = urllib.request.Request(base+f'/api/assets?name=photo-{index}.jpg', data=photo.getvalue(),
                                                     headers={'X-Editor-Request': '1'}, method='POST')
                    with urllib.request.urlopen(request) as response:
                        self.assertEqual(response.status, 201)
                self.assertEqual(len(demo.state['assets']), 21)
                batch = draft()
                batch['media'] = [{'key': a['key']} for a in demo.state['assets']]
                self.assertEqual(len(compile_timeline(batch, demo.state['assets'])['tracks']['image']), 21)
                request = urllib.request.Request(base+'/media/'+uploaded['thumbnail'], headers={'Range': 'bytes=0-19'})
                with urllib.request.urlopen(request) as response:
                    self.assertEqual(response.status, 206)
                    self.assertEqual(len(response.read()), 20)
                p = draft()
                p.update(mode='song', template='photo-dump-beat', media=[{'key': uploaded['key']}])
                request = urllib.request.Request(base+'/api/timeline', data=json.dumps(p).encode(),
                                                 headers={'X-Editor-Request': '1'}, method='POST')
                with urllib.request.urlopen(request) as response:
                    timeline = json.load(response)
                self.assertEqual(len(timeline['tracks']['image']), 1)
                with self.assertRaises(PlanError):
                    compile_timeline(p, demo.state['assets'])  # Music is mandatory at export.
                request = urllib.request.Request(base+'/api/projects', data=json.dumps(p).encode(),
                                                 headers={'X-Editor-Request': '1', 'Origin': 'https://other.test'}, method='POST')
                with self.assertRaises(urllib.error.HTTPError) as failure:
                    urllib.request.urlopen(request)
                self.assertEqual(failure.exception.code, 400)
            finally:
                server.shutdown()
                server.server_close()
                demo.pool.shutdown()


@unittest.skipUnless(executable('ffmpeg') and executable('ffprobe'), 'Install FFmpeg and FFprobe.')
class TimelineMediaTests(unittest.TestCase):
    def test_new_ratios_export_at_the_selected_resolution(self):
        with tempfile.TemporaryDirectory() as root:
            store = LocalStore(root)
            store.path('local').mkdir()
            Image.new('RGB',(640,480),'#729a89').save(store.path('local/photo.jpg'))
            p=draft()
            p['media']=[{'key':'local/photo.jpg','caption':'Scene caption'}]
            for ratio, dimensions in [('4:5',(1080,1350)),('1:1',(1080,1080)),('16:9',(1920,1080))]:
                with self.subTest(ratio=ratio):
                    p['ratio']=ratio
                    result=render_timeline(compile_timeline(p,assets()),store,Path(root)/ratio.replace(':','-'))
                    self.assertEqual((result['width'],result['height']),dimensions)
                    self.assertAlmostEqual(result['duration'],5,delta=.1)
                    self.assertTrue(probe(result['path'])['audio'])

    def test_mixed_photos_clips_crossfade_music_ducking_and_full_hd_export(self):
        with tempfile.TemporaryDirectory() as root:
            store = LocalStore(root)
            store.path('local').mkdir()
            Image.new('RGB', (640, 360), '#de9d75').save(store.path('local/photo.jpg'))
            subprocess.run([executable('ffmpeg'), '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc2=s=320x180:r=30',
                            '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000', '-t', '3', '-c:v', 'libx264',
                            '-c:a', 'aac', str(store.path('local/video.mp4'))], check=True)
            subprocess.run([executable('ffmpeg'), '-v', 'error', '-y', '-f', 'lavfi', '-i', 'sine=frequency=220:sample_rate=48000',
                            '-t', '1', str(store.path('local/music.wav'))], check=True)
            p = draft()
            p.update(mode='soft', music='local/music.wav')
            result = render_timeline(compile_timeline(p, assets()), store, Path(root)/'render')
            self.assertEqual((result['width'], result['height']), (1080, 1920))
            self.assertAlmostEqual(result['duration'], 5, delta=.1)
            self.assertTrue(probe(result['path'])['audio'])
            self.assertTrue(result['thumbnail'].is_file())

    def test_photo_zoom_and_slide_template_render(self):
        with tempfile.TemporaryDirectory() as root:
            store = LocalStore(root)
            store.path('local').mkdir()
            Image.new('RGB', (320, 480), '#477d6e').save(store.path('local/photo.jpg'))
            p = draft()
            p.update(template='promo-countdown', media=[{'key': 'local/photo.jpg'}, {'key': 'local/photo.jpg'}])
            result = render_timeline(compile_timeline(p, assets()), store, Path(root)/'render', 'preview')
            self.assertAlmostEqual(result['duration'], 5, delta=.1)
            self.assertEqual((result['width'], result['height']), (360, 640))
