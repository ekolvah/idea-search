"""Ловушки: судьям показывают страницу сервиса и спрашивают, сделан ли он для чужой отрасли. Верный ответ всегда «нет»."""
import json
import re

import pytest
from conftest import (HOME, QUOTE, RECHECKER, add, alter, empty_cells, merge, open_only, others, product, trace)
from test_table import edit, two_countries

import decide
import pages
import run

RULES = "rules/questions.yaml"
VERIFIER = "claude-sonnet-5-6"
BOTH = {VERIFIER, RECHECKER}
WANTED = 4
EVERY = 20  # столько пар дают четыре отрасли пробы, по два сервиса в каждой; две из них соседние


class Judges:
    """Сборщик находит в каждой отрасли свои сервисы: Alpha56172, Beta56172. Судья верно узнаёт отрасль сервиса.

    fooled — модели, которые верят ловушкам; label — только в этой стране; dead — сколько следующих страниц не откроется;
    lost — сколько следующих запусков судьи о ловушке сорвётся.
    """

    def __init__(self):
        self.names, self.fooled, self.label, self.quote = ("Alpha", "Beta"), set(), "", QUOTE
        self.dead = self.lost = self.collected = 0
        self.asked, self.read = [], []

    def agent(self, prompt, tools, schema, model):
        code = re.search(r"(\w+)\)\.\n", prompt)[1]
        if tools:
            self.collected += 1
            if "products" not in schema["properties"]:
                return {"answer": "yes", "urls": ["https://example.com/a"]}, trace()
            facts = [f["id"] for f in run.rules()["products"]["facts"]]
            return {"products": [{"name": n + code, **{f: [f"https://example.com/{n}{code}"] for f in facts}}
                                 for n in self.names]}, trace()
        about = re.search(r"Is (\w+) made for", prompt)
        if not about or about[1].endswith(code):
            return {"answer": "yes", "quote": QUOTE}, trace(searches=())
        self.asked.append((about[1], code, model, prompt))
        if self.lost:
            self.lost -= 1
            raise run.AgentFailed("агент сорвался", [trace(searches=())])
        fooled = model in self.fooled and prompt.startswith(self.label)
        return {"answer": "yes" if fooled else "no", "quote": self.quote}, trace(searches=())

    def page_text(self, url):
        self.read.append(url)
        if self.dead:
            self.dead -= 1
            raise run.Unreadable(pages.CLOSED, "код 403")
        return f"{QUOTE} {url.rsplit('/', 1)[1]}"

    def pairs(self):
        """Заданные ловушки по порядку: (сервис, чужая отрасль)."""
        return list(dict.fromkeys((name, code) for name, code, *_ in self.asked))


@pytest.fixture
def judges(counted, monkeypatch):
    """Проба собрана: три контрольные отрасли и одна из двух остальных, открыты обе."""
    fake = Judges()
    monkeypatch.setattr(run, "agent", fake.agent)
    monkeypatch.setattr(run, "page_text", fake.page_text)
    alter(counted / RULES, "traps:\n  value: 0", f"traps:\n  value: {WANTED}")
    open_only(counted, 2, probe=1)
    run.collect(4 * len(run.tasks(run.rules())))
    fake.read.clear()
    return fake


def records(project):
    return json.loads((project / "evidence/us/traps.json").read_text("utf8"))


def want(project, number, before=WANTED):
    alter(project / RULES, f"traps:\n  value: {before}", f"traps:\n  value: {number}")
    merge(project)


def steps():
    return run.next_steps(run.rules())


def spent(capsys):
    """Цена ответов и цена сбоев, как их показывает команда reasons."""
    capsys.readouterr()
    assert run.main(["reasons"]) == 0
    return [float(sum_) for sum_ in re.findall(r"\$([\d.]+)", capsys.readouterr().out)]


# ---------- правила ----------

REQUIRED = "required: true\n      ask: Is {product} made"


@pytest.mark.parametrize("number, allowed, customers, field", [
    (-1, 1, True, "traps.value"), (0, -1, True, "traps_allowed.value"), (4, 4, True, "traps_allowed.value"),
    (4, 1, False, "customers"), (0, 1, False, None)], ids=["number", "allowed", "all-allowed", "customers", "off"])
def test_trap_settings_are_validated(counted, capsys, number, allowed, customers, field):
    alter(counted / RULES, "traps:\n  value: 0", f"traps:\n  value: {number}")
    alter(counted / RULES, "traps_allowed:\n  value: 1", f"traps_allowed:\n  value: {allowed}")
    if not customers:
        alter(counted / RULES, REQUIRED, REQUIRED.replace("true", "false"))
    merge(counted)
    assert run.main(["table"]) == (1 if field else 0)
    shown = capsys.readouterr().err
    assert (RULES in shown and field in shown) if field else not shown


