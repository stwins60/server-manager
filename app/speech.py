"""Speech-to-text via the OpenAI audio transcription endpoint (Whisper).

The browser records audio (via MediaRecorder) and uploads the blob as-is;
we hand it straight to OpenAI rather than doing any local audio processing.
"""
import os

from app.ai_client import get_openai_client
from app.models import Settings


class TranscriptionError(Exception):
    pass


def transcribe_audio(file_storage):
    """file_storage: a werkzeug FileStorage from request.files. Returns the
    transcribed text, or raises TranscriptionError."""
    client, _ = get_openai_client()
    if client is None:
        raise TranscriptionError("OpenAI is not configured. Add an API key on the Settings page.")

    settings = Settings.get()
    model = settings.whisper_model or os.environ.get("OPENAI_WHISPER_MODEL", "whisper-1")

    filename = file_storage.filename or "audio.webm"
    mimetype = file_storage.mimetype or "audio/webm"

    try:
        result = client.audio.transcriptions.create(
            model=model,
            file=(filename, file_storage.stream, mimetype),
        )
    except Exception as exc:  # noqa: BLE001
        raise TranscriptionError(f"Transcription failed: {exc}") from exc

    text = result if isinstance(result, str) else getattr(result, "text", None)
    if not text:
        raise TranscriptionError("Transcription returned no text.")
    return text.strip()
