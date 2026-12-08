"""Shoots inside a project: speakers, candidate locations, versioned briefs with read receipts,
a shared setup regulation, a photo check before REC and per-shoot messages.

Who sees what:
- owner and the project's manager: everything, and they decide (approve locations, publish briefs, accept the setup);
- producer of the project: everything except fees; messages only when the manager turns that on for the project;
- operator: only the shoots they are assigned to, the approved location, the latest published brief,
  the regulation, the Google Drive folder, their own messages and setup checks.
Telegram notices go through shoot_notice (an outbox); see shoot_delivery.py."""
import json, os, re, shutil
from pathlib import Path
import core, documents, projects

URL_RE = re.compile(r'^https?://[^\s<>"\']{3,480}$')
MEDIA_RE = re.compile(r'^/shoot-media/[A-Za-z0-9._-]{1,120}$')
MEDIA = (Path(os.environ['RENN_DATA_DIR']) if os.environ.get('RENN_DATA_DIR') else core.ROOT / 'data') / 'shoot-media'
IMAGE_EXT = ('.jpg', '.jpeg', '.png', '.webp')
FIT = ('hi', 'mid', 'lo')
LOC_STATUS = ('sel', 'cand', 'rej')
LOC_ASK = ('none', 'sent', 'yes', 'no')
SHOOT_STATUS = ('prep', 'brief', 'ready', 'filming', 'delivered')
STAGES = ('request', 'preprod', 'shooting', 'editing', 'delivery', 'done')

# Default regulation, taken from the December 2026 pre-production board.
DEFAULT_REGULATION = {
    'camera': [
        ['Фокусное', '70 мм'], ['Диафрагма', 'f/4'], ['Дистанция до героя', '2 м'], ['Угол', '45° от носа, слева'],
        ['Высота камеры', 'уровень рта'], ['Крупность', 'по грудь, лицо в правой трети, ближний (левый) глаз на верхней правой линии'],
        ['Формат', '4K, 25p, 1/50'], ['Профиль', 'S-Log3 / S-Gamut3.Cine, базовое ISO'], ['Баланс белого', '5600 K, вручную']],
    'light': [
        ['Посадка', 'гость левым плечом к камере, говорит вперёд, в ноутбук'],
        ['Рисующий', 'софтбокс, 45° с противоположной от камеры стороны, ~1,2–1,5 м, чуть выше глаз, наклон вниз'],
        ['Контровой', '45° от затылка по левую руку героя, ~2 м высота'],
        ['Тень', 'со стороны камеры заполнения нет; если светло, ставим чёрный флаг'],
        ['Ноутбук', 'перед героем, 0,5–1,5 м, вне кадра, экран на уровне глаз'],
        ['Петличка', 'строго по центру груди, на одежде, не сбоку'], ['Резервный звук', 'рекордер или пушка вне кадра']],
    'checklist': [
        'Фото кадра с камеры: крупность, лицо в правой трети, глаз на линии', 'Фото площадки сбоку: камера, свет, ноутбук, гость',
        'Камера 70 мм, f/4, 2 м, 45° слева, на уровне рта', 'Рисующий с противоположной стороны, контровой сзади слева',
        'Со стороны камеры тень (флаг, если нужно)', 'Петличка по центру груди, тестовая запись 10 секунд', 'Резервный звук пишет',
        'Верхний свет не мерцает, окна закрыты или учтены', 'Батареи и карты: запас на 2 часа']}


