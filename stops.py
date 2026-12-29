"""Этап 5: стопы и доводы против для работ выбранной отрасли. Только расчёты: агентов запускает и ответы пишет run.py."""
import collections
import hashlib

import works
from decide import ABSENT, ESTIMATE, NO, QUESTION, RULES, UNKNOWN, YES, need, overall, unique

STOPPED, PASSED, UNCLEAR = "стоп", "проходит", "неизвестно"
SECTIONS = {"stops": 1, "against": 0}  # раздел правил -> сколько в нём вопросов самое меньшее


# ---------- правила ----------

def validated(agreed):
    """Правила этапа 5 в общем словаре правил. Ошибка называет файл и поле."""
    need(RULES[0], agreed, dict.fromkeys(SECTIONS, (list,)))
    for section, least in SECTIONS.items():
        works.questions(f"{RULES[0]}, {section}", agreed[section], QUESTION, least)
    unique(f"{RULES[0]}, {', '.join(SECTIONS)}", "столбец", [*works.header(agreed["works"]), *header(agreed)])
    return agreed


def questions(agreed):
    return [question for section in SECTIONS for question in agreed[section]]


# ---------- итог и очередь ----------

def place(work, question):
    """Место ответа внутри папки отрасли. Имя работы длинное и на двух языках, в путь Windows не годится: берём отпечаток."""
    return f"stops/{hashlib.sha256(work.encode('utf8')).hexdigest()[:12]}/{question}"


def outcome(answers):
    """Итог работы по ответам на стопы: {id стопа: ответ, None — не собран}. Останавливает только доказанное «нет»."""
    if NO in answers.values():
        return STOPPED
    if None in answers.values():
        return ABSENT
    return {YES: PASSED, UNKNOWN: UNCLEAR}[overall(answers)]


def result(agreed, work, cells):
    """Итог одной работы. cells — ответы её отрасли: место -> ответ."""
    return outcome({q["id"]: cells.get(place(work, q["id"]), {}).get("answer") for q in agreed["stops"]})


def missing(agreed, confirmed, cells):
    """По каждой неостановленной работе: чего не хватает — (стопы, доводы), место ответа -> (работа, вопрос)."""
    return [tuple({place(work, q["id"]): (work, q) for q in agreed[section] if place(work, q["id"]) not in cells} for section in SECTIONS)
            for work in confirmed if result(agreed, work, cells) != STOPPED]


def queue(agreed, confirmed, cells):
    """Что спросить сейчас, по порядку: место ответа -> (работа, вопрос). Доводы работы ждут её стопов, но не чужих."""
    lacks = missing(agreed, confirmed, cells)
    ready = [stops for stops, _ in lacks] + [against for stops, against in lacks if not stops]
    return {where: item for part in ready for where, item in part.items()}


def left(agreed, confirmed, cells):
    """(сколько осталось ответов на стопы, сколько самое большее осталось доводов)."""
    lacks = missing(agreed, confirmed, cells)
    return sum(len(stops) for stops, _ in lacks), sum(len(against) for _, against in lacks)


def next_step(agreed, confirmed, cells):
    """Итоги работ и что дальше."""
    found = collections.Counter(result(agreed, work, cells) for work in confirmed)
    shown = "Итоги работ: " + ", ".join(f"{name} {found[name]}" for name in (STOPPED, PASSED, UNCLEAR, ABSENT))
    asks, arguments = left(agreed, confirmed, cells)
    if asks or arguments:
        return f"{shown}. Осталось ответов на стопы: {asks}, доводов против — до {arguments}. Дальше: python run.py stops"
    return f"{shown}. Работу выбирает человек: results/works.csv. Программы для следующего этапа ещё нет"


# ---------- таблица ----------

def header(agreed):
    """Столбцы, которые этап 5 добавляет к таблице работ."""
    return ["outcome", *works.answer_header(questions(agreed))]


def rows(agreed, listed, cells):
    """Строки таблицы работ с итогом и ответами. Неподтверждённую работу не спрашивают, итога у неё нет."""
    out = []
    for row in listed:
        row = {**dict.fromkeys(header(agreed), ""), **row}
        if row["confirmed"] == YES:
            row["outcome"] = result(agreed, row["work"], cells)
            for question in questions(agreed):
                cell = cells.get(place(row["work"], question["id"]))
                row |= works.answer_cells(question["id"], cell) if cell else {question["id"]: ABSENT}
        out.append(row)
    return out


def columns(agreed):
    """Происхождение добавленных столбцов: вид и источник."""
    out = []
    for name in agreed["countries"]:
        found = {"outcome": (ESTIMATE, f"{RULES[0]}, stops: «{STOPPED}» — доказано хотя бы одно «нет»")}
        for section in SECTIONS:
            for question in agreed[section]:
                found |= works.answer_origins(question["id"], f"{RULES[0]}, {section}, {question['id']}", works.searched(name))
        out += [{"country": name, "column": column, "kind": kind, "source": source} for column, (kind, source) in found.items()]
    return out
