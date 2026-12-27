"""Questions about a confirmed shoot. Each goes privately to the one person whose part it is, one at a time, and only while the answer is still unknown.
The questions, and who answers when a role is missing, live in knowledge/; here is only when and to whom."""
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import chats, core, knowledge, people, topics
from knowledge import calc

DAYS = 14            # earlier than this nobody knows the answers
PER_DAY = 5          # questions to one person in one day
HOURS = (10, 21)     # local time of the group; people may be two hours to the west
LATER = re.compile(r'(?=.{0,90}$).*(?:\b(?:скину|пришлю|отвечу|напишу|уточню|узнаю|спрошу|посмотрю|гляну|проверю|скажу|подумаю)\b|^(?:чуть )?(?:позже|потом|вечером|завтра)\b)', re.I)  # a promise is not an answer
FOR_CARD = re.compile(r'\b(?:отмен|перен[оеё]с|сдви|не так|неверно|неправильн|не в |на \d|в \d|к \d|с \d|до \d|\d[:.]\d\d|адрес|завтра|послезавтра|сегодня|понедельник|вторник|сред[уы]|четверг|пятниц|суббот|воскресень)', re.I)  # words that correct an event
AFTER = {'handover': 0, 'edit': 1}  # stages that are asked when the shoot is over: how many days after it
PAST = 7             # later than this nobody remembers
DONT_KNOW = re.compile(r'(пока |это )?(не знаю|хз|без понятия|не ко мне|не моё|не мое)[.! ]*$', re.I)


def schema(c):
    for one in '''CREATE TABLE IF NOT EXISTS shoot_ask(id INTEGER PRIMARY KEY AUTOINCREMENT,event_id TEXT NOT NULL,order_id TEXT NOT NULL,chat_id INTEGER NOT NULL,question TEXT NOT NULL,
      tg_id INTEGER NOT NULL,text TEXT NOT NULL,fills TEXT NOT NULL,answer TEXT NOT NULL DEFAULT '',status TEXT NOT NULL DEFAULT 'asked',asked_at TEXT NOT NULL,told INTEGER NOT NULL DEFAULT 0,UNIQUE(event_id,question));
    CREATE UNIQUE INDEX IF NOT EXISTS one_open_ask ON shoot_ask(tg_id) WHERE status='asked' '''.split(';'):c.execute(one)  # executescript would commit the update that the bot is working on

    if 'reminded' not in {r[1] for r in c.execute('PRAGMA table_info(shoot_ask)')}:c.execute('ALTER TABLE shoot_ask ADD COLUMN reminded INTEGER NOT NULL DEFAULT 0')

def _ready(c):return c.execute("SELECT 1 FROM sqlite_master WHERE name='shoot_ask'").fetchone()

def open_for(c, ident, order=None):return c.execute("SELECT * FROM shoot_ask WHERE tg_id=? AND status='asked' AND (? IS NULL OR order_id=?)", (ident, order, order)).fetchone() if _ready(c) else None

def _crew(c, chat):
    """({telegram id: role ids}, who decides). These are people who wrote in the group and agreed to a role; the one who decides also answers as the manager."""
    out = {}
    for r in c.execute('SELECT DISTINCT author_tg FROM tg_message WHERE chat_id=?', (chat['chat_id'],)).fetchall():
        roles = people.roles(c, r['author_tg'], chat['order_id'])
        if roles and r['author_tg'] not in people.busy(c, chat['order_id']):out[r['author_tg']] = roles
    boss = chats.decider(c, chat['order_id'], chat['chat_id'])
    if boss and boss not in people.busy(c, chat['order_id']):out[boss] = [*out.get(boss, []), 'manager']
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

def _format(e, c=None):
    """By the title of the shoot, then by the field of the card, then by the name of the project."""
    project = c.execute('SELECT title FROM orders WHERE id=?', (e['order_id'],)).fetchone() if c else None
    return knowledge.format_of(e['title']) or next((f for f in knowledge.names('formats') if e['format'] and knowledge.load(f'formats/{f}')['legacy'] == e['format']), None) or (knowledge.format_of(project['title']) if project else None)

NUMBERS = {'одна': 1, 'одну': 1, 'один': 1, 'две': 2, 'два': 2, 'три': 3, 'четыре': 4, 'пять': 5}
BITRATE = {'id': 'calc.bitrate', 'text': 'Сколько Мбит/с показывает камера в этом режиме? Нужно, чтобы посчитать карты и диски.', 'fills': ['bitrate_mbps'], 'role': 'dop'}

