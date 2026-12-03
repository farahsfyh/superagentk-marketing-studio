"""Private, versioned generation state under the local data root."""
from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import json
import os
import sqlite3

from providers.llm import ModelError, Usage


def migrate(connection):
    """Add the ledger and cache on first use, leaving editor state.json intact."""
    connection.execute('BEGIN IMMEDIATE')
    version = connection.execute('PRAGMA user_version').fetchone()[0]
    if version == 0:
        connection.execute("""
            CREATE TABLE usage (
                id INTEGER PRIMARY KEY,
                workspace TEXT NOT NULL,
                provider TEXT NOT NULL,
                model TEXT NOT NULL,
                purpose TEXT NOT NULL,
                time TEXT NOT NULL,
                status TEXT NOT NULL,
                input_tokens INTEGER,
                output_tokens INTEGER,
                estimated_cost_microusd INTEGER NOT NULL
            )
        """)
        connection.execute('CREATE INDEX usage_by_workspace ON usage(workspace)')
        connection.execute('CREATE TABLE photos (asset_key TEXT PRIMARY KEY, value TEXT NOT NULL)')
        connection.execute('PRAGMA user_version = 1')
    elif version != 1:
        raise RuntimeError('Unsupported Director state version.')


def config_money(name, default):
    return money(os.getenv(name, default))


def money(amount):
    try:
        value = Decimal(str(amount)) * 1_000_000
        if not value.is_finite() or not 0 <= value <= 1_000_000_000_000 or value != value.to_integral_value():
            raise InvalidOperation
        return int(value)
    except InvalidOperation:
        raise ModelError('invalid_budget_setting') from None


class DirectorState:
    def __init__(self, root, workspace_cap=None):
        self.workspace_cap = workspace_cap
        self.path = root / 'director.sqlite3'

    @contextmanager
    def connection(self):
        conn = sqlite3.connect(self.path, timeout=15)
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def initialize(self):
        with self.connection() as conn:
            migrate(conn)

    def cached_photo(self, asset_key):
        with self.connection() as conn:
            row = conn.execute('SELECT value FROM photos WHERE asset_key = ?', (asset_key,)).fetchone()
        return json.loads(row[0]) if row else None

    def remember_photo(self, asset_key, value):
        with self.connection() as conn:
            conn.execute('INSERT OR IGNORE INTO photos VALUES (?, ?)', (asset_key, json.dumps(value)))

    def reserve(self, workspace, adapter, purpose):
        cap = None
        estimate = 0
        if adapter.provider != 'mock':
            override = self.workspace_cap(workspace) if self.workspace_cap else None
            cap = money(override) if override is not None else config_money('AUTOPILOT_WORKSPACE_CAP_USD', '0')
            estimate = config_money(f'AUTOPILOT_{purpose.upper()}_CALL_ESTIMATE_USD', '0')
            if not estimate:
                raise ModelError('missing_call_estimate')
        with self.connection() as conn:
            conn.execute('BEGIN IMMEDIATE')
            spent = conn.execute('SELECT COALESCE(SUM(estimated_cost_microusd), 0) FROM usage WHERE workspace = ?',
                                 (workspace,)).fetchone()[0]
            if cap is not None and spent + estimate > cap:
                raise ModelError('workspace_cap')
            return conn.execute("""
                INSERT INTO usage(workspace, provider, model, purpose, time, status, estimated_cost_microusd)
                VALUES (?, ?, ?, ?, ?, 'started', ?)
            """, (workspace, adapter.provider, adapter.model, purpose, datetime.now(timezone.utc).isoformat(),
                  estimate)).lastrowid

    def generate(self, workspace, adapter, purpose, system, user, schema, validate, images=None):
        call = self.reserve(workspace, adapter, purpose)
        usage = Usage()
        status = 'interrupted'
        try:
            result = adapter.generate_json(system, user, schema, images, usage=usage)
            try:
                validate(result)
            except ValueError:
                status = 'invalid_output'
                raise
            status = 'accepted'
            return result
        except ModelError as error:
            status = str(error)
            raise
        finally:
            with self.connection() as conn:
                conn.execute('UPDATE usage SET status = ?, input_tokens = ?, output_tokens = ? WHERE id = ?',
                             (status, usage.input_tokens, usage.output_tokens, call))