# ---------- отбор пар ----------

def test_trap_pairs():
    cards = {"56172": [product("Alpha"), product("Common"), product("Doubted", customers="unknown")],
             "56173": [product("Gamma", price="no")], "611": [product("Common Pro"), product("Epsilon")], "711": []}
    pairs = decide.trap_pairs(cards, "seed")
    assert {(p["product"], p["made_for"], p["asked_about"]) for p in pairs} == {
        ("Alpha", "56172", "611"), ("Alpha", "56172", "711"), ("Gamma", "56173", "611"), ("Gamma", "56173", "711"),
        ("Epsilon", "611", "56172"), ("Epsilon", "611", "56173"), ("Epsilon", "611", "711")}
    assert len(pairs) == 7 and {p["url"] for p in pairs} == {"https://example.com/customers"}
    assert len({p["product"] for p in pairs[:3]}) == 3  # сначала каждый сервис по разу
    assert decide.trap_pairs(dict(reversed(cards.items())), "seed") == pairs


# ---------- вопросы судьям ----------

def test_traps_ask_both_judges_blind(judges):
    assert run.main(["traps"]) == 0
    assert len(judges.asked) == 2 * WANTED and len({name for name, *_ in judges.asked}) == WANTED
    for (name, code, first, prompt), (*_, second, same_prompt) in zip(judges.asked[::2], judges.asked[1::2], strict=True):
        assert (first, second) == (VERIFIER, RECHECKER) and prompt == same_prompt
        assert re.sub(r"\D", "", name)[:2] != code[:2]
        assert f"{QUOTE} {name}" in prompt and "https://" not in prompt
    assert judges.read == [f"https://example.com/{name}" for name, _ in judges.pairs()]


def test_passed_traps_open_the_rest(judges, counted, capsys):
    assert others() == ["711"]
    before, _ = spent(capsys)
    assert run.main(["traps"]) == 0
    assert others() == ["711", "238"] and "Дальше: python run.py collect" in run.status()
    assert "ловушек задано 4 из 4, поверили: способ 0 (предел 1), проверяющий 0, сверяющий 0" in run.status()
    assert spent(capsys) == [before + 2 * WANTED * 0.5, 0] and run.check() == []
    assert {(country, code) for country, code, _ in run.cells()} == {("us", c) for c in ("56172", "56173", "611", "711")}


@pytest.mark.parametrize("quote", [QUOTE, "words that are not on this page"], ids=["quote", "no-quote"])
def test_failed_traps_stop_the_collection(judges, counted, capsys, quote):
    judges.fooled, judges.quote = BOTH, quote
    assert run.main(["traps"]) == 1
    assert len(judges.pairs()) == 2  # предел 1 превышен, остальные не задаём
    shown = capsys.readouterr()
    assert shown.out.count(quote) >= 4 and "способ поверил ловушкам 2 из 2, предел 1" in shown.err
    assert "чиним способ" in run.status() and "открыть следующие" not in run.status() and others() == ["711"]
    asked, collected = len(judges.asked), judges.collected
    assert run.main(["collect"]) == 1 and run.main(["traps"]) == 1
    assert (len(judges.asked), judges.collected) == (asked, collected) and empty_cells() == set()
    assert run.check() == []


@pytest.mark.parametrize("model, shown", [(VERIFIER, "проверяющий 4, сверяющий 0"), (RECHECKER, "проверяющий 0, сверяющий 4")],
                         ids=["verifier", "rechecker"])
def test_one_believing_judge_is_only_counted(judges, model, shown):
    judges.fooled = {model}
    assert run.main(["traps"]) == 0
    assert f"способ 0 (предел 1), {shown}" in run.status() and others() == ["711", "238"]


def test_traps_of_one_country_do_not_stop_another(project, monkeypatch, capsys):
    two_countries(project, monkeypatch)
    alter(project / RULES, "traps:\n  value: 0", f"traps:\n  value: {WANTED}")
    merge(project)
    fake = Judges()
    monkeypatch.setattr(run, "agent", fake.agent)
    monkeypatch.setattr(run, "page_text", fake.page_text)
    run.collect(100)
    fake.fooled, fake.label = BOTH, "Canada"
    assert run.main(["traps"]) == 1
    assert "ca: способ поверил ловушкам" in capsys.readouterr().err
    assert len(records(project)) == WANTED and "us: способ" not in run.status()


# ---------- прерывания и сбои ----------

