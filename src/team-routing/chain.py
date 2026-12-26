"""The chain of a shoot in the private topic of its project: /flow.
The code shows where the shoot is and which «if» needs somebody. When something goes wrong a person writes it in plain words, the model picks one of the written ways out,
and the person whose decision it is gets a card. Without their «yes» nothing changes."""
import json
from datetime import date, datetime
from zoneinfo import ZoneInfo
import asks, chats, core, flow, knowledge, people, topics

COMMON = 'commercial'  # the fullest chain, for a shoot whose kind is not known yet


def schema(c):
    for one in '''CREATE TABLE IF NOT EXISTS shoot_stage(event_id TEXT PRIMARY KEY,stage TEXT NOT NULL,at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS shoot_fact(event_id TEXT NOT NULL,branch TEXT NOT NULL,yes INTEGER NOT NULL,PRIMARY KEY(event_id,branch));
    CREATE TABLE IF NOT EXISTS shoot_turn(id INTEGER PRIMARY KEY AUTOINCREMENT,event_id TEXT NOT NULL,order_id TEXT NOT NULL,chat_id INTEGER NOT NULL,by_tg INTEGER NOT NULL,text TEXT NOT NULL DEFAULT '',
      way TEXT NOT NULL DEFAULT '{}',to_tg INTEGER NOT NULL DEFAULT 0,status TEXT NOT NULL,at TEXT NOT NULL)'''.split(';'):c.execute(one)  # executescript would commit the update that the bot is working on

def _format(e):return asks._format(e) or COMMON

def _today(chat):return datetime.now(ZoneInfo(chat['tz'])).date()

def _chat(c, order):return c.execute('SELECT * FROM tg_chat WHERE order_id=? AND active=1 ORDER BY chat_id LIMIT 1', (order,)).fetchone()

def _event(c, chat):
    """The nearest confirmed shoot, else the last one that has been."""
    find = lambda sign, way:c.execute(f"SELECT * FROM calendar_event WHERE order_id=? AND kind='shoot' AND status='confirmed' AND day{sign}? ORDER BY day {way},start_time LIMIT 1", (chat['order_id'], _today(chat).isoformat())).fetchone()
    return find('>=', 'ASC') or find('<', 'DESC')

def stage(c, chat, e):
    """Where the shoot is: what the manager said, else by the date."""
    ids = [s['id'] for s in flow._stages(_format(e))]
    said = c.execute('SELECT stage FROM shoot_stage WHERE event_id=?', (e['id'],)).fetchone()
    if said and said['stage'] in ids:return said['stage']
    left = (date.fromisoformat(e['day']) - _today(chat)).days
    likely = ('confirm', 'prep') if 0 < left <= 2 else ('prep', 'brief', 'idea') if left > 0 else ('day',) if left == 0 else ('handover', 'edit')
    return next((s for s in likely if s in ids), ids[0])

def _name(format, ident):return next((s['name'] for s in flow._stages(format) if s['id'] == ident), 'конец цепочки')

def _facts(c, e):
    """Words of an answer count as a number only when the question was about one thing."""
    asks.schema(c);out = {f:True for f in asks._known(c, e)}
    for r in c.execute("SELECT fills,answer FROM shoot_ask WHERE event_id=? AND status='answered' ORDER BY id", (e['id'],)):
        if len(r['fills'].split()) == 1:out[r['fills'].strip()] = r['answer']
    return out

def _member(c, ident, order):return ident in topics._members(c, order)

