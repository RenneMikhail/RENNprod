"""Other shoots and other people than in roleplay_scenes.py, written after the bot was corrected on those: a podcast, a wedding, a music video.
They show whether the bot understands people or has only learned the first scenes. All names are made up."""
from roleplay import *  # noqa: F403

BOSS = Person(21, 'Павел', 'владелец')
LENA = Person(22, 'Лена', 'менеджер', answers=[('host.2', 'приедет сам'), ('host', 'да'), ('talent', 'всё подписали'), ('', 'узнаю на площадке')])
TIM = Person(23, 'Тимур', 'оператор', answers=[('dop.1', 'три бмпсс 6к'), ('dop.2', '4k 25p braw 5:1'), ('calc.bitrate', '135'), ('dop.3', 'у проката спросите'), ('', 'сделаем')])
SVETA = Person(24, 'Света', 'звукорежиссёр', answers=[('sound.1', 'четыре, по одному на человека'), ('sound.3', 'таймкод'), ('', 'ок')])
GLEB = Person(25, 'Глеб', 'гафер', answers=[('', 'всё нормально')])
NINA = Person(26, 'Нина', 'гримёр', answers=[('', 'минут 40 на человека')])
MAX = Person(27, 'Максим', 'монтажёр', answers=[('editor.1', 'потянет'), ('', 'пока нет')])
IGOR = Person(28, 'Игорь', 'техника', answers=[('', 'да')])
ZHENYA = Person(29, 'Женя', 'режиссёр', answers=[('', 'думаю')])

POD = Group(-1002000001, 'Подкаст про деньги')
WED = Group(-1002000002, 'Свадьба Ивановых')
CLIP = Group(-1002000003, 'Клип группы «Берег»')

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
    scene('Н1. Новые люди называют себя по-своему')
    with core.connect() as c:telegram_link.schema(c);chats.schema(c);people.schema(c);c.execute('INSERT INTO telegram_account VALUES(?,?)', (auth.create_user('owner', 'test-password-long', 'owner'), 21))
    for p, role, words, want in ((LENA, 'manager', 'веду проекты', 'manager'), (TIM, 'employee', 'камера', 'dop camera'), (SVETA, 'employee', 'звуковик', 'sound'), (GLEB, 'employee', 'осветитель, старший', 'gaffer lighting'), (NINA, 'employee', 'визажист', 'makeup'), (MAX, 'employee', 'режу видосы', 'editor'), (IGOR, 'employee', 'прокат техники', 'rental'), (ZHENYA, 'employee', 'реж', 'director')):
        invite(p, role);p.bot(words);ok = p.press('Верно') or p.press(p.role)
        with core.connect() as c:got = people.roles(c, p.tg, '')
        check(f'Роль: «{words}»', ok and set(got) & set(want.split()), got)

def podcast():
    scene('Н2. Подкаст: дата словами, без «съёмка» и «подтверждаю»')
    POD.add_bot(LENA);LENA.press('Новый проект')
    for p, t in ((LENA, 'Собрала всех сюда по подкасту'), (TIM, 'на связи'), (SVETA, 'здрасьте'), (GLEB, 'тут'), (NINA, 'привет всем'), (MAX, 'о/'), (IGOR, 'добрый')):p.say(POD, t)
    work()
    LENA.say(POD, 'гости смогут только двадцать первого, пишем два выпуска подряд, студия свободна с одиннадцати до пяти');SVETA.say(POD, 'мне подходит');TIM.say(POD, 'берём');work()
    check('Подкаст 21.01 11:00–17:00', one(POD, '2027-01-21', '11:00', '17:00'), brief(events()))
    LENA.press('Подтвердить');LENA.press('Москва')
    n = len(LOG);TIM.say(POD, 'я по камерам: 15 минут на каждую, приеду в полдесятого');GLEB.say(POD, 'а я к 10');work()
    check('Приезды не двигают запись', one(POD, '2027-01-21', '11:00', '17:00'), brief(events()))
    LENA.say(POD, 'Студия «Точка», Садовая 5, второй подъезд');work();LENA.press('Изменить')
    check('Адрес студии у съёмки', any('адовая' in e['place'] for e in of(POD)), brief(events()))
    LENA.voice(POD, 'Так, коллеги, один гость слетел, поэтому пишем только один выпуск, начинаем так же в одиннадцать, но заканчиваем в два');work();work();LENA.press('Изменить')
    check('Голосом сокращена запись до 14:00', one(POD, '2027-01-21', '11:00', '14:00'), brief(events()))
    n = len(LOG);SVETA.say(POD, 'как обычно беру 18 за смену?');LENA.say(POD, 'ага, как обычно');work();check('Ставка звука 18 записана на карточке', told(LENA, r'\b18\b', n), bot_said(n));LENA.press('Записать', 'деньгах')
    n = len(LOG);IGOR.say(POD, 'третьей BMPCC нет, могу дать Pyxis вместо неё');TIM.say(POD, 'годится');work();check('Замена камеры на Pyxis замечена', told(LENA, 'Замена.*Pyxis', n), bot_said(n));LENA.press('Записать', 'Замена')
    n = len(LOG)
    for p, t in ((TIM, 'мой ребёнок родился 3 января в 7 утра, 3800!'), (NINA, 'поздравляю!!'), (GLEB, 'в 7 утра я только ложусь'), (MAX, 'кто-нибудь смотрел вчера матч в 20:00?')):p.say(POD, t)
    work();check('Болтовня с датами не стала событием', len(of(POD, None)) == 1, bot_said(n))

