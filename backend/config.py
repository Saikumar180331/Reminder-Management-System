import os
from pathlib import Path

from dotenv import load_dotenv


BACKEND_ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = BACKEND_ROOT.parent
load_dotenv(BACKEND_ROOT / ".env")
load_dotenv(PROJECT_ROOT / ".env")


def get_app_env():
    app_env = os.getenv("APP_ENV", "development").strip().lower()

    if app_env not in {"development", "production"}:
        raise RuntimeError("APP_ENV must be either 'development' or 'production'.")

    return app_env


def get_secret_key():
    secret_key = os.getenv("SECRET_KEY", "").strip()
    lowered_key = secret_key.lower()
    placeholder_markers = ("replace", "change-me", "placeholder", "example")

    if (
        len(secret_key.encode("utf-8")) < 32
        or any(marker in lowered_key for marker in placeholder_markers)
    ):
        raise RuntimeError(
            "SECRET_KEY must be a non-placeholder value of at least 32 bytes."
        )

    return secret_key


def get_mysql_config():
    required = (
        "MYSQL_HOST",
        "MYSQL_PORT",
        "MYSQL_DATABASE",
        "MYSQL_USER",
        "MYSQL_PASSWORD",
    )
    missing = [
        name for name in required
        if not os.getenv(name, "").strip()
    ]

    if missing:
        raise RuntimeError(
            "Missing required MySQL environment variables: "
            + ", ".join(missing)
        )

    try:
        port = int(os.environ["MYSQL_PORT"])
    except ValueError as error:
        raise RuntimeError("MYSQL_PORT must be a valid TCP port number.") from error

    if not 1 <= port <= 65535:
        raise RuntimeError("MYSQL_PORT must be between 1 and 65535.")

    return {
        "host": os.environ["MYSQL_HOST"].strip(),
        "port": port,
        "database": os.environ["MYSQL_DATABASE"].strip(),
        "user": os.environ["MYSQL_USER"].strip(),
        "password": os.environ["MYSQL_PASSWORD"],
        "ssl_ca": str(BACKEND_ROOT / "isrgrootx1.pem"),
        "ssl_verify_cert": True,
        "ssl_verify_identity": True,
    }


def get_bool_env(name, default=False):
    value = os.getenv(name)

    if value is None:
        return default

    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False

    raise RuntimeError(f"{name} must be a boolean value.")
