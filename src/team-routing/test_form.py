import json, unittest
from unittest.mock import patch
import ai, chats, core, form, home, knowledge, people, worker
from test_chats import Base

STORY = 'Снимаю интервью и репортажи на свою Sony, сам монтирую в DaVinci, учусь красить. Живу в Твери, 25 тысяч за смену'


class Reading(unittest.TestCase):
    def test_the_grid_repeats_nothing_and_every_name_fits_a_button(self):
        rows = [s for r in form._data()['roles'].values() for s in r];names = [s['name'] for s in rows];ids = [s['id'] for s in rows]
        self.assertEqual(len(set(names)), len(names));self.assertEqual(len(set(ids)), len(ids));self.assertLessEqual(max(map(len, names)), 48);self.assertEqual(set(form._data()['roles']), set(knowledge.names('roles')) - {'client'})
        for r, have in form._data()['roles'].items():self.assertTrue(all(s['id'].startswith(r + '.') and s['words'] for s in have));self.assertLessEqual(len(f'fm:t:{have[-1]["id"]}'.encode()), 64);self.assertTrue(r in form._data()['ask'] or form._dept(r) in form._data()['ask'], r)

    def test_a_story_gives_professions_skills_and_levels(self):
        got = form.read(STORY);self.assertEqual((got['camera']['camera.1'], got['camera']['camera.2'], got['editor']['editor.9']), (3, 3, 3));self.assertIn('colorist', got);self.assertNotIn('editor.1', got['editor'])
        self.assertNotIn('camera', form.read('Я гафер, камеру не снимаю и оператором не работаю'));self.assertEqual(form.read('Помогаю ставить хлопушку, ассистент'), {'ac2': {'ac2.1': 2}});self.assertEqual(form.read('флорист'), {})

    def test_money(self):
        self.assertEqual(form.read('Раньше был администратором, сейчас монтирую'), {'editor': {}})
        for text, want in {'25к за смену': (25000, 'RUB', 'shift12'), '300 евро за ролик': (300, 'EUR', 'task'), '2 500 в час': (2500, 'RUB', 'hour'), '40 тысяч': (40000, 'RUB', ''), 'как договоримся': None}.items():
            with self.subTest(text):self.assertEqual(form.money(text), want)
        d = {};form._facts(d, 'снимаю в 4к, 6к и 60 кадров');self.assertEqual(d, {});form._facts(d, 'работы vimeo.com/anna, беру 200 евро за смену');self.assertEqual((d['rate'], d['currency'], d['portfolio']), (200, 'EUR', 'https://vimeo.com/anna'))

    def test_the_model_cannot_add_what_was_not_said(self):
        answers = [{'items': [{'id': 'camera', 'quote': 'Снимаю интервью'}, {'id': 'gaffer', 'quote': 'ставлю свет'}, {'id': 'fpv', 'quote': 'дрон'}], 'city': 'Казань'}, {'items': [{'id': 'camera.1', 'quote': 'Снимаю интервью'}, {'id': 'camera.3', 'quote': 'стабилизатор'}]}]
        with patch.object(ai, 'ask_json', side_effect=answers):got, city = form.understand('Снимаю интервью, на дрон не снимаю')
        self.assertEqual((got, city), ({'camera': {'camera.1': 3}}, ''))


    def test_a_stopped_speech_server_is_started_once_in_ten_minutes(self):
        with patch('config.get', side_effect=lambda k, d='':{'RENN_STT_URL': 'http://127.0.0.1:1/x', 'RENN_STT_START': '/tmp/start.sh'}.get(k, d)), patch.object(ai, '_woken', 0.0), patch.object(ai.subprocess, 'Popen') as run:
            for _ in range(2):self.assertRaises(ai.Unavailable, ai.transcribe, b'x', 'a.ogg')
            self.assertEqual(run.call_count, 1);self.assertEqual(run.call_args[0][0], ['/bin/bash', '/tmp/start.sh'])


