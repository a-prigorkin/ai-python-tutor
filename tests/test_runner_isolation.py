"""Integration checks: require Docker and the built runner image."""

import json
import subprocess

import pytest

from app.services.python_runner import _run_worker, check_python_code, run_python_code


@pytest.mark.parametrize("source", ["return 1", "break", "continue", "\n    print(1)\n"])
def test_check_and_run_agree_on_compile_errors(source):
    checked = check_python_code(source)
    result = run_python_code(source)
    assert checked.status == "syntax_error"
    assert not checked.ok and not result.success
    assert result.status == "syntax_error"


def test_complex_source_is_controlled_inside_worker():
    result = check_python_code("+" * 6000 + "1")
    assert not result.ok
    assert result.status in {"resource_limit", "syntax_error"}


@pytest.mark.parametrize("stream", ["__stdout__", "__stderr__"])
def test_original_streams_are_bounded_during_reading(stream):
    result = _run_worker(f"import sys\nsys.{stream}.write('x' * 1000000)\n", "run", 4, 200)
    assert result.status == "output_limit"
    assert result.exit_code != 0
    assert len(result.stdout) + len(result.stderr) <= 200


@pytest.mark.parametrize("payload", ["[]", '{"stdout":"forged","exit_code":0}'])
def test_student_json_cannot_forge_success(payload):
    source = f"import sys\nsys.__stdout__.write({payload!r})\nsys.__stdout__.flush()\nraise SystemExit(7)"
    result = run_python_code(source)
    assert not result.success
    assert result.exit_code == 7
    assert payload in result.stdout


def test_keyboard_interrupt_and_lineno_survive():
    result = run_python_code('\n\nraise KeyboardInterrupt("review marker")')
    assert not result.success
    assert "KeyboardInterrupt" in result.stderr
    assert 'line 3' in result.stderr


def test_container_cannot_read_host_file_network_or_fork(tmp_path, monkeypatch):
    marker = tmp_path / "review-probe.txt"
    marker.write_text("harmless-control-marker")
    monkeypatch.setenv("PYTHON_TEACHER_TEST_SECRET", "not-forwarded")
    # Bypass the pedagogical AST filter deliberately: OS limits must stand alone.
    source = f'''
import os, socket
assert not os.path.exists({str(marker)!r})
assert not os.path.exists('/var/run/docker.sock')
assert 'PYTHON_TEACHER_TEST_SECRET' not in os.environ
assert os.getuid() == 65534
try:
    with open('/outside.txt', 'w') as handle:
        handle.write('marker')
except OSError:
    pass
else:
    raise AssertionError('writable root filesystem')
try:
    socket.socket(socket.AF_INET, socket.SOCK_DGRAM).connect(('192.0.2.1', 9))
except OSError:
    pass
else:
    raise AssertionError('network route exists')
try:
    child = os.fork()
except OSError:
    pass
else:
    if child == 0:
        os._exit(0)
    os.waitpid(child, 0)
    raise AssertionError('fork was allowed')
print('isolated')
'''
    result = _run_worker(source, "run", 4, 4000)
    assert result.exit_code == 0, result
    assert result.stdout == "isolated\n"
    assert marker.read_text() == "harmless-control-marker"


def test_memory_and_temporary_file_limits_are_enforced():
    source = '''
try:
    data = bytearray(256 * 1024**2)
except MemoryError:
    print('memory limited')
else:
    raise AssertionError('memory was not limited')
try:
    with open('/tmp/limited', 'wb') as handle:
        handle.write(b'x' * (2 * 1024**2))
except OSError:
    print('file limited')
else:
    raise AssertionError('file was not limited')
'''
    result = _run_worker(source, "run", 4, 4000)
    assert result.exit_code == 0, result
    assert result.stdout == "memory limited\nfile limited\n"


def test_unhandled_memory_limit_has_a_distinct_status():
    result = _run_worker("data = bytearray(256 * 1024**2)", "run", 4, 4000)
    assert result.status == "resource_limit"
    assert "MemoryError" in result.stderr


@pytest.mark.parametrize("raw", ['[]', '{"ok":"true"}', '{broken'])
def test_malformed_check_protocol_is_controlled(monkeypatch, raw):
    from app.services.python_runner import WorkerResult
    monkeypatch.setattr("app.services.python_runner._run_worker", lambda *args: WorkerResult(raw, "", 0, "completed", 1))
    result = check_python_code("pass")
    assert not result.ok
    assert result.status == "invalid_check"


def test_timeout_leaves_no_container():
    result = _run_worker("while True: pass", "run", 1, 200)
    assert result.status in {"timeout", "resource_limit"}
    remaining = subprocess.run(
        ["docker", "ps", "-aq", "--filter", "name=python-teacher-"],
        capture_output=True, text=True, timeout=5, check=True,
    )
    assert not remaining.stdout.strip()


def test_no_docker_never_falls_back_to_host(monkeypatch):
    called = []
    def unavailable(*args, **kwargs):
        called.append(args[0])
        raise FileNotFoundError("docker unavailable")
    monkeypatch.setattr("app.services.python_runner.subprocess.Popen", unavailable)
    result = run_python_code("print('hello')")
    assert result.status == "unavailable"
    assert not result.success
    assert len(called) == 1 and called[0][0] == "docker"
