"""Где лежат ответы: ветка evidence на настоящем git и порядок, в котором сбор её читает и пополняет."""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import alter, answering, fake_agent
from test_traps import judges  # noqa: F401  # фикстура: собранная проба и включённые ловушки

import run
import storage

LEDGER = "ledger.txt"
FIRST = f"{'0' * 64} us/561/products\n"


# ---------- ветка на настоящем git ----------

def git(folder, *args):
    return subprocess.run(["git", *args], cwd=folder, check=True, capture_output=True).stdout.decode("utf8").strip()


@pytest.fixture
def github(tmp_path, monkeypatch):
    """GitHub с двумя ветками: в main правила, в evidence один ответ."""
    for who in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{who}_NAME", "t")
        monkeypatch.setenv(f"GIT_{who}_EMAIL", "t@example.com")
    server, seed = tmp_path / "github", tmp_path / "seed"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(server))
    git(tmp_path, "clone", "-q", str(server), str(seed))
    for branch, name, text in (("main", ".gitignore", "evidence/\n"), ("evidence", LEDGER, FIRST)):
        git(seed, "checkout", "-q", "--orphan", branch)
        git(seed, "rm", "-rfq", "--ignore-unmatch", ".")
        (seed / name).write_text(text, "utf8", newline="\n")
        git(seed, "add", ".")
        git(seed, "commit", "-q", "-m", branch)
        git(seed, "push", "-q", "origin", branch)
    return server


@pytest.fixture
def copy(github, tmp_path):
    def make(name="work"):
        git(tmp_path, "clone", "-q", str(github), name)
        branch = storage.Branch(tmp_path / name)
        branch.receive()
        return branch
    return make


def add(branch, name):
    (branch.folder / name).write_text(name, "utf8")


def on_github(github):
    return set(git(github, "ls-tree", "--name-only", "evidence").splitlines())


def unsent(branch):
    return git(branch.root, "for-each-ref", "refs/unsent")


def last_title(github):
    return git(github, "log", "-1", "--format=%s", "evidence")


def commits(github):
    return int(git(github, "rev-list", "--count", "evidence"))


def test_branch_opens_in_a_fresh_copy(copy):
    branch = copy()
    assert (branch.folder / LEDGER).read_text("utf8") == FIRST
    assert git(branch.root, "status", "--porcelain") == ""  # внешняя копия вложенной не видит


def test_branch_opens_again_after_its_folder_was_deleted(copy):
    branch = copy()
    git(branch.root, "worktree", "remove", "evidence")
    branch.receive()
    shutil.rmtree(branch.folder)
    branch.receive()
    assert (branch.folder / LEDGER).exists()


def test_branch_gets_one_commit_per_run(copy, github):
    branch, before = copy(), commits(github)
    add(branch, "a.json")
    add(branch, "b.json")
    branch.send()
    branch.send()  # второй раз отправлять нечего
    assert on_github(github) == {LEDGER, "a.json", "b.json"} and commits(github) == before + 1
    assert git(github, "rev-parse", "main") in git(github, "log", "-1", "--format=%B", "evidence")


def test_branch_moves_to_newer_answers(copy):
    first, second = copy("first"), copy("second")
    add(first, "a.json")
    first.send()
    second.receive()
    assert (second.folder / "a.json").exists()


def test_branch_race_stops_the_second(copy, github):
    first, second = copy("first"), copy("second")
    add(first, "a.json")
    add(second, "b.json")
    first.send()
    for _ in range(2):  # и при повторном запуске: сами здешние ответы программа не выбросит и не сольёт
        for step in (second.send, second.receive):
            with pytest.raises(run.Stop, match="другого сбора.*git worktree remove --force evidence") as stopped:
                step()
    assert on_github(github) == {LEDGER, "a.json"} and (second.folder / "b.json").exists()
    assert f"update-ref -d {unsent(second).split()[-1]}" in str(stopped.value)  # иначе от ответов не отказаться


def test_branch_keeps_a_leftover_when_newer_answers_arrive(copy):
    first, second = copy("first"), copy("second")
    add(first, "a.json")
    first.send()
    add(second, "b.json")
    with pytest.raises(run.Stop, match="другого сбора"):
        second.receive()
    assert (second.folder / "b.json").exists()


@pytest.mark.parametrize("why", ["gone", "slow"])
def test_branch_refused_push_keeps_answers(copy, github, monkeypatch, why):
    branch = copy()
    add(branch, "a.json")
    real, gone = storage.git, github.with_name("gone")

    def slow(folder, *args, **options):
        if args[0] == "push":
            raise subprocess.TimeoutExpired("git push", 1)
        return real(folder, *args, **options)
    with monkeypatch.context() as patch:
        if why == "gone":
            github.rename(gone)
        else:
            patch.setattr(storage, "git", slow)
        with pytest.raises(run.Stop) as stopped:
            branch.send()
    assert str(branch.folder) in str(stopped.value) and (branch.folder / "a.json").exists()
    if why == "gone":
        gone.rename(github)
    branch.receive()
    branch.send("Остаток")  # готовый коммит уходит как есть: в нём номер main, при котором собирали
    assert "a.json" in on_github(github) and unsent(branch) == "" and commits(github) == 2
    assert last_title(github).startswith("Ответы по main")
    add(branch, "b.json")
    branch.send("Остаток")
    assert last_title(github).startswith("Остаток по main")


