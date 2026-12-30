"""Pruebas de las búsquedas por categoría que pide el planificador."""

from __future__ import annotations

import pytest

from askforever.engine import search
from askforever.engine.router import _clean_searches


class Searcher(search._Search):
    """Búsqueda con las zonas ya cargadas, sin leer la base."""

    def __init__(self):
        self.es = True
        self.lang = 'es'

    def zone_index(self):
        return ({'darnassus': 1657, 'costa oscura': 148, 'auberdine': 442, 'banco': 900,
                 'darkshore': 148}, {1657: 0, 148: 0, 442: 148, 900: 1657})


@pytest.mark.parametrize('question, expected', [
    ('¿Dónde compro en Darnassus bolsas para pieles?', 'darnassus'),
    ('quien vende hilo en auberdine', 'auberdine'),
    ('que se pesca en costa oscura', 'costa oscura'),
    ('donde esta el banco', ''),
    ('auberdine hilo', ''),
    ('', ''),
])
def test_named_zone(question, expected):
    assert Searcher().named_zone(question) == expected


def test_run_adds_the_zone_the_planner_forgot(monkeypatch):
    seen = []

    class Fake:
        def __init__(self, *_args):
            pass

        def named_zone(self, _question):
            return 'darnassus'

        def find_comprar(self, query):
            seen.append(query)
            return ['Bolsa: Chardryn.']

        def find_receta(self, query):
            seen.append(query)
            return []

    monkeypatch.setattr(search, '_Search', Fake)
    found = search.run(object(), [
        {'tipo': 'comprar', 'texto': 'bolsa'},
        {'tipo': 'comprar', 'texto': 'bolsa', 'zona': 'Forjaz'},
        {'tipo': 'receta', 'texto': 'pan'},
    ], {}, 'es', 'bolsas en darnassus')
    assert [query.get('zona') for query in seen] == ['darnassus', 'Forjaz', None]
    assert found.lines == ['Bolsa: Chardryn.']
    assert found.missing == ['receta: pan']


def test_run_survives_a_broken_search(monkeypatch):
    class Fake:
        def __init__(self, *_args):
            pass

        def find_npc(self, _query):
            raise ValueError('sin tabla')

        def find_evento(self, _query):
            return ['Festival: mañana.']

    monkeypatch.setattr(search, '_Search', Fake)
    found = search.run(object(), [{'tipo': 'npc', 'texto': 'x'}, {'tipo': 'evento'}], {})
    assert found.lines == ['Festival: mañana.']
    assert found.sources == ['search:evento']
    assert found.missing == ['npc: x']


def test_run_without_database_or_searches():
    assert search.run(None, [{'tipo': 'npc', 'texto': 'x'}], {}).lines == []
    assert search.run(object(), [], {}).lines == []


def test_every_type_has_its_search():
    assert [kind for kind in search.TYPES if not hasattr(search._Search, 'find_' + kind)] == []
    assert set(search._BY_PLACE) <= set(search.TYPES)


def test_clean_searches_keeps_only_the_catalogue():
    assert _clean_searches([
        {'tipo': 'comprar', 'texto': 'bolsa', 'huecos': '8', 'sql': 'DROP'},
        {'tipo': 'borrar', 'texto': 'x'}, 'npc', {'tipo': 'npc', 'texto': True},
    ]) == [{'tipo': 'comprar', 'texto': 'bolsa', 'huecos': 8}, {'tipo': 'npc'}]


DUNGEONS = [
    {'nombre': 'Sima Ígnea', 'nombre_en': 'Ragefire Chasm', 'ala': None, 'nivel_min': 13,
     'nivel_max': 18, 'faccion': 'Horda'},
    {'nombre': 'Salón de los Feudales', 'nombre_en': 'Hall of Thanes', 'ala': None,
     'nivel_min': 14, 'nivel_max': 20, 'faccion': 'Disputada'},
]


class Dungeons(Searcher):
    def __init__(self, level):
        super().__init__()
        self.level, self.faction = level, 'A'

    def dungeon_rows(self):
        return DUNGEONS

    def entrance_text(self, _name):
        return ''


def test_dungeons_before_the_first_level_say_when_they_start():
    line, = Dungeons(12).find_mazmorras({})
    assert line.startswith('A nivel 12 aún no hay ninguna; se empieza a nivel 13.')
    assert line.index('Salón de los Feudales') < line.index('Sima Ígnea')
    assert 'nivel 13-18 (territorio enemigo)' in line


def test_dungeons_for_the_level():
    assert Dungeons(15).find_mazmorras({})[0].startswith(
        'Mazmorras para nivel 15: Salón de los Feudales')


