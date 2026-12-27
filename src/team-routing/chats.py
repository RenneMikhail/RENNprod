"""Project groups in Telegram: the bot keeps the conversation, turns voices into text, and stores what the local model noticed.

message -> (voice -> text) -> agreement found by the model -> tentative event in the calendar + a card to the person who decides, in the private chat
        -> «Подтвердить» makes it final, «Убрать» removes it, a reply by text or voice corrects it.

The model only suggests (see agreements.py). Only the owner, the manager or the producer of the project can confirm.
The group stays quiet: questions go to one person (decider), answers to commands are seen only by the one who asked, a confirmed agreement gets a small reaction.
Nothing here talks to the network: messages to Telegram go through chat_outbox, see worker.py."""
import re, json, sqlite3
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlencode
from zoneinfo import ZoneInfo
import core, projects

KINDS = {'shoot': 'Съёмка', 'meeting': 'Встреча', 'call': 'Созвон', 'deadline': 'Дедлайн', 'other': 'Событие'}
FORMATS = {'podcast': 'подкаст', 'interview': 'интервью', 'report': 'репортаж', 'commercial': 'реклама', 'event': 'мероприятие'}
WEEKDAYS = ('пн', 'вт', 'ср', 'чт', 'пт', 'сб', 'вс')
MONTHS = ('января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря')
CONFIRMERS = ('owner', 'manager', 'producer')
DEFAULT_TZ = 'Europe/Moscow'
ROOM = -8_000_000_000_000_000  # numbers from here down are projects without a Telegram group, see team.py
MAX_VOICE = 20 * 1024 * 1024  # a bot cannot download more from Telegram
YES = {'да', 'ок', 'окей', 'верно', 'да верно', 'все верно', 'да все верно', 'подтверждаю', 'да подтверждаю', 'правильно', 'да правильно', 'все правильно'}

def _plain(text):return re.sub(r'[^a-zа-я0-9]+', ' ', str(text).lower().replace('ё', 'е')).strip()

FIELDS = ('kind', 'title', 'day', 'start_time', 'end_time', 'place', 'format')


def schema(c):
    c.executescript('''
    CREATE TABLE IF NOT EXISTS tg_chat(chat_id INTEGER PRIMARY KEY,order_id TEXT NOT NULL,title TEXT NOT NULL DEFAULT '',tz TEXT NOT NULL,
      bound_by TEXT NOT NULL,bound_at TEXT NOT NULL,active INTEGER NOT NULL DEFAULT 1);
    CREATE TABLE IF NOT EXISTS tg_message(id INTEGER PRIMARY KEY AUTOINCREMENT,chat_id INTEGER NOT NULL,tg_message_id INTEGER NOT NULL,order_id TEXT NOT NULL,
      author_tg INTEGER NOT NULL,author_name TEXT NOT NULL DEFAULT '',kind TEXT NOT NULL,text TEXT NOT NULL DEFAULT '',file_id TEXT NOT NULL DEFAULT '',
      duration INTEGER NOT NULL DEFAULT 0,reply_to INTEGER,sent_at TEXT NOT NULL,received_at TEXT NOT NULL,edited INTEGER NOT NULL DEFAULT 0,
      stt TEXT NOT NULL DEFAULT '',stt_attempts INTEGER NOT NULL DEFAULT 0,analyzed INTEGER NOT NULL DEFAULT 0,UNIQUE(chat_id,tg_message_id));
    CREATE INDEX IF NOT EXISTS tg_message_todo ON tg_message(chat_id,analyzed);
    CREATE TABLE IF NOT EXISTS calendar_event(id TEXT PRIMARY KEY,order_id TEXT NOT NULL,kind TEXT NOT NULL,title TEXT NOT NULL,day TEXT NOT NULL,
      start_time TEXT NOT NULL DEFAULT '',end_time TEXT NOT NULL DEFAULT '',tz TEXT NOT NULL,place TEXT NOT NULL DEFAULT '',format TEXT NOT NULL DEFAULT '',
      status TEXT NOT NULL,version INTEGER NOT NULL DEFAULT 1,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,
      gcal TEXT NOT NULL DEFAULT 'dirty',gcal_attempts INTEGER NOT NULL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS proposal(id TEXT PRIMARY KEY,order_id TEXT NOT NULL,chat_id INTEGER NOT NULL,event_id TEXT NOT NULL,intent TEXT NOT NULL,
      payload TEXT NOT NULL,quote TEXT NOT NULL DEFAULT '',source TEXT NOT NULL DEFAULT '[]',status TEXT NOT NULL DEFAULT 'pending',supersedes_id TEXT,
      card_message_id INTEGER,model TEXT NOT NULL DEFAULT '',reminded INTEGER NOT NULL DEFAULT 0,created_at TEXT NOT NULL,decided_at TEXT,decided_by TEXT,decided_name TEXT);
    CREATE UNIQUE INDEX IF NOT EXISTS one_open_proposal ON proposal(event_id) WHERE status='pending';
    CREATE TABLE IF NOT EXISTS chat_outbox(id INTEGER PRIMARY KEY AUTOINCREMENT,chat_id INTEGER NOT NULL,kind TEXT NOT NULL,ref TEXT NOT NULL DEFAULT '',
      payload TEXT NOT NULL DEFAULT '{}',attempts INTEGER NOT NULL DEFAULT 0,sent INTEGER NOT NULL DEFAULT 0,after TEXT NOT NULL DEFAULT '');
    CREATE TABLE IF NOT EXISTS private_note(tg_id INTEGER NOT NULL,message_id INTEGER NOT NULL,chat_id INTEGER NOT NULL,event_id TEXT NOT NULL DEFAULT '',sent_at TEXT NOT NULL,PRIMARY KEY(tg_id,message_id));
    CREATE TABLE IF NOT EXISTS tg_topic(chat_id INTEGER NOT NULL,thread_id INTEGER NOT NULL,name TEXT NOT NULL,PRIMARY KEY(chat_id,thread_id));
    ''')
    _columns(c, 'proposal', to_chat='INTEGER NOT NULL DEFAULT 0')  # where the card is; 0: in the group, as before December 2026
    _columns(c, 'tg_message', private='INTEGER NOT NULL DEFAULT 0', thread_id='INTEGER NOT NULL DEFAULT 0')

