"""The scenes for roleplay.py. All people, films and companies here are made up; the situations are the usual ones of a small studio."""
from roleplay import *  # noqa: F403
import roleplay as rp

OWNER = Person(1, 'Пётр', 'владелец')
ANYA = Person(2, 'Аня', 'менеджер', answers=[
    ('producer.1', 'ютуб канал заказчика, без ограничения по сроку'), ('host.3', 'это герой, не я. спрошу у него'), ('host', 'будет на площадке'), ('talent', 'подпишет на месте'), ('editor.1', 'спросите Катю'), ('producer.5', 'нет, институт не просил'), ('manager.5', 'да, рентал подтвердил'), ('client.', 'уточню у заказчика'), ('location', 'институт, аудитория 4 этаж'), ('пропуск', 'да, список подала'),
    ('разрешен', 'письмо от института есть'), ('допуск', 'список на охрану отправила вчера'), ('паркуют', 'во дворе 2 места'), ('парковк', 'во дворе 2 места')])
DENIS = Person(3, 'Денис', 'оператор', bio='DoP | Sony FX', answers=[
    ('dop.1', 'fx3 две штуки, на общий и крупный'), ('dop.2', '4к 25 кадров, 10 бит'), ('calc.bitrate', '280'), ('dop.3', 'скину в группу вечером'), ('dop.5', 'Руслан опишет'), ('dop.6', 'окна большие, надо закрывать. и потолок низкий'),
    ('camera.4', 'да, 780 гб, два ссд'), ('camera.1', 'камеры и стекла мои, свет в прокате'), ('camera.2', 'да все ок'), ('шумит', 'вентиляция гудит, попросим выключить'), ('sound.3', 'хлопком'), ('sound', 'петлички две, рекордер свой'), ('dop.8', 'какой грим, это интервью'), ('dit', 'да, Кате ок')])
RUSLAN = Person(4, 'Руслан', 'гафер', tag='гафер', answers=[
    ('gaffer.1', 'фрост и флаги добавить'), ('gaffer.2', '3 квт, розеток хватит'), ('gaffer.3', 'я один, 1.5 часа'), ('gaffer.4', 'грузовой лифт нужен'), ('gaffer.5', 'да подходит'), ('gaffer.6', 'прошли, мешает стекло, бликует'), ('gaffer.7', 'не ко мне')])
KATYA = Person(5, 'Катя', 'монтажёр', answers=[('editor.1', 'прокси нужны, у меня макбук'), ('editor', 'пришлите референсы')])
OLEG = Person(6, 'Олег', 'рентал', answers=[('', 'это не ко мне')])
SERGEY = Person(7, 'Сергей', 'клиент')
ILYA = Person(8, 'Илья', 'продюсер')
VOVA = Person(9, 'Вова', 'второй оператор')

FILM = Group(-1001000001, 'Фильм про мозг')
CAFE = Group(-1001000002, 'Рилсы кофейня', 'ОБЩЕЕ', 'СВЕТ', 'МОНТАЖ')
FULL = {'name': 'Денис Орлов', 'city': 'Москва', 'rate': '25000', 'languages': 'ru', 'email': 'denis@example.invalid', 'phone': '-', 'portfolio': 'https://example.invalid/denis', 'portfolio_role': 'оператор'}
PUSH = {'roles': ['Оператор'], 'skills': ['Интервью', 'Мультикамера'], 'tasks': ['Съёмка'], 'mobility': ['Готов к выездам'], 'equipment': ['Камера и звук'], 'rate_unit': ['За смену (12 ч)'], 'currency': ['RUB'], 'timezone': ['Europe/Moscow'], 'consent': ['Согласен']}

def invite(person, role):
    with auth.connect() as a:owner = auth.user(a.execute("SELECT * FROM account WHERE role='owner'").fetchone())
    person.bot('/start ' + auth.create_invite(owner, role)['code'])

