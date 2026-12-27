"""Turns the words people use for dates and times into exact values.
The language model only quotes the words («послезавтра», «к пяти вечера»); the arithmetic is done here,
counting from the moment the message was sent. Unknown wording gives None, never a guess."""
import difflib, re
from datetime import date, datetime, timedelta

MONTHS = {'янв': 1, 'фев': 2, 'мар': 3, 'апр': 4, 'мая': 5, 'май': 5, 'мае': 5, 'июн': 6, 'июл': 7, 'авг': 8, 'сен': 9, 'окт': 10, 'ноя': 11, 'дек': 12}
WEEKDAYS = [('понедельник', 0), ('вторник', 1), ('сред', 2), ('четверг', 3), ('пятниц', 4), ('суббот', 5), ('воскресень', 6)]
SHORT_DAYS = {'пн': 0, 'вт': 1, 'ср': 2, 'чт': 3, 'пт': 4, 'сб': 5, 'вс': 6}
ORDINALS = {'перв': 1, 'втор': 2, 'треть': 3, 'четверт': 4, 'пят': 5, 'шест': 6, 'седьм': 7, 'восьм': 8, 'девят': 9, 'десят': 10,
            'одиннадцат': 11, 'двенадцат': 12, 'тринадцат': 13, 'четырнадцат': 14, 'пятнадцат': 15, 'шестнадцат': 16, 'семнадцат': 17,
            'восемнадцат': 18, 'девятнадцат': 19, 'двадцат': 20, 'тридцат': 30}
NUMBERS = {'час': 1, 'один': 1, 'одного': 1, 'одну': 1, 'одному': 1, 'два': 2, 'две': 2, 'двух': 2, 'двум': 2, 'три': 3, 'трех': 3, 'трем': 3,
           'четыре': 4, 'четырех': 4, 'четырем': 4, 'пять': 5, 'пяти': 5, 'шесть': 6, 'шести': 6, 'семь': 7, 'семи': 7, 'восемь': 8, 'восьми': 8,
           'девять': 9, 'девяти': 9, 'десять': 10, 'десяти': 10, 'одиннадцать': 11, 'одиннадцати': 11, 'двенадцать': 12, 'двенадцати': 12,
           'пятнадцать': 15, 'пятнадцати': 15, 'двадцать': 20, 'двадцати': 20, 'тридцать': 30, 'тридцати': 30}
HALF = {'перв': 0, 'втор': 1, 'треть': 2, 'четверт': 3, 'пят': 4, 'шест': 5, 'седьм': 6, 'восьм': 7, 'девят': 8, 'десят': 9, 'одиннадцат': 10, 'двенадцат': 11}
KNOWN = ('понедельник', 'понедельника', 'понедельнику', 'вторник', 'вторника', 'вторнику', 'четверг', 'четверга', 'четвергу', 'пятница', 'пятницу', 'пятницы', 'пятнице',
         'суббота', 'субботу', 'субботы', 'субботе', 'воскресенье', 'воскресенья', 'воскресенью', 'сегодня', 'завтра', 'послезавтра',
         'послепослезавтра', 'полдень', 'четверти', 'неделю', 'недели',
         *(w for w in NUMBERS if len(w) >= 8))


ENGLISH = {'jan': 'января', 'feb': 'февраля', 'mar': 'марта', 'apr': 'апреля', 'may': 'мая', 'jun': 'июня', 'jul': 'июля', 'aug': 'августа', 'sep': 'сентября', 'oct': 'октября', 'nov': 'ноября', 'dec': 'декабря'}
EN = r'(' + '|'.join(ENGLISH) + r')(?:uary|ruary|ch|il|e|y|ust|t|tember|ober|ember)?\.?'

