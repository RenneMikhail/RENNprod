"""Topics in the private chat with the bot: «Анкета» first, then one for each project of the person. Works only while «Threaded Mode» is on in @BotFather; otherwise everything comes to the common chat as before.
Telegram gives bots no archive and no closing of topics in private chats, so a finished project is renamed and nothing is written there any more."""
import time
from datetime import datetime, timedelta, timezone
import bot, brand, chats, core, people, projects

FORM = ''             # «order» of the questionnaire topic
QUIET_DAYS = 14       # silence after the last shoot that sends a project to the archive
SAMPLES = ('simple', 'crew', 'unknown')  # the examples that core.py puts into a new database
AT_ONCE = 5           # new topics in one round
_checked = {'at': 0.0, 'on': False}


def schema(c):
    c.execute("CREATE TABLE IF NOT EXISTS private_topic(tg_id INTEGER NOT NULL,order_id TEXT NOT NULL,thread_id INTEGER NOT NULL,name TEXT NOT NULL,tried_at TEXT NOT NULL,PRIMARY KEY(tg_id,order_id))")
    c.execute('CREATE TABLE IF NOT EXISTS project_archive(order_id TEXT PRIMARY KEY,at TEXT NOT NULL)')

def _ready(c):return c.execute("SELECT 1 FROM sqlite_master WHERE name='private_topic'").fetchone()

def enabled():
    """Asked once a minute: the switch in @BotFather may be moved at any time."""
    if time.monotonic() - _checked['at'] > 60 or not _checked['at']:
        me = bot.call('getMe');_checked.update(at=time.monotonic(), on=bool(isinstance(me, dict) and me.get('has_topics_enabled')))
    return _checked['on']

def thread(c, tg_id, order_id):
    """The topic of a project in a private chat, or None."""
    r = c.execute('SELECT thread_id FROM private_topic WHERE tg_id=? AND order_id=? AND thread_id>0', (tg_id, order_id)).fetchone() if order_id is not None and _ready(c) else None
    return r['thread_id'] if r else None

def order_of(c, message):
    """The project of the topic where a private message was written: its id, FORM for the questionnaire, None outside the topics."""
    if not message.get('is_topic_message') or not _ready(c):return None
    r = c.execute('SELECT order_id FROM private_topic WHERE tg_id=? AND thread_id=?', (message['chat']['id'], message.get('message_thread_id'))).fetchone()
    return r['order_id'] if r else None

def lost(c, tg_id, thread_id):
    """The person deleted the topic: it is made again when there is something to say."""
    c.execute('DELETE FROM private_topic WHERE tg_id=? AND thread_id=?', (tg_id, thread_id))

def archived(c, order_id):return bool(_ready(c) and c.execute('SELECT 1 FROM project_archive WHERE order_id=?', (order_id,)).fetchone())

def set_archived(c, actor, order_id, yes):
    if projects.access_level(c, actor, order_id) not in ('owner', 'manager'):return 'Завершить или вернуть проект может его менеджер.'
    if yes:c.execute('INSERT OR IGNORE INTO project_archive VALUES(?,?)', (order_id, core.now()));return 'Проект в архиве. Переписка остаётся здесь. Вернуть проект: /open'
    c.execute('DELETE FROM project_archive WHERE order_id=?', (order_id,));return 'Проект снова в работе.'

def reopen(c, order_id):
    """Something new has happened in an archived project."""
    if _ready(c):c.execute('DELETE FROM project_archive WHERE order_id=?', (order_id,))

def _members(c, order):
    """Who gets a topic of this project: those who run or watch it, those hired for it, those who write in its group."""
    out = {r['telegram_id'] for r in c.execute('SELECT telegram_id FROM telegram_account') if projects.access_level(c, chats._principal(c, r['telegram_id']), order)} if c.execute("SELECT 1 FROM sqlite_master WHERE name='telegram_account'").fetchone() else set()
    out |= {r[0] for r in c.execute('SELECT s.telegram_id FROM assignment a JOIN role_slot r ON r.id=a.slot_id JOIN specialist s ON s.id=a.specialist_id WHERE r.order_id=? AND s.telegram_id IS NOT NULL', (order,))}
    known = {r[0] for r in c.execute('SELECT telegram_id FROM specialist WHERE telegram_id IS NOT NULL')}
    return out | {r[0] for r in c.execute('SELECT DISTINCT author_tg FROM tg_message WHERE order_id=?', (order,)) if r[0] in known}

def _archive_old(c):
    border = datetime.now(timezone.utc) - timedelta(days=QUIET_DAYS)
    for o in c.execute('SELECT id,end FROM orders WHERE id NOT IN (SELECT order_id FROM project_archive)').fetchall():
        last = c.execute("SELECT MAX(day) FROM calendar_event WHERE order_id=? AND status!='cancelled'", (o['id'],)).fetchone()[0]
        if (last or str(o['end'] or '')[:10] or '9999') >= border.date().isoformat():continue
        if (c.execute('SELECT MAX(received_at) FROM tg_message WHERE order_id=?', (o['id'],)).fetchone()[0] or '') < border.isoformat():c.execute('INSERT OR IGNORE INTO project_archive VALUES(?,?)', (o['id'], core.now()))

