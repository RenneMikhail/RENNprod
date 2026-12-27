"""The third set: written before the last run and played once, so nothing in the bot was fitted to it. A commercial, a documentary trip and a course. All names are made up."""
from roleplay import *  # noqa: F403

CHIEF = Person(41, 'Борис', 'владелец')
OLYA = Person(42, 'Оля', 'менеджер', answers=[('', 'уточню и отпишусь')])
ARTEM = Person(43, 'Артём', 'оператор', answers=[('dop.1', 'одна alexa mini'), ('dop.2', '4k 25p arriraw'), ('', 'норм')])
KOSTYA = Person(44, 'Костя', 'звук', answers=[('', 'всё с собой')])
RITA = Person(45, 'Рита', 'художник по костюмам', answers=[('', 'примерка была')])
SENYA = Person(46, 'Сеня', 'водитель', answers=[('', 'да')])
DASHA = Person(47, 'Даша', 'монтажёр', answers=[('', 'потом скажу')])

AD = Group(-1003000001, 'Реклама сока')
DOC = Group(-1003000002, 'Док про реставраторов')
COURSE = Group(-1003000003, 'Курс по керамике')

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
    scene('П1. Знакомство')
    with core.connect() as c:telegram_link.schema(c);chats.schema(c);people.schema(c);c.execute('INSERT INTO telegram_account VALUES(?,?)', (auth.create_user('owner', 'test-password-long', 'owner'), 41))
    for p, role, words, want in ((OLYA, 'manager', 'продакшн менеджер', 'manager producer line_producer'), (ARTEM, 'employee', 'оператор-постановщик', 'dop'), (KOSTYA, 'employee', 'саунд', 'sound'), (RITA, 'employee', 'костюмы', 'costume'), (SENYA, 'employee', 'за рулем', 'driver'), (DASHA, 'employee', 'монтаж и графика', 'editor')):
        invite(p, role);p.bot(words);ok = p.press('Верно')
        with core.connect() as c:got = people.roles(c, p.tg, '')
        check(f'Роль: «{words}»', ok and set(got) & set(want.split()), got)

def ad():
    scene('П2. Реклама: дата обсуждается, время голосом, адрес позже')
    AD.add_bot(OLYA);OLYA.press('Новый проект')
    for p, t in ((OLYA, 'Всем привет, это чат по соку'), (ARTEM, 'привет'), (KOSTYA, 'привет'), (RITA, 'привет!'), (SENYA, 'здравствуйте'), (DASHA, 'привет')):p.say(AD, t)
    work()
    OLYA.say(AD, 'Клиент выбрал четверг, 28-е. Заезд с восьми, смена 12 часов');ARTEM.say(AD, 'записал');KOSTYA.say(AD, 'ок');work()
    es = of(AD);check('Реклама 28.01, начало 08:00', len(es) == 1 and (es[0]['day'], es[0]['start_time']) == ('2027-01-28', '08:00'), brief(events()));check('«Смена 12 часов» дала конец 20:00', es and es[0]['end_time'] == '20:00', brief(events()))
    OLYA.press('Подтвердить');OLYA.press('Москва')
    OLYA.say(AD, 'павильон 3 на Заводской 21, пропуск на машину скину');work();OLYA.press('Изменить');check('Адрес павильона', any('аводск' in e['place'] for e in of(AD)), brief(events()))
    RITA.say(AD, 'примерка у меня в мастерской во вторник в 13:00, актриса придёт');OLYA.say(AD, 'отлично');work();OLYA.press('Подтвердить', 'рим');check('Примерка 12.01 или 19.01 в 13:00 отдельно', len([e for e in of(AD, None) if e['kind'] != 'shoot' and e['start_time'] == '13:00']) == 1 and len(of(AD)) == 1, brief(events()))
    n = len(LOG);KOSTYA.voice(AD, 'Оль, я могу только до шести, потом у меня концерт, найдёте замену на вечер?');work();check('«Я могу до шести» не сократило смену', not any(e['end_time'] == '18:00' for e in of(AD)) and not told(OLYA, 'Станет', n), brief(events()))
    n = len(LOG);SENYA.say(AD, 'за две ходки возьму 9 тысяч');OLYA.say(AD, 'хорошо');work();check('9 тысяч водителю на карточке', told(OLYA, r'деньгах.*\b9\b', n), bot_said(n))
    n = len(LOG);ARTEM.say(AD, 'поменяйте пожалуйста Cooke S4 на Zeiss Supreme');OLYA.say(AD, 'сделаем, да');work();check('Замена оптики замечена', told(OLYA, 'Zeiss', n), bot_said(n))
    n = len(LOG);OLYA.say(AD, 'Ребят, четверг отпал, двигаем на пятницу 29-е, время то же');ARTEM.say(AD, 'ок');work();OLYA.press('Изменить');check('Перенос на 29.01, время прежнее', one(AD, '2027-01-29', '08:00'), brief(events()))

