"""What people settle in the group in passing and lose later: money, a replaced camera, one more stand, «стирай карту», remarks to the cut.
The code notices the words, the one who decides gets a card with the exact quote, and only their «yes» writes it down. Nothing is retold by the model.
Remarks to the cut and a link to a new version need no permission: they go straight to the person who works with them."""
import json, re
from datetime import datetime, timedelta
import chats, core, gear, knowledge, people

BACK, HOURS = 5, 12  # an answer belongs to one of the last messages of the same half a day
NUMBER = r'(?:\d[\d ]*|двадцать|тридцать|сорок|пятьдесят|десять|пятнадцать|сто|полторы|три|четыре|пять|две)'
ASSENT = re.compile(r'^(?:да|ага|угу|ок|окей|норм\w*|хорошо|договорились|пойд[её]т|подходит|годится|согласен|согласна|давай\w*|конечно|можно|стирай\w*|\+|👍|принято|супер|без проблем|устраивает|ид[её]т|по рукам|согласован\w*|утвержда\w*|ладно|добро|принимается|сделаем|сделаю|записал\w*|бер[её]м|беру)(?![\w-])|^[^?]{0,25}[, ]да[.! ]*$', re.I)
REFUSE = re.compile(r'^(?:нет|не надо|не нужно|погоди|подожди|стоп|нельзя|пока не)', re.I)
MONEY = re.compile(rf'\b(?:ставк\w*|гонорар\w*|за смену|переработк\w*|предоплат\w*|аванс\w*|скидк\w*)\b.*{NUMBER}|{NUMBER}\s*(?:тыс\w*|к\b|руб\w*|₽|€|евро|\$)?\s*(?:за смену|за день|в час|за ролик|за монтаж|за вс[её])|\b(?:возьму|беру|прошу|хочу|стоит|выйдет|обойд\w+|за|оплат\w+|плачу|заплат\w+)\b[^.?!]{{0,40}}{NUMBER}\s*(?:тыс\w*|руб\w*|₽|€|евро|\$)|\b\d{{1,3}}[ \u00a0]?000\b(?! ?(?:км|подпис|просмотр|чел|к\b|k\b|кельв|раз))|\b\d[\d ]*\s?(?:тыс\w*|руб\w*|₽|€|евро|\$)|\b(?:мой день|моя смена|смена|съ[её]мочный день) (?:теперь |стоит |будет |по )+\d{{2,3}}(?![\d:.-]| ?(?:январ|феврал|март|апрел|ма[яй]|июн|июл|август|сентябр|октябр|ноябр|декабр|час|числ|минут|человек))|\b(?:я|свет\w*|звук\w*|камер\w*|смен\w*|монтаж\w*|вс[её]|сдела\w*|возьм\w*|бер\w*|отда\w*)\b[^.?!]{{0,30}}\bза \d{{2,3}}(?=\s*(?:$|[.,!?]))', re.I | re.S)
ERASE = re.compile(r'\b(?:карт[уыа]|флешк\w*|носител\w*)\b.*\b(?:формат\w*|стира\w*|стереть|очист\w*|чист\w*)|\b(?:формат\w*|стира\w*|стереть|очист\w*)\b.*\b(?:карт[уыа]|флешк\w*)', re.I | re.S)
SWAP = re.compile(r'(?P<old>[\w .-]{2,40}?)[^.!?\n]{0,30}?,? ?\bвместо (?:не[её]|него|них)\b,? (?:будет |есть |дам |дадим |могу дать |поставлю )?(?P<new>[\w .-]{2,40})|(?P<new2>[\w .-]{2,40}?) вместо (?P<old2>[\w .-]{2,40})|(?:замен\w+|меняем|поменя\w+) (?P<old3>[\w .-]{2,40}?) на (?P<new3>[\w .-]{2,40})|(?P<old4>[\w-]+(?: [\w-]+)?) (?:в ремонте|сломал\w*|сломан\w*|занят\w*|не работает|не приехал\w*|не дали|нет в наличии)[^.!?\n]{0,12}?(?:,|и|но|поэтому) (?:я )?(?:беру|берем|берём|возьму|возьмем|возьмём|везу|везем|везём|поставлю|дам|дадим) (?P<new4>[\w .-]{2,40})|вместо (?P<old5>[\w-]+(?: (?:мм|mm|[\w-]*\d[\w-]*))?),? (?:я )?(?:беру|берем|берём|возьму|возьмем|возьмём|везу|везем|везём|поставлю|дам|дадим) (?P<new5>[\w .-]{2,40})', re.I)
ADD = re.compile(r'\b(?:добавь\w*|докинь\w*|доп\w* возьм\w*|(?:возьми|захвати|прихвати|привези|докупи|положи)(?:те)?|закажите ещ[её]|нуж(?:ен|на|но|ны) ещ[её]|ещ[её] нуж\w+)\s+(?:пожалуйста,? )?(?:ещ[её] )?(?P<what>[^.!?\n]{3,120})', re.I)
CUT = re.compile(r'\b(?:сборк\w*|верси\w*|монтаж\w*|чернов\w*|финал\w*|драфт\w*|cut|v\d+)\b', re.I)
MARK = re.compile(r'(?<!\d)(?:\d{1,2}:)?\d{1,2}[:.]\d{2}(?!\d)')
REMARK = re.compile(r'титр|перебив|пауз|склейк|звук|музык|убер|убра|встав|замен|длинн|коротк|цвет|лого|план|т[её]мн|светл|кадр|обреж|сократ|рано|поздно|оставь|громк|тих|опечат', re.I)
MONTH = re.compile(r'\b(?:январ|феврал|март|апрел|ма[яй]\b|июн|июл|август|сентябр|октябр|ноябр|декабр|съ[её]мк|созвон|встреч)', re.I)
NAMES = {'money': 'Деньги', 'swap': 'Замена', 'add': 'Дополнение к списку', 'erase': 'Карты', 'cut': 'Монтаж', 'marks': 'Правки'}


