"""Отдельный запуск агента: команда, предел времени, остановка с потомками и разбор следа."""
import contextlib
import json
import os
import shutil
import signal
import subprocess
import tempfile

AGENT_SECONDS = 1200


class AgentFailed(Exception):
    """Сбой запуска, а не ответ. Клетка остаётся пустой, её спросят снова. Следы и цена всего, что успели, — в spent."""

    def __init__(self, text, spent=()):
        super().__init__(text)
        self.spent = list(spent)


def agent(prompt, tools, schema, model):
    """Отдельный запуск без наших файлов, инструкций и памяти. Писать на диск ему нечем. Возвращает ответ и след."""
    command = [shutil.which("claude") or "claude", "-p", "--safe-mode", "--no-session-persistence", "--model", model,
               "--tools", tools, "--output-format", "stream-json", "--verbose", "--json-schema", json.dumps(schema)]
    if tools:
        command += ["--allowedTools", tools]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as empty:
        out, errors = launch(command, prompt, empty, AGENT_SECONDS)
    try:
        final, trace = read_trace(out)
        json.dumps([final, trace], ensure_ascii=False).encode("utf8")  # битый символ нельзя записать в файл
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        raise AgentFailed(f"вывод агента не разобран: {error}") from None
    reply = final.get("structured_output")
    if final.get("is_error") or not fits(reply, schema):
        said = str(final.get("result") or errors or out)[:300]
        raise AgentFailed(f"агент не дал ответа нужной формы: {said}", [trace])
    if trace["searches"] and not any(s["ok"] for s in trace["searches"]):
        raise AgentFailed("поиск не сработал ни разу", [trace])
    return reply, trace


def launch(command, prompt, folder, seconds):
    """Запустить и дождаться. По истечении времени остановить вместе с потомками: claude в Windows — обёртка .cmd.

    В Windows потомка не найти, если обёртка погибла раньше него: он доработает сам.
    """
    try:
        process = subprocess.Popen(command, cwd=folder, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, text=True, encoding="utf8", errors="replace",
                                   start_new_session=os.name != "nt")
    except OSError as error:
        raise AgentFailed(f"агент не запустился: {error}") from None
    try:
        return process.communicate(prompt, timeout=seconds)
    except subprocess.TimeoutExpired:
        raise AgentFailed(f"агент не ответил за {seconds} секунд") from None
    finally:
        if os.name != "nt" or process.poll() is None:
            kill_tree(process)


def kill_tree(process):
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True)
    else:
        with contextlib.suppress(ProcessLookupError):  # все уже закончили сами
            os.killpg(process.pid, signal.SIGKILL)
    process.wait(timeout=30)


def read_trace(out):
    """(итоговая запись, след): что искал и удалось ли, что открыл и с каким кодом, какие модели, сколько стоило."""
    final, searches, opened = {}, {}, {}
    for line in out.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        if event.get("type") == "result":
            final = event
        content = (event.get("message") or {}).get("content")
        for part in content if isinstance(content, list) else []:
            if part.get("type") == "tool_use" and part.get("name") == "WebSearch":
                searches[part["id"]] = {"query": part["input"].get("query"), "ok": False}
            elif part.get("type") == "tool_use" and part.get("name") == "WebFetch":
                opened[part["id"]] = {"url": part["input"].get("url"), "code": None}
            elif part.get("type") == "tool_result":
                key, result = part.get("tool_use_id"), event.get("tool_use_result")
                result = result if isinstance(result, dict) and not part.get("is_error") else {}
                if key in opened:
                    opened[key]["code"] = result.get("code")
                elif key in searches:  # удачный поиск приносит список находок, сорвавшийся — только строку с ошибкой
                    searches[key]["ok"] = any(isinstance(found, dict) for found in result.get("results") or [])
    return final, {"models": sorted(final.get("modelUsage") or {}), "cost_usd": final.get("total_cost_usd"),
                   "searches": list(searches.values()), "opened": list(opened.values())}


def fits(reply, schema):
    """Ответ нужной формы: ровно эти поля, списки не длиннее предела, ответ из списка, остальное — строки."""
    if schema["type"] == "object":
        return (isinstance(reply, dict) and set(reply) == set(schema["required"])
                and all(fits(reply[name], part) for name, part in schema["properties"].items()))
    if schema["type"] == "array":
        return (isinstance(reply, list) and len(reply) <= schema["maxItems"]
                and all(fits(part, schema["items"]) for part in reply))
    return isinstance(reply, str) and reply in schema.get("enum", [reply])
