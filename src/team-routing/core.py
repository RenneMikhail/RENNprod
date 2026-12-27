"""Ren Prod local routing domain. No external dependencies."""
import os, sqlite3, json, uuid, math
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from pathlib import Path
import config
ROOT = Path(__file__).resolve().parent
DB = config.data_dir() / 'routing.sqlite3'
ROLE_LABELS = {'camera': 'Оператор', 'editor': 'Монтажёр', 'sound': 'Звукорежиссёр', 'manager': 'Менеджер', 'generative': 'AI-генератор', 'event': 'Организатор', 'cg': 'CG-специалист', 'fpv': 'FPV-дронщик', 'designer': 'Дизайнер', 'gaffer': 'Гаффер', 'lighting': 'Осветитель', 'driver': 'Водитель', 'costume': 'Костюмер', 'makeup': 'Гримёр'}
ROLES = list(ROLE_LABELS)
SKILLS = ['interview','multicam','color','sound','editing','generation','coordination','cg','fpv']
TASKS = ['shoot','edit','generate','event']
RATE_UNITS = {'shift8':'За смену (8 ч)','shift12':'За смену (12 ч)','hour':'За час','task':'За задачу'}
def now(): return datetime.now(timezone.utc).isoformat()
def uid(): return str(uuid.uuid4())
class Connection(sqlite3.Connection):
    def __exit__(self,*args):
        try:return super().__exit__(*args)
        finally:self.close()
def connect(path=None):
    c=sqlite3.connect(str(path or DB),timeout=20,isolation_level=None,factory=Connection)
    c.row_factory=sqlite3.Row;c.execute('PRAGMA foreign_keys=ON');c.execute('PRAGMA journal_mode=WAL');return c
def init(path=None):
    Path(path or DB).parent.mkdir(parents=True,exist_ok=True)
    with connect(path) as c: c.executescript('''
    CREATE TABLE IF NOT EXISTS specialist(id TEXT PRIMARY KEY,name TEXT NOT NULL,profile TEXT NOT NULL,verified INTEGER NOT NULL DEFAULT 0,telegram_id INTEGER UNIQUE,created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS skill(code TEXT PRIMARY KEY);
    CREATE TABLE IF NOT EXISTS availability(id TEXT PRIMARY KEY,specialist_id TEXT REFERENCES specialist(id),start TEXT,end TEXT,timezone TEXT,active INTEGER DEFAULT 1,CHECK(start<end));
    CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY,title TEXT,kind TEXT,city TEXT,start TEXT,end TEXT,brief TEXT,auto_assign INTEGER DEFAULT 0,status TEXT DEFAULT 'open',version INTEGER DEFAULT 1);
    CREATE TABLE IF NOT EXISTS role_slot(id TEXT PRIMARY KEY,order_id TEXT REFERENCES orders(id),role TEXT,skills TEXT,budget INTEGER,status TEXT DEFAULT 'open');
    CREATE TABLE IF NOT EXISTS offer(id TEXT PRIMARY KEY,slot_id TEXT REFERENCES role_slot(id),specialist_id TEXT REFERENCES specialist(id),version INTEGER,terms TEXT,deadline TEXT,status TEXT DEFAULT 'pending',UNIQUE(slot_id,specialist_id,version));
    CREATE TABLE IF NOT EXISTS assignment(id TEXT PRIMARY KEY,slot_id TEXT UNIQUE REFERENCES role_slot(id),specialist_id TEXT REFERENCES specialist(id),offer_id TEXT UNIQUE REFERENCES offer(id),confirmed_at TEXT);
    CREATE TABLE IF NOT EXISTS manager_acceptance(id TEXT PRIMARY KEY,order_id TEXT REFERENCES orders(id),specialist_id TEXT REFERENCES specialist(id),status TEXT DEFAULT 'pending',UNIQUE(order_id,specialist_id));
    CREATE UNIQUE INDEX IF NOT EXISTS one_manager ON manager_acceptance(order_id) WHERE status='accepted';
    CREATE TABLE IF NOT EXISTS workspace(id TEXT PRIMARY KEY,order_id TEXT UNIQUE REFERENCES orders(id),created_at TEXT);
    CREATE TABLE IF NOT EXISTS membership(workspace_id TEXT REFERENCES workspace(id),specialist_id TEXT REFERENCES specialist(id),role TEXT,PRIMARY KEY(workspace_id,specialist_id));
    CREATE TABLE IF NOT EXISTS notification(id TEXT PRIMARY KEY,order_id TEXT,specialist_id TEXT,event_key TEXT UNIQUE,channel TEXT,status TEXT DEFAULT 'queued',ack_at TEXT,deadline TEXT);
    CREATE TABLE IF NOT EXISTS command(id TEXT PRIMARY KEY,result TEXT);
    CREATE TABLE IF NOT EXISTS message(id TEXT PRIMARY KEY,workspace_id TEXT,specialist_id TEXT,body TEXT,created_at TEXT);
    CREATE TABLE IF NOT EXISTS intake(id TEXT PRIMARY KEY,kind TEXT,payload TEXT,created_at TEXT);
    CREATE TABLE IF NOT EXISTS bot_state(telegram_id INTEGER PRIMARY KEY,step INTEGER,payload TEXT);
    CREATE TABLE IF NOT EXISTS bot_meta(key TEXT PRIMARY KEY,value TEXT);
    '''); c.executemany('INSERT OR IGNORE INTO skill VALUES(?)',[(x,) for x in SKILLS])
    with connect(path) as c:
        columns={row['name'] for row in c.execute('PRAGMA table_info(availability)')}
        for name in ('city','activity'):
            if name not in columns:c.execute(f"ALTER TABLE availability ADD COLUMN {name} TEXT NOT NULL DEFAULT ''")
