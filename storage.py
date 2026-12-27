"""Файлы программы и ветка evidence: как собранные ответы попадают на GitHub и обратно."""
import contextlib
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
from typing import Protocol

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


def git(folder, *args, seconds=20, **env):
    return subprocess.run(["git", *args], cwd=folder, capture_output=True, timeout=seconds,
                          env={**os.environ, "GIT_TERMINAL_PROMPT": "0", **env})


def git_failed(what, done):
    return Stop(f"{what}: {done.stderr.decode('utf8', 'replace').strip()[:200]}")


@contextlib.contextmanager
def afterwards(action, failed):
    """Сделать дело и после успеха, и при сбое, и при Ctrl+C: ответы оплачены."""
    try:
        yield
    except BaseException:
        try:
            action()
        except Exception as error:  # причина остановки важнее: её и увидит человек
            print(failed.format(error), file=sys.stderr)
        raise
    action()


@contextlib.contextmanager
def only_one(path):
    """Один сбор в папке. Блокировку держит система: процесс погиб — она снята."""
    lock = sqlite3.connect(path, timeout=0, isolation_level=None)
    try:
        try:
            lock.execute("BEGIN EXCLUSIVE")
        except sqlite3.OperationalError as error:
            raise Stop(f"в этой папке уже идёт другой сбор ({path.name}: {error})") from None
        yield
    finally:
        lock.close()


class Storage(Protocol):
    """Где хранятся собранные ответы. Не вышло — Stop: сбор не должен идти поверх неизвестного или терять оплаченное."""

    def receive(self) -> None:
        """Положить в папку evidence/ ответы, которые уже собраны."""

    def send(self, title: str = "Ответы") -> None:
        """Сохранить новые ответы из папки evidence/. Новых нет — ничего не делать."""


class Branch:
    """Ветка evidence на GitHub. Папка evidence/ — её рабочая копия внутри этой."""
    HERE = "refs/remotes/origin/evidence"
    UNSENT = "refs/unsent"  # ссылки общие для всех рабочих копий: ответы переживут удаление папки
    GROWING = ("ledger.txt", "failures.jsonl")  # программа их только дополняет

    def __init__(self, root):
        self.root, self.folder = root, root / "evidence"

    def receive(self):
        what = "не удалось получить собранные ответы из ветки evidence"
        self.ask(what, self.root, "fetch", "--quiet", "origin", f"+refs/heads/evidence:{self.HERE}")
        if self.opened():
            self.intact()
            self.move(what)
        elif self.folder.exists() and any(self.folder.iterdir()):
            raise Stop(f"{self.folder} — обычная папка, а не ветка evidence. Перенеси её в другое место и повтори")
        else:  # --force: запись о прежней копии остаётся, если папку удалили вместе с внешней
            self.ask(what, self.root, "worktree", "add", "--quiet", "--force", "--detach", str(self.folder), self.HERE)
        lost = self.unsent("--no-merged=HEAD", f"--no-merged={self.HERE}")
        if lost:
            raise Stop(f"ответы другой рабочей копии не отправлены: {lost[0]}. Копия цела — повтори сбор в ней. Удалена — верни их: "
                       f"git -C evidence checkout --detach {lost[0]}. Отказаться от них: git update-ref -d {lost[0]}")

    def move(self, what):
        ours, theirs, common = (self.ask(what, self.folder, *args) for args in (
            ("rev-parse", "HEAD"), ("rev-parse", self.HERE), ("merge-base", "HEAD", self.HERE)))
        if common == theirs:
            return
        if common != ours or self.changed():
            raise self.outrun()
        self.ask(what, self.folder, "checkout", "--quiet", "--detach", self.HERE)

    def send(self, title="Ответы"):
        what = f"ответы не отправлены в ветку evidence, они лежат в {self.folder}"
        if not self.opened():  # иначе git записал бы коммит во внешнюю копию
            raise Stop(f"{what}: это уже не рабочая копия ветки")
        self.intact()
        if self.changed():
            rules = self.ask(what, self.root, "rev-parse", "refs/remotes/origin/main")
            self.ask(what, self.folder, "add", "--all")
            self.ask(what, self.folder, "commit", "--quiet", "-m", f"{title} по main {rules}", PRE_COMMIT_ALLOW_NO_CONFIG="1")
        if self.ask(what, self.folder, "rev-list", "--count", f"{self.HERE}..HEAD") == "0":
            return
        self.ask(what, self.folder, "update-ref", f"{self.UNSENT}/{self.ask(what, self.folder, 'rev-parse', 'HEAD')}", "HEAD")
        # в ветке нет настроек pre-commit, без разрешения его хук отказал бы в отправке; LC_ALL — ответ git без перевода
        done = self.reply(what, self.folder, "push", "--porcelain", "origin", "HEAD:refs/heads/evidence", seconds=120,
                          PRE_COMMIT_ALLOW_NO_CONFIG="1", LC_ALL="C")
        if b"[rejected]" in done.stdout:
            raise self.outrun()
        if done.returncode:
            raise git_failed(what, done)
        for ref in self.unsent("--merged=HEAD"):
            self.ask("ответы отправлены, но пометка о неотправленных не снята", self.folder, "update-ref", "-d", ref)

    def opened(self):
        """В обычной папке git молча работал бы с внешней копией, а путь от её корня был бы не пуст."""
        return self.folder.is_dir() and not self.ask("не удалось открыть evidence", self.folder, "rev-parse", "--show-prefix")

    def intact(self):
        """Файлы стёрли — не отправлять же их удаление в ветку."""
        what = "не удалось сверить журнал ответов"
        for name in self.GROWING:
            if not self.ask(what, self.folder, "ls-tree", "HEAD", name):
                continue
            path, before = self.folder / name, self.ask(what, self.folder, "show", f"HEAD:{name}")
            if not path.exists() or not path.read_text("utf8").startswith(before):
                raise Stop(f"в {self.folder} пропали записанные ответы: {name} короче, чем был. Вернуть их: git -C evidence restore .")

    def unsent(self, *which):
        return self.ask("не удалось узнать, что не отправлено", self.folder, "for-each-ref", "--format=%(refname)", *which,
                        self.UNSENT).splitlines()

    def changed(self):
        return bool(self.ask("не удалось узнать, что изменилось в evidence", self.folder, "status", "--porcelain"))

    def outrun(self):
        commands = ["git worktree remove --force evidence",
                    *(f"git update-ref -d {ref}" for ref in self.unsent("--merged=HEAD", f"--no-merged={self.HERE}"))]
        return Stop(f"в ветке evidence уже новые ответы другого сбора. Здешние не отправлены и лежат в {self.folder}. "
                    f"Отказаться от них: {', '.join(commands)}, потом повторить команду")

    @staticmethod
    def reply(what, folder, *args, **options):
        try:
            return git(folder, *args, **options)
        except subprocess.TimeoutExpired:
            raise Stop(f"{what}: GitHub не ответил") from None

    def ask(self, what, folder, *args, **options):
        done = self.reply(what, folder, *args, **options)
        if done.returncode:
            raise git_failed(what, done)
        return done.stdout.decode("utf8").strip()