def show(c, ident, order):
    """The answer to /flow."""
    schema(c);chat = _chat(c, order);e = chat and _event(c, chat)
    if not chat or not _member(c, ident, order):return 'Цепочка появится, когда у проекта будет группа и вы будете в ней.'
    if not e:return 'Цепочка появится после подтверждённой даты съёмки.'
    f, now = _format(e), stage(c, chat, e);boss = chats.can_confirm(c, ident, order)
    line = ' → '.join(f"▶️ {s['name'].upper()}" if s['id'] == now else s['name'] for s in flow._stages(f))
    answers = {r['branch']: bool(r['yes']) for r in c.execute('SELECT * FROM shoot_fact WHERE event_id=?', (e['id'],))}
    rows, parts, keys = flow.decide(f, now, _facts(c, e), answers), [], []
    for r in rows:
        if r['state'] == 'then':parts.append(f"⚠️ Если: {r['if'][0].lower() + r['if'][1:]}\nТо: {r['text'][0].lower() + r['text'][1:]}\nРешает: {people.short(r['who']).lower()}")
        elif r['state'] == 'ask':
            parts.append('❔ ' + r['text'])
            if boss and 'ask' in next(b for b in flow.branches() if b['id'] == r['id'])['when']:keys.append([{'text': f"{r['text'][:40].rstrip('?')}: да", 'callback_data': f"fl:a:{e['id']}:{r['id']}:1"}, {'text': 'нет', 'callback_data': f"fl:a:{e['id']}:{r['id']}:0"}])
    good = sum(r['state'] == 'go' for r in rows)
    if good:parts.append(f'✅ Остальное в порядке: {good}' if len(parts) else '✅ На этом этапе всё в порядке')
    after = flow.target(f, now, 'next')
    keys.append([{'text': 'Случилось непредвиденное', 'callback_data': f"fl:w:{e['id']}"}])
    if boss and after:keys.append([{'text': f'Этап пройден, дальше: {_name(f, after)}'[:60], 'callback_data': f"fl:n:{e['id']}:{now}"}])
    return {'text': '\n\n'.join([asks._title(e), line, *parts] + (['Вид съёмки не указан, показываю общую цепочку.'] if not asks._format(e) else [])), 'reply_markup': {'inline_keyboard': keys}}

def _again(c, ident, order):
    shown = show(c, ident, order);chats.queue(c, ident, 'text', _order=order, **(shown if isinstance(shown, dict) else {'text': shown}))

def press(c, query):
    schema(c);ident = (query.get('from') or {}).get('id');parts = str(query.get('data')).split(':')
    if len(parts) == 3 and parts[1] in 'yr' and parts[2].isdigit():return _decide(c, ident, query, int(parts[2]), parts[1] == 'y')
    e = chats._event(c, parts[2]) if len(parts) > 2 else None;chat = e and _chat(c, e['order_id'])
    if not chat or e['status'] != 'confirmed' or not _member(c, ident, e['order_id']):return 'Эта кнопка уже не действует. Отправьте /flow ещё раз.'
    if parts[1] == 'w':
        c.execute("DELETE FROM shoot_turn WHERE by_tg=? AND status='typing'", (ident,))
        c.execute("INSERT INTO shoot_turn(event_id,order_id,chat_id,by_tg,status,at) VALUES(?,?,?,?,'typing',?)", (e['id'], e['order_id'], chat['chat_id'], ident, core.now()))
        chats.queue(c, ident, 'text', text='Что случилось? Напишите одним сообщением, обычными словами.', _order=e['order_id']);return 'Напишите, что случилось'
    if not chats.can_confirm(c, ident, e['order_id']):return 'Это отмечает менеджер проекта.'
    if parts[1] == 'a' and len(parts) == 5 and parts[4] in '01' and any(b['id'] == parts[3] for b in flow.branches()):
        c.execute('INSERT OR REPLACE INTO shoot_fact VALUES(?,?,?)', (e['id'], parts[3], int(parts[4])));_again(c, ident, e['order_id']);return 'Записал'
    if parts[1] == 'n' and len(parts) == 4:
        now = stage(c, chat, e);after = flow.target(_format(e), now, 'next')
        if parts[3] != now or not after:return 'Этап уже другой. Отправьте /flow ещё раз.'
        _move(c, e, after);_again(c, ident, e['order_id']);return 'Дальше: ' + _name(_format(e), after)[:150]
    return 'Эта кнопка уже не действует.'

def _move(c, e, to):
    """A stage begins anew: what was answered about it before does not count."""
    c.execute('INSERT OR REPLACE INTO shoot_stage VALUES(?,?,?)', (e['id'], to, core.now()))
    ids = [s['id'] for s in flow._stages(_format(e))];ahead = set(ids[ids.index(to):])
    c.executemany('DELETE FROM shoot_fact WHERE event_id=? AND branch=?', [(e['id'], b['id']) for b in flow.branches() if b['stage'] in ahead])

def typed(c, ident, message, order=None):
    """A private text. True when it tells what happened after the button."""
    if not c.execute("SELECT 1 FROM sqlite_master WHERE name='shoot_turn'").fetchone():return False
    row = c.execute("SELECT * FROM shoot_turn WHERE by_tg=? AND status='typing' AND (? IS NULL OR order_id=?)", (ident, order, order)).fetchone()
    if not row:return False
    c.execute("UPDATE shoot_turn SET status='queued',text=?,at=? WHERE id=?", (message['text'].strip()[:2000], core.now(), row['id']))
    chats.queue(c, ident, 'react', str(message['message_id']), reaction=[{'type': 'emoji', 'emoji': '👀'}]);return True