def normalize_interval(start,end,tz):
    zone=ZoneInfo(tz)
    def cv(s):
        d=datetime.fromisoformat(s)
        if d.tzinfo is None:d=d.replace(tzinfo=zone)
        return d.astimezone(timezone.utc).isoformat()
    a,b=cv(start),cv(end)
    if a>=b:raise ValueError('Конец интервала должен быть позже начала')
    return a,b

def validate(p):
    required=['name','city','roles','skills','tasks','mobility','equipment','rate','rate_unit','currency','languages','email','timezone','portfolio','portfolio_role']
    missing=[x for x in required if not p.get(x)]
    if missing:raise ValueError('Заполните: '+', '.join(missing))
    if not set(p['roles'])<=set(ROLES) or not set(p['skills'])<=set(SKILLS) or not set(p['tasks'])<=set(TASKS):raise ValueError('Выберите варианты из справочника')
    if p['mobility'] not in ['city','travel','remote']:raise ValueError('Неверный формат работы')
    if p['currency'] not in ['RUB','EUR','USD']:raise ValueError('Неверная валюта')
    if p['rate_unit'] not in RATE_UNITS:raise ValueError('Неверная единица оплаты')
    if p['equipment'] not in ['none','camera','camera_audio','studio']:raise ValueError('Неверная техника')
    if isinstance(p['rate'],bool) or not math.isfinite(float(p['rate'])) or float(p['rate'])<=0:raise ValueError('Ставка должна быть положительной')
    if '@' not in p['email']:raise ValueError('Укажите email')
    if not p['portfolio'].startswith(('https://','http://')):raise ValueError('Нужна ссылка на портфолио')
    ZoneInfo(p['timezone'])
    p['contact_verified']=False
    return p

def register(p,telegram_id=None,path=None,dbconn=None):
    p=validate(dict(p));ident=uid()
    with (nullcontext(dbconn) if dbconn else connect(path)) as c:
        if telegram_id:
            old=c.execute('SELECT id FROM specialist WHERE telegram_id=?',(telegram_id,)).fetchone()
            if old:ident=old['id']
        c.execute('INSERT INTO specialist VALUES(?,?,?,0,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name,profile=excluded.profile,verified=0',(ident,p['name'],json.dumps(p,ensure_ascii=False),telegram_id,now()))
    return ident

def busy(c,sid,start,end):
    return bool(c.execute("SELECT 1 FROM manager_acceptance m JOIN orders o ON o.id=m.order_id WHERE m.specialist_id=? AND m.status='accepted' AND o.start<? AND o.end>?",(sid,end,start)).fetchone() or c.execute('SELECT 1 FROM availability WHERE specialist_id=? AND active=1 AND start<? AND end>?',(sid,end,start)).fetchone() or c.execute('SELECT 1 FROM assignment a JOIN role_slot s ON s.id=a.slot_id JOIN orders o ON o.id=s.order_id WHERE a.specialist_id=? AND o.start<? AND o.end>?',(sid,end,start)).fetchone())
