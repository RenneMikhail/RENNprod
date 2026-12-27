"""Background work of the project groups: voices to text, search for agreements, cards to Telegram, Google Calendar.
Runs beside server.py and bot.py (control.py starts all three), so a slow model never stops the bot or the site.
One company is one data folder. The graphics card is shared, so all companies on a machine take turns through one lock file."""
import fcntl, json, os, re, sys, tempfile, time
from datetime import datetime, timedelta, timezone
from pathlib import Path
import agreements, ai, answers, asks, bot, chain, chats, config, core, edits, facts, flow, form, gcal, gear, home, kits, people, topics

PAUSE = 60          # seconds of silence in the group before the talk is read
LONGEST_WAIT = 300  # a lively group is read at least this often
OUTAGE_AFTER = 600  # seconds without the model before a group hears about it
REMIND_AFTER = timedelta(hours=12)


def _ago(seconds):return (datetime.now(timezone.utc) - timedelta(seconds=seconds)).isoformat()

def _limit(c, kind):
    """Daily allowance of this company. True when it is used up."""
    c.execute('CREATE TABLE IF NOT EXISTS ai_usage(day TEXT NOT NULL,kind TEXT NOT NULL,n INTEGER NOT NULL,seconds REAL NOT NULL,PRIMARY KEY(day,kind))')
    row = c.execute('SELECT n FROM ai_usage WHERE day=? AND kind=?', (core.now()[:10], kind)).fetchone()
    return bool(row and row['n'] >= int(config.get('RENN_AI_DAILY_' + kind.upper(), {'llm': '1000', 'stt': '500'}[kind])))

def _used(kind, seconds):
    with core.connect() as c:
        c.execute('INSERT INTO ai_usage VALUES(?,?,1,?) ON CONFLICT(day,kind) DO UPDATE SET n=n+1,seconds=seconds+excluded.seconds', (core.now()[:10], kind, seconds))

class Turn:
    """One request to the models at a time on this machine, whichever company it belongs to."""
    def __enter__(self):
        path = config.get('RENN_AI_LOCK') or str(Path(tempfile.gettempdir()) / f'renn-ai-{os.getuid()}.lock')
        self.file = open(path, 'a');fcntl.flock(self.file, fcntl.LOCK_EX);return self
    def __exit__(self, *_):self.file.close()


def transcribe_next():
    """One voice. Three tries when the answer is broken; while the server is off the queue simply waits."""
    if not config.get('RENN_STT_URL'):return False
    with core.connect() as c:
        chats.schema(c)
        if _limit(c, 'stt'):return False
        m = c.execute("SELECT * FROM tg_message WHERE stt='queued' ORDER BY id LIMIT 1").fetchone()
    if not m:return False
    text = None
    try:
        info = bot.call('getFile', {'file_id': m['file_id']})
        raw = bot.download(info['file_path'], chats.MAX_VOICE)
        with Turn():
            began = time.time();text = ai.transcribe(raw, os.path.basename(info['file_path']));_used('stt', time.time() - began)
    except ai.Unavailable:raise
    except OSError as e:
        if getattr(e, 'code', None) is None:raise  # no network: the voice waits, this is not a failed try
    except Exception:pass
    with core.connect() as c:
        if text is not None:
            c.execute("UPDATE tg_message SET stt='done',text=?,received_at=?,analyzed=? WHERE id=?", ((m['text'] + ' ' + text).strip()[:8000], core.now(), int(not text), m['id']))
        else:
            c.execute("UPDATE tg_message SET stt_attempts=stt_attempts+1,stt=CASE WHEN stt_attempts>=2 THEN 'failed' ELSE 'queued' END WHERE id=?", (m['id'],))
    return True


def due_chat(c):
    """A group whose talk has paused. An answer to the bot is read at once."""
    return c.execute('''SELECT t.* FROM tg_chat t JOIN tg_message m ON m.chat_id=t.chat_id AND m.analyzed=0 AND m.stt!='queued' WHERE t.active=1 GROUP BY t.chat_id
      HAVING MAX(m.received_at)<? OR MIN(m.received_at)<? OR COUNT(*)>=? OR SUM(m.private=1 OR m.reply_to IN (SELECT card_message_id FROM proposal p WHERE p.chat_id=t.chat_id AND p.to_chat IN (0,t.chat_id)))>0
      ORDER BY MIN(m.received_at) LIMIT 1''', (_ago(PAUSE), _ago(LONGEST_WAIT), agreements.BATCH)).fetchone()

