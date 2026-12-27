"""Outbound polling only. Private messages: questionnaire, offers, shoots. Project groups: see chats.py. Token never logged."""
import math, json, os, sys, time, urllib.request, urllib.error, fcntl, secrets, sqlite3
import core
def token():
    direct=os.environ.get('TELEGRAM_BOT_TOKEN','').strip()
    if direct:return direct
    explicit=os.environ.get('RENN_PROD_ENV_FILE')
    env_path=core.Path(explicit).expanduser() if explicit else core.ROOT.parent.parent/'.env'
    try:
        for line in env_path.read_text().splitlines():
            if line.startswith('TELEGRAM_BOT_TOKEN='):
                value=line.split('=',1)[1].strip().strip('"').strip("'")
                if value:return value
    except OSError:pass
    raise RuntimeError('Telegram credentials unavailable. Set TELEGRAM_BOT_TOKEN or RENN_PROD_ENV_FILE outside the repository; never commit secrets.')

def api():
    """Another address is needed where Telegram is not reachable directly (own Bot API server or a relay)."""
    import config
    return config.get('RENN_TELEGRAM_API','https://api.telegram.org').rstrip('/')

def download(file_path,limit):
    """Bytes of a file named by getFile. The token stays inside this process."""
    if not file_path or '..' in file_path:raise RuntimeError('Telegram file unavailable')
    try:
        with urllib.request.urlopen(api()+'/file/bot'+token()+'/'+file_path,timeout=60) as r:raw=r.read(limit+1)
    except Exception:raise RuntimeError('Telegram file unavailable') from None
    if len(raw)>limit:raise RuntimeError('Telegram file too large')
    return raw

def send_file(chat_id,name,raw,caption,thread=None):
    mark=secrets.token_hex(16);part=lambda head,body:f'--{mark}\r\nContent-Disposition: form-data; {head}\r\n\r\n'.encode()+body+b'\r\n'
    body=part('name="chat_id"',str(chat_id).encode())+(part('name="message_thread_id"',str(thread).encode()) if thread else b'')+part('name="caption"',caption[:1000].encode())+part(f'name="document"; filename="{name}"\r\nContent-Type: application/octet-stream',raw)+f'--{mark}--\r\n'.encode()
    return call('sendDocument',body,'multipart/form-data; boundary='+mark)

def call(method,payload=None,kind='application/json'):
    import brand
    payload=brand.paint(payload)
    req=urllib.request.Request(api()+'/bot'+token()+'/'+method,data=payload if isinstance(payload,bytes) else json.dumps(payload or {}).encode(),headers={'Content-Type':kind})
    try:
        with urllib.request.urlopen(req,timeout=40) as r:j=json.load(r)
        if not j.get('ok'):raise RuntimeError('Telegram API rejected request')
        return j['result']
    except urllib.error.HTTPError as e:
        try:description=json.loads(e.read()).get('description','')
        except Exception:description=''
        if method=='editMessageText' and e.code==400 and 'message is not modified' in description:return True
        err=RuntimeError('Telegram transport/API failure (details suppressed)');err.code=e.code;err.no_thread=e.code==400 and 'thread not found' in description.lower();raise err from None
    except Exception:raise RuntimeError('Telegram transport/API failure (details suppressed)') from None
BUTTONS={'Предложения':'/offers','Работа для меня':'/offers','Заявки':'/requests','Отмена':'/cancel'}  # the other buttons of the menu are in home.py

def when_text(value,tz='Europe/Moscow'):
    """2027-02-05T11:00:00+00:00 -> «пт, 5 февраля, 14:00»."""
    import chats
    moment=core._parse_dt(value)
    if not moment:return str(value or 'дата не указана')
    moment=moment.astimezone(core.ZoneInfo(tz));return f"{('пн','вт','ср','чт','пт','сб','вс')[moment.weekday()]}, {moment.day} {chats.MONTHS[moment.month-1]}, {moment:%H:%M}"

