"""Durable scheduling and reconciliation for generated content."""
import copy
import hashlib
import hmac
import json
import logging
import os
from datetime import datetime, timedelta, timezone
from threading import Event, Lock, Thread
from uuid import uuid4

from publishers import PLATFORMS, POST_ID, Retryable, configured_publisher, normalize_result

from .content import timestamp
from .plan import PlanError, require

LOG = logging.getLogger(__name__)
MAX_ATTEMPTS = 5


def migrate_queue(state):
    """Add the queue sequence and installation identity without scheduling old drafts."""
    version = state.get('queue_version', 0)
    require(version in (0, 1), 'Unsupported local queue version.')
    if not version:
        state.update(queue_version=1, queue_sequence=0, queue_installation=uuid4().hex)


def utc(value):
    require(isinstance(value, str) and len(value) <= 40, 'Choose a valid schedule time.')
    try:
        date = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if date.tzinfo is not None:
            return date.astimezone(timezone.utc).isoformat()
    except (OverflowError, ValueError):
        raise PlanError('Choose a valid schedule time.') from None
    raise PlanError('Include the time zone for the schedule.')


def load_config(workspace_id=None):
    filename = os.getenv('EDITOR_PUBLISHER_CONFIG')
    if not filename:
        return {}
    with open(filename, encoding='utf-8') as config_file:
        config = json.load(config_file)
    require(isinstance(config, dict) and all(isinstance(value, dict) for value in config.values()),
            'Supply publisher settings by workspace ID.')
    if workspace_id is not None:
        config = {workspace_id: config[workspace_id]} if workspace_id in config else {}
    for settings in config.values():
        for field in ('oauth', 'webhook_token', 'callback_token'):
            require(field not in settings, 'Read publisher credentials from environment variables.')
        for field in ('oauth', 'webhook_url', 'webhook_token', 'callback_token'):
            name = settings.pop(field + '_env', None)
            if name is None:
                continue
            require(isinstance(name, str) and name and os.getenv(name),
                    'A publishing environment variable is missing.')
            value = os.environ[name]
            if field == 'oauth':
                try:
                    value = json.loads(value)
                except ValueError:
                    raise PlanError('The Google OAuth environment variable must contain JSON.') from None
                require(isinstance(value, dict), 'The Google OAuth environment variable must contain an object.')
            settings[field] = value
    return config


