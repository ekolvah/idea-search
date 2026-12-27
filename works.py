"""Этап 4: таблица работ внутри выбранной отрасли. Только расчёты: агентов запускает и ответы пишет run.py."""


def validated(agreed):
    """Правила этапа 4 в общем словаре правил."""
    raise NotImplementedError


def task_text(industry, task, step):
    """Задание сборщику на один проход."""
    raise NotImplementedError


def next_step(task, done):
    """Что дали проходы и что дальше."""
    raise NotImplementedError


def columns(agreed):
    """Происхождение каждого столбца таблицы работ: вид и источник."""
    raise NotImplementedError