def handle(message,connection=None):
    if message.get('chat',{}).get('type')!='private' or message.get('from',{}).get('is_bot') or message.get('chat',{}).get('id')!=message.get('from',{}).get('id'):return None
    ident=message['from']['id'];raw=message.get('text','').strip();text=raw
    with (core.nullcontext(connection) if connection else core.connect()) as c:
        import asks,chats,form,people,team
        import topics
        project=topics.order_of(c,message)
        if message.get('photo') or message.get('document'):
            import shoots
            shoots.schema(c);replied=(message.get('reply_to_message') or {}).get('message_id');sid=_operator(ident,c)
            if not (replied and shoots.notice_for_reply(c,ident,replied)):
                if asks.photo(c,ident,message,project or None):return None
                filming=sid and c.execute("SELECT 1 FROM shoot WHERE operator_id=? AND status IN ('brief','ready','filming')",(sid,)).fetchone()  # then a photo is the check of the frame
                if project and not filming and team.hear(c,message,project):return None
                if project and not filming and asks.show(c,ident,message,project):return 'Отправил менеджеру.'
        shoot_reply=shoot_message(message,c)
        if shoot_reply is not None:return shoot_reply
        import answers,home
        reply_to_card=chats.is_card(c,message)
        if (message.get('voice') or message.get('audio')) and not raw and not reply_to_card and form.active(c,ident,project):return answers.hear(c,message)
        if project and not raw and not reply_to_card and any(message.get(k) for k in team.MEDIA) and not (message.get('voice') and asks.open_for(c,ident,project)) and team.hear(c,message,project):return None
        if (message.get('voice') or message.get('video_note') or message.get('audio')) and not raw and (project or asks.open_for(c,ident) or answers._orders(c,ident,None)):
            if message.get('voice') and (reply_to_card or not asks.open_for(c,ident,project)) and chats.private_message(c,message,project or None):return None
            return answers.hear(c,message)
        if raw in home.COMMANDS:return home.open_screen(c,ident,home.COMMANDS[raw],message,project or None)
        if raw=='/start' or raw.lower() in ('start','старт'):home.schema(c);return home.welcome(c,ident,(message['from'].get('first_name') or '')[:60])
        if raw=='/new':return team.new(c,ident)
        if raw and not raw.startswith('/') and raw not in BUTTONS:
            said=team.typed(c,ident,raw,chats._name(message['from']))
            if said:return said
            if not reply_to_card and form.active(c,ident,project) and not (raw.endswith('?') and answers.is_question(raw)) and form.typed(c,ident,raw,message,project):return None
        if raw=='/role':
            if project:people.start(c,ident,project)
            else:form.edit(c,ident,'grid') if form.about(c,ident) else form.begin(c,ident)
            return None
        if project and raw in ('/done','/open'):return topics.set_archived(c,chats._principal(c,ident),project,raw=='/done')
        if raw=='/flow':
            import chain
            return chain.show(c,ident,project) if project else 'Откройте топик проекта и отправьте /flow там: цепочка у каждого проекта своя.'
        if project and (not raw.startswith('/') and raw not in BUTTONS):  # words in the topic of a project belong to this project, not to the questionnaire
            import chain
            if raw and (chain.typed(c,ident,message,project) or answers.typed(c,message,project)):return None
            if raw and not reply_to_card and team.room(c,project):
                if people.typed(c,ident,raw,project) or asks.typed(c,ident,message,project) or team.hear(c,message,project):return None
            if raw and not reply_to_card and answers.ask(c,message,project):return None
            if raw and (people.typed(c,ident,raw,project) or asks.typed(c,ident,message,project)) or chats.private_message(c,message,project):return None
            if raw and answers.pass_on(c,message,project):return None
            return 'Здесь можно спросить о проекте: когда, где, кто, что с техникой. Рабочие договорённости пишите в группу, там их увидят все.'
        if raw and not raw.startswith('/') and raw not in BUTTONS:
            said=home.step(c,ident,raw,message)
            if said is not None:return said if isinstance(said,dict) else {'text':said}
            who=home.kind(c,ident)
            if who=='guest':home.schema(c);return home.start_client(c,ident,raw) if home.CLIENT_WORDS.search(raw) else home.welcome(c,ident)
            if who=='client':return home._pass(c,ident,raw,chats._name(message['from']))
        if raw and not raw.startswith('/') and raw not in BUTTONS and project is None and (answers.typed(c,message) or not reply_to_card and answers.ask(c,message)):return None
        if raw and not raw.startswith('/') and raw not in BUTTONS and not reply_to_card and people.typed(c,ident,raw,project):return None
        if raw=='/answers':return asks.summary(c,ident)
        if raw=='/look':return None  # main() sends the pictures
        if raw and not raw.startswith('/') and raw not in BUTTONS and asks.typed(c,ident,message,project):return None
        if (message.get('reply_to_message') or raw not in BUTTONS) and c.execute("SELECT 1 FROM sqlite_master WHERE name='private_note'").fetchone() and chats.private_message(c,message):return None
        if not text:return 'Отправьте текстовый ответ или нажмите «Обо мне».'
        text=BUTTONS.get(raw,raw)
        code=text.partition(' ')[2].strip() if text.split(' ')[0]=='/start' else ''
        if len(code)>=20 and team.known(c,code):return team.accept(c,message['from'],code)
        if len(code)>=20:  # t.me/bot?start=CODE: the same button links a cabinet or accepts an invitation
            import telegram_link
            text=('/link ' if telegram_link.known(code,c) else '/invite ')+code
        if text.split(' ')[0]=='/invite':
            import auth,telegram_link
            try:
                telegram_link.schema(c)
                if c.execute('SELECT 1 FROM telegram_account WHERE telegram_id=?',(ident,)).fetchone():
                    return 'Приглашение не принято: этот Telegram уже привязан к аккаунту.'
                person=c.execute('SELECT id FROM specialist WHERE telegram_id=?',(ident,)).fetchone()
                if code and not person and auth.invite_role(code)=='employee':  # the link is enough to start; the questionnaire can wait
                    who=message['from'];name=' '.join(x for x in (who.get('first_name'),who.get('last_name')) if x)[:120] or 'Специалист'
                    person={'id':core.uid()}
                    c.execute('INSERT INTO specialist(id,name,profile,verified,telegram_id,created_at) VALUES(?,?,?,0,?,?)',(person['id'],name,json.dumps({'name':name,'telegram':'@'+who['username'] if who.get('username') else ''},ensure_ascii=False),ident,core.now()))
                made=auth.consume_invite(text.partition(' ')[2].strip(),ident,(message.get('from',{}).get('username') or ''),specialist_id=person['id'] if person else None)
                try:
                    c.execute('INSERT INTO telegram_account VALUES(?,?)',(made['id'],ident))
                except sqlite3.IntegrityError:
                    auth.undo_invite(made['id'],made['digest'])
                    raise
                if not people.names(c,ident):people.start(c,ident)
                # The password is shown once and never cached in the command table.
                return {'text':'Приглашение принято.\nЛогин: '+made['username']+'\nВременный пароль: '+made['password']+'\nВойдите на сайт и сразу смените пароль. Пароль показан один раз.','_secret':True}
            except (ValueError,sqlite3.IntegrityError) as e:
                return 'Приглашение не принято: '+(str(e) if str(e) in ('Invalid invite','Сначала заполните анкету') else 'попросите новый код у владельца.')
        if text.split(' ')[0]=='/remind':
            import telegram_link, reminders
            actor=telegram_link.principal(ident,c)
            try:return 'Напоминание будет приходить в '+reminders.set_time(c,actor,text.partition(' ')[2])['time']+' (по Москве). Повторные заявки и проекты без роли — в списке.'
            except PermissionError:return 'Напоминания доступны привязанному менеджеру.'
            except ValueError as e:return str(e)
        if text.split(' ')[0]=='/link':
            import telegram_link,chats
            try:
                telegram_link.consume(text.partition(' ')[2].strip(),ident,c)
                chats.after_link(c,ident)
                return {'text':'Telegram привязан к вашему кабинету. Если я уже в вашей группе, выберите там проект. Кнопка «Предложения» покажет отклики.'}
            except (ValueError, sqlite3.IntegrityError):
                # Never echo the bearer code or database exception to the chat.
                return {'text':'Привязка не выполнена. Получите новый код в своём кабинете; проверьте существующую привязку.'}
        if text.split(' ')[0] in ['/form','/cancel']:
            c.execute('DELETE FROM bot_state WHERE telegram_id=?',(ident,))
            if text=='/cancel':return 'Черновик удалён. Сохранённый профиль остаётся в базе; удаление через владельца. Кнопка «Обо мне» начнёт заново.'
            form.begin(c,ident);return None
        if text=='/requests':
            import auth,telegram_link
            actor=telegram_link.principal(ident,c)
            if not actor or actor['role'] not in ('owner','manager') or not auth.allowed(actor,'tasks:read'):
                return 'Заявки доступны привязанному владельцу или менеджеру. Привяжите Telegram в своём кабинете.'
            c.execute("CREATE TABLE IF NOT EXISTS intake_lifecycle(intake_id TEXT PRIMARY KEY REFERENCES intake(id),status TEXT NOT NULL,updated_at TEXT NOT NULL)")
            rows=c.execute("SELECT i.id,i.payload,COALESCE(l.status,'new') AS status FROM intake i LEFT JOIN intake_lifecycle l ON l.intake_id=i.id WHERE i.kind='client' ORDER BY i.created_at DESC,i.id DESC LIMIT 10").fetchall()
            if not rows:return 'Клиентских заявок пока нет.'
            labels={'new':'Новая','working':'В работе','archive':'В архиве'}
            rows=[r for r in rows if r['status']!='archive'] or rows
            lines=['Заявки клиентов:'];keyboard=[]
            for row in rows:
                try:p=json.loads(row['payload'])
                except (ValueError,TypeError):p={}
                lines.append(f"{len(lines)}. {labels.get(row['status'],'Неизвестно')}\n"+home.intake_text(p if isinstance(p,dict) else {}))
                if auth.allowed(actor,'tasks:approve') and row['status'] in ('new','working'):
                    action=f"intake:{row['id']}:{row['status']}"
                    if len(action.encode())<=64:
                        keyboard.append([{'text':f"{len(lines)-1} · "+('Взять в работу' if row['status']=='new' else 'Закрыть'),'callback_data':action}])
            result='\n\n'.join(lines)
            return {'text':result,'reply_markup':{'inline_keyboard':keyboard}} if keyboard else result
        if text=='/offers':
            rows=c.execute("SELECT f.*,o.title,o.city,o.start FROM offer f JOIN specialist p ON p.id=f.specialist_id JOIN role_slot r ON r.id=f.slot_id JOIN orders o ON o.id=r.order_id WHERE p.telegram_id=? AND f.status='pending' AND f.deadline>? ORDER BY f.deadline LIMIT 5",(ident,core.now())).fetchall()
            if not rows:return 'Нет новых предложений.'
            lines=[];keyboard=[]
            for i,r in enumerate(rows,1):
                terms=json.loads(r['terms'])
                label=lambda value:str(value or 'Не указано')[:90]
                lines.append(f"{i}. {label(r['title'])}\n{label(r['city'])} · {when_text(terms.get('start',r['start']))}\n{label(terms.get('deliverable'))}\nОплата: {label(terms.get('fee'))} {label(terms.get('currency'))} · {label(terms.get('fee_unit'))}")
                keyboard.append([{'text':f'{i} · Взять','callback_data':f"offer:{r['id']}:{r['version']}:a"},{'text':f'{i} · Отказаться','callback_data':f"offer:{r['id']}:{r['version']}:d"}])
            return {'text':'Предложения (принятие — отклик, назначение подтверждает менеджер):\n'+'\n'.join(lines),'reply_markup':{'inline_keyboard':keyboard}}
        if text=='/blocks':
            person=c.execute('SELECT id FROM specialist WHERE telegram_id=?',(ident,)).fetchone()
            if not person:return 'Сначала заполните анкету: кнопка «Обо мне».'
            rows=c.execute('SELECT id,start,end,timezone FROM availability WHERE specialist_id=? AND active=1',(person[0],)).fetchall()
            return ('\n'.join(' | '.join(str(v) for v in r) for r in rows) or 'Нет блокировок. Это не подтверждение доступности.')+'\nДобавить: /busy 2026-12-01T10:00|2026-12-01T12:00|Europe/Moscow; отмена: /unblock ID. Для изменения отмените и добавьте новый.'
        if text.startswith('/busy ') or text.startswith('/unblock '):
            person=c.execute('SELECT id FROM specialist WHERE telegram_id=?',(ident,)).fetchone()
            if not person:return 'Сначала заполните анкету: кнопка «Обо мне».'
            try:
                if text.startswith('/busy '):
                    a,b,tz=text[6:].split('|');a,b=core.normalize_interval(a.strip(),b.strip(),tz.strip())
                    if core.busy(c,person[0],a,b):return 'Интервал пересекает занятость или подтверждённое назначение.'
                    bid=core.uid();c.execute('INSERT INTO availability(id,specialist_id,start,end,timezone,active) VALUES(?,?,?,?,?,1)',(bid,person[0],a,b,tz.strip()));return 'Занятость сохранена: '+bid
                bid=text[9:].strip();r=c.execute('UPDATE availability SET active=0 WHERE id=? AND specialist_id=?',(bid,person[0]));return 'Блокировка отменена.' if r.rowcount else 'Блокировка не найдена.'
            except Exception:return 'Формат: /busy 2026-12-01T10:00|2026-12-01T12:00|Europe/Moscow или /unblock ID'
        if text=='/profile':
            s=c.execute('SELECT name,verified FROM specialist WHERE telegram_id=?',(ident,)).fetchone()
            return (s['name']+' · '+('квалификация проверена владельцем' if s['verified'] else 'ожидает проверки квалификации')+'; контакты не подтверждены') if s else 'Анкеты ещё нет. Нажмите «Анкета».'
        return 'Спросите о проекте обычными словами: когда, где, кто, что с техникой. Анкета: «Ещё», «Обо мне».'

