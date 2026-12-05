def test_python_check_endpoint_ok(client):
    response = client.post("/api/python/check", json={"code": "print('ok')"})

    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["blocked"] is False


def test_python_check_endpoint_blocked(client):
    response = client.post("/api/python/check", json={"code": "import subprocess"})

    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is False
    assert payload["blocked"] is True
    assert "Запрещён импорт `subprocess`." in payload["issues"]


def test_python_run_endpoint_returns_output(client):
    response = client.post("/api/python/run", json={"code": "print('hello from runner')"})

    assert response.status_code == 200
    payload = response.json()
    assert payload["success"] is True
    assert payload["exit_code"] == 0
    assert "hello from runner" in payload["stdout"]
    assert payload["stderr"] == ""


def test_python_run_endpoint_returns_blocked_error(client):
    response = client.post("/api/python/run", json={"code": "open('secret.txt')"})

    assert response.status_code == 200
    payload = response.json()
    assert payload["success"] is False
    assert payload["blocked"] is True
    assert "Запрещён вызов `open()`." in payload["stderr"]
    assert payload["execution_id"] > 0


def test_runner_infrastructure_error_is_not_saved(client, database, monkeypatch):
    from sqlalchemy import func, select
    from app.models import CodeExecution
    from app.services.python_runner import WorkerResult
    monkeypatch.setattr("app.services.python_runner._run_worker", lambda *args: WorkerResult("", "internal error", 1, "error", 1))
    assert client.post("/api/python/check", json={"code": "pass"}).status_code == 503
    assert client.post("/api/python/run", json={"code": "pass"}).status_code == 503
    with database() as db:
        assert db.scalar(select(func.count(CodeExecution.id))) == 0
