"""Persistent one-click content workflow for the local editor."""
import copy
from datetime import datetime, timezone
from threading import Lock
from uuid import uuid4

from . import captions, music, narration

from .director import compile_story, story_bookends
from .plan import PlanError, require, text
from .template_recipes import fill_prompt, load_recipes

FORMATS = ('9:16', '4:5', '1:1', '16:9')
ACTIVE = ('queued', 'writing', 'rendering')


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def migrate_content(state):
    """Add the v1 content store and add workspace music history in v2."""
    version = state.get('content_version', 0)
    require(version in (0, 1, 2), 'Unsupported local content version.')
    if version == 0:
        state.setdefault('content_items', {})
        state.setdefault('settings', {}).setdefault('advanced_editor', False)
    if version < 2:
        state.setdefault('last_content_music', {})
        for item in state['content_items'].values():
            item.setdefault('captions', {})
        state['content_version'] = 2
    for item in state['content_items'].values():
        if item['progress'] in ACTIVE:
            item.update(status='failed', progress='failed',
                        error='The local server stopped. Regenerate to try again.')


class Content:
    def __init__(self, demo):
        self.demo = demo
        self.caption_lock = Lock()

    def library_selection(self, workspace_id, recipe, exclude=(), *, all_photos=False):
        photos = self.demo.state['brand_kits'][workspace_id]['profile'].get('photo_library', [])
        available = {asset['key'] for asset in self.demo.state['assets']
                     if asset['kind'] == 'image' and not asset.get('unavailable')}
        preferred = set(recipe['photos']['preferred_tags'])
        ranked = sorted((photo for photo in photos if photo['asset_key'] in available and photo['asset_key'] not in exclude
                         and self.demo.store.path(photo['asset_key']).is_file()),
                        key=lambda photo: -len(preferred.intersection(photo.get('tags', ()))))
        if all_photos:
            return [photo['asset_key'] for photo in ranked]
        # Rank membership by tags, then retain library order (including before/after).
        selected = {photo['asset_key'] for photo in ranked[:recipe['photos']['max']]}
        return [photo['asset_key'] for photo in photos if photo['asset_key'] in selected]

    def request(self, payload, *, campaign=None, requested_schedule_at=None):
        require(isinstance(payload, dict), 'Choose content to generate.')
        demo = self.demo
        with demo.lock:
            items = demo.state['content_items']
            parent = None
            change = ''
            if 'id' in payload:
                require(isinstance(payload['id'], str) and payload['id'] in items, 'Unknown content.')
                parent = items[payload['id']]
                require(parent['progress'] not in ACTIVE, 'Wait for this video to finish.')
                change = payload.get('change', '')
                require(change == '' or (text(change, 500) and parent['creative_plan']),
                        'Enter a one-line change for a completed story.')
                source = parent
            else:
                source = payload
                require(source.get('permission') is True, 'Confirm permission to use these photos.')
            workspace = source.get('workspace_id')
            require(isinstance(workspace, str), 'Choose a brand profile.')
            brand = parent['brand_snapshot'] if parent else demo.brand_context(workspace)
            recipe = next((recipe for recipe in load_recipes() if recipe['audience'] == 'starter'
                           and recipe['id'] == source.get('template')), None)
            require(recipe, 'Choose a template.')
            formats = source.get('formats', ['9:16'])
            require(isinstance(formats, list) and 1 <= len(formats) <= len(FORMATS)
                    and all(ratio in FORMATS and ratio in recipe['formats'] for ratio in formats)
                    and len(set(formats)) == len(formats), 'Choose supported video formats.')
            keys = source.get('asset_keys', [])
            if not parent and source.get('auto_select') is True:
                keys = self.library_selection(workspace, recipe)
            require(isinstance(keys, list) and all(isinstance(key, str) for key in keys)
                    and len(set(keys)) == len(keys), 'Choose distinct photos.')
            inputs = source.get('inputs', {})
            fill_prompt(recipe, brand, inputs, [{}] * len(keys))
            inputs = {field['id']: inputs.get(field['id'], '').strip() for field in recipe['inputs']}
            if recipe['id'] == 'before-after':
                from .before_after_reel import validate_change
                validate_change(inputs, next(iter(brand.get('languages', [])), 'en'))
            if recipe['id'] == 'countdown':
                from .countdown_reel import validate_inputs
                validate_inputs(inputs, next(iter(brand.get('languages', [])), 'en'))
            if recipe['id'] == 'event-recap':
                from .recap_reel import validate_inputs
                validate_inputs(inputs)
            if recipe['id'] == 'promo-offer':
                from .promo_reel import validate_inputs
                validate_inputs(inputs,next(iter(brand.get('languages',[])),'en'))
            if recipe['id']=='testimonial-quote':
                from .testimonial_reel import validate_inputs
                quotes=validate_inputs(inputs)
                require(len(keys)<=len(quotes),'Choose one photo per quote, or fewer photos to reuse in order.')
            if recipe['id']=='tips-explainer':
                from .tips_reel import validate_inputs
                validate_inputs(inputs)
            require(all(not value or text(value, 500) for value in inputs.values()),
                    'Keep each input to one line of 500 characters or fewer.')
            assets = {asset['key']: asset for asset in demo.state['assets']}
            for key in keys:
                asset = assets.get(key, {})
                require(asset.get('kind') in recipe['media'] and not asset.get('unavailable')
                        and demo.store.path(key).is_file(), 'Choose available uploaded photos.')
            if recipe['id'] == 'before-after':
                from .before_after_reel import validate_pair
                validate_pair(demo.store, keys)
            require(sum(item['progress'] in ACTIVE for item in items.values()) < 8,
                    'Let some videos finish before generating more.')
            if hasattr(demo, 'campaigns'):
                require(sum(i['progress'] in ACTIVE and i['workspace_id'] == workspace for i in items.values())
                        < demo.campaigns.concurrency(workspace, default=1 if campaign else 8), 'This workspace is at its generation concurrency limit.')
            item = {'id': campaign['row'] if campaign else uuid4().hex, 'workspace_id': workspace, 'template': recipe['id'],
                    'inputs': inputs, 'asset_keys': list(keys), 'formats': list(formats),
                    'creative_plan': None, 'render_job_ids': {}, 'captions': {},
                    'status': 'draft', 'progress': 'queued', 'created_at': timestamp(),
                    'brand_snapshot': copy.deepcopy(brand),
                    'parent_id': parent['id'] if parent else None, 'change': change.strip()}
            if requested_schedule_at is not None:
                item['requested_schedule_at'] = requested_schedule_at
            if campaign:
                item['campaign'] = campaign
            elif parent and parent.get('campaign'):
                item['campaign_revision'] = True
            items[item['id']] = item
            try:
                demo.save()
            except OSError:
                del items[item['id']]
                raise
            previous = parent['creative_plan'] if parent else None
            demo.pool.submit(self.run, item, recipe, copy.deepcopy(brand), list(assets.values()), previous)
            return copy.deepcopy(item)

    def run(self, item, recipe, brand, assets, previous):
        demo = self.demo
        try:
            with demo.lock:
                item['progress'] = 'writing'
                demo.save()
            first, *remaining = item['formats']
            primary = demo.director.generate_plan(
                item['workspace_id'], recipe['id'], item['inputs'], item['asset_keys'], first,
                previous=previous, change=item['change'], brand_snapshot=brand,
                strict_cap=bool(item.get('campaign')),
                campaign_angle=item.get('campaign', {}).get('angle'))
            plan = primary.pop('creative_plan')
            generation = primary.pop('generation')
            timelines = [primary]
            timelines.extend(compile_story(plan, recipe, assets, brand, ratio, item['inputs']) for ratio in remaining)
            caption_context=item['inputs']
            if recipe['id']=='tips-explainer':
                from .tips_reel import caption_inputs
                from copy import deepcopy
                for timeline in timelines:timeline['tips_reel']=deepcopy(primary['tips_reel'])
                caption_context=caption_inputs(item['inputs'],primary['tips_reel'])
            workspace = item['workspace_id']
            copy = captions.generate(demo.director.state, workspace, recipe, brand, caption_context, plan,
                                     strict_cap=bool(item.get('campaign')))
            scores = {
                'before-after': ('before-after-score-v1', 'Before and after · original 96 BPM score'),
                'countdown': ('countdown-score-v1', 'Countdown · original 100 BPM score'),
                'event-recap': ('recap-score-v1', 'Event recap · original 120 BPM score'),
                'promo-offer': ('promo-score-v1', 'Promo offer · original 120 BPM score'),
                'showcase-tour': ('showcase-score-v1', 'Showcase tour · original 96 BPM score'),
                'testimonial-quote': ('testimonial-score-v1', 'Testimonials · original 96 BPM score'),
                'tips-explainer': ('tips-score-v1', 'Three tips · original 120 BPM score'),
            }
            with demo.lock:
                history = demo.state['last_content_music']
                if recipe['id'] in scores:
                    file, name = scores[recipe['id']]
                    track = {'file': file, 'name': name, 'mood': plan['music_mood'],
                             'license': 'Procedurally synthesised by the supplied skill'}
                else:
                    track = music.choose(plan['music_mood'], history.get(workspace))
            music_key = None if recipe['id'] in scores else music.install(demo.store, track)
            voice = None
            if recipe['voiceover']:
                intro, outro = story_bookends(plan, brand.get('contact', {}).get('website', ''))
                voice = narration.render(demo.store, item['id'], plan, intro=intro, outro=outro)
            for timeline in timelines:
                timeline['tracks']['audio'] = [] if music_key is None else [{
                    'key': music_key, 'start': 0, 'duration': timeline['duration'],
                    'volume': .55 if voice else 1, 'duck': True, 'loop': True,
                }]
                timeline['normalize_audio'] = True
                if voice:
                    timeline['narration_key'], subtitles = voice
                    overlays = timeline['tracks']['text']
                    overlays[:] = [row for row in overlays if row['position'] != 'story-headline'
                                   or row['end'] <= intro or row['start'] >= outro]
                    overlays.extend(subtitles)
            jobs = [{'id': uuid4().hex, 'status': 'queued', 'timeline': timeline,
                     'name': timeline['name'], 'version': 1, 'content_id': item['id']}
                    for timeline in timelines]
            with demo.lock:
                history[workspace] = track['file']
                item.update(creative_plan=plan, generation=generation, progress='rendering',
                            captions=copy, music=track,
                            render_job_ids=dict(zip(item['formats'], [job['id'] for job in jobs])))
                demo.state['jobs'].extend(jobs)
                demo.save()
            for job in jobs:
                demo.run(job)
            require(all(job['status'] == 'ready_for_review' for job in jobs),
                    'One or more video formats failed to render.')
            with demo.lock:
                item['progress'] = 'ready'
                sequence = demo.state['queue_sequence']
                deliveries = demo.post_queue.auto_schedule(item)
                try:
                    demo.save()
                except OSError:
                    for key in deliveries or ():
                        demo.state['content_items'].pop(key, None)
                    demo.state['queue_sequence'] = sequence
                    raise
        except Exception as error:
            message = str(error) if isinstance(error, PlanError) else (
                'The story or video could not be completed. Regenerate to try again.')
            with demo.lock:
                item.update(status='failed', progress='failed', error=message)
                if item.get('campaign'):
                    from .campaigns import notice
                    notice(demo.state, item['workspace_id'], item['id'] + ':generation', message)
                demo.save()
        finally:
            if hasattr(demo, 'campaigns'):
                demo.campaigns.wake.set()

    def rewrite_caption(self, payload):
        require(isinstance(payload, dict) and isinstance(payload.get('id'), str), 'Choose content.')
        demo = self.demo
        with self.caption_lock:
            with demo.lock:
                item = demo.state['content_items'].get(payload['id'])
                require(item and item['progress'] == 'ready' and item['status'] == 'draft',
                        'Only a ready draft can be rewritten.')
                recipe = next((r for r in load_recipes() if r['id'] == item['template']), None)
                require(recipe, 'This template is no longer available.')
                previous = item['captions'].get('caption_long', '').partition('\n')[0]
            caption_context=item['inputs']
            if item['template']=='tips-explainer':
                from .tips_reel import caption_inputs
                job=next((j for j in demo.state['jobs'] if j['id'] in item['render_job_ids'].values() and j.get('timeline',{}).get('tips_reel')),None)
                if job:caption_context=caption_inputs(item['inputs'],job['timeline']['tips_reel'])
            updated = captions.generate(demo.director.state, item['workspace_id'], recipe,
                                        item['brand_snapshot'], caption_context, item['creative_plan'],
                                        revision=bool(previous), previous=previous)
            with demo.lock:
                require(demo.state['content_items'].get(item['id']) is item and item['status'] == 'draft',
                        'This draft has been deleted or approved.')
                before = item['captions']
                item['captions'] = updated
                try:
                    demo.save()
                except OSError:
                    item['captions'] = before
                    raise
                return copy.deepcopy(item)

    def approve(self, payload):
        require(isinstance(payload, dict) and isinstance(payload.get('id'), str), 'Choose content.')
        if 'schedule_at' in payload:
            return self.demo.post_queue.change({**payload, 'approve': True}, 'schedule')
        with self.demo.lock:
            item = self.demo.state['content_items'].get(payload['id'])
            require(item and item['progress'] == 'ready' and item['status'] in ('draft', 'approved'),
                    'Wait for all video formats to finish before approving.')
            if item['status'] == 'draft':
                item.update(status='approved', approved_at=timestamp())
                try:
                    self.demo.save()
                except OSError:
                    item['status'] = 'draft'
                    del item['approved_at']
                    raise
            return copy.deepcopy(item)
