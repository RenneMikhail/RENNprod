"""The first screen, the menu of each person and the short questionnaire.
A stranger chooses once: order a shoot, or work with the studio. After that everybody sees only their own buttons, four at most; the rest is under «Ещё»."""
import json, re
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import answers, asks, chats, core, knowledge, people

MENUS = {'boss': (('Мои съёмки', 'Ждут решения'), ('Заявки', 'Ещё')), 'crew': (('Мои съёмки', 'Техника'), ('Когда я занят', 'Ещё')), 'editor': (('Мои съёмки', 'Сроки'), ('Когда я занят', 'Ещё')),
         'rental': (('Списки техники', 'Мои съёмки'), ('Выдача и возврат', 'Ещё')), 'client': (('Мой заказ', 'Написать менеджеру'),), 'guest': (('Заказать съёмку', 'Я из команды'),)}
COMMANDS = {'Мои съёмки': 'shoots', 'Съёмки': 'shoots', '/shoots': 'shoots', 'Ждут решения': 'decide', '/decide': 'decide', 'Ещё': 'more', 'Техника': 'gear', 'Списки техники': 'gear', 'Выдача и возврат': 'return', 'Сроки': 'deadlines',
            'Когда я занят': 'busy', 'Занятость': 'busy', 'Мой заказ': 'order', 'Написать менеджеру': 'write', 'Заказать съёмку': 'client', 'Я из команды': 'crew', 'Анкета': 'me', 'Профиль': 'me', 'Обо мне': 'me'}
HINTS = {'boss': 'Спросите: кто не ответил, что с техникой', 'crew': 'Спросите: когда, где, кто, какая техника', 'editor': 'Спросите: где материал, когда сдавать', 'rental': 'Спросите: когда съёмка, где выдача', 'client': 'Напишите менеджеру', 'guest': 'Напишите, что хотите снять'}
CLIENT_WORDS = re.compile(r'\b(?:хочу|хотим|нужн[оаы]?|нужен|закаж\w*|заказать|интересует|снимите|можете снять)\b.*\b(?:ролик\w*|рилс\w*|видео\w*|съ[её]мк\w*|фильм\w*|клип\w*|реклам\w*|подкаст\w*|монтаж\w*|снять)|сколько\b.*\b(?:сто[ия]т|будет стоить)|\bя (?:клиент|заказчик)\b|хочу снять', re.I)
STEPS = {'client': ('idea', 'where', 'when', 'budget'), 'crew': ('role', 'city', 'rate')}
CITIES = ('Москва', 'Санкт-Петербург', 'Барселона')


def schema(c):
    c.execute("CREATE TABLE IF NOT EXISTS visitor(tg_id INTEGER PRIMARY KEY,kind TEXT NOT NULL,step TEXT NOT NULL DEFAULT '',data TEXT NOT NULL DEFAULT '{}',at TEXT NOT NULL)")
    asks.schema(c);people.schema(c);answers.schema(c)

def _visitor(c, ident):return c.execute('SELECT * FROM visitor WHERE tg_id=?', (ident,)).fetchone() if c.execute("SELECT 1 FROM sqlite_master WHERE name='visitor'").fetchone() else None

def _put(c, ident, kind, step, data):c.execute('INSERT INTO visitor VALUES(?,?,?,?,?) ON CONFLICT(tg_id) DO UPDATE SET kind=excluded.kind,step=excluded.step,data=excluded.data,at=excluded.at', (ident, kind, step, json.dumps(data, ensure_ascii=False), core.now()))