def schema(c):
    for one in '''CREATE TABLE IF NOT EXISTS project_fact(id INTEGER PRIMARY KEY AUTOINCREMENT,order_id TEXT NOT NULL,chat_id INTEGER NOT NULL,kind TEXT NOT NULL,quote TEXT NOT NULL,data TEXT NOT NULL DEFAULT '{}',by_tg INTEGER NOT NULL DEFAULT 0,by_name TEXT NOT NULL DEFAULT '',
      message_id INTEGER NOT NULL,status TEXT NOT NULL,decided_by TEXT NOT NULL DEFAULT '',at TEXT NOT NULL,UNIQUE(message_id,kind));
    CREATE TABLE IF NOT EXISTS fact_read(chat_id INTEGER PRIMARY KEY,last_id INTEGER NOT NULL)'''.split(';'):c.execute(one)  # executescript would commit the update that the bot is working on

def known(c, order, *kinds):
    if not c.execute("SELECT 1 FROM sqlite_master WHERE name='project_fact'").fetchone():return []
    return c.execute(f"SELECT * FROM project_fact WHERE order_id=? AND status='yes' AND kind IN ({','.join('?' * len(kinds))}) ORDER BY id DESC", (order, *kinds)).fetchall()

def quote(m):return f"{m['author_name']}: «{' '.join(m['text'].split())[:300]}»"

def _things(text):
    """«2 C-stand и вентилятор» -> [{'name', 'qty'}]."""
    out = []
    for part in re.split(r',|\s+и\s+|;', text):
        part = re.sub(r'^(?:(?:ещ[её]|тоже|туда|в список|пожалуйста)\s+)+', '', part.strip(), flags=re.I).strip(' .')
        m = re.match(rf'(\d{{1,3}}|{"|".join(gear_words())})\s*(?:шт\w*\.?|x|х)?\s+(.{{2,60}})$', part, re.I)
        name, n = (m[2], int(m[1]) if m[1].isdigit() else gear_words()[m[1].lower()]) if m else (part, 1)
        if 2 < len(name) <= 60 and re.search(r'[a-zа-я]{3}', name, re.I):out.append({'name': name, 'qty': n})
    return out[:10]

