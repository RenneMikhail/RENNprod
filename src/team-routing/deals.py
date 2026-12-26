"""The client's way: a request from the site or a link from a manager -> a personal page with a live manager, a price range, dates, a storyboard and samples.
The client sees no internal notes and no names of the crew. Every sample says whose work it is."""
import json
import chats, core, privacy, public_links as pl

STATUS = {'new': 'Новая заявка', 'working': 'Готовим предложение', 'sent': 'Предложение у клиента', 'yes': 'Клиент согласен', 'won': 'В работе', 'lost': 'Не сложилось'}
SAMPLE = ('author', 'renn', 'reference')


def schema(c):
    chats.schema(c)
    c.executescript('''
    CREATE TABLE IF NOT EXISTS deal(id TEXT PRIMARY KEY,intake_id TEXT UNIQUE,token TEXT UNIQUE NOT NULL,manager_id TEXT,lang TEXT NOT NULL DEFAULT 'ru',title TEXT NOT NULL,summary TEXT NOT NULL DEFAULT '',
      price_from INTEGER,price_to INTEGER,currency TEXT NOT NULL DEFAULT 'RUB',dates TEXT NOT NULL DEFAULT '',region TEXT NOT NULL DEFAULT '',storyboard TEXT NOT NULL DEFAULT '[]',samples TEXT NOT NULL DEFAULT '[]',
      note TEXT NOT NULL DEFAULT '',status TEXT NOT NULL DEFAULT 'new',version INTEGER NOT NULL DEFAULT 0,sent TEXT NOT NULL DEFAULT '',sent_at TEXT NOT NULL DEFAULT '',viewed_at TEXT NOT NULL DEFAULT '',created_at TEXT NOT NULL,updated_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS deal_message(id TEXT PRIMARY KEY,deal_id TEXT NOT NULL,side TEXT NOT NULL,text TEXT NOT NULL,created_at TEXT NOT NULL);
    ''')

SERVICES = {'professional': 'Профессиональная съёмка', 'reels': 'Reels', 'commercial': 'Реклама', 'art': 'Арт-съёмка', 'editing': 'Монтаж', 'graphics': 'Графика', 'cg': 'Графика', 'ai': 'AI-видео'}
SERVICES_EN = {'professional': 'Professional shoot', 'reels': 'Reels', 'commercial': 'Commercial', 'art': 'Art shoot', 'editing': 'Video editing', 'graphics': 'Graphics', 'cg': 'Graphics', 'ai': 'AI video'}

def for_intake(c, intake_id):
    """The personal page of a site request. Made once."""
    row = c.execute('SELECT token FROM deal WHERE intake_id=?', (intake_id,)).fetchone()
    if row:return row['token']
    i = c.execute("SELECT * FROM intake WHERE id=? AND kind='client'", (intake_id,)).fetchone()
    if not i:return None
    p = json.loads(i['payload']);token = pl.token();lang = p.get('locale') if p.get('locale') in pl.LANGUAGES else 'ru'
    title = (SERVICES if lang == 'ru' else SERVICES_EN).get(p.get('service'), 'Съёмка' if lang == 'ru' else 'Video')
    c.execute('INSERT OR IGNORE INTO deal(id,intake_id,token,lang,title,region,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)', (core.uid(), intake_id, token, lang, title, str(p.get('city') or '')[:120], i['created_at'], core.now()))
    return c.execute('SELECT token FROM deal WHERE intake_id=?', (intake_id,)).fetchone()['token']

def _request(c, actor, d):
    """The original request, with contacts and budget only for those who hold these rights."""
    i = c.execute('SELECT * FROM intake WHERE id=?', (d['intake_id'],)).fetchone() if d['intake_id'] else None
    return json.loads(privacy.intake(dict(i), actor)['payload']) if i else {}

def _deal(c, actor, ident):
    pl.staff(actor)
    d = c.execute('SELECT * FROM deal WHERE id=?', (ident,)).fetchone()
    if not d or (actor['role'] != 'owner' and d['manager_id'] not in (None, actor['id'])):raise PermissionError('Заявка недоступна')
    return d

def _touch(c, ident, **values):
    values['updated_at'] = core.now()
    c.execute('UPDATE deal SET %s WHERE id=?' % ','.join(k + '=?' for k in values), [*values.values(), ident])

