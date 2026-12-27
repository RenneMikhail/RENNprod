"""Made-up people play whole shoots with the real code of the bot: manager, client, camera, gaffer, rental, editor.
Telegram is replaced inside this process, so nothing leaves the computer and no living person gets a message. The database is a temporary folder.
The language model is the real one from the settings (RENN_LLM_BASE_URL, RENN_LLM_MODEL); with --stub it is replaced by ready answers to check the script itself.
  python3 sim/roleplay.py --out «папка» [--stub] [--scenes new] [--freezegun «папка с freezegun»]
  ROLEPLAY_ANSWERS=answers.json with --stub replays the answers of an earlier real run in the same order.
Result: log.json (everything each person saw and pressed), transcript.md, model.json (what the model was asked and what it said)."""
import argparse, json, os, pathlib, re, sys, tempfile

HERE = pathlib.Path(__file__).resolve().parent.parent
ap = argparse.ArgumentParser();ap.add_argument('--out', required=True);ap.add_argument('--stub', action='store_true');ap.add_argument('--freezegun');ap.add_argument('--scenes', default='scenes', choices=['scenes', 'new', 'last', 'fresh', 'talks', *(f'wild{i}' for i in range(1, 11))])
args = ap.parse_args()
if args.freezegun:sys.path.insert(0, args.freezegun)
sys.path.insert(0, str(HERE))
TMP = tempfile.mkdtemp(prefix='renn-roleplay-')
for key in ('TELEGRAM_BOT_TOKEN', 'RENN_MANAGER_CHAT_ID', 'RENN_GOOGLE_KEY_FILE', 'RENN_GOOGLE_CALENDAR_ID', 'RENN_STT_URL'):os.environ.pop(key, None)
os.environ.update(RENN_DATA_DIR=TMP, RENN_PROD_ENV_FILE=os.path.join(TMP, 'none'), RENN_STT_URL='http://127.0.0.1:9/none')
from freezegun import freeze_time
from freezegun.api import real_perf_counter
import core, auth, ai, agreements, asks, bot, brand, chats, flow, intake_delivery, knowledge, owner_admin, people, projects, shoots, shoot_delivery, staff_delivery, telegram_link, topics, worker  # noqa: E402
assert str(core.DB).startswith(TMP), 'only a temporary database'

LOG, MODEL, NOTES = [], [], []
CHECKS = []


class Telegram:
    """What the bot thinks is Telegram. Every message is kept for the person who would have seen it."""
    def __init__(self):self.n = 100;self.updates = [];self.u = 0;self.messages = {};self.topics = {};self.profiles = {};self.files = {};self.voices = {}
    def next(self):self.n += 1;return self.n
    def call(self, method, payload=None, kind='application/json'):
        if method == 'getWebhookInfo':return {}
        if method == 'getMe':return {'id': 1, 'username': 'sim_bot', 'can_read_all_group_messages': True, 'has_topics_enabled': True}
        if method == 'getUpdates':
            if not self.updates:raise KeyboardInterrupt
            out, self.updates = self.updates, [];return out
        if method == 'getForumTopicIconStickers':return []
        if method == 'getChat':return self.profiles.get(payload['chat_id'], {})
        if method == 'getFile':return {'file_path': payload['file_id']}
        if isinstance(payload, bytes):  # a file
            text = payload.decode('utf-8', 'replace');part = lambda n:(m := re.search(rf'name="{n}"\r\n\r\n(.*?)\r\n--', text, re.S)) and m[1]
            chat, thread = int(part('chat_id')), part('message_thread_id');name = (re.search(r'filename="([^"]+)"', text) or [0, ''])[1]
            return self.show(chat, int(thread) if thread else None, method, f"[файл {name}] {part('caption') or ''}", None)
        chat = payload.get('chat_id')
        if method == 'createForumTopic':
            t = self.next();self.topics[chat, t] = payload['name'];LOG.append({'at': now(), 'chat': chat, 'who': 'бот', 'method': 'topic', 'topic': payload['name'], 'text': ''});return {'message_thread_id': t}
        if method == 'editForumTopic':self.topics[chat, payload['message_thread_id']] = payload['name'];return True
        if method == 'answerCallbackQuery':
            LOG.append({'at': now(), 'chat': self.pressed, 'who': 'бот', 'method': 'alert' if payload.get('show_alert') else 'toast', 'text': payload.get('text', '')});return True
        if method == 'setMessageReaction':
            LOG.append({'at': now(), 'chat': chat, 'who': 'бот', 'method': 'reaction', 'text': payload['reaction'][0]['emoji']});return True
        if method == 'editMessageText':
            m = self.messages.get((chat, payload['message_id']))
            if m:m['keys'] = payload.get('reply_markup')
            return self.show(chat, m and m['thread'], method, payload['text'], payload.get('reply_markup'), payload['message_id'])
        whisper = (payload.get('ephemeral_message_parameters') or {}).get('receiver_user_id')
        return self.show(chat, payload.get('message_thread_id'), 'whisper' if whisper else method, payload.get('text') or payload.get('caption') or '', payload.get('reply_markup'), to=whisper)
    def show(self, chat, thread, method, text, keys, ident=None, to=None):
        ident = ident or self.next();self.messages[chat, ident] = {'id': ident, 'thread': thread, 'text': text, 'keys': keys, 'chat': chat}
        inline = [[b['text'] for b in row] for row in (keys or {}).get('inline_keyboard', [])]
        LOG.append({'at': now(), 'chat': chat, 'who': 'бот', 'method': method, 'topic': self.topics.get((chat, thread)), 'text': text, 'buttons': inline, 'menu': 'keyboard' in (keys or {}), **({'only_for': to} if to else {})})
        return {'message_id': ident}
    def download(self, path, limit):return self.files[path]