def _norm(text):
    text = re.sub(rf'\b{EN} (\d{{1,2}})(?:st|nd|rd|th)?\b', lambda m:f'{m[2]} {ENGLISH[m[1].lower()]}', str(text or ''), flags=re.I)  # «Feb 3»
    text = re.sub(rf'\b(\d{{1,2}})(?:st|nd|rd|th)? (?:of )?{EN}(?!\w)', lambda m:f'{m[1]} {ENGLISH[m[2].lower()]}', text, flags=re.I)
    words = str(text or '').lower().replace('ё', 'е').replace('–', '-').replace('—', '-').split()
    return ' '.join(_spell(w) for w in words)


def _spell(word):
    """«панидельник» -> «понедельник»: only long words that are nearly a weekday or a relative day."""
    if len(word) < 6 or not word.isalpha() or word in KNOWN or word.startswith(tuple(ORDINALS)):return word
    return next(iter(difflib.get_close_matches(word, KNOWN, 1, 0.8)), word)


def _chosen(t):
    """«не в пятницу, а в субботу» -> «в субботу»: the rejected half must not be read."""
    t = re.sub(r'^.*?[.…,!-]+ ?(?:ой,? |ой нет,? )?нет,? (?=(?:лучше |давай\w* )?(?:в|во|на|к|с|\d|завтра|послезавтра)\b)', ' ', t)  # «завтра... нет, в среду»: the speaker has corrected themselves
    return re.sub(r'\bне (?:[^,]|,(?! ?а ))*?,? а ', ' ', t)


def _number(word):
    if word.isdigit():return int(word)
    return NUMBERS.get(word)


def _make(year, month, day):
    try:return date(year, month, day)
    except ValueError:return None


def _nearest(base, month, day):
    """The year is not said: the coming date, or one that passed less than two months ago (talk about the past)."""
    found = _make(base.year, month, day)
    if found and (base - found).days > 60:found = _make(base.year + 1, month, day)
    return found


def _ordinal_day(text):
    """'двадцать восьмого' -> 28, 'пятого' -> 5."""
    text = re.sub(r'\b(?:половин\w+|пол|четверть) ?[а-я]+(?:ого|его)\b', ' ', text)  # «в половине пятого» is an hour
    m = re.search(r'\b(?:(двадцать|тридцать) )?([а-я]+?)(?:ого|его|ое|ее|ье)\b', text)
    if not m:return None
    unit = ORDINALS.get(m[2])
    if unit is None:return None
    return (20 if m[1] == 'двадцать' else 30 if m[1] else 0) + unit


def _weekdays(t):return {n for stem, n in WEEKDAYS if re.search(r'\b' + stem, t)} | {n for word, n in SHORT_DAYS.items() if re.search(r'\b' + word + r'\b', t)}


SHIFT_DAYS = r'\bна (?:(\w+) )?(день|дня|дней|недел\w+) (позже|раньше|вперед|назад)|\b(позже|раньше|вперед|назад) на (?:(\w+) )?(день|дня|дней|недел\w+)'
SHIFT_HOURS = r'\bна (?:(\w+) )?(час\w*|минут\w*) (позже|раньше)|\b(позже|раньше) на (?:(\w+) )?(час\w*|минут\w*)|\bна (полчаса) (позже|раньше)|\b(позже|раньше) на (полчаса)'

def shifts(text):
    """(«на день раньше», «на полчаса позже»): the words of the message that move an event from where it stands, '' where there are none."""
    t = _norm(text);d, h = re.search(SHIFT_DAYS, t), re.search(SHIFT_HOURS, t)
    if not d and not h and re.search(r'\b(?:перен[оеё]с|сдви[гн]|двига)', t) and (m := re.search(r'\bна (?:(\w+) )?(день|дня|дней|недел\w+|час\w*|минут\w*|полчаса)\b(?! \d)', t)) and (not m[1] or _number(m[1])):  # «переносим на неделю» is later
        return (m[0] + ' позже', '') if m[2][0] in 'дн' else ('', m[0] + ' позже')
    return d[0] if d else '', h[0] if h else ''