def _said(c, e, field):return ' '.join(r['answer'] for r in c.execute("SELECT * FROM shoot_ask WHERE event_id=? AND status='answered' ORDER BY id DESC", (e['id'],)) if field in r['fills'].split())

def _mbps(mode, model):
    """From the words «280 Мбит» or «XAVC S-I 4K 25p» and the table of cameras. None: ask, never guess."""
    m = re.search(r'(\d+(?:[.,]\d+)?)\s*(?:мбит|mbit|mbps|мб/с)', mode, re.I) or re.fullmatch(r'\s*(\d{2,4})\s*', mode)
    if m:return float(m[1].replace(',', '.'))
    fps = re.search(r'(?<![\d.,])(\d{2,3}(?:[.,]\d+)?)\s*(?:p|к/с|кадр|fps)', mode, re.I);plain = calc._same(mode)
    if not fps:return None
    fits = [x for x in knowledge.load('camera_modes')['modes'] if x['fps'] == round(float(fps[1].replace(',', '.'))) and calc._same(x['codec']) in plain and calc._same(x['resolution']) in plain and (not x['model'] or calc._same(x['model'].split()[-1]) in calc._same(model))]
    longest = max((len(x['codec']) for x in fits), default=0);found = {x['mbps'] for x in fits if len(x['codec']) == longest}
    return found.pop() if len(found) == 1 else None

def media(c, e):
    """How much will be recorded, in words, or ''. Per hour of recording, because nobody knows yet how long the camera will run."""
    model, mbps = _said(c, e, 'camera_model'), None
    for r in c.execute("SELECT answer FROM shoot_ask WHERE event_id=? AND status='answered' AND fills LIKE '%bitrate_mbps%' ORDER BY id", (e['id'],)):mbps = _mbps(r['answer'], model) or mbps
    if not mbps:return ''
    n = re.search(r'(\d+)\s*(?:камер|шт)|(?<!\w)[xх×]\s*(\d+)\b', model, re.I);count = int(n[1] or n[2]) if n else next((NUMBERS[w] for w in re.findall(r'\w+', model.lower()) if w in NUMBERS), None)
    gb = calc.footage_gb(mbps, 60, count or 1);text = f"💾 Час записи {'на ' + str(count) + ' кам.' if count and count > 1 else 'на одну камеру'}: около {round(gb)} ГБ ({mbps:g} Мбит/с, с запасом 20%)."
    if e['start_time'] and e['end_time'] > e['start_time']:
        minutes = (datetime.strptime(e['end_time'], '%H:%M') - datetime.strptime(e['start_time'], '%H:%M')).seconds // 60;d = calc.drives(calc.footage_gb(mbps, minutes, count or 1))
        text += f" Если писать всю смену без остановки, хватит дисков по {d['size_tb']} ТБ: {d['total']} шт. (три копии)."
    return text

