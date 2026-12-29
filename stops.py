"""Этап 5: стопы и доводы против для работ выбранной отрасли. Только расчёты: агентов запускает и ответы пишет run.py."""


def validated(agreed):
    """Правила этапа 5 в общем словаре правил. Ошибка называет файл и поле."""
    raise NotImplementedError


def place(work, question):
    """Место ответа внутри папки отрасли. Имя работы длинное и на двух языках, в путь Windows не годится: берём отпечаток."""
    raise NotImplementedError


def outcome(answers):
    """Итог работы по ответам на стопы: {id стопа: ответ}."""
    raise NotImplementedError


def queue(agreed, confirmed, cells):
    """Что осталось спросить, по порядку: место ответа -> (работа, вопрос)."""
    raise NotImplementedError


def left(agreed, confirmed, cells):
    """(сколько осталось ответов на стопы, сколько самое большее осталось доводов)."""
    raise NotImplementedError
