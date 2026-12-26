"""Copies the calendar to one shared Google Calendar.
Setup without passwords: a Google service account key file (RENN_GOOGLE_KEY_FILE, kept outside the repository) and the calendar id
(RENN_GOOGLE_CALENDAR_ID), with the calendar shared to the service account's email. Not configured: nothing is sent.
The event id is made from ours, so a repeated request never makes a duplicate. No invitations are sent to anybody."""
import base64, json, os, subprocess, tempfile, threading, time, urllib.error, urllib.request
from pathlib import Path
from urllib.parse import quote, urlencode
import chats, config, core

API = 'https://www.googleapis.com/calendar/v3/calendars/'
_token = {'value': '', 'until': 0}
_lock = threading.Lock()


def configured():return bool(config.get('RENN_GOOGLE_KEY_FILE') and config.get('RENN_GOOGLE_CALENDAR_ID'))

def _b64(raw):return base64.urlsafe_b64encode(raw).rstrip(b'=')

def _sign(message, pem):
    """RS256 with the system openssl; the key lives in a private temporary file only while it runs."""
    fd, path = tempfile.mkstemp()
    try:
        with os.fdopen(fd, 'w') as f:f.write(pem)
        return subprocess.run(['openssl', 'dgst', '-sha256', '-sign', path], input=message, capture_output=True, check=True, timeout=20).stdout
    finally:os.unlink(path)

def _http(method, url, body=None, headers=None):
    with urllib.request.urlopen(urllib.request.Request(url, data=body, headers=headers or {}, method=method), timeout=30) as r:
        raw = r.read()
        return json.loads(raw) if raw else {}

def _access():
    with _lock:
        if _token['until'] > time.time() + 60:return _token['value']
        key = json.loads(Path(config.get('RENN_GOOGLE_KEY_FILE')).expanduser().read_text());now = int(time.time())
        claim = {'iss': key['client_email'], 'scope': 'https://www.googleapis.com/auth/calendar.events', 'aud': 'https://oauth2.googleapis.com/token', 'iat': now, 'exp': now + 3600}
        head = _b64(b'{"alg":"RS256","typ":"JWT"}') + b'.' + _b64(json.dumps(claim).encode())
        jwt = (head + b'.' + _b64(_sign(head, key['private_key']))).decode()
        got = _http('POST', claim['aud'], urlencode({'grant_type': 'urn:ietf:params:oauth:grant-type:jwt-bearer', 'assertion': jwt}).encode(), {'Content-Type': 'application/x-www-form-urlencoded'})
        _token.update(value=got['access_token'], until=now + int(got.get('expires_in', 3600)))
        return _token['value']

def body(e, project=''):
    start, end = chats.utc_span(e)
    point = (lambda d:{'dateTime': d.isoformat(), 'timeZone': e['tz']}) if e['start_time'] else (lambda d:{'date': d.isoformat()})
    waiting = e['status'] == 'tentative'
    notes = [f'Проект: {project}' if project else '', 'Предварительно: ждёт подтверждения в группе.' if waiting else '', '' if e['end_time'] or not e['start_time'] else 'Время окончания не названо, стоит условно.']
    return {'summary': ('❔ ' if waiting else '') + e['title'], 'location': e['place'], 'description': '\n'.join(x for x in notes if x),
            'status': 'tentative' if waiting else 'confirmed', 'start': point(start), 'end': point(end)}

def push(e, project=''):
    base = API + quote(config.get('RENN_GOOGLE_CALENDAR_ID'), safe='') + '/events'
    ident = e['id'].replace('-', '');headers = {'Authorization': 'Bearer ' + _access(), 'Content-Type': 'application/json'}
    if e['status'] == 'cancelled':
        try:_http('DELETE', f'{base}/{ident}?sendUpdates=none', headers=headers)
        except urllib.error.HTTPError as err:
            if err.code not in (404, 410):raise
        return
    raw = json.dumps({**body(e, project), 'id': ident}, ensure_ascii=False).encode()
    try:_http('PUT', f'{base}/{ident}?sendUpdates=none', raw, headers)
    except urllib.error.HTTPError as err:
        if err.code != 404:raise
        _http('POST', f'{base}?sendUpdates=none', raw, headers)

def flush():
    """Send changed events. A failure is tried again with growing pauses, the calendar on the site does not depend on it."""
    if not configured():return {'status': 'off'}
    with core.connect() as c:
        chats.schema(c)
        rows = [dict(r) for r in c.execute("SELECT e.*,o.title AS project FROM calendar_event e LEFT JOIN orders o ON o.id=e.order_id WHERE e.gcal='dirty' AND e.gcal_attempts<20 ORDER BY e.gcal_attempts,e.updated_at LIMIT 10")]
    sent = failed = 0
    for e in rows:
        try:push(e, e['project'] or '')
        except Exception:
            failed += 1
            with core.connect() as c:c.execute('UPDATE calendar_event SET gcal_attempts=gcal_attempts+1 WHERE id=? AND version=?', (e['id'], e['version']))
            continue
        with core.connect() as c:c.execute("UPDATE calendar_event SET gcal='ok',gcal_attempts=0 WHERE id=? AND version=?", (e['id'], e['version']))
        sent += 1
    return {'sent': sent, 'failed': failed}