class PostQueue:
    def __init__(self, demo, config=None, now=None, factory=configured_publisher):
        self.demo = demo
        scope = getattr(demo, 'workspace_id', 'local')
        self.config = load_config(scope if scope != 'local' else None) if config is None else config
        self.now = now or timestamp
        self.factory = factory
        self.tick_lock = Lock()
        self.stop = Event()

    def start(self):
        self.thread = Thread(target=self.run, name='post-queue', daemon=True)
        self.thread.start()

    def close(self):
        self.stop.set()
        self.thread.join()

    def run(self):
        while not self.stop.is_set():
            try:
                self.tick()
            except Exception:
                # Metadata and transport errors can include private destinations or tokens.
                LOG.error('The content queue could not complete a scheduler check.')
            self.stop.wait(60)

    def settings(self, workspace_id):
        config = self.config.get(workspace_id, {})
        require(config.get('publisher', 'mock') in ('mock', 'sheet', 'webhook'),
                'Choose a supported publisher in the workspace configuration.')
        platforms = config.get('platforms', list(PLATFORMS))
        self.validate_platforms(platforms)
        return config, platforms

    @staticmethod
    def validate_platforms(platforms):
        require(isinstance(platforms, list) and platforms
                and all(isinstance(p, str) and p in PLATFORMS for p in platforms)
                and len(platforms) == len(set(platforms)), 'Choose one or more distinct platforms.')

    @staticmethod
    def destination(config):
        keys = ('publisher', 'drive_folder', 'sheet_id', 'sheet_tab', 'webhook_url', 'platforms')
        return hashlib.sha256(json.dumps({key: config.get(key) for key in keys},
                                         sort_keys=True).encode()).hexdigest()

    def approval_mode(self, item):
        kit = self.demo.state['brand_kits'].get(item['workspace_id'], {})
        return kit.get('profile', {}).get('approval', 'review')

    def schedule(self, item, schedule_at, platforms=None, approval=None):
        """Stage a schedule under the state lock. The caller commits it with its change."""
        config, defaults = self.settings(item['workspace_id'])
        schedule_at = utc(schedule_at)
        platforms = defaults if platforms is None else platforms
        self.validate_platforms(platforms)
        kind = config.get('publisher', 'mock')
        require(kind != 'sheet' or set(platforms) == set(defaults),
                'Select every platform configured for this sheet workflow.')
        state = self.demo.state
        post_id = item.get('post_id')
        if not post_id:
            sequence = state['queue_sequence'] + 1
            require(sequence <= 999999, 'This installation has exhausted its Post IDs.')
            post_id = f'A{sequence:06d}'
            state['queue_sequence'] = sequence
        item.update(status='scheduled', post_id=post_id, platforms=list(platforms),
                    schedule_at=schedule_at, approval_source=approval or 'owner',
                    publisher=kind, destination=self.destination(config),
                    delivery_key=state['queue_installation'] + '-' + post_id,
                    post_results={}, post_attempts=0)
        for field in ('next_attempt_at', 'post_error', 'posted_at'):
            item.pop(field, None)

    def auto_schedule(self, item):
        if self.approval_mode(item) != 'auto' or item.get('campaign_revision'):
            return
        try:
            if item.get('campaign'):
                if item['campaign']['source'] == 'weekly' and not self.demo.state['campaign_rules'].get(
                        item['workspace_id'], {}).get('enabled'):
                    return
                return self.schedule_campaign(item, 'auto')
            else:
                self.schedule(item, item.get('requested_schedule_at') or self.now(), approval='auto')
        except PlanError as error:
            item['post_error'] = str(error)

    def schedule_campaign(self, item, approval):
        groups = item['campaign']['deliveries']
        _, enabled = self.settings(item['workspace_id'])
        require(all(set(group['platforms']) <= set(enabled) for group in groups),
                'The workspace publishing platforms changed. Review the planned platforms.')
        require(all(utc(group['schedule_at']) > utc(self.now()) for group in groups),
                'A planned publishing time has passed. Review and choose a new time.')
        # Stage every group before applying any changes. All groups share the same rendered media.
        staged = [copy.deepcopy(item)]
        items = self.demo.state['content_items']
        sequence = self.demo.state['queue_sequence']
        try:
            for index, group in enumerate(groups):
                if index:
                    staged.append({**copy.deepcopy(item), 'id': f"{item['id']}-{index}",
                                   'delivery_copy': True})
                    require(staged[-1]['id'] not in items, 'This campaign already has scheduled deliveries.')
                self.schedule(staged[-1], group['schedule_at'], group['platforms'], approval)
        except PlanError:
            self.demo.state['queue_sequence'] = sequence
            raise
        item.update(staged[0])
        copies = {copy_item['id']: copy_item for copy_item in staged[1:]}
        items.update(copies)
        return copies

    def change(self, payload, operation):
        require(isinstance(payload, dict) and isinstance(payload.get('id'), str), 'Choose content.')
        demo = self.demo
        with demo.lock:
            items = demo.state['content_items']
            item = items.get(payload['id'])
            require(item, 'Unknown content.')
            before = copy.deepcopy(item)
            sequence = demo.state['queue_sequence']
            new_deliveries = ()
            try:
                if operation == 'delete':
                    require(item['progress'] in ('ready', 'failed')
                            and (not item.get('post_attempts') or item['status'] in ('posted', 'failed')),
                            'Wait until this item has finished.')
                    del items[item['id']]
                elif operation == 'unschedule':
                    require(item['status'] == 'scheduled' and not item['post_attempts'],
                            'This post has already reached the publishing worker.')
                    if item['approval_source'] == 'owner':
                        item['status'] = 'approved'
                    else:
                        item['status'] = 'draft'
                    item.pop('schedule_at')
                else:
                    require(operation == 'schedule', 'Unknown queue operation.')
                    require(item['progress'] == 'ready' and item['status'] in ('draft', 'approved', 'scheduled')
                            and not item.get('post_attempts'), 'This item cannot be scheduled.')
                    if item['status'] == 'draft':
                        require(payload.get('approve') is True, 'Approve this draft first.')
                    item.setdefault('approved_at', self.now())
                    if payload.get('planned') is True:
                        require(item.get('campaign') and not item.get('delivery_copy')
                                and not item.get('post_id'), 'Choose an unscheduled campaign draft.')
                        new_deliveries = self.schedule_campaign(item, 'owner')
                    else:
                        self.schedule(item, payload.get('schedule_at'), payload.get('platforms'))
                demo.save()
            except (OSError, ValueError):
                item.clear()
                item.update(before)
                items[item['id']] = item
                demo.state['queue_sequence'] = sequence
                for key in new_deliveries:
                    items.pop(key)
                raise
            return {'id': item['id']} if operation == 'delete' else copy.deepcopy(item)

    def edit(self, item, fields):
        before = copy.deepcopy(item)
        item.update(fields)
        try:
            self.demo.save()
        except OSError:
            item.clear()
            item.update(before)
            raise

    def apply_results(self, item, updates, accepted=False):
        merged = ({platform: {'status': 'submitted'} for platform in item['platforms']}
                  if accepted else {})
        merged.update(item.get('post_results', {}))
        for platform, result in updates.items():
            if merged.get(platform, {}).get('status') not in ('posted', 'failed'):
                merged[platform] = result
        statuses = {merged.get(platform, {}).get('status') for platform in item['platforms']}
        terminal = statuses <= {'posted', 'failed'}
        fields = {'post_results': merged, 'post_error': ''}
        if accepted:
            fields['status'] = 'submitted'
        if terminal:
            fields['status'] = 'failed' if 'failed' in statuses else 'posted'
            fields['posted_at'] = max((row.get('posted_at', '') for row in merged.values()), default='')
        state = self.demo.state
        notifications = state.get('campaign_notifications', {})
        history = state.get('campaign_photo_history')
        failure_key = item['id'] + ':post-failed'
        had_notice = failure_key in notifications
        photo_key = item['id'] + ':published'
        old_photos = history.get(photo_key) if history is not None else None
        if 'failed' in statuses:
            from .campaigns import notice
            notice(state, item['workspace_id'], failure_key, 'Post failed: ' + item['post_id'])
        published = max((row.get('posted_at') or item['schedule_at'] for row in merged.values()
                         if row.get('status') == 'posted'), default=None)
        if history is not None and published and item.get('asset_keys'):
            from .campaigns import stamp_date
            used = stamp_date(published) or stamp_date(item['schedule_at'])
            history[photo_key] = {'workspace_id': item['workspace_id'], 'asset_keys': item['asset_keys'],
                                  'content_id': item.get('campaign', {}).get('row', item['id']),
                                  'date': used.isoformat()}
        try:
            self.edit(item, fields)
        except OSError:
            if not had_notice:
                notifications.pop(failure_key, None)
            if history is not None:
                if old_photos is None:
                    history.pop(photo_key, None)
                else:
                    history[photo_key] = old_photos
            raise

    def callback_authorized(self, workspace_id, received):
        token = self.config.get(workspace_id, {}).get('callback_token')
        return isinstance(token, str) and bool(token) and hmac.compare_digest(
            ('Bearer ' + token).encode(), received.encode())

    def callback(self, headers, payload):
        require(isinstance(payload, dict) and isinstance(payload.get('Post ID'), str)
                and POST_ID.fullmatch(payload['Post ID']), 'Supply a valid Post ID.')
        with self.demo.lock:
            item = next((item for item in self.demo.state['content_items'].values()
                         if item.get('post_id') == payload['Post ID']), None)
            config = self.config.get(item['workspace_id'], {}) if item else {}
            received = headers.get('Authorization', '')
            delivery_key = headers.get('Idempotency-Key', '')
            require(item and item['publisher'] == 'webhook'
                    and self.callback_authorized(item['workspace_id'], received)
                    and hmac.compare_digest(item['delivery_key'].encode(), delivery_key.encode())
                    and item['destination'] == self.destination(config) and item.get('post_attempts'),
                    'Invalid posting callback.')
            updates = normalize_result(payload.get('Posted At'), payload.get('Result'), item['platforms'])
            require(updates, 'Include a posting result.')
            self.apply_results(item, updates, accepted=True)
            return {'id': item['id'], 'status': item['status']}

    def workspace_options(self):
        options = {}
        for workspace in self.demo.state['brand_kits']:
            try:
                config, platforms = self.settings(workspace)
                options[workspace] = {'publisher': config.get('publisher', 'mock'), 'platforms': platforms}
            except PlanError:
                options[workspace] = {'error': 'Check the workspace publisher configuration.'}
        return options

    def tick(self):
        if not self.tick_lock.acquire(blocking=False):
            return
        try:
            with self.demo.lock:
                ids = list(self.demo.state['content_items'])
            for content_id in ids:
                if self.stop.is_set():
                    break
                self.process(content_id)
        finally:
            self.tick_lock.release()

    def weekly_block(self, item):
        from .campaigns import complete_brand, notice, stamp_date

        demo = self.demo
        workspace = item['workspace_id']
        kit = demo.state['brand_kits'].get(workspace, {})
        profile = kit.get('profile', {})
        available = {photo['asset_key'] for photo in profile.get('photo_library', ())}
        recent = demo.campaigns.recent_photos(workspace, stamp_date(self.now()),
                                             excluding=item['campaign']['row'])
        reason = None
        if not complete_brand(profile):
            reason = 'Weekly post paused. Add the business name, description and language to the Brand Profile.'
        elif not available.issuperset(item['asset_keys']):
            reason = 'Weekly post paused because a planned photo was removed from the library.'
        elif recent.intersection(item['asset_keys']):
            reason = 'Weekly post paused because a selected photo was used within 30 days.'
        if reason:
            notice(demo.state, workspace, item['id'] + ':weekly-post-paused', reason)
        return reason

    def process(self, content_id):
        demo = self.demo
        with demo.lock:
            item = demo.state['content_items'].get(content_id)
            if not item or item['status'] not in ('scheduled', 'submitted'):
                return
            pending = item['status'] == 'scheduled'
            if pending:
                due = item.get('next_attempt_at') or item['schedule_at']
                if datetime.fromisoformat(due) > datetime.fromisoformat(self.now()):
                    return
                weekly = item.get('campaign', {}).get('source') == 'weekly'
                weekly_off = weekly and not demo.state.get('campaign_rules', {}).get(
                    item['workspace_id'], {}).get('enabled')
                blocked = self.weekly_block(item) if weekly else None
                if blocked or (item['approval_source'] == 'auto'
                               and (self.approval_mode(item) != 'auto' or weekly_off)):
                    if not item['post_attempts']:
                        self.edit(item, {'status': 'draft', 'schedule_at': None, 'post_error': blocked or ''})
                    else:
                        self.edit(item, {'post_error': blocked or 'Publishing paused after submission began.'})
                    return
                next_attempt = datetime.fromisoformat(self.now()) + timedelta(minutes=2 ** min(item['post_attempts'], 4))
                self.edit(item, {'post_attempts': item['post_attempts'] + 1,
                                 'next_attempt_at': next_attempt.isoformat()})
            snapshot = copy.deepcopy(item)
            ratio = '9:16' if '9:16' in item['render_job_ids'] else item['formats'][0]
            job_id = item['render_job_ids'].get(ratio)
            job = next((job for job in demo.state['jobs'] if job['id'] == job_id), {})
            snapshot['video_key'] = job.get('result', {}).get('video_key')

        def reserve_drive_id(drive_file_id):
            with demo.lock:
                self.edit(item, {'drive_file_id': drive_file_id})
                snapshot['drive_file_id'] = drive_file_id

        try:
            config, _ = self.settings(snapshot['workspace_id'])
            require(snapshot['destination'] == self.destination(config),
                    'Restore the original publisher configuration for this post.')
            publisher = self.factory(config, demo.store.root, self.now)
            if pending:
                require(snapshot['video_key'], 'The rendered video is unavailable.')
                snapshot['video_path'] = demo.store.path(snapshot['video_key'])
                require(snapshot['video_path'].is_file(), 'The rendered video is unavailable.')
                snapshot['reserve_drive_id'] = reserve_drive_id
                updates = publisher.publish(snapshot, snapshot['platforms'], snapshot['schedule_at'])
            else:
                updates = publisher.sync(snapshot, snapshot['platforms'])
        except (Retryable, PlanError, OSError) as error:
            message = str(error) if isinstance(error, (Retryable, PlanError)) else 'Could not access local publishing files.'
            with demo.lock:
                if demo.state['content_items'].get(content_id) is not item or item['status'] not in ('scheduled', 'submitted'):
                    return
                if item['status'] == 'scheduled' and (isinstance(error, PlanError)
                                                       or snapshot['post_attempts'] >= MAX_ATTEMPTS):
                    self.apply_results(item, {p: {'status': 'failed', 'error': message} for p in snapshot['platforms']})
                else:
                    self.edit(item, {'post_error': message})
            return
        with demo.lock:
            if demo.state['content_items'].get(content_id) is not item or item['status'] not in ('scheduled', 'submitted'):
                return
            if pending or updates or item.get('post_error'):
                self.apply_results(item, updates, accepted=pending)