def _operator(ident,c):
    row=c.execute('SELECT id FROM specialist WHERE telegram_id=?',(ident,)).fetchone()
    return row['id'] if row else None

def _manages_shoot(ident,shoot_id,c):
    import telegram_link,shoots
    actor=telegram_link.principal(ident,c)
    try:return actor if actor and shoots.level(c,actor,shoot_id) in ('owner','manager') else None
    except ValueError:return None

def shoot_list(ident,c):
    import shoots
    shoots.schema(c);sid=_operator(ident,c)
    rows=c.execute("SELECT s.*,o.title FROM shoot s JOIN orders o ON o.id=s.order_id WHERE s.operator_id=? AND s.status!='delivered' ORDER BY s.date_text",(sid,)).fetchall() if sid else []
    if not rows:return 'Назначенных съёмок нет. ТЗ придёт сюда, как только менеджер его опубликует.'
    lines=['Ваши съёмки:']
    for r in rows:
        b=c.execute('SELECT version FROM shoot_brief WHERE shoot_id=? ORDER BY version DESC LIMIT 1',(r['id'],)).fetchone()
        lines.append(f"• {r['city']}, {r['date_text']} · {r['title']}\n  ТЗ: {'версия '+str(b['version']) if b else 'ещё нет'}"+(f"\n  Папка: {r['drive_url']}" if r['drive_url'] else ''))
    lines.append('\nПеред REC пришлите сюда фото кадра и площадки сбоку. Полное ТЗ и регламент — в кабинете, раздел «Съёмки».')
    return '\n'.join(lines)