def gear_words():return {'один': 1, 'одну': 1, 'одна': 1, 'два': 2, 'две': 2, 'три': 3, 'четыре': 4, 'пять': 5, 'пару': 2, 'пара': 2}

def _is_gear(text):return bool(knowledge.gear(text)) or bool(re.search(r'\b[a-zа-я]{1,5}-?\d{1,4}\w?\b|\b\d{2,3} ?(?:мм|mm)\b|\b\d\d-\d{2,3}\b', text, re.I))

def _swap(text):
    m = SWAP.search(text)
    if not m:return None
    g = m.groupdict();pair = next(((g['old' + n], g['new' + n]) for n in ('5', '', '2', '3', '4') if g.get('new' + n)), None)
    model = lambda s:(re.search(r'\b\d\d-\d{2,3}\b(?: ?мм)?|\b\d{2,3} ?мм\b|\b[a-zа-я]*-?\d+\w*(?: ?(?:mk|mark|pro|max)\w*)?\b', s, re.I) or [' '.join(s.split()[:3])])[0].strip(' ,.')
    old, new = map(model, pair)
    lead = re.compile(r'^(?:(?:ок|есть|и|а|пожалуйста|могу|можем|готов|дать|взять|дам|дадим|возьму|возьмем|беру|берем|поставлю|поставим|предложить)\s+)+', re.I);new = lead.sub('', new) if not re.search(r'\d', new) else new;old = lead.sub('', old)
    if g['new2']:new = model(lead.sub('', g['new2'].split(',')[-1].strip()))
    if g['new2'] and re.fullmatch(r'(?:не[её]|него|них|этого|этой)', g['old2'].split()[0], re.I):
        named = re.findall(r'\b[A-Z][\w-]+(?: \d\w*)?', text[:text.find(new)]) if new in text else [];old = named[-1] if named else 'прежнее'
    if g['new']:old = model(text[:m.start('new')].rsplit('вместо', 1)[0])  # the whole phrase before «вместо неё»
    return {'old': old, 'new': new} if old and new and _is_gear(old + ' ' + text) and old.lower() != new.lower() else None

PHONE = re.compile(r'(?:\+?\d[ ()-]*){10,12}(?!\d)')

def _find(m, back):
    """What one message settles, or None: (kind, message with the words, data)."""
    text = PHONE.sub('…', m['text'].strip());back = [{**b, 'text': PHONE.sub('…', b['text'])} for b in map(dict, back)] if any(PHONE.search(b['text']) for b in back) else back  # a telephone is not a sum
    if text.count('\n') >= 3:return None  # a list of equipment or a plan of the day has its own way
    if ASSENT.match(text):
        for b in back:
            if b['author_tg'] == m['author_tg']:continue
            if REFUSE.match(b['text']):
                first = next((x for x in back if x['id'] < b['id'] and MONEY.search(x['text'])), None) if re.search(NUMBER, b['text']) else None  # «нет, давай 2000»: the last number stands
                if first:return 'money', b, {'before': quote(first), 'yes': text[:200]}
                return None
            if ERASE.search(b['text']):return 'erase', b, {'yes': text[:200]}
            if s := _swap(b['text']):return 'swap', b, {**s, 'yes': text[:200]}
            if MONEY.search(b['text']):return 'money', b, {'yes': text[:200]}
    if '?' not in text:
        if ERASE.search(text) and not re.search(r'\bне\b', text, re.I) and re.search(r'\b(?:можно|можете|стирай\w*|чисти\w*|форматируй\w*|разреша\w*)\b', text, re.I):return 'erase', m, {}
        if re.search(r'\bдоговорились|\bитого|\bфиксируем|\bрешили', text, re.I) and MONEY.search(text):return 'money', m, {}
        if (a := ADD.search(text)) and any(_is_gear(x['name']) for x in _things(a['what'])):return 'add', m, {'items': _things(a['what'])}
    if MARK.search(text) and REMARK.search(text) and not MONTH.search(text) and (len(MARK.findall(text)) >= 2 or any('http' in b['text'] and CUT.search(b['text']) for b in back)):return 'marks', m, {}
    if 'http' in text and CUT.search(text) and not re.search(r'референс|пример', text, re.I):return 'cut', m, {'link': re.search(r'https?://\S+', text)[0]}
    return None

