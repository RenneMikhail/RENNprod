"""What the studio knows about shoots: departments, roles, kinds of shoots, documents and what depends on what.

The data is in the JSON files of this folder; the numbers are counted in calc.py. Nothing here reads the database or the network.
The language model gets only the slice it needs (one role, one kind of shoot), never the whole folder."""
import functools, json, pathlib, re

ROOT = pathlib.Path(__file__).parent
SMALL, MEDIUM = 4, 12  # people on the set: up to 4 is a small shoot, up to 12 a medium one, more is a large one


@functools.lru_cache(maxsize=None)
def load(name):
    """load('departments'), load('roles/dop'), load('formats/podcast'). Treat the answer as read-only."""
    path = (ROOT / f'{name}.json').resolve()
    if ROOT.resolve() not in path.parents:raise ValueError('Нет такого раздела знаний')
    return json.loads(path.read_text(encoding='utf-8'))

def names(folder):return sorted(p.stem for p in (ROOT / folder).glob('*.json'))

def _norm(text):return re.sub(r'\s+', ' ', str(text).lower().replace('ё', 'е')).strip()

def _find(text, stem):
    """Where the stem starts a word in the text, or None. «=nd» must be the whole word."""
    whole, stem = stem.startswith('='), stem.lstrip('=')
    if stem not in text:return None
    m = re.search(r'(?<![a-zа-я0-9])' + re.escape(stem) + (r'(?![a-zа-я0-9])' if whole else ''), text)
    return m and m.start()

def _best(text, words):
    """words: {answer: [stems]}. The longest stem wins, then the one said first."""
    text, found = _norm(text), []
    for answer, stems in words.items():
        for stem in stems:
            at = _find(text, stem)
            if at is not None:found.append((-len(stem.lstrip('=')), at, answer))
    return min(found)[2] if found else None


def department_of_topic(title):
    """«СВЕТ» -> light. A topic nobody knows belongs to everybody: general."""
    return _best(title, {d['id']: d['topic_words'] for d in load('departments')['departments']}) or 'general'

def gear(line):
    """«Aputure 600d, 2 шт.» -> {'category': 'light', 'department': 'light'}. None when the words are unknown: ask, do not guess."""
    data = load('gear_words');category = _best(line, data['words'])
    return category and {'category': category, 'department': data['category_department'][category]}


def roles_of(text):
    """«DoP / монтажёр» -> ['dop', 'editor'], in the order they are written. The longest words win where they overlap. [] means ask the person."""
    text, found, taken = _norm(text), [], []
    for role in names('roles'):
        for stem in load(f'roles/{role}')['words']:
            at = _find(text, stem)
            if at is not None:found.append((-len(stem.lstrip('=')), at, role))
    for length, at, role in sorted(found):
        if all(at >= end or at - length <= start for start, end, _ in taken):taken.append((at, at - length, role))
    return list(dict.fromkeys(role for _, _, role in sorted(taken)))

def scale(people):return 'small' if people <= SMALL else 'medium' if people <= MEDIUM else 'large'

def who_answers(role, present):
    """The role itself, or the nearest one on this shoot that takes over its questions. None: nobody, ask the owner."""
    seen = set()
    while role and role not in seen:
        if role in present:return role
        seen.add(role);role = load(f'roles/{role}')['who_else']
    return next((r for r in ('manager', 'producer', 'client') if r in present), None)

def questions(present, people, stage, known=(), format=None):
    """What to ask now, each question once and only to the one who can answer: [{'id', 'text', 'fills', 'role', 'ask'}].

    known: fields that already have an answer. A role that is missing is covered by another one only if this kind of shoot needs it and the shoot is big enough.
    Nothing is asked before the fields it depends on are known."""
    present, known, asked, out = set(present), set(known), set(), []
    needed = {r for s in load(f'formats/{format}')['stages'] for r in s['joins']} if format else set()
    levels = ('small', 'medium', 'large');size = levels.index(scale(people))
    for name in sorted(names('roles'), key=lambda r: (r not in present, r)):
        ask = who_answers(name, present)
        if ask is None or name not in present and name not in needed:continue
        for q in load(f'roles/{name}')['questions']:
            fills = set(q['fills'])
            if q['stage'] != stage or name not in present and levels.index(q['from_scale']) > size:continue
            if not set(q['needs']) <= known or fills and fills <= known | asked:continue
            asked |= fills;out.append({'id': q['id'], 'text': q['text'], 'fills': q['fills'], 'role': name, 'ask': ask})
    return out
