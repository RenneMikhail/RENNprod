"""The look of the studio in Telegram: the eye mark, the colours and the pictures of the site.
python3 brand.py --bot TestRennprodbot            puts the avatar and the descriptions on this bot
python3 brand.py --bot TestRennprodbot --topics   also puts icons on the topics that already exist

Telegram lets a bot change its own photo, texts and topic icons. It does not let a bot set a theme, a wallpaper, a font or the picture above «Start»:
the theme for iPhone and the wallpapers are sent to the person by /look, the picture above «Start» is loaded once by hand in @BotFather (brand/welcome.jpg).
The avatar and the greeting are short films: the eye looks around and blinks. All of them are drawn by brand/render.cjs."""
import argparse, json, secrets, sqlite3
from pathlib import Path
import bot, core

FILES = Path(__file__).resolve().parent / 'brand'
AMBER = 0xFFD67E  # the only amber among the six colours Telegram allows for a topic
FORM_ICON, PROJECT_ICON = '📝', '🎬'
SHORT = 'RENN Prod. Ваша идея. Наш кадр. Съёмки, вопросы и подтверждения в одном месте.'
ABOUT = ('RENN Prod: ваша идея, наш кадр.\n\nЗдесь ваши съёмки, вопросы по ним и карточки, которые нужно подтвердить. '
         'У каждого проекта свой топик.\n\nНажмите «Старт», чтобы заполнить анкету.')
HELLO = 'RENN Prod. Ваша идея. Наш кадр.\n\nТема и обои в стиле студии: /look'
LOOK = ('Стиль RENN Prod для Telegram.\n\niPhone:\n1. Откройте файл RENN-Prod.tgios-theme и подтвердите внизу экрана: тёмный фон и оранжевый цвет.\n'
        '2. Сохраните картинку wallpaper-phone в Фото. Настройки → Оформление → Обои для чатов → выберите её.\n3. Нажмите кнопку под этим сообщением, и мои кнопки станут оранжевыми.\n\n'
        'Android: Настройки → Настройки чатов → Изменить обои.\nMac: Настройки → Оформление → Обои.\n\nТема и обои меняются во всех чатах. Сам бот поставить их не может.')
TYPES = {'.jpg': 'image/jpeg', '.mp4': 'video/mp4', '.tgios-theme': 'application/x-tgtheme-ios'}
COMMANDS = {'flow': 'Цепочка съёмки: где мы и что дальше', 'role': 'Моя роль', 'answers': 'Ответы по съёмкам', 'done': 'Проект завершён, в архив', 'open': 'Вернуть проект из архива', 'look': 'Стиль RENN Prod: тема и обои'}
_icons = {}


def upload(method, fields, files):
    """files: {name of the part: path}. A field may point at a part as attach://name."""
    mark = secrets.token_hex(16);out = b''
    for k, v in fields.items():
        out += f'--{mark}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v if isinstance(v, (str, int)) else json.dumps(v, ensure_ascii=False)}\r\n'.encode()
    for k, path in files.items():
        out += f'--{mark}\r\nContent-Disposition: form-data; name="{k}"; filename="{path.name}"\r\nContent-Type: {TYPES[path.suffix]}\r\n\r\n'.encode() + path.read_bytes() + b'\r\n'
    return bot.call(method, out + f'--{mark}--\r\n'.encode(), 'multipart/form-data; boundary=' + mark)

def greet(message):
    """The picture before the first answer to /start, once for a person, and the wallpapers on /look. A picture that did not go never stops the bot."""
    words = (message.get('text') or '').split(' ')[0];ident = message['chat']['id'];key = f'hello:{ident}'
    where = {'chat_id': ident, **({'message_thread_id': message['message_thread_id']} if message.get('is_topic_message') else {})}
    try:
        if words == '/look':
            parts = {'phone': FILES / 'wallpaper-phone.jpg', 'desktop': FILES / 'wallpaper-desktop.jpg', 'theme': FILES / 'RENN-Prod.tgios-theme'}
            upload('sendMediaGroup', {**where, 'media': [{'type': 'document', 'media': f'attach://{k}'} for k in ('theme', 'phone', 'desktop')]}, parts)
            bot.call('sendMessage', {**where, 'text': LOOK, 'reply_markup': {'inline_keyboard': [[{'text': 'Тема стоит, включить оранжевые кнопки', 'callback_data': 'lk:on'}], [{'text': 'Вернуть обычные кнопки', 'callback_data': 'lk:off'}]]}})
        elif words == '/start':
            with core.connect() as c:
                if c.execute('SELECT 1 FROM bot_meta WHERE key=?', (key,)).fetchone():return
            upload('sendAnimation', {**where, 'caption': HELLO, 'width': 1280, 'height': 720, 'duration': 6}, {'animation': FILES / 'welcome.mp4'})
            with core.connect() as c:c.execute('INSERT OR IGNORE INTO bot_meta VALUES(?,?)', (key, core.now()))
    except (RuntimeError, OSError):print('Brand picture was not sent', flush=True)

