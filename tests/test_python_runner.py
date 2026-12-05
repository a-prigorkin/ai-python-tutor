from app.services.python_runner import build_error_explanation_message, run_python_code
from app.utils import extract_python_code_blocks


def test_python_runner_success():
    result = run_python_code("print('hello')\nprint(2 + 2)")

    assert result.success is True
    assert result.exit_code == 0
    assert result.stderr == ""
    assert "hello" in result.stdout
    assert "4" in result.stdout
    assert result.duration_ms >= 0


def test_python_runner_syntax_error():
    result = run_python_code("for i in range(3)\n    print(i)")

    assert result.success is False
    assert result.blocked is False
    assert result.exit_code == 1
    assert "Синтаксическая ошибка" in result.stderr


def test_python_runner_blocked_import():
    result = run_python_code("import os\nprint('x')")

    assert result.success is False
    assert result.blocked is True
    assert "Запрещён импорт `os`." in result.stderr


def test_python_runner_blocked_call():
    result = run_python_code("open('demo.txt', 'w')")

    assert result.success is False
    assert result.blocked is True
    assert "Запрещён вызов `open()`." in result.stderr


def test_extract_python_code_blocks_only_returns_python():
    markdown = """
Текст

```python
print("one")
```

```js
console.log("two")
```

```py
print("three")
```
"""

    blocks = extract_python_code_blocks(markdown)

    assert len(blocks) == 2
    assert blocks[0].language == "python"
    assert blocks[0].code == 'print("one")\n'
    assert blocks[1].language == "py"
    assert blocks[1].code == 'print("three")\n'


def test_build_error_explanation_message_contains_context():
    prompt = build_error_explanation_message(
        code="print(value)",
        stderr="NameError: name 'value' is not defined",
        stdout="",
        exit_code=1,
    )

    assert "print(value)" in prompt
    assert "NameError" in prompt
    assert "Exit code: 1" in prompt
