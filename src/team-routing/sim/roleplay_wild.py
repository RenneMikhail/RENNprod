"""The sets of wild.txt: --scenes wild1 … wild10. Each talk goes in its own new group; the project after «@» is also asked about in private."""
import pathlib
from roleplay import *  # noqa: F403
from roleplay import args

WHO = {'З': Person(81, 'Зоя', 'менеджер'), 'П': Person(82, 'Петя', 'оператор'), 'К': Person(83, 'Кира', 'монтажёр'), 'Г': Person(84, 'Гоша', 'гафер'), 'А': Person(85, 'Алла', 'клиент')}
BOSS = WHO['З']

def read(number):
    text = (pathlib.Path(__file__).parent / 'wild.txt').read_text();return [x for x in text.split(f'\n= {number}\n')[1].split('\n= ')[0].splitlines() if x.strip()]

def told(person, words, since):return any(e['who'] == 'бот' and e['chat'] == person.tg and re.search(words, e['text'], re.I | re.S) for e in LOG[since:])
def said(person, since):return [e['text'][:260] for e in LOG[since:] if e['who'] == 'бот' and e['chat'] == person.tg]

def button(since):
    """The manager presses the main button of the newest card of this talk."""
    fresh = [m for (chat, i), m in TG.messages.items() if chat == BOSS.tg and i > since]
    for m in sorted(fresh, key=lambda m:-m['id']):
        for label in ('Подтвердить', 'Изменить', 'Отменить съёмку', 'Отменить', 'Отменяем'):
            if any(label.lower() in b['text'].lower() for row in (m['keys'] or {}).get('inline_keyboard', []) for b in row):
                BOSS.press(label, m['text'])
                if any('Москва' in b['text'] for x in list(TG.messages.values()) if x['chat'] == BOSS.tg and x['id'] > m['id'] for row in (x['keys'] or {}).get('inline_keyboard', []) for b in row):BOSS.press('Москва')
                return
    NOTES.append(f'{now()} нет карточки для кнопки')

def talk(number, name, words):
    g = Group(-1006000000 - number, name);g.add_bot(BOSS);BOSS.press('Новый проект', g.title);since = TG.n
    for part in words.split(' / '):
        part = part.strip()
        if part == '!':work();work();button(since);since = TG.n;continue
        who, text = part.split(':', 1);who, text = WHO[who.strip()], text.strip()
        if text.startswith('🎤'):who.voice(g, text[1:].strip())
        else:who.say(g, text)
    work();work();return g

def wanted(text):
    out = []
    for one in text.split(';'):
        kind, day, start, end = one.split();d, m = (day.split('.') + ['1'])[:2];out.append((kind, f'2027-{int(m):02d}-{int(d):02d}', start, end))
    return sorted(out)

def fits(es, want):return len(es) == len(want) and all(k == e['kind'] and d == e['day'] and s in ('?', e['start_time']) and t in ('?', e['end_time']) for e, (k, d, s, t) in zip(sorted(es, key=lambda e:(e['kind'], e['day'], e['start_time'])), want))

def play():
    scene('Команда');number = int(args.scenes[4:])
    with core.connect() as c:telegram_link.schema(c);chats.schema(c);people.schema(c);c.execute('INSERT INTO telegram_account VALUES(?,?)', (auth.create_user('owner', 'test-password-long', 'owner'), 80))
    for p, role, words in ((BOSS, 'manager', 'менеджер'), (WHO['П'], 'employee', 'оператор'), (WHO['К'], 'employee', 'монтажер'), (WHO['Г'], 'employee', 'гафер')):
        with auth.connect() as a:owner = auth.user(a.execute("SELECT * FROM account WHERE role='owner'").fetchone())
        p.bot('/start ' + auth.create_invite(owner, role)['code']);p.bot(words);p.press('Верно')
    last = ''
    for i, line in enumerate(read(number), 1):
        n = len(LOG)
        if line[0] == '@':
            last, words = (x.strip() for x in line[1:].split('|', 1));scene(last)
            for p in (WHO['К'], WHO['Г']):words += f' / {next(k for k, v in WHO.items() if v is p)}: я в деле'
            talk(i, last, words)
        elif line[0] in '?*':
            who, text, want = (x.strip() for x in line[1:].split('|', 2));p = WHO[who];p.bot(text, last if p.topic(last) else None);work();got = said(p, n)
            if line[0] == '?':check(f'Вопрос: {p.role}, «{text}»', told(p, want, n), got)
            else:check(f'Ремесло: «{text}»', any('📖' in x and re.search(want, x, re.I) for x in got), got)
        else:
            name, want, words = (x.strip() for x in line.split('|', 2)) if '$' not in line else (lambda a:(a[0].strip(), '|'.join(a[1:-1]).strip(), a[-1].strip()))(line.split('|'))
            scene(name);talk(i, f'Проект {i}', words);es = [e for e in events() if e['project'] == f'Проект {i}']
            if want[0] == '$':ok = told(BOSS, want[1:], n + 3) and any(re.search(want[1:], x, re.I) and re.search('[Дд]еньг|[Тт]ехник|стира|список|замен', x) for x in said(BOSS, n)) and not es;got = said(BOSS, n)[-3:]
            else:ok, got = fits(es, wanted(want) if want != '-' else []), brief(es) or said(BOSS, n)[-2:]
            check(f'{name}: {words}', ok, got)
