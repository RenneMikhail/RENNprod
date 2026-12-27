"""Ready answers instead of the model, only to check that the scenes run."""
import json, os, re
SAVED = json.load(open(os.environ["ROLEPLAY_ANSWERS"])) if os.environ.get("ROLEPLAY_ANSWERS") else None  # answers of an earlier real run, replayed in order
def item(**v):return {'action': 'create', 'ref': '', 'kind': 'shoot', 'title': 'Съёмка интервью', 'day_words': '', 'time_words': '', 'place': '', 'format': '', 'agreed': True, 'message': 99, **v}
WORDS = [('пускают с 9 до 12', item(day_words='пятницу 22 января', time_words='с 9 до 12', format='interview')), ('начинаем в десять', item(action='update', ref='E1', time_words='в десять')), ('завтра в 19:00', item(kind='call', title='Созвон', day_words='завтра', time_words='в 19:00')),
         ('Черновую сборку отдам', item(kind='deadline', title='Черновая сборка', day_words='в среду')), ('вторник с 14 до 20', item(title='Съёмка рилсов', day_words='вторник', time_words='с 14 до 20')), ('отменяется', item(action='cancel', ref='E1'))]
def answer(system, user):
    if SAVED is not None:return SAVED.pop(0)
    if system.startswith('Ты секретарь'):
        new = user.split('Новые сообщения:')[-1];return {'items': [i for w, i in WORDS if w in new]}
    if system.startswith('Человек описал'):return {'roles': []}
    if system.startswith('Ты помощник'):return {'kinds': ['other'] * len(user.split('\n'))}
    if system.startswith('Ты администратор'):return {'way': re.search(r'\n(\S+): ', system)[1], 'quote': user[:20]}
    return {}
