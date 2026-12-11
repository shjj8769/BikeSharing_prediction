# 작성일 2026 - 12 - 10
# 작성자 - Codex
"""2717 운영 파일을 원자적으로 저장합니다."""
import json
import os
import tempfile
from pathlib import Path

DATA = Path(__file__).resolve().parents[3] / 'Data' / '2717'
LIVE = DATA / 'live'


def atomic_text(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=path.parent, suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            stream.write(text)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def save_json(path, value):
    atomic_text(path, json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False))


def save_csv(path, frame):
    atomic_text(path, '\ufeff' + frame.to_csv(index=False))