def step(c, now=None):
    """Ask at most one question to each free person. True when something was sent."""
    sent = False
    c.execute("UPDATE shoot_ask SET status='dropped' WHERE status='asked' AND event_id NOT IN (SELECT id FROM calendar_event WHERE status='confirmed')")
    for chat in c.execute('SELECT * FROM tg_chat WHERE active=1').fetchall():
        cover = knowledge.load('question_scope')['cover']
        local = (now or datetime.now(ZoneInfo('UTC'))).astimezone(ZoneInfo(chat['tz']));today = local.date()
        for r in c.execute("SELECT a.id,a.question,e.day FROM shoot_ask a JOIN calendar_event e ON e.id=a.event_id WHERE a.status IN ('asked','later') AND a.chat_id=? AND e.day<?", (chat['chat_id'], today.isoformat())).fetchall():
            if _stage(r['question']) not in AFTER or (today - datetime.fromisoformat(r['day']).date()).days > PAST:c.execute("UPDATE shoot_ask SET status='dropped' WHERE id=?", (r['id'],))
        if topics.archived(c, chat['order_id']):continue
        if not HOURS[0] <= local.hour < HOURS[1]:continue
        for e in c.execute("SELECT * FROM calendar_event WHERE order_id=? AND kind='shoot' AND status='confirmed' AND day>=? AND day<=? ORDER BY day,start_time", (chat['order_id'], (today - timedelta(days=PAST)).isoformat(), (today + timedelta(days=DAYS)).isoformat())).fetchall():
            left, clock = (datetime.fromisoformat(e['day']).date() - today).days, local.strftime('%H:%M');over = left < 0 or left == 0 and e['start_time'] < e['end_time'] <= clock
            if not over and left == 0 and e['start_time'] and e['start_time'] <= clock:continue  # shooting now: nobody reads questions
            crew, boss = _crew(c, chat);asked = {r['question'] for r in c.execute('SELECT question FROM shoot_ask WHERE event_id=?', (e['id'],))}
            stages = [s for s, days in AFTER.items() if -left >= days] if over else ['prep', 'confirm'] if left <= 2 else ['prep']
            wanted = [q for stage in stages for q in knowledge.questions({r for roles in crew.values() for r in roles}, len(crew), stage, _known(c, e), _format(e, c)) if q['id'] not in asked]
            for ident, roles in crew.items():
                if c.execute("SELECT 1 FROM shoot_ask WHERE tg_id=? AND (status='asked' OR status='stopped' AND event_id=?)", (ident, e['id'])).fetchone():continue
                q = next((q for q in wanted if q['ask'] in roles and q['id'] not in asked and (_own(q, roles) or q['id'] in cover)), None)
                mode = c.execute("SELECT 1 FROM shoot_ask WHERE event_id=? AND tg_id=? AND status='answered' AND fills LIKE '%bitrate_mbps%'", (e['id'], ident)).fetchone()
                if mode and not over and BITRATE['id'] not in asked and not media(c, e):q = {**BITRATE, 'role': roles[0]}  # the mode is not in the table
                if not q and not c.execute("SELECT 1 FROM shoot_ask WHERE event_id=? AND tg_id=? AND status='later'", (e['id'], ident)).fetchone():_report(c, chat, e, ident, boss);continue
                since = local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(ZoneInfo('UTC')).isoformat()
                if c.execute('SELECT COUNT(*) FROM shoot_ask WHERE tg_id=? AND asked_at>?', (ident, since)).fetchone()[0] >= PER_DAY:continue
                again = c.execute("SELECT * FROM shoot_ask WHERE event_id=? AND tg_id=? AND status='later' AND asked_at<? ORDER BY id LIMIT 1", (e['id'], ident, since)).fetchone()
                if again and (again['reminded'] >= 2 or again['fills'] and set(again['fills'].split()) <= _known(c, e)):
                    c.execute("UPDATE shoot_ask SET status='skipped' WHERE id=?", (again['id'],));continue  # reminded twice, or the answer came another way
                if again:
                    c.execute("UPDATE shoot_ask SET status='asked',asked_at=?,reminded=reminded+1 WHERE id=?", (core.now(), again['id']));_queue(c, chat, e, ident, again['id'], 'Вы обещали ответить позже.\n\n' + again['text'], again['fills'].split());sent = True;continue
                if not q:continue
                asked.add(q['id']);_send(c, chat, e, ident, q if _own(q, roles) else {**q, 'text': _for_boss(q)});sent = True
    return sent

def _stage(ident):return (knowledge.question(ident) or {'stage': ''})['stage']

def _own(q, roles):return q['role'] in roles or q['role'] in ('camera', 'ac1', 'dit') and 'dop' in roles  # on a small shoot the cameraman does these himself

def _for_boss(q):
    """The question of a role nobody has taken, in words for the person who answers instead."""
    own = knowledge.load('question_scope')['cover'].get(q['id'])
    return own or f"{q['text']}\n(Это вопрос для роли «{people.short(q['role']).lower()}», её в группе пока никто не взял.)"

def _send(c, chat, e, ident, q):
    n = c.execute('INSERT INTO shoot_ask(event_id,order_id,chat_id,question,tg_id,text,fills,asked_at) VALUES(?,?,?,?,?,?,?,?)', (e['id'], chat['order_id'], chat['chat_id'], q['id'], ident, q['text'], ' '.join(q['fills']), core.now())).lastrowid
    _queue(c, chat, e, ident, n, q['text'], q['fills'])

