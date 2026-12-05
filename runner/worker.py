"""Executed only in the resource-limited container, never in the API process."""

import ast
import json
import resource
import sys
import traceback

resource.setrlimit(resource.RLIMIT_AS, (128 * 1024**2, 128 * 1024**2))
resource.setrlimit(resource.RLIMIT_CORE, (0, 0))

BLOCKED_IMPORTS = {
    "ctypes", "multiprocessing", "os", "pathlib", "resource", "shutil",
    "signal", "socket", "subprocess", "sysconfig", "threading",
}
BLOCKED_CALLS = {"__import__", "compile", "eval", "exec", "open"}


def full_name(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parent = full_name(node.value)
        return f"{parent}.{node.attr}" if parent else None
    return None


def check(code):
    try:
        compile(code, "<student_code>", "exec", dont_inherit=True)
        tree = ast.parse(code)
        issues = []
        for node in ast.walk(tree):
            modules = []
            if isinstance(node, ast.Import):
                modules = [alias.name.split(".", 1)[0] for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                modules = [(node.module or "").split(".", 1)[0]]
            for module in modules:
                if module in BLOCKED_IMPORTS:
                    issues.append(f"Запрещён импорт `{module}`.")
            if isinstance(node, ast.Call):
                name = full_name(node.func)
                if name and name.split(".")[-1] in BLOCKED_CALLS and (
                    "." not in name or name.startswith(("builtins.", "__builtins__."))
                ):
                    issues.append(f"Запрещён вызов `{name.split('.')[-1]}()`.")
        if issues:
            return {"ok": False, "blocked": True, "status": "blocked", "message": "Этот пример выходит за учебные ограничения runner.", "issues": list(dict.fromkeys(issues))[:20]}
        return {"ok": True, "blocked": False, "status": "ok", "message": "Код скомпилирован и готов к запуску в контейнере.", "issues": []}
    except SyntaxError as exc:
        message = f"Синтаксическая ошибка: {exc.msg} (строка {exc.lineno or 1}, колонка {exc.offset or 1})."
        return {"ok": False, "blocked": False, "status": "syntax_error", "message": message, "issues": [message]}
    except (MemoryError, RecursionError):
        message = "Исходник слишком сложный для проверки. Сократите вложенность выражений."
        return {"ok": False, "blocked": False, "status": "resource_limit", "message": message, "issues": [message]}


def main():
    mode = sys.argv[1]
    code = sys.stdin.buffer.read(48001).decode("utf-8")
    if len(code) > 12000 or not code.strip():
        raise ValueError("Invalid source length")
    if mode == "check":
        # No student code runs in this mode, so this protocol is trusted.
        print(json.dumps(check(code), ensure_ascii=False))
    elif mode == "run":
        sys.argv = ["<student_code>"]
        namespace = {"__name__": "__main__", "__file__": "<student_code>"}
        try:
            exec(compile(code, "<student_code>", "exec", dont_inherit=True), namespace, namespace)
        except MemoryError:
            traceback.print_exc()
            raise SystemExit(153)
    else:
        raise ValueError("Unknown worker mode")


if __name__ == "__main__":
    main()