def schema(c):
    documents.schema_orders(c)
    c.executescript('''
    CREATE TABLE IF NOT EXISTS shoot(id TEXT PRIMARY KEY,order_id TEXT NOT NULL REFERENCES orders(id),ext_id TEXT,city TEXT NOT NULL,
      date_text TEXT NOT NULL DEFAULT '',timezone TEXT NOT NULL DEFAULT 'UTC',institution TEXT NOT NULL DEFAULT '',address TEXT NOT NULL DEFAULT '',
      operator_id TEXT REFERENCES specialist(id),operator_label TEXT NOT NULL DEFAULT '',drive_url TEXT NOT NULL DEFAULT '',kit TEXT NOT NULL DEFAULT '[]',
      status TEXT NOT NULL DEFAULT 'prep',created_at TEXT NOT NULL,updated_at TEXT NOT NULL,UNIQUE(order_id,ext_id));
    CREATE TABLE IF NOT EXISTS shoot_speaker(id TEXT PRIMARY KEY,shoot_id TEXT NOT NULL REFERENCES shoot(id) ON DELETE CASCADE,name TEXT NOT NULL,
      kind TEXT NOT NULL DEFAULT '',role TEXT NOT NULL DEFAULT '',film TEXT NOT NULL DEFAULT '',fit TEXT NOT NULL DEFAULT '',src TEXT NOT NULL DEFAULT '',
      pending INTEGER NOT NULL DEFAULT 0,position INTEGER NOT NULL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS shoot_location(id TEXT PRIMARY KEY,shoot_id TEXT NOT NULL REFERENCES shoot(id) ON DELETE CASCADE,ext_id TEXT,name TEXT NOT NULL,
      name_en TEXT NOT NULL DEFAULT '',address TEXT NOT NULL DEFAULT '',contact TEXT NOT NULL DEFAULT '',fit TEXT NOT NULL DEFAULT 'mid',why TEXT NOT NULL DEFAULT '',
      risk TEXT NOT NULL DEFAULT '',photos TEXT NOT NULL DEFAULT '[]',status TEXT NOT NULL DEFAULT 'cand',ask TEXT NOT NULL DEFAULT 'none',
      proposed_by TEXT,created_at TEXT NOT NULL,UNIQUE(shoot_id,ext_id));
    CREATE TABLE IF NOT EXISTS regulation(id TEXT PRIMARY KEY,title TEXT NOT NULL,body TEXT NOT NULL,created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS shoot_brief(id TEXT PRIMARY KEY,shoot_id TEXT NOT NULL REFERENCES shoot(id) ON DELETE CASCADE,version INTEGER NOT NULL,
      body TEXT NOT NULL,location_id TEXT,regulation_id TEXT,published_by TEXT,published_at TEXT NOT NULL,UNIQUE(shoot_id,version));
    CREATE TABLE IF NOT EXISTS shoot_brief_ack(brief_id TEXT NOT NULL REFERENCES shoot_brief(id) ON DELETE CASCADE,specialist_id TEXT NOT NULL,at TEXT NOT NULL,
      PRIMARY KEY(brief_id,specialist_id));
    CREATE TABLE IF NOT EXISTS shoot_message(id TEXT PRIMARY KEY,shoot_id TEXT NOT NULL REFERENCES shoot(id) ON DELETE CASCADE,side TEXT NOT NULL,
      author TEXT NOT NULL,author_name TEXT NOT NULL DEFAULT '',body TEXT NOT NULL,created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS setup_check(id TEXT PRIMARY KEY,shoot_id TEXT NOT NULL REFERENCES shoot(id) ON DELETE CASCADE,specialist_id TEXT NOT NULL,
      photos TEXT NOT NULL DEFAULT '[]',checklist TEXT NOT NULL DEFAULT '[]',note TEXT NOT NULL DEFAULT '',status TEXT NOT NULL DEFAULT 'pending',
      comment TEXT NOT NULL DEFAULT '',created_at TEXT NOT NULL,decided_at TEXT,decided_by TEXT);
    CREATE TABLE IF NOT EXISTS project_setting(order_id TEXT PRIMARY KEY REFERENCES orders(id),stage TEXT NOT NULL DEFAULT 'preprod',
      producer_sees_chat INTEGER NOT NULL DEFAULT 0,regulation_id TEXT);
    CREATE TABLE IF NOT EXISTS project_film(id TEXT PRIMARY KEY,order_id TEXT NOT NULL REFERENCES orders(id),ext_id TEXT,name TEXT NOT NULL,doc TEXT NOT NULL DEFAULT '',
      UNIQUE(order_id,ext_id));
    CREATE TABLE IF NOT EXISTS shoot_notice(id TEXT PRIMARY KEY,shoot_id TEXT NOT NULL,kind TEXT NOT NULL,ref TEXT NOT NULL,chat_id INTEGER NOT NULL,
      payload TEXT NOT NULL,attempts INTEGER NOT NULL DEFAULT 0,sent INTEGER NOT NULL DEFAULT 0,tg_message_id INTEGER,created_at TEXT NOT NULL,
      UNIQUE(kind,ref,chat_id));
    ''')
    if 'film_id' not in {r['name'] for r in c.execute('PRAGMA table_info(shoot)')}:
        c.execute('ALTER TABLE shoot ADD COLUMN film_id TEXT REFERENCES project_film(id)')
    loc_cols = {r['name'] for r in c.execute('PRAGMA table_info(shoot_location)')}
    if 'links' not in loc_cols:c.execute("ALTER TABLE shoot_location ADD COLUMN links TEXT NOT NULL DEFAULT '[]'")
    if 'pin' not in loc_cols:c.execute("ALTER TABLE shoot_location ADD COLUMN pin TEXT NOT NULL DEFAULT ''")
    shoot_cols = {r['name'] for r in c.execute('PRAGMA table_info(shoot)')}
    if 'map' not in shoot_cols:c.execute("ALTER TABLE shoot ADD COLUMN map TEXT NOT NULL DEFAULT '{}'")
    if 'schedule' not in shoot_cols:c.execute("ALTER TABLE shoot ADD COLUMN schedule TEXT NOT NULL DEFAULT '{}'")
    if 'timing' not in {r['name'] for r in c.execute('PRAGMA table_info(project_setting)')}:
        c.execute("ALTER TABLE project_setting ADD COLUMN timing TEXT NOT NULL DEFAULT '{}'")


# ---------- small helpers ----------

def _text(value, field, limit, required=False):
    if value is None:value = ''
    if not isinstance(value, str):raise ValueError(f'{field}: нужен текст')
    value = value.strip()
    if required and not value:raise ValueError(f'{field}: обязательное поле')
    if len(value) > limit:raise ValueError(f'{field}: не больше {limit} символов')
    return value

def _url(value, field='Ссылка', required=False):
    value = _text(value, field, 480, required)
    if value and not URL_RE.match(value):raise ValueError(f'{field}: нужна ссылка https:// без пробелов')
    return value

def _shoot(c, shoot_id):
    row = c.execute('SELECT * FROM shoot WHERE id=?', (shoot_id,)).fetchone()
    if not row:raise ValueError('Съёмка не найдена')
    return row

def level(c, actor, shoot_id):
    """'owner', 'manager', 'producer', 'operator' or None."""
    schema(c)
    s = _shoot(c, shoot_id)
    lvl = projects.access_level(c, actor, s['order_id'])
    if lvl:return lvl
    if actor and actor.get('role') == 'employee' and actor.get('specialist_id') and actor['specialist_id'] == s['operator_id']:
        return 'operator'
    return None

def _need(c, actor, shoot_id, levels):
    lvl = level(c, actor, shoot_id)
    if lvl not in levels:raise PermissionError('Нет доступа к этой съёмке')
    return lvl

def _need_project(c, actor, order_id, levels):
    schema(c)
    return projects._need(c, actor, order_id, levels)

def _settings(c, order_id):
    schema(c)
    c.execute('INSERT OR IGNORE INTO project_setting(order_id) VALUES(?)', (order_id,))
    return c.execute('SELECT * FROM project_setting WHERE order_id=?', (order_id,)).fetchone()

def regulation(c, order_id=None):
    schema(c)
    reg_id = _settings(c, order_id)['regulation_id'] if order_id else None
    row = c.execute('SELECT * FROM regulation WHERE id=?', (reg_id,)).fetchone() if reg_id else None
    if not row:
        row = c.execute("SELECT * FROM regulation WHERE id='default'").fetchone()
        if not row:
            c.execute("INSERT INTO regulation VALUES('default','Регламент интервью v1',?,?)", (json.dumps(DEFAULT_REGULATION, ensure_ascii=False), core.now()))
            row = c.execute("SELECT * FROM regulation WHERE id='default'").fetchone()
    return {'id': row['id'], 'title': row['title'], **json.loads(row['body'])}

def set_regulation(c, actor, order_id, body):
    """Save the project's own regulation (a copy, so other projects keep theirs)."""
    _need_project(c, actor, order_id, ('owner', 'manager'))
    if not isinstance(body, dict):raise ValueError('Регламент: нужен объект')
    clean = {}
    for key in ('camera', 'light'):
        rows = body.get(key) or []
        if not isinstance(rows, list) or len(rows) > 40:raise ValueError('Регламент: до 40 строк')
        clean[key] = [[_text(r[0], 'Параметр', 80, True), _text(r[1], 'Значение', 300, True)] for r in rows if isinstance(r, list) and len(r) == 2]
    items = body.get('checklist') or []
    if not isinstance(items, list) or len(items) > 30:raise ValueError('Чек-лист: до 30 пунктов')
    clean['checklist'] = [_text(x, 'Пункт', 200, True) for x in items]
    title = _text(body.get('title') or 'Регламент проекта', 'Название', 120, True)
    ident = core.uid()
    c.execute('INSERT INTO regulation VALUES(?,?,?,?)', (ident, title, json.dumps(clean, ensure_ascii=False), core.now()))
    _settings(c, order_id)
    c.execute('UPDATE project_setting SET regulation_id=? WHERE order_id=?', (ident, order_id))
    return {'status': 'saved', 'id': ident}


