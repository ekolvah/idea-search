"""Этап 5: стопы и доводы против. Останавливает только доказанное «нет», доводы взвешивает человек."""
import re

import pytest
import yaml
from conftest import FIVE, QUOTE, WORK_QUOTE, choose, collected, edit, finished, merge, open_only, others, proven, rows_of, trace
from test_table import second_country

import run
import stops

STOPS, AGAINST = ("scales", "no_licence", "repeats", "seen"), ("by_assistant", "free_way", "closed")
LEFT = "Осталось ответов на стопы: {}, доводов против — до {}"
MORE = "Дальше: python run.py stops"


class Panel:
    """Агенты, которые отвечают по работе и вопросу. said — (работа, вопрос) или вопрос -> ответ, иначе «да».
    broken — пары, на которых сборщик сорвётся. asked — кого и о чём спросили, по порядку запусков сборщика."""

    def __init__(self, said=(), broken=()):
        self.said, self.broken, self.asked, self.prompts = dict(said), broken, [], []

    def answer(self):
        work, question = self.asked[-1]
        return self.said.get((work, question), self.said.get(question, "yes"))

    def __call__(self, prompt, tools, schema, model):
        if tools:
            rules = yaml.safe_load((run.ROOT / "rules/questions.yaml").read_text("utf8"))
            self.asked.append(next(
                ((work, q["id"]) for section in ("stops", "against") for q in rules[section] for work in FIVE
                 if q["ask"].replace("{work}", work) in prompt), ("?", "?")))
            self.prompts.append(prompt)
            if self.asked[-1] in self.broken:
                raise run.AgentFailed("обрыв", [trace(searches=())])
            said = self.answer()
            return {"answer": "yes" if said == "disputed" else said, "urls": ["https://example.com/a"]}, trace()
        said = self.answer()
        if said == "disputed":
            said = "no" if model == run.rules()["recheck_model"]["value"] else "yes"
        return {"answer": said, "quote": QUOTE}, trace(searches=())


def seat(monkeypatch, said=(), broken=()):
    panel = Panel(said, broken)
    monkeypatch.setattr(run, "agent", panel)
    monkeypatch.setattr(run, "page_text", lambda url: f"They say {QUOTE}. Bye.")
    return panel


@pytest.fixture
def listed(chosen, monkeypatch):
    """Работ собрано достаточно: второй проход подтвердил те же пять."""
    collected(monkeypatch, proven(*FIVE), proven(*FIVE))
    return chosen


def outcomes(project):
    return {row["work"]: row["outcome"] for row in rows_of(project, "works")}


# ---------- правила ----------

@pytest.mark.parametrize("change, shown", [
    (lambda r: r.pop("stops"), "stops"),
    (lambda r: r.pop("against"), "against"),
    (lambda r: r.update(stops=[]), "stops"),
    (lambda r: r["stops"][0].pop("no"), "questions.yaml, stops: нет поля no у scales"),
    (lambda r: r["against"][0].pop("yes"), "questions.yaml, against: нет поля yes у by_assistant"),
    (lambda r: r["stops"][0].update(ask="Can it be done?"), "{work}"),
    (lambda r: r["against"][0].update(ask="Can it be done?"), "{work}"),
    (lambda r: r["stops"][0].update(id="Два слова"), "Два слова"),
    (lambda r: r["stops"][1].update(id="scales"), "scales"),
    (lambda r: r["against"][0].update(id="scales"), "scales"),
    (lambda r: r["stops"][0].update(id="pays"), "pays"),
    (lambda r: r["against"][0].update(id="outcome"), "outcome"),
    (lambda r: r["stops"][0].update(id="work"), "work")])
def test_stop_rules_are_validated(counted, capsys, change, shown):
    edit(counted, change)
    capsys.readouterr()
    assert run.main(["table"]) == 1
    error = capsys.readouterr().err
    assert "rules/questions.yaml" in error and shown in error


# ---------- кого спрашиваем ----------

def test_question_differs_only_by_work(listed, monkeypatch):
    panel = seat(monkeypatch)
    assert run.main(["stops", "20"]) == 0
    texts = dict(zip(panel.asked, panel.prompts, strict=True))
    one, two = FIVE[:2]
    for stop in STOPS:
        assert one in texts[one, stop] and texts[one, stop].replace(one, two) == texts[two, stop]


def test_unconfirmed_work_is_not_asked(chosen, monkeypatch):
    collected(monkeypatch, proven(*FIVE) | {"Ironing": []}, proven(*FIVE))
    assert LEFT.format(20, 15) in run.status()
    seat(monkeypatch)
    assert run.main(["stops"]) == 0
    rows = {row["work"]: row for row in rows_of(chosen, "works")}
    assert len(rows) == 6 and rows["Ironing"]["confirmed"] == "unknown"
    assert rows["Ironing"]["outcome"] == rows["Ironing"]["scales"] == ""


