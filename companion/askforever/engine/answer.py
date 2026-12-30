"""Motor de respuesta: mensaje de la tira -> respuesta breve de la IA."""

from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass, field, replace
from typing import Optional

from askforever import config
from askforever.data.glossary import spanish_names
from askforever.data.wowdb import normalize
from askforever.engine import router, search
from askforever.engine.prompt import _detect_question_language, build_prompt
from askforever.engine.retriever import (PROFESSION_KEYWORDS, add_guide_sections,
                                         is_profession_question, is_travel_question,
                                         names_zone, retrieve, TALENT_CHOICE_LABELS,
                                         _GUIDE_LABELS)
from askforever.providers.openai_compat import ProviderError

LOGGER = logging.getLogger(__name__)

MAX_ANSWER = 2500

_INVALID_TEXT = {
    'es': 'No se entendió la pregunta recibida.',
    'en': 'The received question could not be read.',
}
_UNKNOWN_TEXT = {
    'es': 'No se pudo obtener la respuesta de la IA. Inténtalo de nuevo.',
    'en': 'Could not get an answer from the AI. Try again.',
}

_WEB_SEARCH_SYSTEM = (
    "You turn a World of Warcraft player's question into wiki searches. Output ONLY 1 to 3 "
    'search terms, one per line, 2 to 4 words each, in English, using in-game names as wiki '
    'page titles (for example: Expert Fishing, Fishing trainer, Expert First Aid, Darkshore). '
    'No explanations, no numbering, no quotes, no thinking.'
)
_ROUTE_PHRASES = ('cómo voy', 'como voy', 'cómo llego', 'como llego', 'cómo ir',
                  'como ir', 'how do i get', 'how to get', 'route')
_WEB_MAX_EXCERPTS = 3
_WEB_MAX_SEARCHES = 3
_FOLLOW_UP_STARTS = {'y', 'e', 'pero', 'entonces', 'and', 'but', 'so'}
_FOLLOW_UP_POINTERS = {'ese', 'esa', 'eso', 'esos', 'esas', 'alli', 'ahi', 'that', 'those',
                       'there'}
_FOLLOW_UP_MAX_WORDS = 9
_FOLLOW_UP_PHRASES = (
    'mas opciones', 'otra opcion', 'otras opciones', 'hay mas', 'no hay mas',
    'alguna mas', 'algo mas', 'any other', 'more options', 'anything else',
    'what else',
)


def is_follow_up(question) -> bool:
    """Pregunta corta que continúa la anterior («y para subir de nivel, ¿cuál?»)."""
    normalized = normalize(str(question or ''))
    words = re.findall(r'[a-z0-9]+', normalized)
    if not words or len(words) > _FOLLOW_UP_MAX_WORDS:
        return False
    return (words[0] in _FOLLOW_UP_STARTS
            or any(word in _FOLLOW_UP_POINTERS for word in words)
            or any(phrase in normalized for phrase in _FOLLOW_UP_PHRASES))


@dataclass
class Answer:
    """Respuesta del motor con su estado y metadatos."""

    ok: bool
    text: str
    lang: str
    detail: str = ''
    elapsed_ms: int = 0
    question: str = ''
    facts: list[str] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)
    facts_text: str = ''
    web_titles: list[str] = field(default_factory=list)
    router: str = 'off'


def _is_spanish(lang) -> bool:
    return lang in ('esES', 'esMX')