def _columns(c, table, **new):
    have = {r['name'] for r in c.execute(f'PRAGMA table_info({table})')}
    for name, kind in new.items():
        if name in have:continue
        try:c.execute(f'ALTER TABLE {table} ADD COLUMN {name} {kind}')
        except sqlite3.OperationalError as e:  # another process added it a moment ago
            if 'duplicate' not in str(e):raise


def forget_project(c, order_id):
    """Called when the owner deletes a project."""
    schema(c)
    c.execute('DELETE FROM chat_outbox WHERE chat_id IN (SELECT chat_id FROM tg_chat WHERE order_id=?)', (order_id,))
    c.execute("UPDATE calendar_event SET status='cancelled',gcal='dirty',gcal_attempts=0 WHERE order_id=?", (order_id,))
    if c.execute("SELECT 1 FROM sqlite_master WHERE name='estimate'").fetchone():c.execute('DELETE FROM estimate WHERE event_id IN (SELECT id FROM calendar_event WHERE order_id=?)', (order_id,))
    c.execute("DELETE FROM chat_outbox WHERE kind IN ('card','edit') AND ref IN (SELECT id FROM proposal WHERE order_id=?)", (order_id,))
    c.execute('DELETE FROM private_note WHERE chat_id IN (SELECT chat_id FROM tg_chat WHERE order_id=?)', (order_id,))
    if c.execute("SELECT 1 FROM sqlite_master WHERE name='gear_list'").fetchone():c.execute('DELETE FROM gear_list WHERE order_id=?', (order_id,))
    if c.execute("SELECT 1 FROM sqlite_master WHERE name='shoot_ask'").fetchone():c.execute('DELETE FROM shoot_ask WHERE order_id=?', (order_id,))
    for table in ('private_topic', 'project_archive', 'person_role', 'team_question', 'project_look', 'project_invite'):
        if c.execute('SELECT 1 FROM sqlite_master WHERE name=?', (table,)).fetchone():c.execute(f'DELETE FROM {table} WHERE order_id=?', (order_id,))
    for table in ('proposal', 'tg_message', 'tg_chat'):c.execute(f'DELETE FROM {table} WHERE order_id=?', (order_id,))


def queue(c, chat_id, kind, ref='', **payload):
    if chat_id <= ROOM:return  # there is no such chat in Telegram
    c.execute('INSERT INTO chat_outbox(chat_id,kind,ref,payload) VALUES(?,?,?,?)', (chat_id, kind, ref, json.dumps(payload, ensure_ascii=False)))


# ---------- people ----------

def _principal(c, telegram_id):
    import telegram_link
    return telegram_link.principal(telegram_id, c)

def _name(user):
    return ' '.join(x for x in (user.get('first_name'), user.get('last_name')) if x)[:80] or user.get('username') or 'Участник'

def can_confirm(c, telegram_id, order_id):
    """The account of a person who may confirm agreements of this project, else None."""
    actor = _principal(c, telegram_id)
    return actor if actor and projects.access_level(c, actor, order_id) in CONFIRMERS else None

def decider(c, order_id, chat_id):
    """Telegram id of the one person who gets the questions of this group: who connected it, else a manager, the owner, the producer."""
    if not c.execute("SELECT 1 FROM sqlite_master WHERE name='telegram_account'").fetchone():return None
    bound = chat_row(c, chat_id);best = None
    for r in c.execute('SELECT telegram_id,account_id FROM telegram_account').fetchall():
        level = projects.access_level(c, _principal(c, r['telegram_id']), order_id)
        if level not in CONFIRMERS:continue
        rank = (not bound or r['account_id'] != bound['bound_by'], ('manager', 'owner', 'producer').index(level), r['telegram_id'])
        if best is None or rank < best:best = rank
    return best[-1] if best else None

def tell(c, chat_id, order_id, text, event_id='', **payload):
    """Something about a group for the one who decides. The group itself hears it only when nobody else can."""
    to = decider(c, order_id, chat_id)
    if to:text = _from_group(c, chat_id) + text
    queue(c, to or chat_id, 'text', text=text, _note={'chat': chat_id, 'event': event_id}, **payload)

def _from_group(c, chat_id):
    row = c.execute('SELECT title FROM tg_chat WHERE chat_id=?', (chat_id,)).fetchone()
    return f"Группа «{row['title']}»\n\n" if row and row['title'] and chat_id > ROOM else ''

def _where(p):return p['to_chat'] or p['chat_id']


# ---------- binding a group ----------

def chat_row(c, chat_id):
    return c.execute('SELECT * FROM tg_chat WHERE chat_id=? AND active=1', (chat_id,)).fetchone()

def bind_menu(c, actor, chat):
    rows = [p for p in projects.listing(c, actor) if p['level'] in ('owner', 'manager')][:8]
    keyboard = [[{'text': p['title'][:60], 'callback_data': f"ag:b:{p['id']}:{chat['id']}"}] for p in rows]
    keyboard.append([{'text': '➕ Новый проект с названием группы', 'callback_data': f"ag:new:{chat['id']}"}])
    return {'text': f"К какому проекту относится группа «{chat.get('title') or 'без названия'}»? Выберите, и я начну вести переписку и календарь.", 'reply_markup': {'inline_keyboard': keyboard}}

def _waiting_groups(c):
    c.execute('CREATE TABLE IF NOT EXISTS tg_group_seen(chat_id INTEGER PRIMARY KEY,added_by INTEGER,admin INTEGER NOT NULL DEFAULT 0)')
    _columns(c, 'tg_group_seen', title="TEXT NOT NULL DEFAULT ''")

