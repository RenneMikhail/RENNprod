"""What to take to a shoot, a rough estimate, and ready texts for rentals and partners.
- The format of the shoot (podcast, interview...) gives a starting list; the manager changes it and may keep it as the company's template.
- A price is shown only when it is known for that city. Everything else is «уточняется», and the total says it is not complete.
- Prices are for the owner and the project's manager. The group gets the list without prices.
- A partner belongs to the person who added it and is visible to others only when that person shares it.
Nothing is sent to partners: the texts are made to be copied."""
import json, re
from datetime import date, timedelta
import chats, core, projects

CATEGORIES = {'camera': 'Камеры', 'lens': 'Объективы', 'media': 'Карты памяти', 'power': 'Питание', 'grip': 'Штативы и механика', 'light': 'Свет', 'electric': 'Электрика и кабель', 'generator': 'Генераторы', 'audio': 'Звук', 'video': 'Видеоконтроль', 'stream': 'Трансляция', 'drone': 'Дроны', 'art': 'Реквизит и декорации', 'style': 'Костюм и грим', 'sfx': 'Дым и спецэффекты',
              'consumable': 'Расходники', 'transport': 'Транспорт', 'crew': 'Команда', 'other': 'Другое'}
PARTNER_KINDS = {'rental': 'Рентал', 'studio': 'Студия', 'crew': 'Съёмочная команда', 'location': 'Локация', 'editor': 'Монтаж', 'other': 'Другое'}
CURRENCIES = ('RUB', 'EUR', 'USD')
STALE = timedelta(days=90)
LANGUAGES = {'ru': 'Русский', 'en': 'English', 'es': 'Español'}
TEXTS = {
    'ru': {'gear': 'Здравствуйте! Нужна техника на съёмку {дата}, {время}. Место: {место}.\n\n{список}\n\nПодскажите, пожалуйста, что из этого свободно, сколько стоит за смену, какой нужен залог и есть ли доставка. Спасибо!',
           'crew': 'Здравствуйте! Собираем команду на съёмку {дата}, {время}. Место: {место}. Формат: {формат}.\n\n{список}\n\nСвободны ли вы в этот день и какая ставка за смену? Спасибо!',
           'place': 'Здравствуйте! Ищем площадку для съёмки {дата}, {время}. Формат: {формат}.\n\nСвободны ли вы в этот день, сколько стоит аренда и что входит в цену? Спасибо!'},
    'en': {'gear': 'Hello! We need equipment for a shoot on {дата}, {время}. Location: {место}.\n\n{список}\n\nCould you tell us what is available, the day rate, the deposit and whether you deliver? Thank you!',
           'crew': 'Hello! We are putting together a crew for a shoot on {дата}, {время}. Location: {место}. Format: {формат}.\n\n{список}\n\nAre you available that day, and what is your day rate? Thank you!',
           'place': 'Hello! We are looking for a location for a shoot on {дата}, {время}. Format: {формат}.\n\nAre you available that day, what is the rental price and what does it include? Thank you!'},
    'es': {'gear': '¡Hola! Necesitamos equipo para un rodaje el {дата}, {время}. Lugar: {место}.\n\n{список}\n\n¿Qué tenéis disponible, cuál es el precio por jornada, qué depósito pedís y hacéis entrega? ¡Gracias!',
           'crew': '¡Hola! Estamos formando equipo para un rodaje el {дата}, {время}. Lugar: {место}. Formato: {формат}.\n\n{список}\n\n¿Estáis disponibles ese día y cuál es vuestra tarifa por jornada? ¡Gracias!',
           'place': '¡Hola! Buscamos una localización para un rodaje el {дата}, {время}. Formato: {формат}.\n\n¿Está disponible ese día, cuánto cuesta el alquiler y qué incluye? ¡Gracias!'}}
TEXT_OF = {'rental': 'gear', 'studio': 'place', 'location': 'place', 'crew': 'crew', 'editor': 'crew', 'other': 'gear'}
FORMAT_NAMES = {'ru': chats.FORMATS, 'en': {'podcast': 'podcast', 'interview': 'interview', 'report': 'event coverage', 'commercial': 'commercial', 'event': 'event'},
                'es': {'podcast': 'pódcast', 'interview': 'entrevista', 'report': 'reportaje', 'commercial': 'publicidad', 'event': 'evento'}}


