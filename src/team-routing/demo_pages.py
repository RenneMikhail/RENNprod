"""Puts the working pages (calendar, gear and estimate, editing, clients) on the public site: python3 demo_pages.py
The pages in docs/work are the same files the server gives, with invented records inside and no server behind them.
Nothing is read from a real database: everything below is made up in a temporary folder and thrown away."""
import json, os, tempfile
from datetime import date
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
OUT = HERE.parent.parent / 'docs' / 'work'
CHAT = -100
SHIM = '''<script>
/* Public example: answers were prepared in advance, there is no server and nothing is saved. */
(()=>{const DATA=__DATA__;const key=(p,b)=>p+' '+JSON.stringify(Object.keys(b).filter(k=>b[k]!=null).sort().map(k=>[k,b[k]]));
window.fetch=async(path,o)=>{const found=DATA[key(path,JSON.parse(o&&o.body||'{}'))];
 const r=found?{status:200,ok:true,body:found}:{status:400,ok:false,body:{error:/get|list|messages/.test(path)?'В примере этого варианта нет. В рабочей версии он посчитается.':(document.documentElement.lang==='en'?'This is an example: nothing is sent or saved.':'Это пример: изменения не сохраняются и никому не отправляются.')}};
 return {status:r.status,ok:r.ok,json:async()=>JSON.parse(JSON.stringify(r.body))}};})();
</script>
'''


def build():
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        import auth, core
        with patch.object(core, 'DB', tmp / 'core.sqlite'), patch.object(auth, 'DB', tmp / 'auth.sqlite'), patch.dict(os.environ, {'RENN_PROD_ENV_FILE': str(tmp / 'none')}):
            import chats, deals, edits, kits, projects
            core.init();auth.init()
            boss = {'id': auth.create_user('demo', 'demo-password-long', 'manager'), 'role': 'manager', 'permissions': ['tasks:approve'], 'username': 'demo'}
            data = {}
            def keep(path, body, answer):
                data[path + ' ' + json.dumps(sorted([k, v] for k, v in body.items() if v is not None), ensure_ascii=False, separators=(',', ':'))] = answer
            with core.connect() as c:
                chats.schema(c);kits.schema(c);edits.schema(c);deals.schema(c)
                names = _records(c, boss, chats, deals, edits, kits, projects)
                keep('/api/calendar/list', {}, chats.calendar(c, boss, '2027-01-01'))
                keep('/api/calendar/transcript', {'chat': CHAT}, chats.transcript(c, boss, CHAT))
                for e in c.execute("SELECT id FROM calendar_event WHERE kind='shoot'").fetchall():
                    keep('/api/kit/get', {'event': e['id']}, kits.estimate(c, boss, e['id']))
                    keep('/api/kit/messages', {'event': e['id']}, {'messages': kits.messages(c, boss, e['id'])})
                    for kind in chats.FORMATS:
                        for city in ('Москва', 'Барселона'):keep('/api/kit/get', {'event': e['id'], 'format': kind, 'city': city}, kits.estimate(c, boss, e['id'], kind, city))
                keep('/api/kit/partners', {}, {'partners': kits.partners(c, boss), 'kinds': kits.PARTNER_KINDS, 'languages': kits.LANGUAGES})
                keep('/api/edits/list', {}, edits.listing(c, boss));keep('/api/clients/list', {}, deals.listing(c, boss))
                for i in names['orders']:
                    o = edits.get(c, boss, i);keep('/api/edits/get', {'id': i}, o)
                    for side in ('client_token', 'editor_token'):keep('/api/public/edit/get', {'token': o[side]}, edits.public(c, o[side]))
                for i in names['deals']:
                    d = deals.get(c, boss, i);keep('/api/clients/get', {'id': i}, d)
                    if d['token'] and d['version']:keep('/api/public/offer/get', {'token': d['token']}, deals.public(c, d['token'], True))
                links = {'demo-podcast': c.execute("SELECT id FROM calendar_event WHERE format='podcast'").fetchone()['id'], 'demo-offer': deals.get(c, boss, names['deals'][0])['token'], 'demo-client': edits.get(c, boss, names['orders'][1])['client_token'], 'demo-editor': edits.get(c, boss, names['orders'][0])['editor_token']}
    text = json.dumps(data, ensure_ascii=False, separators=(',', ':'), default=str).replace('</', '<\\/').replace('https://video.example/', '../shooting/media/')
    for name, token in links.items():text = text.replace(token, name)
    OUT.mkdir(exist_ok=True)
    import flow
    (OUT / 'flow.html').write_text(_page(flow.page(), '{}').replace('Пример с выдуманными данными.', 'Порядок действий по видам съёмок.'))
    for page in ('calendar', 'kit', 'edits', 'clients', 'offer', 'review'):
        (OUT / (page + '.html')).write_text(_page((HERE / (page + '.html')).read_text(), text))


def _page(html, data):
    for old in ('<a href="/projects">Проекты</a>', '<a href="/shoots">Съёмки</a>', '<a href="/account">Аккаунт</a>'):html = html.replace(old, '')
    for page in ('calendar', 'kit', 'edits', 'clients', 'flow'):
        html = html.replace(f'href="/{page}"', f'href="{page}.html"').replace(f"'/{page}'", f"'{page}.html'").replace(f"'/{page}?", f"'{page}.html?")
    html = html.replace('if(dirty)await save(false);', '')  # nothing can be saved here, the texts are ready
    for page in ('offer', 'review'):html = html.replace(f"location.origin+'/{page}#'", f"new URL('{page}.html',location.href).href+'#'")
    html = html.replace('<header><b>', '<header><b class="home">', 1).replace('</header>', '</header><p class="example">Пример с выдуманными данными. <a href="../">На главную</a></p>', 1)
    html = html.replace('</style>', '.example{margin:0 auto;max-width:720px;padding:10px 16px 0;font-size:13px;color:var(--muted)}.example a{display:inline-block;padding:10px 0}\n</style>', 1).replace('<meta charset="utf-8">', '<meta charset="utf-8">\n<meta name="robots" content="noindex,nofollow">', 1)
    return html.replace('</head>', SHIM.replace('__DATA__', data) + '</head>', 1).replace('__SESSION__', '')


