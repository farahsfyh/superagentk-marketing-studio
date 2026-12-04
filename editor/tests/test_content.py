import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from editor.local import Demo
from editor.plan import PlanError
from editor.template_recipes import load_recipes


class ContentWorkflowTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        config = patch.dict(os.environ, {
            'AUTOPILOT_TEXT_PROVIDER': 'mock', 'AUTOPILOT_VISION_PROVIDER': 'mock',
        })
        config.start()
        self.addCleanup(config.stop)
        self.demo = Demo(self.root)
        self.addCleanup(self.demo.pool.shutdown)
        self.keys = [f'local/assets/story-{i}.jpg' for i in range(5)]
        for key in self.keys:
            path = self.demo.store.path(key)
            path.parent.mkdir(parents=True, exist_ok=True)
            Image.new('RGB', (80, 60), 'seagreen').save(path)
            self.demo.state['assets'].append({'key': key, 'kind': 'image'})
        self.workspace = self.demo.save_brand_profile({'profile': {
            'business_name': 'Studio', 'languages': ['en'],
            'products_or_services': [{'name': 'Workshop', 'price_optional': 'RM 50'}],
            'photo_library': [{'asset_key': key, 'tags': ['product'] if index else []}
                              for index, key in enumerate(self.keys)],
        }})['id']

    def submit(self, payload, render=None):
        def render_ok(job):
            job.update(status='ready_for_review', result={'duration': job['timeline']['duration']})

        with patch.object(self.demo.pool, 'submit') as submit, patch.object(
                self.demo, 'run', side_effect=render or render_ok):
            accepted = self.demo.content.request(payload)
            self.assertEqual(accepted['progress'], 'queued')
            task, *arguments = submit.call_args.args
            task(*arguments)
        return self.demo.state['content_items'][accepted['id']]

    def initial(self, **changes):
        return {'workspace_id': self.workspace, 'template': 'showcase-tour',
                'asset_keys': self.keys[:3], 'permission': True, **changes}

    def test_generation_uses_current_owner_auto_approval(self):
        profile = dict(self.demo.state['brand_kits'][self.workspace]['profile'], approval='auto')
        self.demo.save_brand_profile({'workspace_id': self.workspace, 'profile': profile})
        item = self.submit(self.initial())
        self.assertEqual(item['progress'], 'ready')
        self.assertEqual(item['status'], 'scheduled')
        self.assertEqual(item['approval_source'], 'auto')
        self.assertEqual(item['post_id'], 'A000001')

    def test_formats_approval_revision_and_regeneration(self):
        item = self.submit(self.initial(formats=['9:16', '1:1', '16:9']))
        self.assertEqual(item['progress'], 'ready')
        self.assertEqual(item['status'], 'draft')
        self.assertIn('Workshop', item['captions']['caption_long'])
        self.assertLessEqual(len(item['captions']['caption_short']), 280)
        self.assertEqual(self.demo.state['brand_kits'][self.workspace]['profile']['approval'], 'review')
        self.assertEqual([job['timeline']['ratio'] for job in self.demo.state['jobs']], item['formats'])
        self.assertEqual({job['result']['duration'] for job in self.demo.state['jobs']}, {15})
        approved = self.demo.content.approve({'id': item['id']})
        self.assertEqual(approved['status'], 'approved')
        self.assertEqual(self.demo.content.approve({'id': item['id']}), approved)
        shorter = self.submit({'id': item['id'], 'change': 'Make it shorter'})
        self.assertEqual(shorter['parent_id'], item['id'])
        self.assertLess(shorter['creative_plan']['scenes'][-1]['out'], 15)
        self.assertEqual(approved, self.demo.state['content_items'][item['id']])
        original_ids = set(approved['render_job_ids'].values())
        self.assertFalse(original_ids.intersection(shorter['render_job_ids'].values()))
        regenerated = self.submit({'id': shorter['id']})
        self.assertEqual(regenerated['inputs'], approved['inputs'])
        self.assertNotEqual(regenerated['creative_plan'], shorter['creative_plan'])
        priced = self.submit({'id': item['id'], 'change': 'Put the price first'})
        self.assertEqual(priced['creative_plan']['title'], 'RM 50')
        malay = self.submit({'id': shorter['id'], 'change': 'More Malay'})
        self.assertEqual(malay['creative_plan']['language'], 'ms')
        self.assertEqual(malay['creative_plan']['scenes'][-1]['out'],
                         shorter['creative_plan']['scenes'][-1]['out'])

    def test_caption_rewrite_keeps_render_and_music_selection_survives_restart(self):
        item = self.submit(self.initial())
        before = item['captions']
        jobs = item['render_job_ids'].copy()
        rewritten = self.demo.content.rewrite_caption({'id': item['id']})
        self.assertNotEqual(before, rewritten['captions'])
        self.assertEqual(jobs, rewritten['render_job_ids'])
        self.demo.content.approve({'id': item['id']})
        with self.assertRaises(PlanError):
            self.demo.content.rewrite_caption({'id': item['id']})
        self.demo = Demo(self.root)
        self.addCleanup(self.demo.pool.shutdown)
        next_item = self.submit({'id': item['id']})
        self.assertEqual(item['music']['mood'], next_item['music']['mood'])
        self.assertEqual(item['music']['file'], next_item['music']['file'])
        self.assertEqual(next_item['music']['file'], 'showcase-score-v1')
        self.assertFalse(self.demo.state['jobs'][-1]['timeline']['tracks']['audio'])

    def test_tag_selection_and_validation(self):
        item = self.submit(self.initial(template='before-after', auto_select=True,
                                        inputs={'change': 'New shelves'}))
        recipe = next(recipe for recipe in load_recipes()
                      if recipe['id'] == 'before-after')
        self.assertEqual(item['asset_keys'], self.demo.content.library_selection(self.workspace, recipe))
        recipe['photos']['preferred_tags'] = ['product']
        self.assertEqual(self.demo.content.library_selection(self.workspace, recipe), self.keys[1:3])
        for data in (self.initial(permission=False), self.initial(asset_keys=[self.keys[0]] * 3),
                     self.initial(formats=['2:3']), self.initial(template='promo-offer')):
            with self.assertRaises(PlanError):
                self.demo.content.request(data)

    def test_worker_failure_and_restart_recovery(self):
        def fail(job):
            job['status'] = 'failed'

        item = self.submit(self.initial(), render=fail)
        self.assertEqual(item['status'], 'failed')
        with self.assertRaises(PlanError):
            self.demo.content.approve({'id': item['id']})
        with patch.object(self.demo.pool, 'submit'):
            pending = self.demo.content.request({'id': item['id']})
        with self.assertRaises(PlanError):
            self.demo.content.request({'id': pending['id']})
        reopened = Demo(self.root)
        self.addCleanup(reopened.pool.shutdown)
        self.assertEqual(reopened.state['content_items'][pending['id']]['status'], 'failed')
        recovered = self.submit({'id': item['id']})
        cannot_change = self.submit({'id': recovered['id'], 'change': 'Add a fictitious price of RM 299'})
        self.assertEqual(cannot_change['status'], 'failed')
        self.assertIsNone(cannot_change['creative_plan'])

    def test_legacy_migration_preserves_drafts_and_settings_are_explicit(self):
        previous = {'assets': [], 'jobs': [], 'projects': {'draft': {'id': 'draft'}}}
        other = self.root / 'legacy'
        other.mkdir()
        (other / 'state.json').write_text(json.dumps(previous), encoding='utf-8')
        migrated = Demo(other)
        self.addCleanup(migrated.pool.shutdown)
        self.assertEqual(migrated.state['projects'], previous['projects'])
        self.assertEqual(migrated.state['content_version'], 2)
        self.assertEqual(migrated.state['content_items'], {})
        self.assertFalse(migrated.state['settings']['advanced_editor'])
        migrated.save_settings({'advanced_editor': True})
        self.assertTrue(json.loads(migrated.record.read_text())['settings']['advanced_editor'])

    def test_v1_content_migration_preserves_approvals_and_output(self):
        item = self.submit(self.initial())
        approved = self.demo.content.approve({'id': item['id']})
        state = json.loads(self.demo.record.read_text(encoding='utf-8'))
        state['content_version'] = 1
        state.pop('last_content_music')
        legacy = state['content_items'][item['id']]
        legacy.pop('music')
        legacy.pop('captions')
        self.demo.record.write_text(json.dumps(state), encoding='utf-8')
        reopened = Demo(self.root)
        self.addCleanup(reopened.pool.shutdown)
        migrated = reopened.state['content_items'][item['id']]
        self.assertEqual(migrated['status'], 'approved')
        self.assertEqual(migrated['render_job_ids'], approved['render_job_ids'])
        self.assertEqual(migrated['captions'], {})
        self.assertEqual(reopened.state['last_content_music'], {})