# ---------- shoot-day timing ----------

# Minutes. Setup is one operator bringing in and tuning camera, light and sound.
DEFAULT_TIMING = {'arrive': 15, 'setup': 120, 'interview': 90, 'beauty': 120, 'wrap': 30, 'travel': 20}
TIME_RE = re.compile(r'^([01]\d|2[0-3]):[0-5]\d$')

def timing_norms(c, order_id):
    raw = json.loads(_settings(c, order_id)['timing'] or '{}')
    return {k: int(raw.get(k, v)) for k, v in DEFAULT_TIMING.items()}

def set_timing_norms(c, actor, order_id, norms):
    _need_project(c, actor, order_id, ('owner', 'manager'))
    if not isinstance(norms, dict):raise ValueError('Нормы: нужен объект')
    clean = {}
    for key in DEFAULT_TIMING:
        value = norms.get(key, DEFAULT_TIMING[key])
        if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= 600:raise ValueError('Нормы: целые минуты от 0 до 600')
        clean[key] = value
    _settings(c, order_id)
    c.execute('UPDATE project_setting SET timing=? WHERE order_id=?', (json.dumps(clean), order_id))
    return {'status': 'saved', 'timing': clean}

def set_schedule(c, actor, shoot_id, p):
    """start 'HH:MM', window_end 'HH:MM' or '', points: [{location_id|label, interview, beauty, travel}] in the order we visit them."""
    _need(c, actor, shoot_id, ('owner', 'manager'))
    if not isinstance(p, dict):raise ValueError('Тайминг: нужен объект')
    start = _text(p.get('start') or '09:00', 'Начало', 5)
    end = _text(p.get('window_end'), 'Окно до', 5)
    if not TIME_RE.match(start) or (end and not TIME_RE.match(end)):raise ValueError('Время в формате ЧЧ:ММ')
    points = p.get('points') or []
    if not isinstance(points, list) or len(points) > 12:raise ValueError('Тайминг: до 12 точек')
    clean = []
    for pt in points:
        if not isinstance(pt, dict):raise ValueError('Точка: нужен объект')
        loc = pt.get('location_id') or None
        if loc and not c.execute('SELECT 1 FROM shoot_location WHERE id=? AND shoot_id=?', (loc, shoot_id)).fetchone():raise ValueError('Локация не найдена')
        label = _text(pt.get('label'), 'Название точки', 120)
        if not loc and not label:raise ValueError('У точки нужна локация или название')
        travel = pt.get('travel')
        if travel is not None and (not isinstance(travel, int) or isinstance(travel, bool) or not 0 <= travel <= 600):raise ValueError('Переезд: минуты от 0 до 600')
        interview, beauty = bool(pt.get('interview')), bool(pt.get('beauty'))
        if not interview and not beauty:raise ValueError('На точке нужно интервью или бьюти-шоты')
        clean.append({'location_id': loc, 'label': label, 'interview': interview, 'beauty': beauty, 'travel': travel})
    c.execute('UPDATE shoot SET schedule=?,updated_at=? WHERE id=?', (json.dumps({'start': start, 'window_end': end, 'points': clean}, ensure_ascii=False), core.now(), shoot_id))
    return {'status': 'saved'}

def day_plan(c, s):
    """The shoot day as blocks with clock times, total and whether it fits the institute's window."""
    plan = json.loads(s['schedule'] or '{}')
    norms = timing_norms(c, s['order_id'])
    if not plan.get('points'):return {'start': plan.get('start', ''), 'window_end': plan.get('window_end', ''), 'points': [], 'blocks': [], 'norms': norms}
    h, m = map(int, plan['start'].split(':'));t = h * 60 + m;t0 = t;blocks = []
    def add(kind, minutes, where=''):
        nonlocal t
        if minutes:blocks.append({'kind': kind, 'where': where, 'start': t, 'end': t + minutes, 'minutes': minutes});t += minutes
    for i, pt in enumerate(plan['points']):
        where = pt['label']
        if pt['location_id']:
            row = c.execute('SELECT name FROM shoot_location WHERE id=?', (pt['location_id'],)).fetchone()
            where = row['name'] if row else where
        if i:add('travel', norms['travel'] if pt['travel'] is None else pt['travel'], where)
        add('arrive', norms['arrive'], where)
        if pt['interview']:add('setup', norms['setup'], where);add('interview', norms['interview'], where)
        if pt['beauty']:add('beauty', norms['beauty'], where)
    add('wrap', norms['wrap'])
    clock = lambda x: f'{x // 60 % 24:02d}:{x % 60:02d}' + (' +1' if x >= 1440 else '')
    for b in blocks:b['from'], b['to'] = clock(b['start']), clock(b['end'])
    fits = None
    if plan.get('window_end'):
        eh, em = map(int, plan['window_end'].split(':'));fits = t <= eh * 60 + em
    return {'start': plan['start'], 'window_end': plan.get('window_end', ''), 'points': plan['points'], 'blocks': blocks,
            'end': clock(t), 'total': t - t0, 'fits': fits, 'norms': norms}


# ---------- project level ----------

def project_overview(c, actor, order_id):
    lvl = _need_project(c, actor, order_id, ('owner', 'manager', 'producer'))
    st = _settings(c, order_id)
    rows = c.execute('SELECT * FROM shoot WHERE order_id=? ORDER BY date_text,city', (order_id,)).fetchall()
    return {'order_id': order_id, 'level': lvl, 'stage': st['stage'], 'stages': list(STAGES), 'producer_sees_chat': bool(st['producer_sees_chat']),
            'regulation': regulation(c, order_id), 'shoots': [_summary(c, r) for r in rows], 'timing': timing_norms(c, order_id),
            'films': [dict(r) for r in c.execute('SELECT id,name,doc FROM project_film WHERE order_id=? ORDER BY name', (order_id,))]}

