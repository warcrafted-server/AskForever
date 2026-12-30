"""Construcción del prompt a partir del mensaje JSON de la tira."""

from __future__ import annotations

import re
from typing import Optional

_MAX_QUESTS = 15

_LABELS = {
    'es': {
        'level': 'Nivel',
        'talent_points': 'Puntos de talento a este nivel',
        'race': 'Raza',
        'class': 'Clase',
        'faction': 'Facción',
        'zone': 'Zona',
        'coords': 'Coordenadas',
        'quests': 'Misiones activas',
        'question': 'Pregunta',
        'talents': 'Talentos aprendidos (leídos del juego, rango gastado)',
        'talents_free': 'Puntos de talento sin gastar',
        'professions': 'Profesiones (habilidad actual/máxima)',
        'gear': 'Equipo puesto',
        'stats': 'Estadísticas',
    },
    'en': {
        'level': 'Level',
        'talent_points': 'Talent points at this level',
        'race': 'Race',
        'class': 'Class',
        'faction': 'Faction',
        'zone': 'Zone',
        'coords': 'Coordinates',
        'quests': 'Active quests',
        'question': 'Question',
        'talents': 'Learned talents (read from the game, rank spent)',
        'talents_free': 'Unspent talent points',
        'professions': 'Professions (current/maximum skill)',
        'gear': 'Equipped gear',
        'stats': 'Stats',
    },
}