def shoot_message(message,c):
    """Telegram side of shoots: a reply to one of our notices becomes a shoot message; a photo from an operator becomes the setup check."""
    import shoots
    ident=message['from']['id'];shoots.schema(c)
    replied=message.get('reply_to_message') or {}
    shoot_id=shoots.notice_for_reply(c,ident,replied.get('message_id')) if replied else None
    photo=message.get('photo')
    if not photo and not shoot_id:return None
    sid=_operator(ident,c)
    if photo:
        if not sid:return 'Фото принимаются только от оператора, назначенного на съёмку.'
        if not shoot_id:
            rows=c.execute("SELECT id FROM shoot WHERE operator_id=? AND status IN ('brief','ready','filming')",(sid,)).fetchall()
            if len(rows)!=1:return 'Не понял, к какой съёмке фото. Ответьте фото (reply) на сообщение с ТЗ или загрузите его в кабинете.'
            shoot_id=rows[0]['id']
        file_id=str(max(photo,key=lambda p:p.get('file_size',0) or p.get('width',0)).get('file_id',''))[:200]
        if not file_id:return 'Фото не получено, попробуйте ещё раз.'
        recent=c.execute("SELECT id,photos FROM setup_check WHERE shoot_id=? AND specialist_id=? AND status='pending' AND created_at>? ORDER BY created_at DESC LIMIT 1",(shoot_id,sid,(core.datetime.now(core.timezone.utc)-core.timedelta(minutes=10)).isoformat())).fetchone()
        try:
            if recent and shoots.add_setup_photo(c,recent['id'],file_id):
                s=c.execute('SELECT * FROM shoot WHERE id=?',(shoot_id,)).fetchone()
                shoots.queue_managers(c,s,'setup_photo',recent['id']+':'+str(len(json.loads(recent['photos']))),{'file':file_id})
                return 'Фото добавлено к проверке. Ждите «Принято» от менеджера.'
            shoots.submit_setup_as(c,sid,shoot_id,telegram_files=[file_id],note=(message.get('caption') or '')[:1000])
        except (ValueError,PermissionError) as e:return str(e)
        return 'Фото кадра отправлено менеджеру. Не начинайте запись, пока не придёт «Принято».'
    body=(message.get('text') or message.get('caption') or '').strip()
    if not body:return 'Ответ пустой.'
    s=c.execute('SELECT * FROM shoot WHERE id=?',(shoot_id,)).fetchone()
    try:
        if sid and s['operator_id']==sid:
            name=c.execute('SELECT name FROM specialist WHERE id=?',(sid,)).fetchone()['name']
            shoots.post_message(c,{'id':'tg','role':'employee','specialist_id':sid,'username':name},shoot_id,body,name)
            return 'Вопрос передан менеджеру.'
        actor=_manages_shoot(ident,shoot_id,c)
        if not actor:return 'Нет доступа к этой съёмке.'
        shoots.post_message(c,actor,shoot_id,body,actor.get('username',''))
        return 'Ответ отправлен оператору.'
    except (ValueError,PermissionError) as e:return str(e)

