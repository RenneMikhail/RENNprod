"""Questions about a confirmed shoot. Each goes privately to the one person whose part it is, one at a time, and only while the answer is still unknown.
The questions, and who answers when a role is missing, live in knowledge/; here is only when and to whom."""
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import chats, core, knowledge, people

DAYS = 14            # earlier than this nobody knows the answers
PER_DAY = 5          # questions to one person in one day
HOURS = (9, 21)      # local time of the group
DONT_KNOW = re.compile(r'(пока )?(не знаю|хз|без понятия|не ко мне|не моё|не мое|позже)[.! ]*$', re.I)


def schema(c):
    c.executescript('''CREATE TABLE IF NOT EXISTS shoot_ask(id INTEGER PRIMARY KEY AUTOINCREMENT,event_id TEXT NOT NULL,order_id TEXT NOT NULL,chat_id INTEGER NOT NULL,question TEXT NOT NULL,
      tg_id INTEGER NOT NULL,text TEXT NOT NULL,fills TEXT NOT NULL,answer TEXT NOT NULL DEFAULT '',status TEXT NOT NULL DEFAULT 'asked',asked_at TEXT NOT NULL,told INTEGER NOT NULL DEFAULT 0,UNIQUE(event_id,question));
    CREATE UNIQUE INDEX IF NOT EXISTS one_open_ask ON shoot_ask(tg_id) WHERE status='asked';''')

def _ready(c):return c.execute("SELECT 1 FROM sqlite_master WHERE name='shoot_ask'").fetchone()

def _crew(c, chat):
    """({telegram id: role ids}, who decides). These are people who wrote in the group and agreed to a role; the one who decides also answers as the manager."""
    out = {}
    for r in c.execute('SELECT DISTINCT author_tg FROM tg_message WHERE chat_id=?', (chat['chat_id'],)).fetchall():
        roles = people.roles(c, r['author_tg'])
        if roles:out[r['author_tg']] = roles
    boss = chats.decider(c, chat['order_id'], chat['chat_id'])
    if boss and boss not in people.busy(c):out[boss] = [*out.get(boss, []), 'manager']
    return out, boss

def _known(c, e):
    known = {'shoot_date'}
    if e['start_time']:known.add('start_time')
    if e['end_time']:known.add('end_time')
    if e['place']:known |= {'location', 'address'}
    if e['format']:known.add('format')
    if c.execute("SELECT 1 FROM sqlite_master WHERE name='gear_list'").fetchone() and c.execute("SELECT 1 FROM gear_list WHERE event_id=? AND status='saved'", (e['id'],)).fetchone():known.add('gear_list')
    for r in c.execute("SELECT fills FROM shoot_ask WHERE event_id=? AND status='answered'", (e['id'],)):known |= set(r['fills'].split())
    return known

def _format(e):return next((f for f in knowledge.names('formats') if e['format'] and knowledge.load(f'formats/{f}')['legacy'] == e['format']), None)

def step(c, now=None):
    """Ask at most one question to each free person. True when something was sent."""
    sent = False
    c.execute("UPDATE shoot_ask SET status='dropped' WHERE status='asked' AND event_id NOT IN (SELECT id FROM calendar_event WHERE status='confirmed')")
    for chat in c.execute('SELECT * FROM tg_chat WHERE active=1').fetchall():
        local = (now or datetime.now(ZoneInfo('UTC'))).astimezone(ZoneInfo(chat['tz']));today = local.date()
        c.execute("UPDATE shoot_ask SET status='dropped' WHERE status='asked' AND chat_id=? AND event_id IN (SELECT id FROM calendar_event WHERE day<?)", (chat['chat_id'], today.isoformat()))
        if not HOURS[0] <= local.hour < HOURS[1]:continue
        for e in c.execute("SELECT * FROM calendar_event WHERE order_id=? AND kind='shoot' AND status='confirmed' AND day>=? AND day<=? ORDER BY day,start_time", (chat['order_id'], today.isoformat(), (today + timedelta(days=DAYS)).isoformat())).fetchall():
            if e['day'] == today.isoformat() and e['start_time'] and e['start_time'] <= local.strftime('%H:%M'):continue  # already shooting
            crew, boss = _crew(c, chat);asked = {r['question'] for r in c.execute('SELECT question FROM shoot_ask WHERE event_id=?', (e['id'],))}
            stages = ['prep', 'confirm'] if (datetime.fromisoformat(e['day']).date() - today).days <= 2 else ['prep']
            wanted = [q for stage in stages for q in knowledge.questions({r for roles in crew.values() for r in roles}, len(crew), stage, _known(c, e), _format(e)) if q['id'] not in asked]
            for ident, roles in crew.items():
                if c.execute("SELECT 1 FROM shoot_ask WHERE tg_id=? AND (status='asked' OR status='stopped' AND event_id=?)", (ident, e['id'])).fetchone():continue
                q = next((q for q in wanted if q['ask'] in roles and q['id'] not in asked), None)
                if not q:_report(c, chat, e, ident, boss);continue
                since = local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(ZoneInfo('UTC')).isoformat()
                if c.execute('SELECT COUNT(*) FROM shoot_ask WHERE tg_id=? AND asked_at>?', (ident, since)).fetchone()[0] >= PER_DAY:continue
                asked.add(q['id']);_send(c, chat, e, ident, q if q['role'] in roles else {**q, 'text': f"{q['text']}\n(Это вопрос для роли «{people.short(q['role']).lower()}», её в группе пока никто не взял.)"});sent = True
    return sent

