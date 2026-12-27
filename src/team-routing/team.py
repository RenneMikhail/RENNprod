"""A project made in the bot itself: the manager chooses what it is, gives it a name and invites people one by one with a link.
Each person sees only the topics of their own projects. Telegram lets nobody else into a private topic, so what one writes there the bot carries to the topics of the others.
Such a project has a «room»: a row of tg_chat with a number that no real group can have. For the calendar, the questions and the lists it is a group like any other, only nothing is ever sent to it.
A member is a person who has a line in the room, so joining writes one and leaving takes the author off."""
import hashlib, json, secrets, time
from datetime import datetime, timedelta, timezone
import answers, asks, chats, core, knowledge, people, projects, topics

LOOKS = {'shoot': 'Съёмка', 'podcast': 'Подкаст', 'edit': 'Монтаж'}
ROLES = ('camera', 'editor', 'sound', 'gaffer', 'director', 'producer')
LINK_DAYS = 7
MEDIA = ('voice', 'video_note', 'audio', 'photo', 'video', 'document', 'location')


def schema(c):
    c.execute('CREATE TABLE IF NOT EXISTS project_look(order_id TEXT PRIMARY KEY,look TEXT NOT NULL)')
    c.execute('CREATE TABLE IF NOT EXISTS project_draft(tg_id INTEGER PRIMARY KEY,look TEXT NOT NULL,at TEXT NOT NULL)')
    c.execute('CREATE TABLE IF NOT EXISTS project_invite(digest TEXT PRIMARY KEY,order_id TEXT NOT NULL,role TEXT NOT NULL,by_tg INTEGER NOT NULL,expires REAL NOT NULL,used INTEGER NOT NULL DEFAULT 0)')

def _boss(c, ident, order):return projects.access_level(c, chats._principal(c, ident), order) in ('owner', 'manager')

def _title(c, order):return (c.execute('SELECT title FROM orders WHERE id=?', (order,)).fetchone() or {'title': 'Проект'})['title']

def _say(c, ident, order, text, *rows):
    chats.queue(c, ident, 'text', text=text[:3900], _order=order, **({'reply_markup': {'inline_keyboard': [[{'text': t, 'callback_data': d} for t, d in row] for row in rows]}} if rows else {}))

def buttons(order):return [('Пригласить человека', 'tm:i:' + order)], [('Участники', 'tm:l:' + order)]


# ---------- the room ----------

def room(c, order):
    """The project's own chat in the bot, or None when the project lives in a Telegram group."""
    chat = c.execute('SELECT * FROM tg_chat WHERE order_id=? AND active=1 ORDER BY chat_id>? DESC LIMIT 1', (order, chats.ROOM)).fetchone() if order else None
    return chat if chat and chat['chat_id'] <= chats.ROOM else None

def _open(c, actor, order):
    """The chat where the members of the project are kept: its group, else a room, made now if there is none."""
    chat = c.execute('SELECT * FROM tg_chat WHERE order_id=? AND active=1 ORDER BY chat_id>? DESC LIMIT 1', (order, chats.ROOM)).fetchone()
    if chat:return chat
    ident = min(chats.ROOM, c.execute('SELECT MIN(chat_id) FROM tg_chat').fetchone()[0] or 0) - 1
    c.execute('INSERT INTO tg_chat(chat_id,order_id,title,tz,bound_by,bound_at,active) VALUES(?,?,?,?,?,?,1)', (ident, order, _title(c, order), chats.DEFAULT_TZ, actor['id'], core.now()))
    return chats.chat_row(c, ident)

def _join(c, chat, ident, name):
    if c.execute('SELECT 1 FROM tg_message WHERE chat_id=? AND author_tg=? AND private=0', (chat['chat_id'], ident)).fetchone():return
    low = min(0, c.execute('SELECT MIN(tg_message_id) FROM tg_message WHERE chat_id=?', (chat['chat_id'],)).fetchone()[0] or 0) - 1
    c.execute("INSERT INTO tg_message(chat_id,tg_message_id,order_id,author_tg,author_name,kind,text,sent_at,received_at,analyzed) VALUES(?,?,?,?,?,'text','Теперь в проекте.',?,?,1)", (chat['chat_id'], low, chat['order_id'], ident, name[:80], core.now(), core.now()))