def _summary(c, r):
    brief = c.execute('SELECT id,version FROM shoot_brief WHERE shoot_id=? ORDER BY version DESC LIMIT 1', (r['id'],)).fetchone()
    acked = bool(brief and r['operator_id'] and c.execute('SELECT 1 FROM shoot_brief_ack WHERE brief_id=? AND specialist_id=?', (brief['id'], r['operator_id'])).fetchone())
    check = c.execute('SELECT status FROM setup_check WHERE shoot_id=? ORDER BY created_at DESC LIMIT 1', (r['id'],)).fetchone()
    film = c.execute('SELECT name FROM project_film WHERE id=?', (r['film_id'],)).fetchone() if r['film_id'] else None
    return {'id': r['id'], 'film': film['name'] if film else '', 'city': r['city'], 'date': r['date_text'], 'institution': r['institution'], 'status': r['status'],
            'operator': _operator_name(c, r), 'brief_version': brief['version'] if brief else 0, 'brief_acked': acked,
            'setup': check['status'] if check else None,
            'locations': c.execute("SELECT COUNT(*) FROM shoot_location WHERE shoot_id=? AND status!='rej'", (r['id'],)).fetchone()[0]}

def _operator_name(c, r):
    if r['operator_id']:
        p = c.execute('SELECT name FROM specialist WHERE id=?', (r['operator_id'],)).fetchone()
        if p:return p['name']
    return r['operator_label'] or ''

def set_stage(c, actor, order_id, stage):
    _need_project(c, actor, order_id, ('owner', 'manager'))
    if stage not in STAGES:raise ValueError('Неизвестный этап')
    _settings(c, order_id)
    c.execute('UPDATE project_setting SET stage=? WHERE order_id=?', (stage, order_id))
    return {'status': 'saved', 'stage': stage}

def set_producer_chat(c, actor, order_id, enabled):
    _need_project(c, actor, order_id, ('owner', 'manager'))
    _settings(c, order_id)
    c.execute('UPDATE project_setting SET producer_sees_chat=? WHERE order_id=?', (1 if enabled else 0, order_id))
    return {'status': 'saved', 'producer_sees_chat': bool(enabled)}


# ---------- shoots ----------

SHOOT_FIELDS = {'city': 160, 'date_text': 40, 'timezone': 64, 'institution': 200, 'address': 300, 'operator_label': 120}

def _shoot_values(c, p, partial):
    out = {}
    for key, limit in SHOOT_FIELDS.items():
        if key in p or not partial:out[key] = _text(p.get(key), key, limit, required=(key == 'city' and not partial))
    if 'timezone' in out:
        out['timezone'] = out['timezone'] or 'UTC'
        try:core.ZoneInfo(out['timezone'])
        except Exception:raise ValueError('Неизвестный часовой пояс') from None
    if 'drive_url' in p or not partial:out['drive_url'] = _url(p.get('drive_url'), 'Папка Google Drive')
    if 'kit' in p or not partial:
        kit = p.get('kit') or []
        if not isinstance(kit, list) or len(kit) > 40:raise ValueError('Техника: список до 40 строк')
        out['kit'] = json.dumps([_text(x, 'Техника', 200, True) for x in kit], ensure_ascii=False)
    if 'status' in p:
        if p['status'] not in SHOOT_STATUS:raise ValueError('Неизвестный статус съёмки')
        out['status'] = p['status']
    if 'map' in p:out['map'] = json.dumps(_map(p.get('map')), ensure_ascii=False)
    if 'film_id' in p:
        film = p.get('film_id') or None
        if film and not c.execute('SELECT 1 FROM project_film WHERE id=?', (film,)).fetchone():raise ValueError('Фильм не найден')
        out['film_id'] = film
    if 'operator_id' in p:
        op = p.get('operator_id') or None
        if op and not c.execute('SELECT 1 FROM specialist WHERE id=?', (op,)).fetchone():raise ValueError('Оператор не найден')
        out['operator_id'] = op
    return out

def create_shoot(c, actor, order_id, p):
    _need_project(c, actor, order_id, ('owner', 'manager'))
    values = _shoot_values(c, p or {}, partial=False)
    ident = core.uid()
    values.update(id=ident, order_id=order_id, ext_id=_text((p or {}).get('ext_id'), 'ext_id', 64) or None, created_at=core.now(), updated_at=core.now())
    c.execute('INSERT INTO shoot(%s) VALUES(%s)' % (','.join(values), ','.join('?' * len(values))), list(values.values()))
    return {'status': 'saved', 'id': ident}

def update_shoot(c, actor, shoot_id, p):
    _need(c, actor, shoot_id, ('owner', 'manager'))
    values = _shoot_values(c, p or {}, partial=True)
    if not values:return {'status': 'unchanged'}
    values['updated_at'] = core.now()
    c.execute('UPDATE shoot SET %s WHERE id=?' % ','.join(k + '=?' for k in values), [*values.values(), shoot_id])
    return {'status': 'saved'}

def delete_shoot(c, actor, shoot_id):
    _need(c, actor, shoot_id, ('owner', 'manager'))
    c.execute('DELETE FROM shoot_notice WHERE shoot_id=?', (shoot_id,))
    c.execute('DELETE FROM shoot WHERE id=?', (shoot_id,))
    return {'status': 'removed'}


# ---------- speakers ----------

SPEAKER_FIELDS = {'name': 160, 'kind': 80, 'role': 1500, 'film': 1500, 'fit': 600, 'src': 600}

def save_speaker(c, actor, shoot_id, p):
    """Create (no id) or update a speaker. The manager and producer prepare speakers."""
    _need(c, actor, shoot_id, ('owner', 'manager', 'producer'))
    values = {k: _text(p.get(k), k, n, required=(k == 'name')) for k, n in SPEAKER_FIELDS.items()}
    values['pending'] = 1 if p.get('pending') else 0
    if p.get('id'):
        if not c.execute('SELECT 1 FROM shoot_speaker WHERE id=? AND shoot_id=?', (p['id'], shoot_id)).fetchone():raise ValueError('Спикер не найден')
        c.execute('UPDATE shoot_speaker SET %s WHERE id=?' % ','.join(k + '=?' for k in values), [*values.values(), p['id']])
        return {'status': 'saved', 'id': p['id']}
    ident = core.uid()
    pos = c.execute('SELECT COALESCE(MAX(position),0)+1 FROM shoot_speaker WHERE shoot_id=?', (shoot_id,)).fetchone()[0]
    values.update(id=ident, shoot_id=shoot_id, position=pos)
    c.execute('INSERT INTO shoot_speaker(%s) VALUES(%s)' % (','.join(values), ','.join('?' * len(values))), list(values.values()))
    return {'status': 'saved', 'id': ident}