def analyze_next():
    with core.connect() as c:
        chats.schema(c)
        if _limit(c, 'llm'):return False
        chat = due_chat(c)
        job = agreements.take(c, chat) if chat else None
    if not job:return False
    changes = []
    if agreements.worth_asking(job):
        try:
            with Turn():
                began = time.time()
                try:changes = agreements.read(job)
                finally:_used('llm', time.time() - began)
        except ai.BadAnswer:changes = []  # asked twice already; no guesses
    with core.connect() as c:agreements.save(c, job, changes)
    return True


def gear_next():
    """One list of equipment: read the file, sort by departments, ask the one who decides."""
    with core.connect() as c:gear.schema(c);g = gear.next_list(c);m = c.execute('SELECT * FROM tg_message WHERE id=?', (g['message_id'],)).fetchone() if g else None
    if not g:return False
    text, items = '', []
    if m and g['file_name']:
        try:
            info = bot.call('getFile', {'file_id': m['file_id']});text = gear.file_text(bot.download(info['file_path'], gear.MAX_FILE), g['file_name'])
        except Exception:
            with core.connect() as c:
                tries = g['attempts'] + 1;c.execute('UPDATE gear_list SET attempts=?,status=? WHERE id=?', (tries, 'failed' if tries >= 3 else 'new', g['id']))
            return True
    elif m:text = m['text']
    if text:items = gear.parse(text)
    good = bool(text) and gear.looks_like_list(items, '' if g['file_name'] else text)
    if good:
        try:
            with Turn():items = gear.ask_departments(items)
        except ai.BadAnswer:items = [{**i, 'category': i['category'] or 'other'} for i in items]
    with core.connect() as c:
        if good:c.execute('UPDATE gear_list SET items=? WHERE id=?', (json.dumps(items, ensure_ascii=False), g['id']));gear.ask(c, c.execute('SELECT * FROM gear_list WHERE id=?', (g['id'],)).fetchone())
        else:
            c.execute("UPDATE gear_list SET status='not_a_list' WHERE id=?", (g['id'],))
            if text is None and re.search(r'техник|оборуд|свет|камер|смет|gear|equip|light', g['file_name'].lower()):chats.tell(c, g['chat_id'], g['order_id'], f"{g['author']} прислал(а) «{g['file_name']}», но текста внутри нет, похоже, это скан или картинка. Если это список техники, попросите прислать его текстом или таблицей.")
    return True


def person_next():
    """One person who has just come or asked to change the role."""
    with core.connect() as c:people.schema(c);r = c.execute("SELECT * FROM person_role WHERE status IN ('new','thinking') ORDER BY updated_at LIMIT 1").fetchone()
    if not r:return False
    if r['status'] == 'new':
        try:profile = bot.call('getChat', {'chat_id': r['telegram_id']})
        except Exception:profile = {}
        with core.connect() as c:people.look(c, r['telegram_id'], profile if isinstance(profile, dict) else {})
        return True
    try:
        with Turn():roles = people.understand(r['own'])
    except ai.BadAnswer:roles = []
    with core.connect() as c:people._ask(c, r['telegram_id'], roles, '' if roles else r['own'], order=r['order_id'])
    return True


def asks_next():
    """Questions about the coming shoots, each to its own person."""
    with core.connect() as c:chats.schema(c);asks.schema(c);people.schema(c);asks.step(c)
    return False  # the next question waits for an answer, so there is never a queue here


def facts_next():
    """Money, replaced equipment, «стирай карту» and remarks to the cut in the talk of the groups. Only code, no model."""
    with core.connect() as c:chats.schema(c);people.schema(c);gear.schema(c);facts.step(c)
    return False