def schema(c):
    chats.schema(c)
    c.executescript('''
    CREATE TABLE IF NOT EXISTS kit_template(format TEXT PRIMARY KEY,items TEXT NOT NULL,updated_at TEXT NOT NULL,updated_by TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS estimate(event_id TEXT PRIMARY KEY,format TEXT NOT NULL,city TEXT NOT NULL DEFAULT '',items TEXT NOT NULL,updated_at TEXT NOT NULL,updated_by TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS kit_setting(name TEXT PRIMARY KEY,value TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS partner(id TEXT PRIMARY KEY,owner_id TEXT NOT NULL,name TEXT NOT NULL,kind TEXT NOT NULL,city TEXT NOT NULL,contact TEXT NOT NULL DEFAULT '',
      note TEXT NOT NULL DEFAULT '',language TEXT NOT NULL DEFAULT 'ru',body TEXT NOT NULL DEFAULT '',shared INTEGER NOT NULL DEFAULT 0,created_at TEXT NOT NULL);
    ''')
    if 'discount' not in {r['name'] for r in c.execute('PRAGMA table_info(estimate)')}:c.execute('ALTER TABLE estimate ADD COLUMN discount INTEGER NOT NULL DEFAULT 0')


def _text(value, field, limit, required=False):
    value = str(value or '').strip()
    if required and not value:raise ValueError(f'{field}: обязательное поле')
    if len(value) > limit:raise ValueError(f'{field}: не больше {limit} символов')
    return value

def _event(c, actor, event_id):
    e = chats._event(c, event_id)
    if not e or e['status'] == 'cancelled':raise ValueError('Событие не найдено')
    if projects.access_level(c, actor, e['order_id']) not in ('owner', 'manager'):raise PermissionError('Смету видят владелец и менеджер проекта')
    return e


# ---------- lists and estimates ----------

def template(c, kind):
    row = c.execute('SELECT items FROM kit_template WHERE format=?', (kind,)).fetchone()
    return json.loads(row['items']) if row else json.loads((core.ROOT / 'kits_default.json').read_text()).get(kind, [])

def _lines(c, kind, city):
    out = []
    for i in template(c, kind):
        p = i.get('price') or {}
        known = bool(p) and p.get('city', '').lower() == city.lower()
        out.append({'category': i['category'], 'name': i['name'], 'qty': i['qty_default'], 'on': not i.get('optional'), 'note': i.get('note', ''),
                    'price': p['min'] if known else None, 'price_max': p.get('max') or p['min'] if known else None, 'currency': p.get('currency', 'RUB') if known else '',
                    'source': p.get('source', '') if known else '', 'checked_at': p.get('checked_at', '') if known else ''})
    return out

def _clean(items):
    if not isinstance(items, list) or len(items) > 300:raise ValueError('В списке до 300 строк')
    out = []
    for i in items:
        if not isinstance(i, dict) or i.get('category') not in CATEGORIES:raise ValueError('Неизвестный раздел')
        qty, low, high = i.get('qty'), i.get('price'), i.get('price_max')
        if type(qty) is not int or not 0 <= qty <= 999:raise ValueError('Количество: целое число от 0 до 999')
        for price in (low, high):
            if price is not None and (type(price) is not int or not 0 <= price <= 100_000_000):raise ValueError('Цена: целое число или пусто')
        currency = i.get('currency') or ''
        if low is not None and currency not in CURRENCIES:raise ValueError('Выберите валюту: RUB, EUR или USD')
        checked = str(i.get('checked_at') or '')
        if checked:date.fromisoformat(checked)
        out.append({'category': i['category'], 'name': _text(i.get('name'), 'Название', 160, True), 'qty': qty, 'on': i.get('on') is not False, 'note': _text(i.get('note'), 'Примечание', 300),
                    'price': low, 'price_max': None if low is None else max(low, high or low), 'currency': currency if low is not None else '', 'source': _text(i.get('source'), 'Источник', 200) if low is not None else '', 'checked_at': checked if low is not None else ''})
    return out

def totals(items):
    """Per currency, never added together. unknown: how many lines have no price yet."""
    sums, unknown = {}, 0
    for i in items:
        if not i['on'] or not i['qty']:continue
        if i['price'] is None:unknown += 1;continue
        s = sums.setdefault(i['currency'], [0, 0]);s[0] += i['price'] * i['qty'];s[1] += i['price_max'] * i['qty']
    return {'sums': [{'currency': k, 'min': v[0], 'max': v[1]} for k, v in sums.items()], 'unknown': unknown}

