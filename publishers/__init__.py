"""Publisher adapters for the local content queue."""
import json
import re
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from editor.drive import file_id
from editor.plan import PlanError, require

PLATFORMS = ('FB', 'IG', 'TikTok', 'LinkedIn', 'X', 'Threads')
COLUMNS = ('Post ID', 'Media Type', 'Video URL', 'Caption', 'Caption (Twitter)',
           'Status', 'Schedule At', 'Posted At', 'Result')
POST_ID = re.compile(r'A[0-9]{6}')
DRIVE_DOWNLOAD = 'https://drive.google.com/uc?export=download&id='


class Retryable(RuntimeError):
    """The destination may accept a retry with the same Post ID."""


def post_row(item, schedule_at, video_url):
    captions = item.get('captions', {})
    return dict(zip(COLUMNS, (item['post_id'], 'Video', video_url, captions.get('caption_long', ''),
                             captions.get('caption_short', ''), 'Scheduled', schedule_at, '', '')))


class MockPublisher:
    def __init__(self, root, now):
        self.root = Path(root) / 'local' / 'outbox'
        self.now = now

    def publish(self, content_item, platforms, schedule_at):
        row = post_row(content_item, schedule_at, content_item['video_key'])
        row['Posted At'] = self.now()
        row['Result'] = results_for(platforms, {})
        self.root.mkdir(parents=True, exist_ok=True)
        target = self.root / (row['Post ID'] + '.json')
        if not target.exists():
            temp = target.with_suffix('.tmp')
            temp.write_text(json.dumps(row, indent=2, ensure_ascii=False), encoding='utf-8')
            temp.replace(target)
        return self.sync(content_item, platforms)

    def sync(self, item, platforms):
        row = json.loads((self.root / (item['post_id'] + '.json')).read_text(encoding='utf-8'))
        return normalize_result(row['Posted At'], row['Result'], platforms)


def results_for(platforms, fields):
    return {platform: {'status': 'posted', **fields} for platform in platforms}


def normalize_result(posted_at, result, platforms):
    """Convert the n8n integration receipt to a per-platform update."""
    if not result and not posted_at:
        return {}
    if isinstance(result, str):
        try:
            result = json.loads(result)
        except ValueError:
            result = result.strip()
    if not isinstance(result, dict):
        if result in (None, '', 'success', 'ok', 'posted') and posted_at:
            result = results_for(platforms, {})
        else:
            require(isinstance(result, str) and result, 'Invalid posting result.')
            result = {platform: {'status': 'failed', 'error': result} for platform in platforms}
    require(set(result) <= set(platforms), 'The receipt includes unexpected platforms.')
    updates = {}
    for platform, entry in result.items():
        require(isinstance(entry, dict) and entry.get('status') in ('posted', 'failed', 'submitted'),
                'The receipt must include a valid status for each reported platform.')
        status = entry['status']
        error = entry.get('error', '')
        require(isinstance(error, str), 'The platform error must be text.')
        updates[platform] = {'status': status}
        if status == 'posted':
            require(isinstance(posted_at, str) and 0 < len(posted_at) <= 100,
                    'A posted receipt must include Posted At.')
            updates[platform]['posted_at'] = posted_at
        if status == 'failed':
            updates[platform]['error'] = error[:500] or 'The destination reported a failure.'
    return updates


class GoogleMedia:
    def __init__(self, config):
        self.folder = file_id(config['drive_folder'])
        self.config = config
        self.drive = None

    def service(self, name, version):
        import httplib2
        from google_auth_httplib2 import AuthorizedHttp
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build

        account = Credentials.from_authorized_user_info(self.config['oauth'])
        http = AuthorizedHttp(account, http=httplib2.Http(timeout=30))
        return build(name, version, http=http, cache_discovery=False)

    def url(self, item):
        from googleapiclient.errors import HttpError
        from googleapiclient.http import MediaFileUpload

        self.drive = self.drive or self.service('drive', 'v3')
        files = self.drive.files()
        drive_id = item.get('drive_file_id')
        if not drive_id:
            drive_id = files.generateIds(count=1, space='drive').execute()['ids'][0]
            item['reserve_drive_id'](drive_id)
        try:
            existing = files.get(fileId=drive_id, fields='id,parents,trashed,appProperties',
                                 supportsAllDrives=True).execute()
        except HttpError as error:
            if error.resp.status != 404:
                raise
            existing = None
        if existing:
            require(not existing.get('trashed') and self.folder in existing.get('parents', [])
                    and existing.get('appProperties', {}).get('post_key') == item['delivery_key'],
                    'The reserved Drive file could not be reused.')
        else:
            request = files.create(body={'id': drive_id, 'name': item['post_id'] + '.mp4',
                                          'parents': [self.folder],
                                          'appProperties': {'post_key': item['delivery_key']}},
                                   media_body=MediaFileUpload(str(item['video_path']), mimetype='video/mp4',
                                                              resumable=True, chunksize=8 * 1024 * 1024),
                                   fields='id', supportsAllDrives=True)
            response = None
            while response is None:
                _, response = request.next_chunk()
        return DRIVE_DOWNLOAD + drive_id