def kind(c, ident):
    actor = chats._principal(c, ident)
    if actor and actor['role'] in ('owner', 'manager'):return 'boss'
    roles = set(people.roles(c, ident)) if c.execute("SELECT 1 FROM sqlite_master WHERE name='person_role'").fetchone() else set()
    if 'rental' in roles:return 'rental'
    if roles and roles <= {'editor', 'colorist', 'cg', 'sound_post', 'post_producer', 'designer', 'generative'}:return 'editor'
    v = _visitor(c, ident)
    if v and v['kind'] == 'client':return 'client'
    known = c.execute("SELECT 1 FROM sqlite_master WHERE name='person_role'").fetchone() and c.execute('SELECT 1 FROM person_role WHERE telegram_id=?', (ident,)).fetchone() or roles or actor or v or c.execute('SELECT 1 FROM specialist WHERE telegram_id=?', (ident,)).fetchone() or c.execute("SELECT 1 FROM sqlite_master WHERE name='tg_message'").fetchone() and c.execute('SELECT 1 FROM tg_message WHERE author_tg=? LIMIT 1', (ident,)).fetchone()
    return 'crew' if known else 'guest'

def menu(c, ident):
    k = kind(c, ident)
    return {'keyboard': [[{'text': t} for t in row] for row in MENUS[k]], 'resize_keyboard': True, 'is_persistent': True, 'input_field_placeholder': HINTS[k][:64]}

def _keys(*rows):return {'reply_markup': {'inline_keyboard': [[{'text': t, 'callback_data': d} for t, d in row] for row in rows]}}

def _reply(text, *rows):return {'text': text, **(_keys(*rows) if rows else {})}


# ---------- the first screen ----------

def welcome(c, ident, name=''):
    """/start without a code. Somebody we know sees what is next, a stranger chooses who they are."""
    k = kind(c, ident)
    if k == 'guest':
        return _reply('Здравствуйте! Это RENN Prod: снимаем и монтируем видео.\n\nС чем вы пришли?', [('Заказать съёмку', 'hm:client')], [('Я из команды', 'hm:crew')], [('Рентал, площадка', 'hm:rental')])
    if k == 'client':return order(c, ident)
    near = _shoots(c, ident)[:1]
    return {'text': f"{name + ', з' if name else 'З'}дравствуйте!\n\n" + ('Ближайшее:\n' + _line(near[0]) if near else 'Назначенных съёмок пока нет, я напишу, когда появятся.') + '\n\nСпрашивайте обычными словами: когда, где, кто, что с техникой.'}

def start_client(c, ident, idea=''):
    if idea:_put(c, ident, 'client', 'where', {'idea': idea[:2000]});return 'Понял, записал. Цену назовёт менеджер, ему нужны ещё три ответа.\n\nВ каком городе снимаем?'
    _put(c, ident, 'client', 'idea', {});return 'Что хотите снять? Напишите одним сообщением: ролик, интервью, рилсы, для чего и сколько штук.'

def start_crew(c, ident):
    _put(c, ident, 'crew', 'role', {});people._ask(c, ident, [])

def role_known(c, ident):
    """The role is agreed. Those who came by themselves answer two more questions; the invited ones can do it later under «Обо мне»."""
    v = _visitor(c, ident)
    if not v or v['kind'] != 'crew' or v['step'] != 'role':return
    _put(c, ident, 'crew', 'city', {});chats.queue(c, ident, 'text', text='В каком городе работаете?', _order='', **_keys([(x, 'hm:c:' + str(i)) for i, x in enumerate(CITIES)]))

def _specialist(c, ident, name=''):
    s = c.execute('SELECT id,name,profile FROM specialist WHERE telegram_id=?', (ident,)).fetchone()
    if not s:
        c.execute('INSERT INTO specialist(id,name,profile,verified,telegram_id,created_at) VALUES(?,?,?,0,?,?)', (core.uid(), name or 'Специалист', json.dumps({'name': name or 'Специалист'}, ensure_ascii=False), ident, core.now()))
        s = c.execute('SELECT id,name,profile FROM specialist WHERE telegram_id=?', (ident,)).fetchone()
    return s