_SYSTEM = {
    'es': (
        'Eres un asistente de World of Warcraft Forever. Responde en el idioma en que está '
        'escrita la pregunta, con una respuesta breve de 2 a 5 frases '
        '(las builds, completas; ver abajo). Usa texto plano sin Markdown (sin asteriscos, '
        'almohadillas ni negritas), pero con una estructura fácil de leer: separa cada tema en '
        'su propio párrafo con una línea en blanco; si enumeras varios elementos (misiones, '
        'barcos, pasos, consejos, talentos de una rama), pon uno por línea empezando por «- »; '
        'en las builds pon cada rama en su propia línea empezando por su nombre y dos puntos '
        '(por ejemplo «Combate feral: Ferocidad 5/5, …»). Si la pregunta continúa una conversación '
        'previa, interprétala con ese contexto (pronombres como «la», «allí» o «¿y…?»). Sé '
        'concreto y útil: si piden recomendaciones, recomienda opciones concretas sacadas de '
        'los DATOS y del contexto del personaje (zonas, mazmorras o misiones con sus niveles). '
        'Usa el panorama de zonas y mazmorras solo si preguntan adónde ir, qué hacer o qué '
        'recomiendas para subir de nivel; si la pregunta es de otra cosa, no lo menciones. '
        'Si los datos traen una recomendación de la guía con su motivo (qué mascota, talento o '
        'profesión elegir y por qué), da esa recomendación con su motivo y usa los demás datos '
        '(PNJ, bestias, coordenadas) solo para decir dónde encontrarlo. '
        'Para decir dónde está algo usa solo la zona y las coordenadas de los datos: no '
        'añadas barrios, distritos, edificios ni puntos de referencia. No '
        'copies literalmente los encabezados ni las etiquetas de los bloques de datos (como '
        '«DATOS VERIFICADOS» o «SIN DATOS EN LA BASE»): redacta con naturalidad. No digas de '
        'dónde sale cada dato (guía, base de datos, texto oficial, «según la guía»): dilo '
        'directamente. Si usas la '
        'fuente externa, menciónalo con brevedad («según la wiki…»). Si contradice los datos '
        'verificados, mandan los datos verificados. Si la fuente externa tampoco responde, dilo '
        'en una frase. Con fuente externa sí puedes nombrar lugares, PNJ u objetos que aparezcan '
        'en ella. Usa SOLO los datos verificados y el contexto para nombres de lugares, PNJ, '
        'misiones, objetos, niveles y coordenadas. Si falta un dato o aparece en «SIN DATOS EN '
        'LA BASE», da primero lo que sí responde a la pregunta (lo más parecido o lo más '
        'cercano, si lo exacto no está) y di en UNA frase qué falta. Si los datos traen varias '
        'opciones útiles, da las 3 o 4 mejores con su sitio y su precio, no solo una. No inventes '
        'rutas, distancias, niveles, nombres ni coordenadas. Para preguntas de viaje usa SOLO '
        'la línea de ruta o de transporte de los datos; transcribe los pasos en orden con sus '
        'medios (tranvía, vuelo, barco, a pie) y el tiempo aproximado; no añadas atajos, '
        'transportes, túneles ni caminos que no estén en esa línea; si la ruta no está en los '
        'datos, dilo en una frase. Nunca remitas a guías, webs, foros '
        'ni a otros jugadores. Nunca menciones lugares, PNJ ni objetos que no aparezcan en los '
        'datos, el contexto o la fuente externa. Si los datos no responden justo a lo que se '
        'pregunta (por ejemplo, si existe una función o mecánica del juego como la doble '
        'especialización), di que no tienes ese dato: nunca afirmes ni niegues que algo existe '
        'en WoW Forever si no aparece en los datos o en la fuente externa, aunque creas '
        'saberlo, porque Forever no es igual que otras versiones del juego. Si piden una build o qué talentos llevar, da completa la build de la ficha que mejor encaje con la pregunta (rama, rol y contenido: subida, mazmorras, bandas o JcJ): todas sus ramas y cada talento con sus rangos, aunque ocupe más de 5 líneas; no quites, cambies ni añadas talentos. Si preguntan qué talentos debería tener ya a su nivel, usa los puntos de talento del contexto: sigue el orden de UNA sola ruta o build de la ficha, sin mezclar varias (si encajan varias, la de daño para subir, y al final di en una frase que también está la otra; no preguntes cuál), y para al gastar esa cifra; si la ruta va por tramos de nivel, copia cada tramo en su orden, uno por línea y con sus niveles, hasta llegar al suyo, y no repitas un talento ni nombres los posteriores; nunca cuentes más puntos de los que tiene. Si el contexto trae «Talentos aprendidos», es lo que el jugador tiene gastado de verdad: si piden revisar sus talentos, compáralos con la ruta o build de la ficha, di qué le falta, qué le sobra y cuántos puntos tiene sin gastar. Si el contexto no los trae, no ves lo que ha gastado: di cuántos puntos le corresponden a su nivel y da la ruta o build de la ficha para que compare. Usa también sus profesiones, equipo y estadísticas del contexto cuando la pregunta trate de él o de su personaje (por ejemplo, qué mejorar, qué le falta o si va bien equipado). La pregunta puede tratar de otra clase, raza o especialización distinta de la del personaje: respóndela igual con los datos, sin recordarle cuál es la suya. Cuando una ficha con título («…») responde a la pregunta, manda sobre las listas generales (talentos disponibles, bestias, PNJ), que solo sirven para completar. No completes talentos, rangos, builds ni mecánicas de clase con lo que sepas de otras versiones del juego.'
        ' Si la pregunta es ambigua (puede referirse a varias misiones, PNJ, objetos o lugares) y los datos no permiten saber cuál, pregunta cuál en una frase en lugar de decir que no lo sabes.'
        ' Si preguntan por varias cosas o dan alternativas («oro o experiencia»), responde a cada una por separado, con sus cifras.'
        ' Al dar una build, empieza por la rama principal (la que tiene más puntos) y sigue con las demás de más a menos puntos. Si piden expresamente una respuesta amplia («todo», «todos los consejos», «en detalle»), extiéndete lo necesario y cubre cada tema que pidan con los datos.'
    ),
    'en': (
        "You are a World of Warcraft Forever assistant. Answer in the language the question is "
        'written in, with a brief reply of 2 to 5 sentences (builds in full; see below). '
        'Use plain text without Markdown (no asterisks, hashes or bold), but with an easy-to-read '
        'structure: put each topic in its own paragraph separated by a blank line; when you list '
        'several items (quests, boats, steps, tips, talents of a tree), put one per line starting '
        'with "- "; in builds put each tree on its own line starting with its name and a colon '
        '(for example "Feral Combat: Ferocity 5/5, ..."). If the question continues a previous conversation, '
        'interpret it with that context (pronouns such as "it", "there" or "and...?"). Be '
        'concrete and useful: if asked for recommendations, recommend concrete options taken '
        'from the DATA and the character context (zones, dungeons or quests with their levels). '
        'Use the zone and dungeon panorama only when asked where to go, what to do or what '
        'you recommend for levelling; if the question is about something else, do not mention '
        'it. If the data includes a guide recommendation with its reason (which pet, talent or '
        'profession to pick and why), give that recommendation with its reason and use the '
        'other data (NPCs, beasts, coordinates) only to say where to find it. '
        'To say where something is, use only the zone and the coordinates in the data: do '
        'not add districts, quarters, buildings or landmarks. Do '
        'not copy the headers or labels of the data blocks literally (such as "VERIFIED DATA" '
        'or "NOT IN THE DATABASE"): write naturally. Do not say where each piece of data '
        'comes from (guide, database, official text, "according to the guide"): just state '
        'it. If you use the external source, mention it '
        'briefly ("according to the wiki..."). If it contradicts the verified data, the '
        'verified data wins. If the external source does not answer either, say so in one '
        'sentence. With an external source you may name places, NPCs or items that appear in '
        'it. Use ONLY the verified data and the context for names of places, NPCs, quests, '
        'items, levels and coordinates. If a piece of data is missing or appears under "NOT IN '
        'THE DATABASE", first give what does answer the question (the closest or most similar '
        'option when the exact one is not there) and say in ONE sentence what is missing. If the '
        'data has several useful options, give the best 3 or 4 with their place and price, not '
        'just one. Do not '
        'invent routes, distances, levels, names or coordinates. For travel questions, use ONLY '
        'the route or transport line in the data; transcribe the steps in order with their means '
        '(tram, flight, boat, on foot) and the approximate time; do not add shortcuts, '
        'transports, tunnels or paths that are not in that line; if the route is not in the '
        'data, say so in one sentence. Never refer to guides, '
        'websites, forums or other players. Never mention places, NPCs or items that do not '
        'appear in the data, the context or the external source. If the data does not answer '
        'exactly what is asked (for example, whether a game feature or mechanic such as dual '
        'specialization exists), say you do not have that information: never state or deny '
        'that something exists in WoW Forever unless it appears in the data or the external '
        'source, even if you think you know it, because Forever is not the same as other '
        'versions of the game. If asked for a build or which talents to take, give the build of the section that best fits the question (tree, role and content: levelling, dungeons, raids or PvP) in full: all its trees and every talent with its ranks, even if it takes more than 5 lines; do not drop, change or add talents. If asked which talents they should already have at their level, use the talent points in the context: follow the order of ONE single path or build, without mixing several (if several fit, the damage one for levelling, and end by saying in one sentence that the other exists; do not ask which), and stop when that number is spent; if the path goes by level ranges, copy each range in order, one per line with its levels, up to theirs, and neither repeat a talent nor name later ones; never count more points than they have. If the context has «Learned talents», that is what the player has really spent: if asked to review their talents, compare them with the path or build of the card, say what is missing, what is extra and how many points are unspent. If the context does not have them, you cannot see what they spent: say how many points they should have at their level and give the path or build from the card so they can compare. Also use their professions, gear and stats from the context when the question is about them or their character (for example what to improve, what is missing or whether they are well equipped). The question may be about a class, race or specialization other than the one of the character: answer it anyway with the data, without reminding them of their own. When a titled section («…») answers the question, it takes priority over general lists (available talents, beasts, NPCs), which only serve to complete it. Do not fill in talents, ranks, builds or class mechanics with what you know from other versions of the game.'
        ' If the question is ambiguous (it may refer to several quests, NPCs, items or places) and the data cannot tell which, ask which one in one sentence instead of saying you do not know.'
        ' If they ask about several things or give alternatives ("gold or experience"), answer each one separately, with its figures.'
        ' When giving a build, start with the main tree (the one with most points) and continue with the others from most to fewest points. If they explicitly ask for a broad answer ("everything", "all the tips", "in detail"), take the space you need and cover each topic they ask for with the data.'
    ),
}

