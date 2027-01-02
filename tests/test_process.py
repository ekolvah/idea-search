"""Подстроенные нарушения на выдуманных данных. Каждый тест — обход, который система обязана заметить."""
import contextlib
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

import pytest
from conftest import HOME, NAMES, Memory, QUOTE, RECHECKER, alter, facts_file, fake_agent, finished, merge, opened, product, rows_of, trace

import agents
import decide
import pages
import run


def shortlisted():
    return [r["code"] for r in opened()]


# ---------- правила ----------

def test_rules_not_in_main_no_download(project, monkeypatch):
    monkeypatch.setattr(run.urllib.request, "urlopen", lambda *a, **k: pytest.fail("пошёл в сеть без согласия"))
    with pytest.raises(run.Stop, match="не как в main"):
        run.load()


@pytest.mark.parametrize("name, old, new", [("rules/filters.yaml", "20000", "500"),
                                            ("rules/questions.yaml", "already pay for on a recurring", "already pay for on any"),
                                            ("decide.py", "def table", "def  table"),
                                            ("run.py", "at most {limit} searches", "at most 50 searches")])
def test_change_before_merge_stops_work(counted, monkeypatch, name, old, new):
    monkeypatch.setattr(run, "agent", lambda *a: pytest.fail("агент запущен без согласия"))
    alter(counted / name, old, new)
    for work in (run.load, run.table, run.collect, run.control):
        with pytest.raises(run.Stop, match=name):
            work()
    assert name in run.status()
    assert run.check() == []  # само предложение — не нарушение, иначе PR нельзя было бы открыть


def test_results_are_checked_by_rules_from_main(counted):
    alter(counted / "rules/filters.yaml", "20000", "500")
    alter(counted / "results/industries.csv", ",no,", ",yes,")
    assert any("industries.csv не совпадает" in p for p in run.check())


def test_merged_threshold_makes_result_stale(counted):
    alter(counted / "rules/filters.yaml", "20000", "500")
    merge(counted)
    assert any("industries.csv не совпадает" in p for p in run.check())
    run.table()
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
    for name in run.PROGRAM:
        shutil.copy(HOME / name, work)
    monkeypatch.setattr(run, "ROOT", work)
    monkeypatch.setattr(run, "store", lambda: Memory(work / "evidence"), raising=False)
    git("checkout", "-q", "-b", "main")
    git("add", ".")
    git("commit", "-q", "-m", "правила")
    git("push", "-q", "origin", "main")
    run.ready()
    git("checkout", "-q", "-b", "proposal")
    alter(work / "rules/filters.yaml", "20000", "500")
    git("commit", "-q", "-a", "-m", "другой порог")
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    with pytest.raises(run.Stop, match="rules/filters.yaml не как в main"):
        run.ready()
    git("push", "-q", "origin", "proposal:main")
    run.ready()
    (tmp_path / "github").rename(tmp_path / "gone")
    with pytest.raises(run.Stop, match="не удалось узнать"):
        run.ready()


# ---------- полный список и отсев ----------

def test_universe_is_every_most_detailed_row(counted):
    assert [r["code"] for r in run.universe(run.rules())] == ["238", "56172", "56173", "611", "711"]
    assert "111,Farms" in (counted / "data/us/not_covered.csv").read_text("utf8")


def test_only_proven_no_drops(counted):
    agreed = run.rules()
    results = {r["code"]: decide.by_statistics(r, agreed["filters"]) for r in run.universe(agreed)}
    assert results == {"238": "no", "56172": "yes", "56173": "yes", "611": "no", "711": "unknown"}


def test_missing_row(counted):
    path = counted / "data/us/universe.csv"
    path.write_text("\n".join(row for row in path.read_text("utf8").split("\n") if not row.startswith("238,")), "utf8",
                    newline="\n")
    assert any("universe.csv" in p for p in run.check())


def test_raw_file_changed(counted):
    with (counted / "data/raw/us/employers.txt").open("a") as out:
        out.write("00,711,33,90000,05: <20\n")
    assert any("employers.txt изменён" in p for p in run.check())


def test_result_edited_by_hand(counted):
    alter(counted / "results/industries.csv", ",no,", ",yes,")
    assert any("industries.csv не совпадает" in p for p in run.check())


# ---------- ответы агентов ----------

def test_no_without_quote_is_unknown():
    assert decide.outcome("no", None, None)[0] == "unknown"


