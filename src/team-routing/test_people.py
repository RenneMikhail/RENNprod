import json, unittest
from unittest.mock import patch
import ai, auth, bot, core, people, worker
from test_chats import Base


class PeopleTests(Base):
    def come(self):
        with core.connect() as c:people.start(c, 70)
    def private(self, text, ident=70):return self.update(message={'message_id': 300 + self.n, 'date': 1, 'chat': {'id': ident, 'type': 'private'}, 'from': {'id': ident, 'first_name': 'Вера'}, 'text': text})
    def tap(self, data, ident=70):return self.update(callback_query={'id': 'q', 'from': {'id': ident}, 'data': data, 'message': {'message_id': 9, 'chat': {'id': ident, 'type': 'private'}}})['answer']
    def look(self, **profile):
        with patch.object(bot, 'call', lambda m, p=None:profile if m == 'getChat' else self.telegram(m, p)):worker.person_next();worker.flush()
        return self.sent[-1][1]
    def status(self):return self.rows('SELECT status,roles,own FROM person_role WHERE telegram_id=70')[0]

    def test_an_invited_person_is_offered_the_role_from_the_profile(self):
        code = auth.create_invite(self.owner, 'employee', [])['code'];self.assertIn('Приглашение принято', self.private('/start ' + code)['text'])
        ask = self.look(first_name='Вера', bio='Оператор-постановщик. Москва');self.assertEqual(ask['chat_id'], 70);self.assertIn('Вы оператор-постановщик, верно?', ask['text']);self.assertIn('описанию вашего профиля', ask['text'])
        self.assertEqual(json.loads(self.rows('SELECT profile FROM specialist WHERE telegram_id=70')[0]['profile']).get('roles'), None)  # nothing before the yes
        self.assertEqual(self.tap('pr:y'), 'Записал');self.assertEqual(json.loads(self.rows('SELECT profile FROM specialist WHERE telegram_id=70')[0]['profile'])['roles'], ['camera'])
        self.assertIn('устарел', self.tap('pr:y'))
        self.bind();self.say('Привет', user=70);self.say('/roles', user=2);self.assertIn('оператор-постановщик. исполнитель', self.rows('SELECT payload FROM chat_outbox ORDER BY id DESC LIMIT 1')[0]['payload'])
        self.assertIn('U70 (оператор-постановщик)', self.analyze().call_args[0][1])

    def test_own_words_known_and_unknown(self):
        self.come();self.assertIn('Чем вы занимаетесь', self.look(first_name='Вера')['text']);self.private('я гафер');worker.flush();self.assertIn('Вы гафер, верно?', self.sent[-1][1]['text'])
        self.assertEqual(self.tap('pr:n'), 'Жду ваш ответ');self.private('кормлю всю группу')
        with patch.object(ai, 'ask_json', return_value={'roles': []}):worker.person_next();worker.flush()
        self.assertIn('Запишу вашими словами: «кормлю всю группу»', self.sent[-1][1]['text']);self.tap('pr:y');self.assertEqual(self.status(), {'status': 'confirmed', 'roles': '[]', 'own': 'кормлю всю группу'})
        self.assertIn('Анкет', str(self.private('просто текст')))  # after the answer the chat works as before

    def test_somebody_elses_role_is_not_taken(self):
        self.assertEqual(people._roles_in('жена продюсера'), []);self.assertEqual(people._roles_in('продюсер'), ['producer'])

    def test_the_signature_in_the_group_comes_first(self):
        self.bind();self.say('Привет', user=70, sender_tag='stylist');self.come();self.assertIn('подписи в группе', self.look(first_name='Вера', bio='Монтажёр')['text'])

    def test_a_newer_question_about_the_shoot_is_not_taken_for_a_role(self):
        self.come();self.look(first_name='Вера')
        with core.connect() as c:c.execute("INSERT INTO private_note(tg_id,message_id,chat_id,sent_at) VALUES(70,5,-1,'2999-01-01T00:00:00+00:00')");self.assertFalse(people.typed(c, 70, 'я гафер'))


if __name__ == '__main__':unittest.main()
