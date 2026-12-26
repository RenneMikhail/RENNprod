import unittest
from datetime import date, datetime
import dates_ru
from dates_ru import resolve_date, resolve_time

SAT = datetime(2026, 12, 26, 15)


class ChoiceTests(unittest.TestCase):
    SENT = datetime(2026, 12, 23, 12)  # Wednesday

    def test_either_or_and_past_are_asked(self):
        for words in ('в пятницу или субботу', 'с понедельника на вторник', 'в прошлую пятницу'):
            with self.subTest(words):self.assertIsNone(dates_ru.resolve_date(words, self.SENT))

    def test_the_rejected_half_is_not_read(self):
        self.assertEqual(dates_ru.resolve_date('не в пятницу, а в субботу', self.SENT).isoformat(), '2026-12-26')
        self.assertEqual(dates_ru.resolve_time('не в 12, а в 14'), ('14:00', None))
        self.assertEqual(dates_ru.resolve_date('послепослезавтра', self.SENT).isoformat(), '2026-12-26')

    def test_week_from_now_is_asked_when_two_dates_fit(self):
        self.assertEqual(dates_ru.resolve_date('через неделю в пятницу', self.SENT).isoformat(), '2027-01-01')
        self.assertIsNone(dates_ru.resolve_date('через неделю в пятницу', datetime(2026, 12, 26)))
        self.assertEqual(dates_ru.resolve_time('в двенацать'), ('12:00', None))

    def test_spoken_times(self):
        for words, expected in (('десять тридцать', ('10:30', None)), ('четверть третьего', ('14:15', None)), ('в полночь', ('00:00', None)), ('с 22 до 2', ('22:00', '02:00')), ('в 15 тысяч', (None, None)), ('с 11 до 3', ('11:00', '15:00'))):
            with self.subTest(words):self.assertEqual(dates_ru.resolve_time(words), expected)


class DateTests(unittest.TestCase):
    def test_dates_count_from_the_message(self):
        for words, want in {'сегодня': '2026-12-26', 'завтра': '2026-12-27', 'послезавтра': '2026-12-28', 'в понедельник': '2026-12-28', 'в субботу': '2027-01-02', 'в эту субботу': '2026-12-26',
                            'в следующую среду': '2026-12-30', 'в пн': '2026-12-28', '28-го': '2026-12-28', '10-го': '2027-01-10', '5 января': '2027-01-05', 'пятое января': '2027-01-05', '28.12': '2026-12-28',
                            '28.12.2027': '2027-12-28', 'двадцать восьмого декабря': '2026-12-28', 'через неделю': '2027-01-02', 'через два дня': '2026-12-28', 'в понедельник 28-го': '2026-12-28',
                            'в следующий вторник': '2026-12-29', 'в панидельник': '2026-12-28', 'послезавтро': '2026-12-28', 'четвертого января': '2027-01-04'}.items():
            with self.subTest(words):self.assertEqual(resolve_date(words, SAT).isoformat(), want)

    def test_unclear_or_contradicting_words_give_nothing(self):
        for words in ('', 'скоро', 'на следующей неделе', 'в понедельник 29-го', '31 февраля', 'на день позже'):
            with self.subTest(words):self.assertIsNone(resolve_date(words, SAT))

    def test_shift_from_the_event(self):
        event = date(2026, 12, 28)
        self.assertEqual(resolve_date('на день позже', SAT, event), date(2026, 12, 29));self.assertEqual(resolve_date('на неделю раньше', SAT, event), date(2026, 12, 21))

    def test_times(self):
        for words, want in {'в 12': ('12:00', None), 'к пяти вечера': ('17:00', None), 'в 3': ('15:00', None), 'в 7 утра': ('07:00', None), 'с 10 до 18': ('10:00', '18:00'), 'с 10 утра до 7 вечера': ('10:00', '19:00'),
                            'полшестого': ('17:30', None), 'без пятнадцати девять': ('08:45', None), 'в 09:30': ('09:30', None), 'с двух до пяти': ('14:00', '17:00'), 'в полдень': ('12:00', None), 'утром': (None, None), 'в час': ('13:00', None), 'в час ночи': ('01:00', None), 'полдвенадцатого': ('11:30', None), 'без четверти два': ('13:45', None), 'в половине четвёртого': ('15:30', None), 'в 10-30': ('10:30', None), '28 декабря в 12': ('12:00', None)}.items():
            with self.subTest(words):self.assertEqual(resolve_time(words), want)
        self.assertEqual(resolve_time('на час позже', '12:00')[0], '13:00');self.assertEqual(resolve_time('на полчаса раньше', '12:00')[0], '11:30');self.assertIsNone(resolve_time('на час позже')[0])


if __name__ == '__main__':unittest.main()