def _people(c, order):
    """[(telegram id, name)] of those who are in the project and do not run it."""
    rows = c.execute('SELECT author_tg,author_name FROM tg_message WHERE id IN (SELECT MAX(id) FROM tg_message WHERE order_id=? AND private=0 AND author_tg>0 GROUP BY author_tg) ORDER BY id', (order,)).fetchall()
    return [(r['author_tg'], r['author_name']) for r in rows if not _boss(c, r['author_tg'], order)]

def moved(c, order, chat):
    """A real group was connected: the people of the room stay in the project, the talk goes on in the group."""
    old = c.execute('SELECT * FROM tg_chat WHERE order_id=? AND active=1 AND chat_id<=?', (order, chats.ROOM)).fetchone()
    if not old:return
    for r in c.execute('SELECT author_tg,MAX(author_name) AS name FROM tg_message WHERE chat_id=? AND author_tg>0 GROUP BY author_tg', (old['chat_id'],)).fetchall():_join(c, chat, r['author_tg'], r['name'])
    c.execute('UPDATE tg_chat SET active=0 WHERE chat_id=?', (old['chat_id'],))


# ---------- a new project ----------

def new(c, ident):
    schema(c)
    if not projects._can_manage_projects(chats._principal(c, ident)):return 'Создать проект может владелец или менеджер.'
    return {'text': 'Что за проект?', 'reply_markup': {'inline_keyboard': [[{'text': name, 'callback_data': 'tm:k:' + look} for look, name in LOOKS.items()]]}}