def form(person):
    """The whole questionnaire as a person goes through it. Returns how many answers it took."""
    steps = 0
    while True:
        with core.connect() as c:st = c.execute('SELECT step FROM bot_state WHERE telegram_id=?', (person.tg,)).fetchone()
        if not st or steps > 60:return steps
        field = bot.FIELDS[st['step']][0]
        for label in PUSH.get(field, []):person.press(label);steps += 1
        if field in PUSH and field in bot.MULTI:person.press('Далее');steps += 1
        if field not in PUSH:
            if field == 'languages':person.press('Русский');person.press('Далее');steps += 2
            else:person.bot(FULL[field], wait=False);steps += 1

def coming():
    scene('1. Первый вход: каждый открывает бота')
    with core.connect() as c:telegram_link.schema(c);chats.schema(c);people.schema(c);c.execute('INSERT INTO telegram_account VALUES(?,?)', (auth.create_user('owner', 'test-password-long', 'owner'), 1))
    SERGEY.bot('/start');SERGEY.bot('Здравствуйте! Хочу ролик для своей кофейни, сколько это стоит?')
    for t in ('Москва', 'ну к середине февраля', 'тысяч 150'):SERGEY.bot(t)
    made = rows("SELECT payload FROM intake WHERE payload LIKE '%кофейни%'");check('Клиент оставил заявку без анкеты команды', made and '150' in made[0]['payload'], SERGEY.last()['text'][:300]);SERGEY.bot('Мой заказ')
    n = len(LOG);DENIS.bot('/start');DENIS.press('Я из команды');DENIS.bot('опр');DENIS.press('постановщик');DENIS.press('Москва');DENIS.bot('25к')
    check('Анкета оператора: шагов до конца', 'Готово' in DENIS.last()['text'], [e['text'] for e in LOG[n:] if e['who'] != 'бот']);DENIS.bot('Профиль')
    invite(ANYA, 'manager');invite(ILYA, 'manager')
    invite(DENIS, 'employee')
    ANYA.bot('менеджер');ANYA.press('Верно')
    ILYA.bot('продюссер');ILYA.press('Верно')
    invite(RUSLAN, 'employee');RUSLAN.bot('свет ставлю');RUSLAN.press('Верно')
    invite(KATYA, 'employee');KATYA.bot('мантажер, еще цвет делаю');KATYA.press('Верно')
    invite(OLEG, 'employee');OLEG.bot('рентал');OLEG.press('Верно')
    check('Роли после первого входа', True, [(Person.all[r['telegram_id']].name, r['status'], r['roles'], r['own']) for r in rows("SELECT * FROM person_role WHERE order_id=''")])

def gathering():
    scene('2. Менеджер собирает проект и группу')
    FILM.add_bot(ANYA);ANYA.press('Новый проект')
    for p, t in ((ANYA, 'Всем привет! Снимаем интервью с нейробиологом для фильма. Денис камера, Руслан свет, Катя монтаж, Олег техника'), (DENIS, 'Привет!'), (RUSLAN, 'всем привет'), (KATYA, 'Привет, жду материал)'), (OLEG, 'Добрый день')):p.say(FILM, t)
    work()
    scene('3. Договариваются о дате, потом всё меняется')
    ANYA.say(FILM, 'Институт подтвердил пятницу 22 января, пускают с 9 до 12, 4 этаж');DENIS.say(FILM, 'ок, я свободен');RUSLAN.say(FILM, 'норм');work()
    check('Съёмка 22.01 09:00–12:00 в календаре предварительно', [e for e in events() if (e['day'], e['start_time'], e['end_time'], e['status']) == ('2027-01-22', '09:00', '12:00', 'tentative')], brief(events()))
    ANYA.press('Подтвердить');ANYA.press('Москва')
    DENIS.say(FILM, 'Я подъеду к 8:30, мне на камеры час надо');work()
    check('Приезд оператора не двигает съёмку', all(e['start_time'] == '09:00' for e in events() if e['kind'] == 'shoot'), brief(events()))
    ANYA.voice(FILM, 'Ребят, смотрите, институт опять поменял, короче там охрана раньше десяти не пустит, поэтому начинаем в десять, а не в девять, и нам дали до часу');work();work()
    ANYA.press('Изменить')
    check('Перенос голосом: 10:00–13:00', [e for e in events() if (e['start_time'], e['end_time'], e['status']) == ('10:00', '13:00', 'confirmed')], brief(events()))
    ANYA.say(FILM, 'Созвон по вопросам к герою завтра в 19:00');KATYA.say(FILM, 'я буду');ILYA.say(FILM, '+');work();ANYA.press('Подтвердить')
    check('Созвон 12.01 в 19:00', [e for e in events() if (e['kind'], e['day'], e['start_time']) == ('call', '2027-01-12', '19:00')], brief(events()))
    scene('4. То, что решают голосом и теряют: деньги, площадка, карты')
    n = len(LOG)
    DENIS.voice(FILM, 'По деньгам давайте двадцать пять за смену и переработка три тысячи в час после десятого часа, нормально?');ANYA.say(FILM, 'Да, договорились, 25 и 3 в час');work();ANYA.press('Записать', 'деньгах')
    ANYA.say(FILM, 'Адрес: ул. Примерная, 12, вход со двора, охране сказать «съёмка фильма»');work()
    ANYA.press('Изменить')
    check('Ставка 25 000 и переработка записаны ботом', any('25' in e['text'] and e['who'] == 'бот' for e in LOG[n:]), [e['text'][:200] for e in LOG[n:] if e['who'] == 'бот'])
    check('Адрес записан к съёмке', [e for e in events() if 'римерн' in e['place']], brief(events()))