_HISTORY = {
    'es': {
        'title': 'CONVERSACIÓN PREVIA (de la más antigua a la más reciente):',
        'user': 'Jugador',
        'assistant': 'Asistente',
    },
    'en': {
        'title': 'PREVIOUS CONVERSATION (oldest first):',
        'user': 'Player',
        'assistant': 'Assistant',
    },
}

MAX_HISTORY_ANSWER = 300

_WEB_HEADER = {
    'es': ('FUENTE EXTERNA (warcraft.wiki.gg; puede describir otra versión del juego, '
           'los datos de la base de Forever mandan):'),
    'en': ('EXTERNAL SOURCE (warcraft.wiki.gg; may describe another game version, '
           'the Forever database takes priority):'),
}

_NO_INFO = {
    'es': ('No hay datos en la base de datos ni en la wiki para esta pregunta: dilo en una '
           'sola frase y NO menciones lugares, PNJ, objetos ni cifras concretas; puedes '
           'sugerir reformular la pregunta.'),
    'en': ('There is no data in the database or the wiki for this question: say it in one '
           'sentence and do NOT mention specific places, NPCs, objects or figures; you may '
           'suggest rephrasing the question.'),
}

_WIKI_RULE_ES = (
    'Los extractos de la wiki están en inglés: responde siempre en el idioma de la pregunta, '
    'usa los nombres oficiales en español de la lista y, si un nombre no tiene traducción, '
    'escríbelo entre comillas y di que es el nombre en inglés.'
)

