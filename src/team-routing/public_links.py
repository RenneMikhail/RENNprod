"""Shared parts of the pages people open by a personal link, without an account: a client's offer, a client's review, an editor's work.
The token sits after # in the address, so it does not get into server logs or the Referer header. A new link closes the old one."""
import re, secrets
import auth, chats

URL_RE = re.compile(r'^https?://[^\s<>"\']{3,1000}$')
CURRENCIES = ('USD', 'EUR', 'RUB', 'GBP')
LANGUAGES = ('en', 'ru', 'es')


def token():return secrets.token_urlsafe(24)

def text(value, field, limit, required=False):
    if value is not None and not isinstance(value, str):raise ValueError(f'{field}: нужен текст')
    value = (value or '').strip()
    if required and not value:raise ValueError(f'{field}: обязательное поле')
    if len(value) > limit:raise ValueError(f'{field}: не больше {limit} символов')
    return value

def url(value, field='Ссылка', required=False):
    value = text(value, field, 1000, required)
    if value and not URL_RE.match(value):raise ValueError(f'{field}: нужна ссылка https:// без пробелов')
    return value

def money(value, field):
    if value in (None, ''):return None
    if type(value) is not int or not 0 <= value <= 1_000_000_000:raise ValueError(f'{field}: целое число или пусто')
    return value

def by_token(c, table, column, value):
    if not isinstance(value, str) or not 20 <= len(value) <= 80:raise PermissionError('Ссылка не действует')
    row = c.execute(f'SELECT * FROM {table} WHERE {column}=?', (value,)).fetchone()
    if not row:raise PermissionError('Ссылка не действует')
    return row

def staff(actor):
    if not actor or actor.get('role') not in ('owner', 'manager'):raise PermissionError('Нет доступа')

def manager_card(account_id):
    """What an outsider may know about the manager: the name, and Telegram when the manager filled it in."""
    if not account_id:return None
    p = auth.profile({'id': account_id, 'username': 'RENN Prod'})
    name = re.sub(r'^(?:https?://)?(?:t\.me/)?@?', '', p.get('telegram', ''))
    return {'name': p.get('display_name') or 'RENN Prod', 'telegram': 'https://t.me/' + name if re.fullmatch(r'\w{4,40}', name) else ''}

def notify(c, account_id, message):
    """A private Telegram message to a manager, or to every active owner when nobody is assigned."""
    import telegram_link
    telegram_link.schema(c)
    with auth.connect() as a:ids = [account_id] if account_id else [r['id'] for r in a.execute("SELECT id FROM account WHERE role='owner' AND active=1")]
    for ident in ids:
        row = c.execute('SELECT telegram_id FROM telegram_account WHERE account_id=?', (ident,)).fetchone()
        if row:chats.queue(c, row['telegram_id'], 'text', text=message[:1500])
