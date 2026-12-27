"""What is settled in passing, questions with ready answers, photos and advice from the knowledge base. Fake Telegram and fake model, no network."""
import json, unittest
from unittest.mock import patch
import ai, answers, chats, core, facts, knowledge, people, worker
from test_asks import AsksTests
from test_chats import GROUP

Base = type('Base', (AsksTests,), {n: None for n in dir(AsksTests) if n.startswith('test_')})  # its helpers without its tests
del AsksTests


class Settled(Base):
    def go(self, *talk):
        """talk: (who, name, text) in order."""
        for who, name, text in talk:self.say(text, user=who)
        worker.facts_next();worker.flush()
    def facts(self, kind):return self.rows('SELECT * FROM project_fact WHERE kind=?', kind)
    def card(self, words):return next((p for m, p in reversed(self.sent) if m == 'sendMessage' and words in p['text'] and p.get('reply_markup')), None)
    def test_money_needs_a_yes_of_the_other_and_of_the_manager(self):
        self.go((71, 'Кирилл', 'По деньгам давайте двадцать пять за смену, переработка три тысячи в час, нормально?'))
        self.assertFalse(self.facts('money'));self.go((2, 'Аня', 'Да, договорились'));f = self.facts('money')[0]
        self.assertEqual(f['status'], 'asked');card = self.card('о деньгах');self.assertIn('двадцать пять за смену', card['text']);self.assertEqual(card['chat_id'], 2)
        self.tap(f"pf:y:{f['id']}", 71);self.assertEqual(self.facts('money')[0]['status'], 'asked')
        self.tap(f"pf:y:{f['id']}", 2);self.assertEqual(self.facts('money')[0]['status'], 'yes')
    def test_a_price_without_the_word_rate(self):
        self.go((71, 'Сеня', 'за две ходки возьму 9 тысяч'), (2, 'Оля', 'хорошо'));self.assertEqual(len(self.facts('money')), 1)
    def test_small_talk_settles_nothing(self):
        self.go((71, 'Кирилл', 'Ставлю камеру на штатив, 3 минуты'), (2, 'Аня', 'да'), (71, 'Кирилл', 'Можно формат 16:9?'), (2, 'Аня', 'да, можно'), (71, 'Кирилл', 'Нужен ещё кофе'), (71, 'Кирилл', 'Премьера 1 марта в 12:00, до этого просмотр в 10:00'), (71, 'Кирилл', 'Не стирай карту пока'))
        self.assertEqual(self.rows('SELECT * FROM project_fact'), [])
    def test_erase_is_recorded_only_by_the_one_who_decides(self):
        self.go((71, 'Кирилл', 'Можно карту форматировать?'), (72, 'Паша', 'да'));self.assertEqual(self.facts('erase')[0]['status'], 'asked')
        self.go((71, 'Кирилл', 'Карты стираем? вторая тоже полная'), (2, 'Аня', 'да, стирай'))
        self.assertEqual(self.facts('erase')[1]['status'], 'yes');self.assertTrue(any('с обеих копий' in p['text'] and p['chat_id'] == 71 for m, p in self.sent if m == 'sendMessage'))
    def test_swap_and_addition_are_read_as_written(self):
        self.assertEqual(facts._swap('FX3 вторая занята, вместо нее FX9, норм?'), {'old': 'FX3', 'new': 'FX9'})
        self.assertEqual(facts._swap('могу дать FX6 вместо FX3'), {'old': 'FX3', 'new': 'FX6'})
        self.assertEqual(facts._swap('поменяйте пожалуйста Cooke S4 на Zeiss Supreme')['new'], 'Zeiss Supreme')
        self.assertIsNone(facts._swap('давайте чай вместо кофе'))
        self.assertEqual(facts._things('2 C-stand и вентилятор'), [{'name': 'C-stand', 'qty': 2}, {'name': 'вентилятор', 'qty': 1}])
    def test_quick_answer_later_and_photo(self):
        with core.connect() as c:n = c.execute("INSERT INTO shoot_ask(event_id,order_id,chat_id,question,tg_id,text,fills,asked_at) VALUES('x',?,1,'dop.5',99,'Свет?','',?)", (self.order(), core.now())).lastrowid
        with core.connect() as c:
            import asks
            self.assertEqual(asks.press(c, {'from': {'id': 99}, 'message': {'message_id': 1, 'text': 'Свет?', 'chat': {'id': 99}}, 'data': f'aq:q:{n}:0'}), 'Записал')
        self.assertEqual(self.rows('SELECT answer FROM shoot_ask WHERE id=?', n)[0]['answer'], 'Опишет гафер')
    def order(self):return self.rows('SELECT order_id FROM tg_chat WHERE chat_id=?', GROUP)[0]['order_id']
    def test_questions_fit_the_kind_of_shoot(self):
        ids = lambda f:{q['id'] for q in knowledge.questions({'dop', 'gaffer'}, 5, 'prep', {'camera_model', 'gear_list', 'light_plan'}, f)}
        self.assertNotIn('dop.8', ids('interview'));self.assertNotIn('gaffer.7', ids('podcast'))
        scope = knowledge.load('question_scope');every = {q['id'] for r in knowledge.names('roles') for q in knowledge.load('roles/' + r)['questions']};formats = set(knowledge.names('formats'))
        self.assertLessEqual(set(scope['only']) | set(scope['cover']) | set(scope['quick']), every);self.assertLessEqual({f for x in scope['only'].values() for f in x}, formats)
    def test_the_kind_is_read_from_the_title(self):
        for text, want in (('Съёмка рилсов', 'reels'), ('Интервью с врачом', 'interview'), ('Свадьба Ивановых', 'wedding'), ('Съёмка', None), ('Хлопоты', None), ('Клип группы', 'music_video')):
            with self.subTest(text):self.assertEqual(knowledge.format_of(text), want)
        self.assertLessEqual({f for f, _ in knowledge.load('format_words')['words']}, set(knowledge.names('formats')))
    def test_later_is_asked_again_twice_at_most(self):
        with core.connect() as c:people._set(c, 2, 'words')
        self.step()
        for day in range(4):
            q = self.rows("SELECT * FROM shoot_ask WHERE tg_id=70 AND question='dop.1'")[0]
            if q['status'] == 'asked':self.private('позже')
            with core.connect() as c:c.execute("UPDATE shoot_ask SET status='skipped' WHERE status='asked'");c.execute("UPDATE shoot_ask SET asked_at='2000'")
            self.step()
        q = self.rows("SELECT * FROM shoot_ask WHERE tg_id=70 AND question='dop.1'")[0];self.assertEqual((q['reminded'], q['status']), (2, 'skipped'))
    def test_advice_is_quoted_with_its_source(self):
        with patch.object(ai, 'ask_json', side_effect=[{'number': 1}, {'answers': True}]):x = answers.pick('Как поставить свет на интервью?', ['gaffer'])
        self.assertIn(x['text'], answers.wise(x));self.assertIn('📖', answers.wise(x))
        with patch.object(ai, 'ask_json', return_value={'number': 0}):self.assertIsNone(answers.pick('Как поставить свет на интервью?'))
        self.assertTrue(answers.CRAFT.search('Как правильно ставить петличку?'));self.assertFalse(answers.CRAFT.search('Как доехать до студии?'))


if __name__ == '__main__':unittest.main()