def _save(c, ident, values, name=''):
    """The short questionnaire. What was not asked gets the usual value and can be changed on the site."""
    s = _specialist(c, ident, name);p = json.loads(s['profile']);roles = people.roles(c, ident);old = [x for x in (knowledge.load(f'roles/{r}')['legacy'] for r in roles) if x]
    usual = {'currency': 'RUB', 'rate_unit': 'shift12', 'mobility': 'city', 'timezone': 'Europe/Moscow', 'languages': ['ru'], 'tasks': sorted({'edit' if r == 'editor' else 'generate' if r in ('generative', 'cg') else 'event' if r == 'event' else 'shoot' for r in old})}
    p = {**{k: v for k, v in usual.items() if v}, **p, **values}
    if old:p['roles'] = list(dict.fromkeys(old));p['role_words'] = people.names(c, ident)
    c.execute('UPDATE specialist SET profile=? WHERE id=?', (json.dumps(p, ensure_ascii=False), s['id']))

def _rate(text):
    m = re.search(r'\d[\d \u00a0.,]*', text)
    if not m:return None
    n = float(re.sub(r'[ \u00a0]', '', m[0]).strip('.,').replace(',', '.') or 0);n *= 1000 if re.search(r'\d\s*(?:т\b|тыс|к\b|k\b)', text, re.I) or 0 < n < 200 else 1
    return int(n) if 0 < n < 10_000_000 else None

def _finish_crew(c, ident, data, name):
    _save(c, ident, data, name);_put(c, ident, 'crew', '', {})
    return 'Готово, анкета сохранена. Её видит только студия.\n\nКогда появится работа по вашей части, я напишу. Портфолио и остальное можно добавить потом: «Ещё», «Обо мне».'

def _ask_client(step):
    return {'where': 'В каком городе снимаем?', 'when': 'К какому числу нужно? Можно примерно.', 'budget': _reply('На какой бюджет рассчитываете? Если не знаете, так и скажите, менеджер предложит варианты.', [('Пока не знаю', 'hm:nobudget')])}[step]

def step(c, ident, text, message):
    """The next answer of the short questionnaire, or None when nothing is asked. Left for an hour it no longer catches the words."""
    v = _visitor(c, ident)
    if not v or not v['step'] or v['step'] == 'role' or v['at'] < (datetime.now(timezone.utc) - timedelta(hours=1 if v['kind'] == 'crew' else 72)).isoformat():return None
    data = json.loads(v['data']);who = message.get('from') or {};name = ' '.join(x for x in (who.get('first_name'), who.get('last_name')) if x)[:120]
    if v['step'] == 'write':_put(c, ident, 'client', '', data);return _pass(c, ident, text, name)
    if v['kind'] == 'crew':
        if v['step'] == 'city':_put(c, ident, 'crew', 'rate', {'city': text[:80]});return _reply('Сколько берёте за смену? Напишите сумму в рублях.\n\nОтветом вы разрешаете студии хранить анкету.', [('Договоримся', 'hm:norate')])
        rate = _rate(text)
        if rate is None:return _reply('Не понял сумму. Напишите числом, например 25000.', [('Договоримся', 'hm:norate')])
        return _finish_crew(c, ident, {**data, 'rate': rate}, name)
    if answers.is_question(text) and '?' in text and v['step'] != 'idea':return 'На это ответит менеджер, я передам вместе с заявкой. ' + (lambda a:a if isinstance(a, str) else a['text'])(_ask_client(v['step']))
    data[v['step']] = text[:2000];after = STEPS['client'][STEPS['client'].index(v['step']) + 1:]
    if after:_put(c, ident, 'client', after[0], data);return _ask_client(after[0])
    return _finish_client(c, ident, data, who)