def by_voice(p, text, topic):
    f = f'v{TG.next()}';TG.files[f] = b'voice';TG.voices[f] = text;p.send({'id': p.tg, 'type': 'private'}, topic, {'voice': {'file_id': f, 'duration': 4, 'file_size': 10}}, p.topic(topic), show='🎤 ' + text);work(5)

def questions():
    scene('5а. Ответ голосом и ответ после новой карточки')
    q = DENIS.open();by_voice(DENIS, 'Две камеры, эф икс три, на общий и крупный', 'Фильм про мозг');now_ = DENIS.open();check('Оператор ответил на вопрос голосом', q and (not now_ or now_['id'] != q['id']), [(e['method'], e['text']) for e in LOG[-3:]])
    q = ANYA.open();check('У менеджера открыт вопрос', q, q and q['text'])
    ANYA.say(FILM, 'Просмотр материала с заказчиком в понедельник 25 января в 16:00, договорились');work();n = len(LOG);ANYA.bot('это герой, не я, спрошу у него', 'Фильм про мозг')
    check('Ответ менеджера на вопрос не потерян, когда рядом карточка', q and rows('SELECT status FROM shoot_ask WHERE id=?', q['id'])[0]['status'] in ('answered', 'later'), [e['text'][:200] for e in LOG[n:] if e['who'] == 'бот'])
    ANYA.press('Подтвердить', 'росмотр')
    scene('5. Вопросы каждому по его части, три дня подряд')
    for day in (12, 13, 14):
        go(day, '10:30')
        for p in (DENIS, RUSLAN, KATYA, OLEG, ANYA):p.answer_all()
    count = {p.name: len(rows('SELECT 1 FROM shoot_ask WHERE tg_id=?', p.tg)) for p in Person.all.values()};check('Сколько вопросов получил каждый', True, count)
    ANYA.bot('/answers', 'Фильм про мозг')

def equipment():
    scene('6. Рентал и гафер присылают списки')
    OLEG.say(FILM, 'Собрал на 22-е:\nAputure 600d — 2 шт\nAputure 300x — 1 шт\nАстра панель 1х1 — 2\nСтойка Avenger C-stand — 6 шт\nРама 2х2 с фростом — 1\nФлаги набор — 1 компл\nУдлинитель 20м — 4\nПетличка Sennheiser G4 — 2 шт\nИтого за смену 38 500 с учетом скидки');work()
    ANYA.press('✅', 'прислал(а) список')
    RUSLAN.say(FILM, 'добавьте еще 2 C-stand и вентилятор');work()
    csv = 'Наименование;Кол-во;Цена;Сумма\nТеленок FX9 body;1;9000;9000\nОбъектив Sony 24-70 GM;2;2500;5000\nМонитор SmallHD 7;1;1500;1500\nИтого;;;15500\n'
    OLEG.file(FILM, 'счет_камера.csv', csv.encode(), 'FX3 вторая занята, вместо нее FX9, норм?');DENIS.say(FILM, 'да, пойдет');work();ANYA.press('Записать', 'Замена');ANYA.press('Дополнить', 'счет_камера');ANYA.press('Записать', 'Добавить в список')
    check('Замена камеры FX3 на FX9 замечена', any('FX9' in e['text'] and 'замен' in e['text'].lower() for e in LOG if e['who'] == 'бот'))
    OLEG.say(FILM, 'Скиньте реквизиты для счета и до скольки возврат?');work()

