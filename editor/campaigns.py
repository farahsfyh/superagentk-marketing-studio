"""Dated campaign plans, durable background batches and weekly rules."""
import copy
import logging
from threading import Event, Lock, Thread
import re
from datetime import date, datetime, time, timedelta, timezone
from uuid import uuid4

from .campaign_director import direct_angles, interpret
from .content import ACTIVE
from .plan import PlanError, require, text
from .template_recipes import fill_prompt, load_recipes
from publishers import PLATFORMS

# Malaysia has used UTC+08:00 since 1982. Plans only accept current/future dates.
KL = timezone(timedelta(hours=8), 'Asia/Kuala_Lumpur')
LOG = logging.getLogger(__name__)


def migrate_campaigns(state):
    version = state.get('campaign_version', 0)
    require(version in (0, 1), 'Unsupported local campaign version.')
    if version == 0:
        state.update(campaign_version=1, campaigns={}, campaign_rules={}, campaign_runs={},
                     campaign_notifications={}, campaign_photo_history={})


def complete_brand(brand):
    return bool(all(isinstance(brand.get(k), str) and brand[k].strip()
                    for k in ('business_name', 'one_line_description')) and brand.get('languages'))


def notice(state, workspace, key, message):
    notifications = state.get('campaign_notifications')
    if notifications is not None:
        notifications.setdefault(key, {'workspace_id': workspace, 'message': message,
                                       'time': datetime.now(timezone.utc).isoformat()})


def stamp_date(stamp):
    try:
        value = datetime.fromisoformat(stamp.replace('Z', '+00:00'))
    except (AttributeError, ValueError):
        return None
    return (value.astimezone(KL) if value.tzinfo else value.replace(tzinfo=KL)).date()


def local_date(value):
    require(isinstance(value, str) and len(value) == 10, 'Choose valid campaign dates.')
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise PlanError('Choose valid campaign dates.') from None


