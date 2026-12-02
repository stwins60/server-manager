import os

basedir = os.path.abspath(os.path.dirname(__file__))
instance_dir = os.path.join(basedir, "instance")
os.makedirs(instance_dir, exist_ok=True)


class Config:
    SECRET_KEY = os.environ.get("FLASK_SECRET_KEY", "dev-secret-change-me")
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL", f"sqlite:///{os.path.join(instance_dir, 'servermanager.db')}"
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Path to the Fernet key used to encrypt stored SSH credentials at rest.
    CRYPTO_KEY_PATH = os.environ.get(
        "CRYPTO_KEY_PATH", os.path.join(instance_dir, "secret.key")
    )

    # SSH behaviour
    SSH_CONNECT_TIMEOUT = int(os.environ.get("SSH_CONNECT_TIMEOUT", 8))
    SSH_COMMAND_TIMEOUT = int(os.environ.get("SSH_COMMAND_TIMEOUT", 15))

    # Background polling
    METRICS_POLL_ENABLED = os.environ.get("METRICS_POLL_ENABLED", "true").lower() == "true"
    METRICS_POLL_INTERVAL_MINUTES = int(os.environ.get("METRICS_POLL_INTERVAL_MINUTES", 5))
    METRICS_RETENTION_DAYS = int(os.environ.get("METRICS_RETENTION_DAYS", 14))