class Fishing(Searcher):
    zone_id = 148

    def __init__(self):
        super().__init__()
        self.db = self

    def zone_name(self, _area, _lang):
        return 'Costa Oscura'

    def zone_of(self, _query):
        return (148, 'Costa Oscura')

    def table(self, *_args):
        return [{'item_id': item, 'pez': name, 'pez_en': name, 'zone_id': 148} for item, name in (
            (1, 'Mecanismo eléctrico'), (2, 'Caballa'), (3, 'Atún'), (4, 'Ron Rumsey negro'))]

    def in_list(self, _sql, _ids):
        return [{'ID': item, 'ClassID': kind, 'SubclassID': sub} for item, kind, sub in (
            (1, 12, 0), (2, 0, 5), (3, 7, 8), (4, 0, 5))]


def test_fishing_leaves_out_what_is_not_fish():
    assert Fishing().find_pesca({}) == ['Lo que se pesca en Costa Oscura: Atún, Caballa.']


def test_nearest_npcs_without_position(monkeypatch):
    def broken(*_args):
        raise ValueError('sin mapa')

    monkeypatch.setattr(search, '_Search', broken)
    assert search.nearest_npcs(object(), {}, 'es', [1]) == {}


def test_a_chosen_talent_card_drops_the_request_to_choose(monkeypatch):
    from askforever.engine import answer, router
    from askforever.engine.retriever import Facts
    monkeypatch.setattr(answer, 'add_guide_sections', lambda *_: None)
    ask = 'Hay builds de talentos de Druida con orden por nivel para: Combate feral (13).'
    for card, left in (('clase-druid-build-feral-dps-subir', 1), ('clase-druid-rotacion', 2)):
        facts = Facts()
        facts.lines += [ask, 'Ramas de talentos de Druida: Equilibrio']
        answer._apply_plan(router.Plan(ids=[card]), facts, None, {}, 'esES', '')
        assert len(facts.lines) == left


class Trainers(Searcher):
    """Dos instructores de cazador y uno de mago, con el más cercano segundo en la base."""

    def __init__(self):
        super().__init__()
        self.ctx = {'class': 'Cazador'}
        self.faction = 'A'
        self.db = self

    def zone_name(self, zone_id, _lang):
        return {148: 'Costa Oscura'}.get(zone_id)

    def class_trainers(self, mask, _faction, _lang):
        return {4: [{'id': 1, 'name': 'Lejana'}, {'id': 2, 'name': 'Cercano'}],
                128: [{'id': 3, 'name': 'Maga'}]}.get(mask, [])

    def npcs_near(self, ids, zone_id=None):
        places = {2: (1, 2, 'Darnassus', 1657), 1: (9, 1, 'Costa Oscura', 148),
                  3: (5, 3, 'Darnassus', 1657)}
        return [places[npc] for npc in places if npc in ids
                and zone_id in (None, places[npc][3])]


@pytest.mark.parametrize('query, expected', [
    ({'profesion': 'mi clase'}, ['Cercano (Darnassus)', 'Lejana (Costa Oscura)']),
    ({'texto': 'cazador', 'zona': 'Costa Oscura'}, ['Lejana (Costa Oscura)']),
    ({'profesion': 'mago'}, ['Maga (Darnassus)']),
])
def test_class_trainers_nearest_first(query, expected):
    lines = Trainers().find_instructor(query)
    assert len(lines) == 1
    assert lines[0].endswith(': ' + '; '.join(expected) + '.')


def test_class_trainers_leave_other_teachers_alone():
    assert Trainers().class_trainer_lines({'texto': 'maestro de armas'}) == []


class Masters(Trainers):
    def table(self, _key, _sql):
        return [{'arma': 'Bows', 'faccion': 'A', 'npc_id': 1},
                {'arma': 'Two-Handed Swords', 'faccion': 'A', 'npc_id': 2},
                {'arma': 'One-Handed Swords', 'faccion': 'A', 'npc_id': 2},
                {'arma': 'Bows', 'faccion': 'H', 'npc_id': 3}]

    def npc_name(self, npc_id):
        return {1: 'Lejana', 2: 'Cercano', 3: 'Enemigo'}[npc_id]


@pytest.mark.parametrize('query, names', [
    ({'profesion': 'arcos'}, ['Lejana']),
    ({'texto': 'espadas de dos manos'}, ['Cercano']),
    ({'profesion': 'swords'}, ['Cercano']),
    ({'profesion': 'armas'}, ['Cercano', 'Lejana']),
])
def test_weapon_masters_of_your_faction_nearest_first(query, names):
    line, = Masters().find_instructor(query)
    found = sorted((name for name in ('Lejana', 'Cercano', 'Enemigo') if name in line),
                   key=line.index)
    assert found == names


def test_a_class_is_not_a_weapon():
    assert 'clase Mago' in Masters().find_instructor({'profesion': 'mago'})[0]


class Effects(Searcher):
    def rows(self, _sql, params=()):
        return [(5.0,)] if params == (19705, 0) else [(12.0,)]