def test_branch_unavailable(copy, github):
    branch = copy()
    github.rename(github.with_name("gone"))
    with pytest.raises(run.Stop, match="не удалось получить собранные ответы"):
        branch.receive()


def test_branch_leaves_a_plain_folder(copy):
    branch = copy()
    git(branch.root, "worktree", "remove", "evidence")
    branch.folder.mkdir()
    add(branch, "mine.txt")
    head = git(branch.root, "rev-parse", "HEAD")
    for step in (branch.receive, branch.send):  # отправка записала бы коммит во внешнюю копию
        with pytest.raises(run.Stop):
            step()
    assert (branch.folder / "mine.txt").exists() and git(branch.root, "rev-parse", "HEAD") == head


def test_branch_push_passes_the_pre_commit_hook(copy, github):
    """Хук pre-commit общий для всех рабочих копий, а настроек для него в ветке evidence нет."""
    branch = copy()
    hook = branch.root / ".git/hooks/pre-push"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text('#!/bin/sh\ntest "$PRE_COMMIT_ALLOW_NO_CONFIG" = 1\n', "utf8", newline="\n")
    hook.chmod(0o755)
    add(branch, "a.json")
    branch.send()
    assert "a.json" in on_github(github)


def test_branch_never_sends_a_wipe(copy, github):
    """Переход на ветку, где evidence/ ещё лежит в git, и обратно стирает файлы вложенной копии."""
    branch = copy()
    (branch.folder / LEDGER).unlink()
    for step in (branch.receive, branch.send):
        with pytest.raises(run.Stop, match="пропали.*git -C evidence restore ."):
            step()
    assert on_github(github) == {LEDGER} and commits(github) == 1
    git(branch.root, "-C", "evidence", "restore", ".")
    with (branch.folder / LEDGER).open("a", encoding="utf8", newline="\n") as ledger:
        ledger.write(FIRST)
    branch.send()  # дополнить журнал можно
    assert commits(github) == 2


def test_branch_finds_answers_of_a_deleted_copy(copy, github, tmp_path):
    main = copy()
    git(main.root, "worktree", "add", "-q", "--detach", str(tmp_path / "side"))
    side = storage.Branch(tmp_path / "side")
    side.receive()
    add(side, "a.json")
    github.rename(github.with_name("gone"))
    with pytest.raises(run.Stop):
        side.send()
    github.with_name("gone").rename(github)
    git(main.root, "worktree", "remove", "--force", str(side.root))
    git(main.root, "worktree", "prune")
    with pytest.raises(run.Stop, match="не отправлены") as stopped:
        main.receive()
    ref = unsent(main).split()[-1]
    assert f"checkout --detach {ref}" in str(stopped.value) and f"update-ref -d {ref}" in str(stopped.value)
    git(main.root, "-C", "evidence", "checkout", "-q", "--detach", ref)
    main.receive()
    main.send()
    assert "a.json" in on_github(github) and unsent(main) == ""


# ---------- один сбор в папке ----------

HOLD = """
import sys, time
from pathlib import Path
import storage
with storage.only_one(Path(sys.argv[1])):
    print("держу", flush=True)
    time.sleep(60)
"""


@pytest.fixture
def other_run(project):
    """Другой процесс, который собирает в этой же папке."""
    process = subprocess.Popen([sys.executable, "-c", HOLD, str(project / "evidence.lock")], stdout=subprocess.PIPE,
                               cwd=Path(storage.__file__).parent)
    process.stdout.readline()  # блокировка взята
    yield process
    process.kill()
    process.communicate()


@pytest.mark.parametrize("work", [run.collect, run.traps])
def test_second_run_in_the_folder_stops(quiet, other_run, work):
    before = len(sent())
    with pytest.raises(run.Stop, match="уже идёт другой сбор"):
        work()
    assert len(sent()) == before


def test_killed_run_does_not_block(counted, other_run, monkeypatch):
    answering(monkeypatch)
    with pytest.raises(run.Stop, match="уже идёт другой сбор"):
        run.collect(1)
    other_run.kill()
    other_run.wait()
    run.collect(1)
    assert len(run.cells()) == 1


# ---------- порядок сбора ----------

@pytest.fixture
def quiet(counted, monkeypatch):
    """Агент, которого запускать нельзя."""
    answering(monkeypatch)
    run.collect(1)
    monkeypatch.setattr(run, "agent", lambda *a: pytest.fail("агент запущен"))
    return counted