def chain_next():
    """Something unforeseen on a shoot: the model picks a written way out, a person decides."""
    with core.connect() as c:
        chats.schema(c);people.schema(c);job = None if _limit(c, 'llm') else chain.take(c)
    if not job:return False
    row, format, stage = job;way = None
    try:
        with Turn():began = time.time();way = flow.exception(format, stage, row['text']);_used('llm', time.time() - began)
    except ai.BadAnswer:pass
    with core.connect() as c:chain.propose(c, row, way)
    return True


def question_next():
    """A question of the crew the code did not understand: the model says what it is about, the answer still comes from the database."""
    with core.connect() as c:chats.schema(c);people.schema(c);q = None if _limit(c, 'llm') else answers.take(c)
    if not q:return False
    kind, said = 'other', None
    try:
        with Turn():
            began = time.time();kind = 'craft' if q['status'] == 'craft' else answers.understand(q['text'])
            if kind == 'craft':
                with core.connect() as c:own = people.roles(c, q['tg_id'], q['order_id'])
                said = answers.pick(q['text'], own)
            _used('llm', time.time() - began)
    except ai.BadAnswer:pass
    with core.connect() as c:answers.finish(c, q, kind, said)
    return True


def form_next():
    """A story for the questionnaire. When the model is off the dictionary reads it alone: the person is waiting."""
    with core.connect() as c:chats.schema(c);people.schema(c);job = form.take(c);tired = _limit(c, 'llm')
    if not job:return False
    ident, story = job;got, city = None, ''
    if not tired:
        try:
            with Turn():
                began = time.time()
                try:got, city = form.understand(story[-1])
                finally:_used('llm', time.time() - began)
        except (ai.BadAnswer, ai.Unavailable):pass
    with core.connect() as c:form.finish(c, ident, story, got, city)
    return True


def private_voice_next():
    """A voice in the private chat becomes text and goes the same way as typed words."""
    if not config.get('RENN_STT_URL'):return False
    with core.connect() as c:answers.schema(c);v = None if _limit(c, 'stt') else c.execute("SELECT * FROM private_voice WHERE status IN ('queued','waiting') ORDER BY id LIMIT 1").fetchone()
    if not v:return False
    m = json.loads(v['message']);file = m.get('voice') or m.get('video_note') or m.get('audio');text = None
    try:
        info = bot.call('getFile', {'file_id': file['file_id']});raw = bot.download(info['file_path'], chats.MAX_VOICE)
        with Turn():began = time.time();text = ai.transcribe(raw, os.path.basename(info['file_path']));_used('stt', time.time() - began)
    except ai.Unavailable:
        with core.connect() as c:  # the person sees only 👀 and does not know why it is quiet
            for w in c.execute("SELECT * FROM private_voice WHERE status='queued'").fetchall():
                c.execute("UPDATE private_voice SET status='waiting' WHERE id=?", (w['id'],));chats.queue(c, w['tg_id'], 'text', text='Расшифровка голосовых сейчас не работает. Я сохранил ваше сообщение и отвечу, когда она включится. Быстрее будет написать текстом.', _order=topics.order_of(c, json.loads(w['message'])))
        raise
    except OSError as e:
        if getattr(e, 'code', None) is None:raise
    except Exception:pass
    with core.connect() as c:
        c.execute('BEGIN IMMEDIATE')
        if not text and v['tries'] < 2 and text is None:c.execute('UPDATE private_voice SET tries=tries+1 WHERE id=?', (v['id'],));c.commit();return True
        c.execute('DELETE FROM private_voice WHERE id=?', (v['id'],));project = topics.order_of(c, m)
        reply = bot.handle({k: x for k, x in m.items() if k not in ('voice', 'video_note', 'audio')} | {'text': text}, c) if text else 'Не разобрал голосовое. Повторите, пожалуйста, или напишите текстом.'
        if reply:chats.queue(c, v['tg_id'], 'text', _order=project, **(reply if isinstance(reply, dict) else {'text': reply}))
        c.commit()
    return True


def translate_next():
    """A client's remark into Russian for the manager. The original always stays next to it."""
    with core.connect() as c:
        edits.schema(c)
        row = None if _limit(c, 'llm') else edits.next_foreign(c)
    if not row:return False
    text = None
    try:
        with Turn():began = time.time();text = edits.translate(row['text']);_used('llm', time.time() - began)
    except ai.BadAnswer:pass
    with core.connect() as c:c.execute('UPDATE edit_comment SET text_ru=?,tries=tries+1 WHERE id=?', (text or None, row['id']))
    return True


