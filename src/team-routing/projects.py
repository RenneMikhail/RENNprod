"""Projects cabinet: create a project, keep links to its materials, set the team directly, add a producer who watches it.
Owner sees every project, a manager sees the projects they run, a producer sees the projects they were added to."""
import json, re
import core, documents

URL_RE = re.compile(r'^https?://[^\s<>"\']{3,480}$')
LABELS = {'owner': 'владелец', 'manager': 'менеджер проекта', 'producer': 'продюсер'}

def _can_manage_projects(actor):
    return bool(actor) and (actor.get('role') == 'owner' or (actor.get('role') == 'manager' and 'tasks:approve' in (actor.get('permissions') or ['tasks:approve'])))

def access_level(c, actor, order_id):
    """'owner', 'manager', 'producer' or None."""
    if not actor:return None
    if actor.get('role') == 'owner':return 'owner'
    documents.schema_orders(c)
    if documents._manages(c, actor, order_id):return 'manager'
    if documents._is_producer(c, actor, order_id):return 'producer'
    return None

def _need(c, actor, order_id, levels):
    if not c.execute('SELECT 1 FROM orders WHERE id=?', (order_id,)).fetchone():raise ValueError('Проект не найден')
    level = access_level(c, actor, order_id)
    if level not in levels:raise PermissionError('Нет доступа к этому проекту')
    return level

def _account_names(ids):
    if not ids:return {}
    import auth
    with auth.connect() as a:
        return {r['id']: r['username'] for r in a.execute('SELECT id,username FROM account WHERE id IN (%s)' % ','.join('?' * len(ids)), list(ids))}

def create(c, actor, p):
    if not _can_manage_projects(actor):raise PermissionError('Создавать проекты может владелец или менеджер')
    title = p.get('title')
    if not isinstance(title, str) or not 1 <= len(title.strip()) <= 160:raise ValueError('Название проекта: 1–160 символов')
    kind = p.get('kind') or 'shoot'
    if kind not in core.TASKS:raise ValueError('Неизвестный тип проекта')
    city = p.get('city')
    if not isinstance(city, str) or not 1 <= len(city.strip()) <= 160:raise ValueError('Город или страны: 1–160 символов')
    note = p.get('brief') or ''
    if not isinstance(note, str) or len(note) > 4000:raise ValueError('Описание: не больше 4000 символов')
    try:start, end = core.normalize_interval(p.get('start'), p.get('end'), p.get('timezone') or 'Europe/Moscow')
    except (ValueError, KeyError, TypeError, OverflowError):raise ValueError('Проверьте даты: начало раньше конца, формат ГГГГ-ММ-ДД ЧЧ:ММ') from None
    documents.schema_orders(c)
    ident = core.uid()
    c.execute('INSERT INTO orders(id,title,kind,city,start,end,brief,status) VALUES(?,?,?,?,?,?,?,?)',
              (ident, title.strip(), kind, city.strip(), start, end, json.dumps({'task': note.strip(), 'source': 'cabinet'}, ensure_ascii=False), 'human_review'))
    documents.assign_order_manager(c, ident, actor['id'])
    for link in p.get('links') or []:
        add_link(c, actor, ident, link.get('title'), link.get('url'))
    return {'status': 'saved', 'order_id': ident}

def listing(c, actor):
    documents.schema_orders(c)
    if actor.get('role') == 'owner':
        rows = c.execute('SELECT * FROM orders ORDER BY start DESC').fetchall()
    else:
        rows = c.execute('SELECT o.* FROM orders o WHERE o.id IN (SELECT order_id FROM order_manager WHERE account_id=?) '
                         "OR o.id IN (SELECT order_id FROM project_member WHERE account_id=? AND kind='producer') ORDER BY o.start DESC", (actor['id'], actor['id'])).fetchall()
    out = []
    for r in rows:
        slots = c.execute('SELECT status FROM role_slot WHERE order_id=?', (r['id'],)).fetchall()
        out.append({'id': r['id'], 'title': r['title'], 'kind': r['kind'], 'city': r['city'], 'start': r['start'], 'end': r['end'], 'status': r['status'],
                    'slots': len(slots), 'filled': sum(1 for x in slots if x['status'] == 'filled'), 'level': access_level(c, actor, r['id']),
                    'links': c.execute('SELECT COUNT(*) FROM project_link WHERE order_id=?', (r['id'],)).fetchone()[0]})
    return out