def listing(c, actor):
    pl.staff(actor)
    for r in c.execute("SELECT id FROM intake WHERE kind='client' AND id NOT IN (SELECT intake_id FROM deal WHERE intake_id IS NOT NULL)").fetchall():for_intake(c, r['id'])
    rows = c.execute('SELECT * FROM deal' + ('' if actor['role'] == 'owner' else ' WHERE manager_id IS NULL OR manager_id=?') + ' ORDER BY updated_at DESC LIMIT 300', () if actor['role'] == 'owner' else (actor['id'],)).fetchall()
    out = []
    for d in rows:
        last = c.execute('SELECT side FROM deal_message WHERE deal_id=? ORDER BY created_at DESC,rowid DESC LIMIT 1', (d['id'],)).fetchone()
        out.append({'id': d['id'], 'title': d['title'], 'region': d['region'], 'status': d['status'], 'status_name': STATUS[d['status']], 'manager': (pl.manager_card(d['manager_id']) or {}).get('name'), 'created_at': d['created_at'][:10],
                    'viewed': bool(d['viewed_at']), 'waiting': bool(last and last['side'] == 'client'), 'contact': _request(c, actor, d).get('contact', '')})
    out.sort(key=lambda x:(not (x['waiting'] or x['status'] in ('new', 'yes')), x['status'] in ('won', 'lost')))
    return {'deals': out}

def get(c, actor, ident):
    d = _deal(c, actor, ident)
    return {**{k: d[k] for k in d.keys() if k != 'sent'}, 'storyboard': json.loads(d['storyboard']), 'samples': json.loads(d['samples']), 'status_name': STATUS[d['status']], 'statuses': STATUS, 'request': _request(c, actor, d),
            'manager': pl.manager_card(d['manager_id']), 'mine': d['manager_id'] == actor['id'], 'messages': _messages(c, ident)}

def _messages(c, ident):
    return [dict(m) for m in c.execute('SELECT side,text,created_at FROM deal_message WHERE deal_id=? ORDER BY created_at,rowid LIMIT 500', (ident,))]

def take(c, actor, ident):
    """The live manager the client will see. One request, one manager."""
    pl.staff(actor)
    if not c.execute("UPDATE deal SET manager_id=?,status=CASE status WHEN 'new' THEN 'working' ELSE status END,updated_at=? WHERE id=? AND manager_id IS NULL", (actor['id'], core.now(), ident)).rowcount:raise ValueError('Заявку уже ведёт другой менеджер')
    return {'status': 'saved'}

def save(c, actor, p):
    """The draft. The client keeps seeing the last sent version until send()."""
    pl.staff(actor)
    low, high = pl.money(p.get('price_from'), 'Цена от'), pl.money(p.get('price_to'), 'Цена до')
    if low is not None and high is not None and low > high:raise ValueError('Цена «от» больше цены «до»')
    if (p.get('currency') or 'RUB') not in pl.CURRENCIES or (p.get('lang') or 'ru') not in pl.LANGUAGES:raise ValueError('Проверьте язык и валюту')
    frames, samples = p.get('storyboard') or [], p.get('samples') or []
    if not isinstance(frames, list) or not isinstance(samples, list) or len(frames) > 30 or len(samples) > 12:raise ValueError('До 30 кадров и до 12 примеров')
    if any(not isinstance(s, dict) or s.get('label') not in SAMPLE for s in samples):raise ValueError('У каждого примера укажите, чья это работа')
    v = {'title': pl.text(p.get('title'), 'Название', 160, True), 'summary': pl.text(p.get('summary'), 'Что сделаем', 3000), 'price_from': low, 'price_to': high, 'currency': p.get('currency') or 'RUB', 'lang': p.get('lang') or 'ru',
         'dates': pl.text(p.get('dates'), 'Даты', 300), 'region': pl.text(p.get('region'), 'Город', 120), 'note': pl.text(p.get('note'), 'Заметка для себя', 3000),
         'storyboard': json.dumps([{'text': pl.text(f.get('text'), 'Кадр', 500, True), 'url': pl.url(f.get('url'), 'Картинка кадра')} for f in frames], ensure_ascii=False),
         'samples': json.dumps([{'title': pl.text(s.get('title'), 'Пример', 160, True), 'url': pl.url(s.get('url'), 'Пример', True), 'label': s['label']} for s in samples], ensure_ascii=False)}
    if p.get('id'):
        d = _deal(c, actor, p['id'])
        if not d['manager_id']:raise ValueError('Сначала возьмите заявку')
        _touch(c, d['id'], **v);return {'id': d['id']}
    ident = core.uid()
    v.update(id=ident, token=pl.token(), manager_id=actor['id'], status='working', created_at=core.now(), updated_at=core.now())
    c.execute('INSERT INTO deal(%s) VALUES(%s)' % (','.join(v), ','.join('?' * len(v))), list(v.values()))
    return {'id': ident}

