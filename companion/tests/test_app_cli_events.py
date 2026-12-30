import json
import threading
import time

from askforever import cli
from askforever.capture.grabber import ReceivedMessage


def test_run_companion_activity_helpers_emit_friendly_events(monkeypatch):
    emitted = []
    monkeypatch.setattr(cli, 'emit', lambda *args, **kwargs: emitted.append((args, kwargs)))

    cli._emit_question_event('¿' + 'a' * 100, 'private-id', 'conv-7')
    cli._emit_answer_event(1234, 'private-id', 'respuesta completa')
    cli._emit_answer_error('fallo breve', 'private-id')

    question, answer, error = emitted
    assert question[0][0] == 'question'
    assert question[0][1] == 'Pregunta recibida: ¿' + 'a' * 79
    assert 'private-id' not in question[0][1]
    assert question[1]['detail'] == 'msg_id=private-id conv=conv-7'
    assert answer[0][1] == 'Respuesta enviada en 1,2 s'
    assert answer[0][2] == 'Answer sent in 1.2 s'
    assert answer[1]['detail'].endswith('answer_length=18')
    assert error[0][1] == 'No se pudo responder: fallo breve'
    assert 'private-id' not in error[0][1]


def test_game_data_update_emits_progress_and_friendly_result(monkeypatch, tmp_path):
    emitted = []
    statuses = []
    monkeypatch.setattr(cli, 'emit', lambda *args, **kwargs: emitted.append((args, kwargs)))
    monkeypatch.setattr(cli, 'set_status', lambda *args, **kwargs: statuses.append((args, kwargs)))
    monkeypatch.setattr(cli, 'user_data_dir', lambda: tmp_path / 'data')

    def update(_path, progress):
        progress(10, 100)
        progress(19, 100)
        progress(20, 100)
        return 'updated', '2026.11.17'

    monkeypatch.setattr(cli, 'check_and_update', update)
    assert cli._update_game_data() == ('updated', '2026.11.17')

    assert [item[0][0] for item in emitted].count('update') == 3
    assert emitted[-1][0][1:3] == (
        'Datos actualizados a 2026.11.17', 'Data updated to 2026.11.17')
    assert statuses[-1][0][0] == 'data'
    assert statuses[-1][1]['ok'] is True


class _FakeDb:
    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True


def test_addon_sync_closes_database_during_sync_and_reopens_after(monkeypatch):
    first = _FakeDb()
    opened = []
    state = cli._AddonSync(first, lambda: opened.append(_FakeDb()) or opened[-1],
                           lambda: object())
    state.pending = True
    seen = []

    def sync(_window):
        seen.append((first.closed, state.database))
        return 'patched'

    monkeypatch.setattr(cli, '_sync_addon_data', sync)
    state.sync_if_pending()

    assert seen == [(True, None)]
    assert opened and opened[0].closed is False
    assert state.database is opened[0]
    assert state.pending is False


def test_addon_sync_reopens_database_on_failure_and_retries(monkeypatch):
    first = _FakeDb()
    opened = []
    state = cli._AddonSync(first, lambda: opened.append(_FakeDb()) or opened[-1],
                           lambda: object())
    state.pending = True
    calls = []

    def fail(_window):
        calls.append(first.closed)
        raise RuntimeError('boom')

    monkeypatch.setattr(cli, '_sync_addon_data', fail)
    state.sync_if_pending()

    assert calls == [True]
    assert state.database is opened[0]
    assert state.pending is True

    monkeypatch.setattr(cli, '_sync_addon_data', lambda _window: 'current')
    state.sync_if_pending()
    assert calls == [True]
    assert state.pending is False


def test_addon_sync_keeps_pending_while_responses_are_active(monkeypatch):
    state = cli._AddonSync(_FakeDb(), lambda: _FakeDb(), lambda: object())
    state.pending = True
    calls = []
    monkeypatch.setattr(cli, '_sync_addon_data',
                        lambda _window: calls.append('sync') or 'patched')
    state.use()

    state.sync_if_pending(timeout=0.01)
    assert calls == []
    assert state.pending is True

    state.release()
    state.sync_if_pending(timeout=0.01)
    assert calls == ['sync']
    assert state.pending is False


def test_addon_sync_stops_after_three_error_attempts(monkeypatch):
    state = cli._AddonSync(_FakeDb(), lambda: _FakeDb(), lambda: object())
    state.pending = True
    calls = []
    monkeypatch.setattr(cli, '_sync_addon_data',
                        lambda _window: calls.append('sync') or 'error')

    for _ in range(5):
        state.sync_if_pending()

    assert calls == ['sync', 'sync', 'sync']
    assert state.pending is False


def test_answer_exception_shows_error_without_thinking(monkeypatch):
    data = json.dumps({'v': 1, 'lang': 'esES', 'q': 'hola', 'ctx': {},
                       'wx': 0, 'wy': 0, 'ww': 200, 'wh': 200}).encode('utf-8')
    done = threading.Event()
    views = []
    errors = []

    class Grabber:
        def __init__(self, on_message, fps=30.0):
            self.on_message = on_message
            self.captures = 0
            self.valid_frames = 0
            self.messages = 0
            self.errors = 0

        def run(self, stop_event):
            self.messages = 1
            self.on_message(ReceivedMessage(1, 1, data, 0.0, 0.1))
            done.wait(3.0)

    class Overlay:
        def __init__(self, ttl=30.0):
            self.ttl = ttl

        def show_chat(self, view):
            views.append(view)
            if any(role == 'error' for role, _text in view.entries):
                done.set()

        def show_thinking(self, *_args):
            pass

        def show_answer(self, *_args):
            pass

        def show_error(self, text, _lang):
            errors.append(text)
            done.set()

        def run(self, stop_event=None):
            done.wait(3.0)

        def close(self):
            pass

    def explode(*_args, **_kwargs):
        raise RuntimeError('fallo inesperado')

    monkeypatch.setattr(cli, 'Grabber', Grabber)
    monkeypatch.setattr(cli, 'OverlaySupervisor', Overlay)
    monkeypatch.setattr(cli, 'provider_from_config', lambda: object())
    monkeypatch.setattr(cli, 'answer_message', explode)
    monkeypatch.setattr(cli, 'emit', lambda *args, **kwargs: None)
    monkeypatch.setattr(cli, 'set_status', lambda *args, **kwargs: None)
    monkeypatch.setattr(cli, 'log_detail', lambda *args, **kwargs: None)

    assert cli.main(['run', '--no-data', '--no-web']) == 0
    assert done.is_set()
    assert errors == []
    assert views[-1].entries[-1][0] == 'error'
    assert all(role != 'thinking' for role, _text in views[-1].entries)