def test_interrupted_traps_continue(judges, counted, monkeypatch):
    def interrupted(url):
        if len(judges.read) == 2:
            raise KeyboardInterrupt
        return judges.page_text(url)
    monkeypatch.setattr(run, "page_text", interrupted)
    with pytest.raises(KeyboardInterrupt):
        run.main(["traps"])
    assert len(records(counted)) == 2 and run.check() == [] and "Дальше: python run.py traps" in run.status()
    monkeypatch.setattr(run, "page_text", judges.page_text)
    assert run.main(["traps"]) == 0
    assert len(judges.asked) == 2 * WANTED and len({name for name, *_ in judges.asked}) == WANTED


def test_unreadable_page_takes_the_next_trap(judges, counted):
    judges.dead = 1
    assert run.main(["traps"]) == 0
    first, *rest = records(counted)
    assert first["page"]["problem"] == pages.CLOSED and len(rest) == WANTED and "ловушек задано 4 из 4" in run.status()
    want(counted, EVERY)
    assert run.main(["traps"]) == 0  # остальные пары кончились, и страницу пробуем снова
    assert len(records(counted)) == EVERY and not any("problem" in t["page"] for t in records(counted))
    assert (first["product"], first["asked_about"]) == judges.pairs()[-1]


def test_failed_judge_is_recorded(judges, counted, capsys):
    before, _ = spent(capsys)
    waiting = list(run.unfilled(run.rules(), {}, run.trials(run.rules(), {})))
    judges.lost = 2
    assert run.main(["traps"]) == 0
    failure, = run.failures()
    name, code = judges.pairs()[0]
    assert (failure["country"], failure["code"], failure["question"]) == ("us", code, "traps")
    assert name in failure["problem"] and "проверяющий" in failure["problem"] and len(failure["spent"]) == 2
    assert (name, code) not in [(t["product"], t["asked_about"]) for t in records(counted)]
    assert spent(capsys) == [before + 2 * WANTED * 0.5, 1]
    assert list(run.unfilled(run.rules(), {}, run.trials(run.rules(), {}))) == waiting


@pytest.mark.parametrize("lost", [{"dead": 99}, {"lost": 99}, {"dead": 1, "lost": 99}], ids=["pages", "judges", "mixed"])
def test_lost_network_stops_traps(judges, counted, capsys, lost):
    vars(judges).update(lost)
    assert run.main(["traps"]) == 1
    assert "сбоев подряд: 3" in capsys.readouterr().err and len(judges.read) == 3
    assert "ловушек задано 0 из 4" in run.status() and "Дальше: python run.py traps" in run.status()
    vars(judges).update(dead=0, lost=0)
    assert run.main(["traps"]) == 0 and run.check() == []


def test_not_enough_traps(judges, counted, capsys):
    want(counted, 30)
    alter(counted / RULES, "searches: 20", "searches: 19")
    merge(counted)  # карточки устарели: есть пустые клетки, новые карточки могут дать пары
    assert run.main(["table"]) == 0
    assert run.main(["traps"]) == 1
    assert "Дальше: python run.py collect" in capsys.readouterr().err and "Дальше: python run.py collect" in run.status()
    assert run.main(["collect", "100"]) == 0
    assert run.main(["traps"]) == 1
    for shown in (capsys.readouterr().err, run.status()):
        assert "ловушек 20, надо 30" in shown and "`" not in shown
        assert all(word in shown for word in ("probe", "open", "traps меньше", "rules/countries/us.yaml"))
    assert others() == ["711"]
    alter(counted / RULES, "probe:\n  value: 1", "probe:\n  value: 2")
    merge(counted)
    run.collect(100)
    assert others() == ["711", "238"] and "Дальше: python run.py traps" in run.status()
    assert run.main(["traps"]) == 0 and "выбирает человек" in run.status()


# ---------- что устаревает ----------

def passed(project):
    assert run.main(["traps"]) == 0
    return {(t["product"], t["asked_about"]) for t in records(project)}


@pytest.mark.parametrize("change", ["model", "question", "method", "pairs"])
def test_changed_judge_expires_traps(judges, counted, monkeypatch, change):
    passed(counted)
    answers = run.current_cells(run.rules())
    if change == "model":
        alter(counted / RULES, f"value: {RECHECKER}", "value: claude-fable-5-2")
    elif change == "question":
        alter(counted / RULES, "names at most five other industries", "names at most four other industries")
    else:
        name = {"method": "METHOD_VERSION", "pairs": "TRAPS_VERSION"}[change]
        monkeypatch.setattr(run, name, getattr(run, name) + 1)
    merge(counted)
    # сменился вопрос о сервисах — ответы на остальные вопросы остаются в силе
    alive = {"pairs": answers, "question": {k: c for k, c in answers.items() if k[2] != "products"}}
    assert run.current_cells(run.rules()) == alive.get(change, {})
    assert others() == ["711"] and "ловушек задано 0 из 4" in steps() and "Дальше: python run.py traps" in steps()
    judges.asked.clear()
    run.traps()  # по уже записанным карточкам, до новой пробы
    assert len(judges.pairs()) == len(records(counted)) == WANTED and "ловушек задано 4 из 4" in steps()


