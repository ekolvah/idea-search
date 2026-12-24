"""Запреты для агента в этом проекте. Сбой этого файла блокирует действие: onFailure в .claude/settings.json."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SAVED = ("evidence", "results", "data")  # пишет только программа
FLAGS = r"(?:\s+-\S+(?:\s+[^-\s]\S*)?)*"
PUSH = r"\bgit(?:\.exe)?%s\s+push\b" % FLAGS
# Согласие человека с правилами — его нажатие Merge. Агент работает под тем же именем, поэтому слияние ему закрыто.
MERGES = (r"\bgh(?:\.exe)?%s\s+pr%s\s+merge\b|/pulls/[^/\s]+/merge\b|/merges\b|\bgit/refs\b|"
          r"\b(?:mergePullRequest|enablePullRequestAutoMerge|mergeBranch|updateRef|createCommitOnBranch)\b|"
          r"%s[^;&|\n]*(?:[\s:/\"'+]main(?=[\s\"';&|)]|$)|\s--(?:all|mirror)\b)" % (FLAGS, FLAGS, PUSH))
LOCKS = ("decide.py", "run.py", "hooks/guard.py", ".claude/settings.json", ".claude/settings.local.json")
FOLDER = r"(?<![\w-])(?:%s)(?:[/\\]|(?=[\s\"']|$))" % "|".join(SAVED)
WRITES = (r">|\b(?:tee|rm|mv|cp|del|ren|copy|move|touch|truncate|dd|install|ln|patch)\b|\bsed\b.*\s-\w*i|"
          r"\b(?:Set|Add|Clear|Remove|Move|Copy|New|Out)-(?:Content|Item|File)\b|"
          r"\bgit\s+(?:checkout|restore|reset|clean|stash|apply)\b|\b(?:python[\d.]*|py|node|perl)\b(?!\s+run\.py\b)")


def decide(tool, data, cwd=ROOT):
    """(решение, причина) или None, если запретов нет."""
    target = data.get("file_path") or data.get("notebook_path")
    if tool in ("Write", "Edit", "MultiEdit", "NotebookEdit") and target:
        try:
            inside = Path(target).resolve().relative_to(ROOT).as_posix().lower()
        except ValueError:
            return None
        # приложение запускает этот файл из основной папки, даже когда работа идёт в отдельной копии ветки
        inside = re.sub(r"^\.claude/worktrees/[^/]+/", "", inside)
        if inside.split("/")[0] in SAVED:
            return "deny", f"{inside} пишет только программа run.py."
        if inside in LOCKS:
            return "ask", f"{inside} — часть защиты. Менять только с согласия человека."
        return None
    if re.search(r"auto_?merge|merge_pull", tool, re.I):
        return "deny", "PR сливает только человек: его Merge и есть согласие."
    command = " ".join(str(v) for v in data.values() if isinstance(v, str)) if "command" in data or "text" in data else ""
    if re.search(MERGES, command):
        return "deny", "В main изменения вносит только человек: он нажимает Merge в PR. Отправь свою ветку и открой PR."
    if re.search(PUSH, command) and git(cwd, "branch", "--show-current") == "main":
        return "deny", "Эта папка стоит на main, а в main вносит изменения только человек. Сначала отдельной командой создай ветку."
    if "command" in data and re.search(FOLDER, data["command"]) and re.search(WRITES, data["command"], re.I | re.S):
        return "deny", "Эти папки меняет только программа run.py. Читать их можно командами cat, head, grep."
    return None


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf8",
                          timeout=10).stdout.strip()


def working_copy(cwd):
    """Копия проекта, в которой идёт работа: папка ветки или основная."""
    top = Path(git(cwd, "rev-parse", "--show-toplevel") or ROOT)
    return top if (top / "run.py").is_file() and (top / "hooks/guard.py").is_file() else ROOT


def own_python():
    """Папка с Python этого проекта. Нет её — остаётся общий Python."""
    return next((p for p in (ROOT / ".venv/Scripts", ROOT / ".venv/bin") if p.is_dir()), None)


def use_own_python():
    """Чтобы команда python в этой сессии запускала Python проекта."""
    folder, env_file = own_python(), os.environ.get("CLAUDE_ENV_FILE")
    if folder and env_file:
        path = re.sub(r"^([A-Za-z]):", lambda m: "/" + m[1].lower(), folder.as_posix())
        with open(env_file, "a", encoding="utf8", newline="\n") as out:
            out.write(f'export PATH="{path}:$PATH"\n')


def program(command, cwd):
    python = str(own_python() / "python") if own_python() else sys.executable
    done = subprocess.run([python, str(working_copy(cwd) / "run.py"), command], capture_output=True, text=True,
                          encoding="utf8", timeout=50)
    return done.returncode, (done.stdout + done.stderr).strip()


def main():
    sys.stdout.reconfigure(encoding="utf8")
    event = json.loads(sys.stdin.buffer.read().decode("utf8"))
    name, cwd = event["hook_event_name"], event.get("cwd") or ROOT
    if name == "PreToolUse":
        verdict = decide(event["tool_name"], event["tool_input"], cwd)
        if verdict:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": name, "permissionDecision": verdict[0],
                                                     "permissionDecisionReason": verdict[1]}}, ensure_ascii=False))
    elif name in ("SessionStart", "UserPromptSubmit"):
        if name == "SessionStart":
            use_own_python()
        text = program("status", cwd)[1] + "\nОтвечай только по отчётам программы и предлагай только следующий шаг отсюда."
        print(json.dumps({"hookSpecificOutput": {"hookEventName": name, "additionalContext": text}}, ensure_ascii=False))
    elif name == "Stop" and not event.get("stop_hook_active"):
        code, text = program("check", cwd)
        if code:
            print(json.dumps({"decision": "block", "reason": "Проверка нашла нарушения, сообщи о них человеку:\n" + text},
                             ensure_ascii=False))


if __name__ == "__main__":
    main()