TG = Telegram();TG.pressed = 0
CLOCK = None
def now():
    import datetime
    from zoneinfo import ZoneInfo
    return datetime.datetime.now(ZoneInfo('Europe/Moscow')).strftime('%d.%m %H:%M')

def go(day, time='12:00'):
    """Move to a moment of January 2027, Moscow time, and let the bot do everything it has to do by then."""
    h, m = map(int, time.split(':'));CLOCK.move_to(f'2027-01-{day:02d} {h - 3:02d}:{m:02d}:00');work()

def main_loop():
    """The real bot.main(): it stops when our Telegram has nothing new."""
    import contextlib, io
    with contextlib.redirect_stdout(io.StringIO()) as out:bot.main()
    if 'failure' in out.getvalue() or 'skipped' in out.getvalue():NOTES.append(f'{now()} бот сообщил об ошибке: ' + out.getvalue().strip()[-300:])

def work(quiet=90):
    main_loop();CLOCK.tick(quiet)
    for _ in range(12):
        before = len(LOG), len(MODEL);busy, off = worker.step();off = [x for x in off if x != 'stt:Unavailable']
        for part in (staff_delivery, shoot_delivery):part.flush()
        if off:NOTES.append(f'{now()} worker: {off}')
        if not busy and before == (len(LOG), len(MODEL)):break
        CLOCK.tick(3)
    with core.connect() as c:
        for r in c.execute("SELECT kind,payload FROM chat_outbox WHERE sent=-1 AND kind!='edit' AND kind!='card'"):NOTES.append(f"{now()} не дошло: {r['kind']} {r['payload'][:200]}")