def test_industry_outside_the_list_is_skipped(judges, counted, monkeypatch):
    want(counted, EVERY)
    passed(counted)
    inner = run.universe
    monkeypatch.setattr(run, "universe", lambda agreed: [r for r in inner(agreed) if r["code"] != "711"])
    assert "ловушек задано 8 из 20" in steps()  # три контрольные отрасли, две из них соседние
    want(counted, 9, EVERY)
    judges.asked.clear()
    with pytest.raises(run.Stop, match="python run.py collect"):
        run.traps()
    assert judges.asked == [] and {"711"}.isdisjoint(code for _, code, _ in run.current_cells(run.rules()))
    run.collect(100)  # открылась следующая отрасль, её карточка даёт новые пары
    run.traps()
    assert not any("711" in (t["made_for"], t["asked_about"]) for t in records(counted))


def test_added_industry_makes_no_traps(judges, counted):
    add(counted, "AGENTS")
    merge(counted)
    assert run.main(["traps"]) == 0
    run.collect(len(empty_cells()))  # открыты вторая отрасль очереди и вписанная
    assert ("us", "AGENTS", "products") in run.current_cells(run.rules())
    want(counted, 100)
    agreed = run.rules()
    left = run.new_traps("us", agreed, run.asked_traps(agreed)["us"])
    assert left and not any("AGENTS" in (t["made_for"], t["asked_about"]) for t in left)


def test_recollected_cards_keep_traps(judges, counted):
    before = passed(counted)
    alter(counted / RULES, "searches: 20", "searches: 19")
    merge(counted)
    judges.names = ("Gamma", "Delta")
    run.collect(100)
    assert not before & {(p["name"], code) for (_, code, q), c in run.cells().items() if q == "products" for p in c["products"]}
    assert "ловушек задано 4 из 4" in run.status() and others() == ["711", "238"] and "выбирает человек" in run.status()


def test_edited_trap_record_is_reported(judges, counted):
    passed(counted)
    path = counted / "evidence/us/traps.json"
    kept = records(counted)
    run.write_json(path, kept[1:])
    assert run.check() == ["ответ us/traps записан не программой"]
    path.unlink()
    assert run.check() == ["ответ us/traps удалён"]


# ---------- что дальше ----------

def test_status_asks_for_traps(judges, counted):
    assert "ловушек задано 0 из 4" in run.status() and "Дальше: python run.py traps" in run.status()
    edit(counted, "us", lambda rule: rule["open"].update(value=1))
    alter(counted / RULES, "searches: 20", "searches: 19")
    merge(counted)
    assert empty_cells() and "Дальше: python run.py traps" in steps()  # раньше пустых клеток
    alter(counted / RULES, "searches: 19", "searches: 20")
    edit(counted, "us", lambda rule: rule["open"].update(value=2))
    alter(counted / RULES, "probe:\n  value: 1", "probe:\n  value: 2")
    merge(counted)
    run.collect(100)
    assert empty_cells() == set() and len(run.current_cells(run.rules())) == 5 * len(run.tasks(run.rules()))
    assert "Дальше: python run.py traps" in run.status() and "выбирает человек" not in run.status()


# ---------- прежнее не меняется ----------

def test_answer_version_is_unchanged(monkeypatch):
    """Метка ответа считается так же, как у уже собранных: иначе они все устареют. Меняешь её нарочно — поправь и значения."""
    monkeypatch.setattr(run, "METHOD_VERSION", 2)
    row = {"label": "US", "classification": "NAICS", "code": "1", "title": "Trade", "search_sites": "Anywhere."}
    question = {"id": "one", "ask": "Is it?", "yes": "it is", "no": "it is not", "why": "для человека"}
    card = {"id": "products", "ask": "Which?", "max": 2, "searches": 3, "facts": [{**question, "required": True}]}
    agreed = {name: {"value": name} for name in ("model", "recheck_model", "searches_per_cell")}
    assert [run.version(row, task, agreed) for task in (question, card)] == [
        "2ba60eba093cd31517b539bd1226e12e77a6bb0e7e65762f5eedf070f28b8c6a",  # pragma: allowlist secret
        "b633895743239b49dbe30d52ec16af7929b44f67f6d7f294d8523c93bef41f48"]  # pragma: allowlist secret


def test_every_program_file_is_listed():
    """Файл не из списка действовал бы без одобрения человека."""
    assert sorted(run.PROGRAM) == sorted(path.name for path in HOME.glob("*.py"))
