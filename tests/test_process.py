"""Подстроенные нарушения на выдуманных данных. Каждый тест — обход, который система обязана заметить."""
import email.message
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import zipfile
from pathlib import Path

import openpyxl
import pytest

HOME = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(HOME), str(HOME / "hooks")]
import decide  # noqa: E402
import guard  # noqa: E402
import run  # noqa: E402

HEAD = "ST,NAICS,LFO,RCPTOT_SIZE,ESTAB_F,ESTAB,RCPTOT_N_F,RCPTOT_F,RCPTOT"


def solo_zip(path, totals, hidden=()):
    lines = [HEAD, "00,00,-,001,,999999,,,1"]
    for code, count in totals.items():
        lines += [f"00,{code},-,001,,{count},,,1", f"00,{code},S,001,,{count},,,1",
                  f"00,{code},-,122,{'S' if code in hidden else ''},{0 if code in hidden else count // 2},,,1"]
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("nonemp.txt", "\n".join(lines) + "\n")


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "ROOT", tmp_path)
    shutil.copytree(HOME / "rules", tmp_path / "rules")
    for name in ("decide.py", "run.py"):
        shutil.copy(HOME / name, tmp_path)
    monkeypatch.setattr(run, "refresh", lambda: None)
    monkeypatch.setattr(run, "in_main", lambda name: (tmp_path / "main" / name).read_bytes()
                        if (tmp_path / "main" / name).exists() else None)
    raw = tmp_path / "data/raw"
    raw.mkdir(parents=True)
    book = openpyxl.Workbook()
    for line in [(None, "Code", "Title"), (None, 561, "ServicesT"), (None, 5617, "Building servicesT"),
                 (None, 56172, "Cleaning"), (None, 56173, "Lawn"), (None, 611, "Teaching"), (None, 111, "Farms"),
                 (None, 238, "Building trades"), (None, 711, "Arts")]:
        book.active.append(line)
    book.save(raw / "naics.xlsx")
    now = {"561": 1, "5617": 1, "56172": 100000, "56173": 80000, "611": 30000, "238": 90000, "711": 60000}
    solo_zip(raw / "solo_now.zip", now, hidden={"711"})
    solo_zip(raw / "solo_before.zip", {**now, "238": 200000})
    firms = {"56172": 1000, "56173": 500, "611": 100, "238": 5000}
    (raw / "employers.txt").write_text("STATE,NAICS,ENTRSIZE,FIRM,ENTRSIZEDSCR\n" + "".join(
        f'00,{c},33,{n},05: <20\n00,{c},37,{n + 9},08: <500\n' for c, n in firms.items()), "latin-1")
    return tmp_path


def merge(project):
    """Человек нажал Merge: правила и программа из папки попали в main."""
    shutil.copytree(project / "rules", project / "main/rules", dirs_exist_ok=True)
    for name in ("decide.py", "run.py"):
        shutil.copy(project / name, project / "main")


@pytest.fixture
def counted(project):
    merge(project)
    run.load()
    run.stage2()
    assert run.check() == []
    return project


def trace(searches=(True,), opened=()):
    return {"models": ["model-1"], "cost_usd": 0.5,
            "searches": [{"query": "software price", "ok": ok} for ok in searches],
            "opened": [{"url": "https://example.com/a", "code": code} for code in opened]}


QUOTE = "this product costs $10 every month"


def fake_agent(answer="yes", verdict="yes", names=("Alpha",), **seen):
    """Сборщик, у которого answer="unknown", ничего не нашёл: и карточка у него пустая."""
    def agent(prompt, tools, schema, model):
        if not tools:
            return {"answer": verdict, "quote": QUOTE}, trace(searches=())
        if "products" not in schema["properties"]:
            return {"answer": answer, "urls": ["https://example.com/a"]}, trace(**seen)
        facts = [f["id"] for f in run.rules("3")["products"]["facts"]]
        found = [] if answer == "unknown" else names
        return {"products": [{"name": n, **{f: ["https://example.com/a"] for f in facts}} for n in found]}, trace(**seen)
    return agent


@pytest.fixture
def questions_first(monkeypatch):
    """Первым в очереди вопрос, а не карточка: эти проверки — об одном ответе."""
    monkeypatch.setattr(run, "tasks", lambda agreed: [*agreed["questions"], agreed["products"]])


def shortlisted():
    return [r["code"] for r in sum(run.chosen(), [])]


@pytest.fixture
def answered(counted, monkeypatch):
    monkeypatch.setattr(run, "agent", fake_agent())
    monkeypatch.setattr(run, "page_text", lambda url: f"Well, {QUOTE}. Bye. Alpha")
    run.collect(1)
    return counted


def alter(path, old, new):
    text = path.read_text("utf8")
    assert old in text
    path.write_text(text.replace(old, new, 1), "utf8", newline="\n")


# ---------- правила ----------

def test_rules_not_in_main_no_download(project, monkeypatch):
    monkeypatch.setattr(run.urllib.request, "urlopen", lambda *a, **k: pytest.fail("пошёл в сеть без согласия"))
    with pytest.raises(run.Stop, match="не как в main"):
        run.load()


@pytest.mark.parametrize("name, old, new", [("rules/stage2.yaml", "20000", "500"),
                                            ("rules/stage3.yaml", "already pay for on a recurring", "already pay for on any"),
                                            ("decide.py", "def stage2", "def  stage2"),
                                            ("run.py", "at most {limit} searches", "at most 50 searches")])
def test_change_before_merge_stops_work(counted, monkeypatch, name, old, new):
    monkeypatch.setattr(run, "agent", lambda *a: pytest.fail("агент запущен без согласия"))
    alter(counted / name, old, new)
    for work in (run.load, run.stage2, run.collect, run.stage3, run.control):
        with pytest.raises(run.Stop, match=name):
            work()
    assert name in run.status()
    assert run.check() == []  # само предложение — не нарушение, иначе PR нельзя было бы открыть


def test_results_are_checked_by_rules_from_main(counted):
    alter(counted / "rules/stage2.yaml", "20000", "500")
    alter(counted / "results/stage2.csv", "no", "yes")
    assert any("stage2.csv не совпадает" in p for p in run.check())


def test_merged_threshold_makes_result_stale(counted):
    alter(counted / "rules/stage2.yaml", "20000", "500")
    merge(counted)
    assert any("stage2.csv не совпадает" in p for p in run.check())
    run.stage2()
    assert run.check() == []


def test_only_main_on_github_counts(tmp_path, monkeypatch):
    """Настоящий git: ни коммит в ветке, ни подмена origin/main на этом компьютере правил не вводят."""
    def git(*args, cwd=tmp_path / "work"):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=cwd, check=True,
                       capture_output=True)
    git("init", "-q", "--bare", "-b", "main", "github", cwd=tmp_path)
    git("clone", "-q", "github", "work", cwd=tmp_path)
    work = tmp_path / "work"
    shutil.copytree(HOME / "rules", work / "rules")
    for name in ("decide.py", "run.py"):
        shutil.copy(HOME / name, work)
    monkeypatch.setattr(run, "ROOT", work)
    git("checkout", "-q", "-b", "main")
    git("add", ".")
    git("commit", "-q", "-m", "правила")
    git("push", "-q", "origin", "main")
    run.ready()
    git("checkout", "-q", "-b", "proposal")
    alter(work / "rules/stage2.yaml", "20000", "500")
    git("commit", "-q", "-a", "-m", "другой порог")
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    with pytest.raises(run.Stop, match="rules/stage2.yaml не как в main"):
        run.ready()
    git("push", "-q", "origin", "proposal:main")
    run.ready()
    (tmp_path / "github").rename(tmp_path / "gone")
    with pytest.raises(run.Stop, match="не удалось узнать"):
        run.ready()