def _finish_client(c, ident, data, who):
    import intake_delivery
    intake_delivery.list_intakes(c);name = ' '.join(x for x in (who.get('first_name'), who.get('last_name')) if x)[:120]
    p = {'kind': 'client', 'source': 'telegram', 'idea': data.get('idea', ''), 'city': data.get('where', ''), 'date': data.get('when', ''), 'budget': data.get('budget', ''), 'contact': '@' + who['username'] if who.get('username') else name, 'name': name, 'telegram_id': ident}
    n = core.uid();c.execute('INSERT INTO intake VALUES(?,?,?,?)', (n, 'client', json.dumps(p, ensure_ascii=False), core.now()));_put(c, ident, 'client', '', {**data, 'intake': n})
    for boss in intake_delivery.recipients(c):chats.queue(c, int(boss), 'text', text='Новая заявка\n\n' + intake_text(p), **_keys([('Взять в работу', f'intake:{n}:new')]))
    return 'Заявка у менеджера, ответ придёт сюда.\n\n' + _summary(data) + '\n\nЕсли что-то вспомните, просто напишите: передам.'

def _summary(d):return '\n'.join(f'{label}: {d[k]}' for k, label in (('idea', 'Что снять'), ('where', 'Город'), ('when', 'К какому числу'), ('budget', 'Бюджет')) if d.get(k))

def intake_text(p):
    """A request as a manager wants to read it: what, where, when, how much, who."""
    clean = lambda v:' '.join(str(v or '').split())[:300]
    lines = [clean(p.get('idea') or p.get('service')) or 'Без описания', ' · '.join(x for x in (clean(p.get('city')), clean(p.get('date')), 'бюджет: ' + clean(p.get('budget')) if clean(p.get('budget')) else '') if x), 'Контакт: ' + clean(p.get('contact')) if clean(p.get('contact')) else '']
    return '\n'.join(x for x in lines if x)

def order(c, ident):
    v = _visitor(c, ident);d = json.loads(v['data']) if v else {}
    if not d.get('intake'):return start_client(c, ident) if not d.get('idea') else _ask_client(v['step'] or 'where')
    r = c.execute('SELECT status FROM intake_lifecycle WHERE intake_id=?', (d['intake'],)).fetchone()
    return 'Ваш заказ\n\n' + _summary(d) + '\n\n' + {'working': 'Менеджер взял его в работу.', 'archive': 'Заказ закрыт.'}.get(r['status'] if r else 'new', 'Ждёт менеджера.')

def taken(c, intake, boss):
    """A manager took the request: the client hears it, and from now on writes to this manager."""
    if not c.execute("SELECT 1 FROM sqlite_master WHERE name='visitor'").fetchone():return
    v = next((v for v in c.execute("SELECT * FROM visitor WHERE kind='client'").fetchall() if json.loads(v['data']).get('intake') == intake), None)
    if v:
        c.execute('UPDATE visitor SET data=? WHERE tg_id=?', (json.dumps({**json.loads(v['data']), 'boss': boss}, ensure_ascii=False), v['tg_id']))
        chats.queue(c, v['tg_id'], 'text', text='Менеджер взял ваш заказ в работу и напишет здесь.')

def _pass(c, ident, text, name):
    """The words of a client go to the managers with a button to answer; the client never sees the group of the crew."""
    import intake_delivery
    v = _visitor(c, ident);d = json.loads(v['data']) if v else {};to = d.get('boss');sent = 0
    for boss in [to] if to else intake_delivery.recipients(c):
        n = c.execute("INSERT INTO team_question(order_id,tg_id,text,status,to_tg,at) VALUES('',?,?,'asked',?,?)", (ident, text[:1000], int(boss), core.now())).lastrowid;sent += 1
        chats.queue(c, int(boss), 'text', text=f'{name or "Клиент"}, клиент, пишет:\n«{text[:1500]}»', **_keys([('Ответить', f'tq:a:{n}'), ('Отвечу сам', f'tq:x:{n}')]))
    return 'Передал менеджеру, ответ придёт сюда.' if sent else 'Менеджер пока не подключён. Оставьте заявку на сайте.'


# ---------- buttons of the menu ----------