class FormTests(Base):
    def private(self, text, ident=555, **more):return self.update(message={'message_id': 900 + self.n, 'date': 1, 'chat': {'id': ident, 'type': 'private'}, 'from': {'id': ident, 'first_name': 'Анна', 'username': 'anna_light'}, 'text': text, **more})
    def tap(self, data, ident=555):return self.update(callback_query={'id': 'q', 'from': {'id': ident, 'first_name': 'Анна', 'username': 'anna_light'}, 'data': data, 'message': {'message_id': 9, 'chat': {'id': ident, 'type': 'private'}}})['answer']
    def last(self, ident=555):worker.flush();return next(p for m, p in reversed(self.sent) if m in ('sendMessage', 'editMessageText') and p['chat_id'] == ident)
    def buttons(self):return {b['text']: b['callback_data'] for row in self.last()['reply_markup']['inline_keyboard'] for b in row}
    def read(self):
        with patch.object(form, 'understand', side_effect=ai.Unavailable('off')):self.assertTrue(worker.form_next())
    def profile(self):r = self.rows('SELECT * FROM specialist WHERE telegram_id=555')[0];return r, json.loads(r['profile'])

    def test_from_a_story_to_a_saved_questionnaire(self):
        self.tap('hm:crew');self.assertIn('Расскажите о себе', self.last()['text']);self.assertIsNone(self.private(STORY));self.read()
        text = self.last()['text'];self.assertIn('Оператор', text);self.assertIn('Монтажёр', text);self.assertEqual(self.rows('SELECT * FROM specialist'), [])
        self.tap('fm:r:camera');self.assertIn('✅ Интервью и говорящая голова', self.buttons());self.tap('fm:t:camera.1');self.assertIn('🤝 Интервью и говорящая голова', self.buttons());self.tap('fm:t:camera.1');self.tap('fm:t:camera.1');self.assertIn('Интервью и говорящая голова', self.buttons())
        self.private('снимаю бумажным самолётиком');self.assertIn('бумажным самолётиком', self.last()['text']);self.tap('fm:g');self.tap('fm:ok')
        self.assertIn('Сколько роликов в неделю', self.last()['text'])  # the camera and the price were in the story
        self.private('3 ролика по минуте');self.assertIn('городе', self.last()['text']);self.private('Тверь');self.tap('fm:v:1');self.assertIn('ссылку', self.last()['text']);self.private('без ссылки');self.assertIn('Нужна ссылка', self.last()['text']);self.tap('fm:skip')
        self.assertIn('@anna_light', self.buttons());self.private('Анна Свет');self.assertIn('25 000 ₽ за смену', self.last()['text']);self.assertEqual(self.tap('fm:save'), 'Сохранил')
        self.assertIn('Анна Свет, №1', self.last()['text']);row, p = self.profile();self.assertNotIn(row['id'], self.last()['text'])
        self.assertEqual((row['name'], row['verified'], p['city'], p['mobility'], p['rate'], p['rate_unit'], p['roles'], p['tasks']), ('Анна Свет', 0, 'Тверь', 'travel', 25000, 'shift12', ['camera', 'editor'], ['edit', 'shoot']))
        with core.connect() as c:self.assertEqual(people.roles(c, 555)[:2], ['camera', 'editor'])
        self.assertIn('Анна Свет, №1', self.private('Обо мне')['text']);self.assertIn('уже сохранена', self.tap('fm:save'))

    def test_back_and_menu_are_on_every_question_and_the_draft_waits(self):
        self.tap('hm:crew');self.private('гафер');self.read();self.tap('fm:ok');seen = []
        for _ in range(9):
            b = self.buttons();seen.append(self.last()['text']);self.assertIn('fm:b', b.values());self.assertIn('fm:m', b.values())
            if 'fm:save' in b.values():break
            self.tap('fm:v:0' if 'fm:v:0' in b.values() else 'fm:skip')
        self.assertEqual(len(set(seen)), len(seen))
        for want in reversed(seen[:-1]):self.tap('fm:b');self.assertEqual(self.last()['text'], want)
        self.tap('fm:b');self.assertIn('Вот что я понял', self.last()['text']);self.tap('fm:m');self.assertIn('keyboard', self.last()['reply_markup']);self.private('просто слова');self.assertFalse(self.rows("SELECT 1 FROM person_form WHERE step='thinking'"))
        self.tap('fm:go');self.assertIn('Гафер', self.last()['text'])

    def test_only_buttons_and_several_professions(self):
        self.tap('hm:crew');self.tap('fm:add');self.tap('fm:d:camera');self.tap('fm:a:dop');self.tap('fm:t:dop.3');self.tap('fm:g');self.tap('fm:add');self.tap('fm:d:post');self.tap('fm:a:colorist');self.tap('fm:g');self.assertIn('Колорист · 0', self.buttons());self.tap('fm:x:colorist');self.assertNotIn('Колорист · 0', self.buttons())

    def test_one_line_is_changed_alone_and_skills_changed_later_are_checked_again(self):
        self.test_from_a_story_to_a_saved_questionnaire()
        with core.connect() as c:c.execute('UPDATE specialist SET verified=1')
        self.tap('fm:e:city');self.private('Казань');row, p = self.profile();self.assertEqual((p['city'], row['verified'], p['rate']), ('Казань', 1, 25000));self.tap('fm:e:rate');self.tap('fm:b');self.assertEqual(self.profile()[1]['rate'], 25000)
        self.tap('fm:e:grid');self.tap('fm:r:editor');self.tap('fm:t:editor.1');self.tap('fm:g');self.tap('fm:ok');row, p = self.profile();self.assertEqual((row['verified'], p['grid']['editor']['editor.1'], p['city']), (0, 3, 'Казань'))

    def test_an_old_questionnaire_becomes_a_grid(self):
        with core.connect() as c:c.execute("INSERT INTO specialist(id,name,profile,telegram_id,created_at) VALUES('old','Вера',?,555,'2000')", (json.dumps({'name': 'Вера', 'roles': ['camera', 'gaffer'], 'city': 'Москва', 'rate': 10000, 'email': 'a@b.c'}),))
        text = self.private('Обо мне')['text'];self.assertIn('Вера, №', text);self.assertIn('Гафер', text);self.tap('fm:e:grid');self.tap('fm:t:gaffer.1');self.tap('fm:g');self.tap('fm:ok');row, p = self.profile();self.assertEqual((row['id'], p['email'], p['grid']['gaffer'], p['rate']), ('old', 'a@b.c', {'gaffer.1': 3}, 10000))

    def test_a_story_replaces_professions_of_the_old_questionnaire(self):
        with core.connect() as c:c.execute("INSERT INTO specialist(id,name,profile,telegram_id,created_at) VALUES('old','Вера',?,555,'2000')", (json.dumps({'name': 'Вера', 'roles': ['camera', 'gaffer', 'fpv', 'manager'], 'city': 'Москва', 'rate': 10000}),))
        self.tap('fm:go');self.assertIn('Расскажите о себе', self.last()['text']);self.tap('fm:add');self.tap('fm:a:gaffer');self.tap('fm:g');self.private('монтирую в давинчи и снимаю интервью оператором');self.read()
        self.assertEqual(set(json.loads(self.rows('SELECT data FROM person_form')[0]['data'])['grid']), {'camera', 'editor', 'gaffer'})

    def test_buttons_of_the_menu_are_not_a_name_and_a_city(self):
        with core.connect() as c:c.execute("INSERT INTO specialist(id,name,profile,telegram_id,created_at) VALUES('old','Предложения',?,555,'2000')", (json.dumps({'name': 'Предложения', 'roles': ['camera'], 'city': 'Занятость', 'rate': '10 000'}),))
        text = self.private('Обо мне')['text'];self.assertIn('Имя не указано', text);self.assertNotIn('Занятость', text);self.assertIn('10 000 ₽', text)
        self.tap('fm:go');self.tap('fm:ok');self.private('без своей');self.assertIn('городе', self.last()['text']);self.private('Предложения');self.private('Занятость');self.assertNotIn('Занятость', json.loads(self.rows('SELECT data FROM person_form')[0]['data']).values())

    def test_an_error_in_one_message_does_not_stop_the_queue(self):
        import bot
        u = {'update_id': 1, 'message': {'message_id': 1, 'chat': {'id': 555, 'type': 'private'}, 'from': {'id': 555}, 'text': 'Обо мне'}}
        with patch.object(bot, 'process_update', side_effect=ValueError('x')), patch.object(bot, 'call') as call:bot.private_update(u)
        self.assertIn('ошибка на моей стороне', call.call_args[0][1]['text']);gone = RuntimeError('x');gone.code = 403
        with patch.object(bot, 'process_update', return_value='ответ'), patch.object(bot, 'call', side_effect=gone):bot.private_update(u)
        gone.code = 502
        with patch.object(bot, 'process_update', return_value='ответ'), patch.object(bot, 'call', side_effect=gone):self.assertRaises(RuntimeError, bot.private_update, u)

    def test_a_question_and_a_reply_and_a_waiting_voice(self):
        self.tap('hm:crew');self.assertIsNone(self.private('я гафер', reply_to_message={'message_id': 5}));self.assertEqual(self.rows('SELECT step FROM person_form')[0]['step'], 'thinking');self.read()
        self.assertIsNone(self.update(message={'message_id': 990, 'date': 1, 'chat': {'id': 555, 'type': 'private'}, 'from': {'id': 555, 'first_name': 'Анна'}, 'voice': {'file_id': 'v'}}))
        with patch('config.get', side_effect=lambda k, d='':'http://127.0.0.1:1' if k == 'RENN_STT_URL' else d), patch('bot.download', return_value=b'x'), patch.object(ai, 'transcribe', side_effect=ai.Unavailable('off')):
            for _ in range(2):self.assertRaises(ai.Unavailable, worker.private_voice_next)
        worker.flush();self.assertEqual(sum('Расшифровка голосовых' in str(p) for _, p in self.sent), 1)
        with patch('config.get', side_effect=lambda k, d='':'http://127.0.0.1:1' if k == 'RENN_STT_URL' else d), patch('bot.download', return_value=b'x'), patch.object(ai, 'transcribe', return_value='ещё монтирую в премьере'):worker.private_voice_next()
        self.read();self.assertIn('Premiere Pro', self.last()['text'])

if __name__ == '__main__':unittest.main()
