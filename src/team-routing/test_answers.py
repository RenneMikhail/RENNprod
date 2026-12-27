import json, unittest
from unittest.mock import patch
import ai, answers, asks, bot, chats, core, dates_ru, people, worker
from test_asks import NOON
from test_chats import Base


class AnswersTests(Base):
    def setUp(self):
        super().setUp();self.press('ag:y:' + self.agreed()['id'], 2);self.say('Привет', user=70)
        with core.connect() as c:people.schema(c);asks.schema(c);people._set(c, 70, 'confirmed', ['dop'])
        worker.flush();self.sent.clear()

    def private(self, text='', ident=70, **extra):return self.update(message={'message_id': 900 + self.n, 'date': 1, 'chat': {'id': ident, 'type': 'private'}, 'from': {'id': ident, 'first_name': 'U'}, **({'text': text} if text else {}), **extra})
    def tap(self, data, ident):return self.update(callback_query={'id': 'q', 'from': {'id': ident}, 'data': data, 'message': {'message_id': 9, 'chat': {'id': ident, 'type': 'private'}}})['answer']
    def told(self, ident):worker.flush();return [p['text'] for m, p in self.sent if m == 'sendMessage' and p['chat_id'] == ident]

    def test_what_is_known_is_answered_from_the_calendar(self):
        self.private('Во сколько съёмка?');self.assertIn('12:00', self.told(70)[-1]);self.private('а где снимаем');self.assertIn('Китай-город', self.told(70)[-1])
        self.private('Кто на камере?');self.assertIn('оператор-постановщик', self.told(70)[-1].lower());self.assertEqual(self.told(2), [])

    def test_what_nobody_wrote_down_goes_to_the_manager_and_the_answer_comes_back(self):
        self.private('Когда оплата?');self.assertIn('Когда оплата?', self.told(2)[-1]);self.assertIn('Спросил у менеджера', self.told(70)[-1])
        n = self.rows('SELECT id FROM team_question')[0]['id'];self.assertEqual(self.tap(f'tq:a:{n}', 70), 'На этот вопрос уже ответили.')
        self.tap(f'tq:a:{n}', 2);self.private('В пятницу на карту', 2);self.assertIn('В пятницу на карту', self.told(70)[-1])

    def test_a_question_the_code_does_not_know_is_only_sorted_by_the_model(self):
        self.private('Мне на завтра форму одежды подобрать как?')
        with patch.object(ai, 'ask_json', return_value={'about': 'other'}):self.assertTrue(worker.question_next())
        self.assertIn('форму одежды', self.told(2)[-1])

    def test_a_stranger_learns_nothing(self):self.private('Где съёмка?', 555);self.assertNotIn('Китай', str(self.told(555)))

    def test_a_promise_is_asked_again_and_a_newer_card_does_not_eat_an_answer(self):
        def step(now=NOON):
            with core.connect() as c:asks.step(c, now)
        step();self.private('уточню у него и скину вечером');self.assertEqual(self.rows("SELECT status FROM shoot_ask WHERE question='dop.1'")[0]['status'], 'later')
        with core.connect() as c:c.execute("UPDATE shoot_ask SET asked_at='2000'")
        step();self.assertIn('Вы обещали', self.told(70)[-1]);self.private('две FX3');self.assertEqual(self.rows("SELECT answer FROM shoot_ask WHERE question='dop.1'")[0]['answer'], 'две FX3')

    def test_a_private_voice_answers_like_typed_words(self):
        with core.connect() as c:asks.step(c, NOON)
        self.private(voice={'file_id': 'v', 'duration': 2, 'file_size': 9})
        with patch.object(worker.config, 'get', side_effect=lambda k, *a:'http://x' if k == 'RENN_STT_URL' else (a[0] if a else '')), patch.object(worker.bot, 'download', return_value=b'v'), patch.object(ai, 'transcribe', return_value='две эф икс три'):self.assertTrue(worker.private_voice_next())
        self.assertEqual(self.rows("SELECT answer FROM shoot_ask WHERE question='dop.1'")[0]['answer'], 'две эф икс три')


class WordsTests(unittest.TestCase):
    def test_questions_are_told_from_answers(self):
        for t in ('Во сколько приезжать', 'где стоим?', 'Подскажите, кто на звуке'):self.assertTrue(answers.is_question(t), t)
        for t in ('Две FX3', 'когда-нибудь потом', 'Лесная 5, вход со двора'):self.assertFalse(answers.is_question(t), t)
        self.assertEqual([answers.about(t) for t in ('Во сколько приезжать?', 'когда оплата?', 'где лежат исходники?', 'кто не ответил?', 'какой свет заказали?')], ['when', 'bill', 'files', 'waiting', 'gear'])

    def test_time_said_in_words(self):self.assertEqual(dates_ru.spoken_times('начинаем в десять, дали до часу'), ('10:00', '13:00'))

if __name__ == '__main__':unittest.main()
