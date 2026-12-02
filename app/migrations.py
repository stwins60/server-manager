"""A deliberately tiny migration runner -- not Alembic.

db.create_all() only creates tables that don't exist yet; it never ALTERs an
existing table to add new columns. Since this app has been running against
a real SQLite file before some of these columns existed, new columns need
an explicit ALTER TABLE the first time the app starts against an old DB.

Add an entry to TABLE_COLUMNS whenever a new column is added to a model that
might already exist on disk. Safe to run every startup: it only adds columns
that are actually missing.
"""
from sqlalchemy import text

from app.extensions import db

# table -> {column: DDL fragment after the column name}
TABLE_COLUMNS = {
    "settings": {
        "whisper_model": "VARCHAR(80) DEFAULT 'whisper-1'",
        "wake_word": "VARCHAR(80) DEFAULT 'hey server'",
        "briefing_enabled": "BOOLEAN DEFAULT 0",
        "briefing_time": "VARCHAR(5) DEFAULT '08:00'",
        "last_briefing_date": "VARCHAR(10)",
        "last_briefing_text": "TEXT",
        "last_briefing_at": "DATETIME",
        "last_briefing_delivered": "BOOLEAN DEFAULT 1",
    },
}


def run_light_migrations(app):
    with app.app_context():
        with db.engine.connect() as conn:
            for table, columns in TABLE_COLUMNS.items():
                exists = conn.execute(
                    text("SELECT name FROM sqlite_master WHERE type='table' AND name=:t"),
                    {"t": table},
                ).fetchone()
                if not exists:
                    # Table doesn't exist yet -- db.create_all() (called just
                    # before this) will have created it fresh with every
                    # current column already, so there's nothing to add.
                    continue

                existing_cols = {row[1] for row in conn.execute(text(f"PRAGMA table_info({table})"))}
                for col, ddl in columns.items():
                    if col not in existing_cols:
                        conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}"))
                        app.logger.info("migrations: added %s.%s", table, col)
            conn.commit()