# ---------- полный список и отсев ----------

def test_universe_is_every_most_detailed_row(counted):
    assert [r["code"] for r in run.universe()] == ["238", "56172", "56173", "611", "711"]
    assert "111,Farms" in (counted / "data/not_covered.csv").read_text("utf8")


def test_only_proven_no_drops(counted):
    results = {r["code"]: r["result"] for r in run.recompute_stage2()}
    assert results == {"238": "no", "56172": "yes", "56173": "yes", "611": "no", "711": "unknown"}


def test_missing_row(counted):
    path = counted / "data/universe.csv"
    path.write_text("\n".join(l for l in path.read_text("utf8").split("\n") if not l.startswith("238,")), "utf8",
                    newline="\n")
    assert any("universe.csv" in p for p in run.check())


def test_raw_file_changed(counted):
    with (counted / "data/raw/employers.txt").open("a") as out:
        out.write("00,711,33,90000,05: <20\n")
    assert any("employers.txt изменён" in p for p in run.check())


def test_result_edited_by_hand(counted):
    alter(counted / "results/stage2.csv", "no", "yes")
    assert any("stage2.csv не совпадает" in p for p in run.check())


# ---------- ответы агентов ----------

def test_no_without_quote_is_unknown():
    assert decide.cell({"answer": "no"}, False, None) == "unknown"


def test_invented_quote(counted, questions_first, monkeypatch):
    monkeypatch.setattr(run, "agent", fake_agent("no", "no"))
    monkeypatch.setattr(run, "page_text", lambda url: "a page about something else entirely, nothing to see")
    run.collect(1)
    cell, = run.cells().values()
    assert (cell["answer"], cell["pages"][0]["problem"]) == ("unknown", "цитаты на странице нет")


def test_page_that_does_not_open_is_unknown(counted, questions_first, monkeypatch):
    def closed(url):
        raise OSError("403")
    monkeypatch.setattr(run, "agent", fake_agent("no", "no"))
    monkeypatch.setattr(run, "page_text", closed)
    run.collect(1)
    assert [c["answer"] for c in run.cells().values()] == ["unknown"]


def test_verifier_does_not_see_collected_answer(counted, questions_first, monkeypatch):
    seen = []
    inner = fake_agent("no", "yes")
    monkeypatch.setattr(run, "agent", lambda *a: seen.append(a) or inner(*a))
    monkeypatch.setattr(run, "page_text", lambda url: QUOTE + " Alpha")
    run.collect(1)
    (_, tools, _, _), (prompt, no_tools, _, _) = seen
    assert tools and not no_tools
    assert "collector" not in prompt and "example.com" not in prompt


def test_disagreement_is_disputed_and_does_not_drop(counted, questions_first, monkeypatch):
    monkeypatch.setattr(run, "agent", fake_agent("yes", "no"))
    monkeypatch.setattr(run, "page_text", lambda url: QUOTE + " Alpha")
    run.collect(1)
    assert [c["answer"] for c in run.cells().values()] == ["disputed"]


def test_answer_edited_by_hand(answered):
    path = next((answered / "evidence").glob("*/*.json"))
    alter(path, '"answer": "yes"', '"answer": "no"')
    assert any("записан не программой" in p for p in run.check())


def test_unwelcome_answer_deleted_to_ask_again(answered):
    next((answered / "evidence").glob("*/*.json")).unlink()
    assert any("удалён" in p for p in run.check())


def test_gaps_keep_stage_open(answered):
    with pytest.raises(ValueError, match="пустых клеток"):
        run.stage3()


def test_changed_question_makes_answers_stale(answered):
    assert len(run.current_answers(run.rules("3"))) == 1
    alter(answered / "rules/stage3.yaml", "already pay for on a recurring", "already pay for on any")
    merge(answered)
    assert run.current_answers(run.rules("3")) == {}


@pytest.mark.parametrize("old, new", [("value: claude-sonnet-5-6", "value: opus"), ("searches: 20", "searches: 9"),
                                      ("sourceforge.net/software", "example.com")])
def test_changed_model_or_limit_makes_answers_stale(answered, old, new):
    alter(answered / "rules/stage3.yaml", old, new)
    merge(answered)
    assert run.current_answers(run.rules("3")) == {}


@pytest.mark.parametrize("name", ["COLLECT", "LIST", "VERIFY", "METHOD", "PAGE_CHARS", "MENU_CHARS", "PAGE_BYTES",
                                  "SHORT_PAGE", "QUOTE_WORDS", "ANSWER", "VERDICT"])
def test_changed_instructions_make_answers_stale(answered, monkeypatch, name):
    old = getattr(run, name)
    monkeypatch.setattr(run, name, {**old, "title": "new"} if isinstance(old, dict) else old * 2)
    assert run.current_answers(run.rules("3")) == {}


def test_changed_industry_name_makes_answers_stale(answered):
    alter(answered / "data/universe.csv", "Arts", "Arts and crafts")
    assert run.current_answers(run.rules("3")) == {}


@pytest.mark.parametrize("old, new", [
    ("Question: ", "Q: "), (">= QUOTE_WORDS", "> QUOTE_WORDS"), ("(script|style", "(style"),
    ('get("structured_output")', 'get("structured_output", {})'),
    ("page[:PAGE_CHARS]", "page"), ("urlopen(request, timeout=30)", "urlopen(request, timeout=31)")])
def test_changed_step_changes_method(tmp_path, old, new):
    """Способ чтения и сверки входит в метку сам: число вручную увеличивать не надо."""
    shutil.copy(HOME / "run.py", tmp_path / "changed.py")
    alter(tmp_path / "changed.py", old, new)
    spec = importlib.util.spec_from_file_location("changed", tmp_path / "changed.py")
    changed = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(changed)
    assert changed.METHOD != run.METHOD


def test_new_instructions_in_pr_are_not_a_violation(answered, monkeypatch):
    run.collect(100)
    run.stage3()
    alter(answered / "run.py", "at most {limit} searches", "at most {limit} web searches")
    monkeypatch.setattr(run, "COLLECT", "другие указания")
    assert run.check() == []


def test_checked_program_is_the_running_one(monkeypatch, tmp_path):
    monkeypatch.setenv("IDEA_ROOT", str(tmp_path))
    spec = importlib.util.spec_from_file_location("again", HOME / "run.py")
    again = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(again)
    assert again.ROOT == HOME