def availability_details(city,activity):
    for value,limit in ((city,120),(activity,200)):
        if not isinstance(value,str) or len(value)>limit:raise ValueError('Некорректный город или описание занятости')
    return city.strip(),activity.strip()

def block(sid,start,end,tz,path=None,city='',activity=''):
    city,activity=availability_details(city,activity)
    a,b=normalize_interval(start,end,tz)
    with connect(path) as c:
        c.execute('BEGIN IMMEDIATE')
        if busy(c,sid,a,b):raise ValueError('Пересечение с занятостью или подтверждённым назначением')
        ident=uid();c.execute('INSERT INTO availability(id,specialist_id,start,end,timezone,active,city,activity) VALUES(?,?,?,?,?,1,?,?)',(ident,sid,a,b,tz,city,activity));c.commit();return ident

def update_block(ident,sid,start=None,end=None,tz=None,path=None,city=None,activity=None):
    with connect(path) as c:
        c.execute('BEGIN IMMEDIATE')
        old=c.execute('SELECT * FROM availability WHERE id=? AND specialist_id=?',(ident,sid)).fetchone()
        if not old:raise ValueError('Интервал не найден')
        city,activity=availability_details(old['city'] if city is None else city,old['activity'] if activity is None else activity)
        c.execute('UPDATE availability SET active=0 WHERE id=?',(ident,))
        if start:
            a,b=normalize_interval(start,end,tz)
            if busy(c,sid,a,b):raise ValueError('Интервал конфликтует с назначением/занятостью')
            c.execute('UPDATE availability SET start=?,end=?,timezone=?,city=?,activity=?,active=1 WHERE id=?',(a,b,tz,city,activity,ident))
        c.commit()

def candidates(c,slot):
    o=c.execute('SELECT * FROM orders WHERE id=?',(slot['order_id'],)).fetchone();result=[]
    for s in c.execute('SELECT * FROM specialist WHERE verified=1 ORDER BY id'):
        p=json.loads(s['profile'])
        if p.get('archived'):continue
        if not all(p.get(k) for k in ('roles','tasks','city','mobility','currency','rate')):continue  # came by the link and has not filled the form: nothing to compare yet
        if slot['role'] not in p['roles'] or not set(json.loads(slot['skills']))<=set(p.get('skills') or []):continue
        if p['city']!=o['city'] and p['mobility'] not in ['travel','remote']:continue
        if p['mobility']=='remote' and slot['role'] not in ['editor','generative','cg','designer']:continue
        if o['kind'] not in p['tasks'] or p['currency']!='RUB' or float(p['rate'])>slot['budget']:continue
        if busy(c,s['id'],o['start'],o['end']):continue
        result.append(s)
    return result

def enqueue(c,oid,sid,event,deadline):
    c.execute('INSERT OR IGNORE INTO notification VALUES(?,?,?,?,?,\'queued\',NULL,?)',(uid(),oid,sid,event,'telegram',deadline))
OFFER_DAYS=14  # response window for a project offer; expired offers are re-routed by tick()
OFFER_MARGIN_HOURS=2  # an offer expires at least this long before the project starts

def _parse_dt(value):
    try:d=datetime.fromisoformat(str(value).replace('Z','+00:00'))
    except ValueError:return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)

def offer_deadline(start=None):
    """Now + OFFER_DAYS, but never later than OFFER_MARGIN_HOURS before the project start; None when no time is left."""
    now_=datetime.now(timezone.utc);limit=now_+timedelta(days=OFFER_DAYS);begin=_parse_dt(start) if start else None
    if begin:
        limit=min(limit,begin-timedelta(hours=OFFER_MARGIN_HOURS))
        if limit<=now_:return None
    return limit.isoformat()

def deadline_work(hours=4,tz='Europe/Moscow',base=None):
    d=base or datetime.now(timezone.utc);zone=ZoneInfo(tz);minutes=int(hours*60)
    while minutes:
        d+=timedelta(minutes=1);local=d.astimezone(zone)
        if local.weekday()<5 and 9<=local.hour<18:minutes-=1
    return d.isoformat()

