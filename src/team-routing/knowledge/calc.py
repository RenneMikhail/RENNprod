"""Numbers for a shoot: how much is recorded, how many drives and cards, how long a copy takes, power, internet, the day.

Counted here and never by the language model. Decimal units, as on the label of a drive: 1 ГБ = 1000 МБ.
What is unknown stays unknown: the answer is None and the bot asks a person."""
import math

import knowledge

COPIES = 3        # the originals, a copy on another drive, a copy in another place (source: netflix_3copies)
SPARE = 1.2       # our own reserve: extra takes, sound, service files
FULL = 0.9        # do not fill a drive to the end
DRIVES_TB = (1, 2, 4, 8, 16)
SOCKET_LOAD = 0.8 # our own rule: load what the place gives up to 80 %


def _same(text):return ''.join(c for c in str(text or '').lower() if c.isalnum())

def bitrate(codec, resolution, fps, model=''):
    """Megabits per second for one camera from camera_modes.json, or None: then ask the operator what the camera shows."""
    fps = round(float(fps));best = None
    for m in knowledge.load('camera_modes')['modes']:
        if (_same(m['codec']), _same(m['resolution']), m['fps']) != (_same(codec), _same(resolution), fps):continue
        if m['model'] and _same(m['model']) == _same(model):return m['mbps']
        if not m['model']:best = m['mbps']
    return best

def record_minutes(final_minutes, format=None, ratio=None, cameras=1):
    """Minutes for one camera when there is no schedule yet. The ratio counts all the footage, so it is shared between the cameras."""
    ratio = ratio or format and knowledge.load(f'formats/{format}')['shooting_ratio']['typical']
    return ratio and round(final_minutes * ratio / cameras)

def footage_gb(mbps, minutes, cameras=1, spare=SPARE):
    """100 Мбит/с for 90 minutes without a reserve is 67.5 ГБ."""
    return round(mbps * minutes * 60 / 8 / 1000 * cameras * spare, 1)

def cards(mbps, minutes, card_gb, cameras=1, sets=1):
    """Cards for the day. sets=2: a second set that rests until the copies are checked."""
    return math.ceil(footage_gb(mbps, minutes) / (card_gb * FULL)) * cameras * sets

def drives(gb, copies=COPIES):
    """{'size_tb', 'per_copy', 'total'}: the smallest drive that holds the whole copy, or several of the biggest."""
    need = gb / 1000 / FULL
    size = next((d for d in DRIVES_TB if d >= need), DRIVES_TB[-1]);per_copy = math.ceil(need / size) or 1
    return {'size_tb': size, 'per_copy': per_copy, 'total': per_copy * copies}

def copy_hours(gb, mb_per_s, checked=True):
    """One copy. A checksum reads everything once more, so the time is about double. The speed is that of the slowest: the card, the cable or the drive."""
    return round(gb * 1000 / mb_per_s / 3600 * (2 if checked else 1), 1)

def power(lights, available_w=None):
    """lights: [(watts, count)]. {'need_w', 'limit_w', 'fits'}; fits is None until the location tells its power. The gaffer decides, this is a warning."""
    need = sum(w * n for w, n in lights);limit = available_w and int(available_w * SOCKET_LOAD)
    return {'need_w': need, 'limit_w': limit, 'fits': None if not limit else need <= limit}

def upload(stream_mbps, available_mbps=None):
    """The channel should be at least twice the stream (sources: ibm_stream, uscreen)."""
    return {'need_mbps': stream_mbps * 2, 'fits': None if available_mbps is None else available_mbps >= stream_mbps * 2}

def day_minutes(setups, minutes_per_setup, prepare=60, meal=60, wrap=60, moves=0):
    """Does the plan fit into the day? The same reserve as everywhere: 20 % for what goes wrong."""
    return round(setups * minutes_per_setup * SPARE) + prepare + meal + wrap + moves
