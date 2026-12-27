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
        self.assertEqual(a._fuller('Бауманская 7', 'клиника на Бауманской 7, третий этаж'), 'Бауманская 7, третий этаж');self.assertTrue(a.ONE_MORE.search('добавляем второй день'))
        self.assertEqual(facts._things('в список ещё два софтбокса и кольцевую')[0], {'name': 'софтбокса', 'qty': 2})

    def test_the_special_word_of_a_question(self):
        self.assertEqual(answers._special('place', 'где парковаться?'), ['парков|стоянк']);self.assertEqual(answers._special('place', 'где снимаем?'), [])


if __name__ == '__main__':unittest.main()