def route(oid,path=None):
    with connect(path) as c:
        c.execute('BEGIN IMMEDIATE');o=c.execute('SELECT * FROM orders WHERE id=?',(oid,)).fetchone()
        slots=c.execute('SELECT * FROM role_slot WHERE order_id=?',(oid,)).fetchall()
        if not o or o['kind'] not in TASKS or not slots:
            c.execute("UPDATE orders SET status='human_review' WHERE id=?",(oid,));c.commit();return
        complex_order=len(slots)>1
        if complex_order:
            for s in c.execute('SELECT * FROM specialist WHERE verified=1'):
                if 'manager' in json.loads(s['profile'])['roles'] and not busy(c,s['id'],o['start'],o['end']):
                    c.execute('INSERT OR IGNORE INTO manager_acceptance VALUES(?,?,?,\'pending\')',(uid(),oid,s['id']));enqueue(c,oid,s['id'],'manager:'+oid+':'+s['id'],deadline_work())
            c.execute("UPDATE orders SET status='awaiting_manager' WHERE id=? AND status='open'",(oid,))
        for slot in slots:
            if slot['status']=='filled':continue
            pending=c.execute("SELECT 1 FROM offer WHERE slot_id=? AND status IN ('pending','responded')",(slot['id'],)).fetchone()
            if pending and not complex_order:continue
            # Fairness: whoever received the fewest offers so far goes first (ties keep id order).
            offer_counts={r[0]:r[1] for r in c.execute('SELECT specialist_id,COUNT(*) FROM offer GROUP BY specialist_id')}
            for s in sorted(candidates(c,slot),key=lambda x:offer_counts.get(x['id'],0)):
                if c.execute('SELECT 1 FROM offer WHERE slot_id=? AND specialist_id=? AND version=?',(slot['id'],s['id'],o['version'])).fetchone():continue
                deadline=offer_deadline(o['start'])
                if not deadline:break  # the project starts too soon (or already started): nobody can answer in time
                p=json.loads(s['profile']);ident=uid()
                terms={'version':o['version'],'start':o['start'],'end':o['end'],'city':o['city'],'role':slot['role'],'fee':p['rate'],'fee_unit':RATE_UNITS.get(p.get('rate_unit'),'не указано'),'currency':p['currency'],'deliverable':json.loads(o['brief']).get('result','')}
                c.execute('INSERT INTO offer VALUES(?,?,?,?,?,?,\'pending\')',(ident,slot['id'],s['id'],o['version'],json.dumps(terms),deadline));enqueue(c,oid,s['id'],'offer:'+ident,deadline)
                offer_counts[s['id']]=offer_counts.get(s['id'],0)+1
                c.execute("UPDATE orders SET status=? WHERE id=? AND status='no_candidates'",('awaiting_manager' if complex_order else 'open',oid))
                if not complex_order:break
        # F. A slot with nobody left to offer is visible to the manager as a status, not a silent wait.
        for slot in slots:
            if slot['status']=='filled':continue
            if not c.execute("SELECT 1 FROM offer WHERE slot_id=? AND status IN ('pending','responded')",(slot['id'],)).fetchone() and not c.execute('SELECT 1 FROM assignment WHERE slot_id=?',(slot['id'],)).fetchone():
                c.execute("UPDATE orders SET status='no_candidates' WHERE id=? AND status='open'",(oid,))
        c.commit()

def transact(key,fn,path=None):
    with connect(path) as c:
        c.execute('BEGIN IMMEDIATE');old=c.execute('SELECT result FROM command WHERE id=?',(key,)).fetchone()
        if old:return json.loads(old['result'])
        result=fn(c);c.execute('INSERT INTO command VALUES(?,?)',(key,json.dumps(result)));c.commit();return result