def remove_speaker(c, actor, shoot_id, speaker_id):
    _need(c, actor, shoot_id, ('owner', 'manager'))
    c.execute('DELETE FROM shoot_speaker WHERE id=? AND shoot_id=?', (speaker_id, shoot_id))
    return {'status': 'removed'}


# ---------- locations ----------

LOC_FIELDS = {'name': 200, 'name_en': 300, 'address': 300, 'contact': 300, 'why': 1200, 'risk': 1200}

def _image(value, field='Фото'):
    """An https link or a picture stored on this server (/shoot-media/...)."""
    value = _text(value, field, 480, True)
    if MEDIA_RE.match(value):return value
    return _url(value, field, True)

def _map(value):
    """{img, cr, legend: [[pin, name, note]]}: a site map with numbered pins above the locations."""
    if not value:return {}
    if not isinstance(value, dict):raise ValueError('Карта: нужен объект')
    legend = value.get('legend') or []
    if not isinstance(legend, list) or len(legend) > 40:raise ValueError('Легенда: до 40 строк')
    rows = [[_text(r[0], 'Метка', 8, True), _text(r[1], 'Название', 160, True), _text(r[2] if len(r) > 2 else '', 'Описание', 400)]
            for r in legend if isinstance(r, list) and len(r) >= 2]
    return {'img': _image(value['img'], 'Карта') if value.get('img') else '', 'cr': _text(value.get('cr'), 'Подпись', 400), 'legend': rows}

def _photos(value):
    photos = value or []
    if not isinstance(photos, list) or len(photos) > 12:raise ValueError('Фото: до 12 ссылок')
    out = []
    for item in photos:
        src, caption = (item[0], item[1] if len(item) > 1 else '') if isinstance(item, list) and item else (item, '')
        out.append([_image(src), _text(caption, 'Подпись', 300)])
    return out

def _links(value):
    """[[caption, url], ...]: map, virtual tour, video."""
    links = value or []
    if not isinstance(links, list) or len(links) > 12:raise ValueError('Ссылки: до 12')
    out = []
    for item in links:
        if not isinstance(item, list) or len(item) != 2:raise ValueError('Ссылка: пара [подпись, url]')
        out.append([_text(item[0], 'Подпись', 120) or 'ссылка', _url(item[1], 'Ссылка', True)])
    return out

def save_location(c, actor, shoot_id, p):
    """Manager and producer propose rooms; only the manager changes status (sel/cand/rej) and the institute's answer."""
    lvl = _need(c, actor, shoot_id, ('owner', 'manager', 'producer'))
    values = {k: _text(p.get(k), k, n, required=(k == 'name')) for k, n in LOC_FIELDS.items()}
    fit = p.get('fit') or 'mid'
    if fit not in FIT:raise ValueError('Оценка локации: hi, mid или lo')
    values['fit'] = fit
    values['photos'] = json.dumps(_photos(p.get('photos')), ensure_ascii=False)
    values['links'] = json.dumps(_links(p.get('links')), ensure_ascii=False)
    values['pin'] = _text(p.get('pin'), 'Метка', 8)
    if p.get('id'):
        old = c.execute('SELECT * FROM shoot_location WHERE id=? AND shoot_id=?', (p['id'], shoot_id)).fetchone()
        if not old:raise ValueError('Локация не найдена')
        if lvl == 'producer' and old['proposed_by'] != actor['id']:raise PermissionError('Продюсер меняет только свои предложения')
        c.execute('UPDATE shoot_location SET %s WHERE id=?' % ','.join(k + '=?' for k in values), [*values.values(), p['id']])
        return {'status': 'saved', 'id': p['id']}
    ident = core.uid()
    values.update(id=ident, shoot_id=shoot_id, ext_id=_text(p.get('ext_id'), 'ext_id', 64) or None, proposed_by=actor['id'], created_at=core.now(), status='cand', ask='none')
    c.execute('INSERT INTO shoot_location(%s) VALUES(%s)' % (','.join(values), ','.join('?' * len(values))), list(values.values()))
    return {'status': 'saved', 'id': ident}

def set_location_status(c, actor, shoot_id, location_id, status=None, ask=None):
    _need(c, actor, shoot_id, ('owner', 'manager'))
    if not c.execute('SELECT 1 FROM shoot_location WHERE id=? AND shoot_id=?', (location_id, shoot_id)).fetchone():raise ValueError('Локация не найдена')
    if status is not None:
        if status not in LOC_STATUS:raise ValueError('Статус локации: sel, cand или rej')
        c.execute('UPDATE shoot_location SET status=? WHERE id=?', (status, location_id))
    if ask is not None:
        if ask not in LOC_ASK:raise ValueError('Ответ института: none, sent, yes или no')
        c.execute('UPDATE shoot_location SET ask=? WHERE id=?', (ask, location_id))
    return {'status': 'saved'}

def remove_location(c, actor, shoot_id, location_id):
    _need(c, actor, shoot_id, ('owner', 'manager'))
    c.execute('DELETE FROM shoot_location WHERE id=? AND shoot_id=?', (location_id, shoot_id))
    return {'status': 'removed'}

def request_letter(c, actor, shoot_id):
    """English request to the institute listing every location we still want (not rejected)."""
    _need(c, actor, shoot_id, ('owner', 'manager', 'producer'))
    s = _shoot(c, shoot_id)
    locs = c.execute("SELECT * FROM shoot_location WHERE shoot_id=? AND status!='rej' ORDER BY CASE status WHEN 'sel' THEN 0 ELSE 1 END,created_at", (shoot_id,)).fetchall()
    speakers = c.execute('SELECT name FROM shoot_speaker WHERE shoot_id=? AND pending=0 ORDER BY position', (shoot_id,)).fetchall()
    lines = [f"Dear {s['institution'] or 'colleagues'},", '',
             f"RENN Prod is filming a documentary interview{(' with ' + ', '.join(r['name'] for r in speakers)) if speakers else ''} on {s['date_text'] or 'the agreed date'}.",
             'We would be grateful for permission to film in one of the following locations, in order of preference:', '']
    lines += [f"{i}. {r['name_en'] or r['name']}{' (preferred)' if r['status'] == 'sel' else ''}" for i, r in enumerate(locs, 1)]
    lines += ['', 'Our crew is one operator with a small kit (camera on a tripod, two soft lights, wireless microphones). '
              'We need about two hours including setup, keep the room as we found it and do not film patients, students or screens without consent.',
              '', 'Thank you,', 'RENN Prod']
    return {'letter': '\n'.join(lines), 'count': len(locs)}


# ---------- briefs ----------

