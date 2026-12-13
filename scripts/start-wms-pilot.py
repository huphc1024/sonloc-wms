"""Start a provisioned pilot API using only its own application configuration."""

import argparse
import os
from pathlib import Path
import subprocess
import sys

from dotenv import dotenv_values

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("config", type=Path)
args = parser.parse_args()
if not args.config.is_file():
    parser.error("Pilot configuration file does not exist.")
config = dotenv_values(args.config, interpolate=False)
required = {"DATABASE_URL", "JWT_SECRET", "SENTRY_TOKEN_PEPPER", "SENTRY_ENCRYPTION_KEY", "FLASK_PORT"}
if any(not config.get(key) for key in required):
    parser.error("Pilot configuration is incomplete.")
environment = {
    key: value for key, value in os.environ.items()
    if key.lower() in {"path", "systemroot", "windir", "temp", "tmp"}
}
environment.update({key: value for key, value in config.items() if value is not None})
environment.update(PYTHON_DOTENV_DISABLED="1", API_BIND_HOST="127.0.0.1")
root = Path(__file__).resolve().parents[1]
raise SystemExit(subprocess.call(
    [sys.executable, "-m", "flask", "--app", "app:create_app", "run",
     "--host", "127.0.0.1", "--port", config["FLASK_PORT"]],
    cwd=root / "api",
    env=environment,
))