def after_link(c, telegram_id):
    """The person linked Telegram after adding the bot: ask about the project of each waiting group now."""
    # No schema(c) here: it would commit the caller's transaction. Without the table no group has ever been seen.
    if not c.execute("SELECT 1 FROM sqlite_master WHERE name='tg_group_seen'").fetchone():return
    actor = _principal(c, telegram_id)
    if not actor or actor['role'] not in ('owner', 'manager'):return
    _waiting_groups(c)
    for r in c.execute('SELECT chat_id,title FROM tg_group_seen WHERE added_by=?', (telegram_id,)).fetchall():
        if not chat_row(c, r['chat_id']):queue(c, telegram_id, 'text', **bind_menu(c, actor, {'id': r['chat_id'], 'title': r['title']}))

def bind(c, actor, chat, order_id):
    projects._need(c, actor, order_id, ('owner', 'manager'))
    old = c.execute('SELECT * FROM tg_chat WHERE chat_id=?', (chat['id'],)).fetchone()
    if old and old['active'] and old['order_id'] != order_id:
        try:projects._need(c, actor, old['order_id'], ('owner', 'manager'))
        except ValueError:pass  # the old project is gone
    c.execute('''INSERT INTO tg_chat(chat_id,order_id,title,tz,bound_by,bound_at,active) VALUES(?,?,?,?,?,?,1) ON CONFLICT(chat_id) DO UPDATE SET
      order_id=excluded.order_id,title=excluded.title,bound_by=excluded.bound_by,bound_at=excluded.bound_at,active=1''',
              (chat['id'], order_id, str(chat.get('title') or '')[:160], DEFAULT_TZ, actor['id'], core.now()))
    import team
    team.moved(c, order_id, chat_row(c, chat['id']))
    title = c.execute('SELECT title FROM orders WHERE id=?', (order_id,)).fetchone()['title']
    tz = chat_row(c, chat['id'])['tz']
    # The people of the group must know that it is kept. This is the only message the bot writes there by itself.
    queue(c, chat['id'], 'text', text=f'Веду эту группу для проекта «{title}»: сохраняю сообщения и перевожу голосовые в текст, чтобы договорённости не терялись. Их видят владелец и менеджер проекта, а продюсер, если менеджер это включил. Вопросы задаю лично тому, кто решает, здесь мешать не буду.')
    text = (f'Группа «{chat.get("title") or title}» ведётся в проекте «{title}».\n\n'
            'Когда в ней договорятся о съёмке или встрече, я сразу поставлю её в календарь и попрошу вас подтвердить здесь, в личном чате. Если ошибусь, ответьте мне голосом или текстом, как правильно.\n\nКоманды пишите в группе, ответ увидите только вы. '
            f'Время считаю по поясу {tz}. Сменить: /tz Europe/Madrid. Ближайшие события: /events. Кто в какой роли: /roles. Если я что-то пропустил, ответьте на то сообщение командой /add. Перестать вести группу: /unbind.')
    seen = c.execute("SELECT value FROM bot_meta WHERE key='reads_groups'").fetchone()
    _waiting_groups(c);here = c.execute('SELECT admin FROM tg_group_seen WHERE chat_id=?', (chat['id'],)).fetchone()
    if seen and seen['value'] == '0' and not (here and here['admin']):  # an administrator sees everything
        text += '\n\n⚠️ Если я не администратор группы, Telegram не показывает мне обычные сообщения. Сделайте меня администратором группы или выключите режим приватности в @BotFather (/setprivacy → Disable) и добавьте меня заново.'
    return text

NO_CITY = 'Уточняется'
CITIES = ('Москва', 'Санкт-Петербург', 'Барселона', 'Мадрид', 'Нью-Йорк', 'Лос-Анджелес')

def _ask_city(c, chat_id, order_id):
    """Prices and rentals belong to a city, so a project made from a group is asked about it after its first confirmed shoot."""
    row = c.execute('SELECT city FROM orders WHERE id=?', (order_id,)).fetchone()
    if not row or row['city'] != NO_CITY:return
    keys = [{'text': name, 'callback_data': f'ag:c:{order_id}:{i}'} for i, name in enumerate(CITIES)]
    tell(c, chat_id, order_id, 'В каком городе съёмка? По городу я подберу цены и ренталы. Другой город можно вписать на странице сметы.',
          reply_markup={'inline_keyboard': [keys[i:i + 2] for i in range(0, len(keys), 2)]})

def _new_project(c, actor, chat):
    start = datetime.now(timezone.utc)
    made = projects.create(c, actor, {'title': str(chat.get('title') or 'Новый проект')[:160], 'kind': 'shoot', 'city': NO_CITY, 'timezone': 'UTC',
                                      'start': start.strftime('%Y-%m-%dT%H:%M'), 'end': (start + timedelta(days=90)).strftime('%Y-%m-%dT%H:%M')})
    return made['order_id']


# ---------- incoming updates ----------

def handle_update(c, update):
    """A group update. Returns None or {'answer': text for the pressed button}. Replies are queued."""
    if update.get('callback_query'):return {'answer': _callback(c, update['callback_query'])}
    if update.get('my_chat_member'):return _membership(c, update['my_chat_member'])
    message = update.get('message') or update.get('edited_message') or {}
    chat, user = message.get('chat') or {}, message.get('from') or {}
    if not chat.get('id'):return None
    if message.get('migrate_to_chat_id'):  # a group became a supergroup and got a new id
        new = message['migrate_to_chat_id']
        if not c.execute('SELECT 1 FROM tg_chat WHERE chat_id=?', (new,)).fetchone():
            for table in ('tg_chat', 'proposal', 'chat_outbox'):c.execute(f'UPDATE {table} SET chat_id=? WHERE chat_id=?', (new, chat['id']))
            c.execute('UPDATE proposal SET card_message_id=NULL WHERE chat_id=?', (new,))  # old message numbers do not exist there
        return None
    if user.get('is_bot') or not user.get('id'):return None
    text = (message.get('text') or '').strip()
    if text.startswith('/') and update.get('message'):
        if _command(c, message, user, text):return None
    bound = chat_row(c, chat['id'])
    if bound:_store(c, bound, message, edited=bool(update.get('edited_message')))
    return None

