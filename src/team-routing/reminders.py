"""Daily manager reminders and repeat-request view.
Default reminder time is 10:00 in RENN_REMINDER_TZ (Europe/Moscow unless configured); each manager can change the time with /remind HH:MM or in the cabinet.
Reminders list active projects without roles (managed by this person) and contacts that sent several requests.
Contacts and request ids are shown only to the owner and to managers holding contacts:read."""
import os, re, json, time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import config, core, documents

DEFAULT_TIME = '10:00'
DEFAULT_ZONE = 'Europe/Moscow'
TIME_RE = re.compile(r'^([01]\d|2[0-3]):[0-5]\d$')
CLOSED_STATUSES = ('cancelled', 'closed', 'done', 'completed')
REPEAT_WINDOW_DAYS = 60

def zone_name():
    name = config.get('RENN_REMINDER_TZ', DEFAULT_ZONE)
    try: ZoneInfo(name)
    except Exception: return DEFAULT_ZONE
    return name

def schema(c):
    c.execute('CREATE TABLE IF NOT EXISTS reminder_setting(account_id TEXT PRIMARY KEY,hhmm TEXT NOT NULL)')
    c.execute('CREATE TABLE IF NOT EXISTS reminder_log(account_id TEXT NOT NULL,day TEXT NOT NULL,PRIMARY KEY(account_id,day))')
    c.execute('CREATE TABLE IF NOT EXISTS reminder_failure(account_id TEXT NOT NULL,day TEXT NOT NULL,n INTEGER NOT NULL,PRIMARY KEY(account_id,day))')
    have = {r[1] for r in c.execute('PRAGMA table_info(reminder_failure)')}
    if 'last_at' not in have: c.execute('ALTER TABLE reminder_failure ADD COLUMN last_at REAL')
    if 'permanent' not in have: c.execute('ALTER TABLE reminder_failure ADD COLUMN permanent INTEGER NOT NULL DEFAULT 0')
    documents.schema_orders(c)
    c.execute('CREATE TABLE IF NOT EXISTS intake(id TEXT PRIMARY KEY,kind TEXT,payload TEXT,created_at TEXT)')

def set_time(c, actor, hhmm):
    if not actor or actor.get('role') not in ('owner', 'manager'):raise PermissionError('Нет доступа')
    if not isinstance(hhmm, str) or not TIME_RE.match(hhmm.strip()):raise ValueError('Время в формате ЧЧ:ММ, например 09:30')
    schema(c)
    c.execute('INSERT INTO reminder_setting VALUES(?,?) ON CONFLICT(account_id) DO UPDATE SET hhmm=excluded.hhmm', (actor['id'], hhmm.strip()))
    return {'status': 'saved', 'time': hhmm.strip()}

def get_time(c, account_id):
    schema(c)
    row = c.execute('SELECT hhmm FROM reminder_setting WHERE account_id=?', (account_id,)).fetchone()
    return row[0] if row else DEFAULT_TIME

def can_see_contacts(actor):
    return actor.get('role') == 'owner' or 'contacts:read' in (actor.get('permissions') or [])

def normalize_contact(value):
    v = str(value or '').strip().lower()
    digits = re.sub(r'\D', '', v)
    if len(digits) >= 7 and re.fullmatch(r'[\d\s()+.\-]+', v): return digits
    return re.sub(r'\s+', '', v)

def digest(c, actor, now=None):
    """What this person must look at: active projects without roles they manage, and repeat requests from the same contact."""
    schema(c)
    now = now or datetime.now(timezone.utc)
    now_iso = now.isoformat()
    base = ("SELECT o.id,o.title,o.start FROM orders o {join} WHERE {who} NOT EXISTS (SELECT 1 FROM role_slot r WHERE r.order_id=o.id) "
            "AND o.status NOT IN (%s) AND (o.end IS NULL OR o.end>=?) ORDER BY o.start" % ','.join('?' * len(CLOSED_STATUSES)))
    if actor.get('role') == 'owner':
        scope = c.execute(base.format(join='', who=''), (*CLOSED_STATUSES, now_iso)).fetchall()
    else:
        scope = c.execute(base.format(join='JOIN order_manager m ON m.order_id=o.id', who='m.account_id=? AND'), (actor['id'], *CLOSED_STATUSES, now_iso)).fetchall()
    cutoff = (now - timedelta(days=REPEAT_WINDOW_DAYS)).isoformat()
    groups = {}
    for ident, contact in c.execute("SELECT id, json_extract(payload,'$.contact') FROM intake WHERE kind='client' AND (created_at IS NULL OR created_at>=?)", (cutoff,)):
        key = normalize_contact(contact)
        if not key: continue
        g = groups.setdefault(key, {'contact': str(contact).strip(), 'ids': []})
        g['ids'].append(ident)
    repeats = sorted((g for g in groups.values() if len(g['ids']) > 1), key=lambda g: -len(g['ids']))[:200]
    show = can_see_contacts(actor)
    return {'no_role': [{'order_id': r[0], 'title': r[1], 'start': r[2]} for r in scope],
            'repeats': [({'contact': g['contact'], 'count': len(g['ids']), 'intake_ids': g['ids']} if show else {'count': len(g['ids'])}) for g in repeats]}