def publish_brief(c, actor, shoot_id, body, location_id=None):
    """A new version every time; the operator gets it in the cabinet and in Telegram and confirms reading."""
    _need(c, actor, shoot_id, ('owner', 'manager'))
    s = _shoot(c, shoot_id)
    body = _text(body, 'ТЗ', 12000, True)
    if location_id and not c.execute("SELECT 1 FROM shoot_location WHERE id=? AND shoot_id=?", (location_id, shoot_id)).fetchone():raise ValueError('Локация не найдена')
    if location_id:c.execute("UPDATE shoot_location SET status='sel' WHERE id=?", (location_id,))
    version = c.execute('SELECT COALESCE(MAX(version),0)+1 FROM shoot_brief WHERE shoot_id=?', (shoot_id,)).fetchone()[0]
    ident = core.uid()
    reg = regulation(c, s['order_id'])
    c.execute('INSERT INTO shoot_brief VALUES(?,?,?,?,?,?,?,?)', (ident, shoot_id, version, body, location_id, reg['id'], actor['id'], core.now()))
    if s['status'] == 'prep':c.execute("UPDATE shoot SET status='brief',updated_at=? WHERE id=?", (core.now(), shoot_id))
    queue_operator(c, s, 'brief', ident, {'version': version})
    return {'status': 'published', 'id': ident, 'version': version}

def ack_brief(c, actor, shoot_id, brief_id=None):
    _need(c, actor, shoot_id, ('operator',))
    return ack_brief_as(c, actor['specialist_id'], shoot_id, brief_id)

def ack_brief_as(c, specialist_id, shoot_id, brief_id=None):
    s = _shoot(c, shoot_id)
    if s['operator_id'] != specialist_id:raise PermissionError('Это ТЗ назначено другому оператору')
    latest = c.execute('SELECT id,version FROM shoot_brief WHERE shoot_id=? ORDER BY version DESC LIMIT 1', (shoot_id,)).fetchone()
    if not latest:raise ValueError('ТЗ ещё не опубликовано')
    if brief_id and brief_id != latest['id']:raise ValueError('Вышла новая версия ТЗ. Откройте её и подтвердите снова.')
    c.execute('INSERT OR IGNORE INTO shoot_brief_ack VALUES(?,?,?)', (latest['id'], specialist_id, core.now()))
    queue_managers(c, s, 'ack', latest['id'], {'version': latest['version']})
    return {'status': 'acknowledged', 'version': latest['version']}


# ---------- messages ----------

def can_read_chat(c, lvl, order_id):
    return lvl in ('owner', 'manager', 'operator') or (lvl == 'producer' and bool(_settings(c, order_id)['producer_sees_chat']))

def post_message(c, actor, shoot_id, body, author_name=''):
    lvl = _need(c, actor, shoot_id, ('owner', 'manager', 'operator'))
    s = _shoot(c, shoot_id)
    body = _text(body, 'Сообщение', 2000, True)
    side = 'operator' if lvl == 'operator' else 'manager'
    ident = core.uid()
    author = actor['specialist_id'] if lvl == 'operator' else actor['id']
    c.execute('INSERT INTO shoot_message VALUES(?,?,?,?,?,?,?)', (ident, shoot_id, side, author, _text(author_name, 'Имя', 120) or actor.get('username', ''), body, core.now()))
    if side == 'operator':queue_managers(c, s, 'message', ident, {})
    else:queue_operator(c, s, 'message', ident, {})
    return {'status': 'saved', 'id': ident}


# ---------- setup check before REC ----------

def submit_setup(c, actor, shoot_id, photos=None, checklist=None, note='', telegram_files=None):
    _need(c, actor, shoot_id, ('operator',))
    return submit_setup_as(c, actor['specialist_id'], shoot_id, photos, checklist, note, telegram_files)

def submit_setup_as(c, specialist_id, shoot_id, photos=None, checklist=None, note='', telegram_files=None):
    s = _shoot(c, shoot_id)
    if s['operator_id'] != specialist_id:raise PermissionError('Съёмка назначена другому оператору')
    items = [['url', u] for u in (_url(x, 'Фото', True) for x in (photos or []))] + [['tg', str(f)[:200]] for f in (telegram_files or [])]
    if not items:raise ValueError('Нужно хотя бы одно фото кадра')
    if len(items) > 12:raise ValueError('До 12 фото')
    ticks = checklist or []
    if not isinstance(ticks, list) or any(not isinstance(x, int) for x in ticks):raise ValueError('Чек-лист: номера пунктов')
    ident = core.uid()
    c.execute('INSERT INTO setup_check(id,shoot_id,specialist_id,photos,checklist,note,created_at) VALUES(?,?,?,?,?,?,?)',
              (ident, shoot_id, specialist_id, json.dumps(items), json.dumps(sorted(set(ticks))), _text(note, 'Комментарий', 1000), core.now()))
    c.execute("UPDATE shoot SET status='ready',updated_at=? WHERE id=? AND status IN ('prep','brief')", (core.now(), shoot_id))
    queue_managers(c, s, 'setup', ident, {})
    return {'status': 'sent', 'id': ident}

def add_setup_photo(c, check_id, telegram_file):
    """Telegram albums arrive one photo per message; extra photos join the pending check."""
    row = c.execute("SELECT photos FROM setup_check WHERE id=? AND status='pending'", (check_id,)).fetchone()
    if not row:return False
    items = json.loads(row['photos'])
    if len(items) >= 12:return False
    items.append(['tg', str(telegram_file)[:200]])
    c.execute('UPDATE setup_check SET photos=? WHERE id=?', (json.dumps(items), check_id))
    return True

def decide_setup(c, actor, check_id, decision, comment=''):
    row = c.execute('SELECT * FROM setup_check WHERE id=?', (check_id,)).fetchone()
    if not row:raise ValueError('Проверка не найдена')
    _need(c, actor, row['shoot_id'], ('owner', 'manager'))
    return decide_setup_as(c, actor['id'], check_id, decision, comment)

def decide_setup_as(c, account_id, check_id, decision, comment=''):
    if decision not in ('ok', 'fix'):raise ValueError('Решение: ok или fix')
    comment = _text(comment, 'Комментарий', 1000)
    if decision == 'fix' and not comment:comment = 'Поправить по регламенту, детали в кабинете'
    cur = c.execute("UPDATE setup_check SET status=?,comment=?,decided_at=?,decided_by=? WHERE id=? AND status='pending'", (decision, comment, core.now(), account_id, check_id))
    if not cur.rowcount:raise ValueError('По этой проверке уже есть решение')
    row = c.execute('SELECT * FROM setup_check WHERE id=?', (check_id,)).fetchone()
    s = _shoot(c, row['shoot_id'])
    if decision == 'ok':c.execute("UPDATE shoot SET status='filming',updated_at=? WHERE id=?", (core.now(), s['id']))
    queue_operator(c, s, 'setup_' + decision, check_id, {'comment': comment})
    return {'status': decision}


