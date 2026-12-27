"""Topics in the private chat with the bot: «Анкета» first, then one for each project of the person. Works only while «Threaded Mode» is on in @BotFather; otherwise everything comes to the common chat as before.
Telegram gives bots no archive and no closing of topics in private chats, so a finished project gets the icon of a folder and nothing is written there any more.
The icon says what the project is, the circle in the name says how it stands for this very person."""
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import bot, brand, chats, core, people, projects

FORM = ''             # «order» of the questionnaire topic
QUIET_DAYS = 14       # silence after the last shoot that sends a project to the archive
SAMPLES = ('simple', 'crew', 'unknown')  # the examples that core.py puts into a new database
LATE_DAYS = 7         # a passed deadline is red for a week, then it is history
AT_ONCE = 5           # new topics in one round
_checked = {'at': 0.0, 'on': False}


def schema(c):
    c.execute("CREATE TABLE IF NOT EXISTS private_topic(tg_id INTEGER NOT NULL,order_id TEXT NOT NULL,thread_id INTEGER NOT NULL,name TEXT NOT NULL,tried_at TEXT NOT NULL,PRIMARY KEY(tg_id,order_id))")
    chats._columns(c, 'private_topic', icon="TEXT NOT NULL DEFAULT ''")  # what is set now, so that Telegram is asked only about a change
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
    return (r['title'] or 'Проект')[:120] if r else None

def _table(c, name):return c.execute('SELECT 1 FROM sqlite_master WHERE name=?', (name,)).fetchone()

def _icon(c, order_id):
    if order_id == FORM:return 'form'
    if archived(c, order_id):return 'archive'
    chosen = c.execute('SELECT look FROM project_look WHERE order_id=?', (order_id,)).fetchone() if _table(c, 'project_look') else None
    if chosen:return chosen['look']
    r = c.execute('SELECT title,kind FROM orders WHERE id=?', (order_id,)).fetchone()
    if r['kind'] in ('edit', 'generate'):return 'edit'
    talk = 'подкаст' in (r['title'] or '').lower() or c.execute("SELECT 1 FROM calendar_event WHERE order_id=? AND format='podcast' AND status!='cancelled'", (order_id,)).fetchone()
    return 'podcast' if talk else 'shoot'

def _circle(c, tg_id, order_id):
    """🔴 waits for this person for more than a day, or the deadline has passed; 🟡 waits for this person; 🔵 no date agreed yet; 🟢 all is well."""
    since = [r[0] for r in c.execute("SELECT created_at FROM proposal WHERE order_id=? AND status='pending' AND to_chat=?", (order_id, tg_id))]
    if _table(c, 'shoot_ask'):since += [r[0] for r in c.execute("SELECT asked_at FROM shoot_ask WHERE order_id=? AND tg_id=? AND status='asked'", (order_id, tg_id))]
    if _table(c, 'team_question'):since += [r[0] for r in c.execute("SELECT at FROM team_question WHERE order_id=? AND to_tg=? AND status IN ('asked','answering')", (order_id, tg_id))]
    tz = c.execute('SELECT tz FROM tg_chat WHERE order_id=? AND active=1', (order_id,)).fetchone();today = datetime.now(ZoneInfo(tz['tz'] if tz else chats.DEFAULT_TZ)).date()
    passed = c.execute("SELECT 1 FROM calendar_event WHERE order_id=? AND kind='deadline' AND status='confirmed' AND day<? AND day>=?", (order_id, today.isoformat(), (today - timedelta(days=LATE_DAYS)).isoformat())).fetchone()
    if passed or since and min(since) < (datetime.now(timezone.utc) - timedelta(days=1)).isoformat():return '🔴'
    if since:return '🟡'
    return '🟢' if c.execute("SELECT 1 FROM calendar_event WHERE order_id=? AND status='confirmed'", (order_id,)).fetchone() else '🔵'

def _label(c, tg_id, order_id):
    """The name in the list of topics."""
    name = _title(c, order_id)
    return name if not name or order_id == FORM or archived(c, order_id) else f'{_circle(c, tg_id, order_id)} {name}'

