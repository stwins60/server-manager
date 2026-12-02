import json
from datetime import datetime

from app.extensions import db


class Server(db.Model):
    __tablename__ = "servers"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    host = db.Column(db.String(255), nullable=False)
    port = db.Column(db.Integer, nullable=False, default=22)
    username = db.Column(db.String(120), nullable=False)

    auth_type = db.Column(db.String(20), nullable=False, default="password")  # password | key
    secret_encrypted = db.Column(db.Text, nullable=True)       # encrypted password OR private key body
    passphrase_encrypted = db.Column(db.Text, nullable=True)   # encrypted key passphrase, optional

    group = db.Column(db.String(120), nullable=True)
    description = db.Column(db.Text, nullable=True)

    last_status = db.Column(db.String(20), default="unknown")  # online | offline | unknown
    last_checked_at = db.Column(db.DateTime, nullable=True)
    last_error = db.Column(db.Text, nullable=True)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    snapshots = db.relationship(
        "MetricSnapshot",
        backref="server",
        lazy="dynamic",
        cascade="all, delete-orphan",
        order_by="MetricSnapshot.timestamp.desc()",
    )

    def latest_snapshot(self):
        return self.snapshots.first()

    def to_dict(self):
        latest = self.latest_snapshot()
        return {
            "id": self.id,
            "name": self.name,
            "host": self.host,
            "port": self.port,
            "username": self.username,
            "auth_type": self.auth_type,
            "group": self.group,
            "description": self.description,
            "last_status": self.last_status,
            "last_checked_at": self.last_checked_at.isoformat() if self.last_checked_at else None,
            "last_error": self.last_error,
            "metrics": latest.to_dict() if latest else None,
        }


class MetricSnapshot(db.Model):
    __tablename__ = "metric_snapshots"

    id = db.Column(db.Integer, primary_key=True)
    server_id = db.Column(db.Integer, db.ForeignKey("servers.id"), nullable=False)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow, index=True)

    status = db.Column(db.String(20), default="success")  # success | error
    error_message = db.Column(db.Text, nullable=True)

    hostname = db.Column(db.String(255), nullable=True)
    os_info = db.Column(db.String(255), nullable=True)
    uptime_str = db.Column(db.String(120), nullable=True)

    load_1 = db.Column(db.Float, nullable=True)
    load_5 = db.Column(db.Float, nullable=True)
    load_15 = db.Column(db.Float, nullable=True)
    cpu_cores = db.Column(db.Integer, nullable=True)
    cpu_percent = db.Column(db.Float, nullable=True)

    mem_total_mb = db.Column(db.Float, nullable=True)
    mem_used_mb = db.Column(db.Float, nullable=True)
    mem_percent = db.Column(db.Float, nullable=True)

    swap_total_mb = db.Column(db.Float, nullable=True)
    swap_used_mb = db.Column(db.Float, nullable=True)

    disk_json = db.Column(db.Text, nullable=True)    # JSON list of mounts (from df)
    disk_root_percent = db.Column(db.Float, nullable=True)
    smart_json = db.Column(db.Text, nullable=True)   # JSON list of {device, health}, if smartctl available

    latency_ms = db.Column(db.Float, nullable=True)

    def to_dict(self):
        return {
            "timestamp": self.timestamp.isoformat() if self.timestamp else None,
            "status": self.status,
            "error_message": self.error_message,
            "hostname": self.hostname,
            "os_info": self.os_info,
            "uptime_str": self.uptime_str,
            "load": [self.load_1, self.load_5, self.load_15],
            "cpu_cores": self.cpu_cores,
            "cpu_percent": self.cpu_percent,
            "mem_total_mb": self.mem_total_mb,
            "mem_used_mb": self.mem_used_mb,
            "mem_percent": self.mem_percent,
            "swap_total_mb": self.swap_total_mb,
            "swap_used_mb": self.swap_used_mb,
            "disks": json.loads(self.disk_json) if self.disk_json else [],
            "disk_root_percent": self.disk_root_percent,
            "smart": json.loads(self.smart_json) if self.smart_json else None,
            "latency_ms": self.latency_ms,
        }


class Settings(db.Model):
    """Single-row table holding app-wide settings (OpenAI integration, voice
    features, and the scheduled briefing). Use Settings.get() rather than
    querying directly.

    New columns added after the table already existed in the wild are
    handled by app/migrations.py's lightweight ALTER TABLE runner -- see
    that module before adding more columns here.
    """

    __tablename__ = "settings"

    id = db.Column(db.Integer, primary_key=True)

    openai_api_key_encrypted = db.Column(db.Text, nullable=True)
    openai_model = db.Column(db.String(80), nullable=True, default="gpt-4o-mini")
    whisper_model = db.Column(db.String(80), nullable=True, default="whisper-1")

    # Voice / wake-word
    wake_word = db.Column(db.String(80), nullable=True, default="hey server")

    # Scheduled proactive briefing ("wake up call")
    briefing_enabled = db.Column(db.Boolean, nullable=False, default=False)
    briefing_time = db.Column(db.String(5), nullable=True, default="08:00")  # "HH:MM", server-local time
    last_briefing_date = db.Column(db.String(10), nullable=True)             # "YYYY-MM-DD", dedupes same-day runs
    last_briefing_text = db.Column(db.Text, nullable=True)
    last_briefing_at = db.Column(db.DateTime, nullable=True)
    last_briefing_delivered = db.Column(db.Boolean, nullable=False, default=True)

    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    @staticmethod
    def get():
        settings = Settings.query.first()
        if not settings:
            settings = Settings()
            db.session.add(settings)
            db.session.commit()
        return settings