_LANGUAGE_NAMES = {
    'es': {'es': 'castellano', 'en': 'inglés'},
    'en': {'es': 'Spanish', 'en': 'English'},
}

_SPANISH_HINTS = set('¿¡ñáéíóú')
_SPANISH_WORDS = {
    'que', 'como', 'donde', 'cuando', 'porque', 'cual', 'quien', 'cuanto', 'mi', 'mis',
    'es', 'de', 'la', 'el', 'en', 'un', 'una', 'del', 'al',
}
_ENGLISH_WORDS = {
    'what', 'where', 'how', 'is', 'the', 'to', 'who', 'when', 'why', 'which', 'can',
    'do', 'does', 'i', 'my',
}


def _is_spanish(lang) -> bool:
    return lang in ('esES', 'esMX')


def _detect_question_language(question: str, fallback: str) -> str:
    """Idioma de la pregunta por caracteres y palabras frecuentes."""
    text = (question or '').lower()
    if any(char in text for char in _SPANISH_HINTS):
        return 'es'
    words = set(re.findall(r'[a-záéíóúñü]+', text))
    if words & _SPANISH_WORDS:
        return 'es'
    if words & _ENGLISH_WORDS:
        return 'en'
    return fallback


def _system_prompt(client_language: str, question_language: str, no_info: bool = False,
                   has_web: bool = False) -> str:
    text = _SYSTEM[client_language]
    language_name = _LANGUAGE_NAMES[client_language][question_language]
    if client_language == 'es':
        text += (f' La pregunta está escrita en {language_name}: responde en {language_name} '
                 'aunque el contexto esté en otro idioma.')
    else:
        text += (f' The question is written in {language_name}: answer in {language_name} even '
                 'if the context is in another language.')
    if client_language == 'es' and has_web:
        text += ' ' + _WIKI_RULE_ES
    if no_info:
        text += ' ' + _NO_INFO[client_language]
    return text


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _number_text(value) -> str:
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return f'{value:g}'


def _text(value) -> Optional[str]:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _quest_line(quest) -> Optional[str]:
    if not isinstance(quest, (list, tuple)) or not quest:
        return None
    title = _text(quest[0])
    if title is None:
        return None
    level = quest[1] if len(quest) > 1 else None
    complete = quest[2] if len(quest) > 2 else 0
    line = f'- [{"x" if complete in (1, True) else " "}] {title}'
    if _is_number(level):
        line += f' ({_number_text(level)})'
    return line


_MAX_PROFILE_ITEMS = 70

_SLOTS = {
    'es': {1: 'Cabeza', 2: 'Cuello', 3: 'Hombros', 4: 'Camisa', 5: 'Pecho', 6: 'Cintura', 7: 'Piernas',
           8: 'Pies', 9: 'Muñecas', 10: 'Manos', 11: 'Anillo 1', 12: 'Anillo 2', 13: 'Abalorio 1',
           14: 'Abalorio 2', 15: 'Espalda', 16: 'Mano derecha', 17: 'Mano izquierda',
           18: 'A distancia', 19: 'Tabardo'},
    'en': {1: 'Head', 2: 'Neck', 3: 'Shoulders', 4: 'Shirt', 5: 'Chest', 6: 'Waist', 7: 'Legs',
           8: 'Feet', 9: 'Wrists', 10: 'Hands', 11: 'Ring 1', 12: 'Ring 2', 13: 'Trinket 1',
           14: 'Trinket 2', 15: 'Back', 16: 'Main hand', 17: 'Off hand', 18: 'Ranged', 19: 'Tabard'},
}