def test_invented_quote(counted, questions_first, monkeypatch):
    monkeypatch.setattr(run, "agent", fake_agent("no", "no"))
    monkeypatch.setattr(run, "page_text", lambda url: "a page about something else entirely, nothing to see")
    run.collect(1)
    cell, = run.cells().values()
    assert (cell["answer"], cell["pages"][0]["problem"]) == ("unknown", "цитаты на странице нет")


def test_page_that_does_not_open_is_unknown(counted, questions_first, monkeypatch):
    def closed(url):
        raise OSError("403")
    calls, inner = [], fake_agent("no", "no")
    monkeypatch.setattr(run, "agent", lambda *a: calls.append(a) or inner(*a))
    monkeypatch.setattr(run, "page_text", closed)
    run.collect(1)
    cell, = run.cells().values()
    assert (cell["answer"], cell["recheck"], len(calls)) == ("unknown", None, 1)  # судить не по чему: только сборщик


def test_verifier_does_not_see_collected_answer(counted, questions_first, monkeypatch):
    seen, read = [], []
    inner = fake_agent("yes", "yes")
    monkeypatch.setattr(run, "agent", lambda *a: seen.append(a) or inner(*a))
    monkeypatch.setattr(run, "page_text", lambda url: read.append(url) or QUOTE + " Alpha")
    run.collect(1)
    (_, tools, _, _), (prompt, no_tools, _, verifier), (same_prompt, still_none, _, rechecker) = seen
    assert tools and not no_tools and not still_none
    assert (verifier, rechecker) == ("claude-sonnet-5-6", RECHECKER)
    assert prompt == same_prompt and len(read) == 1  # тот же вопрос и та же страница, прежних ответов в них нет
    assert "collector" not in prompt and "example.com" not in prompt


@pytest.mark.parametrize("said, quote, expected", [
    ("no", QUOTE, ("disputed", "сверяющий не согласен")), ("unknown", QUOTE, ("unknown", "сверяющий не подтвердил")),
    ("yes", "words that are not on this page", ("unknown", "сверяющий не подтвердил"))], ids=["other", "silent", "no-quote"])
def test_rechecker_decides_the_cell(counted, questions_first, monkeypatch, said, quote, expected):
    inner = fake_agent("yes", "yes")
    monkeypatch.setattr(run, "agent", lambda prompt, tools, schema, model: (
        {"answer": said, "quote": quote}, trace(searches=())) if model == RECHECKER else inner(prompt, tools, schema, model))
    monkeypatch.setattr(run, "page_text", lambda url: QUOTE)
    # «да» здесь отсеяло бы отрасль, поэтому расхождение останавливает сбор, а согласие без годной цитаты — нет
    with contextlib.nullcontext() if said == "yes" else pytest.raises(run.Stop, match="отсеивающих"):
        run.collect(1)
    (key, cell), = run.cells().items()
    assert (cell["answer"], run.reason(cell)) == expected
    row, = [r for r in rows_of(counted, "industries") if r["code"] == key[1]]
    assert (row["vendor_needs_approval"], row["approval_not_needed"]) == (expected[0], "unknown")
    assert run.check() == []


@pytest.mark.parametrize("change", [{"answer": "no"}, {"problem": "цитаты на странице нет"}, None])
def test_answer_without_rechecker_consent_is_reported(counted, questions_first, monkeypatch, change):
    monkeypatch.setattr(run, "agent", fake_agent())
    monkeypatch.setattr(run, "page_text", lambda url: QUOTE)
    run.collect(1)
    path = next((counted / "evidence").glob("*/*/*.json"))
    cell = run.read_json(path)
    run.write_json(path, {**cell, "recheck": change and {**cell["recheck"], **change}})
    key = path.relative_to(counted / "evidence").with_suffix("").as_posix()
    run.append("evidence/ledger.txt", f"{run.sha(path.read_bytes())} {key}")
    assert any("не следует из доказательств" in p for p in run.check())


def test_disagreement_is_disputed_and_does_not_drop(counted, questions_first, monkeypatch):
    monkeypatch.setattr(run, "agent", fake_agent("yes", "no"))
    monkeypatch.setattr(run, "page_text", lambda url: QUOTE + " Alpha")
    run.collect(1)
    assert [c["answer"] for c in run.cells().values()] == ["disputed"]


