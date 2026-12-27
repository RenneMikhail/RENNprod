import json, unittest
import answers, chats, core, home, intake_delivery, knowledge, people, worker
from test_chats import Base


class HomeTests(Base):
    def private(self, text, ident=555, name='Сергей'):return self.update(message={'message_id': 900 + self.n, 'date': 1, 'chat': {'id': ident, 'type': 'private'}, 'from': {'id': ident, 'first_name': name}, 'text': text})
    def tap(self, data, ident=555):return self.update(callback_query={'id': 'q', 'from': {'id': ident, 'first_name': 'Сергей'}, 'data': data, 'message': {'message_id': 9, 'chat': {'id': ident, 'type': 'private'}}})['answer']
    def told(self, ident):worker.flush();return [p['text'] for m, p in self.sent if m == 'sendMessage' and p['chat_id'] == ident]
    def labels(self, ident):
        with core.connect() as c:return [b['text'] for row in home.menu(c, ident)['keyboard'] for b in row]

    def test_a_client_leaves_a_request_and_talks_to_the_manager(self):
        self.assertIn('С чем вы пришли', self.private('/start')['text']);self.private('Хочу ролик для кофейни, сколько стоит?');self.private('Москва');self.private('к февралю');self.assertIn('Заявка у менеджера', self.private('150 тысяч')['text'])
        p = json.loads(self.rows("SELECT payload FROM intake")[0]['payload']);self.assertEqual((p['city'], p['date'], p['budget']), ('Москва', 'к февралю', '150 тысяч'));self.assertEqual(self.labels(555), ['Мой заказ', 'Написать менеджеру'])
        ident = self.rows('SELECT id FROM intake')[0]['id'];self.update(callback_query={'id': 'q', 'from': {'id': 2}, 'data': f'intake:{ident}:new', 'message': {'message_id': 9, 'chat': {'id': 2, 'type': 'private'}}});self.assertIn('взял ваш заказ', self.told(555)[-1])
        self.private('А можно снять утром?');self.assertIn('А можно снять утром?', self.told(2)[-1]);n = self.rows('SELECT id FROM team_question')[0]['id'];self.tap(f'tq:a:{n}', 2);self.private('Да, с 8 утра', 2);self.assertIn('Да, с 8 утра', self.told(555)[-1])

    def test_three_letters_and_three_answers_make_a_questionnaire(self):
        self.tap('hm:crew');self.private('опр');worker.flush();keys = [b for row in self.sent[-1][1]['reply_markup']['inline_keyboard'] for b in row];self.assertEqual([b['text'] for b in keys], ['Оператор', 'Оператор-постановщик'])
        self.tap(keys[0]['callback_data']);self.tap('hm:c:0');self.assertIn('Готово', self.private('25к')['text'])
        p = json.loads(self.rows('SELECT profile FROM specialist WHERE telegram_id=555')[0]['profile']);self.assertEqual((p['roles'], p['city'], p['rate'], p['tasks']), (['camera'], 'Москва', 25000, ['shoot']));self.assertEqual(self.labels(555)[0], 'Мои съёмки')

    def test_the_menu_of_each_person(self):
        self.bind();self.assertIn('Заявки', self.labels(2));self.assertEqual(self.labels(555), ['Заказать съёмку', 'Я из команды'])
        with core.connect() as c:people.schema(c);people._set(c, 70, 'confirmed', ['rental']);people._set(c, 71, 'confirmed', ['editor'])
        self.assertIn('Выдача и возврат', self.labels(70));self.assertIn('Сроки', self.labels(71));self.assertNotIn('Заявки', self.labels(70) + self.labels(71))

    def test_my_shoots_come_from_the_calendar_and_open_cards_come_again(self):
        self.agreed();self.assertIn('Ещё не подтверждено', self.private('Мои съёмки', 2)['text']);self.assertIn('Карточек без ответа: 1', self.private('Ждут решения', 2)['text'])
        self.assertIn('съёмок нет', self.private('Мои съёмки')['text'])

    def test_a_busy_day_is_one_tap(self):
        with core.connect() as c:people.schema(c);people._set(c, 70, 'confirmed', ['dop'])
        day = self.private('Когда я занят', 70)['reply_markup']['inline_keyboard'][0][1]['callback_data'];self.assertEqual(self.tap(day, 70), 'Занят');self.assertEqual(len(self.rows('SELECT 1 FROM availability WHERE active=1')), 1);self.assertEqual(self.tap(day, 70), 'Свободен')
        self.assertEqual(self.rows('SELECT 1 FROM availability WHERE active=1'), [])

    def test_the_menu_works_in_the_middle_of_a_questionnaire(self):
        self.tap('hm:crew');self.private('гафер');worker.flush();self.tap('pr:y:');self.private('Мои съёмки');self.assertNotIn('Сколько берёте', str(self.private('Тверь')))


class RoleWords(unittest.TestCase):
    def test_how_people_write_a_profession(self):
        for text, want in {'рентал': ['rental'], 'опер': ['camera'], 'оператр': ['camera'], 'звукарь': ['sound'], 'снимаю и сам монтирую': ['camera', 'editor'], 'мантажер, еще цвет делаю': ['editor', 'colorist'], 'продюссер': ['producer'], 'флорист': [], 'бухгалтер': []}.items():
            with self.subTest(text):self.assertEqual(knowledge.roles_typed(text), want)

    def test_money_as_people_write_it(self):self.assertEqual([home._rate(t) for t in ('25к', '25 000', '30 тыс', '25000 руб', 'договоримся')], [25000, 25000, 30000, 25000, None])

if __name__ == '__main__':unittest.main()