def shoot_callback(data,ident,c):
    import shoots
    shoots.schema(c);parts=data.split(':')
    try:
        if parts[0]=='sb' and len(parts)==2:
            b=c.execute('SELECT shoot_id FROM shoot_brief WHERE id=?',(parts[1],)).fetchone();sid=_operator(ident,c)
            if not b or not sid:return 'ТЗ недоступно.'
            r=shoots.ack_brief_as(c,sid,b['shoot_id'],parts[1])
            return f"Спасибо, ТЗ версии {r['version']} отмечено как прочитанное."
        if parts[0]=='sc' and len(parts)==3 and parts[2] in ('ok','fix'):
            ch=c.execute('SELECT shoot_id FROM setup_check WHERE id=?',(parts[1],)).fetchone()
            actor=_manages_shoot(ident,ch['shoot_id'],c) if ch else None
            if not actor:return 'Нет права принимать кадр по этой съёмке.'
            shoots.decide_setup_as(c,actor['id'],parts[1],parts[2])
            return 'Кадр принят, оператор получит «можно писать».' if parts[2]=='ok' else 'Оператор получит «поправить». Подробный комментарий можно оставить в кабинете или ответом на фото.'
    except (ValueError,PermissionError) as e:return str(e)
    return 'Кнопка недоступна.'

