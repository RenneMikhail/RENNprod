"""The studio's own models: a language model and speech recognition, both behind plain HTTP addresses.
Any OpenAI-compatible server fits (Ollama, llama.cpp, vLLM), so moving from the Mac to a rented server is a change of settings.
Chats and voices never leave our machines: an address outside the local network is refused unless RENN_AI_ALLOW_HOSTS names it."""
import ipaddress, json, os, re, subprocess, time, urllib.error, urllib.request, uuid
from pathlib import Path
from urllib.parse import urlparse
import config


class Unavailable(RuntimeError):
    """The model server did not answer. The job stays queued."""


class BadAnswer(RuntimeError):
    """The model answered, but not with the JSON we asked for."""


def _check_host(url):
    host = urlparse(url).hostname or ''
    allowed = {h.strip() for h in config.get('RENN_AI_ALLOW_HOSTS').split(',') if h.strip()}
    if host == 'localhost':return
    if host in allowed and url.startswith('https://'):return
    try:
        address = ipaddress.ip_address(host)
        if host in allowed and address in ipaddress.ip_network('100.64.0.0/10'):return  # Tailscale: the tunnel itself is encrypted
        if address.is_loopback or address.is_private:return
    except ValueError:pass
    raise Unavailable('Адрес модели не локальный. Если это ваш сервер, разрешите его в RENN_AI_ALLOW_HOSTS и подключайтесь по https или через Tailscale.')


def model():return config.get('RENN_LLM_MODEL', 'qwen3.5:9b')


def _post(url, body, headers, timeout):
    _check_host(url)
    key = config.get('RENN_AI_KEY')
    if key:headers = {**headers, 'Authorization': 'Bearer ' + key}
    # The system proxy must not see private chats.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(urllib.request.Request(url, data=body, headers=headers), timeout=timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        if e.code in (400, 413, 415, 422):raise BadAnswer(f'Сервер модели не принял запрос ({e.code})') from None
        raise Unavailable(f'Сервер модели ответил {e.code}') from None
    except json.JSONDecodeError:raise BadAnswer('Сервер модели вернул не JSON') from None
    except OSError:raise Unavailable('Сервер модели недоступен') from None


def ask_json(system, user, schema, max_tokens=900):
    """One answer that follows the JSON schema. Temperature 0, no reasoning mode, one repeat when the answer is broken."""
    payload = {'model': model(), 'temperature': 0, 'max_tokens': max_tokens, 'stream': False,
               'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': user}],
               'response_format': {'type': 'json_schema', 'json_schema': {'name': 'answer', 'strict': True, 'schema': schema}},
               'reasoning_effort': 'none', 'chat_template_kwargs': {'enable_thinking': False}}
    extra = config.get('RENN_LLM_EXTRA')
    if extra:payload.update(json.loads(extra))
    url = config.get('RENN_LLM_BASE_URL', 'http://127.0.0.1:11434/v1').rstrip('/') + '/chat/completions'
    for _ in range(2):
        result = _post(url, json.dumps(payload, ensure_ascii=False).encode(), {'Content-Type': 'application/json'}, int(config.get('RENN_LLM_TIMEOUT', '240')))
        try:
            text = result['choices'][0]['message']['content']
            text = re.sub(r'(?s)^.*</think>', '', text).strip()
            text = re.sub(r'^```(?:json)?|```$', '', text).strip()
            answer = json.loads(text)
            if isinstance(answer, dict) and all(k in answer for k in schema.get('required', [])):return answer
        except (KeyError, IndexError, TypeError, ValueError):pass
    raise BadAnswer('Модель не вернула ответ по схеме')


_woken = 0.0

def wake_stt():
    """Speech recognition is a separate program and may have stopped. RENN_STT_START is a script that starts it and does nothing when it is running already; not more often than every ten minutes."""
    global _woken
    script = config.get('RENN_STT_START')
    if not script or time.monotonic() - _woken < 600 and _woken:return False
    _woken = time.monotonic();env = {**os.environ, 'PATH': os.environ.get('PATH', '') + ':/opt/homebrew/bin:/usr/local/bin'}
    if config.get('RENN_AI_KEY'):env['MLX_ASR_API_KEY'] = config.get('RENN_AI_KEY')
    path = Path(script).expanduser()
    try:subprocess.Popen(['/bin/bash', str(path)], cwd=path.parent, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError:return False
    return True


def transcribe(raw, filename):
    """Text of a voice message. whisper.cpp server (/inference) and OpenAI-style servers (/v1/audio/transcriptions) take the same form."""
    url = config.get('RENN_STT_URL')
    if not url:raise Unavailable('Распознавание речи не настроено: RENN_STT_URL')
    fields = {'response_format': 'json', 'temperature': '0', 'model': config.get('RENN_STT_MODEL', 'whisper-1')}
    language = config.get('RENN_STT_LANGUAGE', 'ru')
    if language:fields['language'] = language
    mark = uuid.uuid4().hex
    body = b''.join(f'--{mark}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in fields.items())
    body += f'--{mark}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode() + raw + f'\r\n--{mark}--\r\n'.encode()
    try:result = _post(url, body, {'Content-Type': 'multipart/form-data; boundary=' + mark}, int(config.get('RENN_STT_TIMEOUT', '600')))
    except Unavailable:wake_stt();raise
    text = result.get('text') if isinstance(result, dict) else None
    if not isinstance(text, str):raise BadAnswer('Распознавание не вернуло текст')
    return ' '.join(text.split())