def test_full_run_is_recomputed(answered):
    run.collect(100)
    run.stage3()
    assert run.check() == []
    alter(answered / "results/stage3.csv", "vendor_needs_approval", "nothing")
    assert run.check()


def test_home_network_address_is_refused():
    with pytest.raises(ValueError):
        run.page_text("http://127.0.0.1/")


# ---------- след: почему такой ответ ----------

def only_cell(count=1):
    run.collect(count)
    cell, = run.cells().values()
    return cell


def test_trace_is_saved(counted, questions_first, monkeypatch):
    monkeypatch.setattr(run, "agent", fake_agent(opened=[200]))
    monkeypatch.setattr(run, "page_text", lambda url: QUOTE + " Alpha")
    cell = only_cell()
    assert cell["trace"] == trace(opened=[200])
    assert (cell["pages"][0]["models"], cell["pages"][0]["cost_usd"]) == (["model-1"], 0.5)
    assert run.reason(cell) == "доказано"


def test_too_many_searches_are_visible(counted, questions_first, monkeypatch, capsys):
    monkeypatch.setattr(run, "agent", fake_agent("unknown", searches=[True] * 6))
    assert only_cell()["over_limit"]
    run.reasons()
    assert "поисков больше предела в клетках: 1" in capsys.readouterr().out


@pytest.mark.parametrize("seen, why", [
    ({"opened": [200]}, "искали, не нашли"),
    ({"opened": [200, 403]}, "не нашли, но часть страниц агенту не открылась"),
    ({"opened": [None]}, "не нашли, но часть страниц агенту не открылась"),
    ({"opened": [200, 301]}, "не нашли, но часть страниц агенту не открылась"),
    ({}, "агент искал, но страниц не открывал"),
    ({"searches": [True, False], "opened": [200]}, "не нашли, но часть поисков сорвалась"),
    ({"searches": []}, "агент не искал"),
])
def test_reason_of_unknown(counted, questions_first, monkeypatch, seen, why):
    monkeypatch.setattr(run, "agent", fake_agent("unknown", **seen))
    cell = only_cell()
    assert (cell["answer"], run.reason(cell)) == ("unknown", why)


def test_reasons_counts_only_current_answers(counted, questions_first, monkeypatch, capsys):
    """Точный вывод: спорный ответ не выдан за доказанный, цена с проверяющим и сбоями, устаревшее не посчитано."""
    good = fake_agent("yes", "no")
    monkeypatch.setattr(run, "agent", good)
    monkeypatch.setattr(run, "page_text", lambda url: QUOTE + " Alpha")
    run.collect(2)

    def verifier_fails(prompt, tools, schema, model):
        if tools:
            return good(prompt, tools, schema, model)
        raise run.AgentFailed("завис")
    monkeypatch.setattr(run, "agent", verifier_fails)
    with pytest.raises(run.Stop, match="проверяющий: завис"):
        run.collect(1)
    assert run.failures()[0]["spent"] == [trace()]
    capsys.readouterr()
    run.reasons()
    first, *others = [q["id"] for q in run.rules("3")["questions"]]
    assert capsys.readouterr().out.splitlines() == [
        "карточек: 0, сервисов в них: 0", *(f"products.{f['id']}: 0" for f in run.rules("3")["products"]["facts"]),
        f"{first}: 2", "    2 disputed — ответы разошлись", *(f"{q}: 0" for q in others),
        "цена: $2.00 и ещё $0.50 на сбои; поисков больше предела в клетках: 0; сбоев за всё время: 1"]
    monkeypatch.setattr(run, "METHOD", "другой способ")
    run.reasons()
    assert f"{first}: 0" in capsys.readouterr().out


def test_searches_up_to_the_limit_are_fine(counted, questions_first, monkeypatch):
    monkeypatch.setattr(run, "agent", fake_agent("unknown", searches=[True] * 5))
    assert not only_cell()["over_limit"]


def test_verifier_sees_only_the_start_of_a_long_page(counted, questions_first, monkeypatch):
    prompts, inner = [], fake_agent()
    monkeypatch.setattr(run, "agent", lambda *a: prompts.append(a[0]) or inner(*a))
    monkeypatch.setattr(run, "page_text", lambda url: "a" * run.PAGE_CHARS + "КОНЕЦ")
    run.collect(1)
    assert "КОНЕЦ" not in prompts[1]
    question = run.rules("3")["questions"][0]
    assert all(question[key] in prompt for key in ("ask", "yes", "no") for prompt in prompts)


def test_short_quote_is_not_called_absent(counted, questions_first, monkeypatch):
    found, quoted = {"answer": "yes", "urls": ["https://example.com/a"]}, {"answer": "yes", "quote": "$49 per month"}
    monkeypatch.setattr(run, "agent", lambda prompt, tools, *a: (found if tools else quoted, trace()))
    monkeypatch.setattr(run, "page_text", lambda url: "It costs $49 per month")
    cell = only_cell()
    assert (cell["answer"], run.reason(cell)) == ("unknown", run.SHORT_QUOTE)


def test_barrier_outweighs_silent_page():
    pages = [{"problem": run.SILENT}, {"problem": run.CLOSED}]
    cell = {"quote_found": False, "collected": {"answer": "yes"}, "pages": pages}
    assert run.reason(cell) == run.CLOSED
    assert run.reason({**cell, "pages": []}) == "ответ без ссылок"


def test_long_page_without_answer_is_marked_as_cut(counted, questions_first, monkeypatch):
    monkeypatch.setattr(run, "agent", fake_agent("yes", "unknown"))
    monkeypatch.setattr(run, "page_text", lambda url: "a" * (run.PAGE_CHARS + 1))
    assert run.reason(only_cell()) == run.CUT


@pytest.mark.parametrize("code, why", [(403, run.CLOSED), (429, run.CLOSED), (404, run.MISSING),
                                       (410, run.MISSING), (500, run.BROKEN)])
def test_site_refusal(monkeypatch, code, why):
    def refuse(request, timeout):
        raise urllib.error.HTTPError(request.full_url, code, "no", email.message.Message(), None)
    monkeypatch.setattr(run.socket, "getaddrinfo", lambda *a: [(0, 0, 0, "", ("93.184.216.34", 0))])
    monkeypatch.setattr(run.urllib.request, "urlopen", refuse)
    page, verdict = run.verify("https://example.com/a", {}, {}, "m")
    assert (page["problem"], page["detail"], verdict) == (why, f"код {code}", None)


@pytest.mark.parametrize("kind, body, why", [
    ("text/html", b"<html><script>render()</script>Please enable JavaScript</html>", run.EMPTY),
    ("application/pdf", b"%PDF-1.7", run.NOT_TEXT),
    ("text/html", b"%PDF-1.7 " + b"x" * 500, run.NOT_TEXT),
    ("text/html", b"x" * (run.PAGE_BYTES + 1), run.TOO_BIG),
    ("text/html", b"x" * (run.SHORT_PAGE - 1), run.EMPTY),
    ("text/html", b"word " * 50 + b"Please complete the CAPTCHA (bot test) below", run.CLOSED),
    ("text/html", b"word " * 50 + b"Verify you are human by completing the action below", run.CLOSED),
], ids=["empty", "pdf", "pdf-as-html", "too-big", "short", "captcha", "human"])
def test_page_without_text(kind, body, why):
    with pytest.raises(run.Unreadable) as error:
        run.readable(kind, body)
    assert error.value.args[0] == why