def callback(query,c):
    sender=query.get('from',{});msg=query.get('message',{});ident=sender.get('id')
    if not ident or sender.get('is_bot') or msg.get('chat',{}).get('type')!='private' or msg['chat'].get('id')!=ident:return 'Кнопка недоступна.'
    if query.get('data','').startswith(('sb:','sc:')):return shoot_callback(query['data'],ident,c)
    if query.get('data','').startswith('intake:'):
        import auth,telegram_link,intake_delivery
        actor=telegram_link.principal(ident,c)
        if not actor or actor['role'] not in ('owner','manager') or not auth.allowed(actor,'tasks:approve'):
            return 'Нет права управлять заявками.'
        parts=query['data'].split(':')
        if len(parts)!=3 or parts[2] not in ('new','working'):
            return 'Кнопка заявки недоступна.'
        # Read and write under process_update's transaction. Never trust button status.
        intake_delivery.list_intakes(c)
        row=c.execute("SELECT COALESCE(l.status,'new') AS status FROM intake i LEFT JOIN intake_lifecycle l ON l.intake_id=i.id WHERE i.id=? AND i.kind='client'",(parts[1],)).fetchone()
        if not row or row['status']!=parts[2]:
            return 'Статус уже изменился. Обновите список кнопкой «Заявки».'
        target={'new':'working','working':'archive'}[parts[2]]
        intake_delivery.set_status(c,parts[1],target)
        if target=='working':
            import home
            home.taken(c,parts[1],ident)
        return 'Заявка '+('в работе.' if target=='working' else 'в архиве.')
    if query.get('data','').startswith('offer:'):
        parts=query['data'].split(':')
        person=c.execute('SELECT id FROM specialist WHERE telegram_id=?',(ident,)).fetchone()
        if len(parts)!=4 or not person or parts[3] not in ['a','d']:return 'Предложение недоступно.'
        try:
            result=core.respond_in_connection(c,parts[1],person[0],'accept' if parts[3]=='a' else 'decline',int(parts[2]))
        except (ValueError,TypeError) as e:
            if 'уже откликнулись' in str(e):return str(e)
            return 'Предложение недоступно или условия изменились. Обновите список кнопкой «Предложения».'
        return 'Отклик принят.' if result['status']!='declined' else 'Предложение отклонено.'
    return 'Эта кнопка из старой анкеты. Новая: «Ещё», «Обо мне».'