def private():
    scene('П3. Личные вопросы')
    go(26, '12:00')
    for p in (OLYA, ARTEM, KOSTYA, RITA, SENYA, DASHA):p.answer_all()
    T = 'Реклама сока'
    for p, text, want in ((SENYA, 'куда подъезжать и ко скольки', r'аводск|08:00'), (RITA, 'в какой день снимаем-то в итоге', r'29'), (KOSTYA, 'кто оператор?', r'Артём'), (ARTEM, 'обед будет?', r'менеджер'), (DASHA, 'когда сдавать монтаж', r'менеджер|срок')):
        n = len(LOG);p.bot(text, T if p.topic(T) else None);work();check(f'{p.role}: «{text}»', told(p, want, n), bot_said(n, p))
    for p, text in ((ARTEM, 'как снимать напиток, чтобы стекло красиво светилось?'), (KOSTYA, 'что делать, если рядом гудит холодильник?'), (DASHA, 'с какого плана лучше начинать ролик?')):
        n = len(LOG);p.bot(text, T if p.topic(T) else None);work();check(f'Ремесло: «{text}»', told(p, '📖|менеджер', n), bot_said(n, p))

def rest():
    scene('П4. Документальный выезд и курс')
    go(26, '15:00');DOC.add_bot(OLYA);OLYA.press('Новый проект', 'Док')
    OLYA.say(DOC, 'мастер ждёт нас 3 и 4 февраля, с 10 до 18 оба дня');ARTEM.say(DOC, 'еду');KOSTYA.say(DOC, 'я тоже');work()
    check('Два съёмочных дня: 03.02 и 04.02', {e['day'] for e in of(DOC)} == {'2027-02-03', '2027-02-04'}, brief(of(DOC, None)))
    COURSE.add_bot(OLYA);OLYA.press('Новый проект', 'Курс');OLYA.say(COURSE, 'думаю над датами, может 8 февраля, может 9');ARTEM.say(COURSE, 'мне любой');work();check('«Может 8, может 9» не стало событием', not of(COURSE, None), brief(of(COURSE, None)))
    OLYA.say(COURSE, 'решили: девятого в полдень');ARTEM.say(COURSE, 'ок');work();check('Курс 09.02 12:00', one(COURSE, '2027-02-09', '12:00'), brief(of(COURSE, None)));OLYA.press('Подтвердить', 'урс')
    DASHA.say(COURSE, 'первый урок смонтирую к 15 февраля');OLYA.say(COURSE, 'супер');work();check('Срок урока 15.02', [e for e in of(COURSE, 'deadline') if e['day'] == '2027-02-15'], brief(of(COURSE, None)))
    OLYA.say(COURSE, 'мастер заболела, девятого не снимаем, новая дата позже');work();OLYA.press('Отменить');check('Съёмка курса снята с 09.02', not [e for e in of(COURSE) if e['day'] == '2027-02-09'], brief(of(COURSE, None)))

def play():
    for part in (start, ad, private, rest):
        try:part()
        except Exception:
            import traceback;NOTES.append(f'СБОЙ в {part.__name__}: ' + traceback.format_exc()[-1200:]);print(traceback.format_exc())