def private():
    scene('Н3. Вопросы своими словами и вопросы по ремеслу')
    go(18, '11:00')
    for p in (TIM, SVETA, GLEB, NINA, MAX, IGOR, LENA):p.answer_all()
    check('Сколько вопросов получил каждый', True, {p.name: len(rows('SELECT 1 FROM shoot_ask WHERE tg_id=?', p.tg)) for p in (LENA, TIM, SVETA, GLEB, NINA, MAX, IGOR)})
    T = 'Подкаст про деньги'
    for p, text, want in ((NINA, 'мне к скольки быть?', r'11:00'), (GLEB, 'куда едем', r'адовая'), (SVETA, 'до скольки пишем?', r'14:00'), (TIM, 'кто звук пишет?', r'Света'), (MAX, 'а когда мне скинут исходники', r'менеджер|скин|матери'), (SVETA, 'сколько мне заплатят?', r'18|менеджер'), (NINA, 'парковка есть?', r'менеджер'), (IGOR, 'какая камера вместо третьей?', r'Pyxis|менеджер'), (LENA, 'кто молчит?', r'ответили|•')):
        n = len(LOG);p.bot(text, T if p.topic(T) else None);work();check(f'{p.role}: «{text}»', told(p, want, n), bot_said(n, p))
    for p, text in ((GLEB, 'как поставить свет на двух человек, чтобы не было теней на фоне?'), (SVETA, 'как правильно крепить петличку, чтобы не шуршала одежда?'), (MAX, 'как лучше резать диалог, чтобы стык был незаметный?'), (TIM, 'посоветуй, как снять перебивки на интервью'), (NINA, 'как убрать блеск с лица у гостя?')):
        n = len(LOG);p.bot(text, T if p.topic(T) else None);work();check(f'Ремесло: «{text}»: ответ из базы с источником или менеджеру', told(p, 'позади героев|менеджер' if 'двух человек' in text else '📖|менеджер', n), bot_said(n, p))
    n = len(LOG);last_voice(NINA, 'Слушай, а адрес какой, я забыла', T if NINA.topic(T) else 'Анкета');check('Вопрос голосом в личке', told(NINA, 'адовая', n), bot_said(n, NINA))
    n = len(LOG);TIM.bot('я заболел, не смогу 21-го', T if TIM.topic(T) else None);work();check('«Я заболел» дошло до менеджера', told(LENA, 'забол', n), bot_said(n))

def wedding():
    scene('Н4. Свадьба: дата приходит от клиента, потом меняется в тот же день')
    go(18, '16:00');WED.add_bot(LENA);LENA.press('Новый проект', 'Свадьба')
    TIM.say(WED, 'привет');MAX.say(WED, 'привет');LENA.say(WED, 'Ребята, свадьба 30 января, сборы невесты в 9 утра, ЗАГС в 12:30, банкет до 23. Берём?');TIM.say(WED, 'беру');MAX.say(WED, '+');work()
    check('Свадьба 30.01 с 09:00 до 23:00, одно событие', one(WED, '2027-01-30', '09:00', '23:00'), brief(of(WED, None)));LENA.press('Подтвердить', 'вадьб')
    LENA.say(WED, 'Невеста перенесла сборы на 8:00, остальное так же');work();work();LENA.press('Изменить')
    check('Сборы на 08:00 сдвинули начало', one(WED, '2027-01-30', '08:00', '23:00'), brief(of(WED, None)))
    MAX.say(WED, 'Тизер сделаю за неделю, до 6 февраля, полный фильм к 1 марта');LENA.say(WED, 'отлично, так и пишу паре');work();LENA.press('Подтвердить', 'февраля');LENA.press('Подтвердить', 'марта')
    days = {e['day'] for e in of(WED, 'deadline')};check('Два срока монтажа: 06.02 и 01.03', days == {'2027-02-06', '2027-03-01'}, brief(of(WED, None)))
    n = len(LOG);go(19, '11:00')
    for p in (TIM, MAX, LENA):p.answer_all()
    asked = [r['question'] for r in rows("SELECT a.question FROM shoot_ask a JOIN orders o ON o.id=a.order_id WHERE o.title=?", WED.title)];check('На свадьбе не спрашивают про генератор, пробы и страховку', not set(asked) & {'dop.8', 'gaffer.7', 'producer.5', 'sound.11'}, asked)