# ---------- views ----------

def view(c, actor, shoot_id):
    lvl = _need(c, actor, shoot_id, ('owner', 'manager', 'producer', 'operator'))
    s = _shoot(c, shoot_id)
    order = c.execute('SELECT id,title FROM orders WHERE id=?', (s['order_id'],)).fetchone()
    briefs = c.execute('SELECT * FROM shoot_brief WHERE shoot_id=? ORDER BY version DESC', (shoot_id,)).fetchall()
    latest = briefs[0] if briefs else None
    acked = bool(latest and s['operator_id'] and c.execute('SELECT 1 FROM shoot_brief_ack WHERE brief_id=? AND specialist_id=?', (latest['id'], s['operator_id'])).fetchone())
    locs = [dict(r, photos=json.loads(r['photos']), links=json.loads(r['links'])) for r in c.execute("SELECT * FROM shoot_location WHERE shoot_id=? ORDER BY CASE status WHEN 'sel' THEN 0 WHEN 'cand' THEN 1 ELSE 2 END,created_at", (shoot_id,))]
    film = c.execute('SELECT id,name,doc FROM project_film WHERE id=?', (s['film_id'],)).fetchone() if s['film_id'] else None
    out = {'id': s['id'], 'order_id': s['order_id'], 'project': order['title'] if order else '', 'level': lvl,
           'film': dict(film) if film else None, 'film_id': s['film_id'],
           'city': s['city'], 'date': s['date_text'], 'timezone': s['timezone'], 'institution': s['institution'], 'address': s['address'],
           'status': s['status'], 'drive_url': s['drive_url'], 'map': json.loads(s['map'] or '{}'), 'kit': json.loads(s['kit']), 'operator_id': s['operator_id'],
           'operator': _operator_name(c, s), 'operator_label': s['operator_label'],
           'speakers': [dict(r) for r in c.execute('SELECT * FROM shoot_speaker WHERE shoot_id=? ORDER BY position', (shoot_id,))],
           'regulation': regulation(c, s['order_id']), 'day': day_plan(c, s),
           'brief': {'id': latest['id'], 'version': latest['version'], 'body': latest['body'], 'published_at': latest['published_at'], 'location_id': latest['location_id'], 'acked': acked} if latest else None,
           'checks': [dict(r, photos=json.loads(r['photos']), checklist=json.loads(r['checklist'])) for r in c.execute('SELECT * FROM setup_check WHERE shoot_id=? ORDER BY created_at DESC', (shoot_id,))]}
    if lvl == 'operator':
        chosen = latest['location_id'] if latest else None
        out['locations'] = [l for l in locs if (l['id'] == chosen if chosen else l['status'] == 'sel')]
        for l in out['locations']:
            for key in ('contact', 'ask', 'proposed_by', 'risk'):l.pop(key, None)
    else:
        out['locations'] = locs
        out['brief_history'] = [{'version': b['version'], 'published_at': b['published_at']} for b in briefs]
    out['messages'] = [dict(r) for r in c.execute('SELECT id,side,author_name,body,created_at FROM shoot_message WHERE shoot_id=? ORDER BY created_at', (shoot_id,))] \
        if can_read_chat(c, lvl, s['order_id']) else None
    for ch in out['checks']:  # Telegram file ids are internal; the page shows them through /api/shoots/photo
        ch['photos'] = [{'kind': k, 'src': v if k == 'url' else None, 'n': i} for i, (k, v) in enumerate(ch['photos'])]
    return out

def my_shoots(c, actor):
    schema(c)
    if not actor or actor.get('role') != 'employee' or not actor.get('specialist_id'):return []
    rows = c.execute('SELECT * FROM shoot WHERE operator_id=? ORDER BY date_text', (actor['specialist_id'],)).fetchall()
    out = []
    for r in rows:
        item = _summary(c, r)
        item['project'] = (c.execute('SELECT title FROM orders WHERE id=?', (r['order_id'],)).fetchone() or {'title': ''})['title']
        out.append(item)
    return out

def operators(c, actor):
    """Specialists who can be put on a shoot (owner/manager only)."""
    if not projects._can_manage_projects(actor):raise PermissionError('Нет доступа')
    return [{'id': r['id'], 'name': r['name'], 'city': json.loads(r['profile']).get('city', '')}
            for r in c.execute('SELECT id,name,profile FROM specialist ORDER BY name') if not json.loads(r['profile']).get('archived')]


# ---------- import from the pre-production board ----------

def board_image(src):
    """https links stay; 'img/x.jpg' from the board becomes /shoot-media/x.jpg when that file was copied in (import_board.py)."""
    if not isinstance(src, str):return None
    if URL_RE.match(src):return src
    name = src.replace('\\', '/').rsplit('/', 1)[-1]
    if re.fullmatch(r'[A-Za-z0-9._-]{1,120}', name) and name.lower().endswith(IMAGE_EXT) and (MEDIA / name).is_file():
        return '/shoot-media/' + name
    return None

def copy_media(folder):
    """Copy the board's pictures into the server's media folder; returns how many were copied."""
    MEDIA.mkdir(parents=True, exist_ok=True);n = 0
    for f in Path(folder).iterdir():
        if f.is_file() and not f.is_symlink() and re.fullmatch(r'[A-Za-z0-9._-]{1,120}', f.name) and f.suffix.lower() in IMAGE_EXT and f.stat().st_size <= 15 * 1024 * 1024:
            shutil.copyfile(f, MEDIA / f.name);n += 1
    return n