def freely():
    scene('7. Люди спрашивают бота своими словами, как человека')
    go(20, '15:00')
    for p in (DENIS, RUSLAN, KATYA, OLEG, ANYA):p.answer_all()
    for p, texts in ((DENIS, ['Во сколько завтра приезжать?', 'Какой адрес?', 'Кто на звуке?']), (RUSLAN, ['что по технике, все заказали?', 'Есть грузовой лифт?']), (KATYA, ['Когда будет материал?', 'Где исходники?']), (OLEG, ['когда забирают технику?', 'Кому выставить счет?']), (ANYA, ['Кто ещё не ответил?', 'Напомни Руслану про свет', 'Сколько стоит вся техника?', 'Перенеси созвон на 18:00'])):
        for t in texts:
            n = len(LOG);p.bot(t, 'Фильм про мозг' if p.topic('Фильм про мозг') else None);check(f'{p.role} спросил: {t}', any(e['who'] == 'бот' and e['chat'] == p.tg and e['method'] == 'sendMessage' and not any(x in e['text'] for x in ('вопросов к вам нет', 'Не понял', 'Выберите ваши', 'нажмите «Анкета»')) and re.search({'что по технике, все заказали?': 'Aputure', 'когда забирают технику?': r'менеджер|\d:\d\d', 'Какой адрес?': r'\d'}.get(t, ''), e['text']) for e in LOG[n:]), [e['method'] + ': ' + e['text'][:220] for e in LOG[n:] if e['who'] == 'бот'])
    for text in ('Съёмки', 'Предложения', 'Занятость'):DENIS.bot(text)
    DENIS.bot('Съёмки', 'Фильм про мозг');DENIS.say(FILM, '/events');RUSLAN.say(FILM, '/roles');work()

def forgotten_form():
    scene('7а. Начал анкету и бросил')
    RUSLAN.bot('/form');RUSLAN.bot('Руслан');RUSLAN.bot('Москва');go(20, '18:00');RUSLAN.bot('Съёмки');check('Меню работает при брошенной анкете', 'Выберите ваши' not in RUSLAN.last()['text'], RUSLAN.last()['text'][:200]);RUSLAN.bot('/cancel')
    scene('7б. Правка карточки своими словами')
    ANYA.say(FILM, 'Денис, Руслан, осмотр площадки завтра в 15, встречаемся у входа');DENIS.say(FILM, 'ок');work();ANYA.bot('нет, в 16', 'Фильм про мозг')
    check('Осмотр исправлен на 16:00', [e for e in events() if (e['day'], e['start_time']) == ('2027-01-21', '16:00')], brief(events()));ANYA.bot('да, верно', 'Фильм про мозг')
    check('«Да, верно» подтверждает карточку', [e for e in events() if (e['day'], e['start_time'], e['status']) == ('2027-01-21', '16:00', 'confirmed')], brief(events()))

