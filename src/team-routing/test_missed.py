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
    def test_several_days_length_of_the_shift_and_a_shoot_that_is_off(self):
        item = {'action': 'create', 'ref': '', 'kind': 'shoot', 'title': 'Съёмка подкаста', 'day_words': '3 февраля', 'time_words': 'с 10 до 18', 'place': '', 'format': '', 'agreed': True, 'message': 1}
        got = read('мастер ждёт нас 3 и 4 февраля, с 10 до 18 оба дня', [], [item]);self.assertEqual([(o['values']['day'][5:], o['values']['end_time'], o['values']['title']) for o in got], [('02-03', '18:00', 'Съёмка'), ('02-04', '18:00', 'Съёмка')])
        self.assertEqual(len(dates_ru.several_days('с 3 по 5 февраля', NOW)), 3);self.assertEqual(dates_ru.several_days('3 или 4 февраля', NOW), []);self.assertEqual(dates_ru.several_days('может 3, 4 февраля', NOW), [])
        self.assertEqual([dates_ru.duration(t) for t in ('смена 12 часов', 'снимаем четыре часа', 'переработка после 10 часов', 'через 2 часа')], [12, 4, None, None])
        self.assertEqual([o['do'] for o in read('съёмки не будет, гость заболел')], ['cancel']);self.assertEqual(read('в кадре не будет логотипов'), []);self.assertEqual(read('съёмка не отменяется'), [])
    def test_a_date_settled_bit_by_bit(self):
        talk = ['снимаем в среду?', 'эту или следующую', '20-го', 'могу с 11', 'ну давайте с 11', 'ок, фиксирую'];sent = datetime(2027, 1, 11, 7, tzinfo=timezone.utc)
        new = [{'id': i, 'text': t, 'sent_at': sent.isoformat(), 'private': 0, 'author_name': 'В'} for i, t in enumerate(talk, 1)];from zoneinfo import ZoneInfo
        self.assertEqual(tuple(map(str, agreements._pieces({'new': new}, ZoneInfo('Europe/Moscow')))), ('2027-01-20', '11:00'))
    def test_a_promise_without_until(self):
        got = read('пилот отдам через неделю после съёмки, 1 февраля');self.assertEqual([(o['values']['kind'], o['values']['day'][5:]) for o in got], [('deadline', '02-01')]);self.assertEqual(read('технику сдам 1 февраля'), [])
    def test_night_call_time_and_who_leaves_early(self):
        item = {'action': 'create', 'ref': '', 'kind': 'shoot', 'title': 'Ночная съёмка', 'day_words': '28 января', 'time_words': 'с 22 до 4 утра', 'place': '', 'format': '', 'agreed': True, 'message': 1}
        got = read('Ночная съёмка 28 января, с 22 до 4 утра, парк', [], [item])[0]['values'];self.assertEqual((got['start_time'], got['end_time']), ('22:00', '04:00'))
        self.assertEqual(dates_ru.spoken_times(agreements.readable('shoot day 2 февраля, call time 8:00, wrap в 18:00')), ('08:00', '18:00'))
        change = {**item, 'action': 'update', 'ref': 'E1', 'day_words': '', 'time_words': 'до шести'}
        self.assertEqual([o['do'] for o in read('Оль, я могу только до шести, потом у меня концерт', items=[change])], ['arrive'])
        self.assertNotEqual([o['do'] for o in read('снимаем только до шести', items=[change])], ['arrive'])
    def test_a_fitting_is_not_a_new_time_of_the_shoot(self):
        change = {'action': 'update', 'ref': 'E1', 'kind': 'shoot', 'title': 'Съёмка', 'day_words': 'во вторник', 'time_words': 'в 13:00', 'place': '', 'format': '', 'agreed': True, 'message': 1}
        for items in ([change], []):got = read('примерка у меня в мастерской во вторник в 13:00, актриса придёт', items=items);self.assertEqual([(o['do'], o['values']['kind'], o['values']['title'], o['values']['start_time']) for o in got], [('create', 'meeting', 'Примерка', '13:00')])
        self.assertEqual(read('репетировали вчера до 13:00'), [])
    def test_question_without_a_mark(self):
        for text in ('Слушай, а адрес какой, я забыла', 'а во сколько съёмка', 'в какой день снимаем-то в итоге', 'посоветуй, как снять перебивки на интервью'):self.assertTrue(answers.is_question(text), text)
        for text in ('две камеры, на общий и крупный', 'свет ставит тот, кто приехал', 'это герой, не я. спрошу у него'):self.assertFalse(answers.is_question(text), text)
        self.assertTrue(answers.YESNO.search('парковка есть?'))


if __name__ == '__main__':unittest.main()