def resolve_date(expr, sent, current=None):
    """expr: words from the chat, sent: local datetime of the message, current: the event's date for «на день позже»."""
    t = _chosen(_norm(expr))
    if not t:return None
    base = sent.date() if isinstance(sent, datetime) else sent
    m = re.search(SHIFT_DAYS, t)
    if m:
        if not current:return None
        n = _number(m[1] or m[5] or '1');unit = m[2] or m[6];sign = -1 if (m[3] or m[4]) in ('раньше', 'назад') else 1
        return current + timedelta(days=sign * n * (7 if unit.startswith('недел') else 1)) if n else None
    if 'послепослезавтра' in t:return base + timedelta(days=3)
    if 'послезавтра' in t:return base + timedelta(days=2)
    if re.search(r'\bзавтра|\btomorrow\b', t):return base + timedelta(days=1)
    if re.search(r'\bсегодня|\btoday\b', t):return base
    m = re.search(r'\b(20\d\d)-(\d\d)-(\d\d)\b', t)
    if m:return _make(int(m[1]), int(m[2]), int(m[3]))
    m = re.search(r'\b(\d{1,2})[./](\d{1,2})(?:[./](\d{2,4}))?\b', t)
    if m and 1 <= int(m[2]) <= 12:
        if m[3]:return _make(int(m[3]) + (2000 if len(m[3]) == 2 else 0), int(m[2]), int(m[1]))
        return _nearest(base, int(m[2]), int(m[1]))
    month = next((n for stem, n in MONTHS.items() if re.search(r'\b' + stem, t)), None)
    m = re.search(r'\b(\d{1,2})(?:-?(?:го|е|ого|му|ому|числа))?\b', t)
    day = int(m[1]) if m and (month or re.search(r'\b\d{1,2}(?:-?(?:го|е|ого|му|ому)\b| числа)', t)) else _ordinal_day(t)
    if month and day:
        named = _weekdays(t);y = re.search(r'\b(20\d\d)\b', t)
        found = _make(int(y[1]), month, day) if y else _nearest(base, month, day)
        return None if found and len(named) == 1 and found.weekday() not in named else found  # «в пятницу 23 января» when the 23rd is a Saturday: people must say which
    if re.search(r'\bпрошл', t):return None
    days = _weekdays(t)
    if len(days) > 1:return None  # «в пятницу или субботу», «с понедельника на вторник»: people must say which
    weekday = next((n for stem, n in WEEKDAYS if re.search(r'\b' + stem, t)), None)
    if weekday is None:weekday = next((n for word, n in SHORT_DAYS.items() if re.search(r'\b' + word + r'\b', t)), None)
    if weekday is not None and day and not month:  # «в понедельник 28-го», «в субботу двадцать третьего»
        named = _coming_day(base, day)
        return named if named and named.weekday() == weekday else None
    if weekday is not None:
        monday = base - timedelta(days=base.weekday())
        if re.search(r'через неделю', t):  # the coming Friday plus a week, or the Friday of next week: when they differ, ask
            found = base + timedelta(days=((weekday - base.weekday()) % 7 or 7) + 7)
            return found if found == monday + timedelta(days=7 + weekday) else None
        if re.search(r'следующ|\bnext\b', t):return monday + timedelta(days=7 + weekday)
        ahead = (weekday - base.weekday()) % 7
        if ahead == 0 and not re.search(r'\bэт(от|у|о)\b', t):ahead = 7
        return base + timedelta(days=ahead)
    m = re.search(r'через (?:(\w+) )?(день|дня|дней|недел\w+)', t)
    if m:
        if not m[1]:return base + timedelta(days=7 if m[2].startswith('недел') else 2)
        n = _number(m[1])
        return base + timedelta(days=n * (7 if m[2].startswith('недел') else 1)) if n else None
    if day:return _coming_day(base, day)
    return None


