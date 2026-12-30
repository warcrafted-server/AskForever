"""Planificador: con una llamada al modelo decide qué mirar para responder a la pregunta."""

from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from askforever.engine import search
from askforever.engine.guide import build_toc

PLAN_SYSTEM = (
    'Preparas la búsqueda de datos para responder a un jugador de WoW Forever (como WoW '
    'Classic, con cambios propios). NO respondas a la pregunta. Devuelve SOLO un JSON: '
    '{"ids": [], "buscar": [], "wiki": []}\n'
    '\n'
    '"ids": identificadores (hasta 3) de las secciones del ÍNDICE que responden a la pregunta, '
    'de la más a la menos útil. Sirven para consejos, talentos, rotaciones, equipo y '
    'novedades de Forever. [] si ninguna responde.\n'
    '\n'
    '"buscar": hasta 3 búsquedas en la base del juego, cada una {"tipo": "...", ...}. Tipos y '
    'claves:\n'
    '- objeto: qué es un objeto concreto y de dónde sale (quién lo suelta, vende o fabrica). '
    'texto, en\n'
    '- comprar: tiendas de una CLASE de objeto. texto = una de: ' + ', '.join(search.CATEGORIES)
    + '. huecos (casillas de una bolsa, solo si las dice)\n'
    '- npc: dónde está un personaje o criatura con nombre propio. texto, en\n'
    '- jefe: qué suelta un jefe. texto (o "final" si piden el último), zona = su mazmorra\n'
    '- mazmorra: datos de una mazmorra concreta: entrada, nivel, jefes. texto, en\n'
    '- mazmorras: cuáles hay para un nivel, por cuál empezar, desde qué nivel se hacen, o cuáles '
    'hay en una zona o ciudad. nivel, zona\n'
    '- nodo: dónde hay una veta de mineral o una hierba. texto, en\n'
    '- pesca: qué se pesca en una zona, o dónde se pesca un pez. zona o texto, en\n'
    '- instructor: quién enseña una PROFESIÓN, o cómo se aprende y cuánto vale su siguiente '
    'rango (oficial, experto, artesano); y dónde está el instructor de una CLASE, donde se '
    'aprenden sus habilidades. profesion (o la clase: "mi clase" si no dice cuál), habilidad '
    '(la que ya tiene en la profesión). También quién enseña a usar un tipo de ARMA: profesion = '
    'el arma ("arcos", "espadas de dos manos", o "armas" si no dice cuál)\n'
    '- servicio: el más cercano. texto = subasta, banco, vuelo, posada, montura, componentes, '
    'reparar, establo o campo de batalla\n'
    '- recetas: qué recetas aprender de una profesión con una habilidad, o cuáles dan una '
    'estadística (texto = aguante, agilidad, maná…). profesion, habilidad, texto, en\n'
    '- receta: materiales y origen de una receta CONCRETA o un objeto fabricado, nunca de una '
    'profesión entera. texto, en\n'
    '- profesion: cómo subir una profesión. profesion, habilidad (desde), hasta\n'
    '- evento: fechas de un evento del calendario. texto, en\n'
    '- mision: una misión por su nombre, o la que enseña una habilidad de clase (texto = la '
    'habilidad: "forma de oso"). texto, en\n'
    '- misiones_zona: misiones de una zona. zona, nivel\n'
    '- mascota: dónde domar una bestia (cazador). texto, en = familia o nombre\n'
    '- zonas_nivel: zonas para subir de nivel. nivel\n'
    '"texto" es el nombre corto tal como saldría en el juego en español, corrigiendo faltas '
    'de ortografía; "en", el mismo nombre en inglés si lo sabes. "zona" (en cualquier tipo) '
    'SIEMPRE que la pregunta nombre un sitio, y SOLO entonces: sin ella se busca lo más cercano '
    'al jugador. No inventes '
    'números: "nivel" y "habilidad" solo si los dice o están en los datos del jugador. [] si '
    'la pregunta es de cómo llegar a un sitio o ninguna búsqueda ayuda.\n'
    '\n'
    '"wiki": 1 a 3 títulos de página en inglés, de 1 a 4 palabras, por si lo anterior no '
    'encuentra nada.\n'
    '\n'
    'Ejemplos:\n'
    '«donde compro bolsas baratas de 8» → {"ids": [], "buscar": [{"tipo": "comprar", "texto": '
    '"bolsa", "huecos": 8}], "wiki": ["Bag vendor"]}\n'
    '«quien suelta tela de lana» → {"ids": [], "buscar": [{"tipo": "objeto", "texto": "tela de '
    'lana", "en": "Wool Cloth"}], "wiki": ["Wool Cloth"]}\n'
    '«entrada a la mazmorra de ventormenta» → {"ids": [], "buscar": [{"tipo": "mazmorras", '
    '"zona": "Ventormenta"}], "wiki": ["The Stockade"]}\n'
    '«a que nivel empiezo mazmorras y por cual» (jugador de nivel 12) → {"ids": [], "buscar": '
    '[{"tipo": "mazmorras", "nivel": 12}], "wiki": ["Dungeons by level"]}\n'
    '«donde consigo cocina de experto y cuanto vale» → {"ids": [], "buscar": [{"tipo": '
    '"instructor", "profesion": "cocina", "habilidad": 150}], "wiki": ["Expert Cookbook"]}\n'
    '«bolsas de hierbas en Orgrimmar» → {"ids": [], "buscar": [{"tipo": "comprar", "texto": '
    '"bolsa_hierbas", "zona": "Orgrimmar"}], "wiki": ["Herb bag"]}\n'
    '«como subo mineria de 65 a 125» → {"ids": [], "buscar": [{"tipo": "profesion", '
    '"profesion": "minería", "habilidad": 65, "hasta": 125}], "wiki": ["Mining"]}'
)
MAX_IDS = 3
MAX_SEARCHES = 3
MAX_WIKI = 3
MAX_PAST_ANSWER = 200
PLAN_TIMEOUT = 10.0

