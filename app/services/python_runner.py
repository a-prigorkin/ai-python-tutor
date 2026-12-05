"""Host supervisor for an ephemeral, unprivileged Docker Python worker."""

from __future__ import annotations

from dataclasses import dataclass
import os
import re
import selectors
import subprocess
from time import monotonic
from uuid import uuid4

from sqlalchemy.orm import Session

from app.config import get_settings
from app.i18n import t
from app.models import ChatSession, CodeExecution
from app.schemas import PythonCheckResponse, PythonRunResponse

TIMEOUT_EXIT_CODE = 124
RUNNER_UNAVAILABLE = (
    "Изолированный Python runner недоступен. Запустите Docker и выполните "
    "`docker build -t python-teacher-runner:1 runner`. Код на компьютере не запускался."
)


@dataclass(frozen=True)
class WorkerResult:
    stdout: str
    stderr: str
    exit_code: int
    status: str
    duration_ms: int


def _container_command(name: str, mode: str, timeout: int) -> list[str]:
    return [
        "docker", "run", "--rm", "--pull=never", "--name", name, "-i",
        "--network=none", "--user=65534:65534", "--read-only",
        "--cap-drop=ALL", "--security-opt=no-new-privileges",
        "--memory=128m", "--memory-swap=128m", "--cpus=1", "--pids-limit=1",
        "--ulimit", f"cpu={timeout}:{timeout}", "--ulimit", "nofile=64:64",
        "--ulimit", "fsize=1048576:1048576", "--ulimit", "core=0:0",
        "--tmpfs", "/tmp:rw,noexec,nosuid,size=16m,mode=1777", "--workdir=/tmp",
        "--env=PYTHONIOENCODING=utf-8", "--env=LANG=C.UTF-8",
        "--log-driver=none", get_settings().python_runner_image, mode,
    ]