def _queue(c, chat, e, ident, n, text, fills):
    quick = _quick(c, n)
    how = f"Пришлите список {'в группу «' + chat['title'] + '»' if chat['chat_id'] > chats.ROOM else 'сюда'}, я разберу его сам." if 'gear_list' in fills else 'Ответьте кнопкой или своими словами.' if quick else 'Ответьте здесь обычным текстом, голосом или фото.'
    chats.queue(c, ident, 'text', text=f"{_title(e)}\n\n{text}\n\n{how}", _order=chat['order_id'], reply_markup=_keys(n, quick))

def _quick(c, n):return knowledge.load('question_scope')['quick'].get(c.execute('SELECT question FROM shoot_ask WHERE id=?', (n,)).fetchone()['question'], [])

def _keys(n, quick, more=False):
    rows = [[{'text': t, 'callback_data': f'aq:q:{n}:{i}'} for i, t in list(enumerate(quick))[k:k + 2]] for k in range(0, len(quick), 2)]
    rows.append([{'text': 'Отвечу позже', 'callback_data': f'aq:l:{n}'}, {'text': 'Не ко мне', 'callback_data': f'aq:s:{n}'}, *([] if more else [{'text': '···', 'callback_data': f'aq:o:{n}'}])])
    return {'inline_keyboard': rows + ([[{'text': 'Не спрашивать об этой съёмке', 'callback_data': f'aq:x:{n}'}]] if more else [])}

def _title(e):return f"🎬 {e['title']}, {e['day'][8:]}.{e['day'][5:7]}" + (f" в {e['start_time']}" if e['start_time'] else '')

def _report(c, chat, e, ident, boss):
    """All answers of one person in one message, when there is nothing more to ask."""
    rows = c.execute("SELECT * FROM shoot_ask WHERE event_id=? AND tg_id=? AND told=0 AND status!='asked' ORDER BY id", (e['id'], ident)).fetchall()
    if not rows:return
    c.execute("UPDATE shoot_ask SET told=1 WHERE event_id=? AND tg_id=? AND status!='asked'", (e['id'], ident))
    size = media(c, e) if any('bitrate_mbps' in r['fills'] for r in rows) else ''
    if boss and (boss != ident or size):chats.tell(c, chat['chat_id'], chat['order_id'], f"{_title(e)}\n\n{_who(c, chat['chat_id'], ident)}:\n" + '\n'.join(map(_line, rows)) + ('\n\n' + size if size else ''), e['id'])

def _who(c, chat_id, ident):
    r = c.execute('SELECT author_name FROM tg_message WHERE chat_id=? AND author_tg=? ORDER BY id DESC LIMIT 1', (chat_id, ident)).fetchone()
    return ', '.join(x for x in (r['author_name'] if r else 'Участник', people.names(c, ident, (chats.chat_row(c, chat_id) or {'order_id': ''})['order_id'])) if x)

def _line(r):return f"• {r['text']}\n  " + (r['answer'] or ('ждёт ответа' if r['status'] == 'asked' else 'ответа нет'))

def typed(c, ident, message, order=None):
    """A private text. True when it answers the open question."""
    if not _ready(c):return False
    row = c.execute("SELECT * FROM shoot_ask WHERE tg_id=? AND status='asked' AND (? IS NULL OR order_id=?)", (ident, order, order)).fetchone()
    if not row:return False
    if c.execute("SELECT 1 FROM sqlite_master WHERE name='private_note'").fetchone():
        replied = (message.get('reply_to_message') or {}).get('message_id')
        if replied and c.execute('SELECT 1 FROM private_note WHERE tg_id=? AND message_id=?', (ident, replied)).fetchone():return False
        text = message['text'].strip()
        if not replied and chats.newer_note(c, ident, row['asked_at'], order) and (chats._plain(text) in chats.YES or FOR_CARD.search(text)):return False  # a newer card is waiting for these words
    text = message['text'].strip()
    status = 'skipped' if DONT_KNOW.match(text) else 'later' if LATER.match(text) else 'answered'
    if status == 'skipped':c.execute("UPDATE shoot_ask SET status='skipped' WHERE id=?", (row['id'],))
    elif status == 'later':c.execute("UPDATE shoot_ask SET status='later',answer='' WHERE id=?", (row['id'],))
    else:c.execute("UPDATE shoot_ask SET status='answered',answer=? WHERE id=?", (text[:2000], row['id']))
    if status == 'later':chats.queue(c, ident, 'text', text='Хорошо, спрошу об этом завтра.', _order=row['order_id'])
    chats.queue(c, ident, 'react', str(message['message_id']), reaction=[{'type': 'emoji', 'emoji': '✍'}])
    return True

