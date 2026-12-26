"""How well the configured model finds agreements: python3 eval/run.py [id ...]. Uses invented talks only, no database."""
import json, sys, time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agreements, ai

ZONE = ZoneInfo('Europe/Moscow')


def job(case):
    now = datetime.fromisoformat(case['now']).replace(tzinfo=ZONE);n = 0;cards = {}
    def message(line):
        nonlocal n
        n += 1
        if len(line) > 2:cards[n] = 'ev' + line[2]
        return {'id': n, 'sent_at': (now + timedelta(minutes=n)).isoformat(), 'author_name': line[0], 'kind': 'text', 'text': line[1]}
    old = [message(x) for x in case.get('old', [])];new = [message(x) for x in case['talk']]
    events = [{'end_time': '', 'format': '', **e, 'id': f'evE{i}'} for i, e in enumerate(case.get('events', []), 1)]
    return {'chat': {'tz': 'Europe/Moscow'}, 'old': old, 'new': new, 'events': events, 'cards': cards}


def matches(got, want, events):
    known = {e['id']: e for e in events}
    for g in got:  # repeating what the event already has changes nothing
        g['values'] = {k: '' if g['do'] == 'update' and v == known[g['event_id']].get(k) else v for k, v in g['values'].items()}
    got = [g for g in got if g['do'] != 'update' or any(v for k, v in g['values'].items() if k != 'format' or known[g['event_id']].get('format'))]  # a filled empty format makes no card
    if len(got) != len(want):return False
    left = list(got)
    for w in want:
        for g in left:
            v = g['values']
            if g['do'] == w['do'] and all(v.get(k, '') == w[k] for k in ('day', 'start_time', 'end_time', 'kind') if k in w) \
               and w.get('place', '') in v.get('place', '').lower() and ('ref' not in w or g['event_id'] == f"evE{w['ref']}"):
                left.remove(g);break
        else:return False
    return True


if __name__ == '__main__':
    cases = [c for c in json.loads((Path(__file__).parent / 'agreements_ru.json').read_text()) if len(sys.argv) < 2 or c['id'] in sys.argv[1:]]
    good = 0
    for case in cases:
        began = time.time()
        try:got = agreements.read(job(case))
        except (ai.BadAnswer, ai.Unavailable) as e:got = [{'do': str(e), 'values': {}, 'event_id': None}]
        ok = matches(got, case['want'], job(case)['events']);good += ok
        print(('OK  ' if ok else 'FAIL'), case['id'], f'{time.time() - began:.1f}s', '' if ok else json.dumps([{**g['values'], 'do': g['do'], 'ref': g['event_id']} for g in got], ensure_ascii=False), flush=True)
    print(f'{good}/{len(cases)} · {ai.model()}')