def _remove_container(name: str) -> bool:
    try:
        subprocess.run(
            ["docker", "rm", "-f", name], stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, timeout=5, check=False,
        )
        # --rm may race with rm -f ("removal already in progress"). Verify
        # absence through the daemon; a failed daemon connection is not proof.
        remaining = subprocess.run(
            ["docker", "ps", "-aq", "--filter", f"name=^/{name}$"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, timeout=5, check=False,
        )
        return remaining.returncode == 0 and not remaining.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return False


def _run_worker(code: str, mode: str, timeout: int, output_limit: int) -> WorkerResult:
    """Bound real pipes while reading; student output is never a result protocol."""
    started = monotonic()
    name = f"python-teacher-{uuid4().hex}"
    output = {"stdout": bytearray(), "stderr": bytearray()}
    total = 0
    status = "completed"
    process = None
    try:
        process = subprocess.Popen(
            _container_command(name, mode, timeout), stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0,
        )
        pending = memoryview(code.encode("utf-8"))
        with selectors.DefaultSelector() as selector:
            for pipe, label in [(process.stdout, "stdout"), (process.stderr, "stderr")]:
                os.set_blocking(pipe.fileno(), False)
                selector.register(pipe, selectors.EVENT_READ, label)
            os.set_blocking(process.stdin.fileno(), False)
            selector.register(process.stdin, selectors.EVENT_WRITE, "stdin")
            while selector.get_map():
                remaining = timeout - (monotonic() - started)
                if remaining <= 0:
                    status = "timeout"
                    break
                for key, _ in selector.select(min(remaining, 0.1)):
                    if key.data == "stdin":
                        try:
                            sent = os.write(key.fd, pending[:4096])
                            pending = pending[sent:]
                        except BrokenPipeError:
                            pending = pending[:0]
                        if not pending:
                            selector.unregister(key.fileobj)
                            key.fileobj.close()
                        continue
                    chunk = os.read(key.fd, min(4096, output_limit - total + 1))
                    if not chunk:
                        selector.unregister(key.fileobj)
                        continue
                    accepted = chunk[:output_limit - total]
                    output[key.data].extend(accepted)
                    total += len(accepted)
                    if len(accepted) < len(chunk):
                        status = "output_limit"
                        break
                if status != "completed":
                    break
        if status == "completed":
            try:
                process.wait(timeout=max(0.01, timeout - (monotonic() - started)))
            except subprocess.TimeoutExpired:
                status = "timeout"
    except OSError:
        status = "unavailable"
    finally:
        # Removing the container kills its entire PID namespace, including any
        # surviving descendants. Killing only the docker CLI would not do that.
        cleaned = _remove_container(name) if process is not None else True
        if process is not None:
            if process.poll() is None:
                process.kill()
            process.wait()
            for pipe in (process.stdin, process.stdout, process.stderr):
                pipe.close()
        if not cleaned:
            status = "cleanup_failed"

    exit_code = process.returncode if process is not None else 125
    if status == "completed":
        if exit_code in (125, 126, 127):
            status = "unavailable"
        elif exit_code in (137, 152, 153):
            status = "resource_limit"
        elif exit_code != 0:
            status = "error"
    if status == "timeout":
        exit_code = TIMEOUT_EXIT_CODE
    elif status == "output_limit":
        exit_code = 1
    elif status in {"unavailable", "cleanup_failed"}:
        exit_code = 125
    return WorkerResult(
        output["stdout"].decode("utf-8", errors="replace"),
        output["stderr"].decode("utf-8", errors="replace"),
        exit_code, status, int((monotonic() - started) * 1000),
    )


def _status_message(status: str) -> str:
    return {
        "completed": "Код выполнен успешно.",
        "error": "Код завершился с ошибкой.",
        "timeout": "Выполнение остановлено по таймауту.",
        "output_limit": "Выполнение остановлено: превышен общий лимит stdout и stderr.",
        "resource_limit": "Превышен лимит памяти или процессорного времени.",
        "unavailable": RUNNER_UNAVAILABLE,
        "cleanup_failed": "Не удалось подтвердить остановку контейнера. Проверьте состояние Docker.",
    }.get(status, "Не удалось проверить код в контейнере.")


def check_python_code(code: str) -> PythonCheckResponse:
    settings = get_settings()
    result = _run_worker(code, "check", settings.python_runner_timeout_seconds, 12000)
    if result.status == "completed":
        try:
            checked = PythonCheckResponse.model_validate_json(result.stdout, strict=True)
            checked.message = t(checked.message)
            checked.issues = [t(issue) for issue in checked.issues]
            return checked
        except ValueError:
            pass
    status = result.status if result.status not in {"completed", "error"} else "invalid_check"
    message = _status_message(status)
    return PythonCheckResponse(ok=False, blocked=False, message=message, issues=[message], status=status)


def _excerpt(text: str, limit: int, *, tail: bool = False, line: int | None = None) -> str:
    if len(text) <= limit:
        return text
    marker = "\n… [часть контекста пропущена] …\n"
    size = limit - 2 * len(marker)
    if line is not None:
        lines = text.splitlines(keepends=True)
        offset = sum(len(item) for item in lines[:max(0, line - 1)])
        start = max(0, min(len(text) - size, offset - size // 2))
        return marker + text[start:start + size] + marker
    return marker + text[-size:] if tail else text[:size] + marker


def build_error_explanation_message(code: str, stderr: str, stdout: str = "", exit_code: int = 1) -> str:
    """Dedicated execution context budget, independent of the chat's 4000 chars."""
    lines = re.findall(r'<student_code>["\x27], line (\d+)', stderr)
    line = int(lines[-1]) if lines else None
    return "\n".join([
        "Объясни, почему этот код завершился ошибкой, и покажи минимальное исправление.",
        "Код (при сокращении сохранён фрагмент около строки ошибки):", "```python",
        _excerpt(code, 5000, line=line), "```", f"Exit code: {exit_code}",
        "stdout:", "```text", _excerpt(stdout, 1000), "```",
        "stderr:", "```text", _excerpt(stderr, 3000, tail=True) or "Нет текста ошибки.", "```",
    ])


def run_python_code(code: str) -> PythonRunResponse:
    started = monotonic()
    check = check_python_code(code)
    if not check.ok:
        return PythonRunResponse(
            stdout="", stderr="\n".join(check.issues), exit_code=1, success=False,
            duration_ms=int((monotonic() - started) * 1000), blocked=check.blocked,
            message=check.message, status=check.status,
        )
    settings = get_settings()
    result = _run_worker(code, "run", settings.python_runner_timeout_seconds, settings.python_runner_output_limit)
    success = result.status == "completed" and result.exit_code == 0
    return PythonRunResponse(
        stdout=result.stdout, stderr=result.stderr, exit_code=result.exit_code,
        success=success, duration_ms=int((monotonic() - started) * 1000),
        message=_status_message(result.status), status=result.status,
    )


def store_code_execution(db: Session, *, code: str, result: PythonRunResponse, source: str, session_id: int | None = None) -> CodeExecution:
    if session_id is not None and db.get(ChatSession, session_id) is None:
        raise ValueError("Диалог не найден.")
    execution = CodeExecution(
        session_id=session_id, source=source, code=code, stdout=result.stdout,
        stderr=result.stderr or (result.message if not result.success else "") or "",
        exit_code=result.exit_code, success=result.success, duration_ms=result.duration_ms,
    )
    db.add(execution)
    db.commit()
    db.refresh(execution)
    return execution
