import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from editor.local import Demo, LocalStore
from editor.module import render_preview
from editor.plan import PlanError
from editor.tests.test_engine import fixture


class LocalTests(unittest.TestCase):
    def test_legacy_preview_coexists_with_modern_content_jobs(self):
        with tempfile.TemporaryDirectory() as root:
            demo=Demo(root)
            plan=fixture();plan['workspace_id']='local'
            demo.state['assets']=[{'key':key} for key in ('test/font.ttf','test/logo.png','test/clip.mp4')]
            demo.state['jobs']=[{'id':'modern-job','status':'ready_for_review','timeline':{'project_id':'modern'}}]
            with patch.object(demo.pool,'submit'):
                self.assertEqual(len(demo.submit(plan)),len(plan['formats']))
            demo.pool.shutdown();demo.transcription_pool.shutdown()

    def test_storage_rejects_escape(self):
        with tempfile.TemporaryDirectory() as root:
            store = LocalStore(root)
            for key in ('../private', '/private', 'local/../../private', 'C:/private'):
                with self.assertRaises(PlanError):
                    store.path(key)

    def test_versions_are_immutable_and_duplicate_submission_reuses_jobs(self):
        with tempfile.TemporaryDirectory() as root:
            demo = Demo(root)
            plan = fixture()
            plan['workspace_id'] = 'local'
            demo.state['assets'] = [{'key': key} for key in ('test/font.ttf', 'test/logo.png', 'test/clip.mp4')]
            with patch.object(demo.pool, 'submit') as submit:
                first = demo.submit(plan)
                self.assertEqual(demo.submit(copy.deepcopy(plan)), first)
                self.assertEqual(submit.call_count, 4)
                changed = copy.deepcopy(plan)
                changed['title'] = 'Changed'
                with self.assertRaises(PlanError):
                    demo.submit(changed)
            demo.pool.shutdown()
            reopened = Demo(root)
            self.assertTrue(all(j['status'] == 'failed' for j in reopened.state['jobs']))
            reopened.pool.shutdown()

    def test_host_adapter_rejects_cross_workspace_assets_before_reading(self):
        with tempfile.TemporaryDirectory() as root:
            plan = fixture()
            plan['workspace_id'] = 'another'
            with self.assertRaises(PlanError):
                render_preview(plan, '16:9', LocalStore(root), Path(root) / 'scratch', 'abc123')
