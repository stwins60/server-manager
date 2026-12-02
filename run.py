import os

from dotenv import load_dotenv

load_dotenv()

from app import create_app  # noqa: E402

# Module-level `app` so a WSGI server (gunicorn, in Docker) can import
# `run:app` directly without going through the __main__ block below.
app = create_app()

if __name__ == "__main__":
    host = os.environ.get("FLASK_RUN_HOST", "127.0.0.1")
    port = int(os.environ.get("FLASK_RUN_PORT", 5000))
    debug = os.environ.get("FLASK_DEBUG", "true").lower() == "true"
    # use_reloader=False so the background metrics scheduler doesn't get
    # started twice by Flask's debug reloader.
    app.run(host=host, port=port, debug=debug, use_reloader=False)