def sent():
    return run.store().sent


def test_collection_is_sent_once(counted, monkeypatch):
    answering(monkeypatch)
    run.collect(2)
    assert len(sent()) == 1 and len(run.cells()) == 2
    assert {f"us/{code}/{question}.json" for _, code, question in run.cells()} < set(sent()[-1])


def test_traps_are_sent(judges):  # noqa: F811
    before = len(sent())
    run.traps()
    assert len(sent()) == before + 1 and "us/traps.json" in sent()[-1]


def test_nothing_collected_sends_nothing(quiet):
    before, received = len(sent()), run.store().received
    run.collect(0)
    assert run.store().received > received and len(sent()) == before


@pytest.mark.parametrize("work", ["collect", "traps", "table", "reasons", "control", "load"])
def test_no_collection_without_the_branch(quiet, capsys, work):
    run.store().closed = True
    assert run.main([work]) == 1 and "ветка закрыта" in capsys.readouterr().err
    assert "ветка закрыта" in run.status()


@pytest.mark.parametrize("work", [run.collect, run.traps])
def test_edited_answer_stops_collection(quiet, work):
    before, path = len(sent()), next((quiet / "evidence").glob("*/*/*.json"))
    alter(path, '"answer": "yes"', '"answer": "no"')
    with pytest.raises(run.Stop, match=f"{path.stem} записан не программой"):
        work()
    assert len(sent()) == before


def leftover(monkeypatch):
    """Прошлый запуск записал ответ, но не отправил."""
    answering(monkeypatch)
    run.store().refused = True
    with pytest.raises(run.Stop, match="не принято"):
        run.collect(1)


def test_leftover_is_sent_first(counted, monkeypatch):
    leftover(monkeypatch)
    run.store().refused = False
    seen, agent = [], fake_agent()
    monkeypatch.setattr(run, "agent", lambda *a: seen.append(len(sent())) or agent(*a))
    run.collect(1)
    assert seen[0] == 1 and len(sent()) == 2
    assert run.store().titles == ["Остаток прошлого запуска", "Ответы"]


def test_unsent_leftover_stops_collection(counted, monkeypatch):
    leftover(monkeypatch)
    monkeypatch.setattr(run, "agent", lambda *a: pytest.fail("агент запущен"))
    for work in (run.collect, run.traps):
        with pytest.raises(run.Stop, match="не принято"):
            work()
    assert len(run.cells()) == 1


@pytest.mark.parametrize("failure", [KeyboardInterrupt, run.Stop])
@pytest.mark.parametrize("refused", [False, True])
def test_interrupted_collection_is_sent(counted, monkeypatch, capsys, failure, refused):
    answering(monkeypatch)
    real = run.collect_one

    def second_fails(*args):
        if run.cells():
            run.store().refused = refused
            raise failure("прервано")
        return real(*args)
    monkeypatch.setattr(run, "collect_one", second_fails)
    with pytest.raises(failure, match="прервано"):
        run.collect(2)
    assert len(sent()) == (0 if refused else 1) and run.check() == []
    assert ("не принято" in capsys.readouterr().err) == refused


def test_failed_sending_keeps_answers(counted, monkeypatch, capsys):
    answering(monkeypatch)
    real = run.collect_one
    monkeypatch.setattr(run, "collect_one", lambda *a: setattr(run.store(), "refused", True) or real(*a))
    assert run.main(["collect"]) == 1 and "не принято" in capsys.readouterr().err
    assert len(run.cells()) == 1 and run.check() == []  # таблица пересчитана вместе с этим ответом


def test_check_reads_the_branch(github, counted, copy, monkeypatch):
    """Свежая копия проекта: подделанный ответ приходит из ветки."""
    seed = copy("forger")
    (seed.folder / "us/611").mkdir(parents=True)
    (seed.folder / "us/611/products.json").write_text('{"country": "us", "code": "611", "question": "products"}', "utf8")
    seed.send()
    git(counted, "init", "-q")
    git(counted, "remote", "add", "origin", str(github))
    monkeypatch.setattr(run, "store", lambda: storage.Branch(counted))
    assert run.check() == ["ответ us/561/products удалён", "ответ us/611/products записан не программой"]


def test_check_always_calculates(quiet, monkeypatch):
    """Таблица в git не лежит: сравнивать на GitHub не с чем, но посчитать её по настоящим ответам нужно."""
    shutil.rmtree(quiet / "results", ignore_errors=True)
    assert run.check() == []

    def broken(agreed):
        raise run.Stop("не считается")
    monkeypatch.setattr(run, "table_files", broken)
    assert any("не считается" in problem for problem in run.check())


def test_check_without_the_branch_fails(quiet, capsys):
    run.store().closed = True
    assert run.main(["check"]) == 1 and "ветка закрыта" in capsys.readouterr().out