def after_move(words, day, was):
    """«В пятницу не выходит, перенос на вторник» is the Tuesday after that Friday, not the nearest one."""
    t = _norm(words)
    if re.search(r'\d|следующ|\bэт(?:от|у|о)|ближайш|раньше|через|завтра|сегодня', t) or _ordinal_day(t) or len(_weekdays(t)) != 1 or day >= was:return day
    return was + timedelta(days=(day.weekday() - was.weekday()) % 7 or 7)


def full_date(words, text):
    """The model quotes «в пятницу», the message says «в пятницу 22 января»: the number is put back. Two different numbers beside the day leave the words as they are."""
    t = _norm(words);stem = next((s for s, _ in WEEKDAYS if s in t), None) or next((w for w in SHORT_DAYS if re.search(rf'\b{w}\b', t)), None)
    if not stem or re.search(r'\d', t) or _ordinal_day(t):return words
    number = r'\d{1,2}(?:-?(?:го|е|ого))? (?:' + '|'.join(MONTHS) + r')\w*|\d{1,2}[./]\d{1,2}(?:[./]\d{2,4})?|\d{1,2}-?(?:го|е|ого)\b|[а-я]+(?: [а-я]+)?(?:ого|его) (?:' + '|'.join(MONTHS) + r')\w*'
    found = {next(x for x in m if x) for m in re.findall(rf'\b{stem}\w*,? \(?({number})|\b({number}),? \(?(?:в |во )?{stem}', _norm(text))}
    return f'{words} {found.pop()}' if len(found) == 1 else words


CLOCK = r'((?:\d{1,2}(?:[:.]\d\d)?|часу|час|' + '|'.join(sorted((w for w in NUMBERS if w != 'час'), key=len, reverse=True)) + r')(?: (?:утра|дня|вечера|ночи))?)(?= |$|,|\.|;|!|\))(?! ?(?:' + '|'.join(MONTHS) + r'|тыс|руб|человек|камер|метр|эта[жп]|дн|минут|процент|шт))'

def spoken_times(text):
    """(start, end) that a message names in plain words: «начинаем в десять», «дали до часу». None where it does not, or names two."""
    t = re.sub(r'\bне (?=(?:в|до|с|к) )[^,]*,? а ', ' ', re.sub(r',? а не [^,.;]+', '', _norm(text)))  # «в десять, а не в девять»
    starts = {m[1] for m in re.finditer(r'\b(?:начина\w+|начн\w+|начало|стартуем|старт|мотор|заезд|сбор|заезжаем|камера мотор)(?: съемк\w+)?(?: теперь| уже)?(?: (?:в|с|на|к))? ' + CLOCK, t)}
    ends = {m[1] for m in re.finditer(r'(?<!не раньше )\b(?:до|по) ' + CLOCK, t)} | {m[1] for m in re.finditer(r'\b(?:законч\w+|заканчив\w+|финиш\w*|конец(?: съемки)?|стоп|закры\w+|освобод\w+|съехать|уйти)(?: съемк\w+)?(?: надо| нужно| должны| обязаны)? (?:в|к|около) ' + CLOCK, t)}
    if len(starts) == 2 and 'сбор' in t:starts = {m[1] for m in re.finditer(r'\b(?:мотор|начал\w*|начина\w+|начн\w+) (?:в|с) ' + CLOCK, t)}  # gathering first, then the shoot itself
    clear = lambda found: {x for w in found if (x := resolve_time('в ' + w.replace('часу', 'час'))[0])}  # «до 20» and «до восьми вечера» are the same hour
    starts, ends = clear(starts), clear(ends)
    start = starts.pop() if len(starts) == 1 else None
    end = None
    if len(ends) == 1:
        end = ends.pop()
        if start and end and end <= start:end = None
    return start, end