class Person:
    all = {}
    def __init__(self, tg, name, role, bio='', tag='', answers=()):
        self.tg, self.name, self.role, self.tag, self.answers = tg, name, role, tag, answers;Person.all[tg] = self;TG.profiles[tg] = {'first_name': name, 'bio': bio}
    def user(self):return {'id': self.tg, 'first_name': self.name, 'username': f'sim{self.tg}'}
    def send(self, chat, where, body, thread=None, reply=None, show=None):
        ident = TG.next();import time
        m = {'message_id': ident, 'date': int(time.time()), 'chat': chat, 'from': self.user(), **body}
        if thread:m.update(message_thread_id=thread, is_topic_message=True)
        if reply:m['reply_to_message'] = {'message_id': reply}
        if self.tag and chat['id'] < 0:m['sender_tag'] = self.tag
        TG.u += 1;TG.updates.append({'update_id': TG.u, 'message': m});LOG.append({'at': now(), 'chat': chat['id'], 'who': self.name, 'method': 'says', 'topic': where, 'text': show or body.get('text') or ''});main_loop();return ident
    # private chat
    def topic(self, name):return next((t for (chat, t), n in TG.topics.items() if chat == self.tg and n.endswith(name)), None)
    def bot(self, text, topic=None, reply=None, wait=True, **more):
        thread = self.topic(topic) if topic else None
        self.send({'id': self.tg, 'type': 'private'}, topic, {'text': text, **more}, thread, reply)
        if wait:work(5)
    def photo(self, caption='', topic=None):self.send({'id': self.tg, 'type': 'private'}, topic, {'photo': [{'file_id': 'p1', 'width': 1280, 'file_size': 9}], 'caption': caption}, self.topic(topic) if topic else None, show='[фото] ' + caption);work(5)
    def last(self, containing=''):
        found = [m for (chat, _), m in TG.messages.items() if chat == self.tg and containing in m['text']]
        return max(found, key=lambda m:m['id']) if found else None
    def press(self, label, containing='', user_chat=None):
        for m in sorted((m for (chat, _), m in TG.messages.items() if chat == (user_chat or self.tg) and containing in m['text']), key=lambda m:-m['id']):
            for row in (m['keys'] or {}).get('inline_keyboard', []):
                for b in row:
                    if label.lower() in b['text'].lower() and b.get('callback_data'):
                        TG.u += 1;TG.pressed = self.tg;LOG.append({'at': now(), 'chat': self.tg, 'who': self.name, 'method': 'press', 'text': b['text']})
                        TG.updates.append({'update_id': TG.u, 'callback_query': {'id': str(TG.u), 'from': self.user(), 'data': b['callback_data'], 'message': {'message_id': m['id'], 'chat': {'id': m['chat'], 'type': 'private' if m['chat'] > 0 else 'supergroup', 'title': 'Группа'}, 'text': m['text']}}});main_loop();work(5);return True
        NOTES.append(f'{now()} {self.name}: нет кнопки «{label}» ({containing})');return False
    # group
    def say(self, group, text, topic=None, reply=None, **more):return self.send(group.chat(), topic, {'text': text, **more} if text else more, group.topics.get(topic), reply, show=text or '[' + ', '.join(more) + ']')
    def voice(self, group, text, topic=None):
        """Perfect hearing: the words are put where speech recognition would put them, so only the understanding is tested here."""
        f = f'v{TG.next()}';TG.files[f] = b'voice';TG.voices[f] = text;return self.send(group.chat(), topic, {'voice': {'file_id': f, 'duration': len(text) // 14, 'file_size': 10}}, group.topics.get(topic), show='🎤 ' + text)
    def file(self, group, name, raw, caption='', topic=None):TG.files[name] = raw;return self.send(group.chat(), topic, {'document': {'file_id': name, 'file_name': name, 'file_size': len(raw)}, 'caption': caption}, group.topics.get(topic), show=f'[файл {name}] {caption}')
    # questions of the bot
    def open(self):
        with core.connect() as c:return c.execute("SELECT a.*,o.title FROM shoot_ask a JOIN orders o ON o.id=a.order_id WHERE tg_id=? AND a.status='asked'", (self.tg,)).fetchone() if asks._ready(c) else None
    def answer_all(self, limit=8):
        """Answer the way this person would. A question without a prepared answer gets «не знаю» and a note."""
        for _ in range(limit):
            q = self.open()
            if not q:return
            text = next((a for key, a in self.answers if key in q['question'] + ' ' + q['text']), None)
            if text is None:NOTES.append(f"{now()} {self.name}: нет ответа на {q['question']} {q['text']}");self.press('Не ко мне', q['text'][:40])
            else:self.bot(text, q['title'])


class Group:
    def __init__(self, ident, title, *topics):self.id, self.title = ident, title;self.topics = {t: 7000 + i for i, t in enumerate(topics)}
    def chat(self):return {'id': self.id, 'type': 'supergroup', 'title': self.title}
    def add_bot(self, who):
        TG.u += 1;TG.updates.append({'update_id': TG.u, 'my_chat_member': {'chat': self.chat(), 'from': who.user(), 'old_chat_member': {'status': 'left'}, 'new_chat_member': {'status': 'administrator'}}});LOG.append({'at': now(), 'chat': self.id, 'who': who.name, 'method': 'says', 'text': f'[добавил(а) бота в группу «{self.title}»]'});main_loop();work(5)


def check(name, ok, got=''):CHECKS.append({'at': now(), 'check': name, 'ok': bool(ok), 'got': str(got)[:600]})
def rows(sql, *a):
    with core.connect() as c:return [dict(r) for r in c.execute(sql, a)]
def events(title=None):return rows("SELECT e.*,o.title AS project FROM calendar_event e JOIN orders o ON o.id=e.order_id WHERE e.status!='cancelled' ORDER BY day,start_time")
def brief(es):return [(e['project'], e['kind'], e['title'], e['day'], e['start_time'], e['end_time'], e['place'], e['status']) for e in es]


real_ask = ai.ask_json
def ask_json(system, user, schema, max_tokens=900):
    began = real_perf_counter();error = answer = None
    try:
        if args.stub:
            import roleplay_stub
            answer = roleplay_stub.answer(system, user)
        else:answer = real_ask(system, user, schema, max_tokens)
        return answer
    except Exception as e:error = f'{type(e).__name__}: {e}';raise
    finally:MODEL.append({'at': now(), 'system': system.split('\n')[0][:90], 'user': user, 'answer': answer, 'error': error, 'seconds': round(real_perf_counter() - began, 2)})


def save():
    out = pathlib.Path(args.out);out.mkdir(parents=True, exist_ok=True)
    (out / 'log.json').write_text(json.dumps({'log': LOG, 'notes': NOTES, 'checks': CHECKS, 'people': {p.tg: [p.name, p.role] for p in Person.all.values()}}, ensure_ascii=False, indent=1))
    (out / 'model.json').write_text(json.dumps(MODEL, ensure_ascii=False, indent=1));names = {p.tg: f'{p.name} ({p.role}), личный чат' for p in Person.all.values()};text = [];last = None
    for e in LOG:
        if e['method'] == 'scene':text.append(f"\n\n# {e['text']}");last = None;continue
        where = names.get(e['chat'], f"Группа {e['chat']}")
        if where != last:text.append(f'\n**{where}**');last = where
        text.append(f"- {e['at']} {e['who']}" + (f" [{e['topic']}]" if e.get('topic') else '') + ('' if e['method'] in ('sendMessage', 'says') else f" <{e['method']}>") + ': ' + e['text'].replace('\n', ' ⏎ ') + (' ' + ' '.join(f'[{b}]' for row in e['buttons'] for b in row) if e.get('buttons') else ''))
    text += ['\n\n# Заметки', *('- ' + n for n in NOTES), '\n# Проверки', *(f"- {'✅' if c['ok'] else '❌'} {c['at']} {c['check']} → {c['got']}" for c in CHECKS)]
    (out / 'transcript.md').write_text('\n'.join(text))

def scene(text):LOG.append({'at': now(), 'chat': 0, 'who': '', 'method': 'scene', 'text': text})

if __name__ == '__main__':
    bot.call, bot.download, ai.ask_json, ai.transcribe = TG.call, TG.download, ask_json, lambda raw, name:TG.voices[name]
    sys.modules['roleplay'] = sys.modules['__main__'];sys.path.insert(0, str(HERE / 'sim'))
    with freeze_time('2027-01-11 07:00:00', tick=True) as CLOCK:
        core.init();auth.init();import importlib;played = importlib.import_module('roleplay_' + args.scenes.rstrip('0123456789'))
        try:played.play()
        except Exception:
            import traceback;NOTES.append('СБОЙ СЦЕНАРИЯ: ' + traceback.format_exc()[-1500:]);print(traceback.format_exc())
        finally:save()
    slow = [m['seconds'] for m in MODEL];print(f"Сообщений и нажатий: {len(LOG)}, обращений к модели: {len(MODEL)}, самое долгое {max(slow, default=0)} с, проверок {sum(c['ok'] for c in CHECKS)} из {len(CHECKS)}")
