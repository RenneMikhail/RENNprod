"""What the studio knows about shoots: departments, roles, kinds of shoots, documents and what depends on what.

The data is in the JSON files of this folder; the numbers are counted in calc.py. Nothing here reads the database or the network.
The language model gets only the slice it needs (one role, one kind of shoot), never the whole folder."""
import difflib, functools, json, math, pathlib, re

ROOT = pathlib.Path(__file__).parent
SMALL, MEDIUM = 4, 12  # people on the set: up to 4 is a small shoot, up to 12 a medium one, more is a large one


@functools.lru_cache(maxsize=None)
def load(name):
    """load('departments'), load('roles/dop'), load('formats/podcast'). Treat the answer as read-only."""
    path = (ROOT / f'{name}.json').resolve()
    if ROOT.resolve() not in path.parents:raise ValueError('Нет такого раздела знаний')
    return json.loads(path.read_text(encoding='utf-8'))

def names(folder):return sorted(p.stem for p in (ROOT / folder).glob('*.json') if not p.name.startswith('.'))  # macOS leaves «._name.json» on external drives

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


ASSISTANT = r'(?:ассистент|помощни[кц]|зам|assistant)[а-яa-z]*'

def roles_of(text):
    """An assistant never gets the role of the boss: without words of their own («ассистент гафера») the person is asked.
    «DoP / монтажёр» -> ['dop', 'editor'], in the order they are written. The longest words win where they overlap. [] means ask the person."""
    text, found, taken = _norm(text), [], []
    for role in names('roles'):
        for stem in load(f'roles/{role}')['words']:
            at = _find(text, stem)
            if at is not None:found.append((-len(stem.lstrip('=')), at, role))
    for length, at, role in sorted(found):
        if all(at >= end or at - length <= start for start, end, _ in taken):
            word = re.match(r'[a-zа-я-]*', text[at - length:]).end() + at - length
            helper = re.search(ASSISTANT + r'(?: to| of| the)*\s$', text[:at]) or re.match(r"(?:['’]s)?\s(?:ассистент|assistant)", text[word:])
            taken.append((at, at - length, None if helper else role))
    return list(dict.fromkeys(role for _, _, role in sorted(taken, key=lambda t: t[:2]) if role))

def _all_words():
    """{word: role ids} of the dictionary and of the slang, only the words that are long enough to look for a slip of the finger."""
    out = {}
    for role in names('roles'):
        for w in load(f'roles/{role}')['words']:out.setdefault(w.lstrip('='), [role])
    for w, roles in load('role_slang')['words'].items():out.setdefault(w.lstrip('='), roles)
    return out

def roles_typed(text):
    """What a person answered to «чем вы занимаетесь»: slang and slips of the finger count here, unlike in names and profiles, where «Гафар» is not a gaffer."""
    found = roles_of(text);text = _norm(text);words = re.findall(r'[a-zа-я0-9-]+', text)
    if re.search(ASSISTANT, text):return found
    slang = load('role_slang')['words'];extra = [(at, r) for w, roles in slang.items() if (at := _find(text, w)) is not None for r in roles]
    known = _all_words()
    for w in words:
        if len(w) < 5 or roles_of(w) or any(_find(w, k) is not None for k in slang):continue  # the word is known as it is
        near = difflib.get_close_matches(w, [k for k in known if ' ' not in k and k[0] == w[0] and abs(len(k) - len(w)) < 3], 1, .8)
        if near:extra += [(text.find(w), r) for r in known[near[0]]]
    places = [(min((at for w in load(f'roles/{r}')['words'] if (at := _find(text, w)) is not None), default=0), r) for r in found]
    return list(dict.fromkeys(r for _, r in sorted(places + extra, key=lambda x: x[0])))[:3]

def suggest(text, limit=6):
    """The first letters of a profession, «ОПР» or «мон»: role ids to offer as buttons. The letters may skip some («опр» is «оператор»), but the first one stands."""
    text = _norm(text).strip(' .')
    if not re.fullmatch(r'[a-zа-я0-9-]{2,6}', text):return []
    straight, loose = [], []
    for w, roles in _all_words().items():
        first = w.split()[0]
        if first.startswith(text):straight.append((len(first), w, roles))
        elif len(text) >= 3 and first[0] == text[0] and re.search('^' + '.*?'.join(map(re.escape, text)), first):loose.append((len(first), w, roles))
    pick = lambda rows: [r for _, _, roles in sorted(rows, key=lambda x: x[:2]) for r in roles]
    return list(dict.fromkeys(pick(straight) or pick(loose)))[:limit]

SHORT = ('гул', 'еду', 'еда', 'еды', 'пар', 'дым', 'бум')  # three letters that say enough

def _stems(text):
    t = _norm(text);return {w[:3] if len(w) == 4 and w[-1] in 'аеиоуыюя' else w[:min(7, max(4, len(w) - 3))] for w in re.findall(r'[a-zа-я0-9]{4,}', t) if w not in COMMON} | {f'{w[:2 if w[0] == "е" else 3]}*' for w in re.findall(r'\b(?:' + '|'.join(SHORT) + r')(?:а|у|ом|ой)?\b', t)}