def _document(data) -> Optional[dict]:
    try:
        document = json.loads(bytes(data).decode('utf-8'))
    except (UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
        return None
    return document if isinstance(document, dict) else None


def parse_message(data: bytes) -> Optional[dict]:
    """Valida el mensaje JSON de la tira; None si no sirve."""
    message = _document(data)
    if message is None:
        return None
    if message.get('v') != 1:
        return None
    question = message.get('q')
    if not isinstance(question, str) or not question.strip():
        return None
    return message


def _detect_lang(data) -> str:
    message = _document(data)
    if isinstance(message, dict) and _is_spanish(message.get('lang')):
        return 'esES'
    return 'enUS'


def _clean_answer(text) -> str:
    text = '' if text is None else str(text)

    lines = []
    for line in text.splitlines():
        stripped = line.lstrip()
        for label in _GUIDE_LABELS:
            if stripped.startswith(label):
                stripped = stripped[len(label):]
                break
        lines.append(stripped)
    text = '\n'.join(lines)
    text = text.replace('**', '').replace('```', '')

    lines = []
    for line in text.splitlines():
        stripped = line.lstrip()
        while stripped.startswith('#'):
            stripped = stripped[1:].lstrip()
        lines.append(stripped)
    lines = [re.sub(r'^(?:[-*•–]\s+|\d+[.)]\s+)', '• ', line).rstrip()
             for line in lines]
    text = re.sub(r'\n{3,}', '\n\n', '\n'.join(lines).strip())

    if len(text) > MAX_ANSWER:
        cut = text[:MAX_ANSWER - 1]
        space = cut.rfind(' ')
        if space > 0:
            cut = cut[:space]
        text = cut.rstrip() + '…'
    return text


def _is_route_question(question: str) -> bool:
    if is_travel_question(question):
        return True
    text = (question or '').lower()
    return any(phrase in text for phrase in _ROUTE_PHRASES)


def _is_route_missing(missing) -> bool:
    for item in missing or []:
        text = str(item).lower()
        if 'ruta' in text or 'route' in text:
            return True
    return False


_TRANSPORT_WORDS = ('barco', 'zepelin', 'tranvia', 'ferry', 'transbordador', 'boat', 'ship', 'zeppelin',
                    'tram')


def needs_web(facts, question, history=None) -> bool:
    """True si conviene buscar en la wiki para completar la respuesta."""
    text = str(question or '').strip()
    if _is_route_question(text):
        return False
    # Los transportes, como las rutas, salen solo de la base (decisión del mantenedor).
    normalized_text = normalize(text)
    if any(word in normalized_text for word in _TRANSPORT_WORDS):
        return False
    if len(text.split()) < 3 and not history:
        return False
    if facts is None:
        return True
    missing = list(getattr(facts, 'missing', None) or [])
    if _is_route_missing(missing):
        return False
    sources = list(getattr(facts, 'sources', None) or [])
    if any(str(source).startswith(('guide:section:', 'zone_quests:'))
           for source in sources):
        return False
    if missing:
        return True
    lines = list(getattr(facts, 'lines', None) or [])
    if not lines:
        return True
    if sources and all(str(source).startswith('panorama:') for source in sources):
        return True
    if is_profession_question(text):
        normalized = normalize(text)
        terms = [keyword for keyword in PROFESSION_KEYWORDS if keyword in normalized]
        if terms and not any(any(term in normalize(line) for term in terms)
                             for line in lines):
            return True
    return False


def _past_question(previous_question, history) -> str:
    if previous_question:
        return str(previous_question).strip()
    if history:
        last = history[-1]
        if isinstance(last, dict):
            return str(last.get('question') or '').strip()
        return str(getattr(last, 'question', '') or '').strip()
    return ''


def _search_user(message, question, previous_question, history) -> str:
    parts = [f'Question: {question}']
    past = _past_question(previous_question, history)
    if past:
        parts.append(f'Previous question: {past}')
    ctx = message.get('ctx') if isinstance(message, dict) else None
    level = None
    race = klass = faction = ''
    if isinstance(ctx, dict):
        level = ctx.get('lvl')
        race = ctx.get('race') or ''
        klass = ctx.get('class') or ''
        faction = ctx.get('fac') or ''
    level_text = '' if level is None else str(level)
    player = f'Player: level {level_text} {race} {klass}, {faction}.'
    parts.append(re.sub(r'\s+', ' ', player))
    return '\n'.join(parts)


def _parse_search_terms(text) -> list[str]:
    """Convierte la respuesta del proveedor en búsquedas cortas de wiki."""
    if not isinstance(text, str):
        return []
    text = re.sub(r'<thought>.*?</thought>', ' ', text, flags=re.IGNORECASE | re.DOTALL)
    terms = []
    seen = set()
    for raw in text.splitlines():
        line = raw.strip()
        if not line or '```' in line or '<' in line or '>' in line or ':' in line:
            continue
        line = re.sub(r'^\s*(?:[-*•]+|\d+[.)])\s*', '', line)
        line = line.strip(' "\'“”‘’«»')
        line = line.strip()
        if not line or len(line.split()) > 6:
            continue
        if not any(char.isalpha() for char in line):
            continue
        key = line.lower()
        if key in seen:
            continue
        seen.add(key)
        terms.append(line)
        if len(terms) >= _WEB_MAX_SEARCHES:
            break
    return terms


def _search_keywords(terms) -> list[str]:
    """Palabras de más de tres letras de las búsquedas, sin repetir."""
    keywords = []
    seen = set()
    for term in terms:
        for word in re.findall(r'[^\W\d_]+', term, flags=re.UNICODE):
            key = word.lower()
            if len(word) > 3 and key not in seen:
                seen.add(key)
                keywords.append(word)
    return keywords


def _excerpt_value(excerpt, name: str) -> str:
    if isinstance(excerpt, dict):
        value = excerpt.get(name)
    else:
        value = getattr(excerpt, name, None)
    return '' if value is None else str(value)


def web_fallback(web, provider, message, facts, question, *, history=None,
                 previous_question=None, queries=None):
    """Consulta la wiki si hace falta; devuelve (extractos, títulos) y nunca lanza.

    Con `queries` ya se ha decidido consultarla y qué buscar.
    """
    if web is None:
        return [], []
    try:
        if not queries:
            if not needs_web(facts, question, history):
                return [], []
            user = _search_user(message, question, previous_question, history)
            response = provider.chat(_WEB_SEARCH_SYSTEM, user, max_tokens=400,
                                     temperature=0.0)
            queries = _parse_search_terms(response)
        keywords = _search_keywords(queries)
        excerpts = []
        seen = set()
        for query in queries:
            try:
                found = web.lookup(query, keywords) or []
            except Exception:
                continue
            for excerpt in found:
                title = _excerpt_value(excerpt, 'title').strip()
                key = title.lower()
                if not title or key in seen:
                    continue
                seen.add(key)
                excerpts.append(excerpt)
        excerpts.sort(key=lambda item: 0 if 'forever' in
                      _excerpt_value(item, 'title').lower() else 1)
        excerpts = excerpts[:_WEB_MAX_EXCERPTS]
        titles = [_excerpt_value(item, 'title').strip() for item in excerpts]
        return excerpts, titles
    except Exception:
        return [], []


@dataclass
class Gathered:
    """Todo lo reunido para responder a una pregunta."""

    facts: object = None
    text: str = ''
    sources: list[str] = field(default_factory=list)
    web_excerpts: list = field(default_factory=list)
    web_titles: list[str] = field(default_factory=list)
    no_info: bool = False
    glossary: object = None
    router: str = 'off'


def _route_answered(facts, question, db, spanish) -> bool:
    """Un viaje con su ruta (o a un sitio conocido) sale de los datos: no hay más que mirar."""
    if not is_travel_question(question):
        return False
    if any(str(source).startswith(('route', 'flights')) for source in facts.sources):
        return True
    return names_zone(db, question, 'es' if spanish else 'en')


def _apply_plan(plan, facts, db, ctx, lang, question) -> str:
    if plan.searches:
        facts.add_found(search.run(db, plan.searches, ctx, lang, question))
    if plan.ids:
        add_guide_sections(facts, db, plan.ids, lang)
        if any('-build-' in card or '-talentos' in card for card in plan.ids):
            # Con la ruta ya elegida, sobra pedirle al jugador que elija una.
            facts.lines[:] = [line for line in facts.lines
                              if not line.startswith(TALENT_CHOICE_LABELS)]
    done = plan.ids + [source for source in facts.sources if source.startswith('search:')]
    return 'ok:' + ','.join(done) if done else 'empty'


def _wants_web(plan, facts, question, history) -> bool:
    if facts is not None and facts.direct:
        return False
    if plan is not None and facts is not None and not plan.ids:
        # El modelo ha visto el índice y no ha elegido nada: las secciones que solo
        # coinciden por palabras no cuentan como respuesta.
        facts = replace(
            facts, lines=[line for line in facts.lines if not line.startswith(_GUIDE_LABELS)],
            sources=[source for source in facts.sources if not source.startswith('guide:')])
    return needs_web(facts, question, history)


def _web_glossary(db, question, lang, excerpts):
    client_spanish = _is_spanish(lang)
    language = _detect_question_language(question, 'es' if client_spanish else 'en')
    if not client_spanish and language != 'es':
        return None
    texts = []
    for excerpt in excerpts:
        texts.append(_excerpt_value(excerpt, 'title'))
        texts.append(_excerpt_value(excerpt, 'text'))
    return spanish_names(db, texts)


def gather(message, provider, *, db=None, history=None, previous_question=None,
           web=None) -> Gathered:
    """Reúne los datos de la base, la guía y la wiki para una pregunta; nunca lanza."""
    result = Gathered()
    lang = message.get('lang') or 'enUS'
    spanish = _is_spanish(lang)
    question = str(message.get('q') or '').strip()
    ctx = message.get('ctx') if isinstance(message.get('ctx'), dict) else {}
    plan = None
    if db is not None:
        try:
            facts = retrieve(message, db)
            previous = str(previous_question).strip() if previous_question else ''
            # Una continuación puede traer datos propios («levear» trae zonas) y aun así
            # referirse al tema anterior (las ramas de talentos): se buscan los dos juntos.
            if previous and ((not facts.lines and not facts.missing)
                             or is_follow_up(question)):
                follow_message = dict(message)
                follow_message['q'] = f'{previous} {question}'.strip()
                follow = retrieve(follow_message, db)
                if follow.lines or follow.missing:
                    facts = follow
            if (provider is not None and config.get_guide_router_enabled()
                    and not _route_answered(facts, question, db, spanish)):
                short = 'es' if spanish else 'en'
                plan = router.plan(provider, question, short, ctx, history)
                result.router = ('fallback' if plan is None
                                 else _apply_plan(plan, facts, db, ctx, short, question))
            result.facts = facts
            result.sources = list(facts.sources)
            result.text = facts.render(lang)
        except Exception:
            LOGGER.exception('No se han podido reunir los datos de la pregunta')
            result = Gathered()
            plan = None

    try:
        use_web = web is not None and _wants_web(plan, result.facts, question, history)
    except Exception:
        LOGGER.exception('No se ha podido decidir si consultar la wiki')
        use_web = False
    if use_web:
        result.web_excerpts, result.web_titles = web_fallback(
            web, provider, message, result.facts, question, history=history,
            previous_question=previous_question, queries=plan.wiki if plan else None)
        result.sources.extend(
            source for source in (f'wiki:{title}' for title in result.web_titles)
            if source not in result.sources)
        result.no_info = not result.web_excerpts and not (result.facts
                                                          and result.facts.lines)
    if result.web_excerpts and db is not None:
        try:
            result.glossary = _web_glossary(db, question, lang, result.web_excerpts)
        except Exception:
            LOGGER.exception('No se ha podido traducir la wiki')
    return result


def answer_message(data: bytes, provider, *, max_tokens=None, db=None, temperature=None,
                   history=None, previous_question=None, web=None) -> Answer:
    """Responde a un mensaje de la tira; nunca lanza."""
    message = parse_message(data)
    if message is None:
        lang = _detect_lang(data)
        text = _INVALID_TEXT['es' if _is_spanish(lang) else 'en']
        return Answer(False, text, lang, detail='invalid')

    lang = message.get('lang') or 'enUS'
    question = str(message.get('q')).strip()
    data_found = gather(message, provider, db=db, history=history,
                        previous_question=previous_question, web=web)
    common = dict(question=question, sources=data_found.sources, facts_text=data_found.text,
                  facts=(data_found.facts.direct + data_found.facts.lines
                         if data_found.facts else []),
                  web_titles=data_found.web_titles, router=data_found.router)

    system, user = build_prompt(message, data_found.text, history=history,
                                web_excerpts=data_found.web_excerpts or None,
                                no_info=data_found.no_info, glossary=data_found.glossary)
    if temperature is None:
        temperature = config.get_temperature()

    started = time.monotonic()
    try:
        response = provider.chat(system, user, max_tokens=max_tokens, temperature=temperature)
    except ProviderError as error:
        elapsed_ms = int((time.monotonic() - started) * 1000)
        return Answer(False, error.user_message(lang), lang, detail=error.kind,
                      elapsed_ms=elapsed_ms, **common)
    except Exception:
        LOGGER.exception('El proveedor ha fallado al responder')
        elapsed_ms = int((time.monotonic() - started) * 1000)
        return Answer(False, _UNKNOWN_TEXT['es' if _is_spanish(lang) else 'en'], lang,
                      detail='unknown', elapsed_ms=elapsed_ms, **common)

    elapsed_ms = int((time.monotonic() - started) * 1000)
    return Answer(True, _clean_answer(response), lang, elapsed_ms=elapsed_ms, **common)