def _membership(c, event):
    chat, status = event.get('chat') or {}, (event.get('new_chat_member') or {}).get('status')
    _waiting_groups(c)
    if status in ('left', 'kicked'):
        c.execute('DELETE FROM tg_group_seen WHERE chat_id=?', (chat.get('id'),))
        c.execute('UPDATE tg_chat SET active=0 WHERE chat_id=?', (chat.get('id'),));return None
    was = (event.get('old_chat_member') or {}).get('status')
    c.execute('INSERT INTO tg_group_seen(chat_id,added_by,admin,title) VALUES(?,?,?,?) ON CONFLICT(chat_id) DO UPDATE SET admin=excluded.admin,title=excluded.title', (chat.get('id'), (event.get('from') or {}).get('id'), int(status == 'administrator'), str(chat.get('title') or '')[:160]))
    if status in ('member', 'administrator') and was in (None, 'left', 'kicked') and not chat_row(c, chat.get('id')):
        actor = _principal(c, (event.get('from') or {}).get('id'))
        if actor and actor['role'] in ('owner', 'manager'):queue(c, event['from']['id'], 'text', **bind_menu(c, actor, chat))
        elif not actor:queue(c, chat['id'], 'text', text='Я пока не знаю, кто меня добавил, поэтому ничего не читаю и не сохраняю. Владелец или менеджер RENN Prod привязывает Telegram в своём кабинете, и я сразу спрошу, к какому проекту относится группа.')
    return None

def _command(c, message, user, text):
    """True when the text was a command for this bot."""
    chat = message['chat']
    head, _, rest = text.partition(' ')
    name, _, target = head.partition('@')
    me = c.execute("SELECT value FROM bot_meta WHERE key='username'").fetchone()
    if target and me and target.lower() != me['value'].lower():return True  # for another bot
    if name not in ('/bind', '/unbind', '/events', '/tz', '/add', '/roles'):return False
    say = lambda t:_whisper(c, message, t)
    actor, bound = _principal(c, user['id']), chat_row(c, chat['id'])
    if name == '/bind':
        if not actor or actor['role'] not in ('owner', 'manager'):say('Подключить группу может владелец или менеджер RENN Prod. Сначала привяжите Telegram в кабинете на сайте.')
        else:
            _waiting_groups(c);c.execute('INSERT INTO tg_group_seen(chat_id,added_by,title) VALUES(?,?,?) ON CONFLICT(chat_id) DO UPDATE SET title=excluded.title', (chat['id'], user['id'], str(chat.get('title') or '')[:160]))
            queue(c, user['id'], 'text', **bind_menu(c, actor, chat));say('Написал вам в личный чат: выберите проект там.')
        return True
    if not bound:say('Группа ещё не подключена к проекту. Команда /bind.');return True
    if name == '/add':return _add(c, bound, message, rest.strip())
    if name == '/roles':say(roles_text(c, bound, user));return True
    if name == '/events':
        rows = c.execute("SELECT * FROM calendar_event WHERE order_id=? AND status!='cancelled' AND day>=? ORDER BY day,start_time LIMIT 10", (bound['order_id'], _today(bound['tz']))).fetchall()
        say('\n\n'.join(('✅ ' if r['status'] == 'confirmed' else '❔ предварительно · ') + describe(r) for r in rows) or 'Ближайших событий нет.')
        return True
    if projects.access_level(c, actor, bound['order_id']) not in ('owner', 'manager'):say('Это может сделать владелец или менеджер проекта.');return True
    if name == '/unbind':
        c.execute('UPDATE tg_chat SET active=0 WHERE chat_id=?', (chat['id'],));say('Больше не веду эту группу. Сохранённое осталось в проекте.')
    else:
        try:ZoneInfo(rest.strip());ok = bool(rest.strip())
        except Exception:ok = False
        if ok:c.execute('UPDATE tg_chat SET tz=? WHERE chat_id=?', (rest.strip(), chat['id']));say('Часовой пояс группы: ' + rest.strip())
        else:say('Не знаю такой пояс. Примеры: /tz Europe/Moscow, /tz Europe/Madrid, /tz America/Los_Angeles')
    return True

def _whisper(c, message, text):
    """An answer in the group that only the person who asked can see (Telegram «ephemeral message»). They are online: they have just written."""
    queue(c, message['chat']['id'], 'whisper', str(message['from']['id']), text=text, **({'message_thread_id': message['message_thread_id']} if message.get('is_topic_message') else {}))

def newer_note(c, tg_id, since, order=None):
    """A card or question about an event came after this moment, so plain words are for it. order: only of this project."""
    return bool(c.execute("SELECT 1 FROM sqlite_master WHERE name='private_note'").fetchone() and c.execute('SELECT 1 FROM private_note WHERE tg_id=? AND sent_at>? AND (? IS NULL OR chat_id IN (SELECT chat_id FROM tg_chat WHERE order_id=?))', (tg_id, since, order, order)).fetchone())

def is_card(c, message):
    """A reply to a card or to a question about an event, not just the next words."""
    replied = (message.get('reply_to_message') or {}).get('message_id')
    return bool(replied and c.execute("SELECT 1 FROM sqlite_master WHERE name='private_note'").fetchone() and c.execute('SELECT 1 FROM private_note WHERE tg_id=? AND message_id=?', ((message.get('from') or {}).get('id'), replied)).fetchone())