_TEXT_KEYS = ('texto', 'en', 'zona', 'profesion')
_NUMBER_KEYS = ('habilidad', 'hasta', 'nivel', 'huecos')


@dataclass
class Plan:
    """Lo que el modelo propone mirar, ya comprobado contra el catálogo."""

    ids: list[str] = field(default_factory=list)
    searches: list[dict] = field(default_factory=list)
    wiki: list[str] = field(default_factory=list)


def _spanish(lang) -> bool:
    return str(lang).lower().startswith('es')


def _player_line(ctx, spanish: bool) -> str:
    if not isinstance(ctx, dict):
        return ''
    parts = []
    level = ctx.get('lvl')
    if level is not None and str(level).strip():
        parts.append(('nivel ' if spanish else 'level ') + str(level).strip())
    for key in ('race', 'class', 'fac'):
        value = str(ctx.get(key) or '').strip()
        if value:
            parts.append(value)
    zone = str(ctx.get('zone') or '').strip()
    if zone:
        parts.append(('está en ' if spanish else 'is in ') + zone)
    profile = ctx.get('pf')
    skills = profile.get('prof') if isinstance(profile, dict) else None
    for skill in skills if isinstance(skills, list) else []:
        if isinstance(skill, (list, tuple)) and len(skill) >= 2:
            parts.append(f'{skill[0]} {skill[1]}')
    if not parts:
        return ''
    return ('Jugador: ' if spanish else 'Player: ') + ', '.join(parts) + '.'


def _past_turn(history) -> tuple[str, str]:
    if not history:
        return '', ''
    last = history[-1]
    get = last.get if isinstance(last, dict) else lambda name: getattr(last, name, None)
    return (str(get('question') or '').strip(),
            ' '.join(str(get('answer') or '').split())[:MAX_PAST_ANSWER])


def _user_message(question, lang, ctx, history, toc) -> str:
    spanish = _spanish(lang)
    parts = []
    player = _player_line(ctx, spanish)
    if player:
        parts.append(player)
    previous, answer = _past_turn(history)
    if previous:
        parts.append(('Pregunta anterior: ' if spanish else 'Previous question: ') + previous)
        if answer:
            parts.append(('Se le respondió: ' if spanish else 'It was answered: ') + answer)
    if toc:
        parts.append('ÍNDICE:' if spanish else 'INDEX:')
        parts.extend(line for _identifier, line in toc)
    parts.append(('Pregunta: ' if spanish else 'Question: ') + str(question or '').strip())
    return '\n'.join(parts)


def _first_json_object(text):
    if not isinstance(text, str):
        return None
    decoder = json.JSONDecoder()
    for match in re.finditer(r'\{', text):
        try:
            value, _end = decoder.raw_decode(text[match.start():])
        except ValueError:
            continue
        if isinstance(value, dict):
            return value
    return None


def _clean_text(value) -> str:
    return ' '.join(str(value).split())[:60] if isinstance(value, (str, int)) else ''


def _clean_searches(raw) -> list[dict]:
    """Solo tipos y claves del catálogo, con valores de una forma que la búsqueda entiende."""
    searches = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict) or item.get('tipo') not in search.TYPES:
            continue
        query = {'tipo': item['tipo']}
        for key in _TEXT_KEYS:
            text = _clean_text(item.get(key))
            if text and not isinstance(item.get(key), bool):
                query[key] = text
        for key in _NUMBER_KEYS:
            match = re.fullmatch(r'\s*(\d{1,3})\s*', str(item.get(key) or ''))
            if match and int(match.group(1)):
                query[key] = int(match.group(1))
        if query not in searches:
            searches.append(query)
    return searches[:MAX_SEARCHES]


def _clean_wiki(raw) -> list[str]:
    terms = []
    for item in raw if isinstance(raw, list) else []:
        term = _clean_text(item) if isinstance(item, str) else ''
        if term and len(term.split()) <= 6 and term not in terms:
            terms.append(term)
    return terms[:MAX_WIKI]


def plan(provider, question, lang, ctx, history=None, timeout=PLAN_TIMEOUT) -> Plan | None:
    """Pide al modelo qué mirar; nunca lanza y devuelve None si falla."""
    try:
        try:
            toc = build_toc(lang, ctx, question)
        except Exception:
            toc = []
        executor = ThreadPoolExecutor(max_workers=1)
        try:
            response = executor.submit(
                provider.chat, PLAN_SYSTEM, _user_message(question, lang, ctx, history, toc),
                max_tokens=400, temperature=0).result(timeout=timeout)
        finally:
            executor.shutdown(wait=False)
    except Exception:
        return None

    payload = _first_json_object(response)
    if payload is None or not any(isinstance(payload.get(key), list)
                                  for key in ('ids', 'buscar')):
        return None
    known = {identifier for identifier, _line in toc}
    raw_ids = payload.get('ids')
    ids = [value for value in dict.fromkeys(
               item for item in (raw_ids if isinstance(raw_ids, list) else [])
               if isinstance(item, str))
           if value in known]
    return Plan(ids[:MAX_IDS], _clean_searches(payload.get('buscar')),
                _clean_wiki(payload.get('wiki')))