def _titles(c):return len({r[0] for r in c.execute('SELECT DISTINCT order_id FROM tg_chat WHERE active=1')}) > 1

def _shoots(c, ident, order=None):
    out = []
    for o in answers._orders(c, ident, order):out += [dict(e) | {'project': c.execute('SELECT title FROM orders WHERE id=?', (o,)).fetchone()['title']} for e in answers._events(c, o)[0]]
    return sorted(out, key=lambda e:(e['day'], e['start_time'] or ''))

def _line(e):return f"{chats.describe(e)}\n{e['project']}" + ('' if e['status'] == 'confirmed' else '\n❔ Ещё не подтверждено.')

def _each(c, ident, order, fact, none):
    """The same answer as to a typed question, for every project of the person."""
    out = []
    for o in answers._orders(c, ident, order):
        found = fact(c, ident, o, '')
        if found:out.append((c.execute('SELECT title FROM orders WHERE id=?', (o,)).fetchone()['title'] + '\n' if not order else '') + found)
    return '\n\n'.join(out)[:3900] or none

def busy(c, ident, name=''):
    """Fourteen days as buttons: a tap marks the whole day as taken or frees it."""
    s = _specialist(c, ident, name);today = datetime.now(ZoneInfo('Europe/Moscow')).date();taken = _taken(c, s['id'])
    days = [today + timedelta(days=i) for i in range(14)];label = lambda d:('✖️ ' if d in taken else '') + f"{('пн', 'вт', 'ср', 'чт', 'пт', 'сб', 'вс')[d.weekday()]} {d.day}"
    rows = [[(label(d), f'hm:b:{d.isoformat()}') for d in days[i:i + 4]] for i in range(0, 14, 4)]
    return _reply('Когда вы заняты? Нажмите на день: ✖️ значит занят. На остальные дни могу предложить работу.', *rows)

def _taken(c, sid):
    zone = ZoneInfo('Europe/Moscow');out = {}
    for r in c.execute('SELECT id,start,end FROM availability WHERE specialist_id=? AND active=1', (sid,)):
        a, b = (core._parse_dt(r[k]).astimezone(zone) for k in ('start', 'end'));d = a.date()
        while d <= (b - timedelta(minutes=1)).date():out.setdefault(d, []).append(r['id']);d += timedelta(days=1)
    return out

def about_me(c, ident):
    s = c.execute('SELECT name,profile,verified FROM specialist WHERE telegram_id=?', (ident,)).fetchone();p = json.loads(s['profile']) if s else {};role = people.names(c, ident)
    if not s and not role:return 'Анкеты ещё нет. Чем вы занимаетесь?', None
    lines = [s['name'] if s else '', 'Профессия: ' + (role or 'не указана'), 'Город: ' + (p.get('city') or 'не указан'), 'Ставка: ' + (f"{int(float(p['rate'])):,} ₽ за смену".replace(',', ' ') if p.get('rate') else 'договорная')]
    if s:lines.append('Анкета проверена студией.' if s['verified'] else 'Анкету ещё не проверили.')
    return '\n'.join(x for x in lines if x), _keys([('Профессия', 'hm:role'), ('Город', 'hm:city'), ('Ставка', 'hm:rate')], [('Подробная анкета', 'hm:full')])

