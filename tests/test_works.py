"""Этап 4: работы внутри выбранной отрасли. Проход за запуск, одна работа — одна строка, без доказательства — «неизвестно»."""
import re

import pytest
import yaml
from conftest import choose, empty_cells, finished, merge, open_only, others, rows_of, trace
from test_table import second_country

import run
import works

QUOTE = "firms pay $300 for this work and spend 5 hours on it"
VAGUE = "firms spend a lot of money and time on this work"
FACTS = ("pays", "time")
FIVE = ("Sending invoices", "Booking visits", "Training cleaners", "Ordering supplies", "Washing cloths")


class Crew:
    """Агенты по сценарию. passes — что сборщик назовёт в каждом проходе: работа -> факты, для которых он нашёл страницы.
    same — новое имя -> известное: так ответит сопоставитель. broken — роль, у которой каждый запуск сорвётся."""

    def __init__(self, *passes, same=(), broken=None, quote=QUOTE):
        self.passes, self.same, self.broken, self.quote, self.asked = list(passes), dict(same), broken, quote, []

    def __call__(self, prompt, tools, schema, model):
        role = "сборщик" if tools else "судья" if "quote" in schema["properties"] else "сопоставитель"
        self.asked.append((role, prompt))
        if role == self.broken:
            raise run.AgentFailed("обрыв", [trace(searches=())])
        if role == "сборщик":
            return {"works": [{"name": name, **{f: [f"https://example.com/{f}"] if f in found else [] for f in FACTS}}
                              for name, found in self.passes.pop(0).items()]}, trace()
        if role == "судья":
            return {"answer": "yes", "quote": self.quote}, trace(searches=())
        listed = {key: name for key, name in re.findall(r"(?m)^([KN]\d+)\. (.+)$", prompt)}
        known = {name: key for key, name in listed.items() if key[0] == "K"}
        return {key: known.get(self.same.get(name), "new") for key, name in listed.items() if key[0] == "N"}, trace(searches=())

    def prompts(self, role):
        return [prompt for who, prompt in self.asked if who == role]


def hire(monkeypatch, *passes, **how):
    crew = Crew(*passes, **how)
    monkeypatch.setattr(run, "agent", crew)
    monkeypatch.setattr(run, "page_text", lambda url: f"They say {crew.quote}. Bye.")
    return crew


@pytest.fixture
def chosen(counted, monkeypatch):
    """Все отрасли собраны, выбрана 56172: она прошла все фильтры."""
    finished(counted, monkeypatch)
    choose(counted, "56172")
    merge(counted)
    return counted


def collected(monkeypatch, *passes, **how):
    """Собрать столько проходов, сколько дано сборщику."""
    crew = hire(monkeypatch, *passes, **how)
    for _ in passes:
        assert run.main(["works"]) == 0
    return crew


def proven(*names):
    return dict.fromkeys(names, FACTS)


def edit(project, change):
    """Правка раздела works, попавшая в main."""
    path = project / "rules/questions.yaml"
    rules = yaml.safe_load(path.read_text("utf8"))
    change(rules)
    path.write_text(yaml.safe_dump(rules, allow_unicode=True), "utf8", newline="\n")
    merge(project)


def current():
    """Действующие проходы отрасли 56172."""
    return [cell["question"] for cell in run.current_passes(run.rules()).get(("us", "56172"), [])]


# ---------- правила ----------