COMMON = set('рядом разные разный разных одного одной один одна начинать начать ролик ролика видео чтобы делают делать нужны какогоесть если когда какой какая какие какое можно нужно надо лучше чтобы этот этого быть будет будут снимать снимаем сделать делать сколько почему зачем подскажи подскажите пожалуйста хочу меня тебя себя вообще просто между после перед через'.split())

@functools.lru_cache(maxsize=1)
def _sayings():
    """Every rule of a book, word of a named person and known mistake, once, with its word beginnings; and how rare each beginning is."""
    out, count = {}, {}
    for role in names('roles'):
        r = load(f'roles/{role}')
        for kind in ('rules', 'experts', 'mistakes'):
            for x in r.get(kind) or []:
                if x.get('basis') == 'inference' or x['text'] in out:continue  # only what somebody has really said
                out[x['text']] = {'text': x['text'], 'who': x.get('who', ''), 'role': role, 'basis': x['basis'], 'page': x.get('page'), 'mistake': kind == 'mistakes'}
    rows = [(x, _stems(x['text'])) for x in out.values()] + [({'who': '', 'page': None, 'mistake': False, **x}, _stems(x['when'] + ' ' + x['text'])) for x in load('practice')['rows']]  # advice for the set is also found by the words people use for the trouble
    for _, stems in rows:
        for w in stems:count[w] = count.get(w, 0) + 1
    return rows, {w: math.log(len(rows) / n) for w, n in count.items()}

def sayings(question, own=(), limit=10):
    """What the base may say about a question of the craft, the closest first. The words only bring the candidates: whether one of them answers is for the model to pick, and the text is shown as it is written."""
    want = _stems(question);rows, rare = _sayings();same = lambda a, b: a == b or len(min(a, b, key=len)) >= 4 and (a.startswith(b) or b.startswith(a))
    scored = []
    for x, stems in rows:
        score = sum(max((rare[h] for h in stems if same(w, h)), default=0) for w in want)
        if score:scored.append((-(score + (1 if x['role'] in own else 0)), len(scored), x))
    return [x for _, _, x in sorted(scored)[:limit]]

def exact(question, x):
    """The trouble in the question is named by the advice itself with a rare word, and the question is short."""
    want = _stems(question);return len(want & _stems(x.get('when') or '')) >= 3 or len(want) <= 3 and any(sum(w in stems for _, stems in _sayings()[0]) <= 2 for w in want & _stems(x.get('when') or ''))

def source_name(basis):return next((s['title'] for s in load('sources')['sources'] + load('practice')['sources'] if s['id'] == basis), basis)

def question(ident):
    """The question by its id, with its role and stage."""
    role = ident.split('.')[0]
    return next((q for q in load(f'roles/{role}')['questions'] if q['id'] == ident), None) if role in names('roles') else None

def format_of(text):
    """The kind of the shoot by the words of its title, or None."""
    text = _norm(text);return next((f for f, words in load('format_words')['words'] for w in words if re.search(rf'(?<![a-zа-я]){re.escape(w)}', text)), None)

def scale(people):return 'small' if people <= SMALL else 'medium' if people <= MEDIUM else 'large'

def who_answers(role, present):
    """The role itself, or the nearest one on this shoot that takes over its questions. None: nobody, ask the owner."""
    seen = set()
    while role and role not in seen:
        if role in present:return role
        seen.add(role);role = load(f'roles/{role}')['who_else']
    return next((r for r in ('manager', 'producer', 'client') if r in present), None)

def questions(present, people, stage, known=(), format=None):
    """What to ask now, each question once and only to the one who can answer: [{'id', 'text', 'kind', 'fills', 'about', 'role', 'ask'}].

    kind: ask = the answer goes into the fields of fills; check = a remark on what is already known; approve = yes or no to it.
    about: the known fields a check or an approval speaks of. Never write the answer over them. These questions come every time: the caller remembers the ids already asked.
    Date, address and time (kind card in the files) are confirmed by cards and never come from here.
    known: fields that already have an answer. A role that is missing is covered by another one only if this kind of shoot needs it and the shoot is big enough.
    Nothing is asked before the fields it depends on are known."""
    present, known, asked, out = set(present), set(known), set(), []
    needed = {r for s in load(f'formats/{format}')['stages'] for r in s['joins']} if format else set()
    levels = ('small', 'medium', 'large');size = levels.index(scale(people))
    for name in sorted(names('roles'), key=lambda r: (r not in present, r)):
        ask = who_answers(name, present)
        if ask is None or name not in present and name not in needed:continue
        for q in load(f'roles/{name}')['questions']:
            fills = set(q['fills']) - set(q['needs'])
            if format not in load('question_scope')['only'].get(q['id'], [format]):continue  # the kind of the shoot is unknown: only what every shoot needs
            if q['kind'] == 'card' or q['stage'] != stage or name not in present and levels.index(q['from_scale']) > size:continue
            if not set(q['needs']) <= known or fills and fills <= known | asked:continue
            asked |= fills;out.append({'id': q['id'], 'text': q['text'], 'kind': q['kind'], 'fills': [f for f in q['fills'] if f in fills], 'about': [f for f in q['fills'] if f not in fills], 'role': name, 'ask': ask})
    return out