def decide(c, ident, order=None):
    """Everything that waits for this person: the open cards come again, the questions are listed."""
    orders = [o for o in answers._orders(c, ident, order) if chats.can_confirm(c, ident, o)];n = 0;lines = []
    for o in orders:
        for p in c.execute("SELECT p.*,e.title,e.day FROM proposal p JOIN calendar_event e ON e.id=p.event_id WHERE p.order_id=? AND p.status='pending' ORDER BY e.day", (o,)).fetchall():
            if n < 5:chats.queue(c, chats._where(p) if chats._where(p) == ident else ident, 'card', p['id'])
            n += 1
        for r in c.execute("SELECT * FROM shoot_ask WHERE order_id=? AND tg_id=? AND status IN ('asked','later')", (o, ident)):lines.append('• ' + r['text'].splitlines()[0])
    for q in c.execute("SELECT * FROM team_question WHERE to_tg=? AND status IN ('asked','answering') ORDER BY id LIMIT 5", (ident,)).fetchall():
        lines.append('• Вам вопрос: «' + q['text'][:120] + '»');chats.queue(c, ident, 'text', text=f"Ждёт ответа:\n«{q['text'][:500]}»", _order=q['order_id'] or None, **_keys([('Ответить', f"tq:a:{q['id']}"), ('Отвечу сам', f"tq:x:{q['id']}")]))
    if not n and not lines:return 'Всё решено, вас никто не ждёт.'
    return (f'Карточек без ответа: {n}. Присылаю ещё раз.' if n else '') + ('\n\n' if n and lines else '') + ('Вопросы к вам:\n' + '\n'.join(lines) if lines else '')

def open_screen(c, ident, what, message, order=None):
    """One button of the menu -> the reply for bot.py."""
    schema(c);who = message.get('from') or {};name = ' '.join(x for x in (who.get('first_name'), who.get('last_name')) if x)[:120]
    v = _visitor(c, ident)
    if v and v['kind'] == 'crew' and v['step'] in ('city', 'rate') and what not in ('crew',):_put(c, ident, 'crew', '', {})  # another button: the unfinished questionnaire lets go
    if what == 'shoots':
        rows = _shoots(c, ident, order);import bot
        old = bot.shoot_list(ident, c);old = '' if old.startswith('Назначенных') else old
        return {'text': '\n\n'.join(x for x in ('\n\n'.join(map(_line, rows[:6])) + (f'\n\nИ ещё {len(rows) - 6}.' if len(rows) > 6 else ''), old) if x)[:3900] or 'Назначенных съёмок нет. Как только дату подтвердят, она появится здесь.'}
    if what == 'gear':return {'text': _each(c, ident, order, answers._gear, 'Списка техники пока нет. Пришлите его в группу проекта текстом, PDF или таблицей, я разберу.')}
    if what == 'return':return {'text': _each(c, ident, order, answers._return, 'Время выдачи и возврата пока не записано. Спросите: «когда забирают технику?», я передам менеджеру.')}
    if what == 'deadlines':return {'text': _each(c, ident, order, answers._deadline, 'Сроков пока нет. Как только в группе договорятся, они появятся здесь.')}
    if what == 'busy':return busy(c, ident, name)
    if what == 'decide':return {'text': decide(c, ident, order)}
    if what == 'client':
        if kind(c, ident) not in ('guest', 'client'):return {'text': 'Вы уже в команде. Заявку клиента можно оставить на сайте.'}
        r = start_client(c, ident);return r if isinstance(r, dict) else {'text': r}
    if what == 'order':r = _order(c, ident);return r if isinstance(r, dict) else {'text': r}
    if what == 'write':
        if kind(c, ident) != 'client':return {'text': 'Напишите вопрос в топик проекта, я передам менеджеру.'}
        _put(c, ident, 'client', 'write', json.loads(v['data']) if v else {});return {'text': 'Напишите сообщение, передам менеджеру.'}
    if what == 'crew':
        if people.names(c, ident):what = 'me'
        else:start_crew(c, ident);return None
    if what == 'me':
        text, keys = about_me(c, ident)
        if not keys:start_crew(c, ident);return None
        return {'text': text, **keys}
    k = kind(c, ident);rows = [[('Обо мне', 'hm:me'), ('Работа для меня', 'hm:offers')]]
    if k == 'boss':
        import team
        rows = [[('Новый проект', 'tm:new')], *(team.buttons(order) if order and chats.can_confirm(c, ident, order) else ()), [('Ответы команды', 'hm:answers'), ('Обо мне', 'hm:me')]]
    return _reply('Что открыть?', *rows, [('Оформление', 'hm:look')])