def remind(c):
    """One nudge for a card nobody answered, while the event is still ahead."""
    old = (datetime.now(timezone.utc) - REMIND_AFTER).isoformat()
    for p in c.execute("SELECT p.*,e.title,e.day,e.tz FROM proposal p JOIN calendar_event e ON e.id=p.event_id JOIN tg_chat t ON t.chat_id=p.chat_id AND t.active=1 WHERE p.status='pending' AND p.reminded=0 AND p.card_message_id IS NOT NULL AND p.created_at<?", (old,)).fetchall():
        c.execute('UPDATE proposal SET reminded=1 WHERE id=?', (p['id'],))
        if p['day'] >= chats._today(p['tz']):
            chats.queue(c, chats._where(p), 'text', text=f"Ещё не подтверждено: {p['title']}. Нажмите кнопку на карточке выше.", reply_parameters={'message_id': p['card_message_id'], 'allow_sending_without_reply': True})


def flush():
    """Send queued cards and texts. At most 8 tries with growing pauses."""
    with core.connect() as c:
        gear.schema(c);remind(c)
        rows = c.execute('SELECT * FROM chat_outbox WHERE sent=0 AND attempts<8 AND after<=? ORDER BY id LIMIT 20', (core.now(),)).fetchall()
    sent = 0;blocked = set()
    for row in rows:
        if row['chat_id'] in blocked:continue  # keep the order inside a group
        method, payload = 'sendMessage', json.loads(row['payload']);note, order = payload.pop('_note', None), payload.pop('_order', None)
        if row['kind'] in ('card', 'edit'):
            with core.connect() as c:
                p = c.execute('SELECT * FROM proposal WHERE id=?', (row['ref'],)).fetchone()
                skip = not p or (p['status'] != 'pending' if row['kind'] == 'card' else not p['card_message_id'])
                if skip:c.execute('UPDATE chat_outbox SET sent=-1 WHERE id=?', (row['id'],))
                else:text, keyboard = chats.card(c, p)
            if skip:continue
            note, order = {'chat': p['chat_id'], 'event': p['event_id']}, p['order_id']
            payload = {'text': text[:4000], 'reply_markup': {'inline_keyboard': keyboard}}
            if row['kind'] == 'edit':method = 'editMessageText';payload['message_id'] = p['card_message_id']
        elif row['kind'] == 'replace':method = 'editMessageText';payload['message_id'] = int(row['ref'])
        elif row['kind'] == 'file':
            with core.connect() as c:e = chats._event(c, row['ref']);name, caption, table = gear.document(c, e, payload['doc'])
            order = e['order_id']
        elif row['kind'] == 'copy':method = 'copyMessage';payload['message_id'] = int(row['ref'])
        elif row['kind'] == 'react':method = 'setMessageReaction';payload['message_id'] = int(row['ref'])
        elif row['kind'] == 'whisper':payload['ephemeral_message_parameters'] = {'receiver_user_id': int(row['ref'])}
        if method == 'sendMessage' and row['chat_id'] > 0 and 'reply_markup' not in payload:
            with core.connect() as c:payload['reply_markup'] = home.menu(c, row['chat_id'])  # a topic shows the menu only after a message that brings it
        if method not in ('setMessageReaction', 'copyMessage'):payload['link_preview_options'] = {'is_disabled': True}
        try:
            if method in ('sendMessage', 'copyMessage') and row['chat_id'] > 0:  # into the topic of the project
                if note and order is None:
                    with core.connect() as c:t = c.execute('SELECT order_id FROM tg_chat WHERE chat_id=?', (note['chat'],)).fetchone();order = t['order_id'] if t else None
                here = topics.ensure(row['chat_id'], order)
                if here:
                    payload['message_thread_id'] = here
                    if order and note:
                        with core.connect() as c:topics.reopen(c, order)
            result = bot.send_file(row['chat_id'], name, gear.xlsx(table), caption, payload.get('message_thread_id')) if row['kind'] == 'file' else bot.call(method, {'chat_id': row['chat_id'], **payload})
        except Exception as e:
            gone = getattr(e, 'no_thread', False);dead = getattr(e, 'code', None) in (400, 403) and not gone
            with core.connect() as c:
                if gone:topics.lost(c, row['chat_id'], payload['message_thread_id'])
                c.execute('UPDATE chat_outbox SET attempts=attempts+1,after=?,sent=? WHERE id=?', ((datetime.now(timezone.utc) + timedelta(seconds=5 * 2 ** row['attempts'])).isoformat(), -1 if dead else 0, row['id']))
                if dead and row['kind'] == 'whisper':chats.queue(c, int(row['ref']), 'text', text=payload['text'])  # an older Telegram server: answer in the private chat
            if not dead:blocked.add(row['chat_id'])
            continue
        with core.connect() as c:
            c.execute('UPDATE chat_outbox SET sent=1 WHERE id=?', (row['id'],))
            if note and method == 'sendMessage' and row['chat_id'] > 0 and isinstance(result, dict):c.execute('INSERT OR REPLACE INTO private_note VALUES(?,?,?,?,?)', (row['chat_id'], result['message_id'], note['chat'], note['event'], core.now()))
            if row['kind'] == 'card':
                c.execute('UPDATE proposal SET card_message_id=? WHERE id=?', (result.get('message_id') if isinstance(result, dict) else None, row['ref']))
                if c.execute('SELECT status FROM proposal WHERE id=?', (row['ref'],)).fetchone()['status'] != 'pending':chats.queue(c, row['chat_id'], 'edit', row['ref'])
        sent += 1
    return sent


