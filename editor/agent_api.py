"""Public agent operations over the existing, workspace-scoped editor workflows."""
import copy
import re
from pathlib import PurePosixPath
from uuid import uuid4

from .content import FORMATS
from .plan import PlanError, require
from .post_queue import utc
from .template_recipes import load_recipes, public_recipe

CONTENT_ROUTE = re.compile(r'/api/agent/content/([a-f0-9]{32}(?:-[1-9][0-9]*)?)(/approve)?')
CAMPAIGN_ROUTE = re.compile(r'/api/agent/campaigns/([a-f0-9]{32})(/accept)?')
MEDIA_ROUTE = re.compile(r'/api/agent/media/(photos|videos)/([a-f0-9]{32})')
MAX_AGENT_PHOTOS = 500
MAX_PHOTO_BYTES = 10 * 1024 * 1024


class Missing(PlanError):
    pass


def checked(payload, required, optional=()):
    require(isinstance(payload, dict) and set(required) <= payload.keys()
            and payload.keys() <= set(required) | set(optional), 'Check the required and supported request fields.')


def asset_id(key):
    return PurePosixPath(key).stem


def photo(asset):
    identifier = asset_id(asset['key'])
    return {'asset_key': identifier, 'name': asset['name'], 'width': asset['width'], 'height': asset['height'],
            'url': '/api/agent/media/photos/' + identifier}


def templates():
    fields = ('id', 'name', 'description', 'inputs')
    return [{**{field: recipe[field] for field in fields},
             **{field: recipe[field] for field in ('guidance', 'photo_guidance') if field in recipe},
             'photos': {bound: recipe['photos'][bound] for bound in ('min', 'max')},
             'formats': [ratio for ratio in recipe['formats'] if ratio in FORMATS]}
            for recipe in map(public_recipe, load_recipes()) if recipe['audience'] == 'starter']


def owned(records, identifier):
    if identifier not in records:
        raise Missing('Resource not found.')
    return records[identifier]


def videos(demo, item):
    urls = {}
    jobs = {job['id']: job for job in demo.state['jobs']}
    for ratio, identifier in item['render_job_ids'].items():
        job = jobs.get(identifier, {})
        if job.get('status') == 'ready_for_review' and job.get('result', {}).get('video_key'):
            urls[ratio] = '/api/agent/media/videos/' + identifier
    return urls


def content(demo, identifier):
    items = demo.state['content_items']
    item = owned(items, identifier)
    deliveries = [item]
    if not item.get('delivery_copy'):
        for index in range(1, len(item.get('campaign', {}).get('deliveries', []))):
            copy_item = items.get(f'{identifier}-{index}')
            if copy_item and copy_item.get('delivery_copy'):
                deliveries.append(copy_item)
    statuses = {delivery['status'] for delivery in deliveries}
    status = item['status']
    if len(deliveries) > 1:
        if 'submitted' in statuses:
            status = 'submitted'
        elif 'scheduled' in statuses:
            status = 'scheduled'
        elif 'failed' in statuses:
            status = 'failed'
    result = {'content_id': identifier, 'status': status, 'progress': item['progress'],
              'videos': videos(demo, item), 'captions': copy.deepcopy(item['captions']),
              'schedule_at': item.get('schedule_at') or item.get('requested_schedule_at'),
              'post_results': {}}
    for delivery in deliveries:
        for platform in delivery.get('platforms', []):
            receipt = delivery.get('post_results', {}).get(platform, {})
            # Receipt error text can include private destination data.
            result['post_results'][platform] = {'status': receipt.get('status', 'pending')}
    if item['progress'] == 'failed':
        result['error'] = 'Generation failed. Check workspace configuration and usage with the operator.'
    elif any(delivery.get('post_error') for delivery in deliveries):
        result['error'] = 'Publishing needs attention. Check the workspace publishing configuration.'
    return result