SHOWN = ('title', 'summary', 'price_from', 'price_to', 'currency', 'dates', 'region', 'storyboard', 'samples')

def send(c, actor, ident):
    """Freeze the draft as what the client sees. The manager sends the link themselves."""
    d = _deal(c, actor, ident)
    if not d['manager_id']:raise ValueError('Сначала возьмите заявку')
    if not d['summary'] or not d['dates'] or d['price_from'] is None:raise ValueError('Заполните, что сделаем, даты и цену')
    _touch(c, ident, sent=json.dumps({k: d[k] for k in SHOWN}, ensure_ascii=False), status='sent', version=d['version'] + 1, sent_at=core.now(), viewed_at='');return {'status': 'sent'}

def set_status(c, actor, ident, status):
    d = _deal(c, actor, ident)
    if status not in STATUS:raise ValueError('Неизвестный статус')
    if not d['manager_id']:raise ValueError('Сначала возьмите заявку')
    _touch(c, ident, status=status);return {'status': status}

def reply(c, actor, ident, body):
    d = _deal(c, actor, ident)
    if not d['manager_id']:raise ValueError('Сначала возьмите заявку')
    c.execute("INSERT INTO deal_message VALUES(?,?,'manager',?,?)", (core.uid(), ident, pl.text(body, 'Сообщение', 3000, True), core.now()));_touch(c, ident);return {'status': 'saved'}

def new_link(c, actor, ident):_deal(c, actor, ident);_touch(c, ident, token=pl.token());return {'status': 'saved'}

def to_edit(c, actor, ident):
    """An agreed editing job becomes an order in the editing cabinet. Repeating the press opens the same order."""
    import edits
    d = _deal(c, actor, ident);old = c.execute('SELECT id FROM edit_order WHERE deal_id=?', (ident,)).fetchone()
    if old:return {'id': old['id']}
    if not d['manager_id']:raise ValueError('Сначала возьмите заявку')
    ask = _request(c, actor, d);price = d['price_to'] if d['price_to'] == d['price_from'] else None
    made = edits.save(c, actor, {'title': d['title'], 'client_name': str(ask.get('name') or '')[:160], 'client_contact': str(ask.get('contact') or '')[:300], 'client_lang': d['lang'], 'brief': d['summary'], 'client_price': price, 'client_currency': d['currency']})
    c.execute('UPDATE edit_order SET deal_id=?,manager_id=? WHERE id=?', (ident, d['manager_id'], made['id']));_touch(c, ident, status='won');return made


# ---------- the client's page ----------

def public(c, token, staff=False):
    d = pl.by_token(c, 'deal', 'token', token)
    if d['sent'] and not d['viewed_at'] and not staff:c.execute('UPDATE deal SET viewed_at=? WHERE id=?', (core.now(), d['id']))
    offer = json.loads(d['sent']) if d['sent'] else None
    if offer:offer['storyboard'], offer['samples'] = json.loads(offer['storyboard']), json.loads(offer['samples'])
    return {'lang': d['lang'], 'title': offer['title'] if offer else d['title'], 'state': 'closed' if d['status'] == 'lost' else 'agreed' if d['status'] in ('yes', 'won') else 'offer' if offer else 'preparing', 'version': d['version'],
            'offer': offer, 'manager': pl.manager_card(d['manager_id']), 'messages': _messages(c, d['id'])}

def client_message(c, token, body):
    d = pl.by_token(c, 'deal', 'token', token);body = pl.text(body, 'Message', 3000, True)
    if c.execute("SELECT COUNT(*) FROM deal_message WHERE deal_id=? AND side='client' AND created_at>?", (d['id'], core.now()[:10])).fetchone()[0] >= 50:raise ValueError('Too many messages today')
    c.execute("INSERT INTO deal_message VALUES(?,?,'client',?,?)", (core.uid(), d['id'], body, core.now()));_touch(c, d['id'])
    pl.notify(c, d['manager_id'], f"Клиент написал по заявке «{d['title']}». Ответьте в разделе «Клиенты».");return {'status': 'saved'}

def client_yes(c, token, version):
    """Agreement to the version on the screen, not to one the manager has changed since."""
    d = pl.by_token(c, 'deal', 'token', token)
    if d['status'] != 'sent' or version != d['version']:raise ValueError('The offer has changed. Please reload the page.')
    _touch(c, d['id'], status='yes');pl.notify(c, d['manager_id'], f"Клиент согласен с предложением «{d['title']}». Свяжитесь с ним.");return {'status': 'saved'}