def private_message(c, message, order=None):
    """An answer to the bot in the private chat: text or voice, as a reply or simply next after the question. True when it was one."""
    user = message.get('from') or {};replied = (message.get('reply_to_message') or {}).get('message_id')
    if not (message.get('text') or message.get('voice')) or (message.get('text') or '').startswith('/'):return False
    if replied:note = c.execute('SELECT * FROM private_note WHERE tg_id=? AND message_id=?', (user.get('id'), replied)).fetchone()
    else:note = c.execute('SELECT * FROM private_note WHERE tg_id=? AND sent_at>? AND (? IS NULL OR chat_id IN (SELECT chat_id FROM tg_chat WHERE order_id=?)) ORDER BY message_id DESC LIMIT 1', (user.get('id'), (datetime.now(timezone.utc) - timedelta(hours=12)).isoformat(), order, order)).fetchone()
    bound = chat_row(c, note['chat_id']) if note else c.execute('SELECT * FROM tg_chat WHERE order_id=? AND active=1 ORDER BY bound_at DESC', (order,)).fetchone() if order else None
    if not bound or not can_confirm(c, user['id'], bound['order_id']):return False
    low = c.execute('SELECT MIN(tg_message_id) FROM tg_message WHERE chat_id=?', (bound['chat_id'],)).fetchone()[0] or 0
    number = min(low, 0) - 1  # own numbers, they never meet the numbers of the group
    _store(c, bound, {**message, 'message_id': number, 'is_topic_message': False, 'reply_to_message': {'message_id': note['message_id']} if note else {}}, edited=False)
    c.execute('UPDATE tg_message SET private=1 WHERE chat_id=? AND tg_message_id=?', (bound['chat_id'], number))
    return True

def roles_text(c, bound, asking=None):
    """Who is who for the bot. Telegram does not list members to a bot, so these are the people who wrote here."""
    wrote = {r['author_tg']: r['author_name'] for r in c.execute('SELECT author_tg,author_name FROM tg_message WHERE chat_id=? ORDER BY id', (bound['chat_id'],)) if r['author_tg']}
    if asking:wrote.setdefault(asking['id'], _name(asking))
    import people
    decides = 'подтверждает и меняет события'
    lines = []
    for ident, name in wrote.items():
        actor = _principal(c, ident);level = projects.access_level(c, actor, bound['order_id'])
        role = {'owner': 'владелец, ' + decides, 'manager': 'менеджер проекта, ' + decides, 'producer': 'продюсер, ' + decides}.get(level)
        if not role:role = 'роль не назначена, может писать и предлагать' if not actor else 'исполнитель, пишет и предлагает, решает менеджер' if actor['role'] == 'employee' else 'менеджер другого проекта, здесь не решает'
        does = people.names(c, ident, bound['order_id'])
        lines.append(f'• {name}: ' + (does + '. ' if does else '') + role)
    return 'Кто есть кто в этой группе:\n\n' + '\n'.join(lines) + '\n\nВ списке те, кто здесь уже писал.'

def _source(c, p):
    ids = json.loads(p['source'] or '[]')
    return c.execute('SELECT * FROM tg_message WHERE id=?', (ids[0],)).fetchone() if ids else None

def _proposer(c, p):
    """A line for the card when the words came from somebody who may not decide."""
    m = _source(c, p)
    return f"\n\nПредлагает: {m['author_name']}. Решаете вы." if m and not can_confirm(c, m['author_tg'], p['order_id']) else ''

def _add(c, bound, message, words):
    """The manual way when the model missed something: «/add съёмка завтра в 12», or /add in reply to a message."""
    about = message
    if not words and message.get('reply_to_message'):
        about = message['reply_to_message']
        kept = c.execute('SELECT text FROM tg_message WHERE chat_id=? AND tg_message_id=?', (bound['chat_id'], about['message_id'])).fetchone()
        words = kept['text'] if kept else about.get('text') or about.get('caption') or ''
    if not words:
        _whisper(c, message, 'Напишите, что добавить: «/add съёмка в понедельник в 12 на Китай-городе». Или отправьте /add ответом на сообщение с договорённостью.')
        return True
    _store(c, bound, {'message_id': message['message_id'], 'date': about.get('date') or message.get('date'), 'from': message['from'], 'text': 'Договорились: ' + words}, edited=False)
    c.execute("UPDATE tg_message SET received_at='' WHERE chat_id=? AND tg_message_id=?", (bound['chat_id'], message['message_id']))  # read it now, without a pause
    return True

def _topic(c, chat_id, m):
    """Remember the name of a forum topic. Telegram tells it when the topic is made or renamed, and in the first message each message of the topic points to."""
    root = m.get('reply_to_message') or {};thread = m.get('message_thread_id')
    name = next((x['name'] for x in (m.get('forum_topic_edited'), m.get('forum_topic_created')) if x and x.get('name')), None)
    seen = not name and (root.get('forum_topic_created') or {}).get('name')
    if thread and name:c.execute('INSERT INTO tg_topic VALUES(?,?,?) ON CONFLICT(chat_id,thread_id) DO UPDATE SET name=excluded.name', (chat_id, thread, name[:128]))
    elif thread and seen:c.execute('INSERT OR IGNORE INTO tg_topic VALUES(?,?,?)', (chat_id, thread, seen[:128]))  # the name it was made with; a later one is better

