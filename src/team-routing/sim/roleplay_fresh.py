"""The fourth set: written after the bot was corrected on the first three and played once. A fashion shoot, a conference and a talk show, with other habits of writing. All names are made up."""
from roleplay import *  # noqa: F403

HEAD = Person(61, 'Роман', 'владелец')
VERA = Person(62, 'Вера', 'менеджер', answers=[('', 'спрошу')])
STAS = Person(63, 'Стас', 'оператор', answers=[('', 'как обычно')])
LIZA = Person(64, 'Лиза', 'стилист', answers=[('', 'готово')])
YURA = Person(65, 'Юра', 'свет', answers=[('', 'есть')])
FEDYA = Person(66, 'Федя', 'монтажёр', answers=[('', 'ок')])
MARK = Person(67, 'Марк', 'звукорежиссёр', answers=[('', 'ок')])

LOOK = Group(-1004000001, 'Лукбук весна')
CONF = Group(-1004000002, 'Конференция по логистике')
SHOW = Group(-1004000003, 'Ток-шоу «Кухня»')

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

def start():
    scene('Ч1. Знакомство')
    with core.connect() as c:telegram_link.schema(c);chats.schema(c);people.schema(c);c.execute('INSERT INTO telegram_account VALUES(?,?)', (auth.create_user('owner', 'test-password-long', 'owner'), 61))
    for p, role, words, want in ((VERA, 'manager', 'менеджер проектов', 'manager'), (STAS, 'employee', 'видеограф', 'camera editor dop'), (LIZA, 'employee', 'стилист', 'stylist costume makeup'), (YURA, 'employee', 'главный по свету', 'gaffer'), (FEDYA, 'employee', 'монтажер', 'editor'), (MARK, 'employee', 'пишу и свожу звук', 'sound sound_post')):
        invite(p, role);p.bot(words);ok = p.press('Верно')
        with core.connect() as c:got = people.roles(c, p.tg, '')
        check(f'Роль: «{words}»', ok and set(got) & set(want.split()), got)

def look():
    scene('Ч2. Лукбук: короткие сообщения, решение из кусочков')
    LOOK.add_bot(VERA);VERA.press('Новый проект')
    for p in (VERA, STAS, LIZA, YURA, FEDYA):p.say(LOOK, 'привет')
    work()
    VERA.say(LOOK, 'снимаем в среду?');STAS.say(LOOK, 'эту или следующую');VERA.say(LOOK, '20-го');LIZA.say(LOOK, 'могу с 11');STAS.say(LOOK, 'ну давайте с 11');VERA.say(LOOK, 'ок, фиксирую');work()
    check('Лукбук 20.01 с 11:00', one(LOOK, '2027-01-20', '11:00'), brief(events()));VERA.press('Подтвердить');VERA.press('Москва')
    VERA.say(LOOK, 'циклорама на Лесной 14к2, 3 этаж');work();VERA.press('Изменить');check('Адрес: Лесной 14к2', any('14к2' in e['place'] for e in of(LOOK)), brief(events()))
    n = len(LOG);YURA.say(LOOK, 'беру 12 к за день, норм?');VERA.say(LOOK, 'норм');work();check('12 к на карточке денег', told(VERA, r'деньгах.*12', n), bot_said(n));VERA.press('Записать', 'деньгах')
    n = len(LOG);YURA.say(LOOK, 'Нужно заказать:\nNanlite Forza 500 - 2\nсофтбокс 120 - 2\nбумажный фон белый 2.72 - 1\nC-stand - 4\nпесок - 6');work();check('Список света из чата разобран', told(VERA, 'список', n), bot_said(n, VERA));VERA.press('✅', 'список')
    LIZA.say(LOOK, 'я приду к 9, надо отпарить вещи');work();check('Стилист приходит раньше, съёмка на месте', one(LOOK, '2027-01-20', '11:00'), brief(events()))
    STAS.voice(LOOK, 'Вер, слушай, давай на час позже начнём, я с другой съёмки еду');VERA.say(LOOK, 'хорошо, на час позже');work();work();VERA.press('Изменить');check('На час позже: 12:00', one(LOOK, '2027-01-20', '12:00'), brief(events()))
    n = len(LOG);STAS.say(LOOK, 'я вчера в 3 часа ночи смотрел сериал, где 20 января всё сгорело');LIZA.say(LOOK, 'ахах');work();check('Шутка с датой не дала карточку', not told(VERA, 'Меняем|Подтвердите|Верно', n), bot_said(n))