def step(c):
    """Read what is new in the groups, in order; a voice that is still being written down holds the rest. True when something was found."""
    schema(c);found = False
    for chat in c.execute('SELECT * FROM tg_chat WHERE active=1').fetchall():
        last = c.execute('SELECT last_id FROM fact_read WHERE chat_id=?', (chat['chat_id'],)).fetchone()
        if not last:
            top = c.execute('SELECT COALESCE(MAX(id),0) FROM tg_message WHERE chat_id=? AND received_at<?', (chat['chat_id'], (datetime.fromisoformat(core.now()) - timedelta(hours=HOURS)).isoformat())).fetchone()[0]  # the old talk of a group is history
            c.execute('INSERT INTO fact_read VALUES(?,?)', (chat['chat_id'], top));last = {'last_id': top}
        for m in c.execute("SELECT * FROM tg_message WHERE chat_id=? AND id>? AND private=0 ORDER BY id LIMIT 50", (chat['chat_id'], last['last_id'])).fetchall():
            if m['stt'] == 'queued':break
            back = c.execute("SELECT * FROM tg_message WHERE chat_id=? AND id<? AND private=0 AND text!='' AND sent_at>? ORDER BY id DESC LIMIT ?", (chat['chat_id'], m['id'], (datetime.fromisoformat(m['sent_at']) - timedelta(hours=HOURS)).isoformat(), BACK)).fetchall()
            if m['text'] and (hit := _find(m, back)):found = _take(c, chat, m, *hit) or found
            c.execute('UPDATE fact_read SET last_id=? WHERE chat_id=?', (m['id'], chat['chat_id']))
    return found

def _with(c, order, *wanted):
    """The people of the project with one of these roles."""
    return [r['author_tg'] for r in c.execute('SELECT DISTINCT author_tg FROM tg_message WHERE order_id=? AND private=0', (order,)).fetchall() if set(wanted) & set(people.roles(c, r['author_tg'], order))]

def _say(c, ident, order, text, *rows):chats.queue(c, ident, 'text', text=text[:3900], _order=order, **({'reply_markup': {'inline_keyboard': [[{'text': t, 'callback_data': d} for t, d in row] for row in rows]}} if rows else {}))