def card(c, actor, order_id):
    level = _need(c, actor, order_id, ('owner', 'manager', 'producer'))
    o = c.execute('SELECT * FROM orders WHERE id=?', (order_id,)).fetchone()
    brief = json.loads(o['brief'] or '{}')
    slots = []
    for s in c.execute('SELECT * FROM role_slot WHERE order_id=? ORDER BY rowid', (order_id,)):
        who = c.execute('SELECT sp.id,sp.name FROM assignment a JOIN specialist sp ON sp.id=a.specialist_id WHERE a.slot_id=?', (s['id'],)).fetchone()
        waiting = c.execute("SELECT COUNT(*) FROM offer WHERE slot_id=? AND status IN ('pending','responded')", (s['id'],)).fetchone()[0]
        slots.append({'id': s['id'], 'role': s['role'], 'label': core.ROLE_LABELS.get(s['role'], s['role']), 'budget': s['budget'], 'status': s['status'],
                      'assigned': {'id': who['id'], 'name': who['name']} if who else None, 'offers_waiting': waiting})
    links = [dict(r) for r in c.execute('SELECT id,title,url,added_at FROM project_link WHERE order_id=? ORDER BY added_at', (order_id,))]
    producers = [r[0] for r in c.execute("SELECT account_id FROM project_member WHERE order_id=? AND kind='producer'", (order_id,))]
    manager = c.execute('SELECT account_id FROM order_manager WHERE order_id=?', (order_id,)).fetchone()
    names = _account_names(set(producers) | ({manager[0]} if manager else set()))
    return {'id': o['id'], 'title': o['title'], 'kind': o['kind'], 'city': o['city'], 'start': o['start'], 'end': o['end'], 'status': o['status'],
            'note': brief.get('task', ''), 'level': level, 'level_label': LABELS[level], 'slots': slots, 'links': links,
            'manager': names.get(manager[0]) if manager else None, 'producers': [{'id': a, 'name': names.get(a, a)} for a in producers],
            'documents_url': '/documents?order=' + o['id']}

def add_link(c, actor, order_id, title, url):
    _need(c, actor, order_id, ('owner', 'manager', 'producer'))
    if not isinstance(url, str) or not URL_RE.match(url.strip()):raise ValueError('Ссылка должна начинаться с https:// и не содержать пробелов')
    title = (title or '').strip() if isinstance(title, str) or title is None else ''
    if len(title) > 160:raise ValueError('Название ссылки: до 160 символов')
    ident = core.uid()
    c.execute('INSERT INTO project_link VALUES(?,?,?,?,?,?)', (ident, order_id, title or url.strip()[:60], url.strip(), actor['id'], core.now()))
    return {'status': 'saved', 'id': ident}

def remove_link(c, actor, order_id, link_id):
    _need(c, actor, order_id, ('owner', 'manager'))
    c.execute('DELETE FROM project_link WHERE id=? AND order_id=?', (link_id, order_id))
    return {'status': 'removed'}

def add_producer(c, actor, order_id, account_id):
    _need(c, actor, order_id, ('owner', 'manager'))
    import auth
    with auth.connect() as a:
        row = a.execute('SELECT role FROM account WHERE id=? AND active=1', (account_id,)).fetchone()
    if not row or row['role'] != 'manager':raise ValueError('Продюсером можно назначить активный аккаунт менеджера')
    c.execute("INSERT OR IGNORE INTO project_member VALUES(?,?,'producer',?)", (order_id, account_id, core.now()))
    return {'status': 'saved'}

def remove_producer(c, actor, order_id, account_id):
    _need(c, actor, order_id, ('owner', 'manager'))
    c.execute("DELETE FROM project_member WHERE order_id=? AND account_id=? AND kind='producer'", (order_id, account_id))
    return {'status': 'removed'}

def add_role(c, actor, order_id, role, budget):
    _need(c, actor, order_id, ('owner', 'manager'))
    import owner_admin
    return owner_admin.add_role_slot(c, actor if actor.get('role') == 'owner' else dict(actor, permissions=list(actor.get('permissions') or []) + ['tasks:approve']), order_id, role, [], budget)

def assign(c, actor, order_id, slot_id, specialist_id):
    _need(c, actor, order_id, ('owner', 'manager'))
    if not c.execute('SELECT 1 FROM role_slot WHERE id=? AND order_id=?', (slot_id, order_id)).fetchone():raise ValueError('Роль не найдена в этом проекте')
    return core.direct_assign(c, slot_id, specialist_id)

def unassign(c, actor, order_id, slot_id):
    """Take a person off a role that was not started yet; the role becomes open again."""
    _need(c, actor, order_id, ('owner', 'manager'))
    row = c.execute('SELECT a.id,a.offer_id,a.specialist_id FROM assignment a JOIN role_slot s ON s.id=a.slot_id WHERE a.slot_id=? AND s.order_id=?', (slot_id, order_id)).fetchone()
    if not row:raise ValueError('На эту роль никто не назначен')
    c.execute('BEGIN IMMEDIATE')
    try:
        c.execute('DELETE FROM assignment WHERE id=?', (row['id'],))
        c.execute("UPDATE offer SET status='withdrawn' WHERE id=?", (row['offer_id'],))
        c.execute("UPDATE role_slot SET status='open' WHERE id=?", (slot_id,))
        c.execute("UPDATE orders SET status='staffing' WHERE id=?", (order_id,))
        c.execute('DELETE FROM membership WHERE specialist_id=? AND workspace_id IN (SELECT id FROM workspace WHERE order_id=?)', (row['specialist_id'], order_id))
        c.commit()
    except Exception:
        c.rollback();raise
    return {'status': 'unassigned'}

def specialists(c, actor):
    if not _can_manage_projects(actor):raise PermissionError('Нет доступа')
    out = []
    for r in c.execute('SELECT id,name,profile,verified FROM specialist ORDER BY name'):
        p = json.loads(r['profile'])
        if p.get('archived'):continue
        out.append({'id': r['id'], 'name': r['name'], 'roles': p.get('roles', []), 'city': p.get('city', ''), 'verified': bool(r['verified'])})
    return out