def test_stops_need_enough_works(chosen, monkeypatch, capsys):
    collected(monkeypatch, proven(*FIVE))
    panel = seat(monkeypatch)
    assert run.main(["stops"]) == 1
    assert "python run.py works" in capsys.readouterr().err
    assert panel.asked == []


@pytest.mark.parametrize("code, why", [("238", "not_shrinking"), ("closed", "не собрана"), ("early", "run.py collect"),
                                       (None, "chosen")])
def test_stops_need_a_usable_industry(counted, monkeypatch, capsys, code, why):
    if code != "early":
        open_only(counted, 3 if code == "238" else 1)
        finished(counted, monkeypatch)
    codes = {"closed": next(c for c in ("238", "711") if c not in others()) if code == "closed" else None, "early": "56172"}
    choose(counted, codes.get(code, code))
    merge(counted)
    panel = seat(monkeypatch)
    capsys.readouterr()
    assert run.main(["stops"]) == 1
    assert why in capsys.readouterr().err
    assert panel.asked == []


def test_stops_skip_a_country_without_choice(listed, monkeypatch):
    second_country(listed, monkeypatch)
    path = listed / "rules/countries/ca.yaml"
    rule = yaml.safe_load(path.read_text("utf8"))
    del rule["chosen"]
    path.write_text(yaml.safe_dump(rule, allow_unicode=True), "utf8", newline="\n")
    merge(listed)
    assert run.main(["load"]) == 0
    panel = seat(monkeypatch)
    assert run.main(["stops"]) == 0
    assert panel.asked == [(FIVE[0], "scales")]


# ---------- сбор ----------

def test_requested_number_is_collected(listed, monkeypatch, capsys):
    panel = seat(monkeypatch)
    capsys.readouterr()
    assert run.main(["stops", "2"]) == 0
    shown = capsys.readouterr().out
    assert panel.asked == [(FIVE[0], "scales"), (FIVE[0], "no_licence")]
    for stop in ("scales", "no_licence"):
        line = next(line for line in shown.splitlines() if stop in line and FIVE[0] in line)
        assert "yes" in line and "$1.50" in line
    assert LEFT.format(18, 15) in shown and MORE in shown
    written = [*(listed / "evidence/us/56172/stops").rglob("*.json")]
    assert len(written) == 2 and {path.relative_to(listed / "evidence").as_posix() for path in written} <= {*run.store().sent[-1]}
    assert run.check() == []


def test_failed_stop_is_recorded(listed, monkeypatch, capsys):
    broken = (FIVE[0], "scales")
    seat(monkeypatch, broken=[broken])
    capsys.readouterr()
    assert run.main(["stops", "2"]) == 1
    shown = "".join(capsys.readouterr())
    line = next(line for line in shown.splitlines() if "обрыв" in line)
    assert FIVE[0] in line and "scales" in line and "$0.50" in line
    lost = run.failures()[-1]
    assert (lost["country"], lost["code"]) == ("us", "56172") and lost["question"].endswith("/scales")
    assert [t["cost_usd"] for t in lost["spent"]] == [0.5]
    assert "failures.jsonl" in run.store().sent[-1]
    panel = seat(monkeypatch, {"scales": "no"})  # остальные работы остановит первый же вопрос
    assert run.main(["stops", "100"]) == 0
    assert panel.asked == [(FIVE[0], "repeats"), (FIVE[0], "seen"), *((name, "scales") for name in FIVE[1:]), broken]


# ---------- итог работы ----------

@pytest.mark.parametrize("answers, result", [
    (("yes", "yes", "yes", "yes"), "проходит"),
    (("yes", "yes", "yes", "no"), "стоп"),
    (("no", None, None, None), "стоп"),
    (("unknown", "disputed", None, "no"), "стоп"),
    (("yes", "unknown", "yes", "yes"), "неизвестно"),
    (("yes", "yes", "disputed", "yes"), "неизвестно"),
    (("yes", "unknown", None, "yes"), "не собрано"),
    ((None, None, None, None), "не собрано")])
def test_outcome(answers, result):
    assert stops.outcome(dict(zip(STOPS, answers, strict=True))) == result


def test_stopped_work_is_not_asked_again(listed, monkeypatch):
    panel = seat(monkeypatch, {(FIVE[0], "no_licence"): "no"})
    assert run.main(["stops", "3"]) == 0
    assert panel.asked == [(FIVE[0], "scales"), (FIVE[0], "no_licence"), (FIVE[1], "scales")]
    row = next(row for row in rows_of(listed, "works") if row["work"] == FIVE[0])
    assert (row["outcome"], row["no_licence"], row["repeats"]) == ("стоп", "no", "не собрано")
    assert (row["no_licence_quote"], row["no_licence_url"]) == (QUOTE, "https://example.com/a")
    assert LEFT.format(15, 12) in run.status()