def _take(c, chat, m, kind, words, data):
    order = chat['order_id'];boss = chats.decider(c, order, chat['chat_id']);sure = chats.can_confirm(c, m['author_tg'], order)
    status = 'yes' if kind in ('cut', 'marks') else 'yes' if kind == 'erase' and sure else 'asked'
    if kind == 'money':data['to'] = m['author_tg']
    if kind == 'cut':data['n'] = 1 + c.execute("SELECT COUNT(*) FROM project_fact WHERE order_id=? AND kind='cut'", (order,)).fetchone()[0]
    text = (data['before'] + '\n' if data.get('before') else '') + quote(words) + (f"\n{m['author_name']}: «{data['yes']}»" if data.get('yes') else '')
    try:n = c.execute('INSERT INTO project_fact(order_id,chat_id,kind,quote,data,by_tg,by_name,message_id,status,at) VALUES(?,?,?,?,?,?,?,?,?,?)', (order, chat['chat_id'], kind, text, json.dumps(data, ensure_ascii=False), words['author_tg'], words['author_name'], words['id'], status, core.now())).lastrowid
    except core.sqlite3.IntegrityError:return False
    if kind == 'marks':
        to = [i for i in _with(c, order, 'editor', 'colorist', 'sound_post') if i != m['author_tg']] or ([boss] if boss and boss != m['author_tg'] else [])
        for i in to:_say(c, i, order, f"Правки к монтажу, {m['author_name']}:\n\n" + _list(m['text']), [('Принял', f'pf:g:{n}')])
    elif kind == 'cut':
        for i in dict.fromkeys(x for x in [boss, *_with(c, order, 'producer', 'director')] if x and x != m['author_tg']):_say(c, i, order, f"Монтаж, версия {data['n']}. Автор: {m['author_name']}\n{data['link']}", [('Принять версию', f'pf:o:{n}'), ('Есть правки', f'pf:e:{n}')])
    elif status == 'yes':_erased(c, order, m['author_name'], words, m)
    elif boss:
        what = {'money': 'Записать договорённость о деньгах?', 'swap': f"Замена техники: {data.get('old')} → {data.get('new')}. Записать в список?", 'add': 'Добавить в список техники?\n' + '\n'.join(f"• {i['name']}: {i['qty']}" for i in data.get('items', [])), 'erase': 'Можно стирать карты?'}[kind]
        _say(c, boss, order, what + '\n\n' + text, [('Да, можно' if kind == 'erase' else 'Записать', f'pf:y:{n}'), ('Нет', f'pf:n:{n}')])
    return True

def _list(text):
    """Remarks one per line, by their time marks."""
    marks = [x.start() for x in MARK.finditer(text)];cuts = [re.search(r'(?:на |в |с )?$', text[:i], re.I).start() for i in marks]
    parts = [text[a:b].strip(' ,;\n') for a, b in zip([0, *cuts], [*cuts, len(text)])] if cuts else [text]
    return '\n'.join('▫️ ' + p for p in parts if p)

def _erased(c, order, who, words, m=None):
    asked = {words['author_tg'], *_with(c, order, 'dit', 'camera', 'dop')} - {m['author_tg'] if m else 0}
    for i in asked:_say(c, i, order, f'{who}: карты можно стирать, записал. Сначала проверьте, что материал открывается с обеих копий.')

