"""Workspace provisioning and machine-key authentication for the loopback agent listener."""
import hashlib
import hmac
import json
import os
import re
import secrets
from collections import deque
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from time import monotonic

from .plan import require

WORKSPACE_ID = re.compile(r'[a-z][a-z0-9-]{0,47}')
KEY = re.compile(r'Bearer ([a-z][a-z0-9-]{0,47})\.([A-Za-z0-9_-]{43})')
REGISTRY = 'agent-workspaces.json'
VERSION = 1
REQUESTS_PER_MINUTE = 60


def migrate_workspace(state, workspace_id):
    """Label the existing store in place. Dedicated stores start empty."""
    scope = {'version': VERSION, 'id': workspace_id}
    require(state.get('workspace_scope', scope) == scope, 'This data directory belongs to a different workspace.')
    state.setdefault('workspace_scope', scope)


def workspace_root(root, workspace_id):
    require(WORKSPACE_ID.fullmatch(workspace_id) and workspace_id != 'local', 'Choose a unique workspace ID.')
    base = Path(root).resolve()
    path = base / 'agent-workspaces' / ('ws-' + workspace_id)
    require(path.resolve() == path, 'Workspace storage must not be redirected.')
    return path


def read_registry(root):
    path = root / REGISTRY
    if not path.exists():
        return {}
    registry = json.loads(path.read_text(encoding='utf-8'))
    require(registry['version'] == VERSION, 'Unsupported agent workspace registry version.')
    rows = registry['workspaces']
    for name, digest in rows.items():
        workspace_root(root, name)
        require(re.fullmatch(r'[a-f0-9]{64}', digest), 'Invalid workspace key digest.')
    return rows


def digest(secret):
    return hashlib.sha256(secret.encode('ascii')).hexdigest()


def provision(root, workspace_id, profile_file, key_file, demo_factory):
    """Offline command. Publish credentials only after creating the dedicated profile."""
    root = Path(root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    workspace_path = workspace_root(root, workspace_id)
    rows = read_registry(root)
    require(workspace_id not in rows and not workspace_path.exists(), 'This workspace already exists.')
    profile = json.loads(profile_file.read_text(encoding='utf-8'))
    require(isinstance(profile, dict), 'Supply a profile JSON object.')
    from .brand_profiles import validate_profile
    validate_profile(profile, [])
    key_file = key_file.resolve()
    repo = Path(__file__).resolve().parents[1]
    require(not key_file.is_relative_to(repo) and not key_file.is_relative_to(root),
            'Choose a private key destination outside the repository and workspace data.')
    secret = secrets.token_urlsafe(32)
    workspace_path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='provision-', dir=workspace_path.parent) as scratch:
        temporary = Path(scratch)
        staged = temporary / 'workspace'
        demo = demo_factory(staged, workspace_id=workspace_id)
        try:
            demo.save_brand_profile({'workspace_id': workspace_id, 'profile': profile})
        finally:
            demo.pool.shutdown()
            demo.transcription_pool.shutdown()
        rows[workspace_id] = digest(secret)
        staged_registry = temporary / REGISTRY
        staged_registry.write_text(json.dumps({'version': VERSION, 'workspaces': rows}, indent=2), encoding='utf-8')
        # O_EXCL avoids overwriting an existing key file. On Windows the file inherits
        # the directory's ACL. The directory must already be private to the operator.
        fd = os.open(key_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        moved = False
        try:
            with os.fdopen(fd, 'w', encoding='ascii') as output:
                output.write(workspace_id + '.' + secret + '\n')
            staged.rename(workspace_path)
            moved = True
            staged_registry.replace(root / REGISTRY)
        except OSError:
            if moved:
                workspace_path.rename(staged)
            key_file.unlink(missing_ok=True)
            raise


def update_profile(root, workspace_id, profile_file, demo_factory):
    """Replace an operator-managed profile while the agent listener is offline."""
    from .agent_api import asset_id

    directory = Path(root).resolve()
    require(workspace_id in read_registry(directory), 'Unknown workspace.')
    profile = json.loads(profile_file.read_text(encoding='utf-8'))
    require(isinstance(profile, dict), 'Supply a profile JSON object.')
    demo = demo_factory(workspace_root(directory, workspace_id), workspace_id=workspace_id)
    try:
        assets = {asset_id(asset['key']): asset['key'] for asset in demo.state['assets']}
        current = demo.state['brand_kits'][workspace_id]['profile']
        if 'photo_library' in profile:
            photos = profile['photo_library']
            require(isinstance(photos, list), 'Supply a photo library list.')
            for photo in photos:
                require(isinstance(photo, dict) and isinstance(photo.get('asset_key'), str)
                        and photo['asset_key'] in assets, 'Choose a photo from this workspace.')
                photo['asset_key'] = assets[photo['asset_key']]
        else:
            profile['photo_library'] = current.get('photo_library', [])
        logo = profile.get('logo_asset_key')
        if logo:
            require(isinstance(logo, str) and logo in assets, 'Choose a logo from this workspace.')
            profile['logo_asset_key'] = assets[logo]
        demo.save_brand_profile({'workspace_id': workspace_id, 'profile': profile})
    finally:
        demo.pool.shutdown()
        demo.transcription_pool.shutdown()


class Workspaces:
    def __init__(self, root, demo_factory, *, now=monotonic, limit=REQUESTS_PER_MINUTE):
        self.root = Path(root).resolve()
        self.digests = read_registry(self.root)
        self.demos = {}
        for name in self.digests:
            path = workspace_root(self.root, name)
            require((path / 'state.json').is_file(), 'A registered workspace is missing its state file.')
            demo = demo_factory(path, workspace_id=name)
            require(name in demo.state['brand_kits'], 'A registered workspace is missing its profile.')
            self.demos[name] = demo
        self.now = now
        self.limit = limit
        self.lock = Lock()
        self.calls = {name: deque() for name in self.digests}

    def authenticate(self, authorization):
        match = KEY.fullmatch(authorization)
        if not match:
            return None
        name, secret = match.groups()
        expected = self.digests.get(name, '0' * 64)
        if hmac.compare_digest(expected, digest(secret)):
            return self.demos.get(name)
        return None

    def allow(self, workspace_id):
        with self.lock:
            now = self.now()
            calls = self.calls[workspace_id]
            while calls and calls[0] <= now - 60:
                calls.popleft()
            if len(calls) >= self.limit:
                return False
            calls.append(now)
            return True