def test_queue_order(listed, monkeypatch):
    """«Неизвестно» и «разошлись» не останавливают; доводы ждут стопов своей работы и не ждут чужих."""
    said = {(name, "scales"): "no" for name in FIVE[2:]} | {(FIVE[0], "repeats"): "unknown", (FIVE[1], "seen"): "disputed"}
    seat(monkeypatch, said, broken=[(FIVE[0], "seen")])
    assert run.main(["stops", "4"]) == 1
    panel = seat(monkeypatch, said)
    assert run.main(["stops", "100"]) == 0
    assert panel.asked == [
        *((FIVE[1], stop) for stop in STOPS), *((name, "scales") for name in FIVE[2:]), *((FIVE[1], a) for a in AGAINST),
        (FIVE[0], "seen"), *((FIVE[0], a) for a in AGAINST)]
    assert outcomes(listed) == dict(zip(FIVE, ("неизвестно", "неизвестно", "стоп", "стоп", "стоп"), strict=True))


def test_argument_does_not_change_the_outcome(listed, monkeypatch):
    seat(monkeypatch, {(name, "scales"): "no" for name in FIVE[1:]})
    assert run.main(["stops", "100"]) == 0
    row = next(row for row in rows_of(listed, "works") if row["work"] == FIVE[0])
    assert row["outcome"] == "проходит"
    assert all((row[a], row[f"{a}_quote"], row[f"{a}_url"]) == ("yes", QUOTE, "https://example.com/a") for a in AGAINST)


# ---------- таблица и состояние ----------

def test_every_confirmed_work_has_an_outcome(listed, monkeypatch):
    before = rows_of(listed, "works")
    seat(monkeypatch, {(FIVE[0], "scales"): "no"})
    assert run.main(["stops"]) == 0
    after = rows_of(listed, "works")
    assert [row["work"] for row in after] == [row["work"] for row in before]
    assert outcomes(listed) == dict(zip(FIVE, ("стоп", *["не собрано"] * 4), strict=True))
    assert all(row["pays_quote"] == WORK_QUOTE for row in after)
    assert {row["column"] for row in rows_of(listed, "work_columns")} == {*after[0]}


def test_status_leads_through_the_stops(listed, monkeypatch):
    seat(monkeypatch, {"seen": "no", (FIVE[0], "seen"): "yes", (FIVE[1], "scales"): "no"})
    assert run.main(["stops", "5"]) == 0
    shown = run.status()
    assert "стоп 1, проходит 1, неизвестно 0, не собрано 3" in shown
    assert LEFT.format(12, 12) in shown and MORE in shown and "следующего этапа ещё нет" not in shown
    assert run.main(["stops", "100"]) == 0
    shown = run.status()
    assert "стоп 4, проходит 1, неизвестно 0, не собрано 0" in shown
    assert "Работу выбирает человек" in shown and "следующего этапа ещё нет" in shown and MORE not in shown


def test_stop_answers_are_in_the_bill(listed, monkeypatch, capsys):
    def bill():
        capsys.readouterr()
        assert run.main(["reasons"]) == 0
        return capsys.readouterr().out
    cost = re.compile(r"цена: \$([\d.]+)")
    before = float(cost.search(bill())[1])
    seat(monkeypatch)
    assert run.main(["stops", "2"]) == 0
    shown = bill()
    assert round(float(cost.search(shown)[1]) - before, 2) == 3
    assert "scales" in shown and "no_licence" in shown


# ---------- метки и сверка ----------

def test_changed_stop_expires_only_its_answers(listed, monkeypatch):
    seat(monkeypatch)
    assert run.main(["stops", "8"]) == 0
    assert LEFT.format(12, 15) in run.status()
    industries = len(run.current_cells(run.rules()))
    edit(listed, lambda r: r["stops"][1].update(no="another meaning of no: {work}."))
    run.table()
    assert LEFT.format(14, 15) in run.status()
    assert len(run.current_cells(run.rules())) == industries
    assert len(run.current_passes(run.rules())["us", "56172"]) == 2
    panel = seat(monkeypatch)
    assert run.main(["stops", "2"]) == 0
    assert panel.asked == [(name, "no_licence") for name in FIVE[:2]]


def test_edited_stop_answer_is_reported(listed, monkeypatch):
    seat(monkeypatch, {"scales": "unknown"})
    assert run.main(["stops"]) == 0
    path = next((listed / "evidence/us/56172/stops").rglob("scales.json"))
    name = path.relative_to(listed / "evidence").with_suffix("").as_posix()
    written = path.read_bytes()
    path.write_bytes(written.replace(b'"answer": "unknown"', b'"answer": "yes"'))
    assert f"ответ {name} записан не программой" in run.check()
    run.append("evidence/ledger.txt", f"{run.sha(path.read_bytes())} {name}")
    assert f"ответ {name} не следует из доказательств" in run.check()
    path.unlink()
    assert any(name in problem for problem in run.check())