def duration(text):
    """Hours of the shift in «смена 12 часов», «снимаем 4 часа», or None. «Переработка после 10 часов» is about money."""
    t = _norm(text);m = re.search(r'\b(?:смена|снимаем|съемка|запись|займет|работаем|часа?)(?: на| около| примерно)? (\w+) час', t) or re.search(r'\b(\w+) час\w* на (?:все|съемк|запись)', t)
    n = _number(m[1]) if m and not re.search(r'\bпереработ|\bпосле \w+ час', t) else None
    return n if n and n <= 16 else None

def several_days(text, sent):
    """«3 и 4 февраля», «с 3 по 5 февраля»: every day, or [] when one day is named or people are still choosing."""
    t = _norm(text);months = '|'.join(MONTHS)
    if '?' in text or re.search(r'\bили\b|\bможет\b|\bлибо\b', t):return []
    m = re.search(rf'\b(\d{{1,2}})(?:-?(?:го|е))? ?(,|и|-|по) ?(\d{{1,2}})(?:-?(?:го|е))? ((?:{months})\w*)', t)
    if not m:return []
    first, last = (resolve_date(f'{d} {m[4]}', sent) for d in (m[1], m[3]))
    if not first or not last or not first < last or (last - first).days > 13:return []
    return [first, last] if m[2] in (',', 'и') else [first + timedelta(days=i) for i in range((last - first).days + 1)]


def before_noon(text, start):
    """«сбор в 5:30, мотор в 7» is an early morning, although «в 5:30» alone means the afternoon."""
    if not start or not '13' <= start[:2] <= '18' or not re.search(r'\b(?:сбор|выезд|мотор|рассвет|подъем|туман|восход)', _norm(text)):return start
    hours = [int(h) for h in re.findall(r'\b(?:в|к|с|до) (\d{1,2})(?:[:.]\d\d)?\b', _norm(text))];early = int(start[:2]) - 12
    if early in hours and early >= 4 and not re.search(r'вечер|\bдня\b|закат|гост|зрител', _norm(text)) and (early >= 5 and start[3:] != '00' or re.search(r'рассвет|туман|восход', _norm(text))):return f'{early:02d}{start[2:]}'  # «сбор в 6:30» of a crew is the morning
    return f'{early:02d}{start[2:]}' if early in hours and any(early < h <= 12 for h in hours[hours.index(early) + 1:]) else start


def _coming_day(base, day):
    year, month = base.year, base.month
    for _ in range(3):
        found = _make(year, month, day)
        if found and found >= base:return found
        month += 1
        if month > 12:year, month = year + 1, 1
    return None


def _clock(hour, minute, t):
    """Small hours without «утра» mean the afternoon: a shoot «в 3» is 15:00. The card always shows the result."""
    if hour > 24 or minute > 59:return None
    if hour == 24:hour = 0
    if re.search(r'\bвечер|\bдня\b|\bpm\b', t) and hour < 12:hour += 12
    elif re.search(r'\bночи\b|\bутр|\bam\b', t):hour = 0 if hour == 12 and 'ноч' in t else hour
    elif 1 <= hour <= 6 and not re.search(r'\b0\d', t):hour += 12
    return f'{hour:02d}:{minute:02d}'


def _shift(current, minutes):
    if not current:return None
    h, m = map(int, current.split(':'));total = h * 60 + m + minutes
    return f'{total // 60:02d}:{total % 60:02d}' if 0 <= total < 1440 else None