def outage(down):
    """The model machine is off: the site, the calendar and the buttons go on, and the person who decides hears about each waiting group once."""
    with core.connect() as c:
        c.execute('CREATE TABLE IF NOT EXISTS ai_outage(since TEXT NOT NULL,told TEXT NOT NULL DEFAULT \'[]\')')
        row = c.execute('SELECT * FROM ai_outage').fetchone()
        if not down:
            if row:c.execute('DELETE FROM ai_outage')
            return
        if not row:c.execute('INSERT INTO ai_outage(since) VALUES(?)', (core.now(),));return
        if row['since'] > _ago(OUTAGE_AFTER):return
        told = json.loads(row['told'])
        fresh = [(r['chat_id'], r['order_id']) for r in c.execute("SELECT DISTINCT m.chat_id,t.order_id FROM tg_message m JOIN tg_chat t ON t.chat_id=m.chat_id AND t.active=1 WHERE m.analyzed=0 OR m.stt='queued'") if r['chat_id'] not in told]
        for chat_id, order_id in fresh:chats.tell(c, chat_id, order_id, 'Разбор сообщений временно не работает. Я всё сохраняю и разберу, когда он вернётся. Календарь и кнопки работают.')
        if fresh:c.execute('UPDATE ai_outage SET told=?', (json.dumps(told + [x for x, _ in fresh]),))


def step():
    """One round. Each part fails on its own."""
    busy = False;off = []
    for name, part in (('telegram', flush), ('stt', transcribe_next), ('llm', analyze_next), ('llm', gear_next), ('llm', person_next), ('llm', form_next), ('llm', chain_next), ('stt', private_voice_next), ('llm', question_next), ('facts', facts_next), ('asks', asks_next), ('topics', topics.step), ('translate', translate_next), ('telegram', flush), ('google', gcal.flush)):
        try:
            result = part()
            if name in ('stt', 'llm', 'translate'):busy = busy or result
        except Exception as e:off.append(name + ':' + type(e).__name__)
    outage(any(x.endswith(':Unavailable') for x in off))
    return busy, off

def main():
    core.init();folder = core.DB.parent;folder.mkdir(parents=True, exist_ok=True)
    lock = open(folder / 'worker.lock', 'w')
    try:fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:print('STOP: another worker holds lock');return 2
    print('Worker ready; model ' + ai.model(), flush=True);last = None
    while True:
        try:busy, off = step()
        except KeyboardInterrupt:break
        if off != last:print('Not available: ' + ', '.join(off) if off else 'All parts available', flush=True);last = off  # names only, never message text
        if not busy:time.sleep(2 if not off else 10)
if __name__ == '__main__':sys.exit(main())
