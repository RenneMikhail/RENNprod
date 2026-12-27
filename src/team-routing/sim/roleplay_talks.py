"""The fifth set: short talks, each in its own new group, to count how often the bot understands an agreement it has never seen. Written after all corrections, played once."""
from roleplay import *  # noqa: F403

HEAD = Person(81, 'Глава', 'владелец')
ZOYA = Person(82, 'Зоя', 'менеджер')
PETYA = Person(83, 'Петя', 'оператор')
KIRA = Person(84, 'Кира', 'монтажёр')
Z, P, K = ZOYA, PETYA, KIRA

def invite(person, role):
    with auth.connect() as a:owner = auth.user(a.execute("SELECT * FROM account WHERE role='owner'").fetchone())
    person.bot('/start ' + auth.create_invite(owner, role)['code'])

def of(group, kind='shoot'):return [e for e in events() if e['project'] == group.title and (not kind or e['kind'] == kind)]
def one(group, day, start, end='', kind='shoot'):
    es = of(group, kind);return len(es) == 1 and (es[0]['day'], es[0]['start_time']) == (day, start) and (not end or es[0]['end_time'] == end)
def told(person, words, since=0):return any(e['who'] == 'бот' and e['chat'] == person.tg and re.search(words, e['text'], re.I | re.S) for e in LOG[since:])
def bot_said(since, person=None):return [e['text'][:200] for e in LOG[since:] if e['who'] == 'бот' and (not person or e['chat'] == person.tg)]
def last_voice(p, text, topic):
    f = f'v{TG.next()}';TG.files[f] = b'voice';TG.voices[f] = text;p.send({'id': p.tg, 'type': 'private'}, topic, {'voice': {'file_id': f, 'duration': 4, 'file_size': 10}}, p.topic(topic), show='🎤 ' + text);work(5)

# (what it is, talk, kind, day, start, end); day None: nothing may appear
TALKS = [
    ('дата и время одной фразой', [(Z, 'Съёмка у стоматолога во вторник 19 января с 10 до 14'), (P, 'есть')], 'shoot', '2027-01-19', '10:00', '14:00'),
    ('предложение и согласие', [(Z, 'Можем снять ролик в субботу к полудню?'), (P, 'да, суббота ок')], 'shoot', '2027-01-16', '12:00', ''),
    ('время решают после даты', [(Z, 'Снимаем 21 января'), (P, 'во сколько?'), (Z, 'в 13'), (P, 'понял')], 'shoot', '2027-01-21', '13:00', ''),
    ('передумали в том же разговоре', [(Z, 'съёмка 22-го в 9'), (P, 'рано, давай в 11'), (Z, 'хорошо, в 11')], 'shoot', '2027-01-22', '11:00', ''),
    ('созвон завтра вечером', [(Z, 'созвонимся завтра в 8 вечера по раскадровке'), (K, 'да')], 'call', '2027-01-12', '20:00', ''),
    ('встреча словами', [(Z, 'встречаемся в четверг в полчетвертого в кофейне, обсудим сценарий'), (P, 'приду')], 'meeting', '2027-01-14', '15:30', ''),
    ('срок монтажа', [(Z, 'Кира, ролик нужен к 25 января'), (K, 'успею')], 'deadline', '2027-01-25', '', ''),
    ('только мечты', [(P, 'вот бы снять что-нибудь в горах в марте'), (Z, 'мечтать не вредно')], None, None, '', ''),
    ('никто не согласился', [(Z, 'сможете 18-го?'), (P, 'нет'), (K, 'я тоже занята')], None, None, '', ''),
    ('прошлая съёмка', [(P, 'классно поработали 9 января, спасибо'), (Z, 'да, супер')], None, None, '', ''),
    ('ночная съёмка', [(Z, 'Ночная съёмка 28 января, с 22 до 4 утра, парк'), (P, 'возьму термос'), (Z, 'договорились')], 'shoot', '2027-01-28', '22:00', '04:00'),
    ('послезавтра', [(Z, 'послезавтра в 15:00 снимаем интервью с директором'), (P, 'буду к 14')], 'shoot', '2027-01-13', '15:00', ''),
    ('по-английски вперемешку', [(Z, 'shoot day 2 февраля, call time 8:00, wrap в 18:00'), (P, 'окей')], 'shoot', '2027-02-02', '08:00', '18:00'),
    ('с опечатками', [(Z, 'сьемка в пятницу 15го в 16 00, офис на тверской'), (P, 'ага')], 'shoot', '2027-01-15', '16:00', ''),
]

def play():
    scene('Д0. Команда')
    with core.connect() as c:telegram_link.schema(c);chats.schema(c);people.schema(c);c.execute('INSERT INTO telegram_account VALUES(?,?)', (auth.create_user('owner', 'test-password-long', 'owner'), 81))
    for p, role, words in ((ZOYA, 'manager', 'менеджер'), (PETYA, 'employee', 'оператор'), (KIRA, 'employee', 'монтажер')):invite(p, role);p.bot(words);p.press('Верно')
    for i, (name, talk, kind, day, start, end) in enumerate(TALKS, 1):
        g = Group(-1005000000 - i, f'Проект {i}');scene(f'Д{i}. {name}');g.add_bot(ZOYA);ZOYA.press('Новый проект', g.title)
        for who, text in talk:who.say(g, text)
        work();work();es = of(g, None)
        check(f'{name}: ' + ' / '.join(t for _, t in talk), not es if kind is None else len(es) == 1 and (es[0]['kind'], es[0]['day'], es[0]['start_time'], es[0]['end_time']) == (kind, day, start, end), brief(es))