@pytest.mark.parametrize('text, effect', [
    ('Come 10 s y ganarás $19705s1 p. de aguante y espíritu durante $19705d.',
     '5 p. de aguante y espíritu'),
    ('Aumenta la salud $gdel jugador:de la jugadora; en $s1 p. durante $d.',
     'Aumenta la salud del jugador en 12 p.'),
    ('Restaura $s1 p. de maná.', 'restaura maná'),
    ('Cómeme.', ''),
])
def test_effect_text_fills_in_the_figures(text, effect):
    row = {'texto_es': text, 'texto_en': '', 'hechizo': 7}
    assert Effects().effect_text(row) == effect


class SpellQuests(Searcher):
    """Forma de oso: una cadena para elfos de la noche y otra para tauren."""

    CHAINS = {1: ('Escucha la llamada', '4', '11', 2), 2: ('Claro de la Luna', '4', '11', 3),
              3: ('Cuerpo y corazón', '4', '11', None), 4: ('La llamada', '6', '11', 5),
              5: ('Cuerpo y corazón', '6', '11', None)}

    def __init__(self, race, klass='Druida'):
        super().__init__()
        self.ctx = {'race': race, 'class': klass}

    def cached(self, _key, build):
        return build()

    def rows(self, sql, params=()):
        if 'SELECT DISTINCT n.ID' in sql:
            return [Row(ID=9, Name_lang_esES='Forma de oso', Name_lang='Bear Form')]
        if 'nivel_requerido' in sql:
            return [Row(quest_id=key, titulo=title, titulo_en='', nivel_requerido=10, razas=races,
                        clases=classes, siguiente_cadena=following)
                    for key, (title, races, classes, following) in self.CHAINS.items()]
        if 'WHERE n.Name_lang' in sql:
            return [Row(quest_id=3), Row(quest_id=5)]
        if "rol = 'dador'" in sql:
            return [Row(npc_id=params[0])]
        return []

    def npcs_near(self, ids, zone_id=None):
        return [(float(ids[0]), ids[0], 'Darnassus', 1657)]

    def npc_name(self, npc_id):
        return f'PNJ {npc_id}'


class Row(dict):
    """Fila que se lee por nombre y por posición, como las de SQLite."""

    def __getitem__(self, key):
        return list(self.values())[key] if isinstance(key, int) else dict.__getitem__(self, key)


@pytest.mark.parametrize('race, klass, first, then', [
    ('Elfa de la noche', 'Druida', '«Escucha la llamada», la da PNJ 1',
     '«Claro de la Luna», «Cuerpo y corazón».'),
    ('Tauren', 'Druida', '«La llamada», la da PNJ 4', 'en orden: «Cuerpo y corazón».'),
    ('Humano', 'Paladín', '«Escucha la llamada», la da PNJ 1', '«Cuerpo y corazón».'),
])
def test_quest_that_teaches_a_spell_starts_with_your_first_quest(race, klass, first, then):
    lines = SpellQuests(race, klass).find_mision({'texto': 'forma de oso'})
    assert len(lines) == 1
    assert first in lines[0] and lines[0].endswith(then)


class Uses(Searcher):
    def rows(self, _sql, _params=()):
        recipes = [('Costura', f'Camisa {number}') for number in range(6)]
        return [Row(receta_id=number, profesion=prof, profesion_en='', objeto=name, objeto_en='',
                    nombre='', nombre_en='')
                for number, (prof, name) in enumerate([('Ingeniería', 'Granada'), *recipes])]


def test_uses_of_a_material_by_profession():
    assert Uses().uses_text(1) == ('Costura (6): Camisa 0, Camisa 1, Camisa 2, Camisa 3…; '
                                   'Ingeniería (1): Granada')


@pytest.mark.parametrize('question, expected', [
    ('¿cómo consigo la forma de oso?', 'forma de oso'),
    ('how do I get bear form', 'bear form'),
    ('cómo consigo oro', ''),
])
def test_question_names_a_spell_that_a_quest_teaches(question, expected):
    assert SpellQuests('Tauren').quest_spell_in(question) == expected


def test_run_looks_for_the_quest_the_planner_forgot(monkeypatch):
    monkeypatch.setattr(search, '_Search', lambda *_args: SpellQuests('Tauren'))
    found = search.run(object(), [], {}, 'es', '¿cómo consigo la forma de oso?')
    assert found.sources == ['search:mision'] and '«La llamada»' in found.lines[0]
    assert not search.run(object(), [], {}, 'es', 'qué hace la forma de oso').lines


def test_an_exact_english_name_beats_a_loose_translation():
    rows = [(1, 'Guantes de tela de seda', 'Silkweb Gloves'), (2, 'Paño de seda', 'Silk Cloth')]
    searcher = SpellQuests('Tauren')
    assert searcher.by_name('x', lambda: rows, {'texto': 'tela de seda', 'en': 'Silk Cloth'}) \
        == [rows[1]]
    assert searcher.by_name('x', lambda: rows, {'texto': 'tela de seda'}) == [rows[0]]