def typed(c, ident, text, name=''):
    """The name of the new project. None when nobody asked for it."""
    schema(c);d = c.execute('SELECT * FROM project_draft WHERE tg_id=?', (ident,)).fetchone()
    if not d:return None
    c.execute('DELETE FROM project_draft WHERE tg_id=?', (ident,))
    if d['at'] < (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat():return None
    actor = chats._principal(c, ident);title = ' '.join(text.split())
    if not projects._can_manage_projects(actor):return 'Создать проект может владелец или менеджер.'
    if len(title) > 100:
        c.execute('INSERT INTO project_draft VALUES(?,?,?)', (ident, d['look'], core.now()));return 'Название длинное. Напишите короче, до 100 символов.'
    start = datetime.now(timezone.utc);date = lambda x:x.strftime('%Y-%m-%dT%H:%M')
    order = projects.create(c, actor, {'title': title, 'kind': 'edit' if d['look'] == 'edit' else 'shoot', 'city': chats.NO_CITY, 'timezone': 'UTC', 'start': date(start), 'end': date(start + timedelta(days=90))})['order_id']
    c.execute('INSERT INTO project_look VALUES(?,?)', (order, d['look']));_join(c, _open(c, actor, order), ident, name or actor.get('username') or 'Менеджер')
    return f'Проект «{title}» создан. Сейчас появится его топик, людей приглашайте оттуда.'


# ---------- invitations ----------

def _digest(code):return hashlib.sha256(code.encode()).hexdigest()

def _invite(c, ident, order, role):
    me = c.execute("SELECT value FROM bot_meta WHERE key='username'").fetchone()
    if not me:return 'Бот ещё запускается, нажмите через минуту.'
    code = secrets.token_urlsafe(24);c.execute('INSERT INTO project_invite VALUES(?,?,?,?,?,0)', (_digest(code), order, role, ident, time.time() + LINK_DAYS * 86400))
    _say(c, ident, order, f"Перешлите следующее сообщение человеку. Ссылка для одного человека, действует {LINK_DAYS} дней.")
    _say(c, ident, order, f"Приглашаю в проект «{_title(c, order)}»" + (f", роль: {people.short(role).lower()}" if role else '') + f".\nОткройте ссылку и нажмите «Старт»:\nhttps://t.me/{me['value']}?start={code}")
    return 'Ссылка готова'

def known(c, code):
    schema(c);return c.execute('SELECT 1 FROM project_invite WHERE digest=?', (_digest(code),)).fetchone() is not None

def accept(c, user, code):
    """The link gives one project and nothing else: no account, no rights, no other projects."""
    ident = user['id'];r = c.execute('SELECT * FROM project_invite WHERE digest=?', (_digest(code),)).fetchone()
    if not r or r['used'] or r['expires'] < time.time() or not c.execute('SELECT 1 FROM orders WHERE id=?', (r['order_id'],)).fetchone():return 'Эта ссылка уже не действует. Попросите новую.'
    order, title = r['order_id'], _title(c, r['order_id'])
    if _boss(c, ident, order):return f'Вы ведёте проект «{title}». Перешлите ссылку тому, кого приглашаете.'
    inviter = chats._principal(c, r['by_tg'])
    if projects.access_level(c, inviter, order) not in ('owner', 'manager'):return 'Эта ссылка уже не действует. Попросите новую.'
    name = chats._name(user);people.schema(c)
    if not c.execute('SELECT 1 FROM specialist WHERE telegram_id=?', (ident,)).fetchone():
        c.execute('INSERT INTO specialist(id,name,profile,verified,telegram_id,created_at) VALUES(?,?,?,0,?,?)', (core.uid(), name, json.dumps({'name': name, 'telegram': '@' + user['username'] if user.get('username') else ''}, ensure_ascii=False), ident, core.now()))
    c.execute('UPDATE project_invite SET used=1 WHERE digest=?', (r['digest'],));_join(c, _open(c, inviter, order), ident, name)
    if r['role']:
        people._set(c, ident, 'confirmed', [r['role']], order=order)
        if not c.execute("SELECT 1 FROM person_role WHERE telegram_id=? AND order_id=''", (ident,)).fetchone():people._set(c, ident, 'confirmed', [r['role']])
    does = people.names(c, ident, order);_say(c, r['by_tg'], order, f"{name} теперь в проекте{', ' + does if does else ''}.")
    return f'Вы в проекте «{title}»' + (f', роль: {does}' if does else '') + '.\n\nСейчас появится топик проекта, пишите туда. Сообщения и расшифровку голосовых я сохраняю, их видят участники проекта и студия. Другие проекты вам не видны.'

def _remove(c, order, ident):
    c.execute('UPDATE tg_message SET author_tg=0 WHERE order_id=? AND author_tg=?', (order, ident))
    c.execute('DELETE FROM person_role WHERE telegram_id=? AND order_id=?', (ident, order))
    if asks._ready(c):c.execute("UPDATE shoot_ask SET status='dropped' WHERE order_id=? AND tg_id=? AND status IN ('asked','later')", (order, ident))
    if ident in topics._members(c, order):return 'Человек назначен на роль на сайте. Снимите назначение там.'
    if topics._ready(c):c.execute('DELETE FROM private_topic WHERE tg_id=? AND order_id=?', (ident, order))
    c.execute("UPDATE chat_outbox SET sent=-1 WHERE chat_id=? AND sent=0 AND payload LIKE ?", (ident, f'%"_order": "{order}"%'))
    _say(c, ident, topics.FORM, f'Вы больше не участвуете в проекте «{_title(c, order)}».');return 'Убрал из проекта'

def press(c, query):
    ident, message, parts = (query.get('from') or {}).get('id'), query.get('message') or {}, str(query.get('data')).split(':')
    if (message.get('chat') or {}).get('id') != ident:return 'Кнопка недоступна.'
    schema(c);people.schema(c);what, order = parts[1], parts[2] if len(parts) > 2 else ''
    if what == 'new':
        said = new(c, ident)
        if isinstance(said, str):return said
        chats.queue(c, ident, 'text', _order=topics.order_of(c, message), **said);return ''
    if what == 'k' and order in LOOKS:
        if not projects._can_manage_projects(chats._principal(c, ident)):return 'Создать проект может владелец или менеджер.'
        c.execute('INSERT OR REPLACE INTO project_draft VALUES(?,?,?)', (ident, order, core.now()))
        chats.queue(c, ident, 'replace', str(message.get('message_id')), text=f'{LOOKS[order]}. Как назвать проект? Напишите одним сообщением.');return 'Жду название'
    if what == 's':  # a question the bot has answered itself, still meant for everybody
        q = c.execute("SELECT * FROM team_question WHERE id=? AND tg_id=? AND status='known'", (order, ident)).fetchone();chat = room(c, q['order_id']) if q else None
        if not chat or ident not in topics._members(c, q['order_id']):return 'Уже отправлено.'
        c.execute("UPDATE team_question SET status='closed' WHERE id=?", (q['id'],));_carry(c, chat, {'from': query['from'], 'text': q['text'], 'message_id': 0, 'date': int(time.time())});return 'Отправил всем'
    if not c.execute('SELECT 1 FROM orders WHERE id=?', (order,)).fetchone() or not _boss(c, ident, order):return 'Это может менеджер проекта.'
    if what == 'i':
        keys = [(people.short(r), f'tm:r:{order}:{r}') for r in ROLES];_say(c, ident, order, 'Кем человек будет в этом проекте?', *[keys[i:i + 2] for i in range(0, len(keys), 2)], [('Пусть напишет сам', f'tm:r:{order}:')]);return ''
    if what == 'r' and len(parts) == 4 and parts[3] in ('', *ROLES):return _invite(c, ident, order, parts[3])
    if what == 'l':
        rows = _people(c, order)
        _say(c, ident, order, 'В проекте:\n' + '\n'.join(f"• {n}" + (', ' + r if (r := people.names(c, i, order)) else '') for i, n in rows) if rows else 'Пока никого нет.', *[[('Убрать: ' + n[:40], f'tm:x:{order}:{i}')] for i, n in rows[:20]], [('Пригласить человека', 'tm:i:' + order)]);return ''
    if what == 'x' and len(parts) == 4 and parts[3].isdigit() and int(parts[3]) in dict(_people(c, order)):return _remove(c, order, int(parts[3]))
    return 'Кнопка устарела.'


# ---------- the talk of the room ----------

def _carry(c, chat, message):
    """Keep it as a message of a group and bring it to everybody else."""
    ident, order = message['from']['id'], chat['order_id'];number = (c.execute('SELECT MAX(tg_message_id) FROM tg_message WHERE chat_id=?', (chat['chat_id'],)).fetchone()[0] or 0)
    chats._store(c, chat, {**message, 'message_id': max(number, 0) + 1, 'is_topic_message': False, 'message_thread_id': None, 'reply_to_message': {}}, edited=False)
    role = people.names(c, ident, order);head = chats._name(message['from']) + (f', {role}' if role else '') + ':';media = any(message.get(k) for k in MEDIA) or not message.get('text')
    back = message.get('reply_to_message') or {};quote = ' '.join((back.get('text') or back.get('caption') or '').split())
    if quote and 'forum_topic_created' not in back:head += '\n> ' + quote[:120] + ('…' if len(quote) > 120 else '')
    others = [i for i in sorted(topics._members(c, order)) if i != ident]
    for i in others:
        _say(c, i, order, head if media else head + '\n' + message['text'])
        if media:chats.queue(c, i, 'copy', str(message['message_id']), from_chat_id=ident, _order=order)
    return len(others)

def hear(c, message, order):
    """Words, voices and files in the topic of a project without a group. True when taken."""
    chat = room(c, order)
    if not chat:return False
    ident, text = message['from']['id'], (message.get('text') or '').strip()
    if text and answers.is_question(text):
        if answers.CRAFT.search(text) and not answers.OURS.search(text):return answers.ask(c, message, order)
        kind = answers.about(text);found = answers.find(c, ident, order, kind, text) if kind else None
        if found:
            answers.schema(c);n = c.execute("INSERT INTO team_question(order_id,tg_id,text,status,answer,at) VALUES(?,?,?,'known',?,?)", (order, ident, text[:1000], found[:2000], core.now())).lastrowid
            _say(c, ident, order, found, [('Спросить всех', f'tm:s:{n}')]);return True
    sent = _carry(c, chat, message)
    chats.queue(c, ident, 'react', str(message['message_id']), reaction=[{'type': 'emoji', 'emoji': '👌' if sent else '✍'}]);return True
