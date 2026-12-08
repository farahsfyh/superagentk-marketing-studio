import os
import tempfile
import unittest
from datetime import datetime
from unittest.mock import patch
from uuid import uuid4

from PIL import Image
from providers.llm import ModelError

from editor.campaigns import Campaigns, KL
from editor.local import Demo
from editor.plan import PlanError


class CampaignTest(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root = root.name
        env = patch.dict(os.environ, {'AUTOPILOT_TEXT_PROVIDER': 'mock',
                                      'AUTOPILOT_VISION_PROVIDER': 'mock',
                                      'EDITOR_PUBLISHER_CONFIG': ''})
        env.start()
        self.addCleanup(env.stop)
        self.demo = self.open()
        self.photos = [f'local/assets/test-{i}.jpg' for i in range(12)]
        for key in self.photos:
            path = self.demo.store.path(key)
            path.parent.mkdir(parents=True, exist_ok=True)
            Image.new('RGB', (80, 60), 'seagreen').save(path)
            self.demo.state['assets'].append({'key': key, 'kind': 'image'})
        self.workspace = self.demo.save_brand_profile({'profile': {
            'business_name': 'Example Studio', 'one_line_description': 'Runs courses.',
            'languages': ['en'], 'default_cta': 'Contact our team',
            'photo_library': [{'asset_key': key, 'tags': ['product']} for key in self.photos],
        }})['id']
        self.demo.post_queue.config[self.workspace] = {
            'best_times': {'IG': '09:00', 'FB': '18:30'},
            'generation_concurrency': 1,
        }
        self.demo.post_queue.now = lambda: self.demo.campaigns.now().isoformat()

    def open(self):
        demo = Demo(self.root)
        self.addCleanup(demo.pool.shutdown)
        # Sunday UTC is Monday in Kuala Lumpur.
        demo.campaigns = Campaigns(demo, lambda: datetime.fromisoformat('2026-12-06T19:00:00+00:00'))
        return demo

    def rule(self, **changes):
        return {'workspace_id': self.workspace, 'platforms': ['IG', 'FB'],
                'templates': ['before-after'], 'inputs': {'before-after': {'change': 'New shelves'}},
                'permission': True, 'enabled': True, 'reviewed': True, 'rate': 3, **changes}

    def plan(self):
        payload = {'id': uuid4().hex, 'workspace_id': self.workspace, 'platforms': ['IG', 'FB'],
                   'permission': True, 'brief': 'Course promo, 20% off all courses, 1–14 March 2027, 3 posts a week'}
        plan = self.demo.campaigns.request(payload)
        self.assertEqual(self.demo.campaigns.request(payload), plan)
        return plan

    def accept(self, plan, selected):
        self.demo.campaigns.change({'id': plan['id'], 'accepted': selected, 'reviewed': True})

    def render_ok(self, job):
        key = 'local/outputs/test.mp4'
        path = self.demo.store.path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'test video placeholder')
        job.update(status='ready_for_review', result={'video_key': key})

    def source_plan(self):
        return self.demo.campaigns.request({'id':uuid4().hex,'engine':'source-v1','workspace_id':self.workspace,'platforms':['IG','FB'],'permission':True,'brief':'Explain our onboarding','start':'2027-03-01','end':'2027-03-07','rate':2,'templates':['document-to-explainer','quiz-drop'],'inputs':{'document-to-explainer':{'source_text':'Open the portal; Upload your files'},'quiz-drop':{'source_text':'Our team runs 24 workshops'}}})

    def test_new_campaign_uses_sources_without_retired_questionnaires(self):
        plan=self.source_plan()
        self.assertEqual([row['template'] for row in plan['items']],['document-to-explainer','quiz-drop'])
        self.assertTrue(all(row['engine']=='source-v1' and row['source_text'] for row in plan['items']))
        self.assertFalse(self.demo.state['content_items'])

    def test_source_campaign_dispatch_preserves_row_and_approval(self):
        plan=self.source_plan()
        self.accept(plan,[plan['items'][0]['id']])
        with patch.object(self.demo.pool,'submit'):
            self.demo.campaigns.dispatch(self.demo.state['campaigns'][plan['id']])
        item=self.demo.state['content_items'][plan['items'][0]['id']]
        self.assertEqual(item['engine'],'source-v1')
        self.assertEqual(item['campaign']['deliveries'],plan['items'][0]['deliveries'])
        self.assertEqual(item['status'],'draft')
        self.assertEqual(item['source_text'],'Open the portal; Upload your files')

    def test_weekly_source_media_rotates_without_repeating(self):
        self.demo.campaigns.rule(self.rule(engine='source-v1',templates=['recap-story-arc'],inputs={'recap-story-arc':{'asset_keys':self.photos}},rate=3))
        plan=self.demo.campaigns.weekly(self.workspace)
        keys=[key for row in plan['items'] for key in row['asset_keys']]
        self.assertEqual(len(keys),len(set(keys)))
        self.assertEqual(set(keys),set(self.photos))

    def test_weekly_source_rule_validates_before_enabling(self):
        with self.assertRaisesRegex(PlanError,'Add a topic'):
            self.demo.campaigns.rule(self.rule(engine='source-v1',templates=['quiz-drop'],inputs={}))
        self.assertNotIn(self.workspace,self.demo.state['campaign_rules'])
        saved=self.demo.campaigns.rule(self.rule(engine='source-v1',templates=['quiz-drop'],inputs={'quiz-drop':{'source_text':'We run 24 workshops'}}))
        self.assertEqual(saved['engine'],'source-v1')
        self.assertEqual(self.demo.campaigns.weekly(self.workspace)['items'][0]['template'],'quiz-drop')

    def test_two_weeks_dates_and_removal(self):
        plan = self.plan()
        self.assertEqual([row['date'] for row in plan['items']],
                         ['2027-03-02', '2027-03-04', '2027-03-06',
                          '2027-03-09', '2027-03-11', '2027-03-13'])
        self.assertEqual([g['schedule_at'] for g in plan['items'][0]['deliveries']],
                         ['2027-03-02T09:00:00+08:00', '2027-03-02T18:30:00+08:00'])
        for row in plan['items']:
            self.assertEqual(row['template'], 'promo-offer')
            self.assertEqual(row['inputs'], {'offer': '20% off all courses', 'date': '2027-03-14',
                                              'cta': 'Contact our team'})
        self.assertEqual(len({row['angle'] for row in plan['items']}), 3)
        only = plan['items'][0]['id']
        self.accept(plan, [only])
        with patch.object(self.demo, 'run', side_effect=self.render_ok):
            self.demo.campaigns.tick()
            self.demo.pool.shutdown(wait=True)
        self.demo.campaigns.tick()
        self.assertEqual(list(self.demo.state['content_items']), [only])
        self.assertEqual(self.demo.state['content_items'][only]['status'], 'draft')
        self.assertEqual(self.demo.state['campaigns'][plan['id']]['status'], 'complete')
        self.assertEqual(self.demo.state['campaigns'][plan['id']]['items'][1]['status'], 'removed')

    def test_explicit_api_dates_and_missing_year_or_offer_expiry(self):
        prepared = {'id': uuid4().hex, 'workspace_id': self.workspace, 'platforms': ['IG'],
                    'permission': True, 'start': '2027-03-01', 'end': '2027-03-14'}
        plan = self.demo.campaigns.request({**prepared,
            'brief': 'Course promo, 20% off all courses, expires 2027-03-14, 3 posts a week'})
        self.assertEqual(len(plan['items']), 6)
        with self.assertRaisesRegex(PlanError, 'including the year'):
            self.demo.campaigns.request({**prepared, 'id': uuid4().hex, 'start': '', 'end': '',
                'brief': 'Course promo, 20% off all courses, 1–14 March, 3 posts a week'})
        with self.assertRaisesRegex(PlanError, 'Date to feature in the promotion'):
            self.demo.campaigns.request({**prepared, 'id': uuid4().hex,
                'brief': 'Course promo, 20% off all courses, 3 posts a week'})

    def test_weekly_dry_run_and_persisted_monday_run(self):
        self.assertEqual(self.demo.state['campaign_rules'], {})
        dry = self.demo.campaigns.dry_run(self.rule())
        self.assertTrue(dry['dry_run'])
        self.assertTrue(all(row['date'] >= '2026-12-14' for row in dry['items']))
        self.assertEqual(self.demo.state['campaigns'], {})
        self.assertEqual(self.demo.state['content_items'], {})
        self.demo.campaigns.rule(self.rule())
        with patch.object(self.demo.pool, 'submit') as submit:
            self.demo.campaigns.tick()
            self.demo.campaigns.tick()
        self.assertEqual(submit.call_count, 1)
        plan = next(iter(self.demo.state['campaigns'].values()))
        allocated = [key for row in plan['items'] for key in row['asset_keys']]
        self.assertEqual(len(set(allocated)), 6)
        hydrated = self.open()
        with patch.object(hydrated.pool, 'submit'):
            hydrated.campaigns.tick()
        self.assertEqual(list(hydrated.state['campaigns']), [plan['id']])
        self.assertEqual(hydrated.state['content_items'][plan['items'][0]['id']]['status'], 'failed')
        later = datetime.fromisoformat('2026-12-14T01:00:00+08:00')
        hydrated.campaigns.now = lambda: later
        preview = hydrated.campaigns.dry_run(self.rule())
        self.assertTrue(set(allocated).isdisjoint(key for row in preview['items'] for key in row['asset_keys']))

    def test_cap_denies_render_and_notifies(self):
        plan = self.plan()
        key = plan['items'][0]['id']
        self.accept(plan, [key])
        with patch.dict(os.environ, {'AUTOPILOT_WORKSPACE_CAP_USD': '1',
                                     'AUTOPILOT_TEXT_CALL_ESTIMATE_USD': '0.01'}):
            self.demo.post_queue.config[self.workspace]['generation_cap_usd'] = '0'
            ledger = self.demo.director.state
            ledger.initialize()
            adapter = type('Adapter', (), {'provider': 'openai', 'model': 'test'})()
            with self.assertRaisesRegex(ModelError, 'workspace_cap'):
                ledger.reserve(self.workspace, adapter, 'text')
            ledger.reserve('another-workspace', adapter, 'text')
        real_generate = self.demo.director.state.generate
        def limited(workspace, adapter, purpose, *args, **kwargs):
            if purpose == 'text':
                raise ModelError('workspace_cap')
            return real_generate(workspace, adapter, purpose, *args, **kwargs)
        with patch.object(self.demo.director.state, 'generate', side_effect=limited), patch.object(
                self.demo, 'run') as render:
            self.demo.campaigns.tick()
            self.demo.pool.shutdown(wait=True)
        render.assert_not_called()
        self.assertEqual(self.demo.state['content_items'][key]['status'], 'failed')
        self.assertIn('Workspace usage cap reached.',
                      [n['message'] for n in self.demo.state['campaign_notifications'].values()])

    def test_mock_platform_groups_dispatch_only_when_due_and_once(self):
        plan = self.plan()
        key = plan['items'][0]['id']
        self.accept(plan, [key])
        profile = dict(self.demo.state['brand_kits'][self.workspace]['profile'], approval='auto')
        self.demo.save_brand_profile({'workspace_id': self.workspace, 'profile': profile})
        with patch.object(self.demo, 'run', side_effect=self.render_ok):
            self.demo.campaigns.tick()
            self.demo.pool.shutdown(wait=True)
        items = self.demo.state['content_items']
        primary, extra = items[key], items[key + '-1']
        self.assertEqual(primary['render_job_ids'], extra['render_job_ids'])
        self.demo.post_queue.tick()
        self.assertEqual([a['status'] for a in (primary, extra)], ['scheduled', 'scheduled'])
        self.demo.campaigns.now = lambda: datetime(2027, 3, 2, 10, tzinfo=KL)
        self.demo.post_queue.tick()
        self.assertEqual([a['status'] for a in (primary, extra)], ['posted', 'scheduled'])
        self.demo.campaigns.now = lambda: datetime(2027, 3, 2, 19, tzinfo=KL)
        self.demo.post_queue.tick()
        self.demo.post_queue.tick()
        self.assertEqual([a['status'] for a in (primary, extra)], ['posted', 'posted'])
        self.assertEqual([a['post_attempts'] for a in (primary, extra)], [1, 1])

    def test_incomplete_brand_notifies_and_migration_preserves_state(self):
        self.demo.campaigns.rule(self.rule())
        self.demo.state['brand_kits'][self.workspace]['profile']['one_line_description'] = ''
        self.demo.campaigns.tick()
        self.assertEqual(self.demo.state['campaigns'], {})
        self.assertIn('Brand Profile', next(iter(self.demo.state['campaign_notifications'].values()))['message'])
        state = self.demo.state
        state['projects']['kept'] = {'id': 'kept'}
        state.pop('campaign_version')
        state.pop('campaign_rules')
        self.demo.save()
        reopened = self.open()
        self.assertEqual(reopened.state['campaign_version'], 1)
        self.assertEqual(reopened.state['campaign_rules'], {})
        self.assertIn('kept', reopened.state['projects'])
