"""Builds a configured OpenAI client from stored/environment settings.

The API key can come from two places, checked in this order:
1. Settings row in the database (set via the Settings page in the UI),
   stored encrypted with the same Fernet key used for SSH credentials.
2. The OPENAI_API_KEY environment variable (handy for Docker/headless use).

If neither is present, get_openai_client() returns (None, None) and callers
are expected to degrade gracefully rather than error out -- AI features are
optional, the rest of the app works fine without them.
"""
import os

from openai import OpenAI

from app.crypto_utils import decrypt
from app.models import Settings

DEFAULT_MODEL = "gpt-4o-mini"


def get_openai_client():
    settings = Settings.get()

    api_key = decrypt(settings.openai_api_key_encrypted) if settings.openai_api_key_encrypted else None
    api_key = api_key or os.environ.get("OPENAI_API_KEY")
    if not api_key:
        return None, None

    model = settings.openai_model or os.environ.get("OPENAI_MODEL", DEFAULT_MODEL)
    return OpenAI(api_key=api_key), model
