"""Estado puro del chat anclado al panel de conversación del addon."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

MAX_QUESTIONS = 20
SPANISH = ('esES', 'esMX')


@dataclass(frozen=True)
class ChatView:
    """Vista inmutable que el overlay puede dibujar o ignorar."""

    entries: tuple[tuple[str, str], ...]
    rect: Optional[tuple[int, int, int, int]]
    visible: bool
    scroll: int = 0


def _valid_rect(rect):
    if not isinstance(rect, (tuple, list)) or len(rect) != 4:
        return None
    if any(isinstance(value, bool) or not isinstance(value, int) for value in rect):
        return None
    x, y, width, height = rect
    if width <= 0 or height <= 0:
        return None
    return (x, y, width, height)


class ChatSession:
    """Conversación independiente de tkinter; el llamador decide si dibujarla."""

    def __init__(self):
        self.conv = None
        self.entries = []
        self.rect = None
        self.window_open = False
        self.last_turn = 0
        self._entry_turns = []

    def _view(self, scroll=0) -> ChatView:
        visible = (self.window_open and self.rect is not None
                   and bool(self.entries))
        return ChatView(tuple(self.entries), self.rect, visible, scroll)

    def _reset_entries(self) -> None:
        self.entries = []
        self._entry_turns = []

    def _append(self, role: str, text: str, turn=None) -> None:
        self.entries.append((role, text))
        self._entry_turns.append(turn)

    def _trim(self) -> None:
        question_indexes = [index for index, (role, _text) in enumerate(self.entries)
                            if role == 'question']
        if len(question_indexes) > MAX_QUESTIONS:
            cut = question_indexes[-MAX_QUESTIONS]
            del self.entries[:cut]
            del self._entry_turns[:cut]

    def _replace_last_thinking(self, role: str, text: str) -> None:
        for index in range(len(self.entries) - 1, -1, -1):
            if self.entries[index][0] == 'thinking':
                self.entries[index] = (role, text)
                return
        self._append(role, text)

    def _replace_turn_thinking(self, role: str, text: str, turn) -> bool:
        for index in range(len(self.entries) - 1, -1, -1):
            if (self._entry_turns[index] == turn
                    and self.entries[index][0] == 'thinking'):
                self.entries[index] = (role, text)
                return True
        return False

    def _respond(self, conv, role: str, text, turn=None,
                 question=None) -> Optional[ChatView]:
        if self.rect is None:
            return None
        text = '' if text is None else str(text)
        if conv == self.conv and turn is not None:
            if self._replace_turn_thinking(role, text, turn):
                return self._view()
        if conv != self.conv or turn is not None:
            if question is not None:
                self._append('question', str(question))
            self._append(role, text)
            self._trim()
            return self._view()
        self._replace_last_thinking(role, text)
        return self._view()

    def question(self, conv, text, rect, lang) -> Optional[ChatView]:
        rect = _valid_rect(rect)
        if rect is None:
            self.conv = conv
            self._reset_entries()
            self.rect = None
            self.window_open = False
            return None
        self.window_open = True
        self.rect = rect
        if conv != self.conv:
            self._reset_entries()
            self.conv = conv
        self.last_turn += 1
        turn = self.last_turn
        self._append('question', '' if text is None else str(text), turn)
        thinking = 'Pensando…' if lang in SPANISH else 'Thinking…'
        self._append('thinking', thinking, turn)
        self._trim()
        return self._view()

    def answer(self, conv, text, turn=None,
               question=None) -> Optional[ChatView]:
        return self._respond(conv, 'answer', text, turn=turn, question=question)

    def error(self, conv, text, turn=None,
              question=None) -> Optional[ChatView]:
        return self._respond(conv, 'error', text, turn=turn, question=question)

    def ui(self, event, conv, rect, scroll=0) -> ChatView:
        if event == 'scroll':
            if isinstance(scroll, bool) or not isinstance(scroll, int):
                scroll = 0
            return self._view(max(-50, min(50, scroll)))
        if event == 'close':
            self.window_open = False
            return self._view()
        rect = _valid_rect(rect)
        # Sin posición (p. ej. la ventana aún sin dibujar) se conserva el último recuadro conocido.
        if event == 'open':
            self.window_open = True
            if rect is not None:
                self.rect = rect
            if conv != self.conv:
                self._reset_entries()
                self.conv = conv
            return self._view()
        if event == 'move' and rect is not None:
            self.rect = rect
        return self._view()
