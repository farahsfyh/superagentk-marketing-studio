from contextlib import closing
import json
import os
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from editor.director import CREATIVE_SCHEMA
from editor.director_state import DirectorState
from editor.local import Demo
from editor.plan import PlanError
from editor.template_recipes import load_recipes
from editor.timeline import fonts
from editor.timeline_render import render_timeline
from providers.llm import Mock, ModelError, Usage
from providers.llm.http import Anthropic, Gemini, OpenAI


class DirectorTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        config = patch.dict(os.environ, {'AUTOPILOT_TEXT_PROVIDER': 'mock', 'AUTOPILOT_VISION_PROVIDER': 'mock'})
        config.start()
        self.addCleanup(config.stop)
        self.root = Path(temp.name)
        self.demo = Demo(self.root)
        self.keys = [f'local/assets/photo-{i}.jpg' for i in range(6)]
        logo = 'local/assets/brand-logo.png'
        for index, key in enumerate([*self.keys, logo]):
            destination = self.demo.store.path(key)
            destination.parent.mkdir(parents=True, exist_ok=True)
            Image.new('RGB', (100, 80), (80 + index * 10, 100, 130)).save(destination)
            self.demo.state['assets'].append({'key': key, 'name': destination.name, 'kind': 'image'})
        self.workspace = self.demo.save_brand_profile({'profile': {
            'business_name': 'AITraining2U', 'languages': ['ms', 'en'], 'logo_asset_key': logo,
            'colours': {'accent': '#1133aa'}, 'font_id': 'clean',
            'contact': {'website': 'www.aitraining2u.com'},
            'products_or_services': [{'name': 'Prompt Workshop'}],
        }})['id']

    def generate(self, director=None, workspace=None):
        return (director or self.demo.director).generate_plan(
            workspace or self.workspace, 'showcase-tour', {}, self.keys, '9:16')

    def ledger(self):
        with closing(sqlite3.connect(self.root / 'director.sqlite3')) as conn:
            return conn.execute(
                'SELECT provider, purpose, status, input_tokens, estimated_cost_microusd FROM usage ORDER BY id'
            ).fetchall()

    def test_mock_style_malay_timeline_and_persistent_photo_cache(self):
        first = self.generate()
        resumed = self.generate(Demo(self.root).director)
        self.assertEqual(first['creative_plan'], resumed['creative_plan'])
        self.assertEqual([clip['key'] for clip in first['tracks']['image']], self.keys)
        self.assertEqual(first['style']['logo'], 'local/assets/brand-logo.png')
        self.assertEqual(first['style']['font'], 'clean')
        self.assertEqual(first['style']['palette']['accent'], '#1133aa')
        self.assertEqual(first['creative_plan']['language'], 'ms')
        self.assertEqual(first['creative_plan']['scenes'][0]['headline'], 'Prompt Workshop')
        self.assertEqual(first['creative_plan']['scenes'][1]['headline'], 'Sorotan')
        self.assertEqual(resumed['generation']['vision'], ['cached'] * 6)
        self.assertEqual([row[1] for row in self.ledger()], ['vision'] * 6 + ['text', 'text'])
        self.assertTrue(all(row[0] == 'mock' and row[2:] == ('accepted', 0, 0) for row in self.ledger()))
        self.assertNotIn('director', (self.root / 'state.json').read_text(encoding='utf-8'))

    def test_scene_validation_retry_then_accepted(self):
        original = Mock.generate_json
        requests = []

        def respond(adapter, system, user, schema, images=None, *, usage=None):
            plan = original(adapter, system, user, schema, images, usage=usage)
            if schema is CREATIVE_SCHEMA:
                requests.append(json.loads(user))
                if len(requests) == 1:
                    plan['scenes'][2]['asset_key'] = self.keys[0]
                else:
                    plan['scenes'][0]['out'] = 5
                    plan['scenes'][1]['in'] = 5
            return plan

        with patch.object(Mock, 'generate_json', respond):
            result = self.generate()
        self.assertEqual(result['generation']['text_attempts'], ['invalid_output', 'accepted'])
        self.assertEqual(requests[1]['validation_error'], 'Invalid photo in scene 3.')
        self.assertEqual(result['tracks']['image'][1]['start'], 5.0)
        self.assertEqual([row[2] for row in self.ledger()[-2:]], ['invalid_output', 'accepted'])

    def test_unsupported_facts_fall_back_and_cannot_reach_overlays(self):
        original = Mock.generate_json

        def respond(adapter, system, user, schema, images=None, *, usage=None):
            result = original(adapter, system, user, schema, images, usage=usage)
            if schema is CREATIVE_SCHEMA:
                result['cta'] = 'RM 99 today'
            return result

        with patch.object(Mock, 'generate_json', respond):
            result = self.generate()
        self.assertEqual(result['generation']['text_attempts'], ['invalid_output', 'invalid_output'])
        self.assertEqual(result['generation']['source'], 'rule-based')
        self.assertNotIn('RM 99', json.dumps(result))

    def test_duration_language_length_and_emphasis_are_validated(self):
        original = Mock.generate_json
        for case, error in [
            ('duration', 'Use the recipe duration limits.'),
            ('language', 'Use the workspace language.'),
            ('length', 'Choose approved headline copy for scene 1.'),
            ('emphasis', 'Choose an exact headline word to emphasize for scene 1.'),
        ]:
            with self.subTest(case=case):
                feedback = []

                def respond(adapter, system, user, schema, images=None, *, usage=None):
                    result = original(adapter, system, user, schema, images, usage=usage)
                    if schema is CREATIVE_SCHEMA:
                        request = json.loads(user)
                        if 'validation_error' in request:
                            feedback.append(request['validation_error'])
                        if case == 'duration':
                            result['scenes'][-1]['out'] = 89
                        elif case == 'language':
                            result['language'] = 'zh'
                        elif case == 'length':
                            result['scenes'][0]['headline'] = 'a' * 100
                        else:
                            result['scenes'][0]['emphasis_word'] = 'Missing'
                    return result

                with patch.object(Mock, 'generate_json', respond):
                    self.assertEqual(self.generate()['generation']['source'], 'rule-based')
                self.assertEqual(feedback, [error])

    def test_rejects_missing_required_inputs_and_assets_before_usage(self):
        with self.assertRaisesRegex(PlanError, 'Enter a value'):
            self.demo.director.generate_plan(self.workspace, 'promo-offer', {}, self.keys[:2], '9:16')
        with self.assertRaisesRegex(PlanError, 'available uploaded photos'):
            self.demo.director.generate_plan(self.workspace, 'showcase-tour', {},
                                             [*self.keys[:2], 'missing.jpg'], '9:16')
        self.assertFalse((self.root / 'director.sqlite3').exists())

    def test_all_seven_recipes_compile_in_all_three_languages(self):
        starters = [r for r in load_recipes() if r['audience'] == 'starter']
        for language in ('ms', 'en', 'zh'):
            workspace = self.demo.save_brand_profile({'profile': {
                'business_name': 'Example', 'languages': [language],
            }})['id']
            for template in starters:
                with self.subTest(language=language, template=template['id']):
                    result = self.demo.director.generate_plan(
                        workspace, template['id'], {
                            field['id']: '2030-01-02' if field['type'] == 'date' else 'Exact supplied text'
                            for field in template['inputs']
                        }, self.keys[:template['photos']['min']], template['formats'][0])
                    self.assertEqual(result['template'], template['id'])
                    self.assertEqual(result['creative_plan']['language'], language)
                    self.assertEqual(result['generation']['source'], 'mock')

    @unittest.skipUnless(shutil.which(os.environ.get('FFMPEG', 'ffmpeg'))
                         and shutil.which(os.environ.get('FFPROBE', 'ffprobe')) and fonts(),
                         'Requires FFmpeg, FFprobe and a system font')
    def test_six_photo_mock_renders_mp4(self):
        timeline = self.generate()
        result = render_timeline(timeline, self.demo.store, self.root / 'render', quality='preview')
        self.assertTrue(result['path'].is_file())
        self.assertTrue(result['thumbnail'].is_file())
        self.assertEqual((result['width'], result['height']), (360, 640))
        self.assertAlmostEqual(result['duration'], 30, places=1)


