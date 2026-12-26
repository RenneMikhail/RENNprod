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