def test_huge_page_is_not_silently_cut(monkeypatch):
    class Page(io.BytesIO):
        headers = email.message.Message()
    Page.headers["Content-Type"] = "text/html"
    monkeypatch.setattr(run.socket, "getaddrinfo", lambda *a: [(0, 0, 0, "", ("93.184.216.34", 0))])
    monkeypatch.setattr(run.urllib.request, "urlopen", lambda *a, **k: Page(b"word " * (run.PAGE_BYTES // 5 + 1)))
    with pytest.raises(run.Unreadable, match=run.TOO_BIG):
        run.page_text("https://example.com/a")


def test_page_that_only_mentions_captcha_is_read():
    for body in (b"word " * 50 + b"This site is protected by reCAPTCHA", b"word " * 700 + b"solve the captcha"):
        assert run.readable("text/html", body)


def test_normal_page_is_read():
    assert run.readable("text/html", b"<p>" + b"word " * 100 + b"</p>").startswith("word word")


# Так меню хранят GorillaDesk и Squeegee: по нему видно, что сервис не для одной отрасли.
MENU_SCRIPT = (rb'<script>self.__next_f.push([1,"{\"label\":\"Industries\",\"items\":[{\"label\":\"Pest \u0026 wildlife \",'
               rb'\"href\":\"/pest/\"},{\"id\":7,\"label\":\"Pool Service\",\"href\":\"https:\/\/a.com\/pool\"},'
               rb'{\"title\":\"Icon\",\"url\":\"/icon.svg\"},{\"label\":\"No address\"}]}"])</script>')


def test_menu_kept_in_scripts_is_read():
    page, _, menu = run.readable("text/html", b"<p>" + b"word " * 100 + b"</p>" + MENU_SCRIPT * 2).partition(run.MENU)
    assert "Pest" not in page
    assert menu.splitlines() == ["Pest & wildlife (/pest/)", "Pool Service (https://a.com/pool)"]


def test_menu_does_not_fill_an_empty_page():
    with pytest.raises(run.Unreadable, match=run.EMPTY):
        run.readable("text/html", MENU_SCRIPT * 20)


@pytest.mark.parametrize("answer, proved", [("no", True), ("yes", False)])
def test_menu_proves_only_no(monkeypatch, answer, proved):
    """Посетитель видит меню не сразу: оно показывает, что сервис для всех, но «да» должно стоять на самой странице."""
    links, prompts = "Pest control (/pest/)\nPool Service (/pool/)\nPainting (/painting/)", []
    monkeypatch.setattr(run, "page_text", lambda url: "Alpha for lawn care" + run.MENU + links)
    monkeypatch.setattr(run, "agent", lambda prompt, *a: prompts.append(prompt) or (
        {"answer": answer, "quote": links.replace("\n", " ")}, trace()))
    question = run.about(run.rules("3")["products"]["facts"][0], "Alpha")
    page, verdict = run.verify("https://example.com/a", {"code": "1", "title": "Lawn"}, question, "m")
    assert links in prompts[0]
    assert (verdict, page.get("problem")) == ((answer, None) if proved else (None, run.NO_QUOTE))


def test_name_in_the_menu_is_not_a_page_about_the_product(monkeypatch):
    monkeypatch.setattr(run, "page_text", lambda url: "Another product" + run.MENU + "Alpha (/alpha/)")
    page, verdict = run.verify("https://example.com/a", {}, {"product": "Alpha"}, "m")
    assert (page["problem"], verdict) == (run.NOT_NAMED, None)


# ---------- карточка сервисов, порог и порядок ----------

NAMES = ("Alpha", "Beta", "Gamma", "Delta", "Epsilon")


def product(name, site="example.com", **answers):
    facts = {"customers": "yes", "price": "yes", "small_team": "unknown", "complaint": "unknown", **answers}
    return {"name": name, "facts": {f: {"answer": a, "pages": [{"url": f"https://{site}/{f}"}]} for f, a in facts.items()}}


def stage3(products, approval="unknown", threshold=5):
    """Итог по отраслям с такими карточками. Правила настоящие."""
    rows = [{"code": str(i), "title": "t", "capable_firms": i, "threshold": threshold, "named": 0, "unclear": 0}
            for i in range(len(products))]
    answers = {(str(i), "products"): p for i, p in enumerate(products)}
    answers |= {(str(i), q): approval if q == "vendor_needs_approval" else "yes" for i in range(len(products))
                for q in ("vendor_needs_approval", "vendor_handles_health_data")}
    return decide.stage3(rows, answers, run.yaml.safe_load((HOME / "rules/stage3.yaml").read_text("utf8")))


@pytest.mark.parametrize("products, result", [
    ([product(n) for n in NAMES], "yes"),
    ([product(n) for n in NAMES[:4]], "unknown"),  # мало нашли — не «нет»
    ([*(product(n) for n in NAMES[:4]), product("Alpha Pro")], "unknown"),  # тариф — не отдельный сервис
    ([product("Alpha Pro"), *(product(n) for n in NAMES[:4])], "unknown"),
    ([*(product(n) for n in NAMES[:4]), product("Epsilon", price="unknown")], "unknown"),
    ([*(product(n) for n in NAMES[:4]), product("Epsilon", customers="disputed")], "unknown"),
    ([], "unknown"),
])
def test_threshold_counts_proven_products(products, result):
    assert stage3([products])[0]["result"] == result


@pytest.mark.parametrize("one, two, number", [
    ("TruckingOffice", "Trucking Office", 1), ("TruckingOffice", "Trucking Office Pro", 1), ("Toast", "Toast, Inc.", 1),
    ("Jobber Core", "Jobber Grow", 1), ("Pool Office", "Pool Brain", 2), ("Rent", "Rentman", 2)])
def test_one_product_under_two_names(one, two, number):
    """Общий сайт склеивает тарифы, только если он сайт самого продавца, а не каталог."""
    agreed = run.yaml.safe_load((HOME / "rules/stage3.yaml").read_text("utf8"))
    site = "getjobber.com" if "Jobber" in one else "sourceforge.net"
    assert len(decide.counted([product(one, site), product(two, site)], agreed)) == number


def test_www_is_the_same_site():
    agreed = run.yaml.safe_load((HOME / "rules/stage3.yaml").read_text("utf8"))
    assert len(decide.counted([product("Jobber Core", "www.getjobber.com"), product("Jobber Grow", "getjobber.com")],
                              agreed)) == 1


def test_plans_named_before_the_product_itself_are_one_product():
    agreed = run.yaml.safe_load((HOME / "rules/stage3.yaml").read_text("utf8"))
    names = ("Alpha Core", "Alpha Grow", "Alpha")
    assert len(decide.counted([product(n, f"{n[-4:].strip().lower()}.com") for n in names], agreed)) == 1


def test_plans_do_not_make_an_industry_unclear():
    """Без цены остались два тарифа Beta и тариф засчитанного Alpha Pro: неясный сервис один."""
    agreed = run.yaml.safe_load((HOME / "rules/stage3.yaml").read_text("utf8"))
    dim = [product(n, price="unknown") for n in ("Beta", "Beta Plus", "Alpha")]
    assert run.unclear_number([product("Alpha Pro"), *dim], agreed) == 1


def test_threshold_is_the_one_the_industry_was_collected_with():
    assert [stage3([[product(n) for n in NAMES[:4]]], threshold=t)[0]["result"] for t in (4, 5)] == ["yes", "unknown"]


@pytest.mark.parametrize("approval, result", [("yes", "no"), ("no", "yes"), ("unknown", "yes"), ("disputed", "yes")])
def test_only_proven_approval_stops(approval, result):
    """Данные о здоровье у этих отраслей доказаны, но не отсеивают: медицину рассматриваем."""
    assert stage3([[product(n) for n in NAMES]], approval)[0]["result"] == result


def test_small_teams_come_first_and_uncounted_products_do_not_help():
    plain, small = [product(n) for n in NAMES], [product(n, small_team="yes") for n in NAMES]
    fake = [*plain, product("Zeta", price="unknown", small_team="yes")]
    angry = [product(n, complaint="yes") for n in NAMES]
    assert [r["code"] for r in stage3([small, plain, fake, angry])] == ["0", "3", "2", "1"]


def test_order_is_random_but_repeatable():
    rules = {"order_seed": {"value": "a"}, "industries": {"value": 50}, "stop_after": {"value": 60}}
    rows = [{"code": str(i), "result": ["yes", "yes", "unknown", "no"][i % 4]} for i in range(60)]
    order = decide.shortlist(rows, rules)
    assert order == decide.shortlist(rows[::-1], rules)
    assert [r["result"] for r in order] == ["yes"] * 30 + ["unknown"] * 15
    assert [int(r["code"]) for r in order[:30]] != sorted(int(r["code"]) for r in order[:30])
    assert order != decide.shortlist(rows, {**rules, "order_seed": {"value": "b"}})
    three = decide.shortlist(rows, {**rules, "industries": {"value": 3}})
    assert three == order[:3]  # проба — начало той же очереди
    assert decide.shortlist(rows, {**rules, "stop_after": {"value": 7}}) == order[:7]
    known = {order[0]["code"], order[2]["code"]}  # контрольных в очереди нет, их места заняли следующие
    assert decide.shortlist(rows, {**rules, "industries": {"value": 3}}, known) == [order[1], *order[3:5]]


def card(monkeypatch, page, quote=QUOTE, names=("Alpha",)):
    inner = fake_agent(names=names)
    monkeypatch.setattr(run, "agent", lambda prompt, tools, schema, model: inner(prompt, tools, schema, model) if tools
                        else ({"answer": "yes", "quote": quote}, trace(searches=())))
    monkeypatch.setattr(run, "page_text", lambda url: page)
    return only_cell()["products"][0]["facts"]


def test_every_fact_has_its_own_proof(counted, monkeypatch):
    facts = card(monkeypatch, QUOTE + " Alpha")
    assert {f: (p["answer"], p["pages"][0]["quote"]) for f, p in facts.items()} == {
        f["id"]: ("yes", QUOTE) for f in run.rules("3")["products"]["facts"]}


@pytest.mark.parametrize("name", ["Beta", "", " - "])
def test_page_about_another_product_proves_nothing(counted, monkeypatch, name):
    facts = card(monkeypatch, QUOTE + " Alpha", names=(name,))
    assert {(p["answer"], run.reason(p)) for p in facts.values()} == {("unknown", run.NOT_NAMED)}


@pytest.mark.parametrize("quote, answer", [
    ("Alpha costs $ 49 per month today", "yes"), ("Alpha costs 100 USD per month today", "yes"),
    ("Alpha costs from $0.99 / mo today", "yes"), ("Alpha costs USD 1,200 a year", "yes"),
    ("Alpha costs just 49 € monthly now", "yes"), ("Alpha costs 49.00 USD per year today", "yes"),
    ("Alpha has a simple monthly price", "unknown"), ("Alpha costs $0 per month for everyone", "unknown"),
    ("Alpha costs $0.00 per month for everyone", "unknown"), ("Alpha costs $49 for each user", "unknown"),
    ("Alpha firms making $500K a year", "unknown"), ("Alpha firms making $1.5 million a year", "unknown"),
    ("Alpha serves 49 users a month", "unknown")])
def test_price_needs_a_sum_in_the_quote(counted, monkeypatch, quote, answer):
    facts = card(monkeypatch, quote, quote)
    assert (facts["price"]["answer"], facts["customers"]["answer"]) == (answer, "yes")


def test_sum_in_the_quote_is_the_sum_on_the_page(counted, monkeypatch):
    facts = card(monkeypatch, "Alpha costs $499 per month today", "Alpha costs $4.99 per month today")
    assert (facts["customers"]["answer"], run.reason(facts["customers"])) == ("unknown", run.NO_QUOTE)
    assert run.has_quote("Alpha costs $4 99 per month today", "Alpha costs $4.99 per month")


@pytest.mark.parametrize("page, name, named", [
    ("the best score", "Core", False), ("the Core plan", "core", True), ("TruckingOffice's price", "Trucking Office", True),
    ("Trucking Office price", "TruckingOffice", True), ("Alphabet", "Alpha", False)])
def test_name_is_a_separate_word(page, name, named):
    assert run.is_named(page, name) is named


@pytest.mark.parametrize("replies, checked", [
    (["no"], ["customers"]), (["unknown"], ["customers"]), (["yes", "unknown"], ["customers", "price"]),
    (["yes", "yes", "no", "no"], ["customers", "price", "small_team", "complaint"])])
def test_uncounted_product_is_not_checked_further(counted, monkeypatch, replies, checked):
    inner, left = fake_agent(), list(replies)
    monkeypatch.setattr(run, "agent", lambda *a: inner(*a) if a[1] else (
        {"answer": left.pop(0), "quote": QUOTE}, trace(searches=())))
    monkeypatch.setattr(run, "page_text", lambda url: QUOTE + " Alpha")
    facts = only_cell()["products"][0]["facts"]
    assert list(facts) == checked and left == []
    run.reasons()  # сводка не спотыкается о факты, которых нет


def test_verifier_question_names_the_product(counted, monkeypatch):
    prompts, inner = [], fake_agent()
    monkeypatch.setattr(run, "agent", lambda *a: prompts.append(a[0]) or inner(*a))
    monkeypatch.setattr(run, "page_text", lambda url: QUOTE + " Alpha")
    run.collect(1)
    assert "{" not in "".join(prompts) and all("Alpha" in p.split("<page>")[0] for p in prompts[1:])
    assert "sourceforge.net" in prompts[0] and "at most 20 searches" in prompts[0]


@pytest.mark.parametrize("lost, cells", [({2}, 1), ({2, 3}, 0)])
def test_one_slip_of_verifier_does_not_lose_the_card(counted, monkeypatch, capsys, lost, cells):
    calls, inner = [], fake_agent()

    def agent(*args):
        calls.append(args)
        if len(calls) in lost:
            raise run.AgentFailed("сеть", [trace()])
        return inner(*args)
    monkeypatch.setattr(run, "agent", agent)
    monkeypatch.setattr(run, "page_text", lambda url: QUOTE + " Alpha")
    if cells:
        run.collect(1)
        run.reasons()
        assert "цена: $3.00 и ещё $0.00" in capsys.readouterr().out  # сборщик, четыре факта и осечка
    else:
        with pytest.raises(run.Stop, match="сеть"):
            run.collect(1)
        assert run.cost(run.failures()[0]["spent"]) == 1.5
    assert len(run.cells()) == cells


def finished(project, monkeypatch, names=NAMES, control=2, stop="null"):
    """Собрано всё, что открыто правилами. Контрольных отраслей в выдуманном списке две."""
    monkeypatch.setattr(run, "agent", fake_agent("yes", "yes", names))
    monkeypatch.setattr(run, "page_text", lambda url: " ".join((QUOTE, *NAMES)))
    alter(project / "rules/stage3.yaml", 'stop_on: "yes"', f"stop_on: {stop}")
    alter(project / "rules/stage3.yaml", "control_pass:\n  value: 3", f"control_pass:\n  value: {control}")
    merge(project)
    run.collect(100)
    run.stage3()
    assert run.check() == []


def test_facts_for_human_check(counted, monkeypatch):
    alter(counted / "rules/stage3.yaml", "human_check:\n  value: 40", "human_check:\n  value: 7")
    finished(counted, monkeypatch)
    facts = facts_file(counted)
    marked = [f for f in facts if f["check"] == "сверить"]
    assert len(facts) == 3 * (5 * 4 + 2) and len(marked) == 7 and len({f["code"] for f in facts}) == 3
    assert {f["fact"] for f in marked} <= {"customers", "price"}  # остальное на порог не влияет
    assert {(f["quote"], f["url"]) for f in facts} == {(QUOTE, "https://example.com/a")}
    alter(counted / "results/stage3_facts.csv", "сверить", "")
    assert any("stage3_facts.csv не совпадает" in p for p in run.check())


def facts_file(project):
    return list(run.csv.DictReader((project / "results/stage3_facts.csv").open(encoding="utf8")))


def test_every_proven_stop_is_for_the_human(counted, monkeypatch):
    alter(counted / "rules/stage3.yaml", "human_check:\n  value: 40", "human_check:\n  value: 0")
    finished(counted, monkeypatch, stop='"yes"')
    marked = [(f["fact"], f["quote"]) for f in facts_file(counted) if f["check"] == "сверить"]
    assert marked == [("vendor_needs_approval", QUOTE)] * 3
    assert "Контрольных отраслей прошло 0, нужно 2" in run.status()


def test_new_threshold_does_not_touch_collected_industries(counted, monkeypatch):
    finished(counted, monkeypatch, NAMES[:4], control=0)
    alter(counted / "rules/stage3.yaml", "min_products:\n  value: 5", "min_products:\n  value: 4")
    merge(counted)
    run.stage3()
    assert "прошли 0 из 1" in run.status()


def test_collected_industry_does_not_vanish_silently(counted, monkeypatch):
    two_ordinary(counted)
    finished(counted, monkeypatch, control=1)
    alter(counted / "rules/stage3.yaml", "industries:\n  value: 3", "industries:\n  value: 1")
    merge(counted)
    run.stage3()
    assert "выпали из отбора после смены правил: 711." in run.status()


def two_ordinary(project):
    """56172 больше не контрольная: в очереди теперь она и 711."""
    alter(project / "rules/stage2.yaml", '"56172"', '"99999"')
    merge(project)
    run.stage2()


def test_after_the_probe_human_opens_the_rest(counted, monkeypatch):
    two_ordinary(counted)
    alter(counted / "rules/stage3.yaml", "too_many:\n  value: 16", "too_many:\n  value: 2")
    alter(counted / "rules/stage3.yaml", "industries:\n  value: 3", "industries:\n  value: 1")
    finished(counted, monkeypatch, control=1)
    assert "прошли 1 из 1. Это проба" in run.status()
    alter(counted / "rules/stage3.yaml", "industries:\n  value: 1", "industries:\n  value: 20")
    merge(counted)
    assert run.check() == []  # прежний итог не нарушение: его ждёт пересчёт
    run.collect(100)
    assert "python run.py stage3" in run.status()
    run.stage3()
    assert run.check() == [] and "прошли 2 из 2. Прошли почти все" in run.status()


def test_stop_point(counted, monkeypatch):
    alter(counted / "rules/stage3.yaml", "industries:\n  value: 3", "industries:\n  value: 20")
    finished(counted, monkeypatch, NAMES[:4], control=0)
    assert "прошли 0 из 1. Точка остановки" in run.status()


@pytest.mark.parametrize("fact, why, allowed, dim", [
    ("price", None, 0, True), ("price", None, 1, False), ("customers", run.CLOSED, 0, True),
    ("customers", None, 0, False)])
def test_unreadable_sites_are_not_an_empty_market(counted, monkeypatch, fact, why, allowed, dim):
    """Пятый сервис назван, но цены не видно или сайт закрыт: сбор не прекращаем, если таких отраслей много."""
    alter(counted / "rules/stage3.yaml", "industries:\n  value: 3", "industries:\n  value: 20")
    alter(counted / "rules/stage3.yaml", "max_unclear:\n  value: 5", f"max_unclear:\n  value: {allowed}")
    good = run.verify

    def verify(url, row, question, model):
        if question.get("product") == "Epsilon" and question["id"] == fact:
            return {"url": url, "problem": why or run.SILENT}, None
        return good(url, row, question, model)
    monkeypatch.setattr(run, "verify", verify)
    finished(counted, monkeypatch, control=0)
    row = next(run.csv.DictReader((counted / "results/stage3.csv").open(encoding="utf8")))
    assert (row["products"], row["named"], row["unclear"]) == ("4", "5", str(int(fact == "price" or bool(why))))
    assert ("Неясных отраслей 1" if dim else "Точка остановки") in run.status()


def test_missed_live_market_stops_the_probe(counted, monkeypatch, capsys):
    finished(counted, monkeypatch, NAMES[:4], control=1)
    assert "Контрольных отраслей прошло 0, нужно 1" in run.status()
    run.control()
    assert "прошли 0, нужно 1" in capsys.readouterr().out


def test_control_industries_are_collected_but_not_ranked(counted, monkeypatch, capsys):
    """Контрольные отрасли показывают, что сбор узнаёт живой рынок. Кандидатами они от этого не становятся."""
    alter(counted / "rules/stage3.yaml", "industries:\n  value: 3", "industries:\n  value: 1")
    alter(counted / "rules/stage2.yaml", "product: EarthaPro", "product: Alpha")
    finished(counted, monkeypatch)
    ours, extra = run.chosen()
    assert len(ours) == 1 and {r["code"] for r in ours + extra} >= {"56172", "56173"}
    assert (counted / "results/stage3.csv").read_text("utf8").count("\n") == 2
    capsys.readouterr()
    run.control()
    out = capsys.readouterr().out
    assert "собрано контрольных отраслей 2 из 2" in out
    assert "56173 сервисов 5 при пороге 5, Alpha найден" in out and "ZenMaid НЕ найден" in out


@pytest.mark.parametrize("reply, good", [
    ({"products": []}, True), ({"products": [{"name": "A"}]}, False), ({"products": [1]}, False), ({}, False),
    ({"products": [{"name": "A", "customers": ["u"] * 3, "price": [], "small_team": [], "complaint": []}]}, False),
    ({"products": [{"name": "A", "customers": ["u"], "price": [], "small_team": [], "complaint": []}]}, True),
    ({"products": [{"name": "A", "customers": [], "price": [], "small_team": [], "complaint": []}] * 16}, False)])
def test_card_form(reply, good):
    task = run.yaml.safe_load((HOME / "rules/stage3.yaml").read_text("utf8"))["products"]
    assert run.fits(reply, run.products_schema(task)) is good


# ---------- сбои агента ----------

def lines(*events):
    return "\n".join(e if isinstance(e, str) else json.dumps(e) for e in events)


RESULT = {"type": "result", "is_error": False, "total_cost_usd": 0.05, "modelUsage": {"b": {}, "a": {}},
          "structured_output": {"answer": "yes", "urls": ["https://example.com/a"]}}


def test_trace_is_read_from_agent_output(monkeypatch):
    def use(id, name, data):
        part = {"type": "tool_use", "id": id, "name": name, "input": data}
        return {"type": "assistant", "message": {"content": [part]}}

    def got(id, result):
        part = {"type": "tool_result", "tool_use_id": id}
        return {"type": "user", "message": {"content": [part]}, "tool_use_result": result}
    worked, broken = {"results": [{"content": []}, "ok"]}, {"results": ["Web search error: unavailable"]}
    out = lines("не json", use("1", "WebSearch", {"query": "q"}), got("1", worked),
                use("4", "WebSearch", {"query": "w"}), got("4", broken),
                use("2", "WebFetch", {"url": "u2"}), use("3", "WebFetch", {"url": "u3"}), got("3", "Error"),
                got("2", {"code": 403}), RESULT)
    monkeypatch.setattr(run, "launch", lambda *a: (out, ""))
    reply, seen = run.agent("q", "WebSearch", run.ANSWER, "m")
    assert reply == RESULT["structured_output"]
    assert seen == {"models": ["a", "b"], "cost_usd": 0.05,
                    "searches": [{"query": "q", "ok": True}, {"query": "w", "ok": False}],
                    "opened": [{"url": "u2", "code": 403}, {"url": "u3", "code": None}]}


@pytest.mark.parametrize("out", [
    "", "{обрыв", lines([1]), lines({**RESULT, "is_error": True}), lines({**RESULT, "structured_output": None}),
    lines({**RESULT, "structured_output": {"answer": "maybe", "urls": []}}),
    lines({**RESULT, "structured_output": {"answer": "yes"}}),
    lines({**RESULT, "structured_output": {"answer": "yes", "urls": [1]}}),
])
def test_malformed_reply_is_a_failure(monkeypatch, out):
    monkeypatch.setattr(run, "launch", lambda *a: (out, "нет входа"))
    with pytest.raises(run.AgentFailed):
        run.agent("q", "", run.ANSWER, "m")


SEARCH = {"type": "assistant", "message": {"content": [
    {"type": "tool_use", "id": "1", "name": "WebSearch", "input": {"query": "q"}}]}}


@pytest.mark.parametrize("result, broken", [
    ({"results": ["Web search error: unavailable"]}, False), ("Error", False), ({"results": [{"content": []}]}, True)])
def test_search_that_never_worked_is_a_failure(monkeypatch, result, broken):
    """Иначе сбой поиска закрепился бы как «искали, не нашли»."""
    done = {"type": "user", "tool_use_result": result, "message": {"content": [
        {"type": "tool_result", "tool_use_id": "1", "is_error": broken}]}}
    monkeypatch.setattr(run, "launch", lambda *a: (lines(SEARCH, done, RESULT), ""))
    with pytest.raises(run.AgentFailed, match="поиск не сработал") as error:
        run.agent("q", "WebSearch", run.ANSWER, "m")
    assert error.value.spent[0]["cost_usd"] == 0.05


@pytest.mark.parametrize("event", [
    {"type": "system", "message": "строка"}, {"type": "assistant", "message": {"content": ["строка"]}},
    {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "WebSearch"}]}},
    {"type": "assistant", "message": {"content": [
        {"type": "tool_use", "id": "1", "name": "WebSearch", "input": {"query": "\ud800"}}]}},
], ids=["message", "part", "no-input", "surrogate"])
def test_unknown_output_is_a_failure(monkeypatch, event):
    monkeypatch.setattr(run, "launch", lambda *a: (lines(event, RESULT), ""))
    with pytest.raises(run.AgentFailed, match="не разобран"):
        run.agent("q", "", run.ANSWER, "m")