def assign(c,offer,lead_ok=False):
    s=c.execute('SELECT * FROM role_slot WHERE id=?',(offer['slot_id'],)).fetchone();o=c.execute('SELECT * FROM orders WHERE id=?',(s['order_id'],)).fetchone()
    if offer['version']!=o['version']:raise ValueError('Условия изменились: нужно новое предложение')
    if c.execute('SELECT 1 FROM assignment WHERE slot_id=?',(s['id'],)).fetchone():raise ValueError('Место уже занято')
    if busy(c,offer['specialist_id'],o['start'],o['end']):raise ValueError('Конфликт занятости')
    if not c.execute('SELECT 1 FROM specialist WHERE id=? AND verified=1',(offer['specialist_id'],)).fetchone():raise ValueError('Нужна проверка квалификации')
    if len(c.execute('SELECT id FROM role_slot WHERE order_id=?',(o['id'],)).fetchall())>1 and not lead_ok and not c.execute("SELECT 1 FROM manager_acceptance WHERE order_id=? AND status='accepted'",(o['id'],)).fetchone():raise ValueError('Руководство ещё не принято')
    c.execute('INSERT INTO assignment VALUES(?,?,?,?,?)',(uid(),s['id'],offer['specialist_id'],offer['id'],now()))
    c.execute("UPDATE offer SET status=CASE WHEN id=? THEN 'assigned' ELSE 'closed' END WHERE slot_id=? AND status IN ('pending','responded')",(offer['id'],s['id']))
    c.execute("UPDATE role_slot SET status='filled' WHERE id=?",(s['id'],))
    w=c.execute('SELECT id FROM workspace WHERE order_id=?',(o['id'],)).fetchone()
    if not w:
        wid=uid();c.execute('INSERT INTO workspace VALUES(?,?,?)',(wid,o['id'],now()))
    else:wid=w['id']
    c.execute('INSERT OR IGNORE INTO membership VALUES(?,?,?)',(wid,offer['specialist_id'],s['role']))
    remaining=c.execute("SELECT 1 FROM role_slot WHERE order_id=? AND status!='filled'",(o['id'],)).fetchone()
    c.execute('UPDATE orders SET status=? WHERE id=?',('staffing' if remaining else 'staffed',o['id']))
    enqueue(c,o['id'],offer['specialist_id'],'assigned:'+offer['id'],deadline_work())
    return {'status':'assigned'}

def direct_assign(c,slot_id,specialist_id):
    """The project manager puts a known specialist on a role without sending offers; checks (verified, not archived, role, busy) still apply."""
    slot=c.execute('SELECT * FROM role_slot WHERE id=?',(slot_id,)).fetchone()
    if not slot:raise ValueError('Роль не найдена')
    if slot['status']=='filled':raise ValueError('Место уже занято')
    sp=c.execute('SELECT * FROM specialist WHERE id=?',(specialist_id,)).fetchone()
    if not sp:raise ValueError('Сотрудник не найден')
    p=json.loads(sp['profile'])
    if p.get('archived'):raise ValueError('Сотрудник в архиве')
    if slot['role'] not in p['roles']:raise ValueError('У сотрудника нет такой роли в анкете')
    o=c.execute('SELECT * FROM orders WHERE id=?',(slot['order_id'],)).fetchone()
    terms={'version':o['version'],'start':o['start'],'end':o['end'],'city':o['city'],'role':slot['role'],'fee':p['rate'],'fee_unit':RATE_UNITS.get(p.get('rate_unit'),'не указано'),'currency':p['currency'],'deliverable':json.loads(o['brief']).get('result',''),'direct':True}
    c.execute('BEGIN IMMEDIATE')
    try:
        c.execute("UPDATE offer SET status='withdrawn' WHERE slot_id=? AND status IN ('pending','responded') AND specialist_id<>?",(slot_id,specialist_id))
        old=c.execute('SELECT id FROM offer WHERE slot_id=? AND specialist_id=? AND version=?',(slot_id,specialist_id,o['version'])).fetchone()
        if old:
            ident=old['id'];c.execute("UPDATE offer SET status='responded',terms=? WHERE id=?",(json.dumps(terms),ident))
        else:
            ident=uid();c.execute("INSERT INTO offer VALUES(?,?,?,?,?,?,'responded')",(ident,slot_id,specialist_id,o['version'],json.dumps(terms),now()))
        result=assign(c,c.execute('SELECT * FROM offer WHERE id=?',(ident,)).fetchone(),lead_ok=True)
        c.commit();return result
    except Exception:
        c.rollback();raise