def group_update(update):
    """True for anything that happened in a group, including buttons under our cards there."""
    query=update.get('callback_query')
    source=(query or {}).get('message') if query else update.get('message') or update.get('edited_message') or update.get('my_chat_member')
    return ((source or {}).get('chat') or {}).get('type') in ('group','supergroup')

def process_group_update(update):
    """Stored once per update id. Replies go through the outbox in worker.py; only the button answer returns here."""
    import chats
    with core.connect() as c:
        chats.schema(c)
        import gear
        gear.schema(c)
        c.execute('BEGIN IMMEDIATE');event='tg-update:'+str(update['update_id'])
        cached=c.execute('SELECT result FROM command WHERE id=?',(event,)).fetchone()
        if cached:return json.loads(cached[0])
        reply=chats.handle_update(c,update)
        c.execute('INSERT INTO command VALUES(?,?)',(event,json.dumps(reply,ensure_ascii=False)));c.commit()
        return reply

def process_update(update):
    with core.connect() as c:
        import chats
        chats.schema(c)
    if group_update(update):return process_group_update(update)
    if not update.get('message') and not update.get('callback_query'):return None  # edits and membership changes in private chats
    with core.connect() as c:
        c.execute('BEGIN IMMEDIATE');event='tg-update:'+str(update['update_id'])
        cached=c.execute('SELECT result FROM command WHERE id=?',(event,)).fetchone()
        if cached:
            again=json.loads(cached[0])
            if isinstance(again,dict) and again.get('text')=='[скрыто]':
                return 'Приглашение уже принято. Пароль показан один раз: попросите сброс временного пароля у владельца.'
            return again
        query=update.get('callback_query');msg=update.get('message',{});ident=(query or msg).get('from',{}).get('id')
        if query and str(query.get('data','')).startswith(('ag:','gl:')):
            import chats
            reply={'answer':chats._callback(c,query)}
        elif query and str(query.get('data','')).startswith('aq:'):
            import asks
            reply={'answer':asks.press(c,query)}
        elif query and str(query.get('data','')).startswith('tq:'):
            import answers
            reply={'answer':answers.press(c,query)}
        elif query and str(query.get('data','')).startswith('pf:'):
            import facts
            reply={'answer':facts.press(c,query)}
        elif query and str(query.get('data','')).startswith('hm:'):
            import home
            reply={'answer':home.press(c,query)}
        elif query and str(query.get('data','')).startswith('lk:'):
            import brand
            reply={'answer':brand.press(c,query)}
        elif query and str(query.get('data','')).startswith('fl:'):
            import chain
            reply={'answer':chain.press(c,query)}
        elif query and str(query.get('data','')).startswith('tm:'):
            import team
            reply={'answer':team.press(c,query)}
        elif query and str(query.get('data','')).startswith('fm:'):
            import form
            reply={'answer':form.press(c,query)}
        elif query and str(query.get('data','')).startswith('pr:'):
            import people
            reply={'answer':people.press(c,query)}
        else:reply=callback(query,c) if query else handle(msg,c)
        c.execute('INSERT INTO command VALUES(?,?)',(event,json.dumps({'text':'[скрыто]'} if isinstance(reply,dict) and reply.get('_secret') else reply,ensure_ascii=False)));c.commit()
        if query and query.get('data','').startswith('offer:') and reply=='Предложение отклонено.':
            offer_id=query['data'].split(':')[1]
            order=c.execute('SELECT r.order_id FROM offer f JOIN role_slot r ON r.id=f.slot_id WHERE f.id=?',(offer_id,)).fetchone()
            if order:core.route(order[0])
        return reply

