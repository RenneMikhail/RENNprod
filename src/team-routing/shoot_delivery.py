"""Telegram notices for shoots: brief to the operator (with a «Прочитал» button), messages both ways,
setup photos to the manager (with «Принято / Поправить»), the decision back to the operator.
At most 10 attempts; transport runs without a database write lock; the sent message id is kept
so a Telegram reply to the notice lands in the right shoot."""
import json, os, threading
import core, bot, shoots
_lock = threading.Lock()


def origin():
    return os.environ.get('RENN_PUBLIC_ORIGIN', '').rstrip('/')


def link(shoot_id):
    base = origin()
    return f'\n{base}/shoots?id={shoot_id}' if base else '\nОткройте раздел «Съёмки» в кабинете.'


def _clip(value, n=300):
    return ' '.join(str(value or '').split())[:n]


def compose(c, row):
    """(method, payload) for one queued notice, or None when it is no longer relevant."""
    s = c.execute('SELECT * FROM shoot WHERE id=?', (row['shoot_id'],)).fetchone()
    if not s:return None
    head = f"{_clip(s['city'], 60)}, {_clip(s['date_text'], 30)}"
    kind, ref = row['kind'], row['ref']
    if kind == 'brief':
        b = c.execute('SELECT * FROM shoot_brief WHERE id=?', (ref,)).fetchone()
        if not b:return None
        latest = c.execute('SELECT MAX(version) FROM shoot_brief WHERE shoot_id=?', (s['id'],)).fetchone()[0]
        if b['version'] != latest:return None  # a newer version replaced it
        loc = c.execute('SELECT name,address FROM shoot_location WHERE id=?', (b['location_id'],)).fetchone() if b['location_id'] else None
        parts = [f"ТЗ на съёмку · {head} · версия {b['version']}", f"Адрес: {_clip(s['address'] or s['institution'], 200) or 'уточняется'}"]
        if loc:parts.append(f"Локация: {_clip(loc['name'], 120)}")
        if s['drive_url']:parts.append(f"Папка для материала: {s['drive_url']}")
        parts.append('')
        parts.append(_clip(b['body'], 1500))
        text = '\n'.join(parts) + '\n\nРегламент, референсы и чек-лист перед REC — в кабинете.' + link(s['id']) + '\nНа вопросы отвечайте ответом (reply) на это сообщение.'
        return 'sendMessage', {'text': text[:4000], 'reply_markup': {'inline_keyboard': [[{'text': 'Прочитал ТЗ', 'callback_data': f"sb:{b['id']}"}]]}}
    if kind == 'ack':
        return 'sendMessage', {'text': f"Оператор подтвердил ТЗ · {head} · версия {json.loads(row['payload']).get('version')}"}
    if kind == 'message':
        m = c.execute('SELECT * FROM shoot_message WHERE id=?', (ref,)).fetchone()
        if not m:return None
        who = 'Оператор' if m['side'] == 'operator' else 'Менеджер'
        return 'sendMessage', {'text': f"{who} · {head}\n{_clip(m['body'], 1800)}\n\nОтветьте (reply) на это сообщение, и ответ попадёт в съёмку." + link(s['id'])}
    if kind == 'setup':
        ch = c.execute('SELECT * FROM setup_check WHERE id=?', (ref,)).fetchone()
        if not ch or ch['status'] != 'pending':return None
        reg = shoots.regulation(c, s['order_id'])
        ticks = json.loads(ch['checklist']);total = len(reg['checklist'])
        photos = json.loads(ch['photos'])
        urls = [v for k, v in photos if k == 'url']
        caption = f"Кадр перед REC · {head}\nЧек-лист: {len(ticks)} из {total}" + (f"\n{_clip(ch['note'], 300)}" if ch['note'] else '') + \
                  (('\n' + '\n'.join(urls[:5])) if urls else '') + link(s['id'])
        buttons = {'inline_keyboard': [[{'text': 'Принято', 'callback_data': f"sc:{ch['id']}:ok"}, {'text': 'Поправить', 'callback_data': f"sc:{ch['id']}:fix"}]]}
        files = [v for k, v in photos if k == 'tg']
        if files:return 'sendPhoto', {'photo': files[0], 'caption': caption[:1000], 'reply_markup': buttons}
        return 'sendMessage', {'text': caption, 'reply_markup': buttons}
    if kind == 'setup_photo':
        ch = c.execute('SELECT status FROM setup_check WHERE id=?', (ref.split(':')[0],)).fetchone()
        if not ch or ch['status'] != 'pending':return None
        return 'sendPhoto', {'photo': json.loads(row['payload'])['file'], 'caption': f'Ещё фото к проверке · {head}'}
    if kind in ('setup_ok', 'setup_fix'):
        comment = json.loads(row['payload']).get('comment', '')
        if kind == 'setup_ok':return 'sendMessage', {'text': f"Кадр принят · {head}. Можно писать." + (f"\n{_clip(comment, 500)}" if comment else '')}
        return 'sendMessage', {'text': f"Кадр нужно поправить · {head}\n{_clip(comment, 800)}\nПришлите новое фото после правки."}
    return None


def flush():
    if not _lock.acquire(blocking=False):return {'status': 'busy'}
    try:return _flush()
    finally:_lock.release()


def _flush():
    with core.connect() as c:
        shoots.schema(c)
        rows = c.execute('SELECT * FROM shoot_notice WHERE sent=0 AND attempts<10 ORDER BY created_at LIMIT 20').fetchall()
    sent = 0
    for row in rows:
        with core.connect() as c:
            msg = compose(c, row)
            if msg is None:
                c.execute('UPDATE shoot_notice SET sent=-1 WHERE id=?', (row['id'],));continue
            c.execute('UPDATE shoot_notice SET attempts=attempts+1 WHERE id=?', (row['id'],))
        method, payload = msg
        try:result = bot.call(method, {'chat_id': row['chat_id'], **payload})
        except Exception:continue
        message_id = result.get('message_id') if isinstance(result, dict) else None
        with core.connect() as c:c.execute('UPDATE shoot_notice SET sent=1,tg_message_id=? WHERE id=?', (message_id, row['id']))
        sent += 1
    return {'sent': sent}


def telegram_file(file_id):
    """Bytes of a photo the operator sent to the bot (for the cabinet). The token never leaves this process."""
    import urllib.request
    info = bot.call('getFile', {'file_id': file_id})
    path = info.get('file_path') if isinstance(info, dict) else None
    if not path or '..' in path:raise RuntimeError('Telegram file unavailable')
    try:
        with urllib.request.urlopen('https://api.telegram.org/file/bot' + bot.token() + '/' + path, timeout=30) as r:
            raw = r.read(10 * 1024 * 1024 + 1)
    except Exception:raise RuntimeError('Telegram file unavailable') from None
    if len(raw) > 10 * 1024 * 1024:raise RuntimeError('Telegram file too large')
    return raw