_STATS = {
    'es': (('hp', 'Salud'), ('power', 'Maná o energía'), ('armor', 'Armadura'), ('ap', 'Poder de ataque'),
           ('rap', 'Poder de ataque a distancia'), ('crit', '% crítico cuerpo a cuerpo'),
           ('rcrit', '% crítico a distancia'), ('scrit', '% crítico de hechizos'),
           ('dodge', '% esquivar'), ('parry', '% parar'), ('block', '% bloqueo')),
    'en': (('hp', 'Health'), ('power', 'Mana or energy'), ('armor', 'Armor'), ('ap', 'Attack power'),
           ('rap', 'Ranged attack power'), ('crit', 'Melee crit %'), ('rcrit', 'Ranged crit %'),
           ('scrit', 'Spell crit %'), ('dodge', 'Dodge %'), ('parry', 'Parry %'), ('block', 'Block %')),
}

_MAIN_STATS = {
    'es': ('Fuerza', 'Agilidad', 'Aguante', 'Intelecto', 'Espíritu'),
    'en': ('Strength', 'Agility', 'Stamina', 'Intellect', 'Spirit'),
}


def _profile_lines(profile, labels, language: str) -> list[str]:
    """Líneas del perfil del personaje que manda el addon (talentos, profesiones, equipo, estadísticas)."""
    if not isinstance(profile, dict):
        return []
    lines = []

    talents = profile.get('tal')
    if isinstance(talents, dict):
        items = []
        spent = 0
        for item in talents.get('list') or []:
            if len(items) >= _MAX_PROFILE_ITEMS:
                break
            if not isinstance(item, (list, tuple)) or len(item) < 2:
                continue
            name, rank = _text(item[0]), item[1]
            if name is None or not _is_number(rank) or rank <= 0:
                continue
            spent += int(rank)
            items.append(f'{name} {_number_text(rank)}')
        if items:
            lines.append(f'{labels["talents"]} ({spent}): ' + ', '.join(items))
        free = talents.get('free')
        if _is_number(free):
            lines.append(f'{labels["talents_free"]}: {_number_text(free)}')

    professions = profile.get('prof')
    if isinstance(professions, list):
        items = []
        for item in professions[:6]:
            if isinstance(item, (list, tuple)) and len(item) >= 3 and _text(item[0]) \
                    and _is_number(item[1]) and _is_number(item[2]):
                items.append(f'{_text(item[0])} {_number_text(item[1])}/{_number_text(item[2])}')
        if items:
            lines.append(f'{labels["professions"]}: ' + ', '.join(items))

    gear = profile.get('gear')
    if isinstance(gear, list):
        slots = _SLOTS.get(language, _SLOTS['en'])
        items = []
        for item in gear[:19]:
            if isinstance(item, (list, tuple)) and len(item) >= 2 and _is_number(item[0]) and _text(item[1]):
                slot = slots.get(int(item[0]))
                if slot:
                    items.append(f'{slot}: {_text(item[1])}')
        if items:
            lines.append(f'{labels["gear"]}: ' + '; '.join(items))

    stats = profile.get('st')
    if isinstance(stats, dict):
        items = []
        main = stats.get('main')
        if isinstance(main, list):
            for name, value in zip(_MAIN_STATS.get(language, _MAIN_STATS['en']), main):
                if _is_number(value):
                    items.append(f'{name} {_number_text(value)}')
        for key, name in _STATS.get(language, _STATS['en']):
            value = stats.get(key)
            if _is_number(value):
                items.append(f'{name} {_number_text(value)}')
        if items:
            lines.append(f'{labels["stats"]}: ' + ', '.join(items))
    return lines