def test_answer_edited_by_hand(answered):
    path = next((answered / "evidence").glob("*/*/*.json"))
    alter(path, '"answer": "yes"', '"answer": "no"')
    assert any("записан не программой" in p for p in run.check())


def test_unwelcome_answer_deleted_to_ask_again(answered):
    next((answered / "evidence").glob("*/*/*.json")).unlink()
    assert any("удалён" in p for p in run.check())


def test_changed_question_makes_answers_stale(answered):
    assert len(run.current_cells(run.rules())) == 1
    alter(answered / "rules/questions.yaml", "already pay for on a recurring", "already pay for on any")
    merge(answered)
    assert run.current_cells(run.rules()) == {}


@pytest.mark.parametrize("old, new", [("value: claude-sonnet-5-6", "value: opus"), ("searches: 20", "searches: 9"),
                                      ("value: claude-opus-5-6", "value: opus")])
def test_changed_model_or_limit_makes_answers_stale(answered, old, new):
    alter(answered / "rules/questions.yaml", old, new)
    merge(answered)
    assert run.current_cells(run.rules()) == {}


@pytest.mark.parametrize("name", ["LIST", "VERIFY", "METHOD_VERSION", "PAGE_CHARS", "MENU_CHARS", "PAGE_BYTES",
                                  "SHORT_PAGE", "QUOTE_WORDS", "VERDICT"])
def test_changed_instructions_make_answers_stale(answered, monkeypatch, name):
    old = getattr(run, name)
    monkeypatch.setattr(run, name, {**old, "title": "new"} if isinstance(old, dict) else old * 2)
    assert run.current_cells(run.rules()) == {}


@pytest.mark.parametrize("name", ["COLLECT", "ANSWER"])
def test_instructions_for_questions_do_not_touch_cards(answered, monkeypatch, name):
    run.collect(100)
    monkeypatch.setattr(run, name, {"title": "new"} if name == "ANSWER" else "new")
    assert {question for *_, question in run.current_cells(run.rules())} == {"products"}


def test_changed_industry_name_makes_answers_stale(answered):
    alter(answered / "data/us/universe.csv", "Cleaning", "Cleaning and laundry")
    assert run.current_cells(run.rules()) == {}


@pytest.mark.parametrize("old, new", [
    ("Question: ", "Q: "), (">= QUOTE_WORDS", "> QUOTE_WORDS"), ("(script|style", "(style"),
    ('get("structured_output")', 'get("structured_output", {})'),
    ("page[:PAGE_CHARS]", "page"), ("urlopen(request, timeout=30)", "urlopen(request, timeout=31)")])
def test_changed_step_changes_method(tmp_path, monkeypatch, old, new):
    """Правку способа чтения и сверки видно: без решения о версии в том же PR тесты не пройдут."""
    for name in ("agents", "pages", "run"):
        shutil.copy(HOME / f"{name}.py", tmp_path / f"{name}.py")
        if old in (HOME / f"{name}.py").read_text("utf8"):
            alter(tmp_path / f"{name}.py", old, new)
        spec = importlib.util.spec_from_file_location(name, tmp_path / f"{name}.py")
        changed = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, name, changed)  # копия run возьмёт копию pages
        spec.loader.exec_module(changed)
    assert changed.method_source() != run.method_source()


def test_new_instructions_in_pr_are_not_a_violation(answered, monkeypatch):
    run.collect(100)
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
    assert run.check() == []
    alter(answered / "results/industries.csv", "vendor_needs_approval", "nothing")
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
    first, *others = [q["id"] for part in ("questions", "stops", "against") for q in run.rules()[part]]
    assert capsys.readouterr().out.splitlines() == [
        "карточек: 0, сервисов в них: 0", *(f"products.{f['id']}: 0" for f in run.rules()["products"]["facts"]),
        f"{first}: 2", "    2 disputed — ответы разошлись", *(f"{q}: 0" for q in others),
        "цена: $2.00 и ещё $0.50 на сбои; поисков больше предела в клетках: 0; сбоев за всё время: 1"]
    monkeypatch.setattr(run, "METHOD_VERSION", run.METHOD_VERSION + 1)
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
    question = run.rules()["questions"][0]
    assert all(question[key] in prompt for key in ("ask", "yes", "no") for prompt in prompts)