def take(c):
    """The next message for the model: (row, kind of shoot, stage), or None."""
    schema(c);row = c.execute("SELECT * FROM shoot_turn WHERE status='queued' ORDER BY id LIMIT 1").fetchone()
    if not row:return None
    e, chat = chats._event(c, row['event_id']), chats.chat_row(c, row['chat_id'])
    if not e or e['status'] != 'confirmed' or not chat:c.execute("UPDATE shoot_turn SET status='dropped' WHERE id=?", (row['id'],));return None
    return dict(row), _format(e), stage(c, chat, e)

def propose(c, row, way):
    """The card for the one who decides. way None: no written way fits, the manager hears the words as they are."""
    e, chat = chats._event(c, row['event_id']), chats.chat_row(c, row['chat_id']);crew, boss = asks._crew(c, chat)
    present = {r for roles in crew.values() for r in roles};role = way and knowledge.who_answers(way['who'], present)
    to = next((i for i, roles in crew.items() if role in roles), None) or boss
    say = lambda ident, text, **more:chats.queue(c, ident, 'text', text=text, _order=row['order_id'], **more)
    if not to:
        c.execute("UPDATE shoot_turn SET status='none' WHERE id=?", (row['id'],));say(row['by_tg'], 'Решать пока некому: у проекта нет менеджера в боте. Напишите в группу.');return
    head = f"{asks._title(e)}\n\n{asks._who(c, row['chat_id'], row['by_tg'])}:\n«{row['text']}»"
    c.execute('UPDATE shoot_turn SET status=?,way=?,to_tg=? WHERE id=?', ('waiting' if way else 'none', json.dumps(way or {}, ensure_ascii=False), to, row['id']))
    if not way:
        say(to, f'{head}\n\nГотового решения для такого случая в цепочке нет. Решите сами и напишите в группу.')
        if to != row['by_tg']:say(row['by_tg'], 'Готового решения нет, передал менеджеру.')
        return
    say(to, f"🔐 Нужно ваше решение\n\n{head}\n\nИсключение: {way['if'][0].lower() + way['if'][1:]}\nПредлагаю: {way['text'][0].lower() + way['text'][1:]}" + (f"\nСъёмка вернётся на этап «{_name(_format(e), way['to'])}»" if way['moves'] else ''),
        reply_markup={'inline_keyboard': [[{'text': 'Согласен', 'callback_data': f"fl:y:{row['id']}"}, {'text': 'Нет, решим иначе', 'callback_data': f"fl:r:{row['id']}"}]]})
    if to != row['by_tg']:say(row['by_tg'], f"Передал, решает: {people.short(way['who']).lower() if role == way['who'] else 'менеджер'}.")

def _decide(c, ident, query, n, yes):
    row = c.execute("SELECT * FROM shoot_turn WHERE id=? AND to_tg=? AND status='waiting'", (n, ident)).fetchone()
    if not row:return 'Решение уже принято.'
    if not _member(c, ident, row['order_id']):return 'Вы больше не в этом проекте.'
    e, way = chats._event(c, row['event_id']), json.loads(row['way'])
    if not e or e['status'] != 'confirmed':c.execute("UPDATE shoot_turn SET status='dropped' WHERE id=?", (n,));return 'Съёмка отменена, решать нечего.'
    c.execute('UPDATE shoot_turn SET status=?,at=? WHERE id=?', ('agreed' if yes else 'refused', core.now(), n))
    if yes and way['moves']:_move(c, e, way['to'])
    text = f"{asks._title(e)}\n\n{way['if']}.\n" + ('✅ Решено: ' + way['text'][0].lower() + way['text'][1:] if yes else 'Предложение отклонено, решение напишут в группе. Цепочка не изменилась.')
    chats.queue(c, ident, 'replace', str((query.get('message') or {}).get('message_id')), text=text)
    for other in {row['by_tg'], chats.decider(c, row['order_id'], row['chat_id'])} - {ident, None}:chats.queue(c, other, 'text', text=text, _order=row['order_id'])
    return 'Записал'