def shoot_day():
    scene('8. Накануне и день съёмки')
    go(21, '11:00')
    if DENIS.open() and 'фото' in DENIS.open()['text'].lower():DENIS.photo('меню камеры', 'Фильм про мозг');check('Фото в ответ на просьбу бота принято', 'только от оператора' not in DENIS.last()['text'], DENIS.last()['text'])
    for p in (DENIS, RUSLAN, KATYA, OLEG, ANYA):p.answer_all()
    go(22, '09:40');DENIS.photo('кадр готов, посмотрите', 'Фильм про мозг');DENIS.say(FILM, '', photo=[{'file_id': 'p2', 'width': 1280}], caption='кадр ок?');work();ANYA.say(FILM, 'да, пишем');work()
    ANYA.say(FILM, 'Гость опаздывает минут на 40, стоит в пробке');work()
    DENIS.bot('/flow', 'Фильм про мозг');ANYA.bot('/flow', 'Фильм про мозг');ANYA.press('непредвиденное');ANYA.bot('гость опаздывает на 40 минут, институт нас держит только до часу', 'Фильм про мозг');ANYA.press('Согласен')
    DENIS.press('непредвиденное');DENIS.bot('карта вылетела, не читается, половина интервью на ней', 'Фильм про мозг')
    for p in (ANYA, RUSLAN, DENIS):p.press('Согласен', 'карт') if p.last('карт') and (p.last('карт')['keys'] or {}).get('inline_keyboard') else None
    go(22, '14:00');DENIS.say(FILM, 'Снято! 412 гигов, залил на два диска. Карту можно форматнуть?');ANYA.say(FILM, 'да, стирай');n = len(LOG);work()
    check('Разрешение стереть карту записано', any(e['who'] == 'бот' for e in LOG[n:]), [e['text'][:200] for e in LOG[n:] if e['who'] == 'бот'])

def cutting():
    scene('9. Монтаж и сдача')
    go(23, '12:00')
    for p in (DENIS, RUSLAN, KATYA, OLEG, ANYA):p.answer_all()
    KATYA.say(FILM, 'Черновую сборку отдам в среду к вечеру');ANYA.say(FILM, 'супер, жду');work();ANYA.press('Подтвердить')
    check('Дедлайн черновой сборки 27.01', [e for e in events() if (e['kind'], e['day']) == ('deadline', '2027-01-27')], brief(events()))
    KATYA.bot('/flow', 'Фильм про мозг')
    KATYA.say(FILM, 'Вот сборка https://disk.example.invalid/v1');ANYA.say(FILM, 'На 02:15 длинная пауза, на 05:40 перебивку вставь, титр с опечаткой');work()
    go(27, '18:30');ANYA.bot('Катя прислала монтаж?', 'Фильм про мозг')

def two_projects():
    scene('10. Второй проект параллельно, группа с темами, шумный чат')
    go(27, '19:00');CAFE.add_bot(ANYA);ANYA.press('Новый проект', 'Рилсы кофейня')
    ANYA.say(CAFE, 'Коллеги, рилсы для кофейни, 6 штук вертикальных', 'ОБЩЕЕ');DENIS.say(CAFE, 'о, кофе бесплатный?)', 'ОБЩЕЕ');RUSLAN.say(CAFE, 'мне двойной', 'СВЕТ');work()
    ANYA.say(CAFE, 'Может в понедельник?', 'ОБЩЕЕ');DENIS.say(CAFE, 'в пн не могу, у меня смена', 'ОБЩЕЕ');ANYA.say(CAFE, 'а вторник 2-е?', 'ОБЩЕЕ');DENIS.say(CAFE, 'вторник ок, но только после обеда', 'ОБЩЕЕ');RUSLAN.say(CAFE, 'мне все равно', 'ОБЩЕЕ');ANYA.say(CAFE, 'тогда вторник с 14 до 20, кофейня на Лесной', 'ОБЩЕЕ');work()
    check('Съёмка кофейни 02.02 14:00–20:00, одна', len([e for e in events() if e['project'] == 'Рилсы кофейня']) == 1 and [e for e in events() if (e['day'], e['start_time'], e['end_time']) == ('2027-02-02', '14:00', '20:00')], brief(events()))
    ANYA.press('Подтвердить', 'кофейня')
    CLOCK.move_to('2027-01-28 08:00:00');work()
    for p in (DENIS, RUSLAN, KATYA, ANYA):p.answer_all()
    DENIS.bot('я на рилсы возьму еще стедикам');DENIS.bot('/role', 'Рилсы кофейня');DENIS.bot('стедикам', 'Рилсы кофейня');DENIS.press('Верно')
    ANYA.say(CAFE, 'Съёмка отменяется, клиент передумал', 'ОБЩЕЕ');work();ANYA.press('Отменить событие')
    check('Отмена съёмки кофейни', not [e for e in events() if e['project'] == 'Рилсы кофейня'], brief(events()))