def test_short_quote_is_not_called_absent(counted, questions_first, monkeypatch):
    found, quoted = {"answer": "yes", "urls": ["https://example.com/a"]}, {"answer": "yes", "quote": "$49 per month"}
    monkeypatch.setattr(run, "agent", lambda prompt, tools, *a: (found if tools else quoted, trace()))
    monkeypatch.setattr(run, "page_text", lambda url: "It costs $49 per month")
    cell = only_cell()
    assert (cell["answer"], run.reason(cell)) == ("unknown", run.SHORT_QUOTE)


def test_barrier_outweighs_silent_page():
    cell = {"collected": {"answer": "yes"}, "pages": [{"problem": run.SILENT}, {"problem": pages.CLOSED}]}
    assert run.reason(cell) == pages.CLOSED
    assert run.reason({**cell, "pages": []}) == "ответ без ссылок"


def test_long_page_without_answer_is_marked_as_cut(counted, questions_first, monkeypatch):
    monkeypatch.setattr(run, "agent", fake_agent("yes", "unknown"))
    monkeypatch.setattr(run, "page_text", lambda url: "a" * (run.PAGE_CHARS + 1))
    assert run.reason(only_cell()) == run.CUT


@pytest.mark.parametrize("code, why", [(403, pages.CLOSED), (429, pages.CLOSED), (404, pages.MISSING),
                                       (410, pages.MISSING), (500, run.BROKEN)])
def test_site_refusal(monkeypatch, code, why):
    def refuse(request, timeout):
        raise urllib.error.HTTPError(request.full_url, code, "no", email.message.Message(), None)
    monkeypatch.setattr(pages.socket, "getaddrinfo", lambda *a: [(0, 0, 0, "", ("93.184.216.34", 0))])
    monkeypatch.setattr(run.urllib.request, "urlopen", refuse)
    text, page = run.read_page("https://example.com/a", {})
    assert (page["problem"], page["detail"], text) == (why, f"код {code}", None)


@pytest.mark.parametrize("kind, body, why", [
    ("text/html", b"<html><script>render()</script>Please enable JavaScript</html>", pages.EMPTY),
    ("application/pdf", b"%PDF-1.7", pages.NOT_TEXT),
    ("text/html", b"%PDF-1.7 " + b"x" * 500, pages.NOT_TEXT),
    ("text/html", b"x" * (run.PAGE_BYTES + 1), pages.TOO_BIG),
    ("text/html", b"x" * (run.SHORT_PAGE - 1), pages.EMPTY),
    ("text/html", b"word " * 50 + b"Please complete the CAPTCHA (bot test) below", pages.CLOSED),
    ("text/html", b"word " * 50 + b"Verify you are human by completing the action below", pages.CLOSED),
], ids=["empty", "pdf", "pdf-as-html", "too-big", "short", "captcha", "human"])
def test_page_without_text(kind, body, why):
    with pytest.raises(run.Unreadable) as error:
        run.readable(kind, body)
    assert error.value.args[0] == why