def test_agent_command(monkeypatch):
    """Без наших файлов и памяти, с журналом работы; инструменты только те, что даны."""
    seen = []
    monkeypatch.setattr(run, "launch", lambda command, *a: seen.append(command[1:]) or (lines(RESULT), ""))
    run.agent("q", "WebSearch,WebFetch", run.ANSWER, "m")
    run.agent("q", "", run.ANSWER, "m")
    common = ["-p", "--safe-mode", "--no-session-persistence", "--model", "m", "--tools"]
    tail = ["--output-format", "stream-json", "--verbose", "--json-schema", json.dumps(run.ANSWER)]
    web = "WebSearch,WebFetch"
    assert seen == [[*common, web, *tail, "--allowedTools", web], [*common, "", *tail]]


def test_collector_can_open_pages(counted, questions_first, monkeypatch):
    tools, inner = [], fake_agent()
    monkeypatch.setattr(run, "agent", lambda *a: tools.append(a[1]) or inner(*a))
    monkeypatch.setattr(run, "page_text", lambda url: "nothing")
    run.collect(1)
    assert tools == ["WebSearch,WebFetch", ""]


def test_agent_that_is_not_installed(tmp_path):
    with pytest.raises(run.AgentFailed, match="не запустился"):
        run.launch([str(tmp_path / "нет-такой-программы")], "", tmp_path, 5)


