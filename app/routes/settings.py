import os
import re

from flask import Blueprint, flash, redirect, render_template, request, url_for

from app.crypto_utils import encrypt
from app.extensions import db
from app.models import Settings

bp = Blueprint("settings", __name__, url_prefix="/settings")

_TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


@bp.route("/", methods=["GET", "POST"])
def edit():
    settings = Settings.get()

    if request.method == "POST":
        api_key = request.form.get("openai_api_key", "").strip()
        if api_key:
            settings.openai_api_key_encrypted = encrypt(api_key)

        if request.form.get("clear_key") == "1":
            settings.openai_api_key_encrypted = None

        model = request.form.get("openai_model", "").strip()
        settings.openai_model = model or "gpt-4o-mini"

        whisper_model = request.form.get("whisper_model", "").strip()
        settings.whisper_model = whisper_model or "whisper-1"

        wake_word = request.form.get("wake_word", "").strip().lower()
        settings.wake_word = wake_word or "hey server"

        settings.briefing_enabled = request.form.get("briefing_enabled") == "1"

        briefing_time = request.form.get("briefing_time", "").strip()
        if briefing_time and _TIME_RE.match(briefing_time):
            settings.briefing_time = briefing_time
        elif not briefing_time:
            settings.briefing_time = settings.briefing_time or "08:00"
        else:
            flash("Briefing time must be in HH:MM format -- left unchanged.", "info")

        db.session.commit()
        flash("Settings saved.", "success")
        return redirect(url_for("settings.edit"))

    has_stored_key = bool(settings.openai_api_key_encrypted)
    has_env_key = bool(os.environ.get("OPENAI_API_KEY"))
    return render_template(
        "settings.html", settings=settings, has_stored_key=has_stored_key, has_env_key=has_env_key
    )