def _hello(c, tg_id, order_id):
    if order_id == FORM:
        chats.queue(c, tg_id, 'text', text='Здесь ваша анкета и всё, что не про один проект. Профессия, город и ставка: кнопки «Ещё», «Обо мне». Для каждого проекта будет свой топик.', _order=FORM)
        people.schema(c)
        if not c.execute("SELECT 1 FROM person_role WHERE telegram_id=? AND order_id=''", (tg_id,)).fetchone():
            import form
            if not form.state(c, tg_id)[0]:form.begin(c, tg_id)
        return
    import team
    level = projects.access_level(c, chats._principal(c, tg_id), order_id);does = people.names(c, tg_id, order_id)
    who = ', '.join(dict.fromkeys(x for x in (projects.LABELS.get(level), does) if x)) or 'пока не указана'
    ahead = c.execute("SELECT * FROM calendar_event WHERE order_id=? AND status='confirmed' AND day>=? ORDER BY day,start_time LIMIT 3", (order_id, datetime.now(timezone.utc).date().isoformat())).fetchall()
    text = f'Проект «{_title(c, order_id)}».\nВаша роль здесь: {who}. Другая роль в этом проекте: /role\n\n' + ('Ближайшее:\n' + '\n\n'.join(chats.describe(e) for e in ahead) + '\n\n' if ahead else '') + 'Сюда приходят вопросы и карточки только по этому проекту. Отвечайте здесь обычным текстом.'
    chats.queue(c, tg_id, 'text', text=text + ('\n\nЗавершить проект и убрать в архив: /done' if level in ('owner', 'manager') else ''), _order=order_id,
                **({'reply_markup': {'inline_keyboard': [[{'text': t, 'callback_data': d} for t, d in row] for row in team.buttons(order_id)]}} if level in ('owner', 'manager') else {}))

def ensure(tg_id, order_id):
    """The topic, made now if there is none. Only worker.py calls it, so two are never made. None: write to the common chat."""
    if order_id is None or order_id in SAMPLES or tg_id <= 0 or not enabled():return None
    with core.connect() as c:
        schema(c);found = thread(c, tg_id, order_id)
        if found:return found
        r = c.execute('SELECT tried_at FROM private_topic WHERE tg_id=? AND order_id=?', (tg_id, order_id)).fetchone();name = _label(c, tg_id, order_id);icon = _icon(c, order_id) if name else ''
    if not name or r and r['tried_at'] > (datetime.now(timezone.utc) - timedelta(days=1)).isoformat():return None
    try:made = int(bot.call('createForumTopic', {'chat_id': tg_id, 'name': name, **brand.topic_look(icon)})['message_thread_id'])
    except Exception as e:
        if getattr(e, 'code', None) not in (400, 403):raise
        made = 0  # this person has never opened the bot, try again tomorrow
    with core.connect() as c:
        c.execute('INSERT OR REPLACE INTO private_topic(tg_id,order_id,thread_id,name,tried_at,icon) VALUES(?,?,?,?,?,?)', (tg_id, order_id, made, name, core.now(), icon))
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
        changed = [(r, name, icon) for r in have.values() if r['thread_id'] and (name := _label(c, r['tg_id'], r['order_id'])) and (name, icon := _icon(c, r['order_id'])) != (r['name'], r['icon'])]
    made = 0
    for tg, o in wanted:
        if made < AT_ONCE and ensure(tg, o):made += 1
    for r, name, icon in changed[:AT_ONCE]:
        picture = brand.topic_look(icon).get('icon_custom_emoji_id') if icon != r['icon'] else None
        try:bot.call('editForumTopic', {'chat_id': r['tg_id'], 'message_thread_id': r['thread_id'], 'name': name, **({'icon_custom_emoji_id': picture} if picture else {})})
        except Exception as e:
            if getattr(e, 'code', None) not in (400, 403):raise
        with core.connect() as c:c.execute('UPDATE private_topic SET name=?,icon=? WHERE tg_id=? AND order_id=?', (name, icon, r['tg_id'], r['order_id']))
    return bool(made)