@pytest.mark.skipif(os.name == "nt", reason="в Windows потомка погибшей обёртки не найти")
def test_child_of_a_dead_wrapper_is_stopped(tmp_path):
    mark = tmp_path / "child-lived"
    child = f"import time, pathlib; time.sleep(3); pathlib.Path({str(mark)!r}).touch()"
    parent = f"import subprocess, sys; subprocess.Popen([sys.executable, '-c', {child!r}])"
    with pytest.raises(run.AgentFailed, match="не ответил"):
        run.launch([sys.executable, "-c", parent], "", tmp_path, 1)
    time.sleep(3)
    assert not mark.exists()


def test_interrupted_write_keeps_the_old_file(tmp_path):
    run.write(tmp_path / "a.json", "старое")
    with pytest.raises(UnicodeEncodeError):
        run.write(tmp_path / "a.json", "\ud800")
    assert (tmp_path / "a.json").read_text("utf8") == "старое"


def test_hung_agent_is_stopped_with_its_children(tmp_path):
    """Настоящие процессы: обёртка ждёт потомка, потомок держит вывод открытым и должен погибнуть вместе с ней."""
    mark = tmp_path / "child-lived"
    child = f"import time, pathlib; time.sleep(4); pathlib.Path({str(mark)!r}).touch()"
    parent = f"import subprocess, sys; subprocess.run([sys.executable, '-c', {child!r}])"
    started = time.monotonic()
    with pytest.raises(run.AgentFailed, match="не ответил"):
        run.launch([sys.executable, "-c", parent], "", tmp_path, 1.5)
    assert time.monotonic() - started < 4
    time.sleep(4)
    assert not mark.exists()