@pytest.mark.parametrize("change, shown", [
    (lambda r: r.pop("works"), "works.max"),
    (lambda r: r["works"].pop("searches"), "works.searches"),
    (lambda r: r["works"].update(max=0), "works.max"),
    (lambda r: r["works"].update(searches=0), "works.searches"),
    (lambda r: r["works"]["least"].update(value=0), "works.least.value"),
    (lambda r: r["works"]["new_allowed"].update(value=-1), "works.new_allowed.value"),
    (lambda r: r["works"]["new_allowed"].update(value=101), "works.new_allowed.value"),
    (lambda r: r["works"].update(passes=r["works"]["passes"][:1]), "works.passes"),
    (lambda r: r["works"]["passes"][1].pop("why"), "why"),
    (lambda r: r["works"]["passes"][1].update(id="day"), "day"),
    (lambda r: r["works"]["passes"][1].update(id="../day"), "../day"),
    (lambda r: r["works"]["passes"][1].update(ask=r["works"]["passes"][0]["ask"]), "ask"),
    (lambda r: r["works"]["facts"][1].update(id="pays"), "pays"),
    (lambda r: r["works"]["facts"][1].update(id="work"), "work"),
    (lambda r: r["works"]["facts"][1].pop("quote_has"), "quote_has"),
    (lambda r: r["works"]["facts"][1].update(quote_has="(\\d"), "quote_has"),
    (lambda r: r["works"]["facts"][1].update(ask="How long?"), "{work}"),
])
def test_work_rules_are_validated(counted, capsys, change, shown):
    edit(counted, change)
    assert run.main(["table"]) == 1
    told = capsys.readouterr().err
    assert "rules/questions.yaml" in told and "works" in told and shown in told


@pytest.mark.parametrize("written, field", [("{why: проверка}", "code"), ('{code: "56172"}', "why"),
                                            ("{code: 56172, why: проверка}", "code"), ("", "code")])
def test_chosen_is_validated(counted, capsys, written, field):
    path = counted / "rules/countries/us.yaml"
    path.write_text(f"{path.read_text('utf8')}\nchosen: {written}\n", "utf8", newline="\n")
    merge(counted)
    assert run.main(["table"]) == 1
    told = capsys.readouterr().err
    assert "rules/countries/us.yaml, chosen" in told and field in told


def test_chosen_code_must_be_listed(counted):
    choose(counted, "56172")
    assert run.check() == []
    choose(counted, "99999")
    assert any("us" in problem and "99999" in problem for problem in run.check())


# ---------- выбранная отрасль ----------

@pytest.mark.parametrize("number", [1, 3])
def test_status_names_the_chosen_industry(counted, monkeypatch, number):
    open_only(counted, number)
    choose(counted, "56172")
    merge(counted)
    assert "python run.py collect" in run.status() and "run.py works" not in run.status()  # проба ещё не принята
    finished(counted, monkeypatch)
    shown = run.status()
    assert "56172" in shown and "Cleaning" in shown and "Дальше: python run.py works" in shown
    assert "открыть следующие" not in shown and "выбирает человек" not in shown


UNUSABLE = [("99999", "нет в списке"), ("238", "not_shrinking"), ("711", "enough_firms"), ("closed", "не собрана")]


def choose_unusable(project, monkeypatch, code):
    """Собрать пробу и выбрать отрасль, для которой работы собирать нельзя. closed — ещё не открытая."""
    open_only(project, 3 if code in ("238", "711") else 1)
    finished(project, monkeypatch)
    if code == "closed":
        code = next(c for c in ("238", "711") if c not in others())
    choose(project, code)
    merge(project)
    return code


@pytest.mark.parametrize("code, why", UNUSABLE)
def test_unusable_choice_is_visible(counted, monkeypatch, code, why):
    code = choose_unusable(counted, monkeypatch, code)
    shown = run.status()
    assert code in shown and why in shown
    assert "run.py works" not in shown and "открыть следующие" not in shown


@pytest.mark.parametrize("code, why", [*UNUSABLE, (None, "chosen"), ("early", "run.py collect")])
def test_collection_needs_a_usable_industry(counted, monkeypatch, capsys, code, why):
    if code == "early":  # проба не собрана
        choose(counted, "56172")
        merge(counted)
    else:
        choose_unusable(counted, monkeypatch, code)
    crew = hire(monkeypatch, proven(*FIVE))
    assert run.main(["works"]) == 1
    assert why in capsys.readouterr().err
    assert crew.asked == []


# ---------- проход ----------

def price(capsys):
    """Цена всех действующих ответов, как её печатает reasons."""
    capsys.readouterr()
    assert run.main(["reasons"]) == 0
    return float(re.search(r"цена: \$([\d.]+)", capsys.readouterr().out)[1])