_order = order

def press(c, query):
    """hm:… Returns the short answer for the button; longer texts go through the outbox."""
    import bot
    user, message = query.get('from') or {}, query.get('message') or {};ident = user.get('id');parts = str(query.get('data')).split(':')
    if (message.get('chat') or {}).get('id') != ident:return 'Кнопка недоступна.'
    schema(c);what = parts[1];say = lambda r:r and chats.queue(c, ident, 'text', **(r if isinstance(r, dict) else {'text': r}));v = _visitor(c, ident);data = json.loads(v['data']) if v else {};name = ' '.join(x for x in (user.get('first_name'), user.get('last_name')) if x)[:120]
    if what == 'client':
        if kind(c, ident) != 'guest' and not (v and v['kind'] == 'client'):return 'Вы уже в команде.'
        say(start_client(c, ident));return ''
    if what in ('crew', 'rental'):
        if people.names(c, ident):say({'text': about_me(c, ident)[0], **about_me(c, ident)[1]});return ''
        if what == 'rental':_put(c, ident, 'crew', 'role', {});people._ask(c, ident, ['rental'])
        else:start_crew(c, ident)
        return ''
    if what == 'nobudget' and v and v['kind'] == 'client' and v['step'] == 'budget':say(_finish_client(c, ident, {**data, 'budget': 'пока не знает'}, user));return ''
    if what == 'c' and v and v['step'] == 'city' and len(parts) == 3 and parts[2] in '012':
        say(step(c, ident, CITIES[int(parts[2])], {'from': user}));return CITIES[int(parts[2])]
    if what == 'norate' and v and v['step'] == 'rate':say(_finish_crew(c, ident, {**data, 'rate': 0}, name));return ''
    if what == 'b' and len(parts) == 3:
        try:day = date.fromisoformat(parts[2])
        except ValueError:return 'Кнопка недоступна.'
        s = _specialist(c, ident, name);taken = _taken(c, s['id']).get(day)
        if taken:c.executemany('UPDATE availability SET active=0 WHERE id=?', [(x,) for x in taken])
        else:
            a, b = core.normalize_interval(f'{day}T00:00', f'{day + timedelta(days=1)}T00:00', 'Europe/Moscow')
            if core.busy(c, s['id'], a, b):return 'В этот день у вас подтверждённая съёмка.'
            c.execute('INSERT INTO availability(id,specialist_id,start,end,timezone,active) VALUES(?,?,?,?,?,1)', (core.uid(), s['id'], a, b, 'Europe/Moscow'))
        chats.queue(c, ident, 'replace', str(message.get('message_id')), **busy(c, ident));return 'Свободен' if taken else 'Занят'
    if what == 'role':people.start(c, ident);return ''
    if what == 'city':_put(c, ident, 'crew', 'city', {});say(_reply('В каком городе работаете?', [(x, f'hm:c:{i}') for i, x in enumerate(CITIES)]));return ''
    if what == 'rate':_put(c, ident, 'crew', 'rate', {});say(_reply('Сколько берёте за смену? Напишите сумму в рублях.', [('Договоримся', 'hm:norate')]));return ''
    if what == 'full':say(bot.handle({'chat': {'id': ident, 'type': 'private'}, 'from': user, 'text': '/form'}, c));return ''
    if what == 'me':t, k = about_me(c, ident);say({'text': t, **(k or {})});return ''
    if what == 'offers':say(bot.handle({'chat': {'id': ident, 'type': 'private'}, 'from': user, 'text': '/offers'}, c));return ''
    if what == 'answers':say(asks.summary(c, ident));return ''
    if what == 'look':say('Чтобы бот выглядел как сайт, отправьте /look: пришлю тему и фон.');return ''
    return 'Кнопка недоступна.'