def dates(start, end, rate):
    days = (end - start).days + 1
    require(1 <= days <= 84, 'Choose a campaign window of 1 to 84 days.')
    require(type(rate) is int and 1 <= rate <= 7, 'Choose 1 to 7 posts per week.')
    count = (days * rate + 6) // 7
    return [start + timedelta(days=((2 * index + 1) * days // (2 * count)))
            for index in range(count)]


class Campaigns:
    def __init__(self, demo, now=None):
        self.demo = demo
        self.now = now or (lambda: datetime.now(timezone.utc))
        self.wake = Event()
        self.request_lock = Lock()
        self.stop = Event()

    def start(self):
        self.thread = Thread(target=self.run, name='campaigns', daemon=True)
        self.thread.start()

    def close(self):
        self.stop.set()
        self.wake.set()
        self.thread.join()

    def run(self):
        while not self.stop.is_set():
            self.wake.clear()
            try:
                self.tick()
            except Exception:
                LOG.error('Campaign generation could not complete a scheduler check.')
            self.wake.wait(60)

    def concurrency(self, workspace, default=1):
        config, _ = self.demo.post_queue.settings(workspace)
        limit = config.get('generation_concurrency', default)
        require(type(limit) is int and 1 <= limit <= 8, 'Set workspace generation concurrency to 1–8.')
        return limit

    def criteria(self, payload):
        workspace = payload.get('workspace_id')
        require(isinstance(workspace, str), 'Choose a brand profile.')
        brand = self.demo.brand_context(workspace)
        require(complete_brand(brand), 'Add the business name, description and language to the Brand Profile.')
        require(payload.get('permission') is True, 'Confirm permission to use the Brand Profile photos.')
        config, defaults = self.demo.post_queue.settings(workspace)
        platforms = payload.get('platforms')
        self.demo.post_queue.validate_platforms(platforms)
        require(set(platforms) <= set(defaults), 'Choose configured publishing platforms.')
        require(config.get('publisher') != 'sheet' or set(platforms) == set(defaults),
                'Select every platform configured for this sheet workflow.')
        if payload.get('engine') == 'source-v1':
            from .source_templates import catalog
            available = {r['id']: {**r, 'inputs':[]} for r in catalog(brand)}
        else:
            available = {r['id']: r for r in load_recipes() if r['audience'] == 'starter'}
        selected = payload.get('templates')
        require(isinstance(selected, list) and selected and all(isinstance(k, str) and k in available
                for k in selected) and len(set(selected)) == len(selected), 'Choose distinct campaign templates.')
        values = payload.get('inputs', {})
        require(isinstance(values, dict), 'Enter reviewed template inputs.')
        return workspace, brand, platforms, [available[key] for key in selected], values

    def schedule(self, day, platforms, workspace):
        config, _ = self.demo.post_queue.settings(workspace)
        times = config.get('best_times', {})
        require(isinstance(times, dict) and set(times) <= set(PLATFORMS)
                and all(isinstance(v, str) and re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d', v)
                        for v in times.values()), 'Use HH:MM for configured platform best times.')
        schedule = {}
        for platform in platforms:
            moment = datetime.combine(day, time.fromisoformat(times.get(platform, '12:00')), KL)
            require(moment > self.now(), 'Choose future campaign dates and times.')
            schedule.setdefault(moment.isoformat(), []).append(platform)
        require(config.get('publisher') != 'sheet' or len(schedule) == 1,
                'The sheet workflow requires a shared best time for all configured platforms.')
        return [{'schedule_at': stamp, 'platforms': group} for stamp, group in sorted(schedule.items())]

    def recent_photos(self, workspace, day, *, excluding=None):
        state = self.demo.state
        rows = [row for row in state['campaign_photo_history'].values()
                if excluding is None or row.get('content_id') != excluding]
        for item in state['content_items'].values():
            if (item.get('delivery_copy') or item['id'] == excluding
                    or item['status'] == 'failed' and not item.get('post_attempts')):
                continue
            stamps = [item.get('posted_at'), item.get('schedule_at'), item.get('created_at')]
            rows.extend({'workspace_id': item['workspace_id'], 'date': used.isoformat(),
                         'asset_keys': item['asset_keys']}
                        for used in map(stamp_date, stamps) if used)
        return {key for row in rows if row['workspace_id'] == workspace
                and abs((day - date.fromisoformat(row['date'])).days) < 30 for key in row['asset_keys']}

    def plan(self, payload, start, end, *, source='manual', dry_run=False, campaign_id=None):
        workspace, brand, platforms, recipes, inputs = self.criteria(payload)
        brief = payload.get('brief', '')
        require(text(brief, 500), 'Enter a one-line campaign brief of up to 500 characters.')
        days = dates(start, end, payload.get('rate'))
        rows, selected = [], set()
        for index, day in enumerate(days):
            recipe = recipes[index % len(recipes)]
            proposed = inputs.get(recipe['id'], {})
            require(isinstance(proposed, dict), 'Enter reviewed inputs for each template.')
            if recipe.get('engine') == 'source-v1':
                prepared=self.demo.source_content.request({'workspace_id':workspace,'template':recipe['id'],'source_text':proposed.get('source_text',''),'asset_keys':proposed.get('asset_keys',[]),'chips':proposed.get('chips',{}),'permission':payload.get('permission')},validate_only=True)
                if source=='weekly':
                    require(prepared['chips'].get('ending')!='upcoming event','Use upcoming events in a manually reviewed campaign.')
                    recent=self.recent_photos(workspace,day)|selected
                    assets={asset['key']:asset for asset in self.demo.state['assets']}
                    visual=[key for key in prepared['asset_keys'] if assets[key]['kind'] in ('image','video')]
                    if recipe['id'] in ('screen-to-showcase','recap-story-arc'):
                        fresh=[key for key in visual if key not in recent]
                        remaining=sum(recipes[i % len(recipes)]['id']==recipe['id'] for i in range(index,len(days)))
                        require(len(fresh)>=remaining,'Add enough fresh photos or recordings for each weekly post, or lower the posting frequency.')
                        count=max(1,len(fresh)//remaining)
                        prepared['asset_keys']=[key for key in prepared['asset_keys'] if key not in visual]+fresh[:count]
                    else:
                        require(not (set(visual) & recent), 'These weekly photos or recordings were used in the last 30 days. Choose fresh files or plan a reviewed campaign.')
                selected.update(prepared['asset_keys'])
                rows.append({'id':uuid4().hex,'engine':'source-v1','template':recipe['id'],'angle':recipe['name'],'inputs':proposed,'source_text':prepared['source_text'],'chips':prepared['chips'],'asset_keys':prepared['asset_keys'],'date':day.isoformat(),'deliveries':self.schedule(day,platforms,workspace),'status':'planned'})
                continue
            values = {}
            for field in recipe['inputs']:
                key = field['id']
                value = proposed.get(key, '')
                if not value and key == 'cta':
                    value = brand.get('default_cta', '')
                require(value == '' or text(value, 500), 'Use one line per reviewed input.')
                values[key] = value.strip()
            exclude = self.recent_photos(workspace, day) | selected if source == 'weekly' else set()
            library = self.demo.content.library_selection(workspace, recipe, exclude, all_photos=True)
            count = recipe['photos']['min']
            require(len(library) >= count, f'Add at least {count} eligible library photos for {recipe["name"]}.')
            offset = 0 if source == 'weekly' else (index * count) % len(library)
            keys = (library[offset:] + library[:offset])[:count]
            selected.update(keys)
            fill_prompt(recipe, brand, values, [{}] * count)
            if recipe['id'] in ('promo-offer', 'countdown'):
                require(day <= local_date(values['date']),
                        f'Review the dates for {recipe["name"]}. Posts must fall on or before its entered date.')
            rows.append({'id': uuid4().hex, 'template': recipe['id'], 'angle': recipe['name'],
                         'inputs': values, 'asset_keys': keys, 'date': day.isoformat(),
                         'deliveries': self.schedule(day, platforms, workspace), 'status': 'planned'})
        return {'id': campaign_id or uuid4().hex, 'workspace_id': workspace, 'brief': brief,
                'created_at': self.now().isoformat(), 'source': source, 'dry_run': dry_run,
                'items': rows, 'status': 'planned'}

    def publish_plan(self, plan, run=None):
        state = self.demo.state
        key = plan['id']
        state['campaigns'][key] = plan
        notice(state, plan['workspace_id'], key + ':ready', 'Campaign ready to review.')
        if run:
            state['campaign_runs'][run] = key
        try:
            self.demo.save()
        except OSError:
            state['campaigns'].pop(key)
            state['campaign_notifications'].pop(key + ':ready')
            if run:
                state['campaign_runs'].pop(run)
            raise

    def interpret(self, payload):
        require(isinstance(payload, dict), 'Enter a campaign brief.')
        workspace = payload.get('workspace_id')
        require(isinstance(workspace, str), 'Choose a Brand Profile.')
        brand = self.demo.brand_context(workspace)
        config, _ = self.demo.post_queue.settings(workspace)
        if payload.get('engine') == 'source-v1':
            require(payload.get('templates'),'Choose at least one template and add its source.')
        draft = interpret(payload, config.get('campaign_posts_per_week', 3))
        if 'promo-offer' in draft['templates'] and brand.get('default_cta'):
            promo = draft['inputs']['promo-offer']
            if not promo.get('cta'):
                promo['cta'] = brand['default_cta']
        return draft

    def request(self, payload):
        require(isinstance(payload, dict), 'Choose a campaign.')
        with self.request_lock:
            with self.demo.lock:
                key = payload.get('id')
                require(isinstance(key, str) and re.fullmatch(r'[a-f0-9-]{16,40}', key),
                        'Invalid campaign request ID.')
                existing = self.demo.state['campaigns'].get(key)
                if existing:
                    require(existing['workspace_id'] == payload.get('workspace_id'), 'Unknown campaign.')
                    return copy.deepcopy(existing)
                fields = self.interpret(payload)
                plan = self.plan(fields, local_date(fields['start']), local_date(fields['end']), campaign_id=key)
            try:
                direct_angles(self.demo.director.state, plan['workspace_id'], plan['brief'], plan)
            except PlanError as error:
                with self.demo.lock:
                    notice(self.demo.state, plan['workspace_id'], plan['id'] + ':plan-cap', str(error))
                    self.demo.save()
                raise
            with self.demo.lock:
                self.publish_plan(plan)
                return copy.deepcopy(plan)

    def change(self, payload):
        require(isinstance(payload, dict) and isinstance(payload.get('id'), str), 'Choose a campaign.')
        with self.demo.lock:
            plan = self.demo.state['campaigns'].get(payload['id'])
            require(plan and not plan['dry_run'], 'Choose a campaign that can generate content.')
            if plan['status'] != 'planned':
                return copy.deepcopy(plan)
            selected = payload.get('accepted')
            require(isinstance(selected, list) and selected and all(isinstance(k, str) for k in selected)
                    and len(selected) == len(set(selected))
                    and set(selected) <= {row['id'] for row in plan['items']}, 'Accept at least one planned item.')
            require(payload.get('reviewed') is True, 'Review the dates, inputs and photos first.')
            require(all(datetime.fromisoformat(group['schedule_at']) > self.now()
                        for row in plan['items'] if row['id'] in selected for group in row['deliveries']),
                    'Review the dates. One or more selected publishing times have passed.')
            previous = copy.deepcopy(plan)
            plan['status'] = 'generating'
            for row in plan['items']:
                row['status'] = 'waiting' if row['id'] in selected else 'removed'
            try:
                self.demo.save()
            except OSError:
                plan.update(previous)
                raise
            self.wake.set()
            return copy.deepcopy(plan)

    def rule(self, payload):
        require(isinstance(payload, dict) and type(payload.get('enabled')) is bool, 'Choose a weekly rule.')
        workspace = payload.get('workspace_id')
        with self.demo.lock:
            require(isinstance(workspace, str) and workspace in self.demo.state['brand_kits'], 'Choose a brand profile.')
            rules = self.demo.state['campaign_rules']
            previous = rules.get(workspace, {'workspace_id': workspace})
            if payload['enabled']:
                workspace, _, _, recipes, _ = self.criteria(payload)
                require(payload.get('reviewed') is True, 'Review the weekly rule and its inputs first.')
                require(type(payload.get('rate')) is int and 1 <= payload['rate'] <= 7, 'Choose 1 to 7 posts per week.')
                # Weekly dates must not silently roll forward as offers or event dates.
                require(all(not any(f['type'] == 'date' for f in r['inputs']) for r in recipes),
                        'Use dated offers and events in a manually reviewed campaign.')
                if payload.get('engine')=='source-v1':
                    for recipe in recipes:
                        proposed=payload.get('inputs',{}).get(recipe['id'],{})
                        require(isinstance(proposed,dict),'Add sources for each selected template.')
                        prepared=self.demo.source_content.request({'workspace_id':workspace,'template':recipe['id'],'source_text':proposed.get('source_text',''),'asset_keys':proposed.get('asset_keys',[]),'chips':proposed.get('chips',{}),'permission':True},validate_only=True)
                        require(prepared['chips'].get('ending')!='upcoming event','Use upcoming events in a manually reviewed campaign.')
                rule = {key: copy.deepcopy(payload[key]) for key in (
                    'workspace_id', 'platforms', 'templates', 'rate', 'permission')}
                if payload.get('engine') == 'source-v1':rule['engine']='source-v1'
                rule['inputs'] = copy.deepcopy(payload.get('inputs', {}))
                rule.update(brief='Weekly autopilot', enabled=True)
            else:
                rule = {**previous, 'enabled': False}
            rules[workspace] = rule
            try:
                self.demo.save()
            except OSError:
                if 'enabled' in previous:
                    rules[workspace] = previous
                else:
                    rules.pop(workspace)
                raise
            self.wake.set()
            return copy.deepcopy(rule)

    def weekly(self, workspace):
        today = self.now().astimezone(KL).date()
        monday = today - timedelta(days=today.weekday())
        next_monday = monday + timedelta(days=7)
        state = self.demo.state
        rule = state['campaign_rules'].get(workspace, {})
        require(rule.get('enabled'), 'Weekly autopilot is off.')
        run = f'{workspace}:{next_monday}'
        if run in state['campaign_runs']:
            return copy.deepcopy(state['campaigns'][state['campaign_runs'][run]])
        plan = self.plan(rule, next_monday, next_monday + timedelta(days=6), source='weekly')
        plan['status'] = 'generating'
        for row in plan['items']:
            row['status'] = 'waiting'
            state['campaign_photo_history'][row['id']] = {
                'workspace_id': workspace, 'content_id': row['id'],
                'date': row['date'], 'asset_keys': row['asset_keys']}
        try:
            self.publish_plan(plan, run)
        except OSError:
            for row in plan['items']:
                state['campaign_photo_history'].pop(row['id'], None)
            raise
        return copy.deepcopy(plan)

    def dry_run(self, payload):
        require(isinstance(payload, dict), 'Choose a weekly rule.')
        with self.demo.lock:
            start = self.now().astimezone(KL).date()
            start += timedelta(days=7 - start.weekday())
            draft = {**payload, 'brief': 'Weekly autopilot dry run'}
            return self.plan(draft, start, start + timedelta(days=6), source='weekly', dry_run=True)

    def tick(self):
        demo = self.demo
        with demo.lock:
            if self.now().astimezone(KL).weekday() == 0:
                for workspace, rule in demo.state['campaign_rules'].items():
                    if rule['enabled']:
                        try:
                            self.weekly(workspace)
                        except PlanError as error:
                            day = self.now().astimezone(KL).date()
                            notice(demo.state, workspace, f'{workspace}:{day}:{error}', str(error))
                            demo.save()
            for plan in demo.state['campaigns'].values():
                if plan['status'] == 'generating':
                    try:
                        self.dispatch(plan)
                    except PlanError as error:
                        notice(demo.state, plan['workspace_id'], plan['id'] + ':setup', str(error))
                        demo.save()

    def dispatch(self, plan):
        demo = self.demo
        items = demo.state['content_items']
        workspace = plan['workspace_id']
        for row in plan['items']:
            existing = items.get(row['id'])
            if existing:
                row['status'] = existing['progress']
                if existing.get('error'):
                    row['error'] = existing['error']
                continue
            if row['status'] in ACTIVE:
                row.update(status='removed', error='The queue item was deleted.')
            if row['status'] != 'waiting':
                continue
            if plan['source'] == 'weekly' and not demo.state['campaign_rules'].get(workspace, {}).get('enabled'):
                row.update(status='removed', error='Weekly autopilot was turned off.')
                continue
            if (sum(i['progress'] in ACTIVE for i in items.values()) >= 8
                or sum(i['progress'] in ACTIVE and i['workspace_id'] == workspace for i in items.values())
                    >= self.concurrency(workspace)):
                break
            try:
                brand = demo.brand_context(workspace)
                require(complete_brand(brand), 'Add the business name, description and language to the Brand Profile.')
                current_keys = ({asset['key'] for asset in demo.state['assets']} if row.get('engine')=='source-v1' else {photo['asset_key'] for photo in brand.get('photo_library', ())})
                require(current_keys.issuperset(row['asset_keys']),
                        'A selected photo was removed from the Brand Profile library.')
                require(all(datetime.fromisoformat(group['schedule_at']) > self.now()
                            for group in row['deliveries']), 'A planned publishing time has passed.')
                row['status'] = 'queued'
                campaign={'id':plan['id'],'row':row['id'],'deliveries':row['deliveries'],'source':plan['source'],'angle':row['angle']}
                if row.get('engine')=='source-v1':
                    demo.source_content.request({'workspace_id':workspace,'template':row['template'],'source_text':row['source_text'],'chips':row['chips'],'asset_keys':row['asset_keys'],'permission':True},campaign=campaign)
                else:
                    demo.content.request({'workspace_id':workspace,'template':row['template'],'asset_keys':row['asset_keys'],'inputs':row['inputs'],'permission':True},campaign=campaign)
            except OSError:
                row['status'] = 'waiting'
                raise
            except PlanError as error:
                row.update(status='failed', error=str(error))
                notice(demo.state, workspace, row['id'] + ':generation', str(error))
        if all(row['status'] in ('removed', 'ready', 'failed') for row in plan['items']):
            plan['status'] = 'complete'
        demo.save()
