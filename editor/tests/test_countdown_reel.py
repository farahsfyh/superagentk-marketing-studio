import json
import copy
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from editor.countdown_reel import engine, prepare, validate_inputs
from editor.local import Demo
from editor.plan import PlanError


class CountdownReelTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        env = patch.dict(os.environ, {'AUTOPILOT_TEXT_PROVIDER': 'mock', 'AUTOPILOT_VISION_PROVIDER': 'mock'})
        env.start()
        self.addCleanup(env.stop)
        self.demo = Demo(self.root)
        self.addCleanup(self.demo.pool.shutdown)
        self.addCleanup(self.demo.transcription_pool.shutdown)
        self.keys = []
        for i in range(4):
            key = f'local/assets/photo-{i}.png'
            path = self.demo.store.path(key)
            path.parent.mkdir(parents=True, exist_ok=True)
            Image.new('RGB', (160, 120), '#195bc3').save(path)
            self.demo.state['assets'].append({'key': key, 'kind': 'image'})
            self.keys.append(key)
        self.workspace = self.demo.save_brand_profile({'profile': {
            'business_name': 'Independent Studio', 'languages': ['en'], 'default_cta': 'See our work',
        }})['id']

    def generate(self, count=3, ratio='16:9', **kwargs):
        return self.demo.director.generate_plan(self.workspace, 'countdown',
                                               {'event': 'Community open day', 'date': '2027-12-19'},
                                               self.keys[:count], ratio, **kwargs)

    def test_all_counts_and_formats_keep_order_and_date(self):
        for count in range(1, 5):
            for ratio in ('16:9', '9:16', '4:5', '1:1'):
                timeline = self.generate(count, ratio)
                cfg = timeline['countdown_reel']
                self.assertEqual(timeline['duration'], 15)
                self.assertEqual(cfg['asset_keys'], self.keys[:count])
                self.assertEqual(cfg['date'], {'day': 19, 'month': 'December 2027'})
                self.assertNotIn('Pilates', json.dumps(cfg))
                self.assertNotIn('Subang', json.dumps(cfg))
                self.assertTrue(cfg['safe_fit'])
        for count, expected in ((1, [0, 0, 0, 0]), (2, [0, 0, 1, 1]),
                                (3, [0, 1, 2, 2]), (4, [0, 1, 2, 3])):
            reel = prepare(self.generate(count), self.demo.store, self.root / str(count))
            self.assertEqual(reel.slot, expected)

    def test_localised_months_and_fixed_revisions(self):
        timeline = self.generate()
        plan = timeline['creative_plan']
        for request, month in (('Use Malay', 'Disember 2027'), ('Use Chinese', '2027年12月')):
            translated = self.generate(previous=plan, change=request)
            self.assertEqual(translated['countdown_reel']['date']['month'], month)
            if 'Chinese' in request:
                from editor.timeline import fonts
                if 'cjk' in fonts():
                    reel = prepare(translated, self.demo.store, self.root / 'chinese')
                    self.assertEqual(reel.frame(14.5).size, (1920, 1080))
        with self.assertRaisesRegex(PlanError, 'fixed 15-second'):
            self.generate(previous=plan, change='Make it shorter')

    def test_model_cannot_reorder_user_photos(self):
        from editor.director import allowed_copy, validate_creative
        from editor.template_recipes import load_recipes
        timeline = self.generate()
        plan = copy.deepcopy(timeline['creative_plan'])
        plan['scenes'][0]['asset_key'], plan['scenes'][1]['asset_key'] = plan['scenes'][1]['asset_key'], plan['scenes'][0]['asset_key']
        recipe = next(r for r in load_recipes() if r['id'] == 'countdown')
        options = allowed_copy(self.demo.brand_context(self.workspace),
                               {'event': 'Community open day', 'date': '2027-12-19'}, recipe, 'en')
        with self.assertRaisesRegex(PlanError, 'supplied photo order'):
            validate_creative(plan, recipe, self.keys[:3], 'en', options)

    def test_old_shortened_slideshow_adopts_fixed_skill_duration(self):
        plan = self.generate()['creative_plan']
        for i, scene in enumerate(plan['scenes']):
            scene['in'], scene['out'] = i * 3, (i + 1) * 3
        timeline = self.generate(previous=plan)
        self.assertEqual(timeline['duration'], 15)
        self.assertIn('countdown_reel', timeline)

    def test_invalid_context_rejected_before_provider_calls(self):
        for inputs in ({'event': '', 'date': '2027-12-19'},
                       {'event': 'Open day', 'date': '2027-02-30'},
                       {'event': 'x' * 73, 'date': '2027-12-19'}):
            with self.assertRaises(PlanError):
                validate_inputs(inputs, 'en')

    def test_counter_never_places_text_over_client_photo_in_portrait(self):
        reel = prepare(self.generate(ratio='9:16'), self.demo.store, self.root / 'portrait')
        frame = reel.frame(8.6)
        self.assertEqual(frame.getpixel((20, 1000)), reel.bg)
        self.assertNotIn((25, 91, 195), set(frame.getdata()))
        self.assertEqual(engine().roll_value(8.4, 19), 19)
        self.assertEqual(engine().roll_value(7, 1), 1)

    def test_score_and_skill_survive_content_workflow(self):
        with patch.object(self.demo.pool, 'submit') as submit, patch.object(self.demo, 'run') as run:
            run.side_effect = lambda job: job.update(status='ready_for_review')
            item = self.demo.content.request({'workspace_id': self.workspace, 'template': 'countdown',
                                              'inputs': {'event': 'Open day', 'date': '2027-12-19'},
                                              'asset_keys': self.keys[:3], 'formats': ['4:5'], 'permission': True})
            task, *args = submit.call_args.args
            task(*args)
        saved = self.demo.state['content_items'][item['id']]
        self.assertEqual(saved['progress'], 'ready')
        self.assertEqual(saved['music']['file'], 'countdown-score-v1')
        self.assertIn('countdown_reel', self.demo.state['jobs'][-1]['timeline'])
        self.assertEqual(self.demo.state['jobs'][-1]['timeline']['tracks']['audio'], [])

    def test_lining_figures_work_without_raqm(self):
        from fontTools.ttLib import TTFont
        import io
        module = engine()
        font = TTFont(io.BytesIO(module.lining_font_bytes(str(Path(module.FONTS) / 'Cormorant-Medium.ttf'))))
        self.assertEqual(font.getBestCmap()[ord('1')], 'one.lf')
        font.close()


if __name__ == '__main__':
    unittest.main()