class SheetPublisher:
    def __init__(self, config, media=None, values=None):
        self.media = media if media is not None else GoogleMedia(config)
        self.book = file_id(config['sheet_id'])
        self.range = "'" + config['sheet_tab'].replace("'", "''") + "'!A:I"
        self.values = values

    def rows(self, item):
        if self.values is None:
            self.values = self.media.service('sheets', 'v4').spreadsheets().values()
        rows = self.values.get(spreadsheetId=self.book, range=self.range).execute().get('values', [])
        require(rows and rows[0] == list(COLUMNS), 'Set the exact publishing headers in row 1.')
        matches = [dict(zip(COLUMNS, row)) for row in rows[1:] if row and row[0] == item['post_id']]
        require(len(matches) <= 1, 'The publishing sheet contains duplicate Post IDs.')
        if not matches:
            return None
        require(item.get('drive_file_id') and matches[0].get('Video URL') == DRIVE_DOWNLOAD + item['drive_file_id'],
                'This Post ID already belongs to another row in the publishing sheet.')
        return matches[0]

    def publish(self, content_item, platforms, schedule_at):
        try:
            row = self.rows(content_item)
            if row is None:
                row = post_row(content_item, schedule_at, self.media.url(content_item))
                self.values.append(spreadsheetId=self.book, range=self.range, valueInputOption='RAW',
                                   insertDataOption='INSERT_ROWS', body={'values': [list(row.values())]}).execute()
            return self.receipt(row, platforms)
        except PlanError:
            raise
        except Exception:
            raise Retryable('Google could not submit the post. Check Drive and Sheets access.') from None

    @staticmethod
    def receipt(row, platforms):
        return normalize_result(row.get('Posted At', ''), row.get('Result', ''), platforms) if row else {}

    def sync(self, item, platforms):
        try:
            row = self.rows(item)
            if row is None:
                raise Retryable('The submitted post is missing from the publishing sheet.')
            return self.receipt(row, platforms)
        except PlanError:
            raise
        except Exception:
            raise Retryable('Google could not read the posting result.') from None


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class WebhookPublisher:
    def __init__(self, config, media=None, opener=None):
        self.media = media if media is not None else GoogleMedia(config)
        self.url = config['webhook_url']
        target = urlsplit(self.url)
        require(target.hostname and not (target.username or target.password or target.fragment)
                and (target.scheme == 'https' or
                     (target.scheme == 'http' and target.hostname in ('localhost', '127.0.0.1', '::1'))),
                'Configure an HTTPS webhook or a loopback HTTP webhook.')
        self.token = config.get('webhook_token')
        self.opener = opener or build_opener(NoRedirect())

    def publish(self, content_item, platforms, schedule_at):
        headers = {'Content-Type': 'application/json', 'Idempotency-Key': content_item['delivery_key'],
                   'X-Post-Platforms': ','.join(platforms)}
        if self.token:
            headers['Authorization'] = 'Bearer ' + self.token
        try:
            row = post_row(content_item, schedule_at, self.media.url(content_item))
            request = Request(self.url, data=json.dumps(row).encode(), headers=headers, method='POST')
            with self.opener.open(request, timeout=30) as response:
                body = response.read(65537)
        except PlanError:
            raise
        except HTTPError as error:
            if 400 <= error.code < 500 and error.code not in (408, 409, 425, 429):
                raise PlanError(f'The publishing webhook rejected the request (HTTP {error.code}).') from None
            raise Retryable('The publishing webhook could not accept the post.') from None
        except Exception:
            raise Retryable('Could not reach Drive or the publishing webhook.') from None
        # A 2xx response is a submission even if the response body contains no receipt.
        try:
            receipt = json.loads(body) if len(body) <= 65536 else {}
            return normalize_result(receipt.get('Posted At'), receipt.get('Result'), platforms)
        except (ValueError, AttributeError, TypeError):
            return {}

    def sync(self, item, platforms):
        return {}


def configured_publisher(config, root, now):
    try:
        kind = config.get('publisher', 'mock')
        if kind == 'mock':
            return MockPublisher(root, now)
        if kind == 'sheet':
            return SheetPublisher(config)
        if kind == 'webhook':
            return WebhookPublisher(config)
    except PlanError:
        raise
    except (KeyError, ValueError, TypeError, AttributeError):
        raise PlanError('This workspace has invalid or incomplete publishing configuration.') from None
    raise PlanError('Choose a supported publisher in the workspace configuration.')