def resolve_time(expr, current=None):
    """(start, end): 'HH:MM' or None each. «с 10 до 18», «в 12», «к пяти вечера», «в половине шестого», «на час позже»."""
    t = re.sub(r'\bмежду (.{1,14}?) и ', r'с \1 до ', _chosen(_norm(expr)))
    t = re.sub(r'\b\d{1,2}(?:-?(?:го|е|ого))? (?:' + '|'.join(MONTHS) + r')\w*', ' ', t)  # «28 декабря в 12»: the date is not the hour
    t = re.sub(r'\b(\d{1,2})-(00|15|30|45)\b', r'\1:\2', t)
    if not t.strip() or re.search(r'\b(?:тысяч|тыс|руб|доллар|евро|человек|камер)|[$€₽]', t):return None, None
    m = re.search(SHIFT_HOURS, t)
    if m:
        if m[7] or m[10]:return _shift(current, -30 if (m[8] or m[9]) == 'раньше' else 30), None
        n = _number(m[1] or m[5] or '1');sign = -1 if (m[3] or m[4]) == 'раньше' else 1
        return (_shift(current, sign * n * (60 if (m[2] or m[6]).startswith('час') else 1)) if n else None), None
    words = '|'.join(sorted((w for w in NUMBERS if w != 'час'), key=len, reverse=True))
    part = r'(\d{1,2}|' + words + r'|часу|час)(?:[:.](\d\d))?'
    m = re.search(r'\bс ' + part + r'(?: час\w*| утра| дня| вечера)* (?:до|по) ' + part, t) or re.search(r'\b(\d{1,2})(?:[:.](\d\d))? ?- ?(\d{1,2})(?:[:.](\d\d))?\b', t)
    if m:
        a, b = _number(m[1]) or 1, _number(m[3]) or 1
        split = m.start(3)
        head = t[:split]
        if re.search(r'\bутр', t[split:]) and not re.search(r'вечер|дня|ноч|утр', head) and a <= b <= 12:head += ' утра'  # «с 6 до 9 утра»: both are the morning
        start = _clock(a, int(m[2] or 0), head)
        late = start and int(start[:2]) >= 18 and b <= 6 and not re.search(r'вечер|дня', t[split:])
        end = _clock(b, int(m[4] or 0), 'ночи' if late else t[split:])
        if start and end and end <= start:
            later = _clock(b + 12, int(m[4] or 0), '') if b < 12 else None
            end = later if later and later > start else end if int(start[:2]) >= 18 and int(end[:2]) <= 8 else None  # «с 22 до 2» ends after midnight
        return start, end
    if re.match(r' ?до ', t) and not re.search(r'\bс ', t):  # «до восьми вечера» is only the end
        return None, resolve_time('в ' + t.strip()[3:])[0]
    if re.search(r'\bполноч|\bполуноч', t):return '00:00', None
    m = re.search(r'\bчетверть ([а-я]+?)(?:ого|его)\b', t)
    if m and m[1] in HALF:return _clock(HALF[m[1]] or 12, 15, t), None
    m = re.search(r'\b(' + words + r') (пятнадцать|тридцать|сорок пять)\b', t)
    if m and NUMBERS[m[1]] <= 12:return _clock(NUMBERS[m[1]], {'пятнадцать': 15, 'тридцать': 30, 'сорок пять': 45}[m[2]], t), None
    if 'полдень' in t or 'полудн' in t:return '12:00', None
    m = re.search(r'\b(?:в половин\w+|пол) ?([а-я]+?)(?:ого|его)\b', t)
    if m and m[1] in HALF:return _clock(HALF[m[1]] or 12, 30, t), None
    m = re.search(r'\bбез (\w+)(?: минут)? (\w+)', t)
    if m and (_number(m[1]) or m[1] == 'четверти') and _number(m[2]):
        at = _clock(_number(m[2]), 0, t)
        return _shift(at, -(_number(m[1]) or 15)), None
    m = re.search(r'\b(\d{1,2})[:.](\d\d)\b', t)
    if m:return _clock(int(m[1]), int(m[2]), t if int(m[1]) < 12 and not m[1].startswith('0') else ('' if int(m[1]) >= 12 else 'утра')), None
    m = re.search(r'\b(\d{1,2})\b', t)
    if m:return _clock(int(m[1]), 0, t), None
    m = re.search(r'\b(' + words + r')\b', t)
    if m:return _clock(NUMBERS[m[1]], 0, t), None
    if re.search(r'\bв час\b|\bк часу\b|\bчас дня\b', t):return ('01:00' if 'ноч' in t else '13:00'), None
    return None, None