def _send(c, chat, e, ident, q):
    n = c.execute('INSERT INTO shoot_ask(event_id,order_id,chat_id,question,tg_id,text,fills,asked_at) VALUES(?,?,?,?,?,?,?,?)', (e['id'], chat['order_id'], chat['chat_id'], q['id'], ident, q['text'], ' '.join(q['fills']), core.now())).lastrowid
    how = f"Пришлите список в группу «{chat['title']}», я разберу его сам." if 'gear_list' in q['fills'] else 'Ответьте здесь обычным текстом.'
    chats.queue(c, ident, 'text', text=f"{_title(e)}\n\n{q['text']}\n\n{how}", reply_markup={'inline_keyboard': [[{'text': 'Не знаю / не ко мне', 'callback_data': f'aq:s:{n}'}, {'text': 'Не спрашивать об этой съёмке', 'callback_data': f'aq:x:{n}'}]]})

def _title(e):return f"🎬 {e['title']}, {e['day'][8:]}.{e['day'][5:7]}" + (f" в {e['start_time']}" if e['start_time'] else '')

def _report(c, chat, e, ident, boss):
    """All answers of one person in one message, when there is nothing more to ask."""
    rows = c.execute("SELECT * FROM shoot_ask WHERE event_id=? AND tg_id=? AND told=0 AND status!='asked' ORDER BY id", (e['id'], ident)).fetchall()
    if not rows:return
    c.execute("UPDATE shoot_ask SET told=1 WHERE event_id=? AND tg_id=? AND status!='asked'", (e['id'], ident))
    if boss and boss != ident:chats.tell(c, chat['chat_id'], chat['order_id'], f"{_title(e)}\n\n{_who(c, chat['chat_id'], ident)}:\n" + '\n'.join(map(_line, rows)), e['id'])

def _who(c, chat_id, ident):
    r = c.execute('SELECT author_name FROM tg_message WHERE chat_id=? AND author_tg=? ORDER BY id DESC LIMIT 1', (chat_id, ident)).fetchone()
    return ', '.join(x for x in (r['author_name'] if r else 'Участник', people.names(c, ident)) if x)

def _line(r):return f"• {r['text']}\n  " + (r['answer'] or ('ждёт ответа' if r['status'] == 'asked' else 'ответа нет'))

def typed(c, ident, message):
    """A private text. True when it answers the open question."""
    if not _ready(c):return False
    row = c.execute("SELECT * FROM shoot_ask WHERE tg_id=? AND status='asked'", (ident,)).fetchone()
    if not row:return False
    if c.execute("SELECT 1 FROM sqlite_master WHERE name='private_note'").fetchone():
        replied = (message.get('reply_to_message') or {}).get('message_id')
        if replied and c.execute('SELECT 1 FROM private_note WHERE tg_id=? AND message_id=?', (ident, replied)).fetchone():return False
        if not replied and c.execute('SELECT 1 FROM private_note WHERE tg_id=? AND sent_at>?', (ident, row['asked_at'])).fetchone():return False  # a newer card is waiting for these words
    text = message['text'].strip()
    if DONT_KNOW.match(text):c.execute("UPDATE shoot_ask SET status='skipped' WHERE id=?", (row['id'],))
    else:c.execute("UPDATE shoot_ask SET status='answered',answer=? WHERE id=?", (text[:2000], row['id']))
    chats.queue(c, ident, 'react', str(message['message_id']), reaction=[{'type': 'emoji', 'emoji': '✍'}])
    return True

def press(c, query):
    ident, message, parts = (query.get('from') or {}).get('id'), query.get('message') or {}, str(query.get('data')).split(':')
    row = c.execute("SELECT * FROM shoot_ask WHERE id=? AND tg_id=? AND status='asked'", (parts[2], ident)).fetchone() if _ready(c) and len(parts) == 3 and parts[2].isdigit() else None
    if not row:return 'Вопрос уже закрыт.'
    stop = parts[1] == 'x';c.execute('UPDATE shoot_ask SET status=? WHERE id=?', ('stopped' if stop else 'skipped', row['id']))
    chats.queue(c, ident, 'replace', str(message.get('message_id')), text=row['text'] + '\n\n' + ('Больше не спрашиваю об этой съёмке.' if stop else 'Пропустили.'))
    return 'Хорошо'

def summary(c, ident):
    """/answers: what is known about the coming shoots, for the people who decide."""
    if not _ready(c):return 'Ответов по будущим съёмкам пока нет.'
    out = []
    for e in c.execute("SELECT * FROM calendar_event WHERE kind='shoot' AND status='confirmed' AND day>=? ORDER BY day,start_time", ((datetime.now(ZoneInfo('UTC')) - timedelta(days=1)).date().isoformat(),)).fetchall():
        rows = c.execute('SELECT * FROM shoot_ask WHERE event_id=? ORDER BY id', (e['id'],)).fetchall()
        if rows and chats.can_confirm(c, ident, e['order_id']):out.append(_title(e) + '\n' + '\n'.join(f'{_line(r)}' + (f" ({_who(c, r['chat_id'], r['tg_id'])})" if r['answer'] else '') for r in rows))
    return '\n\n'.join(out)[:4000] or 'Ответов по будущим съёмкам пока нет.'