def client_side():
    scene('11. Клиент: заявка с сайта, менеджер берёт её в боте')
    with core.connect() as c:ident = intake_delivery.save(c, {'kind': 'client', 'source': 'shooting-landing', 'service': 'reels', 'locale': 'ru', 'idea': 'Шесть вертикальных роликов для кофейни, бюджет до 150 тысяч, нужно к 14 февраля', 'contact': '@sim_client', 'city': 'Москва', 'request_id': 'roleplay-request-0001'})
    for p in (OWNER, ANYA, ILYA):LOG.append({'at': now(), 'chat': p.tg, 'who': 'бот', 'method': 'sendMessage', 'text': 'RENN Prod · Новая заявка ' + ident + '\nОткройте CRM для просмотра.'})
    ANYA.bot('Заявки');ANYA.press('В работу');ANYA.bot('Заявки');ILYA.bot('Заявки')
    scene('12. Предложение работы оператору')
    with auth.connect() as a:owner = auth.user(a.execute("SELECT * FROM account WHERE role='owner'").fetchone())
    with core.connect() as c:
        c.execute('UPDATE specialist SET verified=1 WHERE telegram_id=3')
        o = projects.create(c, owner, dict(title='Рилсы для кофейни', kind='shoot', city='Москва', start='2027-02-05T14:00', end='2027-02-05T20:00', timezone='Europe/Moscow', brief='Шесть вертикальных роликов'))['order_id']
        c.commit();projects.add_role(c, owner, o, 'camera', 30000)
    core.route(o);work();DENIS.bot('Предложения');DENIS.press('Взять')
    ILYA.bot('/requests')
    invite(VOVA, 'employee');VOVA.bot('второй оператор');VOVA.press('Верно')  # came by the link, never filled the long form
    with core.connect() as c:c.execute('UPDATE specialist SET verified=1 WHERE telegram_id=9');o = projects.create(c, owner, dict(title='Съёмка 2', kind='shoot', city='Москва', start='2027-02-06T14:00', end='2027-02-06T20:00', timezone='Europe/Moscow'))['order_id'];c.commit();projects.add_role(c, owner, o, 'camera', 30000)
    try:core.route(o);check('Подбор работает, когда в базе есть люди без полной анкеты', True)
    except Exception as e:check('Подбор работает, когда в базе есть люди без полной анкеты', False, repr(e))

ROLE_WORDS = {'рентал': 'rental', 'сдаю технику в аренду': 'rental', 'опер': 'camera', 'оператр': 'camera', 'звукарь': 'sound', 'водила': 'driver', 'снимаю и сам монтирую': 'camera editor', 'фокус пуллер': 'ac1', 'стедикам': 'camera grip', 'помощник гафера': 'lighting', 'продюссер': 'producer', 'мантажер': 'editor', 'делаю рилсы': 'camera editor', 'заказчик, кофейня': 'client', 'грим и волосы': 'makeup', 'ассистент режиссера': 'ad1', 'флорист': 'props art', 'веду соцсети': 'publisher', 'никто, просто посмотреть': None, 'бухгалтер': None}
def role_words():
    scene('13. Роль своими словами')
    for text, want in ROLE_WORDS.items():
        try:got = knowledge.roles_typed(text) or people.understand(text)
        except ai.BadAnswer:got = ['ответ не разобран']
        check(f'роль «{text}»', (not got) if want is None else set(got) & set(want.split()) and not set(got) - set(want.split()), f"{got}, " + ('словарь' if knowledge.roles_typed(text) else 'модель'))

def play():
    for part in (coming, gathering, questions, equipment, freely, forgotten_form, shoot_day, cutting, two_projects, client_side, role_words):
        try:part()
        except Exception:
            import traceback;NOTES.append(f'СБОЙ в {part.__name__}: ' + traceback.format_exc()[-1200:]);print(traceback.format_exc())
