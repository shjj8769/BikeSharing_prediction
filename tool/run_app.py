"""Run Flutter with the public settings from the project environment."""

import os
from pathlib import Path
import sys


def main():
    root = Path(__file__).resolve().parents[1]
    public_names = ("BIKE_API_BASE_URL", "NAVER_MAP_CLIENT_ID", "NAVER_CLIENT_ID")
    settings = {}
    env_file = root / ".env"
    if env_file.is_file():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            name, _, value = line.strip().removeprefix("export ").partition("=")
            if name.strip() in public_names:
                settings[name.strip()] = value.strip().strip("'\"")

    settings.update({name: os.environ[name] for name in public_names if name in os.environ})
    base_url = settings.get("BIKE_API_BASE_URL") or "http://192.168.20.63:8000"
    map_client_id = settings.get("NAVER_MAP_CLIENT_ID") or settings.get("NAVER_CLIENT_ID", "")
    os.chdir(root)
    os.execvp("flutter", [
        "flutter", "run",
        f"--dart-define=BIKE_API_BASE_URL={base_url}",
        f"--dart-define=NAVER_MAP_CLIENT_ID={map_client_id}",
        *sys.argv[1:],
    ])


if __name__ == "__main__":
    main()
