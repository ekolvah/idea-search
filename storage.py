"""Файлы программы и git."""
import hashlib
import json
import os
import subprocess

from loaders import Stop


def sha(data):
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def read_json(path, default=None):
    return json.loads(path.read_text("utf8")) if path.exists() else default


def write(path, text):
    """Через временный файл: прерванная запись не оставит половину ответа."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    part.write_bytes(text.encode("utf8"))
    part.replace(path)


def write_json(path, value):
    write(path, json.dumps(value, ensure_ascii=False, indent=1) + "\n")


def git(folder, *args):
    return subprocess.run(["git", *args], cwd=folder, capture_output=True, timeout=20,
                          env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})


def git_failed(what, done):
    return Stop(f"{what}: {done.stderr.decode('utf8', 'replace').strip()[:200]}")