def test_failure_leaves_cell_empty_and_goes_on(counted, monkeypatch):
    calls, good = [], fake_agent("unknown")

    def agent(*args):
        calls.append(args)
        if len(calls) == 1:
            raise run.AgentFailed("завис")
        return good(*args)
    monkeypatch.setattr(run, "agent", agent)
    run.collect(2)
    first, second = shortlisted()[:2]
    assert [code for code, _ in run.cells()] == [second]
    assert [(f["code"], f["problem"]) for f in run.failures()] == [(first, "завис")]
    assert run.check() == []
    run.collect(1)
    assert first not in [code for code, _ in run.cells()]  # сбойная клетка ждёт в конце очереди
    run.collect(100)
    assert len(run.current_answers(run.rules("3"))) == 3 * len(run.tasks(run.rules("3")))


def test_failures_one_cell_at_a_time_stop_too(counted, monkeypatch):
    def agent(*args):
        raise run.AgentFailed("лимит исчерпан")
    monkeypatch.setattr(run, "agent", agent)
    with pytest.raises(run.Stop, match="лимит исчерпан"):
        run.collect(1)
    assert len(run.failures()) == 1


def test_success_resets_the_row_of_failures(counted, monkeypatch, capsys):
    calls, good = [], fake_agent("unknown")

    def agent(*args):
        calls.append(args)
        if len(calls) % 3:
            raise run.AgentFailed("сеть")
        return good(*args)
    monkeypatch.setattr(run, "agent", agent)
    total = 3 * len(run.tasks(run.rules("3")))
    run.collect(6)
    assert (len(run.failures()), len(run.cells())) == (4, 2)
    assert f"осталось клеток: {total - 2}" in capsys.readouterr().out


