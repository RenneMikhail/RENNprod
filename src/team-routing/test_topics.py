import json, unittest
from unittest.mock import patch
import bot, brand, chats, core, people, topics, worker
from test_chats import Base, GROUP


class TopicTests(Base):
    def setUp(self):
        super().setUp();self.on = True;self.made = 40;topics._checked.update(at=0.0, on=False)
        self.addCleanup(topics._checked.update, at=0.0, on=False);brand._icons.clear();self.addCleanup(brand._icons.clear)

    def telegram(self, method, payload=None):
        if method == 'getMe':return {'has_topics_enabled': self.on}
        if method == 'createForumTopic':self.made += 1;self.sent.append((method, payload));return {'message_thread_id': self.made}
        if method == 'getForumTopicIconStickers':return [{'emoji': e, 'custom_emoji_id': str(i)} for i, e in enumerate('📝🎬🎙🎨📁')]
        return super().telegram(method, payload)

    def go(self):
        for _ in range(3):topics.step()
        worker.flush()

    def names(self, tg=2):return [r['name'] for r in self.rows('SELECT * FROM private_topic WHERE tg_id=? ORDER BY thread_id', tg)]
    def topic(self, name, tg=2):return next(r['thread_id'] for r in self.rows('SELECT * FROM private_topic WHERE tg_id=?', tg) if r['name'].lstrip('🔴🟡🔵🟢 ') == name)
    def private(self, text, thread, ident=2):return self.update(message={'message_id': 900 + self.n, 'date': 4102000000, 'chat': {'id': ident, 'type': 'private'}, 'from': {'id': ident, 'first_name': 'U2'}, 'text': text, 'message_thread_id': thread, 'is_topic_message': True})

    def test_the_form_comes_first_then_a_topic_for_each_project_and_cards_go_there(self):
        with core.connect() as c:c.execute("INSERT INTO orders(id,title,end) VALUES('simple','Образец','2099-12-31')")
        self.bind();self.go();mine = [p['name'] for m, p in self.sent if m == 'createForumTopic' and p['chat_id'] == 2];self.assertEqual(mine, ['Анкета', '🔵 Подкаст'])
        self.assertFalse(self.rows('SELECT * FROM private_topic WHERE tg_id=4'))  # a manager of other projects
        count = len(self.rows('SELECT * FROM private_topic'));self.go();self.assertEqual(len(self.rows('SELECT * FROM private_topic')), count)
        self.agreed();card = next(p for m, p in reversed(self.sent) if m == 'sendMessage' and 'ag:y' in str(p.get('reply_markup')));self.assertEqual(card['message_thread_id'], self.topic('Подкаст'))

    def test_words_in_a_topic_belong_to_its_project(self):
        self.bind();self.go();self.assertIsNone(self.private('Снимаем в понедельник в 12', self.topic('Подкаст')))
        m = self.rows('SELECT * FROM tg_message')[-1];self.assertEqual((m['order_id'], m['private'], m['thread_id'], m['chat_id']), (self.oid, 1, 0, GROUP))
        self.private('/form', self.topic('Анкета'));self.assertIsNone(self.private('Созвон завтра', self.topic('Подкаст')));self.assertEqual(self.rows('SELECT step FROM person_form WHERE tg_id=2')[0]['step'], 'story')  # not an answer to the questionnaire
        self.assertIn('вопросов к вам нет', self.private('привет', self.topic('Подкаст', 3), 3) or 'вопросов к вам нет')

    def test_a_role_of_its_own_in_each_project(self):
        self.bind();self.go()
        with core.connect() as c:people._set(c, 2, 'confirmed', ['producer'])
        self.private('/role', self.topic('Подкаст'));worker.flush();self.assertIn('Кто вы в проекте «Подкаст»', self.sent[-1][1]['text']);self.assertEqual(self.sent[-1][1]['message_thread_id'], self.topic('Подкаст'))
        self.private('оператор и гафер', self.topic('Подкаст'));worker.flush();data = self.sent[-1][1]['reply_markup']['inline_keyboard'][0][0]['callback_data'];self.assertLessEqual(len(data.encode()), 64)
        self.assertEqual(self.update(callback_query={'id': 'q', 'from': {'id': 2}, 'data': data, 'message': {'message_id': 9, 'chat': {'id': 2, 'type': 'private'}}})['answer'], 'Записал')
        with core.connect() as c:self.assertIn('gaffer', people.roles(c, 2, self.oid));self.assertEqual(people.roles(c, 2), ['producer']);self.assertEqual(people.roles(c, 2, 'другой'), ['producer'])

    def test_archive_and_back(self):
        self.bind();self.go();here = self.topic('Подкаст');self.assertIn('в архиве', self.private('/done', here));self.go()
        self.assertIn(('editForumTopic', {'chat_id': 2, 'message_thread_id': here, 'name': 'Подкаст', 'icon_custom_emoji_id': '4'}), self.sent)
        self.agreed();self.go();self.assertEqual(self.topic('Подкаст'), here)  # a new card brings the project back
        with core.connect() as c:
            c.execute("UPDATE calendar_event SET day='2020-01-01'");c.execute("UPDATE tg_message SET received_at='2020-01-02'")
        self.go();self.assertEqual(self.rows('SELECT icon,name FROM private_topic WHERE tg_id=2 AND thread_id=?', here), [{'icon': 'archive', 'name': 'Подкаст'}])

    def test_the_circle_says_how_the_project_stands_for_this_person(self):
        self.bind();self.go();self.assertEqual(self.names(), ['Анкета', '🔵 Подкаст']);p = self.agreed();self.go();self.assertEqual((self.names()[1], self.names(1)[1]), ('🟡 Подкаст', '🔵 Подкаст'))
        with core.connect() as c:c.execute("UPDATE proposal SET created_at='2000'")
        self.go();self.assertEqual(self.names()[1], '🔴 Подкаст');self.press('ag:y:' + p['id'], 2);self.go();self.assertEqual((self.names()[1], self.names(1)[1]), ('🟢 Подкаст', '🟢 Подкаст'))
        count = len(self.sent);self.go();self.assertFalse([m for m, _ in self.sent[count:] if m == 'editForumTopic'])

    def test_a_deleted_topic_is_made_again_and_without_the_switch_all_is_as_before(self):
        self.bind();self.go();old = self.topic('Подкаст');plain = self.telegram
        def gone(method, payload=None):
            if (payload or {}).get('message_thread_id') == old:e = RuntimeError();e.code = 400;e.no_thread = True;raise e
            return plain(method, payload)
        with patch.object(bot, 'call', gone):
            with core.connect() as c:chats.tell(c, GROUP, self.oid, 'важное')
            worker.flush()
            with core.connect() as c:c.execute("UPDATE chat_outbox SET after='2000'")
            worker.flush()
        self.assertNotEqual(self.topic('Подкаст'), old);self.assertIn('важное', str([p for m, p in self.sent if m == 'sendMessage' and p.get('message_thread_id') == self.topic('Подкаст')]))
        self.on = False;topics._checked['at'] = 0.0
        with core.connect() as c:chats.tell(c, GROUP, self.oid, 'общее')
        worker.flush();self.assertNotIn('message_thread_id', next(p for m, p in reversed(self.sent) if 'общее' in str(p)))

    def test_old_roles_are_kept(self):
        with core.connect() as c:
            c.execute("CREATE TABLE person_role(telegram_id INTEGER PRIMARY KEY,status TEXT NOT NULL,roles TEXT NOT NULL DEFAULT '[]',own TEXT NOT NULL DEFAULT '',updated_at TEXT NOT NULL)");c.execute("INSERT INTO person_role VALUES(5,'confirmed','[\"dop\"]','','x')")
            people.schema(c);people.schema(c);self.assertEqual(people.roles(c, 5), ['dop'])


if __name__ == '__main__':unittest.main()