def respond_in_connection(c,offer_id,sid,decision,version):
    x=c.execute('SELECT * FROM offer WHERE id=? AND specialist_id=?',(offer_id,sid)).fetchone()
    if not x or x['status']!='pending':raise ValueError('Предложение недоступно')
    if x['deadline']<=now():raise ValueError('Срок ответа истёк')
    if x['version']!=int(version):raise ValueError('Подтвердите актуальную версию')
    if decision not in ['accept','decline']:raise ValueError('Неверный ответ')
    o=c.execute('SELECT o.* FROM orders o JOIN role_slot s ON o.id=s.order_id WHERE s.id=?',(x['slot_id'],)).fetchone()
    if o['version']!=x['version']:raise ValueError('Условия изменились')
    if decision=='decline':c.execute("UPDATE offer SET status='declined' WHERE id=?",(offer_id,));return {'status':'declined','order_id':o['id']}
    # Accepting is a commitment: refuse overlapping projects already accepted but not yet selected.
    if c.execute("SELECT 1 FROM offer f JOIN role_slot s ON s.id=f.slot_id JOIN orders oo ON oo.id=s.order_id WHERE f.specialist_id=? AND f.status IN ('responded','assigned') AND f.id<>? AND oo.start<? AND oo.end>?",(sid,offer_id,o['end'],o['start'])).fetchone():
        raise ValueError('Вы уже откликнулись на другой проект в это время')
    count=c.execute('SELECT count(*) FROM role_slot WHERE order_id=?',(o['id'],)).fetchone()[0]
    if count==1 and o['auto_assign']:return assign(c,x)
    c.execute("UPDATE offer SET status='responded' WHERE id=?",(offer_id,));return {'status':'responded','order_id':o['id']}

def respond(offer_id,sid,decision,version,key,path=None):
    def run(c):return respond_in_connection(c,offer_id,sid,decision,version)
    r=transact(key,run,path)
    if r['status']=='declined':route(r['order_id'],path)
    return r

def manager_accept(ident,sid,key,path=None):
    def run(c):
        m=c.execute("SELECT * FROM manager_acceptance WHERE id=? AND specialist_id=? AND status='pending'",(ident,sid)).fetchone()
        if not m:raise ValueError('Приглашение недоступно')
        o=c.execute('SELECT * FROM orders WHERE id=?',(m['order_id'],)).fetchone()
        if busy(c,sid,o['start'],o['end']):raise ValueError('Менеджер занят')
        if c.execute("SELECT 1 FROM manager_acceptance WHERE order_id=? AND status='accepted'",(o['id'],)).fetchone():raise ValueError('Руководитель уже принят')
        c.execute("UPDATE manager_acceptance SET status=CASE WHEN id=? THEN 'accepted' ELSE 'closed' END WHERE order_id=?",(ident,o['id']))
        wid=uid();c.execute('INSERT INTO workspace VALUES(?,?,?)',(wid,o['id'],now()));c.execute('INSERT INTO membership VALUES(?,?,?)',(wid,sid,'manager'));c.execute("UPDATE orders SET status='staffing' WHERE id=?",(o['id'],));return {'status':'accepted'}
    return transact(key,run,path)

def select_offer(ident,manager,key,path=None):
    def run(c):
        x=c.execute("SELECT * FROM offer WHERE id=? AND status='responded'",(ident,)).fetchone()
        if not x:raise ValueError('Нужен подтверждённый отклик')
        o=c.execute('SELECT order_id FROM role_slot WHERE id=?',(x['slot_id'],)).fetchone()[0]
        if manager!='owner' and not c.execute("SELECT 1 FROM manager_acceptance WHERE order_id=? AND specialist_id=? AND status='accepted'",(o,manager)).fetchone():raise ValueError('Нет прав руководителя')
        return assign(c,x)
    return transact(key,run,path)