def due(c, now=None):
    """Managers and owners whose reminder time has passed today (local time) and who have not got today's reminder yet."""
    schema(c)
    now = now or datetime.now(timezone.utc)
    local = now.astimezone(ZoneInfo(zone_name()))
    today = local.strftime('%Y-%m-%d'); hhmm_now = local.strftime('%H:%M')
    from auth import connect as auth_connect
    with auth_connect() as a:
        people = [dict(r) for r in a.execute("SELECT id,username,role,permissions FROM account WHERE role IN ('manager','owner') AND active=1")]
    out = []
    for m in people:
        if get_time(c, m['id']) > hhmm_now: continue
        if c.execute('SELECT 1 FROM reminder_log WHERE account_id=? AND day=?', (m['id'], today)).fetchone(): continue
        tg = c.execute('SELECT telegram_id FROM telegram_account WHERE account_id=?', (m['id'],)).fetchone()
        if not tg: continue
        d = digest(c, dict(m, permissions=json.loads(m['permissions'] or '[]')), now)
        if not d['no_role'] and not d['repeats']:
            c.execute('INSERT OR IGNORE INTO reminder_log VALUES(?,?)', (m['id'], today)); continue
        out.append({'account_id': m['id'], 'telegram_id': tg[0], 'day': today, 'digest': d})
    return out

def text_for(d):
    lines = ['RENN Prod · напоминание на сегодня']
    if d['no_role']:
        lines.append('Проекты без роли (%d):' % len(d['no_role']))
        lines += ['• %s · %s' % (p['title'], (p['start'] or '')[:10]) for p in d['no_role'][:15]]
    if d['repeats']:
        lines.append('Повторные заявки от одного контакта (%d):' % len(d['repeats']))
        for r in d['repeats'][:15]:
            lines.append('• %s — заявок: %d' % (r['contact'], r['count']) if r.get('contact') else '• заявок от одного контакта: %d' % r['count'])
        if any('contact' not in r for r in d['repeats']):
            lines.append('Контакты видны при праве contacts:read.')
    lines.append('Время напоминания меняется командой /remind ЧЧ:ММ.')
    return '\n'.join(lines)

MAX_FAILURES_PER_DAY = 8
BACKOFF_SECONDS = (300, 1800, 7200)   # wait after the 1st, 2nd, 3rd+ failed send
PERMANENT_CODES = (400, 403)          # blocked bot or unknown chat: retrying today is pointless
_UNLOGGED = set()                     # sent but not yet written to reminder_log (database was busy)

def _mark_sent(connect, account_id, day, tries=3):
    for i in range(tries):
        try:
            with connect() as c:
                c.execute('INSERT OR IGNORE INTO reminder_log VALUES(?,?)', (account_id, day))
            return True
        except Exception:
            time.sleep(0.05 * (i + 1))
    return False

def flush_with(connect, sender, now=None):
    """Production path: read due reminders in a short transaction, send without holding the database, then mark sent.
    Failed sends back off (5 min, 30 min, 2 h) up to MAX_FAILURES_PER_DAY, and a blocked bot closes the day at once.
    A database error for one person never stops the others, and a sent message is never repeated because its log write failed."""
    with connect() as c:
        schema(c)
        items = due(c, now)
    stamp = (now or datetime.now(timezone.utc)).timestamp()
    sent = 0
    for item in items:
        key = (item['account_id'], item['day'])
        if key in _UNLOGGED:
            if _mark_sent(connect, *key, tries=1): _UNLOGGED.discard(key)
            continue
        try:
            with connect() as c:
                row = c.execute('SELECT n,last_at,permanent FROM reminder_failure WHERE account_id=? AND day=?', key).fetchone()
        except Exception:
            continue
        if row:
            n, last_at, permanent = row
            if permanent or n >= MAX_FAILURES_PER_DAY: continue
            if last_at and stamp < last_at + BACKOFF_SECONDS[min(n, len(BACKOFF_SECONDS)) - 1]: continue
        try:
            sender(item['telegram_id'], text_for(item['digest']))
        except Exception as e:
            try:
                with connect() as c:
                    c.execute('INSERT INTO reminder_failure(account_id,day,n,last_at,permanent) VALUES(?,?,1,?,?) '
                              'ON CONFLICT(account_id,day) DO UPDATE SET n=n+1,last_at=excluded.last_at,permanent=excluded.permanent',
                              (*key, stamp, int(getattr(e, 'code', None) in PERMANENT_CODES)))
            except Exception:
                pass
            continue
        sent += 1
        if not _mark_sent(connect, *key): _UNLOGGED.add(key)
    return sent

def flush(c, sender, now=None):
    """Sends due reminders through sender(telegram_id, text) on an open connection. Marks a day as sent only after the send succeeded."""
    sent = 0
    for item in due(c, now):
        try:
            sender(item['telegram_id'], text_for(item['digest']))
        except Exception:
            continue
        c.execute('INSERT OR IGNORE INTO reminder_log VALUES(?,?)', (item['account_id'], item['day']))
        sent += 1
    return sent
