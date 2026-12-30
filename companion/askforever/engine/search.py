"""Búsquedas concretas en la base: el planificador pide qué buscar y aquí se busca.

Cada búsqueda devuelve líneas ya redactadas, con lo más cercano al jugador primero y sin
PNJ de la facción contraria. Nunca lanza: un tipo desconocido o una tabla que falta dan
cero líneas y la búsqueda queda anotada en `missing`.
"""

import json
import logging
import math
import re
from collections import defaultdict
from itertools import groupby
from dataclasses import dataclass, field

from ..data.wowdb import class_mask_from_name, normalize
from .guide import _toc_player_tags
from .retriever import _class_mask_in_question, _class_name, _ctx_level, _faction

LOGGER = logging.getLogger(__name__)

MAX_SEARCHES = 4
_CLASS_WORDS = ('clase', 'class', 'habilidad', 'hechizo', 'abilit', 'spell')

TYPES = (
    'objeto', 'comprar', 'npc', 'jefe', 'mazmorra', 'mazmorras', 'nodo', 'pesca',
    'instructor', 'servicio', 'recetas', 'receta', 'profesion', 'evento', 'mision',
    'misiones_zona', 'mascota', 'zonas_nivel',
)

# Búsquedas que cambian si el jugador nombra un sitio.
_BY_PLACE = ('objeto', 'comprar', 'nodo', 'instructor', 'servicio', 'mascota', 'misiones_zona',
             'mazmorras')

# «¿Cómo consigo la forma de oso?»: pregunta por aprender algo.
_LEARNING = re.compile(r'\b(consig|consegu|aprend|obten|obtien|desbloque|get|learn|unlock|obtain)')

# Etiqueta de raza de las guías -> id de la raza en el juego.
_RACE_IDS = {'HUMAN': 1, 'ORC': 2, 'DWARF': 3, 'NIGHTELF': 4, 'SCOURGE': 5, 'TAUREN': 6,
             'GNOME': 7, 'TROLL': 8, 'SKYBORNE': 95}

# id de profesión: (español, inglés, otras formas de decirlo).
PROFESSIONS = {
    129: ('Primeros auxilios', 'First Aid', ('auxilios', 'vendas')),
    164: ('Herrería', 'Blacksmithing', ('herrero', 'blacksmith')),
    165: ('Peletería', 'Leatherworking', ('peletero', 'leatherworker')),
    171: ('Alquimia', 'Alchemy', ('alquimista', 'alchemist')),
    182: ('Herboristería', 'Herbalism', ('botanica', 'herborista', 'hierbas', 'herbalist')),
    185: ('Cocina', 'Cooking', ('cocinero', 'cook')),
    186: ('Minería', 'Mining', ('minero', 'miner')),
    197: ('Sastrería', 'Tailoring', ('sastre', 'tailor')),
    202: ('Ingeniería', 'Engineering', ('ingeniero', 'engineer')),
    333: ('Encantamiento', 'Enchanting', ('encantador', 'encantamientos', 'enchanter')),
    356: ('Pesca', 'Fishing', ('pescador', 'pescar', 'fisherman')),
    393: ('Desuello', 'Skinning', ('desollar', 'desollador', 'skinner')),
}

# Tipo de arma, como en ext_wh_arma_entrenador: (español, inglés, palabras que lo nombran).
WEAPONS = {
    'Crossbows': ('ballestas', 'crossbows', ('ballesta', 'crossbow')),
    'Bows': ('arcos', 'bows', ('arco', 'bow')),
    'Guns': ('armas de fuego', 'guns', ('arma de fuego', 'armas de fuego', 'rifle', 'pistola', 'gun')),
    'Daggers': ('dagas', 'daggers', ('daga', 'dagger')),
    'Fist Weapons': ('armas de puño', 'fist weapons', ('puno', 'fist')),
    'Polearms': ('armas de asta', 'polearms', ('asta', 'alabarda', 'lanza', 'polearm')),
    'Staves': ('bastones', 'staves', ('baston', 'staff', 'stave')),
    'Thrown': ('armas arrojadizas', 'thrown weapons', ('arrojadiza', 'thrown')),
    'One-Handed Axes': ('hachas de una mano', 'one-handed axes', ('hacha', 'axe')),
    'Two-Handed Axes': ('hachas de dos manos', 'two-handed axes', ('hacha', 'axe')),
    'One-Handed Maces': ('mazas de una mano', 'one-handed maces', ('maza', 'mace')),
    'Two-Handed Maces': ('mazas de dos manos', 'two-handed maces', ('maza', 'mace')),
    'One-Handed Swords': ('espadas de una mano', 'one-handed swords', ('espada', 'sword')),
    'Two-Handed Swords': ('espadas de dos manos', 'two-handed swords', ('espada', 'sword')),
}
# Estadísticas por las que se busca una comida o una poción, en los dos idiomas.
STATS = (
    ('stamina', 'aguante'), ('spirit', 'espiritu'), ('strength', 'fuerza'),
    ('agility', 'agilidad'), ('intellect', 'intelecto'),
    ('attack power', 'poder de ataque'), ('spell', 'hechizos'), ('mana', 'mana'),
    ('speed', 'velocidad'), ('armor', 'armadura'),
)
_EFFECT = re.compile(r'(?:ganarás|recibirás|gain) (.+?) (?:durante|for) \$'
                     r'|((?:[Aa]umenta|[Ii]ncreases) .+?) (?:durante|for) \$')
_ALL_WEAPONS = ('arma', 'weapon')

SERVICES = {
    'auctioneer': ('subastador', 'auctioneer', ('subasta', 'casa de subastas', 'auction house')),
    'banker': ('banquero', 'banker', ('banco', 'bank')),
    'battlemaster': ('maestro de batalla', 'battlemaster', ('campo de batalla', 'battleground')),
    'flightmaster': ('maestro de vuelo', 'flight master', ('vuelo', 'grifo', 'flight', 'gryphon')),
    'innkeeper': ('posadero', 'innkeeper', ('posada', 'inn', 'piedra de hogar')),
    'mount_trainer': ('instructor de equitación', 'riding trainer',
                      ('montura', 'monturas', 'equitacion', 'mount', 'riding')),
    'reagent': ('vendedor de componentes', 'reagent vendor', ('componentes', 'reagent')),
    'repair': ('reparador', 'repairer', ('reparar', 'reparacion', 'repair')),
    'stable_master': ('maestro de establos', 'stable master', ('establo', 'establos', 'stable')),
}

# (clase, subclases) de objeto por categoría, tal como las guarda el cliente.
CATEGORIES = {
    'bolsa': (1, (0,)), 'bolsa_hierbas': (1, (2,)), 'bolsa_encantamiento': (1, (3,)),
    'bolsa_ingenieria': (1, (4,)), 'bolsa_mineria': (1, (6,)), 'bolsa_cuero': (1, (7,)),
    'bolsa_almas': (1, (1,)), 'flechas': (6, (2,)), 'balas': (6, (3,)),
    'carcaj': (11, (2,)), 'bolsa_municion': (11, (3,)), 'comida': (0, (5,)),
    'pocion': (0, (1,)), 'venda': (0, (7,)), 'hacha': (2, (0, 1)), 'arco': (2, (2,)),
    'arma_de_fuego': (2, (3,)), 'maza': (2, (4, 5)), 'espada': (2, (7, 8)),
    'baston': (2, (10,)), 'daga': (2, (15,)), 'ballesta': (2, (18,)), 'varita': (2, (19,)),
    'cana_de_pescar': (2, (20,)), 'escudo': (4, (6,)),
}
_CONTAINERS = (1, 11)

# Lo que no está en ItemSparse llega a v_objeto solo en inglés; el español está aparte.
_ITEMS = (
    '(SELECT o.item_id, COALESCE(CASE WHEN o.nombre_en IS NULL OR o.nombre = o.nombre_en '
    'THEN l.name END, o.nombre) AS nombre, COALESCE(o.nombre_en, o.nombre) AS nombre_en, '
    'o.nivel_objeto, o.nivel_requerido FROM v_objeto o LEFT JOIN ext_item_l10n l '
    "ON l.item_id = o.item_id AND l.locale = 'esES')")

# Clases de objeto que se pescan para comer o usar: comida, pociones y materiales.
_FISH = {(7, 8): 0, (7, 11): 0, (0, 5): 1, (0, 1): 1}
_FISH_JUNK = ('mala pinta', 'rumsey')

FAMILIES = {
    'Araña': ('spider',), 'Lobo': ('wolf', 'loba'), 'Jabalí': ('boar',),
    'Carroñero': ('carrion bird', 'buitre', 'vulture'),
    'Felino': ('cat', 'gato', 'tigre', 'leon', 'pantera', 'tiger', 'lion', 'panther'),
    'Raptor': ('raptor',), 'Oso': ('bear', 'osa'), 'Cangrejo': ('crab',),
    'Gorila': ('gorilla', 'mono'), 'Crocolisco': ('crocolisk', 'cocodrilo', 'crocodile'),
    'Ave rapaz': ('owl', 'buho', 'lechuza', 'bird of prey'), 'Zancudo': ('tallstrider',),
    'Tortuga': ('turtle',), 'Serpiente alada': ('wind serpent',), 'Hiena': ('hyena',),
    'Escórpido': ('scorpid', 'escorpion', 'scorpion'), 'Murciélago': ('bat',),
    'Zorro': ('fox',),
}

EVENTS = {
    'Darkmoon Faire': ('Feria de la Luna Negra', ('luna negra', 'darkmoon')),
    'Feast of Winter Veil': ('Festival de Invierno', ('invierno', 'navidad', 'winter')),
    'Noblegarden': ('Jardín Noble', ('jardin noble', 'pascua', 'noblegarden')),
    "Children's Week": ('Semana de los Niños', ('ninos', 'children')),
    "Hallow's End": ('Halloween', ('halloween', 'hallow', 'santuario')),
    'Harvest Festival': ('Festival de la Cosecha', ('cosecha', 'harvest')),
    'Lunar Festival': ('Festival Lunar', ('festival lunar', 'lunar festival')),
    'Love is in the Air': ('Amor en el Aire', ('amor', 'love')),
    'Midsummer Fire Festival': ('Festival de Fuego del Solsticio de Verano',
                                ('solsticio', 'midsummer', 'fuego')),
    'Stranglethorn Fishing Extravaganza': ('Concurso de pesca de Tuercespina',
                                           ('concurso de pesca', 'fishing', 'extravaganza')),
}