def press(c, query):
    """Telegram paints a main button with the accent of the person's own theme: amber with ours, blue without it. So buttons are painted only for those who said the theme is on."""
    ident = (query.get('from') or {}).get('id');on = query.get('data') == 'lk:on'
    if ((query.get('message') or {}).get('chat') or {}).get('id') != ident:return 'Кнопка недоступна.'
    if on:c.execute('INSERT OR REPLACE INTO bot_meta VALUES(?,?)', (f'look:{ident}', core.now()))
    else:c.execute('DELETE FROM bot_meta WHERE key=?', (f'look:{ident}',))
    import chats, home
    chats.queue(c, ident, 'text', text='Готово: кнопки теперь в цвет вашей темы.' if on else 'Готово: кнопки снова обычные.', reply_markup=home.menu(c, ident))
    return 'Готово'

def paint(payload):
    """The whole menu and the first button of every row of a card become main ones. The caller's own keyboard is not touched."""
    markup = payload.get('reply_markup') if isinstance(payload, dict) else None;kind = next((k for k in ('keyboard', 'inline_keyboard') if isinstance(markup, dict) and markup.get(k)), None)
    if not kind:return payload
    try:
        with core.connect() as c:on = c.execute('SELECT 1 FROM bot_meta WHERE key=?', (f"look:{payload.get('chat_id')}",)).fetchone()
    except sqlite3.Error:return payload  # a plain button is better than no message
    if not on:return payload
    return {**payload, 'reply_markup': {**markup, kind: [[{**b, 'style': 'primary'} if kind == 'keyboard' or not i else b for i, b in enumerate(row)] for row in markup[kind]]}}

def topic_look(form):
    """Icon and colour of a new topic. Without the list of icons the topic keeps the amber colour only."""
    if not _icons:
        try:_icons.update({s['emoji']: s['custom_emoji_id'] for s in bot.call('getForumTopicIconStickers') if s.get('emoji') and s.get('custom_emoji_id')})
        except (RuntimeError, TypeError, AttributeError):pass
    icon = _icons.get(FORM_ICON if form else PROJECT_ICON)
    return {'icon_color': AMBER, **({'icon_custom_emoji_id': icon} if icon else {})}

def dress(name, keep):
    """Avatar and texts for the bot with this address only. The old photo, if there was one, is kept in the folder «keep»."""
    me = bot.call('getMe')
    if me['username'].lower() != name.lstrip('@').lower():raise SystemExit(f"Токен от другого бота: @{me['username']}. Ничего не изменено.")
    old = bot.call('getUserProfilePhotos', {'user_id': me['id'], 'limit': 1})['photos']
    if old:
        keep.mkdir(parents=True, exist_ok=True);path = keep / f"{me['username']}-before.jpg"
        if not path.exists():path.write_bytes(bot.download(bot.call('getFile', {'file_id': old[0][-1]['file_id']})['file_path'], 20_000_000))
        print('Прежняя аватарка сохранена:', path)
    try:upload('setMyProfilePhoto', {'photo': {'type': 'animated', 'animation': 'attach://avatar', 'main_frame_timestamp': 0.0}}, {'avatar': FILES / 'avatar.mp4'});print('Аватарка: живой глазик')
    except RuntimeError as e:
        if getattr(e, 'code', None) != 400:raise
        upload('setMyProfilePhoto', {'photo': {'type': 'static', 'photo': 'attach://avatar'}}, {'avatar': FILES / 'avatar.jpg'});print('Аватарка: неподвижный глазик, живой Telegram не принял')
    bot.call('setMyDescription', {'description': ABOUT});bot.call('setMyShortDescription', {'short_description': SHORT})
    bot.call('setMyCommands', {'commands': [{'command': k, 'description': v} for k, v in COMMANDS.items()], 'scope': {'type': 'all_private_chats'}})
    print(f"@{me['username']}: аватарка и описания обновлены")

def dress_topics():
    with core.connect() as c:rows = c.execute('SELECT tg_id,order_id,thread_id FROM private_topic WHERE thread_id>0').fetchall()
    done = 0
    for r in rows:
        icon = topic_look(r['order_id'] == '').get('icon_custom_emoji_id')
        if not icon:raise SystemExit('Telegram не отдал список значков')
        try:bot.call('editForumTopic', {'chat_id': r['tg_id'], 'message_thread_id': r['thread_id'], 'icon_custom_emoji_id': icon});done += 1
        except RuntimeError as e:print('Топик пропущен:', getattr(e, 'code', 'нет связи'))
    print(f'Значки: {done} из {len(rows)} топиков')


if __name__ == '__main__':
    args = argparse.ArgumentParser();args.add_argument('--bot', required=True);args.add_argument('--topics', action='store_true');args.add_argument('--keep', type=Path, default=core.DB.parent / 'brand-before')
    a = args.parse_args();dress(a.bot, a.keep)
    if a.topics:dress_topics()