def _store(c, bound, m, edited):
    if m.get('sender_tag'):
        import people
        people.remember_tag(c, m['from']['id'], m['sender_tag'])
    _topic(c, bound['chat_id'], m)
    kind, file, text = 'text', {}, m.get('text') or m.get('caption') or ''
    for name, label in (('voice', 'voice'), ('video_note', 'voice'), ('audio', 'voice'), ('photo', 'photo'), ('video', 'video'), ('document', 'document')):
        if m.get(name):
            kind, file = label, m[name][-1] if name == 'photo' else m[name];break
    if m.get('location'):
        kind = 'location';venue = m.get('venue') or {}
        text = ' '.join(x for x in (venue.get('title'), venue.get('address'), f"{m['location'].get('latitude')},{m['location'].get('longitude')}") if x)
    if kind == 'text' and not text:return  # stickers, service messages
    text = text[:8000];sent = datetime.fromtimestamp(m.get('date') or 0, timezone.utc).isoformat()
    if edited:
        old = c.execute('SELECT * FROM tg_message WHERE chat_id=? AND tg_message_id=?', (bound['chat_id'], m['message_id'])).fetchone()
        if old and kind != 'voice' and old['text'] != text:
            fresh = (datetime.now(timezone.utc) - datetime.fromisoformat(old['sent_at'])) < timedelta(hours=1)
            c.execute('UPDATE tg_message SET text=?,edited=1,analyzed=CASE WHEN ? THEN 0 ELSE analyzed END,received_at=? WHERE id=?', (text, int(fresh), core.now(), old['id']))
        return
    stt = ''
    if kind == 'voice':stt = 'toobig' if (file.get('file_size') or 0) > MAX_VOICE else 'queued'
    c.execute('''INSERT OR IGNORE INTO tg_message(chat_id,tg_message_id,order_id,author_tg,author_name,kind,text,file_id,duration,reply_to,sent_at,received_at,stt,analyzed,thread_id)
      VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
              (bound['chat_id'], m['message_id'], bound['order_id'], m['from']['id'], _name(m['from']), kind, text, str(file.get('file_id') or '')[:250], int(file.get('duration') or 0),
               None if 'forum_topic_created' in (m.get('reply_to_message') or {}) else (m.get('reply_to_message') or {}).get('message_id'), sent, core.now(), stt, int(not text and stt != 'queued'), m.get('message_thread_id') or 0 if m.get('is_topic_message') else 0))
    row = c.execute('SELECT id FROM tg_message WHERE chat_id=? AND tg_message_id=?', (bound['chat_id'], m['message_id'])).fetchone()
    if row and kind in ('text', 'document') and m['message_id'] > 0:
        import gear
        gear.notice(c, bound, row['id'], _name(m['from']), m.get('document'), text)


# ---------- events and proposals ----------

def _today(tz):return datetime.now(ZoneInfo(tz)).date().isoformat()

def when(e):
    d = date.fromisoformat(e['day'])
    text = f'{WEEKDAYS[d.weekday()]}, {d.day} {MONTHS[d.month - 1]}' + (f' {d.year}' if d.year != datetime.now().year else '')
    return text + (f", {e['start_time']}" + (f"–{e['end_time']}" if e['end_time'] else '') if e['start_time'] else ', время не названо')

def describe(e):
    lines = [f"{e['title']}", '📅 ' + when(e)]
    if e['place']:lines.append('📍 ' + e['place'])
    if e['format'] and FORMATS.get(e['format'], '') not in e['title'].lower():lines.append('🎬 ' + FORMATS.get(e['format'], e['format']))
    return '\n'.join(lines)

def _event(c, event_id):return c.execute('SELECT * FROM calendar_event WHERE id=?', (event_id,)).fetchone()

def _pending(c, event_id):return c.execute("SELECT * FROM proposal WHERE event_id=? AND status='pending'", (event_id,)).fetchone()

def _propose(c, event, chat_id, intent, payload, quote, source, model, supersedes=None):
    ident = core.uid();to = decider(c, event['order_id'], chat_id) or chat_id
    c.execute('INSERT INTO proposal(id,order_id,chat_id,event_id,intent,payload,quote,source,supersedes_id,model,created_at,to_chat) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
              (ident, event['order_id'], chat_id, event['id'], intent, json.dumps(payload, ensure_ascii=False), quote[:500], json.dumps(source), supersedes, model, core.now(), to))
    queue(c, to, 'card', ident)
    return ident

def _retire(c, proposal_id, status):
    c.execute("UPDATE proposal SET status=?,decided_at=? WHERE id=? AND status='pending'", (status, core.now(), proposal_id))
    queue(c, _where(c.execute('SELECT * FROM proposal WHERE id=?', (proposal_id,)).fetchone()), 'edit', proposal_id)

def _apply(c, event_id, values, status=None):
    values = {k: v for k, v in values.items() if k in FIELDS}
    if status:values['status'] = status
    sets = ''.join(f'{k}=?,' for k in values)
    c.execute(f"UPDATE calendar_event SET {sets}version=version+1,updated_at=?,gcal='dirty',gcal_attempts=0 WHERE id=?", [*values.values(), core.now(), event_id])

def add_event(c, chat_id, order_id, values, quote='', source=(), model='', tz=DEFAULT_TZ):
    """An agreement was heard: it goes to the calendar at once as tentative, and a card asks to confirm it."""
    ident = core.uid()
    row = {'kind': 'other', 'title': '', 'day': '', 'start_time': '', 'end_time': '', 'place': '', 'format': '', **{k: v for k, v in values.items() if k in FIELDS}}
    c.execute("INSERT INTO calendar_event(id,order_id,kind,title,day,start_time,end_time,tz,place,format,status,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,'tentative',?,?)",
              (ident, order_id, row['kind'], row['title'] or KINDS[row['kind']], row['day'], row['start_time'], row['end_time'], tz, row['place'], row['format'], core.now(), core.now()))
    _propose(c, _event(c, ident), chat_id, 'create', row, quote, list(source), model)
    return ident

def change_event(c, chat_id, event_id, changes, quote='', source=(), model=''):
    """A correction. A tentative event changes at once; a confirmed one keeps its date until somebody confirms the change."""
    e, open_ = _event(c, event_id), _pending(c, event_id)
    waiting = json.loads(open_['payload']) if open_ and open_['intent'] == 'update' else {}
    base = {**{k: e[k] for k in FIELDS}, **waiting}
    changes = {k: v for k, v in changes.items() if k in FIELDS and v and v != base[k]}
    if 'start_time' in changes and 'end_time' not in changes and base['end_time'] and base['end_time'] <= changes['start_time']:changes['end_time'] = ''
    if not changes:return None
    if open_:_retire(c, open_['id'], 'corrected')
    supersedes = open_['id'] if open_ else None
    if e['status'] == 'tentative':
        _apply(c, event_id, changes);e = _event(c, event_id)
        return _propose(c, e, chat_id, 'create', {k: e[k] for k in FIELDS}, quote, list(source), model, supersedes)
    return _propose(c, e, chat_id, 'update', {**waiting, **changes}, quote, list(source), model, supersedes)

def cancel_event(c, chat_id, event_id, quote='', source=(), model=''):
    open_ = _pending(c, event_id)
    if open_ and open_['intent'] == 'cancel':return None
    if open_:_retire(c, open_['id'], 'corrected')
    return _propose(c, _event(c, event_id), chat_id, 'cancel', {}, quote, list(source), model, open_['id'] if open_ else None)

def decide(c, actor, proposal_id, yes, name=''):
    """Returns a short answer for the person who pressed."""
    p = c.execute('SELECT * FROM proposal WHERE id=?', (proposal_id,)).fetchone()
    if not p:raise ValueError('Предложение не найдено')
    if projects.access_level(c, actor, p['order_id']) not in CONFIRMERS:raise PermissionError('Подтверждает владелец, менеджер или продюсер проекта')
    done = c.execute("UPDATE proposal SET status=?,decided_at=?,decided_by=?,decided_name=? WHERE id=? AND status='pending'",
                     ('confirmed' if yes else 'rejected', core.now(), actor['id'], (name or actor.get('username') or '')[:80], proposal_id))
    if not done.rowcount:raise ValueError('Событие уже поправили, смотрите новую карточку' if p['status'] == 'corrected' else 'По этой карточке уже есть решение')
    queue(c, _where(p), 'edit', proposal_id)
    said = _source(c, p)
    if yes and said and not said['private'] and p['to_chat'] != p['chat_id']:queue(c, p['chat_id'], 'react', str(said['tg_message_id']), reaction=[{'type': 'emoji', 'emoji': '✍'}])  # «written down», without a message
    e = _event(c, p['event_id'])
    if p['intent'] == 'create':
        _apply(c, e['id'], {}, 'confirmed' if yes else 'cancelled')
        if yes and e['kind'] == 'shoot':
            import gear
            _ask_city(c, p['chat_id'], p['order_id']);gear.shoot_appeared(c, p['order_id'])
        return 'Подтверждено' if yes else 'Убрано из календаря'
    if p['intent'] == 'update':
        if yes:_apply(c, e['id'], json.loads(p['payload']))
        return 'Изменено' if yes else 'Оставили как было'
    if yes:_apply(c, e['id'], {}, 'cancelled');return 'Событие отменено'
    if e['status'] == 'tentative':_propose(c, e, p['chat_id'], 'create', {k: e[k] for k in FIELDS}, p['quote'], json.loads(p['source']), p['model'], p['id'])
    return 'Событие остаётся'

def _callback(c, query):
    user, message = query.get('from') or {}, query.get('message') or {}
    chat, parts = message.get('chat') or {}, str(query.get('data') or '').split(':')
    if parts[0] not in ('ag', 'gl') or len(parts) < 2 or user.get('is_bot'):return 'Кнопка недоступна.'
    actor = _principal(c, user.get('id'))
    if not actor:return 'Сначала привяжите Telegram в своём кабинете RENN Prod.'
    try:
        if parts[0] == 'gl':
            import gear
            return gear.press(c, actor, message, parts) if len(parts) >= 3 else 'Кнопка недоступна.'
        if parts[1] in ('b', 'new'):
            if actor['role'] not in ('owner', 'manager'):return 'Подключить группу может владелец или менеджер.'
            group = parts[-1] if len(parts) == (3 if parts[1] == 'new' else 4) else ''
            if group:
                seen = c.execute('SELECT chat_id,title FROM tg_group_seen WHERE chat_id=?', (int(group),)).fetchone() if c.execute("SELECT 1 FROM sqlite_master WHERE name='tg_group_seen'").fetchone() else None
                if not seen:return 'Меня нет в этой группе.'
                here, chat = chat, {'id': seen['chat_id'], 'title': seen['title']}
            else:here = chat
            if parts[1] == 'new' and chat_row(c, chat['id']):return 'Группа уже подключена. Другой проект можно выбрать через /bind.'
            text = bind(c, actor, chat, parts[2] if parts[1] == 'b' else _new_project(c, actor, chat))
            queue(c, here['id'], 'replace', str(message.get('message_id')), text=text)
            return 'Готово'
        if parts[1] == 'c' and len(parts) == 4 and parts[3].isdigit() and int(parts[3]) < len(CITIES):
            if projects.access_level(c, actor, parts[2]) not in ('owner', 'manager'):return 'Город выбирает владелец или менеджер проекта.'
            city = CITIES[int(parts[3])]
            c.execute('UPDATE orders SET city=? WHERE id=?', (city, parts[2]))
            queue(c, chat['id'], 'replace', str(message.get('message_id')), text=f'Город проекта: {city}. Цены в смете считаю по нему.')
            return 'Записал: ' + city
        if parts[1] in ('y', 'n') and len(parts) == 3:
            row = c.execute('SELECT * FROM proposal WHERE id=?', (parts[2],)).fetchone()
            if not row or _where(row) != chat.get('id'):return 'Карточка из другого чата.'
            return decide(c, actor, parts[2], parts[1] == 'y', _name(user))
    except (ValueError, PermissionError) as e:return str(e)
    return 'Кнопка недоступна.'


# ---------- texts for Telegram ----------

def google_link(e):
    start, end = utc_span(e)
    stamp = (lambda d:d.strftime('%Y%m%dT%H%M%SZ')) if e['start_time'] else (lambda d:d.strftime('%Y%m%d'))
    return 'https://calendar.google.com/calendar/render?' + urlencode({'action': 'TEMPLATE', 'text': e['title'], 'dates': stamp(start) + '/' + stamp(end), 'location': e['place']})

def utc_span(e):
    """(start, end). Whole days when the time is not known. Without an agreed end a shoot takes 4 hours in the calendar, the rest 1 hour."""
    day = date.fromisoformat(e['day'])
    if not e['start_time']:return day, day + timedelta(days=1)
    zone = ZoneInfo(e['tz']);at = lambda t:datetime.combine(day, datetime.strptime(t, '%H:%M').time(), zone).astimezone(timezone.utc)
    start = at(e['start_time'])
    if e['end_time'] and e['end_time'] <= e['start_time']:return start, at(e['end_time']) + timedelta(days=1)  # «с 22 до 2»
    return start, at(e['end_time']) if e['end_time'] else start + timedelta(hours=4 if e['kind'] == 'shoot' else 1)

def card(c, p):
    """(text, keyboard) of a proposal in its present state. In the private chat it says which group it is about and leads to the message there."""
    text, keyboard = _card(c, p)
    if _where(p) == p['chat_id']:return text, keyboard
    m = _source(c, p)
    if m and not m['private'] and str(p['chat_id']).startswith('-100') and p['status'] == 'pending':keyboard = keyboard + [[{'text': 'Открыть в группе', 'url': f"https://t.me/c/{str(p['chat_id'])[4:]}/{m['tg_message_id']}"}]]
    return _from_group(c, p['chat_id']) + text, keyboard

def _card(c, p):
    e = _event(c, p['event_id']);who = p['decided_name'] or 'менеджер'
    shown = {**dict(e), **(json.loads(p['payload']) if p['intent'] in ('create', 'update') else {})}
    quote = f"\n\nИз разговора: «{p['quote']}»" if p['quote'] else ''
    if p['status'] == 'corrected':return 'Исправлено, новая карточка ниже.\n\n' + describe(shown), []
    if p['status'] == 'confirmed':
        if p['intent'] == 'cancel':return f'✖️ Отменено · {who}\n\n' + describe(shown), []
        import kits
        gear = kits.gear_text(c, e)
        return f"✅ {'Подтверждено' if p['intent'] == 'create' else 'Изменено'} · {who}\n\n" + describe(shown) + (f'\n\nТехника, черновик:\n{gear}' if gear else ''), [[{'text': 'Добавить в свой Google Календарь', 'url': google_link(shown)}]]
    if p['status'] == 'rejected':
        return {'create': f'✖️ Убрано из календаря · {who}', 'update': f'Оставили как было · {who}', 'cancel': f'Событие остаётся · {who}'}[p['intent']] + '\n\n' + describe(e), []
    hint = '\n\nНеверно? Ответьте на это сообщение голосом или текстом, как правильно.'
    buttons = lambda yes, no:[[{'text': yes, 'callback_data': 'ag:y:' + p['id']}, {'text': no, 'callback_data': 'ag:n:' + p['id']}]]
    if p['intent'] == 'create':
        title = 'Исправил в календаре. Теперь верно?' if p['supersedes_id'] else 'Добавил в календарь, пока предварительно. Подтвердите:'
        return title + '\n\n' + describe(shown) + quote + hint, buttons('✅ Подтвердить', '✖️ Убрать')
    if p['intent'] == 'update':return 'Меняем подтверждённое событие?\n\nБыло: ' + when(e) + (f", {e['place']}" if e['place'] else '') + '\n\nСтанет:\n' + describe(shown) + quote + _proposer(c, p) + hint, buttons('✅ Изменить', 'Оставить как было')
    return 'Отменяем событие?\n\n' + describe(e) + quote + _proposer(c, p), buttons('✖️ Отменить событие', 'Оставить')


# ---------- the website ----------

def _visible(c, actor):
    if not actor or actor.get('role') not in ('owner', 'manager'):raise PermissionError('Нет доступа')
    return {p['id']: p['title'] for p in projects.listing(c, actor)}

def _reads_chat(c, actor, order_id):
    import shoots
    return shoots.can_read_chat(c, projects.access_level(c, actor, order_id), order_id)

def calendar(c, actor, since=None):
    schema(c);names = _visible(c, actor)
    since = date.fromisoformat(since).isoformat() if since else (date.today() - timedelta(days=1)).isoformat()
    out = []
    for e in c.execute("SELECT * FROM calendar_event WHERE status!='cancelled' AND day>=? ORDER BY day,start_time LIMIT 500", (since,)):
        if e['order_id'] not in names:continue
        p = _pending(c, e['id'])
        waiting = None
        if p:
            after = {**dict(e), **json.loads(p['payload'])} if p['intent'] == 'update' else None
            waiting = {'id': p['id'], 'intent': p['intent'], 'quote': p['quote'], 'after': ({'when': when(after), 'place': after['place']} if after else None)}
        out.append({'id': e['id'], 'project': names[e['order_id']], 'order_id': e['order_id'], 'kind': KINDS[e['kind']], 'title': e['title'], 'day': e['day'], 'when': when(e),
                    'start': e['start_time'], 'end': e['end_time'], 'tz': e['tz'], 'place': e['place'], 'format': FORMATS.get(e['format'], ''), 'status': e['status'], 'waiting': waiting, 'kit': e['kind'] == 'shoot' and projects.access_level(c, actor, e['order_id']) in ('owner', 'manager'), 'google': google_link(e)})
    chats = [dict(r, project=names[r['order_id']]) for r in c.execute('SELECT chat_id,order_id,title,tz FROM tg_chat WHERE active=1 ORDER BY title') if r['order_id'] in names and _reads_chat(c, actor, r['order_id'])]
    return {'events': out, 'chats': chats}

def transcript(c, actor, chat_id, before=None):
    schema(c);names = _visible(c, actor)
    chat = c.execute('SELECT * FROM tg_chat WHERE chat_id=?', (chat_id,)).fetchone()
    if not chat or chat['order_id'] not in names or not _reads_chat(c, actor, chat['order_id']):raise PermissionError('Нет доступа к этой переписке')
    rows = c.execute('SELECT * FROM tg_message WHERE chat_id=? AND order_id=? AND private=0 AND id<? ORDER BY id DESC LIMIT 100', (chat_id, chat['order_id'], int(before or 2 ** 62))).fetchall()
    zone = ZoneInfo(chat['tz'])
    return {'title': chat['title'], 'messages': [{'id': r['id'], 'author': r['author_name'], 'kind': r['kind'], 'text': r['text'], 'stt': r['stt'], 'duration': r['duration'],
            'at': datetime.fromisoformat(r['sent_at']).astimezone(zone).strftime('%d.%m %H:%M'), 'edited': bool(r['edited'])} for r in reversed(rows)]}