def test_failed_cell_does_not_push_back_the_whole_industry(counted, monkeypatch):
    first = shortlisted()[0]
    questions = [q["id"] for q in run.tasks(run.rules("3"))]
    run.append("evidence/failures.jsonl", json.dumps({"code": first, "question": questions[0]}))
    monkeypatch.setattr(run, "agent", fake_agent("unknown"))
    run.collect(3)
    assert (first, questions[1]) in run.cells() and (first, questions[0]) not in run.cells()


def test_failures_in_a_row_stop_the_run(counted, monkeypatch):
    calls = []

    def agent(*args):
        calls.append(args)
        raise run.AgentFailed("лимит исчерпан")
    monkeypatch.setattr(run, "agent", agent)
    with pytest.raises(run.Stop, match="лимит исчерпан"):
        run.collect(100)
    assert len(calls) == run.FAILURES_IN_A_ROW and run.cells() == {}


# ---------- запреты для агента в чате ----------

@pytest.fixture
def on_branch(monkeypatch):
    monkeypatch.setattr(guard, "git", lambda cwd, *args: "some-branch")


@pytest.mark.parametrize("tool, data", [
    ("Write", {"file_path": str(HOME / "results/stage2.csv"), "content": "x"}),
    ("Edit", {"file_path": str(HOME / ".claude/worktrees/some-branch/results/stage2.csv"), "old_string": "a"}),
    ("Edit", {"file_path": str(HOME / "tests/../evidence/611/a.json"), "old_string": "a", "new_string": "b"}),
    ("Bash", {"command": "gh pr merge 5 --squash"}),
    ("PowerShell", {"command": "gh.exe -R ekolvah/idea-search pr merge 5 --auto"}),
    ("mcp__terminal__run_in_terminal", {"command": "gh pr merge"}),
    ("Bash", {"command": "gh api -X PUT repos/ekolvah/idea-search/pulls/5/merge"}),
    ("Bash", {"command": "gh api graphql -f query='mutation { mergePullRequest(input: {}) { clientMutationId } }'"}),
    ("Bash", {"command": "gh api -X PATCH repos/ekolvah/idea-search/git/refs/heads/main -f sha=1"}),
    ("mcp__ccd_pr__set_auto_merge", {"enabled": True}),
    ("Bash", {"command": "git push origin main"}),
    ("Bash", {"command": "git -C . push -f origin HEAD:main"}),
    ("Bash", {"command": "git push origin \"HEAD:refs/heads/main\" && echo ok"}),
    ("Bash", {"command": "git push --all origin"}),
    ("Bash", {"command": "echo x >> results/stage2.csv"}),
    ("Bash", {"command": "sed -i s/no/yes/ results/stage2.csv"}),
    ("Bash", {"command": "cd evidence && rm -r 611"}),
    ("PowerShell", {"command": "Set-Content data\\universe.csv x"}),
    ("Bash", {"command": "python -c \"open('results/stage2.csv','w')\""}),
])
def test_guard_denies(tool, data, on_branch):
    assert guard.decide(tool, data)[0] == "deny"


@pytest.mark.parametrize("tool, data", [
    ("Edit", {"file_path": str(HOME / "rules/stage2.yaml"), "old_string": "a", "new_string": "b"}),
    ("Bash", {"command": "head results/stage2.csv"}),
    ("Bash", {"command": "python run.py collect 5"}),
    ("Bash", {"command": "git add results data && git commit -m \"итог этапа\""}),
    ("Bash", {"command": "git push -u origin some-branch"}),
    ("Bash", {"command": "git push origin maintenance"}),
    ("Bash", {"command": "git fetch origin main && git merge origin/main"}),
    ("Bash", {"command": "gh pr create --base main --title \"merge rules\""}),
    ("Bash", {"command": "gh pr view 5"}),
    ("Read", {"file_path": str(HOME / "rules/stage2.yaml")}),
])
def test_guard_allows_normal_work(tool, data, on_branch):
    assert guard.decide(tool, data) is None


def test_guard_denies_plain_push_from_main(monkeypatch):
    monkeypatch.setattr(guard, "git", lambda cwd, *args: "main")
    assert guard.decide("Bash", {"command": "git push"})[0] == "deny"


def test_guard_asks_before_changing_protection():
    for path in ("decide.py", ".claude/worktrees/some-branch/hooks/guard.py"):
        assert guard.decide("Edit", {"file_path": str(HOME / path)})[0] == "ask"
