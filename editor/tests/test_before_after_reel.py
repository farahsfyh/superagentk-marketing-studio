import copy
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from editor.before_after_reel import DURATION, engine, recipe_config, validate_change
from editor.local import Demo
from editor.plan import PlanError
from editor.template_recipes import load_recipes, public_recipe


class BeforeAfterReelTest(unittest.TestCase):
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
        self.keys = ['local/assets/before.png', 'local/assets/after.png']
        for key, colour in zip(self.keys, ('#ded4c4', '#184e3d')):
            path = self.demo.store.path(key)
            path.parent.mkdir(parents=True, exist_ok=True)
            Image.new('RGB', (320, 240), colour).save(path)
            self.demo.state['assets'].append({'key': key, 'kind': 'image'})
        self.workspace = self.demo.save_brand_profile({'profile': {
            'business_name': 'Independent Studio', 'languages': ['en'], 'default_cta': 'Explore our work',
        }})['id']

    def generate(self, ratio='16:9'):
        return self.demo.director.generate_plan(self.workspace, 'before-after',
                                               {'change': 'New logo and brighter colours'}, self.keys, ratio)

    def test_every_format_uses_skill_and_private_client_copy(self):
        for ratio in ('9:16', '4:5', '1:1', '16:9'):
            timeline = self.generate(ratio)
            cfg = timeline['before_after_reel']
            self.assertAlmostEqual(timeline['duration'], DURATION)
            self.assertEqual([cfg['before_key'], cfg['after_key']], self.keys)
            self.assertEqual(cfg['titles'][2]['headline'], 'New logo and brighter colours')
            self.assertEqual(cfg['callouts'], [])
            self.assertNotIn('Kopi', str(cfg))
            self.assertNotIn('shelf', str(cfg))
        recipe = next(r for r in load_recipes() if r['id'] == 'before-after')
        self.assertNotIn('prompt', public_recipe(recipe))

    def test_languages_and_shorter_revisions_are_explicit(self):
        timeline = self.generate()
        plan = timeline['creative_plan']
        for language, expected in (('en', 'BEFORE'), ('ms', 'SEBELUM'), ('zh', '之前')):
            translated = copy.deepcopy(plan)
            translated['language'] = language
            cfg = recipe_config(translated, {}, {'change': '新标志和更鲜明的颜色'})
            self.assertEqual(cfg['tags'][0], expected)
        with self.assertRaisesRegex(PlanError, 'fixed 15.6-second'):
            self.demo.director.generate_plan(self.workspace, 'before-after',
                                            {'change': 'New logo'}, self.keys, '16:9',
                                            previous=plan, change='Make it shorter')
        with self.assertRaisesRegex(PlanError, '8 words'):
            validate_change({'change': 'one two three four five six seven eight nine'}, 'en')

    def test_portrait_requests_and_skill_score_survive_content_workflow(self):
        with patch.object(self.demo.pool, 'submit') as submit, patch.object(self.demo, 'run') as run:
            run.side_effect = lambda job: job.update(status='ready_for_review')
            item = self.demo.content.request({'workspace_id': self.workspace, 'template': 'before-after',
                                              'inputs': {'change': 'New logo'}, 'asset_keys': self.keys,
                                              'formats': ['4:5'], 'permission': True})
            task, *args = submit.call_args.args
            task(*args)
        saved = self.demo.state['content_items'][item['id']]
        self.assertEqual(saved['progress'], 'ready')
        self.assertEqual(saved['music']['file'], 'before-after-score-v1')
        job = self.demo.state['jobs'][-1]
        self.assertIn('before_after_reel', job['timeline'])
        self.assertEqual(job['timeline']['tracks']['audio'], [])

    def test_mismatched_frames_fail_before_encoding(self):
        from editor.timeline_render import render_timeline
        timeline = self.generate()
        Image.new('RGB', (240, 320), 'white').save(self.demo.store.path(self.keys[1]))
        with self.assertRaisesRegex(PlanError, 'matching framing'):
            render_timeline(timeline, self.demo.store, self.root / 'render')
        with patch.object(self.demo.director, 'describe_photos') as describe:
            with self.assertRaisesRegex(PlanError, 'matching framing'):
                self.generate()
            describe.assert_not_called()

    def test_older_slideshow_regenerates_with_fixed_beat_duration(self):
        previous = self.generate()['creative_plan']
        previous['scenes'][0]['out'] = previous['scenes'][1]['in'] = 7.5
        previous['scenes'][1]['out'] = 15
        timeline = self.demo.director.generate_plan(self.workspace, 'before-after',
                                                   {'change': 'New logo and brighter colours'}, self.keys, '16:9', previous=previous)
        self.assertAlmostEqual(timeline['duration'], DURATION)
        self.assertEqual(timeline['before_after_reel']['version'], 1)

    def test_identical_images_have_safe_subject_bounds(self):
        image = Image.new('RGB', (120, 80), 'white')
        self.assertEqual(engine().Reel.detect_subject(image, image), [0, 0, 120, 80])


if __name__ == '__main__':
    unittest.main()