def photo(c, ident, message, order=None):
    """A photo or a file as the answer to the open question. True when taken."""
    row = open_for(c, ident, order)
    if not row or not (message.get('photo') or message.get('document')):return False
    text = (message.get('caption') or '').strip()
    c.execute("UPDATE shoot_ask SET status='answered',answer=? WHERE id=?", (('Фото' if message.get('photo') else 'Файл') + (': ' + text if text else '') + ' (прислано менеджеру)', row['id']))
    chats.queue(c, ident, 'react', str(message['message_id']), reaction=[{'type': 'emoji', 'emoji': '✍'}]);show(c, ident, message, row['order_id'], row['text'], row['chat_id']);return True

def show(c, ident, message, order, about='', chat_id=0):
    """The picture itself goes to the one who decides, with a word on what it is. False when there is nobody to send it to."""
    chat = chat_id or next((r['chat_id'] for r in c.execute('SELECT chat_id FROM tg_chat WHERE order_id=? AND active=1', (order,))), 0);boss = chats.decider(c, order, chat)
    if not boss or boss == ident:return False
    chats.queue(c, boss, 'copy', str(message['message_id']), from_chat_id=ident, _order=order, caption=(f"{_who(c, chat, ident)}" + (f"\nНа вопрос: {about}" if about else '') + ('\n«' + message['caption'].strip() + '»' if (message.get('caption') or '').strip() else ''))[:1000])
    return True

def press(c, query):
    ident, message, parts = (query.get('from') or {}).get('id'), query.get('message') or {}, str(query.get('data')).split(':')
    row = c.execute("SELECT * FROM shoot_ask WHERE id=? AND tg_id=? AND status='asked'", (parts[2], ident)).fetchone() if _ready(c) and len(parts) in (3, 4) and parts[2].isdigit() else None
    if not row:return 'Вопрос уже закрыт.'
    close = lambda text:chats.queue(c, ident, 'replace', str(message.get('message_id')), text=(message.get('text') or row['text']).split('\n\nОтветьте ')[0] + '\n\n' + text)
    if parts[1] == 'q':
        quick = _quick(c, row['id'])
        if len(parts) != 4 or not parts[3].isdigit() or int(parts[3]) >= len(quick):return 'Вопрос уже закрыт.'
        c.execute("UPDATE shoot_ask SET status='answered',answer=? WHERE id=?", (quick[int(parts[3])], row['id']));close('✅ ' + quick[int(parts[3])]);return 'Записал'
    if parts[1] == 'l':c.execute("UPDATE shoot_ask SET status='later',answer='' WHERE id=?", (row['id'],));close('Спрошу завтра.');return 'Спрошу завтра'
    if parts[1] == 'o':chats.queue(c, ident, 'replace', str(message.get('message_id')), text=message.get('text') or row['text'], reply_markup=_keys(row['id'], _quick(c, row['id']), True));return ''
    stop = parts[1] == 'x';c.execute('UPDATE shoot_ask SET status=? WHERE id=?', ('stopped' if stop else 'skipped', row['id']))
    chats.queue(c, ident, 'replace', str(message.get('message_id')), text=row['text'] + '\n\n' + ('Больше не спрашиваю об этой съёмке.' if stop else 'Пропустили.'))
    return 'Хорошо'

def summary(c, ident):
    """/answers: what is known about the coming shoots, for the people who decide."""
    if not _ready(c):return 'Ответов по будущим съёмкам пока нет.'
    out = []
    for e in c.execute("SELECT * FROM calendar_event WHERE kind='shoot' AND status='confirmed' AND day>=? ORDER BY day,start_time", ((datetime.now(ZoneInfo('UTC')) - timedelta(days=1)).date().isoformat(),)).fetchall():
        rows = c.execute('SELECT * FROM shoot_ask WHERE event_id=? ORDER BY id', (e['id'],)).fetchall()
        if rows and chats.can_confirm(c, ident, e['order_id']):out.append(_title(e) + '\n' + '\n'.join(f'{_line(r)}' + (f" ({_who(c, r['chat_id'], r['tg_id'])})" if r['answer'] else '') for r in rows) + ('\n' + media(c, e) if media(c, e) else ''))
    return '\n\n'.join(out)[:4000] or 'Ответов по будущим съёмкам пока нет.'