def clip():
    scene('Н5. Клип: спор о дате, отказ, большой список, правки')
    go(19, '15:00');CLIP.add_bot(LENA);LENA.press('Новый проект', 'Клип')
    ZHENYA.say(CLIP, 'хочу снимать на рассвете');GLEB.say(CLIP, 'только не в минус двадцать)');ZHENYA.say(CLIP, 'давайте 10 февраля?');TIM.say(CLIP, 'десятого не могу, я на свадьбе');work()
    check('Отклонённая дата не стала событием', not of(CLIP, None), brief(of(CLIP, None)))
    ZHENYA.say(CLIP, 'тогда двенадцатого, сбор в 5:30, мотор в 7, закончим к 15');TIM.say(CLIP, 'ок');GLEB.say(CLIP, 'ладно, уговорили');LENA.say(CLIP, 'принято');work()
    es = of(CLIP);check('Клип 12.02, конец 15:00, одно событие', len(es) == 1 and es[0]['day'] == '2027-02-12' and es[0]['end_time'] == '15:00' and es[0]['start_time'] in ('05:30', '07:00'), brief(of(CLIP, None)));LENA.press('Подтвердить', 'лип')
    n = len(LOG);IGOR.say(CLIP, 'По свету могу:\n- ARRI M18 2шт\n- Aputure 1200d x1\n- butterfly 12x12\n- генератор 6 кВт\n- C-stand 10\n- мешки с песком 15');work();LENA.press('✅', 'список')
    check('Список света разобран', told(LENA, r'Свет: 5.*Генераторы: 1', n), bot_said(n, LENA));check('Гаферу ушёл свой файл', any(e['chat'] == GLEB.tg and 'Свет для гафера' in e['text'] for e in LOG[n:]), bot_said(n, GLEB))
    n = len(LOG);GLEB.say(CLIP, 'докиньте ещё дым-машину и две рации');work();check('«Докиньте» замечено', told(LENA, 'дым', n), bot_said(n));LENA.press('Записать', 'Добавить')
    n = len(LOG);TIM.say(CLIP, 'переработка после 10 часов по 2500 в час, согласны?');LENA.say(CLIP, 'нет, давай 2000');TIM.say(CLIP, 'ок, 2000');work();check('Записана итоговая сумма 2000, не 2500', told(LENA, r'деньгах[^§]*2000', n), bot_said(n, LENA))
    CLOCK.move_to('2027-02-12 14:00:00');TIM.say(CLIP, 'карту А можно чистить?');MAX.say(CLIP, 'у меня не открывается второй файл, подождите');work();n = len(LOG);LENA.say(CLIP, 'тогда не стираем');work();check('«Не стираем» не стало разрешением', not told(TIM, 'можно стирать', n), bot_said(n))
    CLOCK.move_to('2027-02-20 10:00:00');MAX.say(CLIP, 'черновой монтаж: https://disk.example.invalid/clip_v1');n = len(LOG);work();check('Версия монтажа ушла режиссёру и менеджеру', told(LENA, 'версия 1', 0) and told(ZHENYA, 'версия 1', 0), bot_said(n))
    LENA.press('Есть правки', 'версия 1');n = len(LOG);LENA.bot('0:14 рано уходит план, 1:02 цвет провалился, логотип в конце крупнее', 'Клип группы «Берег»');work();check('Правки дошли до монтажёра списком', told(MAX, '0:14', n), bot_said(n))
    ZHENYA.say(CLIP, 'Всё, премьера 1 марта в 12:00, выкладываем');LENA.say(CLIP, 'да, ждём');work();LENA.press('Подтвердить', 'марта');check('Премьера 01.03 в календаре', [e for e in of(CLIP, None) if e['day'] == '2027-03-01'], brief(of(CLIP, None)))

def play():
    for part in (start, podcast, private, wedding, clip):
        try:part()
        except Exception:
            import traceback;NOTES.append(f'СБОЙ в {part.__name__}: ' + traceback.format_exc()[-1200:]);print(traceback.format_exc())