def tick(path=None):
    with connect(path) as c:
        c.execute('BEGIN IMMEDIATE')
        ids=[r[0] for r in c.execute("SELECT DISTINCT s.order_id FROM offer f JOIN role_slot s ON s.id=f.slot_id WHERE f.status='pending' AND f.deadline<=?",(now(),))]
        retry=[r[0] for r in c.execute("SELECT id FROM orders WHERE status='no_candidates'")]  # a new candidate may have appeared
        # An open order with an unfilled slot and nobody to answer it (e.g. a re-route failed after archiving) is picked up again.
        # Only orders that were already offered once: never-routed orders are started by the manager (or auto-assign), not by tick.
        orphans=[r[0] for r in c.execute("SELECT DISTINCT o.id FROM orders o JOIN role_slot s ON s.order_id=o.id WHERE o.status='open' AND s.status!='filled' "
            "AND EXISTS (SELECT 1 FROM offer f0 JOIN role_slot s0 ON s0.id=f0.slot_id WHERE s0.order_id=o.id) "
            "AND NOT EXISTS (SELECT 1 FROM offer f WHERE f.slot_id=s.id AND f.status IN ('pending','responded')) "
            "AND NOT EXISTS (SELECT 1 FROM assignment a WHERE a.slot_id=s.id)")]
        c.execute("UPDATE offer SET status='expired' WHERE status='pending' AND deadline<=?",(now(),))
        c.execute("UPDATE notification SET status='expired' WHERE status='queued' AND channel='telegram' AND deadline<=?",(now(),));c.commit()
    for oid in dict.fromkeys(ids+retry+orphans):route(oid,path)
    return {'expired_orders':len(ids),'retried_orders':len(retry),'recovered_orders':len(orphans)}

def workspace_view(oid,sid,path=None):
    with connect(path) as c:
        w=c.execute('SELECT * FROM workspace WHERE order_id=?',(oid,)).fetchone()
        if not w:raise ValueError('Пространство ещё не создано')
        if sid!='owner' and not c.execute('SELECT 1 FROM membership WHERE workspace_id=? AND specialist_id=?',(w['id'],sid)).fetchone():raise ValueError('Доступ только назначенным участникам')
        o=c.execute('SELECT * FROM orders WHERE id=?',(oid,)).fetchone()
        return {'id':w['id'],'title':o['title'],'start':o['start'],'end':o['end'],'brief':json.loads(o['brief']),'members':[dict(x) for x in c.execute('SELECT s.name,m.role FROM membership m JOIN specialist s ON s.id=m.specialist_id WHERE m.workspace_id=?',(w['id'],))],'discussion':[dict(x) for x in c.execute('SELECT body,created_at FROM message WHERE workspace_id=?',(w['id'],))]}

def seed(path=None):
    with connect(path) as c:
        if c.execute('SELECT 1 FROM orders').fetchone():return
    for i,(name,roles,skills) in enumerate([('Демо · Анна',['camera'],['interview','multicam']),('Демо · Борис',['camera'],['interview']),('Демо · Вера',['editor'],['editing','color']),('Демо · Глеб',['manager'],['coordination'])]):
        p={'name':name,'city':'Москва','roles':roles,'skills':skills,'tasks':TASKS,'mobility':'city','equipment':'camera','rate':12000,'rate_unit':'shift12','currency':'RUB','languages':['ru'],'email':f'demo{i}@example.invalid','telegram':'','phone':'','timezone':'Europe/Moscow','portfolio':'https://example.invalid/portfolio','portfolio_role':roles[0]}
        sid=register(p,path=path)
        with connect(path) as c:c.execute('UPDATE specialist SET verified=1 WHERE id=?',(sid,))
    with connect(path) as c:
        for oid,title,kind,roles,auto in [('simple','Интервью · один оператор','shoot',['camera'],1),('crew','Событие · команда','shoot',['camera','camera','editor'],0),('unknown','Нестандартная идея','unknown',['generative'],0)]:
            brief={'address':'Демо-студия, ул. Примерная, 1','task':'Записать интервью / событие','result':'Исходники + согласованный ролик','deadline':'2099-12-15','responsible':'Владелец; менеджер после принятия','materials':['Тестовый бриф, реальные файлы не загружены']}
            c.execute('INSERT INTO orders VALUES(?,?,?,?,?,?,?,?,?,1)',(oid,title,kind,'Москва','2099-12-01T07:00:00+00:00','2099-12-01T15:00:00+00:00',json.dumps(brief,ensure_ascii=False),auto,'open'))
            for j,r in enumerate(roles):c.execute('INSERT INTO role_slot VALUES(?,?,?,?,?,\'open\')',(oid+'-'+str(j),oid,r,json.dumps(['editing'] if r=='editor' else ['interview'] if r=='camera' else ['generation']),18000))