def test_huge_page_is_not_silently_cut(monkeypatch):
    class Page(io.BytesIO):
        headers = email.message.Message()
    Page.headers["Content-Type"] = "text/html"
    monkeypatch.setattr(pages.socket, "getaddrinfo", lambda *a: [(0, 0, 0, "", ("93.184.216.34", 0))])
    monkeypatch.setattr(run.urllib.request, "urlopen", lambda *a, **k: Page(b"word " * (run.PAGE_BYTES // 5 + 1)))
    with pytest.raises(run.Unreadable, match=pages.TOO_BIG):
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
    with pytest.raises(run.Unreadable, match=pages.EMPTY):
        run.readable("text/html", MENU_SCRIPT * 20)


@pytest.mark.parametrize("answer, proved", [("no", True), ("yes", False)])
def test_menu_proves_only_no(project, monkeypatch, answer, proved):
    """Посетитель видит меню не сразу: оно показывает, что сервис для всех, но «да» должно стоять на самой странице."""
    merge(project)
    links, prompts = "Pest control (/pest/)\nPool Service (/pool/)\nPainting (/painting/)", []
    monkeypatch.setattr(run, "page_text", lambda url: "Alpha for lawn care" + run.MENU + links)
    monkeypatch.setattr(run, "agent", lambda prompt, *a: prompts.append(prompt) or (
        {"answer": answer, "quote": links.replace("\n", " ")}, trace()))
    question = run.about(run.rules()["products"]["facts"][0], "Alpha")
    text, _ = run.read_page("https://example.com/a", question)
    row = {"label": "US", "classification": "NAICS", "code": "1", "title": "Lawn"}
    said = run.judge(text, row, question, ("проверяющий", "m"), [])
    assert links in prompts[0]
    assert said.get("problem") == (None if proved else run.NO_QUOTE)


def test_name_in_the_menu_is_not_a_page_about_the_product(monkeypatch):
    monkeypatch.setattr(run, "page_text", lambda url: "Another product" + run.MENU + "Alpha (/alpha/)")
    text, page = run.read_page("https://example.com/a", {"product": "Alpha"})
    assert (page["problem"], text) == (run.NOT_NAMED, None)


# ---------- карточка сервисов, фильтры и порядок ----------

def passed(name, value):
    """Ответ настоящего фильтра с таким именем."""
    rule, = (f for f in run.rules(here=True)["filters"] if f["id"] == name)
    return decide.verdict(rule, value)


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
    assert passed("enough_products", len(decide.counted(products, run.rules(here=True)))) == result


@pytest.mark.parametrize("one, two, number", [
    ("TruckingOffice", "Trucking Office", 1), ("TruckingOffice", "Trucking Office Pro", 1), ("Toast", "Toast, Inc.", 1),
    ("Jobber Core", "Jobber Grow", 1), ("Pool Office", "Pool Brain", 2), ("Rent", "Rentman", 2)])
def test_one_product_under_two_names(one, two, number):
    """Общий сайт склеивает тарифы, только если он сайт самого продавца, а не каталог."""
    agreed = run.rules(here=True)
    site = "getjobber.com" if "Jobber" in one else "sourceforge.net"
    assert len(decide.counted([product(one, site), product(two, site)], agreed)) == number


def test_www_is_the_same_site():
    agreed = run.rules(here=True)
    assert len(decide.counted([product("Jobber Core", "www.getjobber.com"), product("Jobber Grow", "getjobber.com")],
                              agreed)) == 1


def test_plans_named_before_the_product_itself_are_one_product():
    agreed = run.rules(here=True)
    names = ("Alpha Core", "Alpha Grow", "Alpha")
    assert len(decide.counted([product(n, f"{n[-4:].strip().lower()}.com") for n in names], agreed)) == 1


def test_plans_do_not_make_an_industry_unclear():
    """Без цены остались два тарифа Beta и тариф засчитанного Alpha Pro: неясный сервис один."""
    agreed = run.rules(here=True)
    dim = [product(n, price="unknown") for n in ("Beta", "Beta Plus", "Alpha")]
    assert run.unclear_number([product("Alpha Pro"), *dim], agreed) == 1


@pytest.mark.parametrize("approval, result", [("yes", "no"), ("no", "yes"), ("unknown", "unknown"),
                                              ("disputed", "unknown")])
def test_only_proven_approval_stops(approval, result):
    """Данные о здоровье не отсеивают: медицину рассматриваем."""
    assert passed("approval_not_needed", approval) == result
    assert "vendor_handles_health_data" not in {f["column"] for f in run.rules(here=True)["filters"]}


def listed(code, firms=30000, complete=True):
    """Строка списка отраслей, где с 2022 года ничего не менялось."""
    return {"country": "us", "code": str(code), "title": "t", "control": False, "added": False, "solo_now": 1, "solo_before": 1,
            "solo_low": firms, "solo_complete": complete, "employer_low": 0, "employer_complete": True}


def test_small_teams_come_first_and_uncounted_products_do_not_help():
    agreed = run.rules(here=True)
    plain, small = [product(n) for n in NAMES], [product(n, small_team="yes") for n in NAMES]
    fake = [*plain, product("Zeta", price="unknown", small_team="yes")]
    angry = [product(n, complaint="yes") for n in NAMES]
    rows = [listed(i, 30000 + i) for i in range(4)]
    ours = {("us", str(i), "products"): {"products": card} for i, card in enumerate((small, plain, fake, angry))}
    answers = {("us", r["code"]): {**run.answers(r, ours, agreed), "vendor_needs_approval": "no"} for r in rows}
    made = decide.table(rows, answers, agreed["filters"], decide.extras(agreed))
    assert [(r["code"], r["result"]) for r in made] == [("0", "yes"), ("3", "yes"), ("2", "yes"), ("1", "yes")]


def test_order_is_random_but_repeatable():
    filters = run.rules(here=True)["filters"]
    rows = [listed(i, *[(30000, True), (30000, True), (0, False), (0, True)][i % 4]) for i in range(60)]
    order = decide.queue(rows, filters, "a")
    assert order == decide.queue(rows[::-1], filters, "a") != decide.queue(rows, filters, "b")
    assert [decide.by_statistics(r, filters) for r in order] == ["yes"] * 30 + ["unknown"] * 15 + ["no"] * 15
    assert [int(r["code"]) for r in order[:30]] != sorted(int(r["code"]) for r in order[:30])


def card(monkeypatch, page, quote=QUOTE, names=("Alpha",)):
    inner = fake_agent(names=names)
    monkeypatch.setattr(run, "agent", lambda prompt, tools, schema, model: inner(prompt, tools, schema, model) if tools
                        else ({"answer": "yes", "quote": quote}, trace(searches=())))
    monkeypatch.setattr(run, "page_text", lambda url: page)
    return only_cell()["products"][0]["facts"]


def test_every_fact_has_its_own_proof(counted, monkeypatch):
    facts = card(monkeypatch, QUOTE + " Alpha")
    assert {f: (p["answer"], p["pages"][0]["quote"]) for f, p in facts.items()} == {
        f["id"]: ("yes", QUOTE) for f in run.rules()["products"]["facts"]}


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
    (["no"], ["customers"]), (["unknown"], ["customers"]), (["yes", "yes", "unknown"], ["customers", "price"]),
    (["yes", "no"], ["customers"]), (["yes", "unknown"], ["customers"]),  # второй ответ о факте даёт сверяющий
    (["yes", "yes", "yes", "unknown"], ["customers", "price"]),
    (["yes", "yes", "yes", "yes", "no", "no"], ["customers", "price", "small_team", "complaint"])])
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


@pytest.mark.parametrize("lost, who, spent", [({2}, None, None), ({3}, None, None), ({2, 3}, "проверяющий", 1.5),
                                              ({3, 4}, "сверяющий", 2)])
def test_one_slip_of_verifier_does_not_lose_the_card(counted, monkeypatch, capsys, lost, who, spent):
    calls, inner = [], fake_agent()

    def agent(*args):
        calls.append(args)
        if len(calls) in lost:
            raise run.AgentFailed("сеть", [trace()])
        return inner(*args)
    monkeypatch.setattr(run, "agent", agent)
    monkeypatch.setattr(run, "page_text", lambda url: QUOTE + " Alpha")
    if who is None:
        run.collect(1)
        run.reasons()
        assert "цена: $5.00 и ещё $0.00" in capsys.readouterr().out  # сборщик, по два судьи на четыре факта и осечка
    else:
        with pytest.raises(run.Stop, match=f"{who}: сеть"):
            run.collect(1)
        assert decide.cost(run.failures()[0]["spent"]) == spent
    assert len(run.cells()) == (who is None)


def test_every_fact_is_in_answers(counted, monkeypatch):
    finished(counted, monkeypatch)
    facts = facts_file(counted)
    assert len(facts) == 5 * (5 * 4 + 2) and len({f["code"] for f in facts}) == 5
    assert {(f["quote"], f["url"], f["why"]) for f in facts} == {(QUOTE, "https://example.com/a", "доказано")}
    assert "check" not in facts[0]  # строк для человека нет: каждый ответ сверен агентом
    alter(counted / "results/answers.csv", "доказано", "проверено")
    assert any("answers.csv не совпадает" in p for p in run.check())


@pytest.mark.parametrize("fact, why, unclear", [("price", None, "1"), ("customers", pages.CLOSED, "1"),
                                                ("customers", None, "0")])
def test_unreadable_sites_are_not_an_empty_market(counted, monkeypatch, fact, why, unclear):
    """Пятый сервис назван, но цены не видно или сайт закрыт: в таблице он неясный, а не отсутствующий."""
    good = run.read_page

    def read_page(url, question):
        if question.get("product") == "Epsilon" and question["id"] == fact:
            return None, {"url": url, "problem": why or run.SILENT}
        return good(url, question)
    monkeypatch.setattr(run, "read_page", read_page)
    finished(counted, monkeypatch, control=0)
    rows = rows_of(counted, "industries")
    assert {(r["products"], r["named"], r["unclear"]) for r in rows} == {("4", "5", unclear)}


def test_control_shows_whether_known_products_were_found(counted, monkeypatch, capsys):
    """Контрольные отрасли показывают, что сбор узнаёт живой рынок."""
    alter(counted / "rules/countries/us.yaml", "product: EarthaPro", "product: Alpha")
    finished(counted, monkeypatch)
    capsys.readouterr()
    run.control()
    out = capsys.readouterr().out
    assert "собрано контрольных отраслей 3 из 3" in out and "с нужным числом сервисов 3, надо 2" in out
    assert "56173 сервисов 5, Alpha найден" in out and "ZenMaid НЕ найден" in out


@pytest.mark.parametrize("reply, good", [
    ({"products": []}, True), ({"products": [{"name": "A"}]}, False), ({"products": [1]}, False), ({}, False),
    ({"products": [{"name": "A", "customers": ["u"] * 3, "price": [], "small_team": [], "complaint": []}]}, False),
    ({"products": [{"name": "A", "customers": ["u"], "price": [], "small_team": [], "complaint": []}]}, True),
    ({"products": [{"name": "A", "customers": [], "price": [], "small_team": [], "complaint": []}] * 16}, False)])
def test_card_form(reply, good):
    task = run.rules(here=True)["products"]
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
    monkeypatch.setattr(agents, "launch", lambda *a: (out, ""))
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
    monkeypatch.setattr(agents, "launch", lambda *a: (out, "нет входа"))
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
    monkeypatch.setattr(agents, "launch", lambda *a: (lines(SEARCH, done, RESULT), ""))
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
    monkeypatch.setattr(agents, "launch", lambda *a: (lines(event, RESULT), ""))
    with pytest.raises(run.AgentFailed, match="не разобран"):
        run.agent("q", "", run.ANSWER, "m")


def test_agent_command(monkeypatch):
    """Без наших файлов и памяти, с журналом работы; инструменты только те, что даны."""
    seen = []
    monkeypatch.setattr(agents, "launch", lambda command, *a: seen.append(command[1:]) or (lines(RESULT), ""))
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
        agents.launch([str(tmp_path / "нет-такой-программы")], "", tmp_path, 5)


@pytest.mark.skipif(os.name == "nt", reason="в Windows потомка погибшей обёртки не найти")
def test_child_of_a_dead_wrapper_is_stopped(tmp_path):
    mark = tmp_path / "child-lived"
    child = f"import time, pathlib; time.sleep(3); pathlib.Path({str(mark)!r}).touch()"
    parent = f"import subprocess, sys; subprocess.Popen([sys.executable, '-c', {child!r}])"
    with pytest.raises(run.AgentFailed, match="не ответил"):
        agents.launch([sys.executable, "-c", parent], "", tmp_path, 1)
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
        agents.launch([sys.executable, "-c", parent], "", tmp_path, 1.5)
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
    assert [code for _, code, _ in run.cells()] == [second]
    assert [(f["code"], f["problem"]) for f in run.failures()] == [(first, "завис")]
    assert run.check() == []
    run.collect(1)
    assert first not in [code for _, code, _ in run.cells()]  # сбойная клетка ждёт в конце очереди
    run.collect(100)
    assert len(run.current_cells(run.rules())) == len(shortlisted()) * len(run.tasks(run.rules()))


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
    total = len(shortlisted()) * len(run.tasks(run.rules()))
    run.collect(6)
    assert (len(run.failures()), len(run.cells())) == (4, 2)
    assert f"осталось клеток: {total - 2}" in capsys.readouterr().out


def test_failed_cell_does_not_push_back_the_whole_industry(counted, monkeypatch):
    first = shortlisted()[0]
    questions = [q["id"] for q in run.tasks(run.rules())]
    run.append("evidence/failures.jsonl", json.dumps({"country": "us", "code": first, "question": questions[0]}))
    monkeypatch.setattr(run, "agent", fake_agent("unknown"))
    run.collect(5)  # четыре другие карточки и первый вопрос этой же отрасли
    assert ("us", first, questions[1]) in run.cells() and ("us", first, questions[0]) not in run.cells()


def test_failures_in_a_row_stop_the_run(counted, monkeypatch):
    calls = []

    def agent(*args):
        calls.append(args)
        raise run.AgentFailed("лимит исчерпан")
    monkeypatch.setattr(run, "agent", agent)
    with pytest.raises(run.Stop, match="лимит исчерпан"):
        run.collect(100)
    assert len(calls) == run.FAILURES_IN_A_ROW and run.cells() == {}
