import json
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import TestCase
from unittest.mock import MagicMock, Mock

from editor.local import Demo
from editor.plan import PlanError
from editor.post_queue import PostQueue
from publishers import COLUMNS, DRIVE_DOWNLOAD, Retryable, SheetPublisher, WebhookPublisher


class QueueTest(TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.demo = Demo(self.root)
        self.addCleanup(self.demo.pool.shutdown)
        self.addCleanup(self.demo.transcription_pool.shutdown)
        self.workspace = self.demo.save_brand_profile({'profile': {'business_name': 'Studio',
                                                                    'languages': ['en']}})['id']
        self.clock = datetime(2026, 12, 3, 8, tzinfo=timezone.utc)
        self.queue = PostQueue(self.demo, {}, self.now)
        self.item = self.make_item('first')

    def now(self):
        return self.clock.isoformat()

    def make_item(self, name):
        video_key = f'local/outputs/{name}.mp4'
        video = self.demo.store.path(video_key)
        video.parent.mkdir(exist_ok=True, parents=True)
        video.write_bytes(b'test render')
        self.demo.state['jobs'].append({'id': name, 'status': 'ready_for_review',
                                        'result': {'video_key': video_key}})
        item = {'id': name, 'workspace_id': self.workspace, 'status': 'draft', 'progress': 'ready',
                'captions': {'caption_long': 'Caption', 'caption_short': 'Short'},
                'formats': ['9:16'], 'render_job_ids': {'9:16': name}}
        self.demo.state['content_items'][name] = item
        self.demo.save()
        return item

    def advance(self, minutes):
        self.clock += timedelta(minutes=minutes)

    def schedule(self, *, item=None, minute=0, **options):
        item = self.item if item is None else item
        return self.queue.change({'id': item['id'], 'approve': True, 'platforms': ['IG', 'X'],
                                  'schedule_at': (self.clock + timedelta(minutes=minute)).isoformat(),
                                  **options}, 'schedule')

    def test_approval_due_time_restart_and_unique_ids(self):
        self.queue.tick()
        self.assertEqual(self.item['status'], 'draft')
        self.demo.content.approve({'id': self.item['id']})
        self.queue.tick()
        self.assertEqual(self.item['status'], 'approved')
        self.schedule(minute=2)
        self.advance(1)
        self.queue.tick()
        self.assertEqual(self.item['status'], 'scheduled')

        migrated = Demo(self.root)
        self.addCleanup(migrated.pool.shutdown)
        self.addCleanup(migrated.transcription_pool.shutdown)
        queue = PostQueue(migrated, {}, self.now)
        self.advance(1)
        queue.tick()
        queue.tick()
        restored = migrated.state['content_items'][self.item['id']]
        self.assertEqual(restored['status'], 'posted')
        self.assertEqual(restored['post_id'], 'A000001')
        self.assertEqual({row['status'] for row in restored['post_results'].values()}, {'posted'})
        outbox = list((self.root / 'local/outbox').iterdir())
        self.assertEqual([path.name for path in outbox], ['A000001.json'])
        self.assertEqual(json.loads(outbox[0].read_text())['Caption (Twitter)'], 'Short')

    def test_reschedule_unschedule_delete_and_no_post_id_reuse(self):
        with self.assertRaises(PlanError):
            self.schedule(approve=False)
        self.assertEqual(self.demo.state['queue_sequence'], 0)
        self.schedule(minute=2)
        self.schedule(minute=4)
        self.assertEqual(self.item['post_id'], 'A000001')
        self.queue.change({'id': self.item['id']}, 'unschedule')
        self.advance(5)
        self.queue.tick()
        self.assertEqual(self.item['status'], 'approved')
        self.queue.change({'id': self.item['id']}, 'delete')
        self.assertNotIn(self.item['id'], self.demo.state['content_items'])
        second = self.make_item('second')
        self.assertEqual(self.schedule(item=second)['post_id'], 'A000002')

    def test_auto_requires_current_owner_setting(self):
        profile = self.demo.state['brand_kits'][self.workspace]['profile']
        self.queue.auto_schedule(self.item)
        self.assertEqual(self.item['status'], 'draft')
        profile['approval'] = 'auto'
        self.queue.auto_schedule(self.item)
        self.assertEqual(self.item['status'], 'scheduled')
        profile['approval'] = 'review'
        self.queue.tick()
        self.assertEqual(self.item['status'], 'draft')
        self.assertIsNone(self.item['schedule_at'])
        profile['approval'] = 'auto'
        self.queue.auto_schedule(self.item)
        self.queue.tick()
        self.assertEqual(self.item['status'], 'posted')

    def test_retries_use_same_delivery_key_and_stop_after_five_failures(self):
        publisher = Mock()
        publisher.publish.side_effect = Retryable('Destination unavailable.')
        self.queue.factory = Mock(return_value=publisher)
        key = self.schedule()['delivery_key']
        self.queue.tick()
        self.queue.tick()
        self.assertEqual(publisher.publish.call_count, 1)
        self.assertEqual(self.item['status'], 'scheduled')
        with self.assertRaises(PlanError):
            self.queue.change({'id': self.item['id']}, 'unschedule')
        for delay in (1, 2, 4, 8):
            self.advance(delay)
            self.queue.tick()
        self.assertEqual(publisher.publish.call_count, 5)
        self.assertTrue(all(call.args[0]['delivery_key'] == key for call in publisher.publish.call_args_list))
        self.assertEqual(self.item['status'], 'failed')
        self.assertEqual(self.item['post_results']['IG']['error'], 'Destination unavailable.')

    def test_webhook_callback_auth_partial_and_terminal_results(self):
        from secrets import token_urlsafe
        token = token_urlsafe()
        self.queue.config[self.workspace] = {'publisher': 'webhook', 'callback_token': token}
        publisher = Mock()
        publisher.publish.return_value = {}
        self.queue.factory = Mock(return_value=publisher)
        self.schedule()
        self.queue.tick()
        self.assertEqual(self.item['status'], 'submitted')
        headers = {'Authorization': 'Bearer ' + token, 'Idempotency-Key': self.item['delivery_key']}
        receipt = {'Post ID': self.item['post_id'], 'Posted At': self.now(),
                   'Result': {'IG': {'status': 'posted'}}}
        with self.assertRaises(PlanError):
            self.queue.callback({}, receipt)
        self.queue.callback(headers, receipt)
        self.assertEqual(self.item['status'], 'submitted')
        self.assertEqual(self.item['post_results']['IG']['status'], 'posted')
        receipt['Result'] = {'X': {'status': 'failed', 'error': 'Account disconnected'}}
        self.queue.callback(headers, receipt)
        self.queue.callback(headers, receipt)
        self.assertEqual(self.item['status'], 'failed')
        self.assertEqual(self.item['post_results']['X']['error'], 'Account disconnected')

    def test_migration_keeps_old_approvals_without_scheduling(self):
        self.demo.content.approve({'id': self.item['id']})
        for key in ('queue_version', 'queue_sequence', 'queue_installation'):
            self.demo.state.pop(key)
        self.demo.save()
        migrated = Demo(self.root)
        self.addCleanup(migrated.pool.shutdown)
        self.addCleanup(migrated.transcription_pool.shutdown)
        self.assertEqual(migrated.state['queue_version'], 1)
        self.assertEqual(migrated.state['content_items'][self.item['id']]['status'], 'approved')
        self.assertNotIn('post_id', migrated.state['content_items'][self.item['id']])


class PublisherTest(TestCase):
    due = '2026-12-03T08:00:00+00:00'

    def setUp(self):
        self.item = {'post_id': 'A000001', 'delivery_key': 'installation-A000001',
                     'drive_file_id': 'driveMp4QA00',
                     'captions': {'caption_long': 'Caption', 'caption_short': 'Short'}}
        self.media = Mock()
        self.media.url.return_value = DRIVE_DOWNLOAD + self.item['drive_file_id']

    def test_sheet_exact_row_retry_after_lost_response_and_failed_platform(self):
        rows = [list(COLUMNS)]
        values = MagicMock()
        values.get.return_value.execute.side_effect = lambda: {'values': rows}

        def fail_after_append(**kwargs):
            rows.extend(kwargs['body']['values'])
            request = Mock()
            request.execute.side_effect = TimeoutError()
            return request

        values.append.side_effect = fail_after_append
        sheet = SheetPublisher({'sheet_id': 'sheetPostQA0', 'sheet_tab': "Owner's queue"},
                               media=self.media, values=values)
        with self.assertRaises(Retryable):
            sheet.publish(self.item, ['IG', 'X'], self.due)
        self.assertEqual(rows[1], ['A000001', 'Video', self.media.url.return_value,
                                   'Caption', 'Short', 'Scheduled', self.due, '', ''])
        self.assertEqual(values.append.call_args.kwargs['valueInputOption'], 'RAW')
        self.assertEqual(values.append.call_args.kwargs['range'], "'Owner''s queue'!A:I")
        self.assertEqual(sheet.publish(self.item, ['IG', 'X'], self.due), {})
        self.assertEqual(values.append.call_count, 1)
        self.assertEqual(self.media.url.call_count, 1)
        rows[1][-2:] = [self.due, json.dumps({'IG': {'status': 'posted'},
                                             'X': {'status': 'failed', 'error': 'Account disconnected'}})]
        self.assertEqual(sheet.sync(self.item, ['IG', 'X']), {
            'IG': {'status': 'posted', 'posted_at': self.due},
            'X': {'status': 'failed', 'error': 'Account disconnected'},
        })
        with self.assertRaises(PlanError):
            sheet.publish(dict(self.item, drive_file_id='differentID'), ['IG', 'X'], self.due)

    def test_webhook_posts_exact_json_and_idempotency_headers(self):
        opener = MagicMock()
        opener.open.return_value.__enter__.return_value.read.side_effect = [
            b'{"accepted":true}',
            json.dumps({'Posted At': self.due, 'Result': {'IG': {'status': 'posted'}}}).encode(),
        ]
        hook = WebhookPublisher({'webhook_url': 'https://example.invalid/post'}, media=self.media, opener=opener)
        self.assertEqual(hook.publish(self.item, ['IG'], self.due), {})
        self.assertEqual(hook.publish(self.item, ['IG'], self.due),
                         {'IG': {'status': 'posted', 'posted_at': self.due}})
        requests = [call.args[0] for call in opener.open.call_args_list]
        for request in requests:
            self.assertEqual(request.get_method(), 'POST')
            self.assertEqual(request.get_header('Idempotency-key'), self.item['delivery_key'])
            self.assertEqual(request.get_header('X-post-platforms'), 'IG')
            body = json.loads(request.data)
            self.assertEqual(tuple(body), COLUMNS)
            self.assertEqual(body['Video URL'], self.media.url.return_value)
            self.assertEqual(body['Schedule At'], self.due)