def usual_discount(c):
    """The discount rentals give this company, in percent. Kept in the database, because it is nobody else's business."""
    row = c.execute("SELECT value FROM kit_setting WHERE name='discount'").fetchone()
    return int(row['value']) if row else 0

def after_discount(items, percent):
    """The discount is for equipment. People's rates stay as they are."""
    cut = [i if i['category'] == 'crew' or i['price'] is None else {**i, 'price': i['price'] * (100 - percent) / 100, 'price_max': i['price_max'] * (100 - percent) / 100} for i in items]
    return [{**s, 'min': int(s['min'] + .5), 'max': int(s['max'] + .5)} for s in totals(cut)['sums']]

def _city(c, e):
    city = (c.execute('SELECT city FROM orders WHERE id=?', (e['order_id'],)).fetchone() or {'city': ''})['city'] or ''
    return '' if city == chats.NO_CITY else city

def estimate(c, actor, event_id, kind=None, city=None):
    """The saved estimate, or a fresh one from the template when none is saved or another format or city is chosen."""
    schema(c);e = _event(c, actor, event_id)
    saved = c.execute('SELECT * FROM estimate WHERE event_id=?', (event_id,)).fetchone()
    discount = saved['discount'] if saved else usual_discount(c)
    if saved and kind is None and city is None:kind, city, items = saved['format'], saved['city'], json.loads(saved['items'])
    else:
        kind = e['format'] if kind is None else kind;city = _city(c, e) if city is None else _text(city, 'Город', 120)
        if kind and kind not in chats.FORMATS:raise ValueError('Неизвестный формат')
        items = _lines(c, kind, city) if kind else []
    old = (date.today() - STALE).isoformat()
    for i in items:i['stale'] = i['price'] is not None and (not i['checked_at'] or i['checked_at'] < old)
    return {'event': {'id': e['id'], 'title': e['title'], 'when': chats.when(e), 'place': e['place']}, 'format': kind, 'city': city, 'items': items, 'saved': bool(saved), 'totals': totals(items), 'discount': discount, 'after_discount': after_discount(items, discount),
            'formats': chats.FORMATS, 'categories': CATEGORIES}

def save_estimate(c, actor, event_id, kind, city, items, as_template=False, discount=None):
    schema(c);_event(c, actor, event_id)
    discount = usual_discount(c) if discount is None else discount
    if type(discount) is not int or not 0 <= discount <= 90:raise ValueError('Скидка: целое число от 0 до 90')
    if kind not in chats.FORMATS and (kind or as_template):raise ValueError('Выберите формат съёмки')  # a list sent by the crew may come before the format is known
    items, city = _clean(items), _text(city, 'Город', 120)
    c.execute('BEGIN IMMEDIATE')
    c.execute('INSERT INTO estimate(event_id,format,city,items,updated_at,updated_by,discount) VALUES(?,?,?,?,?,?,?) ON CONFLICT(event_id) DO UPDATE SET discount=excluded.discount,format=excluded.format,city=excluded.city,items=excluded.items,updated_at=excluded.updated_at,updated_by=excluded.updated_by',
              (event_id, kind, city, json.dumps(items, ensure_ascii=False), core.now(), actor['id'], discount))
    c.execute("INSERT INTO kit_setting VALUES('discount',?) ON CONFLICT(name) DO UPDATE SET value=excluded.value", (str(discount),))
    if kind:c.execute("UPDATE calendar_event SET format=? WHERE id=?", (kind, event_id))
    if city:c.execute('UPDATE orders SET city=? WHERE city=? AND id=(SELECT order_id FROM calendar_event WHERE id=?)', (city, chats.NO_CITY, event_id))
    if as_template:
        kept = [{'category': i['category'], 'name': i['name'], 'qty_default': i['qty'], 'optional': not i['on'], 'note': i['note'],
                 **({'price': {'min': i['price'], 'max': i['price_max'], 'currency': i['currency'], 'city': city, 'source': i['source'], 'checked_at': i['checked_at']}} if i['price'] is not None and city else {})} for i in items]
        c.execute('INSERT INTO kit_template VALUES(?,?,?,?) ON CONFLICT(format) DO UPDATE SET items=excluded.items,updated_at=excluded.updated_at,updated_by=excluded.updated_by', (kind, json.dumps(kept, ensure_ascii=False), core.now(), actor['id']))
    c.execute('COMMIT')
    return estimate(c, actor, event_id)

