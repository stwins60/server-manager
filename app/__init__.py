from flask import Flask

from config import Config
from app.crypto_utils import init_crypto
from app.extensions import db, scheduler
from app.migrations import run_light_migrations


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)

    init_crypto(app.config["CRYPTO_KEY_PATH"])
    db.init_app(app)

    from app.routes.ai import bp as ai_bp
    from app.routes.api import bp as api_bp
    from app.routes.argus import bp as argus_bp
    from app.routes.dashboard import bp as dashboard_bp
    from app.routes.servers import bp as servers_bp
    from app.routes.settings import bp as settings_bp
    from app.routes.terminal import bp as terminal_bp

    app.register_blueprint(dashboard_bp)
    app.register_blueprint(servers_bp)
    app.register_blueprint(api_bp)
    app.register_blueprint(terminal_bp)
    app.register_blueprint(ai_bp)
    app.register_blueprint(settings_bp)
    app.register_blueprint(argus_bp)

    with app.app_context():
        db.create_all()

    run_light_migrations(app)

    _init_scheduler(app)

    return app


def _init_scheduler(app):
    if scheduler.running:
        return

    from datetime import datetime, timedelta

    from app.metrics_service import poll_server
    from app.models import MetricSnapshot, Server, Settings

    if app.config.get("METRICS_POLL_ENABLED"):
        def poll_job():
            with app.app_context():
                for server in Server.query.all():
                    try:
                        poll_server(
                            server,
                            ssh_command_timeout=app.config["SSH_COMMAND_TIMEOUT"],
                            connect_timeout=app.config["SSH_CONNECT_TIMEOUT"],
                        )
                    except Exception:  # noqa: BLE001
                        app.logger.exception("Failed to poll server %s", server.name)
                cutoff = datetime.utcnow() - timedelta(days=app.config["METRICS_RETENTION_DAYS"])
                MetricSnapshot.query.filter(MetricSnapshot.timestamp < cutoff).delete()
                db.session.commit()

        scheduler.add_job(
            poll_job,
            "interval",
            minutes=app.config["METRICS_POLL_INTERVAL_MINUTES"],
            id="poll_servers",
            replace_existing=True,
        )

    # "Wake up call": checks once a minute whether it's time for the
    # scheduled proactive briefing. Cheap when idle -- it only calls OpenAI
    # once it actually matches the configured time and hasn't already run
    # today. The browser (Argus page) polls /api/briefing/pending and
    # speaks it via text-to-speech when one shows up.
    def briefing_job():
        with app.app_context():
            from app import ai_assistant

            settings = Settings.get()
            if not settings.briefing_enabled or not settings.briefing_time:
                return

            now = datetime.now()
            if now.strftime("%H:%M") != settings.briefing_time:
                return

            today = now.strftime("%Y-%m-%d")
            if settings.last_briefing_date == today:
                return  # already generated today

            servers_data = [s.to_dict() for s in Server.query.all()]
            text = ai_assistant.generate_briefing(servers_data)
            if text is None:
                return  # AI not configured -- skip silently, try again next minute until it is

            settings.last_briefing_text = text
            settings.last_briefing_date = today
            settings.last_briefing_at = datetime.utcnow()
            settings.last_briefing_delivered = False
            db.session.commit()

    scheduler.add_job(briefing_job, "interval", minutes=1, id="briefing_check", replace_existing=True)

    scheduler.start()