def answer_button(query,reply=None):
    text=(reply or {}).get('answer') if isinstance(reply,dict) else None
    try:call('answerCallbackQuery',{'callback_query_id':query['id'],**({'text':text[:190],'show_alert':len(text)>40} if text else {})})
    except RuntimeError:pass  # an old press cannot be answered; it must not stop the queue

def saved_offset(update):
    offset=update['update_id']+1
    with core.connect() as c:c.execute("INSERT INTO bot_meta VALUES('offset',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(str(offset),))
    return offset

def private_update(u):
    """One update of a private chat. Whatever is wrong with it, the next people in the queue must not wait for it."""
    query=u.get('callback_query');msg=query.get('message',{}) if query else u.get('message',{})
    ident=(query or u.get('message',{})).get('from',{}).get('id')
    try:reply=process_update(u)
    except sqlite3.OperationalError:raise  # the database is busy: try this update again
    except Exception as e:
        print('Private update skipped: '+type(e).__name__,flush=True);reply='Не получилось это сделать, ошибка на моей стороне. Остальное работает.'
        if query:reply={'answer':reply}
    quiet=isinstance(reply,dict) and 'answer' in reply
    if query:answer_button(query,reply if quiet else None)
    if quiet:return
    import brand
    if not query and msg.get('chat',{}).get('type')=='private':brand.greet(msg)
    if not reply or msg.get('chat',{}).get('type')!='private' or msg['chat'].get('id')!=ident:return
    import home,topics
    payload={'chat_id':ident,**(reply if isinstance(reply,dict) else {'text':reply})}
    with core.connect() as c:here=topics.thread(c,ident,topics.FORM) if msg.get('text') in ('Анкета','Профиль','/profile') else None
    here=here or (msg.get('message_thread_id') if msg.get('is_topic_message') else None)
    if here:payload['message_thread_id']=here
    with core.connect() as c:payload.setdefault('reply_markup',home.menu(c,ident))
    if payload.pop('_secret',None):payload['protect_content']=True
    try:call('sendMessage',payload)
    except RuntimeError as e:
        if getattr(e,'code',None) not in (400,403):raise  # no network: try again; refused by Telegram for good (the person has stopped the bot): go on
        print('Private reply refused: '+str(e.code),flush=True)

def main():
    core.init();core.DB.parent.mkdir(parents=True,exist_ok=True);lock=open(core.DB.parent/'bot.lock','w')
    try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:print('STOP: another local poller holds lock');return 2
    info=call('getWebhookInfo')
    if info.get('url'):print('STOP: webhook configured; no changes made');return 2
    me=call('getMe');print('Polling ready for @'+me['username']+'; private chats and project groups',flush=True)
    with core.connect() as c:
        for key,value in (('username',me['username']),('reads_groups',str(int(bool(me.get('can_read_all_group_messages')))))):
            c.execute('INSERT INTO bot_meta VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(key,value))
        r=c.execute("SELECT value FROM bot_meta WHERE key='offset'").fetchone();offset=int(r[0]) if r else 0
    while True:
        try:
            updates=call('getUpdates',{'offset':offset,'timeout':20,'allowed_updates':['message','edited_message','callback_query','my_chat_member']})
            for u in updates:
                # Store update and state atomically. Transport retries may repeat the cached reply, never advance the form twice.
                if group_update(u):
                    try:reply=process_update(u)
                    except sqlite3.OperationalError:raise  # the database is busy: try this update again
                    except Exception as e:print('Group update skipped: '+type(e).__name__,flush=True);reply=None
                    if u.get('callback_query'):answer_button(u['callback_query'],reply)
                    offset=saved_offset(u);continue
                private_update(u);offset=saved_offset(u)
        except KeyboardInterrupt:break
        except Exception:print('Polling transport failure; retrying without sensitive details',flush=True);time.sleep(5)
if __name__=='__main__':sys.exit(main())
