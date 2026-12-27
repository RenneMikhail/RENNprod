import re, unittest
import answers, asks, bot, chats, core, home, people, team, topics, worker
from test_topics import TopicTests as Topics


class TeamTests(Topics):
    def setUp(self):
        super().setUp()
        with core.connect() as c:c.execute("INSERT OR REPLACE INTO bot_meta VALUES('username','bot')") if c.execute("SELECT 1 FROM sqlite_master WHERE name='bot_meta'").fetchone() else (c.execute('CREATE TABLE bot_meta(key TEXT PRIMARY KEY,value TEXT)'), c.execute("INSERT INTO bot_meta VALUES('username','bot')"))

    def tap(self, data, ident=2):return self.update(callback_query={'id': 'q', 'from': {'id': ident, 'first_name': f'U{ident}'}, 'data': data, 'message': {'message_id': 9, 'chat': {'id': ident, 'type': 'private'}}})['answer']
    def write(self, ident, text=None, thread=None, **more):
        m = {'message_id': 900 + self.n, 'date': 4102000000, 'chat': {'id': ident, 'type': 'private'}, 'from': {'id': ident, 'first_name': f'U{ident}'}, **more, **({'text': text} if text else {}), **({'message_thread_id': thread, 'is_topic_message': True} if thread else {})}
        return self.update(message=m)
    def told(self, ident, since=0):self.go();return [p.get('text', m) for m, p in self.sent[since:] if m in ('sendMessage', 'copyMessage') and p['chat_id'] == ident]

    def project(self, name, look='shoot'):
        self.tap('tm:new');self.tap('tm:k:' + look);self.assertIn('создан', self.write(2, name));self.go();return self.rows('SELECT id FROM orders WHERE title=?', name)[0]['id']
    def link(self, order, role='editor'):
        self.assertEqual(self.tap(f'tm:r:{order}:{role}'), 'Ссылка готова');return re.search(r'start=(\S+)', self.told(2)[-1])[1]
    def join(self, order, ident, role='editor'):
        said = self.write(ident, '/start ' + self.link(order, role));self.go();return said

    def test_each_person_sees_only_the_project_of_the_link(self):
        one, two = self.project('Клип', 'edit'), self.project('Клиника');self.assertIn('роль: монтаж', self.join(one, 70));self.join(two, 71, 'camera')
        self.assertEqual(self.names(70), ['Анкета', '🔵 Клип']);self.assertEqual(self.names(71), ['Анкета', '🔵 Клиника']);self.assertEqual({r['icon'] for r in self.rows('SELECT icon FROM private_topic WHERE order_id=?', one)}, {'edit'})
        with core.connect() as c:
            self.assertEqual(answers._orders(c, 70, None), [one]);self.assertIsNone(chats._principal(c, 70));self.assertFalse(chats.can_confirm(c, 70, one))
        self.assertFalse([1 for t in self.told(70) if 'Клиника' in t]);self.assertFalse(self.rows('SELECT 1 FROM private_topic WHERE tg_id=4 AND order_id IN (?,?)', one, two))

    def test_a_link_works_once_and_only_a_manager_makes_it(self):
        one = self.project('Клип');code = self.link(one);self.assertIn('Вы ведёте', self.write(2, '/start ' + code));self.write(70, '/start ' + code);self.assertIn('не действует', self.write(71, '/start ' + code))
        for data in (f'tm:i:{one}', f'tm:r:{one}:editor', f'tm:l:{one}', f'tm:x:{one}:70'):self.assertIn('менеджер', self.tap(data, 70));self.assertIn('менеджер', self.tap(data, 4))
        self.assertIn('владелец или менеджер', self.write(70, '/new'));old = self.link(one)
        with core.connect() as c:c.execute('UPDATE project_invite SET expires=1 WHERE used=0')
        self.assertIn('не действует', self.write(72, '/start ' + old))

    def test_words_and_files_reach_the_others_and_nobody_else(self):
        one, two = self.project('Клип'), self.project('Клиника');self.join(one, 70);self.join(one, 71, 'camera');self.join(two, 72);n = len(self.sent)
        self.assertIsNone(self.write(70, 'Черновик пришлю вечером', self.topic('Клип', 70)))
        self.assertIn('U70, монтаж', self.told(71, n)[-1]);self.assertIn('Черновик пришлю вечером', self.told(2, n)[-1]);self.assertEqual(self.told(72, n), []);self.assertEqual(self.told(70, n), [])
        here = next(p for m, p in reversed(self.sent) if m == 'sendMessage' and p['chat_id'] == 71);self.assertEqual(here['message_thread_id'], self.topic('Клип', 71))
        n = len(self.sent);self.assertIsNone(self.write(71, None, self.topic('Клип', 71), voice={'file_id': 'v', 'duration': 3}));self.assertEqual(self.told(70, n)[-1], 'copyMessage')
        n = len(self.sent);self.assertIsNone(self.write(71, None, self.topic('Клип', 71), photo=[{'file_id': 'p'}]));self.assertEqual(self.told(70, n)[-1], 'copyMessage')
        self.assertEqual([(m['kind'], m['stt']) for m in self.rows('SELECT * FROM tg_message WHERE order_id=? AND tg_message_id>0', one)], [('text', ''), ('voice', 'queued'), ('photo', '')])
        self.assertFalse([p for _, p in self.sent if (p or {}).get('chat_id', 0) <= chats.ROOM])

    def test_an_agreement_in_the_topic_becomes_an_event_and_a_known_question_is_answered_at_once(self):
        one = self.project('Клип');self.join(one, 70);self.write(2, 'Снимаем в понедельник в 12', self.topic('Клип'));self.analyze({'day_words': 'в понедельник', 'time_words': 'в 12'})
        p = self.rows("SELECT * FROM proposal WHERE status='pending'")[0];self.assertEqual((p['order_id'], p['to_chat']), (one, 2));self.tap('ag:y:' + p['id']);self.go();n = len(self.sent)
        self.assertIsNone(self.write(70, 'Во сколько снимаем?', self.topic('Клип', 70)));self.assertIn('12:00', self.told(70, n)[-1]);self.assertEqual(self.told(2, n), [])
        q = self.rows('SELECT id FROM team_question')[0]['id'];self.assertEqual(self.tap(f'tm:s:{q}', 70), 'Отправил всем');self.assertIn('Во сколько снимаем?', self.told(2, n)[-1]);self.assertEqual(self.tap(f'tm:s:{q}', 70), 'Уже отправлено.')

    def test_a_removed_person_hears_and_asks_nothing_more(self):
        one = self.project('Клип');self.join(one, 70);old = self.topic('Клип', 70);self.write(70, 'Привет всем', old);self.go();self.assertEqual(self.tap(f'tm:x:{one}:70'), 'Убрал из проекта');self.go()
        self.assertEqual(self.names(70), ['Анкета']);n = len(self.sent);self.write(2, 'Секрет', self.topic('Клип'));self.write(70, 'Во сколько снимаем?', old);self.assertNotIn('Секрет', str(self.told(70, n)))
        with core.connect() as c:self.assertEqual(answers._orders(c, 70, None), [])

    def test_a_group_takes_the_place_of_the_room_and_keeps_the_people(self):
        one = self.project('Клип');self.join(one, 70);self.assertEqual(self.press('ag:b:' + one, 2), 'Готово');self.go()
        with core.connect() as c:self.assertIsNone(team.room(c, one));self.assertIn(70, topics._members(c, one));self.assertEqual(asks._crew(c, chats.chat_row(c, -1001))[0][70], ['editor'])

    def test_the_menu_of_a_topic_has_the_buttons(self):
        one = self.project('Клип');self.assertIn('tm:i:' + one, str(self.write(2, 'Ещё', self.topic('Клип'))));self.assertIn('tm:new', str(self.write(2, 'Ещё')));self.join(one, 70);self.assertNotIn('tm:', str(self.write(70, 'Ещё', self.topic('Клип', 70))))
        self.tap('tm:l:' + one);self.assertIn('U70', self.told(2)[-1]);self.assertLessEqual(len(f'tm:x:{one}:{10**11}'.encode()), 64)


for name in [n for n in dir(Topics) if n.startswith('test_')]:setattr(TeamTests, name, None)
del Topics

if __name__ == '__main__':unittest.main()