def test_one_pass_per_run(chosen, monkeypatch, capsys):
    before = price(capsys)
    collected(monkeypatch, {"Sending invoices": ["pays"]})
    shown = capsys.readouterr().out
    assert "us/56172/works/day" in shown and "$1.50" in shown and "Дальше: python run.py works" in shown
    assert [path.name for path in (chosen / "evidence/us/56172/works").iterdir()] == ["day.json"]
    assert "us/56172/works/day.json" in run.store().sent[-1]
    assert run.check() == []
    assert round(price(capsys) - before, 2) == 1.5


def test_country_without_a_choice_is_skipped(chosen, monkeypatch):
    """Во второй стране отрасль ещё не выбрана: первой это не мешает."""
    second_country(chosen, monkeypatch)
    path = chosen / "rules/countries/ca.yaml"
    rule = yaml.safe_load(path.read_text("utf8"))
    del rule["chosen"]
    path.write_text(yaml.safe_dump(rule, allow_unicode=True), "utf8", newline="\n")
    merge(chosen)
    assert run.main(["load"]) == 0
    collected(monkeypatch, proven("Sending invoices"))
    assert current() == ["day"]


def test_too_many_searches_are_visible(chosen, monkeypatch, capsys):
    edit(chosen, lambda r: r["works"].update(searches=1))
    crew = hire(monkeypatch, proven("Sending invoices"))
    monkeypatch.setattr(run, "agent", lambda *asked: (crew(*asked)[0], trace(searches=(True, True))))
    assert run.main(["works"]) == 0
    assert "поисков больше предела" in capsys.readouterr().out
    assert run.main(["reasons"]) == 0
    assert "поисков больше предела в клетках: 1" in capsys.readouterr().out


@pytest.mark.parametrize("passes, why", [
    ([proven(*FIVE)] * 2, "достаточно"),
    ([proven(*(f"Work {kind}{n}" for n in range(5))) for kind in "abc"], "works.passes")])
def test_enough_passes_stop(chosen, monkeypatch, capsys, passes, why):
    crew = collected(monkeypatch, *passes)
    asked = len(crew.asked)
    capsys.readouterr()
    assert run.main(["works"]) == 0
    assert why in capsys.readouterr().out and why in run.status()
    assert len(crew.asked) == asked


@pytest.mark.parametrize("role, spent, named", [("сборщик", 0.5, ""), ("сопоставитель", 1.0, "сопоставитель"),
                                               ("судья", 2.0, "проверяющий")])
def test_failed_pass_is_recorded(chosen, monkeypatch, capsys, role, spent, named):
    collected(monkeypatch, proven("Sending invoices"))
    hire(monkeypatch, proven("Booking visits"), broken=role)
    assert run.main(["works"]) == 1
    assert "обрыв" in capsys.readouterr().err
    lost = run.failures()[-1]
    assert (lost["country"], lost["code"], lost["question"]) == ("us", "56172", "works/money")
    assert sum(t["cost_usd"] for t in lost["spent"]) == spent
    assert named in lost["problem"]
    assert current() == ["day"] and "failures.jsonl" in run.store().sent[-1]
    hire(monkeypatch, proven("Booking visits"))
    assert run.main(["works"]) == 0
    assert current() == ["day", "money"]


def test_task_differs_only_by_industry(counted):
    agreed = run.rules()
    one, two = (run.industry(run.listed(agreed)["us", code]) for code in ("56172", "711"))
    texts = [works.task_text(one, agreed["works"], step) for step in agreed["works"]["passes"]]
    assert [works.task_text(two, agreed["works"], step) for step in agreed["works"]["passes"]] == [
        text.replace(one, two) for text in texts]
    assert len({*texts}) == len(texts) and all(text.count(one) == 1 for text in texts)


# ---------- одна работа — одна строка ----------

def test_matched_work_is_one_row(chosen, monkeypatch):
    crew = collected(monkeypatch, {"Sending invoices": ["pays"]}, {"Billing customers": ["time"], "Booking visits": []},
                     same={"Billing customers": "Sending invoices"})
    first, other = rows_of(chosen, "works")
    assert (first["work"], first["other_names"], first["passes"]) == ("Sending invoices", "Billing customers", "day, money")
    assert (first["pays"], first["time"]) == ("yes", "yes")
    assert (other["work"], other["passes"]) == ("Booking visits", "money")
    assert "Sending invoices" not in crew.prompts("сборщик")[1]
    assert "Sending invoices" in crew.prompts("судья")[-1] and "Billing customers" not in crew.prompts("судья")[-1]