def private():
    scene('Ч3. Личные вопросы')
    go(19, '12:00')
    for p in (VERA, STAS, LIZA, YURA, FEDYA):p.answer_all()
    T = 'Лукбук весна'
    for p, text, want in ((YURA, 'сбор во сколько завтра', r'12:00'), (LIZA, 'скинь адрес', r'Лесной'), (STAS, 'сколько у нас света едет', r'Forza|менеджер'), (YURA, 'что я просил по деньгам', r'12|менеджер'), (FEDYA, 'материал когда ждать', r'менеджер'), (LIZA, 'фен там есть?', r'менеджер'), (VERA, 'что у нас завтра', r'12:00')):
        n = len(LOG);p.bot(text, T if p.topic(T) else None);work();check(f'{p.role}: «{text}»', told(p, want, n), bot_said(n, p))
    for p, text in ((YURA, 'как светить чёрную ткань, чтобы была видна фактура?'), (STAS, 'как снимать блестящие украшения без бликов?')):
        n = len(LOG);p.bot(text, T if p.topic(T) else None);work();check(f'Ремесло: «{text}»', told(p, '📖|менеджер', n), bot_said(n, p))

def rest():
    scene('Ч4. Конференция и ток-шоу')
    go(19, '15:00');CONF.add_bot(VERA);VERA.press('Новый проект', 'Конференция')
    VERA.say(CONF, 'Господа, конференция 17-18 февраля, регистрация с 9:00, закрытие в 19:00 в оба дня');STAS.say(CONF, 'буду');MARK.say(CONF, 'буду');work()
    check('Конференция: два дня', {e['day'] for e in of(CONF, None)} == {'2027-02-17', '2027-02-18'}, brief(of(CONF, None)))
    n = len(LOG);STAS.say(CONF, 'SDI 50м не нашёл, возьму передатчик Hollyland вместо кабеля SDI, ок?');VERA.say(CONF, 'ок');work();check('Замена кабеля замечена', told(VERA, 'Hollyland', n), bot_said(n))
    SHOW.add_bot(VERA);VERA.press('Новый проект', 'Ток-шоу');VERA.say(SHOW, 'Пишем пилот в понедельник 25 января, мотор в 14:00, четыре часа на всё');MARK.say(SHOW, 'принял');STAS.say(SHOW, '+');work()
    check('Пилот 25.01 14:00', one(SHOW, '2027-01-25', '14:00'), brief(of(SHOW, None)));VERA.press('Подтвердить', '25 января')
    FEDYA.say(SHOW, 'пилот отдам через неделю после съёмки, 1 февраля');VERA.say(SHOW, 'идёт');work();check('Срок пилота 01.02', [e for e in of(SHOW, 'deadline') if e['day'] == '2027-02-01'], brief(of(SHOW, None)))
    n = len(LOG);VERA.say(SHOW, 'съёмку в понедельник не отменяем, несмотря на снег');work();check('«Не отменяем» не отменило', one(SHOW, '2027-01-25', '14:00') and not told(VERA, 'Отменяем', n), bot_said(n))
    VERA.say(SHOW, 'всё, понедельник отменяется, студию затопило');work();VERA.press('Отменить событие');check('Съёмка 25.01 отменена', not of(SHOW), brief(of(SHOW, None)))

def play():
    for part in (start, look, private, rest):
        try:part()
        except Exception:
            import traceback;NOTES.append(f'СБОЙ в {part.__name__}: ' + traceback.format_exc()[-1200:]);print(traceback.format_exc())
