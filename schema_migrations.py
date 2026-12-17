"""Safe, idempotent database migrations for course-project features."""
from pathlib import Path
import shutil
import sqlite3
from datetime import datetime

SCHEMA_VERSION = 6
DDL = """
CREATE TABLE IF NOT EXISTS schema_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS inventory_events (
 event_id INTEGER PRIMARY KEY AUTOINCREMENT, label_id INTEGER, batch_id INTEGER,
 package_id INTEGER, event_type TEXT NOT NULL CHECK(event_type IN ('load','unload','cancel','restore','delivery')),
 quantity INTEGER NOT NULL DEFAULT 1 CHECK(quantity > 0), previous_status INTEGER,
 new_status INTEGER, source TEXT NOT NULL DEFAULT 'application', correlation_id TEXT,
 occurred_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 FOREIGN KEY(label_id) REFERENCES labels(label_id), FOREIGN KEY(batch_id) REFERENCES batches(batch_id),
 FOREIGN KEY(package_id) REFERENCES packages(package_id));
CREATE INDEX IF NOT EXISTS idx_inventory_events_time ON inventory_events(occurred_at);
CREATE INDEX IF NOT EXISTS idx_inventory_events_label ON inventory_events(label_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_inventory_events_correlation
 ON inventory_events(correlation_id,event_type,label_id) WHERE correlation_id IS NOT NULL;
CREATE TABLE IF NOT EXISTS decision_sessions (
 session_id TEXT PRIMARY KEY, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 planned_date TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'calculated', rule_version TEXT NOT NULL,
 request_json TEXT NOT NULL, result_json TEXT, confirmed_candidate_id TEXT, confirmed_at TEXT,
 data_time TEXT, ai_status TEXT NOT NULL DEFAULT 'not_configured', limitation TEXT,
 updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS decision_candidates (
 candidate_id TEXT PRIMARY KEY, session_id TEXT NOT NULL, package_id INTEGER NOT NULL,
 requested_quantity REAL NOT NULL, available_quantity REAL NOT NULL, in_transit_quantity REAL NOT NULL,
 shortage_quantity REAL NOT NULL, rank_no INTEGER NOT NULL, details_json TEXT NOT NULL,
 batch_id INTEGER, available_qty REAL NOT NULL DEFAULT 0, unit TEXT, selected INTEGER NOT NULL DEFAULT 0,
 FOREIGN KEY(session_id) REFERENCES decision_sessions(session_id) ON DELETE CASCADE,
 FOREIGN KEY(package_id) REFERENCES packages(package_id), FOREIGN KEY(batch_id) REFERENCES batches(batch_id));
CREATE TABLE IF NOT EXISTS decision_audits (
 audit_id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT NOT NULL, action TEXT NOT NULL,
 details TEXT, basis_json TEXT, ai_summary TEXT, operator_choice TEXT,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 FOREIGN KEY(session_id) REFERENCES decision_sessions(session_id) ON DELETE CASCADE);
CREATE TABLE IF NOT EXISTS delivery_commits (
 correlation_id TEXT PRIMARY KEY, delivery_id INTEGER NOT NULL, item_id INTEGER NOT NULL,
 result_json TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 FOREIGN KEY(delivery_id) REFERENCES deliveries(delivery_id), FOREIGN KEY(item_id) REFERENCES items(item_id));
CREATE TABLE IF NOT EXISTS decision_business_actions (
 session_id TEXT NOT NULL, action TEXT NOT NULL, entity_id INTEGER, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 PRIMARY KEY(session_id,action), FOREIGN KEY(session_id) REFERENCES decision_sessions(session_id) ON DELETE CASCADE);
CREATE INDEX IF NOT EXISTS idx_decision_sessions_status_created ON decision_sessions(status,created_at);
CREATE UNIQUE INDEX IF NOT EXISTS idx_decision_candidates_session_rank ON decision_candidates(session_id,rank_no);
"""

EXPECTED_COLUMNS = {
    'decision_sessions': {
        'data_time': 'TEXT', 'ai_status': "TEXT NOT NULL DEFAULT 'not_configured'",
        'limitation': 'TEXT', 'updated_at': 'TEXT',
    },
    'decision_candidates': {
        'batch_id': 'INTEGER', 'available_qty': 'REAL NOT NULL DEFAULT 0',
        'unit': 'TEXT', 'selected': 'INTEGER NOT NULL DEFAULT 0',
    },
    'decision_audits': {
        'basis_json': 'TEXT', 'ai_summary': 'TEXT', 'operator_choice': 'TEXT',
    },
}

def _ensure_expected_columns(connection):
    for table, columns in EXPECTED_COLUMNS.items():
        existing={row[1] if not isinstance(row,dict) else row['name'] for row in connection.execute(f'PRAGMA table_info({table})')}
        for name,declaration in columns.items():
            if name not in existing:
                connection.execute(f'ALTER TABLE {table} ADD COLUMN {name} {declaration}')

def ensure_schema(connection: sqlite3.Connection, database_path: str | None = None) -> int:
    """Upgrade a database transactionally and create a timestamped backup first."""
    row = connection.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='schema_meta'").fetchone()
    current = 0
    if row:
        version = connection.execute("SELECT value FROM schema_meta WHERE key='schema_version'").fetchone()
        if version: current = int(version[0] if not isinstance(version, dict) else version['value'])
    if current >= SCHEMA_VERSION: return current
    if database_path and Path(database_path).is_file() and Path(database_path).stat().st_size:
        stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        backup = Path(database_path).with_suffix(f'.backup_{stamp}.db')
        if not backup.exists(): shutil.copy2(database_path, backup)
    try:
        connection.execute('BEGIN IMMEDIATE')
        for statement in DDL.split(';'):
            if statement.strip():
                connection.execute(statement)
        _ensure_expected_columns(connection)
        connection.execute("UPDATE decision_sessions SET updated_at=COALESCE(updated_at,created_at,CURRENT_TIMESTAMP)")
        connection.execute("INSERT INTO schema_meta(key,value) VALUES('schema_version',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (str(SCHEMA_VERSION),))
        connection.commit()
    except Exception:
        connection.rollback(); raise
    return SCHEMA_VERSION