def _records(c, boss, chats, deals, edits, kits, projects):
    import core
    order = projects.create(c, boss, dict(title='Подкаст «Точка роста»', kind='shoot', city='Москва', start='2027-01-01T10:00', end='2027-03-01T10:00', timezone='UTC'))['order_id']
    c.execute("INSERT INTO tg_chat(chat_id,order_id,title,tz,bound_by,bound_at,active) VALUES(?,?,?,?,?,?,1)", (CHAT, order, 'Подкаст · группа', 'Europe/Moscow', boss['id'], core.now()))
    talk = (('Анна', 'Коллеги, когда снимаем второй выпуск?'), ('Борис', 'Давайте в понедельник в 12, студия на Лесной'), ('Анна', 'Подходит, договорились'), ('Вера', 'Черновой монтаж отдам в пятницу'))
    for i, (who, words) in enumerate(talk, 1):
        c.execute("INSERT INTO tg_message(chat_id,order_id,tg_message_id,author_tg,author_name,kind,text,sent_at,received_at,analyzed) VALUES(?,?,?,?,?,?,?,?,?,1)", (CHAT, order, i, i, who, 'text', words, f'2027-01-08T09:0{i}:00+00:00', core.now()))
    add = lambda quote='', **v:chats.add_event(c, CHAT, order, v, quote)
    def confirm(event):chats.decide(c, boss, chats._pending(c, event)['id'], True, 'Анна')
    add('Давайте в понедельник в 12, студия на Лесной', kind='shoot', title='Съёмка подкаста', day='2027-01-11', start_time='12:00', place='Студия на Лесной', format='podcast')
    confirm(add(kind='call', title='Созвон по сценарию', day='2027-01-12', start_time='11:00', end_time='11:30'))
    confirm(add(kind='shoot', title='Интервью с архитектором', day='2027-01-14', start_time='10:00', end_time='16:00', place='Мастерская', format='interview'))
    confirm(add(kind='deadline', title='Черновой монтаж', day='2027-01-15'))
    for p in ({'name': 'Рентал «Пример»', 'kind': 'rental', 'city': 'Москва', 'language': 'ru'}, {'name': 'Example Rental', 'kind': 'rental', 'city': 'Барселона', 'language': 'es'}, {'name': 'Команда «Пример»', 'kind': 'crew', 'city': 'Москва', 'language': 'ru'}):kits.save_partner(c, boss, p)
    base = {'client_name': 'Northwind Studio', 'client_price': 3000, 'editor_cost': 80000, 'rate': 80, 'fees': 300, 'brief': 'Ролик на 60 секунд, вертикальный. Темп как в примере, титры на английском.', 'source_url': 'https://video.example/1.mp4', 'deadline_client': '2027-01-20', 'deadline_editor': '2027-01-18', 'editor_name': 'Монтажёр 1'}
    one = edits.save(c, boss, {'title': 'Ролик для запуска приложения', **base})['id'];o = edits.get(c, boss, one);edits.set_status(c, boss, one, 'assigned')
    edits.editor_upload(c, o['editor_token'], 'https://video.example/1.mp4', 'Первая сборка');v = edits.get(c, boss, one)['versions'][0]['id'];edits.send_version(c, boss, v)
    edits.client_answer(c, o['client_token'], v, False, [{'ms': 2000, 'text': 'Please make the logo bigger'}, {'ms': None, 'text': 'The music is too loud'}])
    c.execute("UPDATE edit_comment SET text_ru='Сделайте логотип крупнее' WHERE ms=2000");c.execute("UPDATE edit_comment SET text_ru='Музыка слишком громкая' WHERE ms IS NULL")
    two = edits.save(c, boss, {**base, 'title': 'Reel for a coffee brand', 'client_name': 'Bean & Co', 'client_price': 900, 'editor_cost': 25000, 'fees': 60, 'editor_name': 'Монтажёр 2'})['id']
    edits.add_version(c, boss, two, 'https://video.example/2.mp4');edits.send_version(c, boss, edits.get(c, boss, two)['versions'][0]['id'])
    deal = deals.save(c, boss, {'title': 'Монтаж подкаста, 4 выпуска', 'lang': 'ru', 'summary': 'Четыре выпуска по 40 минут: монтаж, звук, титры и по три коротких ролика из каждого.', 'price_from': 2400, 'price_to': 3200, 'currency': 'USD', 'dates': '11–25 января', 'region': 'Москва',
                                'storyboard': [{'text': 'Начало: самая сильная цитата гостя'}, {'text': 'Титры и вступление ведущего'}, {'text': 'Разговор, две камеры и общий план'}],
                                'samples': [{'title': 'Работа RENN Prod', 'url': 'https://video.example/3.mp4', 'label': 'renn'}, {'title': 'Темп, к которому идём', 'url': 'https://video.example/4.mp4', 'label': 'reference'}]})['id'];deals.send(c, boss, deal)
    return {'orders': [one, two], 'deals': [deal]}


if __name__ == '__main__':build()