def create_content(demo, payload):
    checked(payload, ('template_id', 'inputs', 'asset_keys', 'formats', 'permission'), ('schedule_at',))
    selected = payload['asset_keys']
    keys = []
    if selected != 'auto':
        require(isinstance(selected, list) and 1 <= len(selected) <= 12
                and all(isinstance(key, str) and re.fullmatch(r'[a-f0-9]{32}', key) for key in selected),
                'Choose workspace photo IDs or auto.')
        photos = {asset_id(asset['key']): asset['key'] for asset in demo.state['assets'] if asset['kind'] == 'image'}
        keys = [owned(photos, identifier) for identifier in selected]
    schedule = utc(payload['schedule_at']) if 'schedule_at' in payload else None
    require(schedule is None or schedule > utc(demo.post_queue.now()), 'Choose a future schedule time.')
    item = demo.content.request({'workspace_id': demo.workspace_id, 'template': payload['template_id'],
                                 'inputs': payload['inputs'], 'asset_keys': keys, 'auto_select': selected == 'auto',
                                 'formats': payload['formats'], 'permission': payload['permission']},
                                requested_schedule_at=schedule)
    return {'content_id': item['id']}


def approve(demo, identifier, payload):
    checked(payload, (), ('schedule_at',))
    item = owned(demo.state['content_items'], identifier)
    if item['status'] in ('scheduled', 'submitted', 'posted'):
        return content(demo, identifier)
    if 'schedule_at' not in payload and item.get('campaign'):
        demo.post_queue.change({'id': identifier, 'planned': True, 'approve': True}, 'schedule')
    else:
        schedule = payload.get('schedule_at', item.get('requested_schedule_at') or demo.post_queue.now())
        demo.content.approve({'id': identifier, 'schedule_at': utc(schedule)})
    return content(demo, identifier)


def campaign(plan):
    return {'campaign_id': plan['id'], 'status': plan['status'], 'items': [
        {'content_id': row['id'], 'date': row['date'], 'template_id': row['template'],
         'angle': row['angle'], 'inputs': row['inputs'],
         'asset_keys': [asset_id(key) for key in row['asset_keys']],
         'deliveries': row['deliveries'], 'status': row['status']} for row in plan['items']]}


def create_campaign(demo, payload):
    checked(payload, ('brief', 'platforms', 'start', 'end', 'permission'), ('rate', 'templates', 'inputs'))
    return campaign(demo.campaigns.request({**payload, 'id': uuid4().hex, 'workspace_id': demo.workspace_id}))


def get(demo, route):
    if route == '/api/agent/templates':
        return {'templates': templates()}
    with demo.lock:
        if route == '/api/agent/assets':
            return {'assets': [photo(asset) for asset in demo.state['assets'] if asset['kind'] == 'image']}
        match = CONTENT_ROUTE.fullmatch(route)
        if match and not match[2]:
            return content(demo, match[1])
        match = CAMPAIGN_ROUTE.fullmatch(route)
        if match and not match[2]:
            return campaign(owned(demo.state['campaigns'], match[1]))
    raise Missing('Resource not found.')


def post(demo, route, payload):
    if route == '/api/agent/campaigns':
        return 201, create_campaign(demo, payload)
    with demo.lock:
        if route == '/api/agent/content':
            return 202, create_content(demo, payload)
        match = CONTENT_ROUTE.fullmatch(route)
        if match and match[2]:
            return 200, approve(demo, match[1], payload)
        match = CAMPAIGN_ROUTE.fullmatch(route)
        if match and match[2]:
            checked(payload, ('accepted', 'reviewed'))
            owned(demo.state['campaigns'], match[1])
            return 202, campaign(demo.campaigns.change({**payload, 'id': match[1]}))
    raise Missing('Resource not found.')


def media(demo, match):
    kind, identifier = match.groups()
    with demo.lock:
        if kind == 'photos':
            keys = {asset_id(asset['key']): asset['key'] for asset in demo.state['assets'] if asset['kind'] == 'image'}
        else:
            keys = {job['id']: job['result']['video_key'] for job in demo.state['jobs']
                    if job.get('content_id') and job['status'] == 'ready_for_review' and job.get('result', {}).get('video_key')}
        path = demo.store.path(owned(keys, identifier))
        if not path.is_file():
            raise Missing('Resource not found.')
        return path