def test_equal_names_need_no_model(chosen, monkeypatch):
    crew = collected(monkeypatch, {"Sending invoices": ["pays"], "sending-invoices": ["time"]}, {"Sending  INVOICES!": []})
    (row,) = rows_of(chosen, "works")
    assert (row["work"], row["pays"], row["time"], row["passes"]) == ("Sending invoices", "yes", "yes", "day, money")
    assert crew.prompts("сопоставитель") == []


def test_proven_fact_is_not_asked_again(chosen, monkeypatch):
    crew = collected(monkeypatch, {"Sending invoices": ["pays"]}, proven("Sending invoices"))
    asked = crew.prompts("судья")
    assert len(asked) == 4  # каждый факт — проверяющий и сверяющий, один раз
    assert ["How much time" in prompt for prompt in asked] == [False, False, True, True]


def test_quote_without_a_number_proves_nothing(chosen, monkeypatch):
    collected(monkeypatch, proven("Sending invoices"), quote=VAGUE)
    (row,) = rows_of(chosen, "works")
    assert (row["confirmed"], row["pays"], row["time"]) == ("unknown", "unknown", "unknown")
    assert row["pays_why"] == row["time_why"] == "в цитате нет числа"


# ---------- когда проход устарел ----------

def test_changed_task_expires_its_pass(chosen, monkeypatch):
    collected(monkeypatch, proven(*FIVE), proven(*FIVE))
    assert current() == ["day", "money"]
    edit(chosen, lambda r: r["works"]["passes"][1].update(ask="Which tasks cost most?"))
    assert current() == ["day"]
    edit(chosen, lambda r: r["works"]["passes"][0].update(why="Другое пояснение"))
    assert current() == ["day"]
    edit(chosen, lambda r: r["works"]["passes"][0].update(ask="Which tasks repeat?"))
    assert current() == []


@pytest.mark.parametrize("again, left", [(proven(*FIVE), ["day", "money"]), (proven("Ironing"), ["day"]),
                                         (dict.fromkeys(FIVE, ["pays"]), ["day"])])
def test_recollected_pass_expires_the_next(chosen, monkeypatch, again, left):
    collected(monkeypatch, proven(*FIVE), proven(*FIVE))
    edit(chosen, lambda r: r["works"]["passes"][0].update(ask="Which tasks repeat?"))
    collected(monkeypatch, again)
    assert current() == left


def test_industry_answers_stay(chosen, monkeypatch):
    before = run.current_cells(run.rules())
    edit(chosen, lambda r: r["works"].update(max=3, passes=r["works"]["passes"][1:]))
    assert run.current_cells(run.rules()) == before and empty_cells() == set()


def undeclared():
    """Что решить автору, если код этапа 4 изменён, а запись о нём прежняя. Пусто — решение записано."""
    now = run.works_source()
    return "" if now == run.WORKS_SOURCE else (
        f"Код этапа 4 изменён. Ответы от этого меняются — подними WORKS_VERSION и поставь WORKS_SOURCE = {now}. "
        "Не меняются — поставь только WORKS_SOURCE и объясни в описании PR, почему ответы прежние.")


def test_work_method_edit_is_declared(chosen, monkeypatch):
    assert not undeclared(), undeclared()
    collected(monkeypatch, proven(*FIVE))
    monkeypatch.setattr(run, "WORKS_VERSION", run.WORKS_VERSION + 1)
    assert current() == []
    monkeypatch.setattr(run, "WORKS_STEPS", (*run.WORKS_STEPS[:-1], merge))
    assert "подними WORKS_VERSION" in undeclared()


# ---------- полнота ----------

def fact(answer):
    return {"answer": answer, "pages": [], "verifier": None, "recheck": None}


def cell(name, known="", new="", unproven=""):
    """Записанный проход: известные работы, новые доказанные и новые без доказательства — по букве на работу."""
    return {"question": name, "at": "2026-12-27", "works": [
        *({"name": w, "names": [w], "known": w, "facts": {}} for w in known),
        *({"name": w, "names": [w], "known": None, "facts": {"pays": fact("yes")}} for w in new),
        *({"name": w, "names": [w], "known": None, "facts": {"pays": fact("unknown")}} for w in unproven)]}