def _title(c, order_id):
    if order_id == FORM:return 'Анкета'
    r = c.execute('SELECT title FROM orders WHERE id=?', (order_id,)).fetchone()
    return (('🗄 ' if archived(c, order_id) else '') + (r['title'] or 'Проект'))[:120] if r else None

def _hello(c, tg_id, order_id):
    if order_id == FORM:
        chats.queue(c, tg_id, 'text', text='Здесь ваша анкета: чем вы занимаетесь, город, техника, ставка. Изменить роль: /role. Заполнить анкету целиком: кнопка «Анкета». Для каждого проекта будет свой топик.', _order=FORM)
        people.schema(c)
        if not c.execute("SELECT 1 FROM person_role WHERE telegram_id=? AND order_id=''", (tg_id,)).fetchone():people.start(c, tg_id)
        return
    level = projects.access_level(c, chats._principal(c, tg_id), order_id);does = people.names(c, tg_id, order_id)
    who = ', '.join(x for x in (projects.LABELS.get(level), does) if x) or 'пока не указана'
    ahead = c.execute("SELECT * FROM calendar_event WHERE order_id=? AND status='confirmed' AND day>=? ORDER BY day,start_time LIMIT 3", (order_id, datetime.now(timezone.utc).date().isoformat())).fetchall()
    text = f'Проект «{_title(c, order_id)}».\nВаша роль здесь: {who}. Другая роль в этом проекте: /role\n\n' + ('Ближайшее:\n' + '\n\n'.join(chats.describe(e) for e in ahead) + '\n\n' if ahead else '') + 'Сюда приходят вопросы и карточки только по этому проекту. Отвечайте здесь обычным текстом.'
    chats.queue(c, tg_id, 'text', text=text + ('\n\nЗавершить проект и убрать в архив: /done' if level in ('owner', 'manager') else ''), _order=order_id)

def ensure(tg_id, order_id):
    """The topic, made now if there is none. Only worker.py calls it, so two are never made. None: write to the common chat."""
    if order_id is None or tg_id <= 0 or not enabled():return None
    with core.connect() as c:
        schema(c);found = thread(c, tg_id, order_id)
        if found:return found
        r = c.execute('SELECT tried_at FROM private_topic WHERE tg_id=? AND order_id=?', (tg_id, order_id)).fetchone();name = _title(c, order_id)
    if not name or r and r['tried_at'] > (datetime.now(timezone.utc) - timedelta(days=1)).isoformat():return None
    try:made = int(bot.call('createForumTopic', {'chat_id': tg_id, 'name': name, **brand.topic_look(order_id == FORM)})['message_thread_id'])
    except Exception as e:
        if getattr(e, 'code', None) not in (400, 403):raise
        made = 0  # this person has never opened the bot, try again tomorrow
    with core.connect() as c:
        c.execute('INSERT OR REPLACE INTO private_topic VALUES(?,?,?,?,?)', (tg_id, order_id, made, name, core.now()))
        if made:_hello(c, tg_id, order_id)
    return made or None

def step():
    """New projects get topics, renamed and archived ones get new names."""
    if not enabled():return False
    with core.connect() as c:
        schema(c);people.schema(c);_archive_old(c);wanted = []
        orders = [r['id'] for r in c.execute("SELECT id FROM orders WHERE id NOT IN (SELECT order_id FROM project_archive) AND (id IN (SELECT order_id FROM tg_chat WHERE active=1) OR end>=?) ORDER BY start", (core.now()[:10],)).fetchall() if r['id'] not in SAMPLES]
        members = {o: _members(c, o) for o in orders}
        have = {(r['tg_id'], r['order_id']): r for r in c.execute('SELECT * FROM private_topic').fetchall()}
        for tg in sorted(set().union(*members.values())):wanted += [(tg, o) for o in (FORM, *(o for o in orders if tg in members[o])) if (tg, o) not in have or not have[tg, o]['thread_id']]
        renamed = [(r, name) for r in have.values() if r['thread_id'] and (name := _title(c, r['order_id'])) and name != r['name']]
    made = 0
    for tg, o in wanted:
        if made < AT_ONCE and ensure(tg, o):made += 1
    for r, name in renamed[:AT_ONCE]:
        try:bot.call('editForumTopic', {'chat_id': r['tg_id'], 'message_thread_id': r['thread_id'], 'name': name})
        except Exception as e:
            if getattr(e, 'code', None) not in (400, 403):raise
        with core.connect() as c:c.execute('UPDATE private_topic SET name=? WHERE tg_id=? AND order_id=?', (name, r['tg_id'], r['order_id']))
    return bool(made)
