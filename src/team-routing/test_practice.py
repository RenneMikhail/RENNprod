import unittest
from datetime import date, datetime
import answers, dates_ru, facts, knowledge


class PracticeTest(unittest.TestCase):
    def test_every_advice_has_a_page_and_a_role(self):
        data = knowledge.load('practice');known = {s['id'] for s in data['sources']};levels = knowledge.load('sources')['levels']
        for s in data['sources']:self.assertTrue(s['url'].startswith('https://'), s);self.assertIn(s['level'], levels)
        self.assertEqual(len({r['id'] for r in data['rows']}), len(data['rows']))
        for r in data['rows']:self.assertIn(r['basis'], known);self.assertIn(r['role'], knowledge.names('roles'));self.assertLessEqual(len(r['text']), 260);self.assertTrue(r['when'])

    def test_the_trouble_is_found_by_the_words_of_the_crew(self):
        for question, word in (('как правильно крепить петличку, чтобы не шуршала одежда?', 'петл'), ('что делать, если рядом гудит холодильник?', 'холодильник'), ('как убрать блеск с лица у гостя?', 'лоб'), ('как поставить свет на двух человек, чтобы не было теней на фоне?', 'позади героев'), ('как почистить речь от гула?', 'De-hum')):
            with self.subTest(question):self.assertTrue(any(word in x['text'] for x in knowledge.sayings(question)[:4]), [x['text'] for x in knowledge.sayings(question)[:4]])

    def test_moved_by_words(self):
        for text, want in (('заказчик просит на день раньше, время то же', ('на день раньше', '')), ('сдвигаемся на полчаса позже', ('', 'на полчаса позже')), ('переносим на неделю', ('на неделю позже', '')), ('переносим на 5 февраля', ('', '')), ('сдвигаем на день позже и на час позже', ('на день позже', 'на час позже'))):
            with self.subTest(text):self.assertEqual(dates_ru.shifts(text), want)

    def test_hours_and_numbers_in_words(self):
        sent = datetime(2027, 1, 11, 12)
        self.assertEqual(dates_ru.resolve_date('в субботу двадцать третьего', sent), date(2027, 1, 23));self.assertEqual(dates_ru.resolve_date('в четверг в половине пятого', sent), date(2027, 1, 14))
        self.assertEqual(dates_ru.resolve_time('до восьми вечера'), (None, '20:00'));self.assertEqual(dates_ru.spoken_times('площадку дали до 20, работаем до восьми вечера'), (None, '20:00'))

    def test_agreed_money(self):
        said = lambda i, who, text:{'id': i, 'author_tg': who, 'author_name': 'А', 'text': text}
        self.assertEqual(facts._find(said(2, 2, 'идёт'), [said(1, 1, 'за смену возьму 25 тысяч')])[0], 'money')

    def test_a_broken_camera_is_a_swap(self):self.assertEqual(facts._swap('FX3 в ремонте, беру FX6'), {'old': 'FX3', 'new': 'FX6'})

    def test_what_a_question_is_about(self):
        for text in ('куда ставить камеру на интервью, на уровень глаз?', 'что делать с шумной вентиляцией?', 'как снимать против солнца?'):self.assertTrue(answers.CRAFT.search(text), text)
        for text in ('где парковаться?', 'куда подъехать?', 'где снимаем?'):self.assertFalse(answers.CRAFT.search(text), text)
        self.assertIn('паспорт', answers._special('place', 'что нужно для входа?')[0])

    def test_a_weekday_after_the_old_day(self):
        self.assertEqual(dates_ru.after_move('на вторник', date(2027, 1, 12), date(2027, 1, 22)), date(2027, 1, 26));self.assertEqual(dates_ru.after_move('29 января', date(2027, 1, 12), date(2027, 1, 22)), date(2027, 1, 12))

    def test_parts_of_one_message(self):
        import agreements as a
        self.assertIn('репетиция', a._clause('Репетиция 20-го в 18:00, съёмка на следующий день в 12:00', '20-го', 'в 18:00'));self.assertNotIn('съёмка', a._clause('Репетиция 20-го в 18:00, съёмка на следующий день в 12:00', '20-го', 'в 18:00'))
        self.assertEqual(a._fuller('Бауманская 7', 'клиника на Бауманской 7, третий этаж'), 'Клиника, Бауманская 7, третий этаж');self.assertTrue(a.ONE_MORE.search('добавляем второй день'))
        self.assertEqual(facts._things('в список ещё два софтбокса и кольцевую')[0], {'name': 'софтбокса', 'qty': 2})

    def test_which_day_and_hour(self):
        from zoneinfo import ZoneInfo
        import agreements as a
        z = ZoneInfo('Europe/Moscow');row = lambda *texts:{'new': [{'id': i, 'text': t, 'sent_at': '2027-01-11T10:00:00+03:00', 'author_name': 'А', 'private': 0} for i, t in enumerate(texts)]}
        j = row('в среду в час дня снимаем', 'в эту или следующую?', 'в следующую, 20-го', 'ок');self.assertEqual(a._which(j, j['new'][0], 'в среду', z), date(2027, 1, 20))
        j = row('в среду снимаем', 'в эту или следующую?', 'в следующую');self.assertEqual(a._which(j, j['new'][0], 'в среду', z), date(2027, 1, 20))
        j = row('26 января, во сколько вам удобно?', 'После обеда, часа в три', 'Отлично, в 15:00 ждём вас');self.assertEqual(a._only_day(j, j['new'][2], z), date(2027, 1, 26))
        self.assertTrue(a._sum('в 12', 'беру 12 к за день, норм?'));self.assertFalse(a._sum('в 12', 'в 12 к метро'))
        self.assertEqual(dates_ru.before_noon('30 января сбор в 6:30, снимаем туман', '18:30'), '06:30');self.assertEqual(dates_ru.before_noon('сбор гостей в 6', '18:00'), '18:00')
        self.assertEqual(a._fuller('Лесная 14к2', 'Циклорама на Лесной 14к2'), 'Циклорама, Лесная 14к2')
        self.assertTrue(facts.MONEY.search('свет и я за 40'));self.assertFalse(facts.MONEY.search('доедем за 40 минут'))

    def test_a_lens_and_an_office(self):
        import agreements as a
        s = facts._swap('вместо 35 мм возьму 24-70');self.assertIn('35', s['old']);self.assertIn('24-70', s['new'])
        self.assertEqual(a._whose('офис', {'text': 'в нашем офисе', 'author_name': 'Алла'}), 'офис (пишет Алла)');self.assertEqual(a._whose('Лесная 5', {'text': 'у нас', 'author_name': 'Алла'}), 'Лесная 5')

    def test_a_day_in_other_words(self):
        from zoneinfo import ZoneInfo
        import agreements as a
        j = {'new': [{'id': i, 'text': t, 'sent_at': '2027-01-11T10:00:00+03:00'} for i, t in enumerate(('ну что, двадцать шестое?', 'двадцать шестое', 'и час?', 'двенадцать'))]}
        self.assertEqual(a._heard_day(j, '26-го', ZoneInfo('Europe/Moscow'))['id'], 1);self.assertIsNone(a._heard_day(j, '27-го', ZoneInfo('Europe/Moscow')))
        self.assertEqual(dates_ru.resolve_time('между 10 и 13'), ('10:00', '13:00'))
        self.assertEqual(a._tidy('обещают дождь, снимаем в студии на Ленина 8', ''), 'Студия, Ленина 8');self.assertEqual(a._tidy('у метро', '29-го сбор в 8 утра у метро, мотор сразу'), 'сбор у метро')
        self.assertFalse(facts.MONEY.search(facts.PHONE.sub('…', 'телефон 8 900 000 11 22')));self.assertEqual(knowledge.sayings('что делать с шумной вентиляцией?', ())[0]['id'], 'pr5')

    def test_morning_and_english(self):
        self.assertEqual(dates_ru.resolve_time('с 6 до 9 утра'), ('06:00', '09:00'));self.assertEqual(dates_ru.resolve_time('с 6 до 9 вечера'), ('18:00', '21:00'))
        self.assertEqual(dates_ru.resolve_date('shooting Feb 3', date(2027, 1, 11)), date(2027, 2, 3));self.assertEqual(dates_ru.resolve_date('3 March', date(2027, 1, 11)), date(2027, 3, 3))
        self.assertTrue(facts.ADD.search('захвати ещё один штатив'));self.assertTrue(facts._is_gear('штатив'))
        self.assertTrue(knowledge.exact('что делать с шумной вентиляцией?', knowledge.sayings('что делать с шумной вентиляцией?', ())[0]))

    def test_what_the_model_puts_in_the_wrong_field(self):
        import agreements as a
        from unittest import mock
        def run(items, *texts, events=()):
            rows = [{'id': i, 'text': t, 'sent_at': '2027-01-11T10:00:00+03:00', 'author_name': 'Зоя', 'author_tg': 1, 'private': 0, 'kind': 'text', 'thread_id': 0, 'reply_to': None} for i, t in enumerate(texts, 1)]
            job = {'chat': {'tz': 'Europe/Moscow', 'title': 'Часы'}, 'new': rows, 'old': [], 'events': list(events), 'cards': {}, 'used': set()}
            full = lambda x:{'action': 'create', 'ref': '', 'kind': 'shoot', 'title': 'Съёмка', 'day_words': '', 'time_words': '', 'place': '', 'format': '', 'agreed': True, 'message': 1, **x}
            with mock.patch.object(a.ai, 'ask_json', return_value={'items': [full(x) for x in items]}):return [(o['do'], o['values'].get('kind'), o['values'].get('day'), o['values'].get('start_time')) for o in a.read(job)]
        two = [{'kind': 'deadline', 'title': 'Монтаж', 'time_words': 'к 18-му'}, {'kind': 'deadline', 'title': 'Фото', 'time_words': 'к 20-му'}, {'kind': 'deadline', 'title': 'Фото', 'time_words': 'к 20-му', 'message': 2}]
        self.assertEqual(run(two, 'Кира, монтаж к 18-му, Петя, фото к 20-му', 'ок'), [('create', 'deadline', '2027-01-18', ''), ('create', 'deadline', '2027-01-20', '')])
        e = {'id': 'e', 'order_id': 'o', 'day': '2027-01-25', 'start_time': '11:00', 'end_time': '', 'place': '', 'format': '', 'kind': 'shoot', 'title': 'Съёмка', 'status': 'confirmed', 'tz': 'Europe/Moscow'}
        self.assertEqual(run([{'action': 'cancel', 'ref': 'E1', 'day_words': '1 февраля', 'time_words': 'в 11'}], '25-е отменяется, снимаем 1 февраля в то же время', events=[e])[0][:3:2], ('update', '2027-02-01'))
        self.assertEqual(run([{'action': 'cancel', 'ref': 'E1', 'day_words': '25-е'}], '25-е отменяется', events=[e]), [('cancel', None, None, None)])
        self.assertFalse(a._arrival('Да, начинаем в 14', 'Можно нам приехать к двум и начать в 14?'))

    def test_the_last_round(self):
        import agreements as a
        self.assertEqual(dates_ru.spoken_times('среда 20-е, пекарня освобождается в 10, закрыть надо к 16')[1], '16:00')
        for text, yes in (('мой день теперь 30', True), ('смена теперь 12 часов', False), ('съёмочный день будет 30 января', False)):self.assertEqual(bool(facts.MONEY.search(text)), yes, text)
        self.assertTrue(a._is_rate('мой день теперь 30'));self.assertIn('сапог', answers._special('gear', 'какая обувь?')[0]);self.assertTrue(answers.YESNO.search('там есть туалет?'))

    def test_to_write_is_an_ordinary_word(self):
        for text in ('до скольки пишем?', 'кто звук пишет?', 'во сколько запись?'):self.assertEqual(answers._special('when', text), [], text)
        q = 'как снять часы, чтобы не было бликов на стекле?';top = knowledge.sayings(q, ())[0];self.assertIn('палатк', top['text']);self.assertTrue(knowledge.exact(q, top))

    def test_technique_and_when(self):
        for text in ('что по технике, все заказали?', 'когда забирают технику?', 'какой адрес?'):self.assertEqual(answers._special('gear', text), [], text)
        self.assertTrue(answers.WHEN.search('когда забирают технику?'));self.assertFalse(answers.MOMENT.search('Денис камера, Руслан свет, Олег техника'));self.assertTrue(answers.MOMENT.search('технику заберу в восемь'))

    def test_how_many(self):
        from unittest import mock
        with mock.patch.object(answers, '_talk', side_effect=lambda c, o, stems, *a:stems[0]):
            p = answers._count(None, 'o', 'сколько у нас камер?');import re
            self.assertTrue(re.search(p, 'три камеры, одна сверху над столом'));self.assertFalse(re.search(p, 'денис камера'));self.assertEqual(answers._count(None, 'o', 'сколько стоит вся техника?'), '')

    def test_the_special_word_of_a_question(self):
        self.assertEqual(answers._special('place', 'где парковаться?'), ['парков|стоянк']);self.assertEqual(answers._special('place', 'где снимаем?'), [])


if __name__ == '__main__':unittest.main()