def press(c, query):
    ident, message, parts = (query.get('from') or {}).get('id'), query.get('message') or {}, str(query.get('data')).split(':');schema(c)
    f = c.execute('SELECT * FROM project_fact WHERE id=?', (parts[2],)).fetchone() if len(parts) == 3 and parts[2].isdigit() else None
    if not f or (message.get('chat') or {}).get('id') != ident:return 'Уже неактуально.'
    data = json.loads(f['data']);close = lambda text:chats.queue(c, ident, 'replace', str(message.get('message_id')), text=text)
    if parts[1] == 'g':
        if f['kind'] != 'marks':return 'Уже неактуально.'
        close((message.get('text') or 'Правки') + '\n\n✅ Приняли в работу.');boss = chats.decider(c, f['order_id'], f['chat_id'])
        if boss and boss != ident:_say(c, boss, f['order_id'], 'Монтажёр принял правки в работу.')
        return 'Принято'
    actor = chats.can_confirm(c, ident, f['order_id'])
    if not actor:return 'Это решает менеджер проекта.'
    if f['kind'] == 'cut' and parts[1] in 'oe':
        if data.get('state'):return 'По этой версии уже есть решение.'
        data['state'] = 'ok' if parts[1] == 'o' else 'marks';c.execute('UPDATE project_fact SET data=?,decided_by=? WHERE id=?', (json.dumps(data, ensure_ascii=False), actor['id'], f['id']))
        close((message.get('text') or '') + ('\n\n✅ Версия принята.' if parts[1] == 'o' else '\n\nЖду правки.'))
        if parts[1] == 'o':_say(c, f['by_tg'], f['order_id'], f"Версия {data['n']} принята, спасибо!");return 'Принято'
        import answers
        answers.schema(c);c.execute("UPDATE team_question SET status='asked' WHERE to_tg=? AND status='answering'", (ident,))
        c.execute("INSERT INTO team_question(order_id,tg_id,text,status,to_tg,at) VALUES(?,?,?,'answering',?,?)", (f['order_id'], f['by_tg'], f"монтаж, версия {data['n']}", ident, core.now()))
        _say(c, ident, f['order_id'], 'Напишите правки одним сообщением, лучше с таймкодами: «02:15 длинная пауза». Передам монтажёру.');return 'Жду правки'
    if f['status'] != 'asked' or parts[1] not in 'yn':return 'По этому уже есть решение.'
    yes = parts[1] == 'y'
    c.execute('UPDATE project_fact SET status=?,decided_by=? WHERE id=?', ('yes' if yes else 'no', actor['id'], f['id']));extra = ''
    if yes and f['kind'] in ('swap', 'add'):extra = _to_list(c, f, data, actor)
    if yes and f['kind'] == 'erase':_erased(c, f['order_id'], 'Менеджер', {'author_tg': f['by_tg']})
    close(f"{'✅ Записал' if yes else 'Не записываю'}: {NAMES[f['kind']].lower()}\n\n{f['quote']}" + extra);return 'Записал' if yes else 'Хорошо'

def _to_list(c, f, data, actor):
    """The change goes into the saved list of the nearest shoot, when there is one."""
    chat = chats.chat_row(c, f['chat_id'])
    for e in gear._shoots(c, f['order_id'], chat['tz']):
        row = c.execute('SELECT * FROM estimate WHERE event_id=?', (e['id'],)).fetchone()
        if not row:continue
        items = json.loads(row['items']);key = gear._key
        if f['kind'] == 'swap':
            hit = next((i for i in items if key(data['old']) in key(i['name'])), None)
            if hit:hit.update(name=re.sub(re.escape(data['old']), data['new'], hit['name'], flags=re.I) if data['old'].lower() in hit['name'].lower() else data['new'], note=f"замена вместо {data['old']}")
            else:items.append(_item(data['new'], 1, f"замена вместо {data['old']}"))
        else:
            for new in data['items']:
                hit = next((i for i in items if key(new['name']) in key(i['name']) or key(i['name']) in key(new['name'])), None)
                if hit:hit.update(qty=hit['qty'] + new['qty'], on=True, note=f"добавлено ещё {new['qty']}")
                else:items.append(_item(new['name'], new['qty'], 'добавлено из чата'))
        c.execute('UPDATE estimate SET items=?,updated_at=?,updated_by=? WHERE event_id=?', (json.dumps(gear.kits._clean(items), ensure_ascii=False), core.now(), actor['id'], e['id']))
        for i in _with(c, f['order_id'], 'rental', *(('gaffer',) if any((knowledge.gear(x['name']) or {}).get('department') == 'light' for x in data.get('items', [])) else ())):
            _say(c, i, f['order_id'], 'Список техники изменился: ' + (f"{data['old']} → {data['new']}" if f['kind'] == 'swap' else ', '.join(f"{x['name']} +{x['qty']}" for x in data['items'])) + '.')
        return '\n\nСписок техники обновил.'
    return '\n\nСписка техники к съёмке ещё нет: добавьте это, когда пришлёте список.'

def _item(name, qty, note):return {'category': (knowledge.gear(name) or {'category': 'other'})['category'], 'name': name[:1].upper() + name[1:], 'qty': qty, 'on': True, 'note': note, 'price': None, 'price_max': None, 'currency': '', 'source': 'из чата', 'checked_at': ''}