def import_board(c, actor, order_id, board):
    """Idempotent import of the pre-production board JSON (versions 2–11): films, shoots, speakers, locations.
    Re-importing updates shoots and locations by their board ids and replaces speakers; operator, briefs and statuses decided here stay."""
    _need_project(c, actor, order_id, ('owner', 'manager'))
    if not isinstance(board, dict) or not isinstance(board.get('shoots'), list):raise ValueError('Нужен JSON доски препродакшна с полем shoots')
    made = updated = locs = 0
    films = {}
    for f in (board.get('films') or [])[:30]:
        if not isinstance(f, dict) or not f.get('id') or not f.get('name'):continue
        ext = _text(f['id'], 'id', 64, True);name = _text(f['name'], 'Фильм', 200, True);doc = _text(f.get('doc'), 'Документ', 300)
        row = c.execute('SELECT id FROM project_film WHERE order_id=? AND ext_id=?', (order_id, ext)).fetchone()
        if row:c.execute('UPDATE project_film SET name=?,doc=? WHERE id=?', (name, doc, row['id']));films[ext] = row['id']
        else:
            films[ext] = core.uid();c.execute('INSERT INTO project_film VALUES(?,?,?,?,?)', (films[ext], order_id, ext, name, doc))
    for item in board['shoots'][:50]:
        if not isinstance(item, dict):continue
        ext = _text(item.get('id'), 'id', 64, True)
        fields = {'city': item.get('city'), 'date_text': item.get('date'), 'institution': item.get('inst'), 'address': item.get('address'),
                  'operator_label': item.get('operator'), 'kit': item.get('kit') or []}
        if item.get('film') in films:fields['film_id'] = films[item['film']]
        if isinstance(item.get('map'), dict):
            m = dict(item['map']);m['img'] = board_image(m.get('img')) or ''
            fields['map'] = m
        row = c.execute('SELECT id FROM shoot WHERE order_id=? AND ext_id=?', (order_id, ext)).fetchone()
        if row:
            values = _shoot_values(c, fields, partial=True);values['updated_at'] = core.now()
            c.execute('UPDATE shoot SET %s WHERE id=?' % ','.join(k + '=?' for k in values), [*values.values(), row['id']])
            shoot_id = row['id'];updated += 1
        else:
            shoot_id = create_shoot(c, actor, order_id, dict(fields, ext_id=ext))['id'];made += 1
        c.execute('DELETE FROM shoot_speaker WHERE shoot_id=?', (shoot_id,))
        for sp in (item.get('speakers') or [])[:20]:
            if isinstance(sp, dict) and sp.get('name'):save_speaker(c, actor, shoot_id, sp)
        for loc in (item.get('locs') or [])[:40]:
            if not isinstance(loc, dict) or not loc.get('name'):continue
            photos = [[board_image(p[0]), p[1] if len(p) > 1 else ''] for p in (loc.get('photos') or []) if isinstance(p, list) and p and board_image(p[0])]
            links = [[str(x[0])[:120], x[1]] for x in (loc.get('links') or []) if isinstance(x, list) and len(x) == 2 and isinstance(x[1], str) and URL_RE.match(x[1])]
            data = {'links': links[:12], 'pin': str(loc.get('pin') or '')[:8], 'name': loc.get('name'), 'name_en': loc.get('en'), 'address': loc.get('addr'), 'contact': loc.get('contact'),
                    'why': loc.get('why'), 'risk': loc.get('risk'), 'fit': loc.get('fit') if loc.get('fit') in FIT else 'mid', 'photos': photos,
                    'ext_id': _text(loc.get('id'), 'id', 64) or None}
            old = c.execute('SELECT id FROM shoot_location WHERE shoot_id=? AND ext_id=?', (shoot_id, data['ext_id'])).fetchone() if data['ext_id'] else None
            if old:
                data.pop('ext_id');save_location(c, actor, shoot_id, dict(data, id=old['id']));lid = old['id']
            else:
                lid = save_location(c, actor, shoot_id, data)['id']
            set_location_status(c, actor, shoot_id, lid, loc.get('status') if loc.get('status') in LOC_STATUS else None, loc.get('ask') if loc.get('ask') in LOC_ASK else None)
            locs += 1
    return {'status': 'imported', 'created': made, 'updated': updated, 'locations': locs}


# ---------- Telegram outbox ----------

def _queue(c, shoot_id, kind, ref, chat_id, payload):
    try:chat_id = int(chat_id)
    except (TypeError, ValueError):return
    if chat_id <= 0:return
    c.execute('INSERT OR IGNORE INTO shoot_notice(id,shoot_id,kind,ref,chat_id,payload,created_at) VALUES(?,?,?,?,?,?,?)',
              (core.uid(), shoot_id, kind, ref, chat_id, json.dumps(payload, ensure_ascii=False), core.now()))

def queue_operator(c, s, kind, ref, payload):
    if not s['operator_id']:return
    p = c.execute('SELECT telegram_id FROM specialist WHERE id=?', (s['operator_id'],)).fetchone()
    if p and p['telegram_id']:_queue(c, s['id'], kind, ref, p['telegram_id'], payload)

def manager_chats(c, order_id):
    """Private Telegram chats of the project's manager; the owner's accounts when no manager is linked."""
    import telegram_link, auth
    telegram_link.schema(c)
    row = c.execute('SELECT t.telegram_id FROM order_manager m JOIN telegram_account t ON t.account_id=m.account_id WHERE m.order_id=?', (order_id,)).fetchone()
    if row:return [row['telegram_id']]
    if not auth.DB.exists():return []
    with auth.connect() as a:
        owners = [r['id'] for r in a.execute("SELECT id FROM account WHERE role='owner' AND active=1")]
    if not owners:return []
    return [r['telegram_id'] for r in c.execute('SELECT telegram_id FROM telegram_account WHERE account_id IN (%s)' % ','.join('?' * len(owners)), owners)]

def queue_managers(c, s, kind, ref, payload):
    for chat in manager_chats(c, s['order_id']):_queue(c, s['id'], kind, ref, chat, payload)

def notice_for_reply(c, chat_id, message_id):
    """The shoot a Telegram reply belongs to, when someone answers one of our notices."""
    schema(c)
    row = c.execute('SELECT shoot_id FROM shoot_notice WHERE chat_id=? AND tg_message_id=?', (chat_id, message_id)).fetchone()
    return row['shoot_id'] if row else None


# ---------- producer pack (printable, saved as PDF from the browser) ----------

def print_pack(c, actor, order_id):
    """Everything the producer needs on paper: films, shoots by city, speakers, map, locations we ask for, day timing, request status."""
    ov = project_overview(c, actor, order_id)
    order = c.execute('SELECT title,city FROM orders WHERE id=?', (order_id,)).fetchone()
    full = [view(c, actor, s['id']) for s in ov['shoots']]
    for v in full:
        v['locations'] = [l for l in v['locations'] if l['status'] != 'rej']
        v.pop('messages', None);v.pop('checks', None)
    films = [dict(f, shoots=[v['id'] for v in full if v.get('film_id') == f['id']]) for f in ov['films']]
    return {'title': order['title'], 'city': order['city'], 'stage': ov['stage'], 'level': ov['level'], 'films': films,
            'shoots': full, 'timing': ov['timing'], 'generated_at': core.now()}