LATE = {"question": "money", "at": "2026-12-27", "works": [  # x названа раньше, но доказана только сейчас
    *({"name": w, "names": [w], "known": w, "facts": {}} for w in "abcd"),
    *({"name": w, "names": [w], "known": w, "facts": {"pays": fact("yes")}} for w in "xy")]}
MORE = "Дальше: python run.py works"


@pytest.mark.parametrize("done, expected, absent", [
    ([], [MORE], ["достаточно"]),
    ([cell("day", new="abcde")], [MORE], ["достаточно"]),
    ([cell("day", new="abcd"), cell("money", known="abcd", new="e", unproven="fg")],
     ["новых 1 из 5", "предел 25%", "без доказательства: 2", "достаточно", "следующего этапа ещё нет"], [MORE]),
    ([cell("day", new="abcdef"), cell("money", known="abcdef", new="gh")], ["новых 2 из 8", "достаточно"], [MORE]),
    ([cell("day", new="abc"), cell("money", known="abc", new="de")], ["новых 2 из 5", MORE], ["достаточно"]),
    ([cell("day", new="abcd", unproven="xy"), LATE], ["новых 2 из 6", MORE], ["достаточно"]),
    ([cell("day", new="abcd"), cell("money", known="abcd")], ["полнота неизвестна", MORE], ["достаточно"]),
    ([cell("day", new="abc"), cell("money", new="defgh"), cell("pain", new="ijklm")],
     ["новых 5 из 5", "PR", "works.passes"], [MORE, "достаточно"]),
    ([cell("day", new="abc"), cell("money"), cell("pain")], ["полнота неизвестна", "works.passes"], [MORE, "достаточно"]),
])
def test_completeness(project, done, expected, absent):
    merge(project)
    shown = works.next_step(run.rules()["works"], done)
    assert [text for text in expected if text not in shown] == [] and [text for text in absent if text in shown] == [], shown


# ---------- таблица ----------

def test_every_named_work_is_in_the_table(chosen, monkeypatch):
    collected(monkeypatch, {"Sending invoices": ["time"], "Booking visits": []}, {"Training cleaners": ["pays"]})
    rows = {row["work"]: row for row in rows_of(chosen, "works")}
    assert {name: (r["confirmed"], r["pays"], r["time"]) for name, r in rows.items()} == {
        "Sending invoices": ("yes", "unknown", "yes"), "Booking visits": ("unknown", "unknown", "unknown"),
        "Training cleaners": ("yes", "yes", "unknown")}
    row = rows["Sending invoices"]
    assert (row["country"], row["code"], row["industry"], row["passes"]) == ("us", "56172", "Cleaning", "day")
    assert (row["time_why"], row["time_quote"], row["time_url"]) == ("доказано", QUOTE, "https://example.com/time")
    assert all(r[f"{f}_why"] for r in rows.values() for f in FACTS)


def test_empty_work_table_has_a_header(counted):
    assert rows_of(counted, "works") == []
    header = (counted / "results/works.csv").read_text("utf8").strip().split(",")
    assert header[:5] == ["country", "code", "industry", "work", "confirmed"]
    assert {row["column"] for row in rows_of(counted, "work_columns")} == {*header}


def test_edited_work_answer_is_reported(chosen, monkeypatch):
    collected(monkeypatch, {"Sending invoices": []})
    path = chosen / "evidence/us/56172/works/day.json"
    path.write_text(path.read_text("utf8").replace('"answer": "unknown"', '"answer": "yes"'), "utf8", newline="\n")
    assert "ответ us/56172/works/day записан не программой" in run.check()
    run.append("evidence/ledger.txt", f"{run.sha(path.read_bytes())} us/56172/works/day")
    assert "ответ us/56172/works/day не следует из доказательств" in run.check()


def test_work_column_needs_an_origin(counted, monkeypatch, capsys):
    real = works.columns
    monkeypatch.setattr(works, "columns", lambda agreed: [c for c in real(agreed) if c["column"] != "other_names"])
    assert run.main(["table"]) == 1
    assert "other_names" in capsys.readouterr().err
