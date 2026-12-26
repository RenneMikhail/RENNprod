import json, unittest
from datetime import datetime, timezone
import asks, chats, core, people, projects, worker
from test_chats import Base, GROUP

NOON = datetime(2099, 12, 20, 9, tzinfo=timezone.utc)  # 12:00 in Moscow; the shoot is on Monday the 28th


class AsksTests(Base):
    def setUp(self):
        super().setUp();self.press('ag:y:' + self.agreed()['id'], 2);self.say('Привет', user=70)
        with core.connect() as c:people.schema(c);asks.schema(c);people._set(c, 70, 'confirmed', ['dop'])
        worker.flush();self.sent.clear()

    def step(self, now=NOON):
        with core.connect() as c:asks.step(c, now)
        worker.flush()

    def questions(self, ident):return [p for m, p in self.sent if m == 'sendMessage' and p['chat_id'] == ident and 'aq:s' in str(p.get('reply_markup'))]
    def private(self, text, ident=70, **extra):return self.update(message={'message_id': 700 + self.n, 'date': 1, 'chat': {'id': ident, 'type': 'private'}, 'from': {'id': ident, 'first_name': 'U'}, 'text': text, **extra})
    def tap(self, data, ident=70):return self.update(callback_query={'id': 'q', 'from': {'id': ident}, 'data': data, 'message': {'message_id': 9, 'chat': {'id': ident, 'type': 'private'}}})['answer']

    def test_one_question_at_a_time_and_only_to_the_right_person(self):
        self.step();self.step();mine = self.questions(70);self.assertEqual(len(mine), 1);self.assertIn('На какие камеры', mine[0]['text'])
        self.assertFalse([1 for _, p in self.sent if p.get('chat_id') == GROUP]);self.assertFalse([p for p in self.questions(2) if 'камеры снимаем' in p['text']])
        self.private('Две FX6');self.step();self.assertIn('Какой режим записи', self.questions(70)[1]['text'])
        self.assertEqual(self.rows("SELECT answer FROM shoot_ask WHERE question='dop.1'")[0]['answer'], 'Две FX6')
        self.private('не знаю');self.assertEqual(self.rows("SELECT status FROM shoot_ask WHERE question='dop.2'")[0]['status'], 'skipped')

    def test_when_nothing_is_left_the_manager_gets_one_summary(self):
        with core.connect() as c:people._set(c, 2, 'words')  # the manager is busy, only the crew is asked
        self.step();self.private('Две FX6')
        for _ in range(9):
            self.step();q = self.rows("SELECT id FROM shoot_ask WHERE tg_id=70 AND status='asked'")
            if not q:break
            self.tap(f"aq:s:{q[0]['id']}")
            with core.connect() as c:c.execute("UPDATE shoot_ask SET asked_at='2000'")
        self.step();told = [p for m, p in self.sent if p.get('chat_id') == 2 and 'Две FX6' in p.get('text', '')];self.assertEqual(len(told), 1);self.assertIn('оператор-постановщик', told[0]['text'])
        self.assertIn('Две FX6', str(self.private('/answers', 2)));self.assertNotIn('FX6', str(self.private('/answers', 70)))

    def test_quiet_at_night_far_ahead_after_a_stop_and_after_a_cancel(self):
        self.step(NOON.replace(hour=22));self.step(NOON.replace(month=11));self.assertEqual(self.questions(70), [])
        self.step();n = self.rows('SELECT id FROM shoot_ask WHERE tg_id=70')[0]['id'];self.assertEqual(self.tap(f'aq:s:{n}', 2), 'Вопрос уже закрыт.')
        self.assertEqual(self.tap(f'aq:x:{n}'), 'Хорошо');self.step();self.assertEqual(len(self.questions(70)), 1)
        with core.connect() as c:c.execute("UPDATE calendar_event SET status='cancelled'")
        self.step();self.assertEqual(self.rows("SELECT * FROM shoot_ask WHERE status='asked'"), [])

    def test_no_more_than_a_few_a_day_and_nobody_without_a_role(self):
        with core.connect() as c:people._set(c, 70, 'asked', ['dop'])
        self.step();self.assertEqual(self.questions(70), [])
        with core.connect() as c:
            people._set(c, 70, 'confirmed', ['dop', 'director', 'sound', 'editor', 'location'])
            c.executemany("INSERT INTO shoot_ask(event_id,order_id,chat_id,question,tg_id,text,fills,status,asked_at) VALUES('x','x',1,?,70,'','','skipped','2100')", [(str(i),) for i in range(asks.PER_DAY)])
        self.step();self.assertEqual(self.questions(70), [])

    def test_the_size_of_the_footage_is_counted_and_an_unknown_mode_is_asked(self):
        for text, want in (('280 Мбит/с', 280), ('XAVC S-I 4K 25p', 250), ('4K 25p', None), ('BRAW 6K 25p', None), ('4к', None), ('140', 140)):
            with self.subTest(text):self.assertEqual(asks._mbps(text, 'Sony FX3'), want)
        self.step();self.private('Две FX3');self.step();self.private('BRAW 6K 25p');self.step();self.assertIn('Сколько Мбит/с', self.questions(70)[-1]['text'])
        self.private('100');said = str(self.private('/answers', 2));self.assertIn('на 2 кам.: около 108 ГБ', said)

    def test_words_for_a_newer_card_stay_with_the_card(self):
        self.step()
        with core.connect() as c:c.execute("INSERT INTO private_note(tg_id,message_id,chat_id,sent_at) VALUES(70,5,?,'2999')", (GROUP,));self.assertFalse(asks.typed(c, 70, {'text': 'в 14', 'message_id': 1}))
        with core.connect() as c:self.assertTrue(asks.typed(c, 70, {'text': 'две', 'message_id': 1, 'reply_to_message': {'message_id': 6}}))


if __name__ == '__main__':unittest.main()