class LedgerTest(unittest.TestCase):
    def test_cost_reservation_is_persistent_and_workspace_scoped(self):
        class Paid(Mock):
            provider = 'openai'
            model = 'fake-model'

        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, {
            'AUTOPILOT_WORKSPACE_CAP_USD': '.03', 'AUTOPILOT_TEXT_CALL_ESTIMATE_USD': '.02',
        }):
            state = DirectorState(Path(root))
            state.initialize()
            state.reserve('one', Paid(), 'text')
            next_session = DirectorState(Path(root))
            next_session.initialize()
            with self.assertRaisesRegex(ModelError, 'workspace_cap'):
                next_session.reserve('one', Paid(), 'text')
            next_session.reserve('two', Paid(), 'text')
            with closing(sqlite3.connect(state.path)) as conn:
                self.assertEqual(conn.execute('PRAGMA user_version').fetchone(), (1,))
                self.assertEqual(conn.execute('SELECT status FROM usage').fetchall(), [('started',), ('started',)])


class AdapterTest(unittest.TestCase):
    def test_vendor_structured_requests_and_usage(self):
        openai = {'usage': {'prompt_tokens': 12, 'completion_tokens': 4}, 'choices': [
            {'finish_reason': 'stop', 'message': {'content': '{"ok":true}'}},
        ]}
        anthropic = {'usage': {'input_tokens': 12, 'output_tokens': 4}, 'stop_reason': 'end_turn',
                     'content': [{'type': 'text', 'text': '{"ok":true}'}]}
        gemini = {'usageMetadata': {'promptTokenCount': 12, 'candidatesTokenCount': 3, 'thoughtsTokenCount': 1},
                  'candidates': [{'finishReason': 'STOP', 'content': {'parts': [{'text': '{"ok":true}'}]}}]}
        for cls, payload, schema_parameter, image_parameter, host in [
            (OpenAI, openai, 'response_format', 'image_url', 'https://api.openai.com/'),
            (Anthropic, anthropic, 'output_config', 'media_type', 'https://api.anthropic.com/'),
            (Gemini, gemini, 'responseJsonSchema', 'inlineData', 'https://generativelanguage.googleapis.com/'),
        ]:
            with self.subTest(provider=cls.provider), patch('providers.llm.http.post_json', return_value=payload) as http:
                adapter = cls('selected-model', 'fixture-placeholder')
                usage = Usage()
                self.assertEqual(adapter.generate_json('system', 'user', CREATIVE_SCHEMA, [b'jpeg'], usage=usage),
                                 {'ok': True})
                url, headers, body = http.call_args.args
                self.assertTrue(url.startswith(host))
                self.assertIn('selected-model', url + json.dumps(body))
                self.assertIn(schema_parameter, json.dumps(body))
                self.assertIn(image_parameter, json.dumps(body))
                self.assertNotIn('fixture-placeholder', url + json.dumps(body))
                self.assertEqual((usage.input_tokens, usage.output_tokens), (12, 4))

    def test_invalid_json_retains_reported_token_counts(self):
        response = {'usage': {'prompt_tokens': 12, 'completion_tokens': 3},
                    'choices': [{'finish_reason': 'stop', 'message': {'content': 'not JSON'}}]}
        with patch('providers.llm.http.post_json', return_value=response):
            usage = Usage()
            with self.assertRaisesRegex(ModelError, 'invalid_json_or_incomplete_output'):
                OpenAI('selected-model', 'fixture-placeholder').generate_json('s', 'u', CREATIVE_SCHEMA, usage=usage)
            self.assertEqual((usage.input_tokens, usage.output_tokens), (12, 3))
