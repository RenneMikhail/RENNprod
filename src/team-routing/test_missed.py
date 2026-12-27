"""What the small model drops and the code picks up from the message itself. No model, no network."""
import unittest
from unittest.mock import patch
from datetime import datetime, timedelta, timezone
import agreements, ai, answers, dates_ru

NOW = datetime.now(timezone.utc)
SHOOT = {'id': 's', 'kind': 'shoot', 'title': 'Съёмка подкаста', 'day': (NOW + timedelta(days=9)).date().isoformat(), 'start_time': '11:00', 'end_time': '17:00', 'place': '', 'tz': 'Europe/Moscow', 'status': 'confirmed', 'format': '', 'order_id': 'o'}

def read(text, events=(SHOOT,), items=()):
    m = {'id': 1, 'text': text, 'sent_at': NOW.isoformat(), 'author_name': 'Лена', 'author_tg': 5, 'kind': 'text', 'private': 0, 'reply_to': None, 'thread_id': 0}
    with patch.object(ai, 'ask_json', return_value={'items': list(items)}):return agreements.read({'chat': {'tz': 'Europe/Moscow', 'chat_id': -1, 'order_id': 'o'}, 'new': [m], 'old': [], 'events': list(events), 'cards': {}, 'used': set()})


class Missed(unittest.TestCase):
    def test_address(self):
        for text, want in (('Студия «Точка», Садовая 5, второй подъезд', 'Студия «Точка», Садовая 5, второй подъезд'), ('Адрес: ул. Примерная, 12, вход со двора', 'ул. Примерная, 12, вход со двора')):
            with self.subTest(text):got = read(text);self.assertEqual([(o['do'], o['values']['place']) for o in got], [('update', want)])
        for text in ('Адрес Садовая 5?', 'Студия Точка, созвон Январь 5', 'Взял Аппутуру 5 шт', 'Приеду в студию в 5', 'Вход свободный, Денис 5 минут'):
            with self.subTest(text):self.assertEqual(read(text), [])
        self.assertEqual(read('Садовая 5, вход со двора', [SHOOT, {**SHOOT, 'id': 't'}]), [])  # two shoots: nobody knows which
    def test_two_promises_in_one_message(self):
        got = read('Тизер сделаю за неделю, до 6 февраля, полный фильм к 1 марта')
        self.assertEqual([(o['do'], o['values']['kind'], o['values']['title'], o['values']['day'][5:]) for o in got], [('create', 'deadline', 'Тизер', '02-06'), ('create', 'deadline', 'Полный фильм', '03-01')])
        self.assertEqual(read('монтаж пока не трогаю'), []);self.assertEqual(read('фильм до 6 февраля успеешь?'), [])
    def test_early_morning(self):
        self.assertEqual(dates_ru.spoken_times('тогда двенадцатого, сбор в 5:30, мотор в 7, закончим к 15'), ('07:00', '15:00'))
        self.assertEqual(dates_ru.before_noon('сбор в 5:30, мотор в 7', '17:30'), '05:30');self.assertEqual(dates_ru.before_noon('встреча в 5, сбор', '17:00'), '17:00')
    def test_question_without_a_mark(self):
        for text in ('Слушай, а адрес какой, я забыла', 'а во сколько съёмка'):self.assertTrue(answers.is_question(text), text)
        for text in ('две камеры, на общий и крупный', 'свет ставит тот, кто приехал', 'это герой, не я. спрошу у него'):self.assertFalse(answers.is_question(text), text)
        self.assertTrue(answers.YESNO.search('парковка есть?'))


if __name__ == '__main__':unittest.main()
