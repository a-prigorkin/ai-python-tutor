import json
from pathlib import Path
import re
import sqlite3

from sqlalchemy import create_engine

from app.i18n import catalog, current_language, t, UITranslator
from app.migrations import migrate_database
from app.services.ollama_service import OllamaService


def test_catalog_languages_and_parameters_match():
    for source, entry in catalog().items():
        assert set(entry) == {'ru', 'kk', 'en'}, source
        fields = set(re.findall(r'\{(\w+)\}', source))
        for language, value in entry.items():
            assert value.strip()
            assert set(re.findall(r'\{(\w+)\}', value)) == fields, (source, language)


def test_language_persists_and_old_settings_clients_preserve_it(client):
    response = client.patch('/api/settings/language', json={'language': 'kk'})
    assert response.status_code == 200
    settings = client.get('/api/settings').json()
    assert settings['language'] == 'kk'
    settings.pop('language')
    assert client.post('/api/settings', json=settings).json()['settings']['language'] == 'kk'
    assert client.get('/chat').text.startswith('<!DOCTYPE html>')
    assert '<html lang="kk">' in client.get('/chat').text
    assert client.patch('/api/settings/language', json={'language': 'kz'}).status_code == 422
    assert client.get('/settings', headers={'X-App-Language': 'xx'}).status_code == 422


def test_model_requests_use_selected_language_without_changing_saved_content(client, monkeypatch):
    prompts = []
    def answer(self, *args, **kwargs):
        prompts.append(kwargs['system_prompt'])
        return 'Учитель\n```python\nprint("Сообщение")\n```'
    monkeypatch.setattr(OllamaService, 'chat', answer)
    client.patch('/api/settings/language', json={'language': 'kk'})
    first = client.post('/api/chat', json={'message': 'Учитель'}).json()
    assert 'Барлық жауапты қазақ тілінде' in prompts[-1]
    assert first['user_message']['content'] == 'Учитель'
    second = client.post('/api/chat', headers={'X-App-Language': 'en'}, json={'message': 'Следующий шаг', 'session_id': first['session_id']}).json()
    assert 'Always answer in English' in prompts[-1]
    assert second['assistant_message']['content'] == first['assistant_message']['content']
    assert client.get('/api/settings').json()['language'] == 'kk'
    client.post('/api/code/explain', headers={'X-App-Language': 'en'}, json={'code': 'print(1)'})
    assert 'Always answer in English' in prompts[-1]
    assert current_language.get() is None


def test_exercises_and_grading_use_language(client, monkeypatch):
    prompts = []
    def answer(self, *args, **kwargs):
        prompts.append(kwargs['system_prompt'])
        if 'is_correct' in kwargs['format']['properties']:
            return json.dumps({'is_correct': True, 'feedback_markdown': 'Correct', 'summary': 'Good', 'next_step': 'Try again'})
        return json.dumps({'title': 'Print', 'description': 'Print a number', 'hint': 'Use print'})
    monkeypatch.setattr(OllamaService, 'chat', answer)
    header = {'X-App-Language': 'en'}
    exercise = client.post('/api/exercises/generate', headers=header, json={'topic': 'Print', 'difficulty': 'Easy'}).json()['exercise']
    result = client.post('/api/exercises/check', headers=header, json={'exercise_id': exercise['id'], 'solution': 'print(1)'}).json()
    assert all('Always answer in English' in p for p in prompts)
    assert '**Summary:**' in result['attempt']['feedback_markdown']


def test_ui_translation_protects_content_and_escapes_parameters():
    parser = UITranslator('en')
    parser.feed('<button>Отправить</button><div data-i18n-skip>Отправить</div><pre>Отправить\n</pre><textarea placeholder="Сообщение">Отправить</textarea>')
    html = ''.join(parser.parts)
    assert '<button>Send</button>' in html
    assert '<div data-i18n-skip>Отправить</div>' in html
    assert '<pre>Отправить\n</pre>' in html
    assert 'placeholder="Message">Отправить</textarea>' in html
    assert t('Запрещён импорт `os`.', 'kk') == '`os` импорттауға тыйым салынған.'


def test_pages_have_selected_language_and_errors_are_localized(client):
    for route in ['/', '/chat', '/code', '/settings', '/exercises', '/progress']:
        response = client.get(route, headers={'X-App-Language': 'en'})
        assert response.status_code == 200
        assert '<html lang="en">' in response.text
        assert 'data-language-select' in response.text
    response = client.post('/api/chat', headers={'X-App-Language': 'en'}, json={'message': ''})
    assert response.status_code == 422
    assert response.json()['detail'][0]['msg'] == 'The message cannot be empty.'
    response = client.post('/api/chat/sessions/999/activate', headers={'X-App-Language': 'kk'})
    assert response.json()['detail'] == 'Диалог табылмады.'


def test_v1_migration_preserves_settings_and_is_idempotent(tmp_path):
    path = tmp_path / 'old.db'
    with sqlite3.connect(path) as db:
        db.executescript("CREATE TABLE app_settings (id INTEGER PRIMARY KEY, ollama_model TEXT); INSERT INTO app_settings VALUES (1, 'saved'); PRAGMA user_version=1;")
    engine = create_engine(f'sqlite:///{path}')
    migrate_database(engine)
    migrate_database(engine)
    with sqlite3.connect(path) as db:
        assert db.execute('SELECT ollama_model, language FROM app_settings').fetchone() == ('saved', 'ru')
        assert db.execute('PRAGMA user_version').fetchone()[0] == 2
    assert len(list(tmp_path.glob('old.db.backups/*.db'))) == 1
    engine.dispose()


def test_fresh_database_is_current_without_a_spurious_backup(tmp_path, monkeypatch):
    from app import db as db_module
    engine = create_engine(f'sqlite:///{tmp_path / "fresh.db"}')
    monkeypatch.setattr(db_module, 'engine', engine)
    db_module.init_db()
    db_module.init_db()
    with engine.connect() as db:
        assert db.exec_driver_sql('PRAGMA user_version').scalar_one() == 2
        assert 'language' in [row[1] for row in db.exec_driver_sql('PRAGMA table_info(app_settings)')]
    assert not list(tmp_path.glob('*.backups'))
    engine.dispose()


def test_stream_freezes_language_and_localizes_error_after_settings_change(client, database, monkeypatch):
    from app.services.ollama_service import OllamaChunk, OllamaServiceError
    from app.services.settings_service import get_app_settings
    class FakeService:
        async def stream_chat(self, system, *args):
            assert 'Always answer in English' in system
            with database() as db:
                get_app_settings(db).language = 'kk'
                db.commit()
            yield OllamaChunk(content='Answer')
            raise OllamaServiceError('Ollama не ответил вовремя. Попробуйте ещё раз.', 504)
    monkeypatch.setattr('app.services.tutor_service.get_ollama_service', lambda db: FakeService())
    response = client.post('/api/chat/stream', headers={'X-App-Language':'en'}, json={'message':'Вопрос'})
    events = [json.loads(line) for line in response.iter_lines()]
    assert events[0] == {'type':'delta', 'text':'Answer'}
    assert events[-1]['message'] == 'Ollama timed out. Please try again.'
    assert client.get('/api/settings').json()['language'] == 'kk'