_STOP = frozenset((
    'de', 'del', 'la', 'el', 'los', 'las', 'un', 'una', 'para', 'con', 'en', 'a', 'al', 'y',
    'the', 'of', 'for', 'and', 'in', 'to',
))
_LAST_BOSS = ('final', 'ultimo', 'last', 'end boss')
# Yardas que se suman a un sitio peligroso: detrás de todo lo seguro del continente.
_DANGER = 100000
# Zonas sin nivel en la base a las que solo se llega con nivel alto.
_NO_LEVEL_ZONES = {616: 55}
# Criaturas a partir de las que un objeto se considera botín común (telas, carnes…).
_COMMON_DROP = 15
_OPPOSITE = {'A': 'Horda', 'H': 'Alianza'}


@dataclass
class Found:
    """Lo encontrado por una o varias búsquedas."""

    lines: list = field(default_factory=list)
    sources: list = field(default_factory=list)
    missing: list = field(default_factory=list)


def nearest_npcs(db, ctx, lang, npc_ids):
    """{npc_id: (distancia, sitio)} de los que se saben situar, el más cercano primero."""
    try:
        return {entry[1]: (entry[0], entry[2])
                for entry in _Search(db, ctx or {}, lang).npcs_near(npc_ids)}
    except Exception:
        LOGGER.debug('No se han podido ordenar los PNJ por distancia', exc_info=True)
        return {}


def run(db, searches, ctx, lang='es', question='') -> Found:
    """Ejecuta las búsquedas pedidas, en orden y sin repetir líneas."""
    found = Found()
    learning = bool(_LEARNING.search(normalize(question)))
    if db is None or not (searches or learning):
        return found
    try:
        searcher = _Search(db, ctx or {}, lang)
    except Exception:
        LOGGER.exception('No se ha podido preparar la búsqueda')
        return found
    searches = list(searches[:MAX_SEARCHES])
    if learning and not any(query.get('tipo') == 'mision' for query in searches):
        try:
            spell = searcher.quest_spell_in(question)
        except Exception:
            LOGGER.exception('No se han podido leer las habilidades de misión')
            spell = ''
        if spell:
            searches.insert(0, {'tipo': 'mision', 'texto': spell})
    for query in searches:
        kind = query.get('tipo')
        if kind not in TYPES:
            continue
        try:
            if kind in _BY_PLACE and not query.get('zona'):
                named = searcher.named_zone(question)
                if named:
                    query = dict(query, zona=named)
            lines = getattr(searcher, 'find_' + kind)(query) or []
        except Exception:
            LOGGER.exception('La búsqueda %s ha fallado', kind)
            lines = []
        lines = [line for line in lines if line]
        if lines:
            found.lines.extend(line for line in lines if line not in found.lines)
            found.sources.append('search:' + kind)
        else:
            what = ' '.join(str(query[key]) for key in (
                'texto', 'profesion', 'habilidad', 'nivel', 'zona') if query.get(key))
            found.missing.append(f'{kind}: {what}'.strip(': '))
    return found


def _words(text):
    return [word for word in normalize(text).split() if word not in _STOP]


def _stem(word):
    for ending in ('es', 's'):
        if len(word) > len(ending) + 3 and word.endswith(ending):
            return word[:-len(ending)]
    return word


def _stems(text):
    return frozenset(_stem(word) for word in _words(text))