def gear_text(c, e):
    """The list for the group, without prices. Empty when the format is not known."""
    if e['kind'] != 'shoot':return ''
    has = c.execute("SELECT 1 FROM sqlite_master WHERE name='estimate'").fetchone()
    saved = c.execute('SELECT items FROM estimate WHERE event_id=?', (e['id'],)).fetchone() if has else None
    items = json.loads(saved['items']) if saved else _lines(c, e['format'], '') if has and e['format'] else []
    return _list(items, lambda i:i['category'] != 'crew')

def _list(items, wanted):return '\n'.join(f"• {i['name']}: {i['qty']}" for i in items if i['on'] and i['qty'] and wanted(i))


# ---------- partners ----------

def _staff(actor):
    if not actor or actor.get('role') not in ('owner', 'manager'):raise PermissionError('Нет доступа')

def partners(c, actor):
    schema(c);_staff(actor)
    rows = c.execute('SELECT * FROM partner WHERE owner_id=? OR shared=1 ORDER BY city,kind,name', (actor['id'],)).fetchall()
    return [{**{k: r[k] for k in ('id', 'name', 'kind', 'city', 'contact', 'note', 'language', 'body')}, 'shared': bool(r['shared']), 'mine': r['owner_id'] == actor['id']} for r in rows]

def save_partner(c, actor, p):
    schema(c);_staff(actor)
    kind, language = p.get('kind'), p.get('language') or 'ru'
    if kind not in PARTNER_KINDS or language not in LANGUAGES:raise ValueError('Выберите тип и язык')
    v = {'name': _text(p.get('name'), 'Название', 160, True), 'kind': kind, 'city': _text(p.get('city'), 'Город', 120, True), 'contact': _text(p.get('contact'), 'Контакт', 300), 'note': _text(p.get('note'), 'Заметка', 1000),
         'language': language, 'body': _text(p.get('body'), 'Текст', 3000), 'shared': int(p.get('shared') is True)}
    if p.get('id'):
        done = c.execute('UPDATE partner SET %s WHERE id=? AND owner_id=?' % ','.join(k + '=?' for k in v), [*v.values(), p['id'], actor['id']])
        if not done.rowcount:raise PermissionError('Менять партнёра может тот, кто его добавил')
        return {'id': p['id']}
    ident = core.uid()
    c.execute('INSERT INTO partner(id,owner_id,created_at,%s) VALUES(?,?,?,%s)' % (','.join(v), ','.join('?' * len(v))), [ident, actor['id'], core.now(), *v.values()])
    return {'id': ident}

def remove_partner(c, actor, partner_id):
    schema(c);_staff(actor)
    if not c.execute('DELETE FROM partner WHERE id=? AND owner_id=?', (partner_id, actor['id'])).rowcount:raise PermissionError('Удалить партнёра может тот, кто его добавил')
    return {'status': 'removed'}

def _fill(body, language, e, kind, items):
    """(text, missing). A field with no value stays visible as «___» so it is not sent by accident."""
    day = date.fromisoformat(e['day'])
    values = {'дата': chats.when({**dict(e), 'start_time': 'x', 'end_time': ''}).rsplit(',', 1)[0] if language == 'ru' else day.strftime('%d.%m.%Y'),
              'время': e['start_time'] + (f"–{e['end_time']}" if e['end_time'] else ''), 'место': e['place'], 'формат': FORMAT_NAMES[language].get(kind, ''), 'список': items}
    missing = []
    def put(m):
        value = values.get(m[1])
        if value is None:return m[0]
        if not value:missing.append(m[1])
        return value or '___'
    return re.sub(r'\{([а-я]+)\}', put, body), sorted(set(missing))

def messages(c, actor, event_id):
    """A ready text for every partner in the city of the shoot, and general ones when nobody is added there."""
    e = _event(c, actor, event_id);est = estimate(c, actor, event_id)
    people = [p for p in partners(c, actor) if est['city'] and p['city'].lower() == est['city'].lower()]
    if not people:people = [{'name': 'Любой ' + n, 'kind': k, 'city': '', 'contact': '', 'language': 'ru', 'body': ''} for k, n in (('rental', 'рентал'), ('crew', 'оператор'))]
    out = []
    for p in people:
        about = TEXT_OF[p['kind']];listed = _list(est['items'], lambda i:(i['category'] == 'crew') == (about == 'crew'))
        text, missing = _fill(p['body'] or TEXTS[p['language']][about], p['language'], e, est['format'], listed)
        out.append({'name': p['name'], 'kind': PARTNER_KINDS[p['kind']], 'contact': p['contact'], 'text': text, 'missing': missing})
    return out