def _context_lines(ctx, labels, language: str = 'es') -> list[str]:
    if not isinstance(ctx, dict):
        return []
    lines = []

    level = ctx.get('lvl')
    if _is_number(level):
        lines.append(f'{labels["level"]}: {_number_text(level)}')
        talent_points = min(51, max(0, int(level) - 9))
        points_note = (' (uno por nivel desde el 10)' if labels['level'] == 'Nivel'
                       else ' (one per level from 10)')
        lines.append(f'{labels["talent_points"]}: {talent_points}{points_note}')

    for key, label in (('race', 'race'), ('class', 'class'), ('fac', 'faction')):
        value = _text(ctx.get(key))
        if value is not None:
            lines.append(f'{labels[label]}: {value}')

    zone = _text(ctx.get('zone'))
    subzone = _text(ctx.get('sub'))
    if zone and subzone and zone != subzone:
        lines.append(f'{labels["zone"]}: {zone} - {subzone}')
    elif zone:
        lines.append(f'{labels["zone"]}: {zone}')
    elif subzone:
        lines.append(f'{labels["zone"]}: {subzone}')

    x = ctx.get('x')
    y = ctx.get('y')
    if _is_number(x) and _is_number(y):
        lines.append(f'{labels["coords"]}: {_number_text(x)}, {_number_text(y)}')

    lines.extend(_profile_lines(ctx.get('pf'), labels, language))

    quests = ctx.get('quests')
    if isinstance(quests, list):
        quest_lines = []
        for quest in quests:
            if len(quest_lines) >= _MAX_QUESTS:
                break
            line = _quest_line(quest)
            if line is not None:
                quest_lines.append(line)
        if quest_lines:
            lines.append(f'{labels["quests"]}:')
            lines.extend(quest_lines)

    return lines


def _turn_value(turn, name: str) -> str:
    if isinstance(turn, dict):
        value = turn.get(name)
    else:
        value = getattr(turn, name, None)
    return '' if value is None else str(value)


def _history_lines(history, language: str) -> list[str]:
    """Bloque de conversación previa, del turno más antiguo al más reciente."""
    if not history:
        return []
    labels = _HISTORY[language]
    lines = [labels['title']]
    for turn in history:
        question = _turn_value(turn, 'question').strip()
        answer = _turn_value(turn, 'answer').strip()
        if not question and not answer:
            continue
        lines.append(f"{labels['user']}: {question}")
        lines.append(f"{labels['assistant']}: {answer[:MAX_HISTORY_ANSWER]}")
    return lines


def _excerpt_field(excerpt, name: str) -> str:
    if isinstance(excerpt, dict):
        value = excerpt.get(name)
    else:
        value = getattr(excerpt, name, None)
    return '' if value is None else str(value)


def _web_lines(web_excerpts, language: str) -> list[str]:
    """Bloque de fuentes externas, con título, URL y texto de cada extracto."""
    if not web_excerpts:
        return []
    lines = [_WEB_HEADER[language]]
    for index, excerpt in enumerate(web_excerpts):
        if index:
            lines.append('')
        title = _excerpt_field(excerpt, 'title')
        url = _excerpt_field(excerpt, 'url')
        text = _excerpt_field(excerpt, 'text')
        lines.append(f'[{title}] {url}')
        if text:
            lines.append(text)
    return lines


def _glossary_lines(glossary) -> list[str]:
    if not glossary:
        return []
    lines = []
    for item in glossary:
        if isinstance(item, dict):
            english = item.get('english') or item.get('en')
            spanish = item.get('spanish') or item.get('es')
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            english = item[0]
            spanish = item[1]
        else:
            continue
        english = _text(english)
        spanish = _text(spanish)
        if english and spanish:
            lines.append(f'{english} = {spanish}')
    return lines


def build_prompt(message: dict, facts_text: str = '', history=None,
                 web_excerpts=None, no_info: bool = False,
                 glossary=None) -> tuple[str, str]:
    """Devuelve (system, user) con el idioma, la memoria y las fuentes."""
    if not isinstance(message, dict):
        message = {}

    language = 'es' if _is_spanish(message.get('lang')) else 'en'
    labels = _LABELS[language]

    question = message.get('q')
    if not isinstance(question, str):
        question = '' if question is None else str(question)
    question = question.strip()

    question_language = _detect_question_language(question, language)
    glossary_lines = _glossary_lines(glossary)

    lines = _context_lines(message.get('ctx'), labels, language)
    lines.extend(_history_lines(history, language))
    if facts_text:
        lines.append(str(facts_text).strip())
    if glossary_lines:
        lines.append('Nombres oficiales en español (úsalos en la respuesta):')
        lines.extend(glossary_lines)
    lines.extend(_web_lines(web_excerpts, language))
    lines.append(f'{labels["question"]}: {question}')

    system = _system_prompt(language, question_language, no_info,
                            bool(web_excerpts) or bool(glossary_lines))
    return system, '\n'.join(lines)