def _number(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


class _Search:
    def __init__(self, db, ctx, lang):
        self.db = db
        self.ctx = ctx
        self.es = lang != 'en'
        self.lang = 'es' if self.es else 'en'
        self.level = _ctx_level(ctx)
        self.faction = _faction(ctx.get('fac'))
        self.here = self._player_point()

    # --- Base -----------------------------------------------------------------

    def t(self, spanish, english):
        return spanish if self.es else english

    def rows(self, sql, params=()):
        return self.db._rows(sql, params)

    def cached(self, key, build):
        """Tablas pequeñas que cuesta calcular: se leen una vez por conexión."""
        conn = self.db.open()
        cache = getattr(self.db, '_search_cache', None)
        if cache is None or cache[0] is not conn:
            cache = (conn, {})
            self.db._search_cache = cache
        if key not in cache[1]:
            cache[1][key] = build()
        return cache[1][key]

    def table(self, key, sql):
        return self.cached(key, lambda: self.rows(sql))

    def in_list(self, sql, ids):
        ids = list(dict.fromkeys(ids))
        result = []
        for start in range(0, len(ids), 400):
            chunk = ids[start:start + 400]
            result.extend(self.rows(sql.format(','.join('?' * len(chunk))), chunk))
        return result

    def pick(self, row, spanish, english):
        first, second = (spanish, english) if self.es else (english, spanish)
        return (row[first] or row[second] or '').replace('\u00a0', ' ').strip()

    # --- Sitios ---------------------------------------------------------------

    def _maps(self):
        def build():
            maps = {}
            for row in self.rows('SELECT UiMapID, MapID, AreaID, Region FROM UiMapAssignment'):
                try:
                    region = json.loads(row['Region'])
                except (TypeError, ValueError):
                    continue
                entry = (row['MapID'], region[0], region[1], region[3], region[4])
                maps.setdefault(('map', row['UiMapID']), (entry, row['AreaID']))
                maps.setdefault(('area', row['AreaID']), (entry, row['AreaID']))
            return maps
        return self.cached('maps', build)

    @staticmethod
    def _world(entry, x, y):
        map_id, xmin, ymin, xmax, ymax = entry
        return map_id, xmax - y / 100 * (xmax - xmin), ymax - x / 100 * (ymax - ymin)

    def _player_point(self):
        maps = self._maps()
        found = maps.get(('map', _number(self.ctx.get('map'))))
        zone = self.zone(self.ctx.get('zone'))
        self.zone_id = zone[0] if zone else (found[1] if found else None)
        if found is None:
            found = maps.get(('area', self.zone_id))
        if found is None:
            return None
        try:
            x, y = float(self.ctx.get('x')), float(self.ctx.get('y'))
        except (TypeError, ValueError):
            x, y = 50.0, 50.0
        return self._world(found[0], x or 50.0, y or 50.0)

    def distance(self, zone_id, x, y):
        """Yardas hasta el jugador; infinito si es otro continente o no se sabe."""
        if zone_id == self.zone_id and self.here is None:
            return 0.0
        entry = self._maps().get(('area', zone_id))
        if entry is None or self.here is None or x is None or y is None:
            return math.inf
        map_id, wx, wy = self._world(entry[0], x, y)
        if map_id != self.here[0]:
            return math.inf
        yards = math.hypot(wx - self.here[1], wy - self.here[2])
        return yards + (_DANGER if self.dangerous(zone_id) else 0)

    def dangerous(self, zone_id):
        """Zona de demasiado nivel: allí no se manda a nadie si hay otra opción."""
        if not self.level or zone_id == self.zone_id:
            return False
        levels = self.table('zone-levels', 'SELECT * FROM v_zona_niveles')
        lows = self.cached('zone-lows', lambda: {row[0]: row['nivel_min'] for row in levels})
        if zone_id in _NO_LEVEL_ZONES:
            return self.level < _NO_LEVEL_ZONES[zone_id]
        return (lows.get(zone_id) or 0) > self.level + 3

    def zone_index(self):
        """({nombre normalizado: área}, {área: área que la contiene})."""
        def build():
            parents = {row['ID']: row['ParentAreaID'] for row in self.rows(
                'SELECT ID, ParentAreaID FROM AreaTable')}
            index = {}
            for row in self.rows('SELECT area_id, name_enUS, name_esES FROM ext_zones'):
                area = row['area_id']
                for value in (row['name_esES'], row['name_enUS']):
                    key = normalize(value)
                    # Con nombres repetidos manda la zona entera, no el rincón.
                    if key and (key not in index or not parents.get(area)):
                        index[key] = area
            return index, parents
        return self.cached('zones', build)

    def named_zone(self, question):
        """El sitio que nombra la pregunta; un rincón solo cuenta tras «en», «por» o «cerca de»."""
        text = f' {normalize(question)} '
        index, parents = self.zone_index()
        best = ''
        for name, area in index.items():
            if len(name) < 5 or len(name) <= len(best) or f' {name} ' not in text:
                continue
            if parents.get(area) and not re.search(
                    rf' (?:en|por|cerca de|in|at|near) (?:(?:la|el|las|los|the) )?{re.escape(name)} ',
                    text):
                continue
            best = name
        return best

    def zone(self, name):
        """(id, nombre) de una zona; un pueblo da la zona en la que está."""
        wanted = normalize(name)
        if not wanted:
            return None
        index, parents = self.zone_index()
        area = index.get(wanted)
        if area is None and wanted.startswith(('las ', 'los ', 'la ', 'el ', 'the ')):
            area = index.get(wanted.split(' ', 1)[1])
        if area is None:
            stems = _stems(name)
            close = sorted((len(key), value) for key, value in index.items()
                           if stems and stems <= _stems(key) and not parents.get(value))
            area = close[0][1] if close else None
        if area is None:
            return None
        while parents.get(area):
            area = parents[area]
        return area, self.db.zone_name(area, self.lang)

    def zone_of(self, query):
        return self.zone(query.get('zona')) if query.get('zona') else None

    def place(self, zone_id, x, y):
        name = self.db.zone_name(zone_id, self.lang) if zone_id else ''
        if not name:
            return ''
        return f'{name} {x:.1f}, {y:.1f}' if x is not None and y is not None else name

    # --- PNJ --------------------------------------------------------------------

    def npcs_near(self, ids, zone_id=None):
        """[(distancia, npc_id, sitio, zona_id)] de los PNJ usables, el más cercano primero."""
        ids = [value for value in dict.fromkeys(ids) if value]
        enemy = {'A': 'H', 'H': 'A'}.get(self.faction)
        hostile = {row['npc_id'] for row in self.in_list(
            'SELECT npc_id, friendly_to_faction FROM ext_npcs WHERE npc_id IN ({})', ids)
            if enemy and row['friendly_to_faction'] == enemy}
        best = {}
        for row in self.in_list(
                'SELECT npc_id, zona_id, x, y FROM v_npc_pos WHERE npc_id IN ({})', ids):
            npc = row['npc_id']
            if npc in hostile or (zone_id and row['zona_id'] != zone_id):
                continue
            distance = self.distance(row['zona_id'], row['x'], row['y'])
            if npc not in best or distance < best[npc][0]:
                best[npc] = (distance, npc, self.place(row['zona_id'], row['x'], row['y']),
                             row['zona_id'])
        return sorted(best.values(), key=lambda item: (item[0], item[1]))

    def npc_index(self):
        return self.cached('npcs', lambda: {row['npc_id']: row for row in self.rows(
            'SELECT npc_id, nombre, nombre_en, nivel_min, nivel_max, clasificacion, tipo, '
            'familia FROM v_npc')})

    def npc_name(self, npc_id):
        row = self.npc_index().get(npc_id)
        return self.pick(row, 'nombre', 'nombre_en') if row else ''

    def levels(self, low, high):
        if low is None:
            return ''
        span = str(low) if high in (None, low) else f'{low}-{high}'
        return self.t(f'nivel {span}', f'level {span}')

    def money(self, copper):
        if copper == -1:
            return self.t('no se paga con dinero', 'not bought with money')
        return self.db.format_money(copper, self.lang) if copper else ''

    # --- Nombres ------------------------------------------------------------------

    def by_name(self, key, build_rows, query, limit=3):
        """Filas cuyo nombre es el pedido o contiene todas sus palabras."""
        def build():
            return [(row, tuple(name for name in names if name), tuple(
                _stems(name) for name in names if name))
                for row, names in ((row, (normalize(row[1]), normalize(row[2])))
                                   for row in build_rows())]
        index = self.cached('names:' + key, build)
        result, best = [], math.inf
        for text in (query.get('texto'), query.get('en')):
            wanted, stems = normalize(text), _stems(text)
            if not stems:
                continue
            scored = []
            for row, names, name_stems in index:
                if wanted in names:
                    scored.append((0, len(names[0]), row))
                    continue
                extra = [len(value) - len(stems) for value in name_stems if stems <= value]
                if extra:
                    scored.append((1 + min(extra), len(names[0]), row))
            if scored:
                scored.sort(key=lambda item: item[:2] + (item[2][0],))
                # Si hay uno que se llama justo así, los demás sobran.
                if scored[0][0] == 0:
                    scored = [item for item in scored if item[0] == 0]
                # Un nombre exacto en inglés vale más que una traducción que solo se parece.
                if not result or (scored[0][0] == 0 and best > 0):
                    result, best = [item[2] for item in scored[:limit]], scored[0][0]
        return result

    def items(self, query, limit=3):
        def load():
            return [row for row in self.rows(
                'SELECT item_id, nombre, nombre_en, nivel_objeto, nivel_requerido FROM ' + _ITEMS)
                if not normalize(row['nombre_en']).startswith(('deprecated', 'old ', 'test '))]
        return self.by_name('items', load, query, limit)

    def profession(self, query):
        for text in (query.get('profesion'), query.get('texto'), query.get('en')):
            wanted = normalize(text)
            if not wanted:
                continue
            for prof_id, (spanish, english, others) in PROFESSIONS.items():
                for name in (spanish, english) + others:
                    if normalize(name) in wanted or wanted == normalize(name):
                        return prof_id, self.t(spanish, english)
        return None

    @staticmethod
    def profession_names():
        return {normalize(name) for spanish, english, _ in PROFESSIONS.values()
                for name in (spanish, english)}

    # --- Objetos --------------------------------------------------------------------

    def vendors(self, item_ids):
        """item_id -> {npc_id: precio}."""
        result = defaultdict(dict)
        for row in self.in_list(
                'SELECT item_id, npc_id, precio, coste_extra FROM v_vendedor_objeto '
                'WHERE item_id IN ({})', item_ids):
            price = row['precio'] or (-1 if row['coste_extra'] else 0)
            result[row['item_id']].setdefault(row['npc_id'], price)
        return result

    def vendor_text(self, vendors, zone=None, limit=3):
        """«vende X (sitio, precio)…», en la zona pedida o, si no hay, lo más cercano."""
        if not vendors:
            return ''
        near = self.npcs_near(vendors, zone[0]) if zone else []
        note = ''
        if not near:
            near = self.npcs_near(vendors)
            if zone and near:
                note = self.t(f'en {zone[1]} no consta ninguno; más cerca: ',
                              f'none known in {zone[1]}; nearest: ')
        if not near:
            names = [self.npc_name(npc) for npc in list(vendors)[:limit]]
            return ', '.join(name for name in names if name)
        parts = []
        for _, npc, place, _ in near[:limit]:
            details = ', '.join(filter(None, (place, self.money(vendors.get(npc)))))
            parts.append(self.npc_name(npc) + (f' ({details})' if details else ''))
        return note + '; '.join(parts)

    def drop_text(self, item_id, limit=5, zone=None):
        rows = self.rows(
            'SELECT npc_id, veces, muertes, porcentaje FROM v_botin WHERE item_id = ?',
            (item_id,))
        npcs = self.npc_index()
        scored = []
        for row in rows:
            if row['npc_id'] not in npcs or not row['porcentaje']:
                continue
            # Una muerte con botín no es un 100 %: con pocas, la cifra pesa menos.
            kills = row['muertes'] if row['muertes'] is not None else 1000
            weight = row['porcentaje'] * kills / (kills + 20)
            scored.append((weight, kills, row))
        scored.sort(key=lambda item: (-item[0], item[2]['npc_id']))
        shown = scored[:12]
        common = len(scored) >= _COMMON_DROP
        if common:
            shown = self.drops_nearby(scored, zone) or shown
        near = {npc: place for _, npc, place, _ in self.npcs_near(
            [item[2]['npc_id'] for item in shown])}
        parts = []
        for _, kills, row in shown[:limit]:
            npc = npcs[row['npc_id']]
            details = [self.levels(npc['nivel_min'], npc['nivel_max'])]
            # En lo que suelta medio mundo, un 100 % sin número de muertes es una muestra corta.
            if kills >= 20 and not (common and row['porcentaje'] >= 99):
                details.append(f"{row['porcentaje']:.0f} %" if row['porcentaje'] >= 1
                               else f"{max(row['porcentaje'], 0.1):.1f} %")
            details.append(near.get(row['npc_id'], ''))
            parts.append(f"{self.npc_name(row['npc_id'])} "
                         f"({', '.join(value for value in details if value)})")
        return '; '.join(parts)

    def drops_nearby(self, scored, zone=None):
        """Los de la zona pedida o la del jugador que lo sueltan bien; [] si no hay ninguno."""
        area = zone[0] if zone else self.zone_id
        good = [item for item in scored if item[0] >= scored[0][0] / 5]
        inside = {row['npc_id'] for row in self.in_list(
            'SELECT npc_id, zona_id FROM v_npc_pos WHERE npc_id IN ({})',
            [item[2]['npc_id'] for item in good]) if row['zona_id'] == area}
        npcs = self.npc_index()

        def reachable(npc):
            return zone or not self.level or (npc['nivel_min'] or 0) <= self.level + 3
        return [item for item in good if item[2]['npc_id'] in inside
                and reachable(npcs[item[2]['npc_id']])]

    def item_line(self, row, zone=None):
        name = self.pick(row, 'nombre', 'nombre_en')
        head = name
        if row['nivel_requerido']:
            head += self.t(f" (pide nivel {row['nivel_requerido']})",
                           f" (requires level {row['nivel_requerido']})")
        parts = []
        vendors = self.vendor_text(self.vendors([row['item_id']])[row['item_id']], zone)
        if vendors:
            parts.append(self.t('lo vende ', 'sold by ') + vendors)
        drops = self.drop_text(row['item_id'], zone=zone)
        if drops:
            parts.append(self.t('lo suelta ', 'dropped by ') + drops)
        sources = self.db.item_sources(row['item_id'], self.lang, 3) or {}
        objects = dict.fromkeys(' '.join(filter(None, (
            value.get('object'), value.get('zone') and f"({value['zone']})")))
            for value in sources.get('objects') or ())
        if any(objects):
            parts.append(self.t('sale de ', 'found in ') + ', '.join(filter(None, objects)))
        quests = [name for name in sources.get('quest_rewards') or () if name]
        if quests:
            parts.append(self.t('lo dan las misiones ', 'quest reward from ')
                         + ', '.join(f'«{name}»' for name in quests[:3]))
        for recipe in self.rows(
                'SELECT profesion, profesion_en, receta_id FROM v_receta WHERE objeto_id = ? '
                'LIMIT 1', (row['item_id'],)):
            needs = self.reagents(recipe['receta_id'])
            parts.append(self.t('se fabrica con ', 'made with ')
                         + self.pick(recipe, 'profesion', 'profesion_en')
                         + (f' ({needs})' if needs else ''))
        for node in self.nodes_for_item(row['item_id'], zone):
            parts.append(self.t('se saca de ', 'gathered from ') + node)
        uses = self.uses_text(row['item_id'])
        if uses:
            parts.append(self.t('sirve para fabricar: ', 'used to make: ') + uses)
        return f"{head}: {'. '.join(parts)}." if parts else ''

    def uses_text(self, item_id, limit=4):
        """Qué se fabrica con un material: «Sastrería (105): …», la profesión con más primero."""
        crafts = defaultdict(dict)
        for row in self.rows(
                'SELECT r.receta_id, r.profesion, r.profesion_en, r.objeto, r.objeto_en, r.nombre, '
                'r.nombre_en FROM v_receta_reactivo m JOIN v_receta r ON r.receta_id = m.receta_id '
                'WHERE m.item_id = ? ORDER BY r.habilidad_gris, r.receta_id', (item_id,)):
            name = self.pick(row, 'objeto', 'objeto_en') or self.pick(row, 'nombre', 'nombre_en')
            if name:
                crafts[self.pick(row, 'profesion', 'profesion_en')][name] = True
        return '; '.join(
            f"{prof} ({len(names)}): {', '.join(list(names)[:limit])}"
            + ('…' if len(names) > limit else '')
            for prof, names in sorted(crafts.items(), key=lambda item: -len(item[1]))[:3])

    def find_objeto(self, query):
        zone = self.zone_of(query)
        return [self.item_line(row, zone) for row in self.items(query)]

    def category(self, query):
        wanted = normalize((query.get('texto') or '').replace('_', ' ')).replace(' ', '_')
        for name in sorted(CATEGORIES, key=len, reverse=True):
            if wanted == name or wanted.startswith(name) or wanted.rstrip('s') == name.rstrip('s'):
                return CATEGORIES[name]
        return None

    def find_comprar(self, query):
        category = self.category(query)
        if category is None:
            return self.find_objeto(query)
        item_class, subclasses = category
        marks = ','.join('?' * len(subclasses))
        rows = self.cached(f'category:{item_class}:{subclasses}', lambda: self.rows(
            'SELECT i.ID AS item_id, o.nombre, o.nombre_en, s.RequiredLevel AS nivel, '
            's.ContainerSlots AS huecos, s.BuyPrice AS precio FROM Item i '
            'JOIN ItemSparse s ON s.ID = i.ID JOIN v_objeto o ON o.item_id = i.ID '
            f'WHERE i.ClassID = ? AND i.SubclassID IN ({marks})', (item_class,) + subclasses))
        vendors = self.cached(f'category-vendors:{item_class}:{subclasses}',
                              lambda: self.vendors([row['item_id'] for row in rows]))
        level = _number(query.get('nivel')) or self.level or 60
        slots = _number(query.get('huecos'))
        zone = self.zone_of(query)
        container = item_class in _CONTAINERS
        usable = []
        for row in rows:
            if row['item_id'] not in vendors or (row['nivel'] or 0) > level:
                continue
            if container and slots and (row['huecos'] or 0) < slots:
                continue
            near = self.npcs_near(vendors[row['item_id']])
            if near:
                inside = not zone or any(entry[3] == zone[0] for entry in near)
                usable.append((row, near[0][0], inside))
        if any(item[2] for item in usable):
            usable = [item for item in usable if item[2]]
        if container:
            usable.sort(key=lambda item: (item[0]['huecos'] or 0, item[0]['precio'] or 0))
        else:
            # Lo mejor que ya puede usar; si está en otro continente, después.
            usable.sort(key=lambda item: (item[1] == math.inf, -(item[0]['nivel'] or 0),
                                          item[1]))
        lines = []
        if zone and usable and not usable[0][2]:
            kind = f"«{self.pick(usable[0][0], 'nombre', 'nombre_en')}»"
            lines.append(self.t(
                f'{kind}: fuera de {zone[1]}, donde no consta quien la venda, los vendedores más cercanos son:',
                f'No known vendor of {kind} in {zone[1]}; the nearest ones:'))
            zone = None
        for row, _, _ in usable[:6 if container else 4]:
            details = []
            if container and row['huecos']:
                details.append(self.t(f"{row['huecos']} casillas", f"{row['huecos']} slots"))
            if row['nivel'] and row['nivel'] > 1:
                details.append(self.levels(row['nivel'], None))
            head = self.pick(row, 'nombre', 'nombre_en')
            if details:
                head += f" ({', '.join(details)})"
            sold = self.vendor_text(vendors[row['item_id']], zone, 2 if container else 3)
            lines.append(head + self.t(': ', ': ') + sold + '.')
        return lines

    # --- PNJ y servicios --------------------------------------------------------------

    def find_npc(self, query):
        found = self.by_name('npcs', lambda: self.npc_index().values(), query)
        near = {npc: place for _, npc, place, _ in self.npcs_near(
            [row['npc_id'] for row in found])}
        lines = []
        for row in found:
            details = [value for value in (
                self.levels(row['nivel_min'], row['nivel_max']),
                'élite' if self.es and row['clasificacion'] in ('elite', 'rareelite')
                else 'elite' if row['clasificacion'] in ('elite', 'rareelite') else '',
                near.get(row['npc_id'], '')) if value]
            if details:
                lines.append(f"{self.pick(row, 'nombre', 'nombre_en')}: {', '.join(details)}.")
        return lines

    def near_rows(self, rows, zone=None, limit=3):
        """Filas con sitio propio (zona_id/zone_id, x, y) usables, la más cercana primero."""
        result = []
        for row in rows:
            if row['faccion'] and row['faccion'] == _OPPOSITE.get(self.faction):
                continue
            zone_id = row['zona_id']
            result.append((self.distance(zone_id, row['x'], row['y']), row))
        result.sort(key=lambda item: (item[0], item[1]['nombre'] or ''))
        if zone:
            inside = [item for item in result if item[1]['zona_id'] == zone[0]]
            result = inside or result
        unique, seen = [], set()
        for _, row in result:
            if row['nombre'] not in seen:
                seen.add(row['nombre'])
                unique.append(row)
        return unique[:limit]

    def find_servicio(self, query):
        wanted = normalize(' '.join(filter(None, (query.get('texto'), query.get('en')))))
        for service, (spanish, english, others) in SERVICES.items():
            if any(normalize(name) in wanted for name in (service, spanish, english) + others):
                break
        else:
            return []
        rows = [row for row in self.table(
            'services', 'SELECT servicio, npc_nombre AS nombre, npc_nombre_en AS nombre_en, '
            'faccion, zona_id, x, y FROM v_npc_servicio') if row['servicio'] == service]
        near = self.near_rows(rows, self.zone_of(query))
        if not near:
            return []
        label = self.t(spanish, english)
        return [f"{label[:1].upper()}{label[1:]}{self.t(', del más cercano al más lejano', ', nearest first')}: "
                + '; '.join(f"{self.pick(row, 'nombre', 'nombre_en')} "
                            f"({self.place(row['zona_id'], row['x'], row['y'])})"
                            for row in near) + '.']

    def trainers(self, prof_id, skill=None, zone=None, limit=3):
        rows = [row for row in self.table(
            'trainers', 'SELECT profesion_id, nombre, nombre_en, faccion, zone_id AS zona_id, '
            'x, y, habilidad_maxima_que_ensena AS maximo, costes_por_rango AS costes '
            'FROM v_profesion_instructor') if row['profesion_id'] == prof_id]
        if skill:
            rows = [row for row in rows if (row['maximo'] or 0) > skill]
        return self.near_rows(rows, zone, limit)

    def trainer_line(self, prof, skill=None, zone=None):
        near = self.trainers(prof[0], skill, zone)
        if not near:
            return ''
        parts = []
        for row in near:
            top = self.t(f"enseña hasta {row['maximo']}", f"teaches up to {row['maximo']}") \
                if row['maximo'] else ''
            parts.append(f"{self.pick(row, 'nombre', 'nombre_en')} "
                         f"({', '.join(filter(None, (self.place(row['zona_id'], row['x'], row['y']), top)))})")
        head = self.t(f'Instructores de {prof[1]}, del más cercano al más lejano: ',
                      f'{prof[1]} trainers, nearest first: ')
        return head + '; '.join(parts) + '.'

    def find_instructor(self, query):
        prof = self.profession(query)
        if prof is None:
            return self.weapon_master_lines(query) or self.class_trainer_lines(query)
        skill = _number(query.get('habilidad'))
        zone = self.zone_of(query)
        lines = [self.trainer_line(prof, skill, zone)]
        if skill:
            lines.extend(self.rank_lines(prof, skill))
        elif not lines[0]:
            lines.extend(self.rank_lines(prof))
        return lines

    def weapon_master_lines(self, query):
        """Maestros de armas que enseñan el tipo pedido o, si no dice cuál, los más cercanos."""
        wanted = normalize(' '.join(filter(None, (
            query.get('profesion'), query.get('texto'), query.get('en')))))
        words = {word for text in wanted.split() for word in (text, text[:-1], text[:-2])}
        asked = {kind for kind, (_, _, names) in WEAPONS.items()
                 if any(name in words or ' ' in name and name in wanted for name in names)}
        for number, words_for in (('One', ('una mano', 'one hand', 'one-hand')),
                                  ('Two', ('dos manos', 'two hand', 'two-hand'))):
            if any(text in wanted for text in words_for):
                asked = {kind for kind in asked if kind.startswith(number) or '-Handed' not in kind}
        if not asked and not any(word in words for word in _ALL_WEAPONS):
            return []
        teaches = defaultdict(set)
        for row in self.table('weapon-masters', 'SELECT DISTINCT arma, faccion, npc_id '
                                                'FROM ext_wh_arma_entrenador'):
            if row['arma'] in WEAPONS and row['faccion'] in (None, self.faction):
                teaches[row['npc_id']].add(row['arma'])
        masters = [npc for npc, kinds in teaches.items() if not asked or kinds & asked]
        zone = self.zone_of(query)
        near = ((zone and self.npcs_near(masters, zone[0])) or self.npcs_near(masters))[:3]
        if not near:
            return []
        column = 0 if self.es else 1
        parts = []
        for _, npc, place, _ in near:
            kinds = ', '.join(sorted(WEAPONS[kind][column] for kind in teaches[npc]))
            parts.append(self.t(f'{self.npc_name(npc)} ({place}; enseña {kinds})',
                                f'{self.npc_name(npc)} ({place}; teaches {kinds})'))
        what = ', '.join(sorted(WEAPONS[kind][column] for kind in asked))
        head = self.t('Maestros de armas' + (f' que enseñan {what}' if what else '')
                      + ', del más cercano al más lejano: ',
                      'Weapon masters' + (f' who teach {what}' if what else '')
                      + ', nearest first: ')
        return [head + '; '.join(parts) + '.']

    def class_trainer_lines(self, query):
        """Instructores de la clase nombrada o, si solo dice «mi clase», de la del jugador."""
        wanted = normalize(' '.join(filter(None, (
            query.get('profesion'), query.get('texto'), query.get('en')))))
        mask = _class_mask_in_question(wanted)
        if mask is None and (not wanted or any(word in wanted for word in _CLASS_WORDS)):
            mask = class_mask_from_name(self.ctx.get('class'))
        if mask is None:
            return []
        names = {row['id']: row['name'] for row in self.db.class_trainers(
            mask, self.faction, 'es' if self.es else 'en')}
        zone = self.zone_of(query)
        near = ((zone and self.npcs_near(names, zone[0])) or self.npcs_near(names))[:3]
        if not near:
            return []
        label = _class_name(mask, 'es' if self.es else 'en')
        return [self.t(f'Instructores de la clase {label} (enseñan sus habilidades nuevas), del '
                       'más cercano al más lejano: ',
                       f'{label} class trainers (they teach its new abilities), nearest first: ')
                + '; '.join(f'{names[npc]} ({place})' for _, npc, place, _ in near) + '.']

    # --- Mazmorras y jefes ---------------------------------------------------------------

    def dungeon_rows(self):
        return self.table(
            'dungeons', 'SELECT lfg_id, nombre, nombre_en, ala, nivel_min, nivel_max, faccion '
            'FROM v_mazmorra WHERE nivel_min IS NOT NULL')

    def dungeons(self, text, english=None):
        rows = self.by_name('dungeons', self.dungeon_rows, {'texto': text, 'en': english}, 6)
        return [row for row in rows if row['lfg_id'] == rows[0]['lfg_id']] if rows else []

    def bosses(self, dungeon_en):
        wanted = _stems(dungeon_en)
        groups = defaultdict(list)
        for row in self.table(
                'bosses', 'SELECT map_id, instancia, orden, nombre, nombre_en, npc_id '
                'FROM v_jefe_mazmorra WHERE instancia IS NOT NULL'):
            stems = _stems(row['instancia'])
            if stems == wanted or (len(wanted) > 1 and (stems <= wanted or wanted <= stems)):
                groups[row['map_id']].append(row)
        if not groups:
            return []
        unique, seen = [], set()
        for row in sorted(groups[min(groups)], key=lambda value: value['orden'] or 0):
            if row['nombre_en'] not in seen:
                seen.add(row['nombre_en'])
                unique.append(row)
        return unique

    def entrances(self):
        """nombre normalizado en inglés -> [(zona_id, x, y)]."""
        def build():
            result = defaultdict(list)
            for row in self.rows(
                    'SELECT nombre_en, zona_id, ui_map_id, x, y FROM v_mazmorra_entrada_observada'):
                zone_id = row['zona_id']
                if zone_id is None:
                    known = self._maps().get(('map', row['ui_map_id']))
                    zone_id = known[1] if known else None
                if zone_id:
                    result[normalize(row['nombre_en'])].append((zone_id, row['x'], row['y']))
            for row in self.rows(
                    'SELECT z.name_enUS AS nombre_en, e.zone_id, e.x, e.y '
                    'FROM ext_dungeon_entrances e JOIN ext_zones z ON z.area_id = e.area_id'):
                key = normalize(row['nombre_en'])
                if key.startswith('the '):
                    key = key[4:]
                point = (row['zone_id'], row['x'], row['y'])
                # La misma puerta sale de dos fuentes con décimas de diferencia.
                if not any(point[0] == other[0] and abs(point[1] - other[1]) < 3
                           and abs(point[2] - other[2]) < 3 for other in result[key]):
                    result[key].append(point)
            return dict(result)
        return self.cached('entrances', build)

    def entrance_text(self, name_en):
        key = normalize(name_en)
        points = self.entrances().get(key) or self.entrances().get(key.replace('the ', '', 1)) or ()
        return self.t(' o ', ' or ').join(self.place(*point) for point in points[:2])

    def dungeon_line(self, row, entrance=True):
        name = self.pick(row, 'nombre', 'nombre_en')
        if row['ala']:
            name += f" ({row['ala']})"
        text = f"{name}: {self.levels(row['nivel_min'], row['nivel_max'])}"
        place = self.entrance_text(row['nombre_en']) if entrance else ''
        if place:
            text += self.t(f', entrada en {place}', f', entrance at {place}')
        if self.enemy_dungeon(row):
            text += self.t(' (territorio enemigo)', ' (enemy territory)')
        return text

    def enemy_dungeon(self, row):
        return row['faccion'] == {'A': 'Horda', 'H': 'Alianza'}.get(self.faction)

    def find_mazmorras(self, query):
        rows = self.dungeon_rows()
        zone = self.zone_of(query)
        if zone:
            names = {name for name, points in self.entrances().items()
                     if any(point[0] == zone[0] for point in points)}
            inside = [row for row in rows if normalize(row['nombre_en']) in names
                      or normalize(row['nombre_en']).replace('the ', '', 1) in names]
            if inside:
                return [self.t(f'Mazmorra en {zone[1]}: ', f'Dungeon in {zone[1]}: ')
                        + self.dungeon_line(row) + '.' for row in inside]
        level = _number(query.get('nivel')) or self.level
        rows = sorted(rows, key=lambda row: (self.enemy_dungeon(row), row['nivel_min'],
                                             row['nivel_max']))
        lines = []
        if level:
            good = [row for row in rows if row['nivel_min'] <= level <= row['nivel_max']]
            soon = [row for row in rows if level < row['nivel_min'] <= level + 6]
            if good:
                lines.append(self.t(f'Mazmorras para nivel {level}: ', f'Dungeons for level {level}: ')
                             + '; '.join(self.dungeon_line(row) for row in good[:8]) + '.')
            if soon and len(good) < 4:
                first = min(row['nivel_min'] for row in soon)
                lines.append((self.t('Las siguientes: ', 'Coming next: ') if good else self.t(
                    f'A nivel {level} aún no hay ninguna; se empieza a nivel {first}. Las primeras: ',
                    f'None yet at level {level}; they start at level {first}. The first ones: '))
                             + '; '.join(self.dungeon_line(row) for row in soon[:5]) + '.')
        if not lines or query.get('texto'):
            lines.append(self.t('Todas las mazmorras por nivel: ', 'All dungeons by level: ')
                         + '; '.join(self.dungeon_line(row, False) for row in rows) + '.')
        return lines

    def find_mazmorra(self, query):
        found = self.dungeons(query.get('texto') or query.get('zona'), query.get('en'))
        if not found:
            return self.find_mazmorras(query) if query.get('zona') else []
        lines = [self.dungeon_line(row, index == 0) + '.' for index, row in enumerate(found)]
        bosses = self.bosses(found[0]['nombre_en'])
        if bosses:
            lines.append(self.t('Jefes, en orden: ', 'Bosses, in order: ')
                         + ', '.join(self.pick(row, 'nombre', 'nombre_en') for row in bosses)
                         + self.t(' (el último es el final).', ' (the last one is the final boss).'))
        return lines

    def loot_line(self, boss):
        rows = self.rows(
            'SELECT DISTINCT item_id, objeto, calidad, probabilidad FROM v_jefe_botin '
            'WHERE npc_id = ?', (boss['npc_id'],))
        names = {row['item_id']: row for row in self.in_list(
            'SELECT item_id, nombre, nombre_en FROM ' + _ITEMS + ' WHERE item_id IN ({})',
            [row['item_id'] for row in rows])}
        parts, seen = [], set()
        for row in sorted(rows, key=lambda value: (
                (value['calidad'] or 0) < 2, -(value['probabilidad'] or 0))):
            if row['item_id'] in seen or 0 < (row['probabilidad'] or 0) < 2:
                continue
            seen.add(row['item_id'])
            name = self.pick(names[row['item_id']], 'nombre', 'nombre_en') \
                if row['item_id'] in names else row['objeto']
            if name:
                chance = f" ({row['probabilidad']:.0f} %)" if (row['probabilidad'] or 0) >= 1 else ''
                parts.append(name + chance)
        if not parts:
            return ''
        return self.t(' suelta: ', ' drops: ') + ', '.join(parts[:10]) + '.'

    def find_jefe(self, query):
        text = normalize(query.get('texto'))
        dungeon = self.dungeons(query.get('zona')) if query.get('zona') else []
        last = not text or any(word in text for word in _LAST_BOSS)
        if last and not dungeon:
            dungeon = self.dungeons(text)
        lines = []
        if last and dungeon:
            bosses = self.bosses(dungeon[0]['nombre_en'])[-1:]
            where = self.pick(dungeon[0], 'nombre', 'nombre_en')
            head = self.t(f'jefe final de {where}', f'final boss of {where}')
        else:
            bosses = self.by_name('bosses', lambda: self.table(
                'boss-names', 'SELECT DISTINCT npc_id, nombre, nombre_en, instancia '
                'FROM v_jefe_mazmorra WHERE npc_id IS NOT NULL'), query, 1)
            head = bosses[0]['instancia'] if bosses else ''
            if head and self.es:
                known = self.dungeons(head)
                head = known[0]['nombre'] if known else head
        for boss in bosses:
            name = self.pick(boss, 'nombre', 'nombre_en')
            lines.append(f"{name}{f' ({head})' if head else ''}"
                         + (self.loot_line(boss) or self.t(': sin botín registrado.',
                                                           ': no loot on record.')))
        return lines or (self.find_mazmorra(query) if dungeon else self.find_npc(query))

    # --- Recolección ------------------------------------------------------------------------

    def node_rows(self):
        return self.table(
            'nodes', 'SELECT tipo, objeto_id, nombre, nombre_en, item_id, objeto_obtenido, '
            'zona_id, puntos, habilidad_minima, habilidad_minima_vista FROM v_nodo_zona')

    def node_line(self, rows, zone=None):
        zones = defaultdict(int)
        for row in rows:
            zones[row['zona_id']] += row['puntos'] or 0
        ranked = sorted(zones, key=lambda area: -zones[area])
        parts = []
        for area in ranked[:6]:
            parts.append(f"{self.db.zone_name(area, self.lang)} ({zones[area]})")
        skill = min((row['habilidad_minima'] or row['habilidad_minima_vista'] or 999
                     for row in rows), default=999)
        text = self.t('zonas con más puntos: ', 'zones with most spots: ') + ', '.join(parts)
        if skill < 999:
            text += self.t(f'; pide {skill} de habilidad', f'; needs {skill} skill')
        for area in dict.fromkeys(filter(None, (zone and zone[0], self.zone_id))):
            if area in zones and area not in ranked[:6]:
                text += self.t(f'; en {self.db.zone_name(area, self.lang)} hay {zones[area]}',
                               f'; {self.db.zone_name(area, self.lang)} has {zones[area]}')
            elif area not in zones:
                text += self.t(f'; en {self.db.zone_name(area, self.lang)} no hay',
                               f'; none in {self.db.zone_name(area, self.lang)}')
        spots = self.node_spots({row['objeto_id'] for row in rows}, zone)
        if spots:
            text += self.t('; puntos más cercanos al jugador: ', '; spots nearest to the player: ') \
                + '; '.join(spots)
        return text

    def node_spots(self, object_ids, zone=None, limit=4):
        """Sitios de esas vetas, en la zona pedida si la hay, el más cercano primero."""
        spots = []
        for row in self.in_list('SELECT zone_id, x, y FROM ext_object_spawns '
                                'WHERE object_id IN ({})', object_ids):
            if zone and row['zone_id'] != zone[0]:
                continue
            distance = self.distance(row['zone_id'], row['x'], row['y'])
            if distance < math.inf:
                spots.append((distance, self.place(row['zone_id'], row['x'], row['y'])))
        return [place for _, place in sorted(spots) if place][:limit]

    def nodes_for_item(self, item_id, zone=None):
        groups = defaultdict(list)
        for row in self.node_rows():
            if row['item_id'] == item_id and row['tipo'] != 'banco de pesca':
                groups[row['objeto_id']].append(row)
        return [f"{self.pick(rows[0], 'nombre', 'nombre_en')}, {self.node_line(rows, zone)}"
                for rows in list(groups.values())[:1]]

    def find_nodo(self, query):
        def names():
            unique = {}
            items = self.items_by_id({row['item_id'] for row in self.node_rows()})
            english_item = {item_id: row['nombre_en'] for item_id, row in items.items()}
            for row in self.node_rows():
                unique.setdefault((row['nombre'], row['nombre_en'], row['objeto_obtenido'],
                                   english_item.get(row['item_id'])), row)
            # Se encuentra por el nombre de la veta y por el de lo que da.
            result = []
            for (spanish, english, item, item_en), row in unique.items():
                result.append((row['objeto_id'], spanish, english))
                if item:
                    result.append((row['objeto_id'], item, item_en))
            return result
        zone = self.zone_of(query)
        if query.get('texto') or query.get('en'):
            wanted = {row[0] for row in self.by_name('nodes', names, query, 2)}
            if wanted:
                groups = defaultdict(list)
                for row in self.node_rows():
                    if row['objeto_id'] in wanted:
                        groups[row['nombre_en'] or row['nombre']].append(row)
                return [f"{self.pick(rows[0], 'nombre', 'nombre_en')}: {self.node_line(rows, zone)}."
                        for rows in groups.values()]
        zone = zone or (self.zone_id and (self.zone_id, self.db.zone_name(self.zone_id, self.lang)))
        prof = self.profession(query)
        kind = {182: 'hierba', 186: 'mineral'}.get(prof[0]) if prof else None
        if not zone or not kind:
            return []
        rows = sorted((row for row in self.node_rows()
                       if row['zona_id'] == zone[0] and row['tipo'] == kind),
                      key=lambda row: -(row['puntos'] or 0))
        return [self.t(f'En {zone[1]}: ', f'In {zone[1]}: ') + ', '.join(
            f"{self.pick(row, 'nombre', 'nombre_en')} ({row['puntos']})" for row in rows[:10])
            + '.'] if rows else []

    def find_pesca(self, query):
        rows = self.table('fish', 'SELECT item_id, pez, pez_en, zone_id FROM v_pesca_zona_pez')
        texts = [normalize(query.get(key)) for key in ('texto', 'en') if query.get(key)]
        if texts and not any(text in self.zone_index()[0] for text in texts):
            fish = self.by_name('fish', lambda: list(
                {row['item_id']: row for row in rows}.values()), query, 2)
            lines = []
            for one in fish:
                zones = dict.fromkeys(row['zone_id'] for row in rows
                                      if row['item_id'] == one['item_id'])
                near = sorted(zones, key=lambda area: self.distance(area, 50.0, 50.0))
                lines.append(self.pick(one, 'pez', 'pez_en') + self.t(' se pesca en ', ' is fished in ')
                             + ', '.join(filter(None, (
                                 self.db.zone_name(area, self.lang) for area in near[:8]))) + '.')
            if lines:
                return lines
        zone = self.zone_of(query) or self.zone(query.get('texto')) or self.zone(query.get('en'))
        area = zone[0] if zone else self.zone_id
        found = [row for row in rows if row['zone_id'] == area]
        kinds = {row['ID']: (row['ClassID'], row['SubclassID']) for row in self.in_list(
            'SELECT ID, ClassID, SubclassID FROM Item WHERE ID IN ({})',
            [row['item_id'] for row in found])}
        good = [row for row in found if kinds.get(row['item_id']) in _FISH and not any(
            word in normalize(self.pick(row, 'pez', 'pez_en')) for word in _FISH_JUNK)]
        good.sort(key=lambda row: _FISH[kinds[row['item_id']]])
        fish = dict.fromkeys(self.pick(row, 'pez', 'pez_en') for row in good or found)
        if not fish:
            return []
        name = self.db.zone_name(area, self.lang)
        return [self.t(f'Lo que se pesca en {name}: ', f'Catches in {name}: ')
                + ', '.join(list(fish)[:16]) + '.']

    # --- Profesiones ---------------------------------------------------------------------------

    def rank_lines(self, prof, skill=None):
        rows = self.rows(
            'SELECT rango, rango_en, habilidad_min, habilidad_max, nivel_requerido, '
            'como_se_aprende, item_id, item_nombre FROM v_profesion_rango '
            "WHERE profesion_id = ? ORDER BY habilidad_min", (prof[0],))
        if skill:
            # Quien está en 150 pregunta por el tramo que empieza ahí, no por el que acaba.
            rows = [row for row in rows if row['habilidad_max'] > skill
                    and row['habilidad_min'] <= skill + 75]
        books = self.vendors([row['item_id'] for row in rows if row['item_id']])
        lines = []
        for row in rows:
            text = f"{prof[1]}, {self.pick(row, 'rango', 'rango_en')} " \
                   f"({row['habilidad_min']}-{row['habilidad_max']}): "
            if row['item_id']:
                item = self.items_by_id([row['item_id']]).get(row['item_id'])
                name = self.pick(item, 'nombre', 'nombre_en') if item else row['item_nombre']
                if not name:
                    continue
                text += self.t('se aprende con el libro ', 'learned from the book ') + name
                sold = self.vendor_text(books.get(row['item_id']))
                text += self.t(', lo vende ', ', sold by ') + sold if sold else ''
            else:
                text += self.t('se aprende con un instructor', 'learned from a trainer')
                near = self.trainers(prof[0], row['habilidad_min'], None, 2)
                if near:
                    text += ': ' + '; '.join(
                        f"{self.pick(one, 'nombre', 'nombre_en')} "
                        f"({self.place(one['zona_id'], one['x'], one['y'])})" for one in near)
            if row['nivel_requerido']:
                text += self.t(f"; pide nivel {row['nivel_requerido']}",
                               f"; requires level {row['nivel_requerido']}")
            lines.append(text + '.')
        return lines

    def items_by_id(self, ids):
        return {row['item_id']: row for row in self.in_list(
            'SELECT item_id, nombre, nombre_en, nivel_objeto, nivel_requerido FROM ' + _ITEMS
            + ' WHERE item_id IN ({})', ids)}

    def path_lines(self, prof, low, high):
        """Qué recolectar o fabricar en cada tramo, según la guía de profesiones."""
        def overlaps(row):
            return row['habilidad_desde'] < high and row['habilidad_hasta'] > low
        steps = defaultdict(lambda: ([], []))
        nodes = [row for row in self.rows(
            'SELECT habilidad_desde, habilidad_hasta, nodo_en, item_id FROM ext_wh_profesion_nodo '
            'WHERE profesion_id = ?', (prof[0],)) if overlaps(row)]
        crafts = [row for row in self.rows(
            'SELECT habilidad_desde, habilidad_hasta, item_id, spell_id, cantidad '
            'FROM ext_wh_profesion_subida WHERE profesion_id = ? ORDER BY orden', (prof[0],))
            if overlaps(row)]
        names = self.items_by_id([row['item_id'] for row in nodes + crafts if row['item_id']])
        for row in nodes:
            item = names.get(row['item_id'])
            name = self.pick(item, 'nombre', 'nombre_en') if item else row['nodo_en']
            steps[(row['habilidad_desde'], row['habilidad_hasta'])][0].append(name)
        for row in crafts:
            item = names.get(row['item_id'])
            if item:
                amount = f" ×{row['cantidad']}" if row['cantidad'] else ''
                steps[(row['habilidad_desde'], row['habilidad_hasta'])][0].append(
                    self.pick(item, 'nombre', 'nombre_en') + amount)
        for row in self.rows(
                'SELECT habilidad_desde, habilidad_hasta, area_id, faccion '
                'FROM ext_wh_profesion_zona WHERE profesion_id = ?', (prof[0],)):
            if overlaps(row) and row['faccion'] != _OPPOSITE.get(self.faction):
                steps[(row['habilidad_desde'], row['habilidad_hasta'])][1].append(
                    self.db.zone_name(row['area_id'], self.lang))
        lines = []
        for (start, end), (things, zones) in sorted(steps.items())[:8]:
            text = self.t(f'{prof[1]} de {start} a {end}: ', f'{prof[1]} from {start} to {end}: ')
            text += ', '.join(dict.fromkeys(filter(None, things)))
            zones = list(dict.fromkeys(filter(None, zones)))
            if zones:
                text += self.t(' en ' if things else 'en ', ' in ' if things else 'in ') \
                    + ', '.join(zones)
            lines.append(text + '.')
        return lines

    def find_profesion(self, query):
        prof = self.profession(query)
        if prof is None:
            return []
        low = _number(query.get('habilidad'))
        high = _number(query.get('hasta')) or (low + 75 if low is not None else 300)
        low = low or 1
        return self.path_lines(prof, low, high) + self.rank_lines(prof, low if low > 1 else None)

    def find_recetas(self, query):
        prof = self.profession(query)
        if prof is None:
            return []
        skill = _number(query.get('habilidad'))
        by_effect = self.effect_recipes(prof, query)
        if by_effect:
            return by_effect
        rows = self.rows(
            'SELECT ID, RequiredSkillRank AS rango FROM ItemSparse WHERE RequiredSkill = ? '
            'AND RequiredSkillRank > 0', (prof[0],))
        # Los libros enseñan un rango y no una receta: van en las líneas de rango.
        books = {row['item_id'] for row in self.rows(
            'SELECT item_id FROM v_profesion_rango WHERE profesion_id = ?', (prof[0],))}
        recipes = {row['objeto_receta_id'] for row in self.rows(
            'SELECT objeto_receta_id FROM v_receta WHERE profesion_id = ?', (prof[0],))}
        rows = [row for row in rows if row['ID'] in recipes and row['ID'] not in books]
        if skill:
            exact = [row for row in rows if row['rango'] == skill]
            rows = exact or [row for row in rows if skill - 25 <= row['rango'] <= skill]
        vendors = self.vendors([row['ID'] for row in rows])
        names = self.items_by_id([row['ID'] for row in rows])
        lines = []
        for row in sorted(rows, key=lambda value: (value['ID'] not in vendors, value['rango'])):
            item = names.get(row['ID'])
            if item is None:
                continue
            sold = self.vendor_text(vendors.get(row['ID']), self.zone_of(query), 2)
            source = self.t('la vende ', 'sold by ') + sold if sold else ''
            if not source:
                drops = self.drop_text(row['ID'], 2)
                source = self.t('la suelta ', 'dropped by ') + drops if drops else ''
            if not source:
                continue
            lines.append(f"{self.pick(item, 'nombre', 'nombre_en')} "
                         + self.t(f"({prof[1]} {row['rango']}): ", f"({prof[1]} {row['rango']}): ")
                         + source + '.')
            if len(lines) == 8:
                break
        return lines + (self.rank_lines(prof, skill) if skill else [])

    def effect_recipes(self, prof, query, limit=6):
        """Recetas cuyo producto da la estadística pedida, las de su nivel primero."""
        wanted = normalize(' '.join(filter(None, (query.get('texto'), query.get('en')))))
        stats = [names for names in STATS if any(name in wanted for name in names)]
        if not stats:
            return []
        rows = self.cached(f'effects:{prof[0]}', lambda: self.rows(
            'SELECT r.receta_id, r.nombre, r.nombre_en, r.objeto, r.objeto_en, r.profesion, '
            'r.profesion_en, r.como_se_aprende, r.objeto_receta_id, '
            'r.habilidad_requerida, i.RequiredLevel AS nivel, s.ID AS hechizo, '
            's.Description_lang AS texto_en, s.Description_lang_esES AS texto_es '
            'FROM v_receta r JOIN ItemXItemEffect x ON x.ItemID = r.objeto_id '
            'JOIN ItemEffect e ON e.ID = x.ItemEffectID JOIN Spell s ON s.ID = e.SpellID '
            'LEFT JOIN ItemSparse i ON i.ID = r.objeto_id WHERE r.profesion_id = ?', (prof[0],)))
        found = {}
        for row in rows:
            # Sin nombre son pociones de otras versiones del juego.
            effect = self.effect_text(row) if row['objeto_en'] else ''
            if effect and all(any(name in normalize(effect) for name in names)
                              for names in stats):
                found.setdefault(row['receta_id'], (row, effect))
        skill = _number(query.get('habilidad'))
        level = self.level or 60

        def usable(row):
            return (row['nivel'] or 0) <= level and (
                not skill or (row['habilidad_requerida'] or 0) <= skill)
        ready = sorted((item for item in found.values() if usable(item[0])),
                       key=lambda item: -(item[0]['nivel'] or 0))
        later = sorted((item for item in found.values() if not usable(item[0])),
                       key=lambda item: item[0]['nivel'] or 0)
        lines = []
        for row, effect in (ready[:limit - 2] + later)[:limit]:
            details = [self.levels(row['nivel'] or 1, None)]
            if (row['habilidad_requerida'] or 0) > 1:
                details.append(f"{prof[1]} {row['habilidad_requerida']}")
            lines.append(f"{self.pick(row, 'objeto', 'objeto_en')} ({', '.join(details)}): "
                         f"{effect}{self.recipe_text(row)}.")
        return lines

    def effect_text(self, row):
        """«4 p. de aguante», sacado de la descripción del hechizo con sus cifras puestas."""
        text = row['texto_es'] if self.es and row['texto_es'] else row['texto_en'] or ''
        # La poción que restaura da una cantidad variable: el cliente no trae aquí el margen.
        restores = re.match(r'(Restaura|Restores) \$s1 (?:p\. de )?(\w+)\.', text)
        if restores:
            return ' '.join(restores.groups()).lower()
        found = _EFFECT.search(re.sub(r'\$g([^:;]*):[^;]*;', r'\1', text))
        if not found:
            return ''

        def value(match):
            spell = int(match.group(1) or row['hechizo'])
            points = self.rows('SELECT EffectBasePointsF FROM SpellEffect WHERE SpellID = ? '
                               'AND EffectIndex = ?', (spell, int(match.group(2)) - 1))
            return f'{abs(points[0][0]):g}' if points and points[0][0] else '?'
        result = re.sub(r'\$(\d*)s(\d)', value, found.group(1) or found.group(2))
        return '' if '$' in result or '?' in result else result

    def reagents(self, recipe_id):
        return '; '.join(
            f"{part['cantidad']}x {self.pick(part, 'objeto', 'objeto_en') or part['item_id']}"
            for part in self.rows('SELECT item_id, cantidad, objeto, objeto_en '
                                  'FROM v_receta_reactivo WHERE receta_id = ?', (recipe_id,)))

    def recipe_text(self, row):
        """Materiales de una receta y dónde se aprende."""
        text = self.t('; lleva ', '; needs ') + (self.reagents(row['receta_id']) or '?')
        scroll = row['objeto_receta_id']
        if scroll:
            skill = self.rows('SELECT RequiredSkillRank FROM ItemSparse WHERE ID = ?', (scroll,))
            if skill and skill[0][0]:
                text += self.t(f'; pide {skill[0][0]} de habilidad', f'; needs {skill[0][0]} skill')
            sold = self.vendor_text(self.vendors([scroll]).get(scroll), None, 2)
            drops = '' if sold else self.drop_text(scroll, 2)
            if sold:
                text += self.t('; la receta la vende ', '; recipe sold by ') + sold
            elif drops:
                text += self.t('; la receta la suelta ', '; recipe dropped by ') + drops
        elif row['como_se_aprende'] == 'instructor':
            text += self.t('; la enseña el instructor', '; taught by the trainer')
        return text

    def find_receta(self, query):
        if normalize(query.get('texto')) in self.profession_names():
            # «La receta de cocina a 225» es el libro o el instructor de ese rango.
            prof = self.profession(query)
            skill = _number(query.get('habilidad'))
            return [self.trainer_line(prof, skill, self.zone_of(query))] + self.rank_lines(prof, skill)
        rows = self.by_name('recipes', lambda: self.rows(
            'SELECT receta_id, nombre, nombre_en, objeto, objeto_en, profesion, profesion_en, '
            'como_se_aprende, objeto_receta_id FROM v_receta'), query, 2)
        lines = []
        for row in rows:
            text = f"{self.pick(row, 'nombre', 'nombre_en')} " \
                   f"({self.pick(row, 'profesion', 'profesion_en')}): "
            text += self.recipe_text(row).removeprefix('; ')
            lines.append(text + '.')
        return lines or self.find_objeto(query)

    # --- Eventos, misiones, zonas y mascotas -------------------------------------------------------

    def find_evento(self, query):
        wanted = normalize(' '.join(filter(None, (query.get('texto'), query.get('en')))))
        lines = []
        for english, (spanish, words) in EVENTS.items():
            if normalize(spanish) not in wanted and not any(word in wanted for word in words):
                continue
            for row in self.rows('SELECT * FROM v_evento WHERE nombre_en = ? LIMIT 1', (english,)):
                parts = []
                if row['inicio_mes'] and row['inicio_dia']:
                    parts.append(self.t(f"empieza el {row['inicio_dia']}/{row['inicio_mes']}",
                                        f"starts on {row['inicio_mes']}/{row['inicio_dia']} (month/day)"))
                else:
                    parts.append(self.t('no hay fecha confirmada en WoW Forever',
                                        'no confirmed date in WoW Forever'))
                if row['duracion_dias']:
                    days = f"{row['duracion_dias']:g}"
                    parts.append(self.t(f'dura {days} días', f'lasts {days} days'))
                if row['nota'] and row['nota'] != 'sin fechas en Forever':
                    parts.append(row['nota'])
                lines.append(f"{self.t(spanish, english)}: {'; '.join(parts)}. "
                             + self.t('El calendario del juego dice el día exacto.',
                                      'The in-game calendar shows the exact day.'))
        return lines

    def quest_spells(self):
        return self.rows(
            'SELECT DISTINCT n.ID, n.Name_lang_esES, n.Name_lang FROM v_mision_hechizo h '
            'JOIN v_mision_requisito r ON r.quest_id = h.quest_id AND r.clases IS NOT NULL '
            'JOIN SpellName n ON n.ID = h.spell_id')

    def quest_spell_in(self, question):
        """La habilidad de misión que nombra la pregunta, la de nombre más largo."""
        text = f' {normalize(question)} '
        names = {normalize(name) for row in self.quest_spells() for name in (row[1], row[2])}
        return max((name for name in names if name and f' {name} ' in text), key=len, default='')

    def spell_quest_lines(self, query):
        """La cadena de misiones que enseña una habilidad («forma de oso»), desde la primera."""
        spells = self.by_name('quest-spells', self.quest_spells, query, 1)
        if not spells:
            return []
        quests = self.cached('quest-chains', lambda: {row['quest_id']: row for row in self.rows(
            'SELECT q.quest_id, q.titulo, l.name AS titulo_en, r.nivel_requerido, r.razas, '
            'r.clases, r.siguiente_cadena FROM v_mision q '
            'JOIN v_mision_requisito r ON r.quest_id = q.quest_id '
            "LEFT JOIN ext_quest_l10n l ON l.quest_id = q.quest_id AND l.locale = 'enUS'")})
        races = {str(_RACE_IDS[tag]) for tag in _toc_player_tags(self.ctx) if tag in _RACE_IDS}
        mask = class_mask_from_name(self.ctx.get('class'))
        classes = {str(mask.bit_length())} if mask else set()

        def fits(quest_id):
            row = quests.get(quest_id)
            return row and all(not mine or not row[key] or mine & set(row[key].split(','))
                               for key, mine in (('razas', races), ('clases', classes)))
        found = [row['quest_id'] for row in self.rows(
            'SELECT h.quest_id FROM v_mision_hechizo h JOIN SpellName n ON n.ID = h.spell_id '
            'WHERE n.Name_lang = ?', (spells[0]['Name_lang'],))]
        teach = {quest_id for quest_id in found if fits(quest_id)}
        if not teach:
            # Pregunta por la habilidad de otra clase o raza.
            races = classes = set()
            teach = {quest_id for quest_id in found if fits(quest_id)}
        best = None
        for last in teach:
            if quests[last]['siguiente_cadena'] in teach:
                continue
            chain = [last]
            while len(chain) < 12:
                # Varias primeras misiones llevan a la misma: la que se da más cerca.
                before = [(self.quest_giver(quest_id), quest_id) for quest_id, row in quests.items()
                          if row['siguiente_cadena'] == chain[0] and quest_id not in chain
                          and fits(quest_id)]
                if not before:
                    break
                chain.insert(0, min(before, key=lambda item: (item[0] or (math.inf,))[0])[1])
            giver = self.quest_giver(chain[0])
            distance = giver[0] if giver else math.inf
            if best is None or (distance, -len(chain)) < best[0]:
                best = ((distance, -len(chain)), chain, giver)
        if best is None:
            return []
        _, chain, giver = best
        names = []
        for title, parts in groupby(self.pick(quests[quest_id], 'titulo', 'titulo_en')
                                    for quest_id in chain):
            count = len(list(parts))
            names.append(f'«{title}»' + (self.t(f' ({count} misiones seguidas)',
                                                f' ({count} quests in a row)') if count > 1 else ''))
        spell = self.pick(spells[0], 'Name_lang_esES', 'Name_lang')
        level = self.levels(quests[chain[0]]['nivel_requerido'], None)
        text = self.t(f'La habilidad «{spell}» se aprende con misiones',
                      f'The ability «{spell}» is learned through quests')
        text += f' ({level})' if level else ''
        if giver:
            who = f'{self.npc_name(giver[1])} ({giver[2]})'
            text += self.t(f': la primera, {names[0]}, la da {who}',
                           f': the first one, {names[0]}, is given by {who}')
        else:
            text += self.t(f': la primera es {names[0]}', f': the first one is {names[0]}')
        if len(names) > 1:
            text += self.t('; después, en orden: ', '; then, in order: ') + ', '.join(names[1:])
        return [text + '.']

    def quest_giver(self, quest_id):
        near = self.npcs_near([row['npc_id'] for row in self.rows(
            "SELECT npc_id FROM v_mision_npc WHERE quest_id = ? AND rol = 'dador'", (quest_id,))])
        return near[0] if near else None

    def find_mision(self, query):
        lines = self.spell_quest_lines(query)
        rows = self.by_name('quests', lambda: self.rows(
            'SELECT q.quest_id, q.titulo, l.name AS titulo_en, q.nivel, q.xp, q.zona, q.objetivo '
            'FROM v_mision q LEFT JOIN ext_quest_l10n l ON l.quest_id = q.quest_id '
            "AND l.locale = 'enUS'") or self.rows(
            'SELECT quest_id, titulo, NULL AS titulo_en, nivel, xp, zona, objetivo FROM v_mision'),
            query, 2)
        if lines:
            # «Forma acuática» es a la vez una habilidad y una misión.
            wanted = {normalize(query.get('texto')), normalize(query.get('en'))} - {''}
            rows = [row for row in rows if wanted & {normalize(row[1]), normalize(row[2])}]
        for row in rows:
            parts = [self.levels(row['nivel'], None), row['zona'] or '']
            text = f"{self.t('Misión', 'Quest')} «{self.pick(row, 'titulo', 'titulo_en')}» " \
                   f"({', '.join(filter(None, parts))})"
            if row['objetivo']:
                text += f": {row['objetivo'].strip()}"
            for role, spanish, english in (('dador', 'la da', 'given by'),
                                           ('entrega', 'se entrega a', 'turn in to')):
                near = self.npcs_near([value['npc_id'] for value in self.rows(
                    'SELECT npc_id FROM v_mision_npc WHERE quest_id = ? AND rol = ?',
                    (row['quest_id'], role))])
                if near:
                    text += f" · {self.t(spanish, english)} {self.npc_name(near[0][1])} ({near[0][2]})"
            if row['xp']:
                text += f" · {row['xp']} XP"
            lines.append(text + '.')
        return lines

    def find_misiones_zona(self, query):
        zone = self.zone_of(query)
        area = zone[0] if zone else self.zone_id
        level = _number(query.get('nivel')) or self.level or 1
        quests = self.db.quests_in_zone(area, level, self.faction, self.lang, 8) if area else []
        if not quests:
            return []
        parts, seen = [], set()
        for quest in quests:
            if quest['name'] in seen:
                continue
            seen.add(quest['name'])
            where = f" {quest['x']:.1f}, {quest['y']:.1f}" if quest.get('x') is not None else ''
            parts.append(f"«{quest['name']}» ({self.levels(quest['level'], None)}, "
                         f"{quest.get('starter') or '?'}{where})")
        name = self.db.zone_name(area, self.lang)
        return [self.t(f'Misiones de {name} para nivel {level}: ',
                       f'{name} quests for level {level}: ') + '; '.join(parts) + '.']

    def find_zonas_nivel(self, query):
        level = _number(query.get('nivel')) or self.level
        zones = self.db.zones_for_level(level, self.lang, 8) if level else []
        if not zones:
            return []
        return [self.t(f'Zonas para nivel {level}: ', f'Zones for level {level}: ')
                + ', '.join(f"{zone['name']} ({zone['min']}-{zone['max']})" for zone in zones) + '.']

    def find_mascota(self, query):
        wanted = [_stem(word) for text in (query.get('texto'), query.get('en'))
                  for word in _words(text)]
        families = {family for family, others in FAMILIES.items()
                    if any(_stems(name) <= set(wanted) for name in (family,) + others)}
        level = _number(query.get('nivel')) or self.level or 60
        names = {name for family in families for name in (normalize(family),)
                 + tuple(normalize(other) for other in FAMILIES[family])}
        beasts = []
        for row in self.npc_index().values():
            if (row['nivel_min'] or 99) > level or row['clasificacion'] == 'worldboss':
                continue
            if families:
                known = row['familia'] in families
                # Muchas bestias no traen familia: valen si el nombre la dice.
                words = set(normalize(row['nombre']).split()) | set(
                    normalize(row['nombre_en']).split())
                if not known and (row['familia'] or row['tipo'] not in (None, 'Bestia')
                                  or not words & names):
                    continue
            elif row['tipo'] != 'Bestia' or not row['familia'] or not wanted \
                    or not set(wanted) <= (_stems(row['nombre']) | _stems(row['nombre_en'])):
                continue
            beasts.append(row)
        zone = self.zone_of(query)
        ids = [row['npc_id'] for row in beasts]
        near = (zone and self.npcs_near(ids, zone[0])) or self.npcs_near(ids)
        index = self.npc_index()
        if not near:
            return []

        # Cerca hay sobre todo bestias muy bajas: se enseñan las dos cosas.
        def text(entry):
            row = index[entry[1]]
            kind = {'elite': self.t('élite', 'elite'), 'rare': self.t('rara', 'rare'),
                    'rareelite': self.t('rara élite', 'rare elite')}.get(row['clasificacion'], '')
            return (f"{self.pick(row, 'nombre', 'nombre_en')} "
                    f"({', '.join(filter(None, (self.levels(row['nivel_min'], row['nivel_max']), kind, entry[2])))})")
        label = ', '.join(sorted(families)) if self.es and families else (query.get('texto') or '')
        lines = [self.t(f'Bestias domables ({label}) hasta nivel {level}, las más cercanas: ',
                        f'Tameable beasts ({label}) up to level {level}, nearest: ')
                 + '; '.join(text(entry) for entry in near[:4]) + '.']
        strong = sorted((entry for entry in near[4:]
                         if (index[entry[1]]['nivel_min'] or 0) >= level - 8),
                        key=lambda entry: -(index[entry[1]]['nivel_min'] or 0))
        if strong:
            lines.append(self.t('Las de más nivel que ya puede domar: ', 'Highest level available: ')
                         + '; '.join(text(entry) for entry in strong[:3]) + '.')
        return lines
