import json, pathlib, tempfile, unittest, urllib.error
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
import agreements, ai, auth, bot, chats, core, gcal, owner_admin, projects, shoots, telegram_link, worker

GROUP = -1001
SENT = datetime(2099, 12, 26, 12, tzinfo=timezone.utc)  # Saturday, 15:00 in Moscow


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory();r = pathlib.Path(self.tmp.name)
        self.sent = [];self.n = 0
        self.patches = [patch.object(core, 'DB', r / 'core.sqlite'), patch.object(auth, 'DB', r / 'auth.sqlite'), patch.object(bot, 'call', self.telegram),
                        patch.dict('os.environ', {'RENN_PROD_ENV_FILE': str(r / 'none'), 'RENN_AI_LOCK': str(r / 'ai.lock')})]
        for p in self.patches:p.start()
        core.init();auth.init()
        self.owner = self.account('owner', 'owner', 1);self.mgr = self.account('mgr', 'manager', 2);self.prod = self.account('prod', 'manager', 3);self.other = self.account('other', 'manager', 4)
        with core.connect() as c:
            chats.schema(c)
            self.oid = projects.create(c, self.mgr, dict(title='Подкаст', kind='shoot', city='Москва', start='2099-12-01T10:00', end='2100-02-01T10:00', timezone='UTC'))['order_id']
            projects.add_producer(c, self.mgr, self.oid, self.prod['id'])

    def tearDown(self):
        for p in reversed(self.patches):p.stop()
        self.tmp.cleanup()

    def account(self, name, role, tg):
        ident = auth.create_user(name, 'test-password-long', role)
        with core.connect() as c:telegram_link.schema(c);c.execute('INSERT INTO telegram_account VALUES(?,?)', (ident, tg))
        return {'id': ident, 'role': role, 'permissions': ['tasks:approve'], 'username': name}

    def telegram(self, method, payload=None):
        if method == 'getMe':return {'username': 'bot'}
        self.sent.append((method, payload));return {'message_id': 5000 + len(self.sent), 'file_path': 'voice/file_1.oga'}

    def update(self, **what):
        self.n += 1;return bot.process_update({'update_id': self.n, **what})

    def say(self, text=None, user=None, reply=None, chat=GROUP, **extra):
        """In the group; a reply goes to the bot in the private chat of the one who decides."""
        user = user or (2 if reply else 50)
        message = {'message_id': 100 + self.n, 'date': int(SENT.timestamp()) + self.n, 'chat': {'id': user, 'type': 'private'} if reply else {'id': chat, 'type': 'supergroup', 'title': 'Группа'}, 'from': {'id': user, 'first_name': f'U{user}'}, **extra}
        if text is not None:message['text'] = text
        if reply:message['reply_to_message'] = {'message_id': reply}
        self.update(message=message);return message['message_id']

    def press(self, data, user, chat=None):
        """Cards are in the private chat of account 2, the menu of projects may still be in a group."""
        chat = chat or (2 if data[:5] in ('ag:y:', 'ag:n:', 'ag:c:') else GROUP)
        return self.update(callback_query={'id': 'q', 'from': {'id': user, 'first_name': f'U{user}'}, 'data': data, 'message': {'message_id': 9, 'chat': {'id': chat, 'type': 'supergroup' if chat < 0 else 'private', 'title': 'Группа'}}})['answer']

    def bind(self):self.assertEqual(self.press('ag:b:' + self.oid, 2), 'Готово')

    def rows(self, sql, *args):
        with core.connect() as c:return [dict(r) for r in c.execute(sql, args)]

    def analyze(self, *items):
        """Let the group go quiet and answer for the model."""
        with core.connect() as c:c.execute("UPDATE tg_message SET received_at='2000'")
        full = [{'action': 'create', 'ref': '', 'kind': 'shoot', 'title': 'Съёмка подкаста', 'day_words': '', 'time_words': '', 'place': '', 'format': '', 'agreed': True, 'message': 99, **i} for i in items]
        with patch.object(ai, 'ask_json', return_value={'items': full}) as ask:worker.analyze_next()
        worker.flush();return ask

    def agreed(self):
        self.bind();self.say('Снимаем в понедельник в 12 на Китай-городе')
        self.analyze({'day_words': 'в понедельник', 'time_words': 'в 12', 'place': 'Китай-город'})
        return self.rows("SELECT * FROM proposal WHERE status='pending'")[0]


class GroupTests(Base):
    def test_a_call_does_not_move_the_shoot(self):
        self.press('ag:y:' + self.agreed()['id'], 2);self.say('Послезавтра подумаем', user=2);self.analyze();self.say('Завтра в 16:00 давай созвон', user=2)
        self.analyze({'action': 'update', 'ref': 'E1', 'day_words': 'послезавтра', 'time_words': 'в 16:00'})
        self.say('Завтра в 18:00 ещё созвон', user=2);self.analyze({'action': 'update', 'ref': 'E2', 'day_words': 'через год', 'time_words': 'в 18:00', 'message': 5});self.assertEqual([e['day'] for e in self.rows("SELECT day FROM calendar_event WHERE start_time='18:00'")], ['2099-12-27'])
        with core.connect() as c:c.execute("DELETE FROM calendar_event WHERE start_time='18:00'")
        self.say('Завтра в 19:00 созвон', user=2);self.analyze({'kind': 'call', 'title': 'Созвон', 'day_words': 'через год', 'time_words': 'в 19:00', 'message': 7});self.assertEqual([e['day'] for e in self.rows("SELECT day FROM calendar_event WHERE start_time='19:00'")], ['2099-12-27'])
        with core.connect() as c:c.execute("DELETE FROM calendar_event WHERE start_time='19:00'")
        got = {e['kind']: (e['day'], e['start_time'], e['status'], e['title']) for e in self.rows('SELECT * FROM calendar_event')}
        self.assertEqual(got, {'shoot': ('2099-12-28', '12:00', 'confirmed', 'Съёмка подкаста'), 'call': ('2099-12-27', '16:00', 'tentative', 'Созвон')})

    def test_only_managers_bind_and_unbound_groups_are_not_stored(self):
        self.say('секрет до подключения')
        self.assertIn('привяжите', self.press('ag:b:' + self.oid, 99))
        self.assertEqual(self.rows('SELECT * FROM tg_chat'), [])
        self.assertIn('Нет доступа', self.press('ag:b:' + self.oid, 4))
        self.bind();self.say('после')
        self.assertEqual([m['text'] for m in self.rows('SELECT text FROM tg_message')], ['после'])

    def test_bot_added_before_linking_asks_for_the_project_after_the_link(self):
        with core.connect() as c:c.execute('DELETE FROM telegram_account WHERE account_id=?', (self.mgr['id'],));c.execute("INSERT OR REPLACE INTO bot_meta VALUES('username','demo_bot')");c.execute("INSERT OR REPLACE INTO bot_meta VALUES('reads_groups','0')")
        self.update(my_chat_member={'chat': {'id': GROUP, 'type': 'supergroup', 'title': 'Группа'}, 'from': {'id': 2, 'first_name': 'M'}, 'old_chat_member': {'status': 'left'}, 'new_chat_member': {'status': 'administrator'}})
        worker.flush();self.assertIn('не знаю, кто меня добавил', self.sent[-1][1]['text'])
        link = telegram_link.issue(self.mgr);self.assertTrue(link['url'].startswith('https://t.me/demo_bot?start='))
        self.assertIn('привязан', self.update(message={'message_id': 1, 'chat': {'id': 2, 'type': 'private'}, 'from': {'id': 2, 'first_name': 'M'}, 'text': '/start ' + link['code']})['text'])
        worker.flush();self.assertIn('К какому проекту', self.sent[-1][1]['text']);self.assertEqual(self.sent[-1][1]['chat_id'], 2)
        self.bind();worker.flush();self.assertNotIn('⚠️', str(self.sent[-1][1]))

    def test_bot_added_by_a_manager_offers_projects_and_can_make_one(self):
        self.update(my_chat_member={'chat': {'id': GROUP, 'type': 'group', 'title': 'Новый ролик'}, 'from': {'id': 2}, 'old_chat_member': {'status': 'left'}, 'new_chat_member': {'status': 'member'}})
        worker.flush()
        buttons = self.sent[-1][1]['reply_markup']['inline_keyboard']
        self.assertEqual([b[0]['text'] for b in buttons], ['Подкаст', '➕ Новый проект с названием группы'])
        self.assertEqual(self.press('ag:new', 2), 'Готово');self.assertIn('уже подключена', self.press('ag:new', 2))
        self.assertEqual(self.rows('SELECT o.title FROM tg_chat t JOIN orders o ON o.id=t.order_id')[0]['title'], 'Группа')
        self.update(my_chat_member={'chat': {'id': GROUP, 'type': 'group'}, 'from': {'id': 2}, 'new_chat_member': {'status': 'kicked'}})
        self.assertEqual(self.rows('SELECT active FROM tg_chat')[0]['active'], 0)

    def test_stranger_adding_the_bot_gets_only_a_hint(self):
        self.update(my_chat_member={'chat': {'id': GROUP, 'type': 'group'}, 'from': {'id': 77}, 'old_chat_member': {'status': 'left'}, 'new_chat_member': {'status': 'member'}})
        hint = self.rows('SELECT payload FROM chat_outbox');self.assertEqual(len(hint), 1);self.assertNotIn('reply_markup', hint[0]['payload'])  # a stranger gets one hint and no list of projects

    def test_messages_edits_and_duplicates(self):
        self.bind();mid = self.say('в среду')
        same = {'update_id': self.n, 'message': {'message_id': 777, 'chat': {'id': GROUP, 'type': 'supergroup'}, 'from': {'id': 1}, 'text': 'повтор'}}
        bot.process_update(same)
        self.update(edited_message={'message_id': mid, 'date': 1, 'chat': {'id': GROUP, 'type': 'supergroup'}, 'from': {'id': 50}, 'text': 'в четверг'})
        self.say(location={'latitude': 1.5, 'longitude': 2}, venue={'title': 'Студия', 'address': 'Тверская 1'})
        self.say(sticker={'file_id': 'x'})
        rows = self.rows('SELECT text,kind,edited FROM tg_message ORDER BY id')
        self.assertEqual([(r['text'], r['kind'], r['edited']) for r in rows], [('в четверг', 'text', 1), ('Студия Тверская 1 1.5,2', 'location', 0)])

    def test_group_that_became_supergroup_keeps_its_project(self):
        self.bind();self.say(migrate_to_chat_id=-2002);self.say('привет', chat=-2002)
        self.assertEqual(self.rows('SELECT chat_id FROM tg_message')[0]['chat_id'], -2002)

    def test_commands(self):
        with core.connect() as c:c.execute("INSERT INTO bot_meta VALUES('username','renn_bot')")
        self.say('/events');self.bind();self.say('/tz Europe/Madrid', user=50);self.say('/tz Europe/Madrid', user=2)
        self.assertEqual(self.rows('SELECT tz,active FROM tg_chat')[0], {'tz': 'Europe/Madrid', 'active': 1})
        self.say('/unbind@other_bot', user=2);self.assertEqual(self.rows('SELECT active FROM tg_chat')[0]['active'], 1)
        self.say('/unbind@renn_bot', user=2);self.say('дальше не пишем');self.assertEqual(self.rows('SELECT active FROM tg_chat')[0]['active'], 0)
        self.assertEqual(self.rows('SELECT * FROM tg_message'), [])

    def test_private_chat_still_works(self):
        self.assertIn('С чем вы пришли', self.update(message={'message_id': 1, 'chat': {'id': 9, 'type': 'private'}, 'from': {'id': 9}, 'text': 'привет'})['text'])
        self.assertIsNone(self.update(edited_message={'message_id': 1, 'chat': {'id': 9, 'type': 'private'}, 'from': {'id': 9}, 'text': 'x'}))


class AgreementTests(Base):
    def test_event_is_tentative_at_once_and_confirmed_by_a_button(self):
        p = self.agreed();e = self.rows('SELECT * FROM calendar_event')[0]
        self.assertEqual((e['day'], e['start_time'], e['place'], e['status']), ('2099-12-28', '12:00', 'Китай-город', 'tentative'))
        method, card = self.sent[-1];self.assertEqual(method, 'sendMessage')
        for part in ('пн, 28 декабря', '12:00', 'Китай-город', 'Подтвердите'):self.assertIn(part, card['text'])
        self.assertIn('Подтверждает', self.press('ag:y:' + p['id'], 4))
        self.assertIn('привяжите', self.press('ag:y:' + p['id'], 50))
        self.assertIn('другого чата', self.press('ag:y:' + p['id'], 2, chat=-5))
        self.assertEqual(self.press('ag:y:' + p['id'], 3), 'Подтверждено')
        self.assertIn('уже есть решение', self.press('ag:n:' + p['id'], 2))
        self.assertEqual(self.rows('SELECT status FROM calendar_event')[0]['status'], 'confirmed')
        worker.flush();method, card = self.sent[-2]
        self.assertEqual((self.sent[-1][0], self.sent[-1][1]['chat_id']), ('setMessageReaction', GROUP))
        self.assertEqual((method, card['message_id']), ('editMessageText', self.rows('SELECT card_message_id FROM proposal')[0]['card_message_id']))
        self.assertIn('calendar.google.com', card['reply_markup']['inline_keyboard'][0][0]['url'])

    def test_the_group_stays_quiet(self):
        p = self.agreed();self.press('ag:y:' + p['id'], 2);self.say('/roles', user=50);self.say('Договорились, созвон');self.analyze({'kind': 'call', 'title': 'Созвон', 'day_words': 'в среду'})
        public = [(m, x) for m, x in self.sent if x['chat_id'] == GROUP and m != 'editMessageText']  # the edit is the menu pressed in the group
        self.assertEqual([m for m, _ in public], ['sendMessage', 'setMessageReaction', 'sendMessage'])
        self.assertIn('Веду эту группу', public[0][1]['text']);self.assertEqual(public[2][1]['ephemeral_message_parameters'], {'receiver_user_id': 50})
        card = next(x for m, x in self.sent if x['chat_id'] == 2 and 'Подтвердите' in x.get('text', ''));self.assertTrue(card['text'].startswith('Группа «Группа»'))

    def test_an_answer_in_the_private_chat_needs_no_reply_button_and_stays_private(self):
        self.agreed();private = {'message_id': 9000, 'date': int(SENT.timestamp()) + 90, 'chat': {'id': 2, 'type': 'private'}, 'from': {'id': 2, 'first_name': 'U2'}, 'text': 'нет, в 14'}
        self.assertIsNone(self.update(message=private));self.analyze({'action': 'update', 'ref': 'E1', 'time_words': 'в 14'})
        self.assertEqual(self.rows('SELECT start_time FROM calendar_event')[0]['start_time'], '14:00')
        with core.connect() as c:self.assertEqual([m['text'] for m in chats.transcript(c, self.mgr, GROUP)['messages']], ['Снимаем в понедельник в 12 на Китай-городе'])
        stranger = {**private, 'chat': {'id': 4, 'type': 'private'}, 'from': {'id': 4, 'first_name': 'U4'}};self.update(message=stranger)
        self.assertEqual(len(self.rows('SELECT 1 FROM tg_message')), 2)

    def test_an_old_telegram_answers_a_command_in_the_private_chat(self):
        self.bind();worker.flush();self.say('/events', user=2)
        def old(method, payload=None):
            if 'ephemeral_message_parameters' in payload:raise urllib.error.HTTPError('u', 400, 'x', None, None)
            return self.telegram(method, payload)
        with patch.object(bot, 'call', old):worker.flush();worker.flush()
        self.assertEqual((self.sent[-1][1]['chat_id'], self.sent[-1][1]['text']), (2, 'Ближайших событий нет.'))

    def test_the_menu_in_the_private_chat_connects_the_group(self):
        self.say('/bind', user=2);worker.flush();menu = next(x for _, x in self.sent if x['chat_id'] == 2)
        data = menu['reply_markup']['inline_keyboard'][0][0]['callback_data'];self.assertLessEqual(len(data.encode()), 64)
        self.assertEqual(self.press(data[:-5] + '-9999', 2, chat=2), 'Меня нет в этой группе.');self.assertEqual(self.press(data, 2, chat=2), 'Готово')
        self.assertEqual(self.rows('SELECT chat_id,order_id,title FROM tg_chat'), [{'chat_id': GROUP, 'order_id': self.oid, 'title': 'Группа'}])

    def test_the_topic_of_a_message_is_known_to_the_model(self):
        self.bind();root = {'message_id': 7, 'forum_topic_created': {'name': 'СВЕТ'}}
        self.say('Свет привезём в понедельник', is_topic_message=True, message_thread_id=7, reply_to_message=root)
        ask = self.analyze();self.assertIn('[тема «СВЕТ»]', ask.call_args[0][1]);self.assertIsNone(self.rows('SELECT reply_to FROM tg_message')[0]['reply_to'])

    def test_city_is_asked_after_the_first_confirmed_shoot(self):
        p = self.agreed();core_city = lambda:self.rows('SELECT city FROM orders WHERE id=?', self.oid)[0]['city']
        asked = lambda:[r for r in self.rows('SELECT payload FROM chat_outbox') if 'В каком городе' in r['payload']]
        with core.connect() as c:c.execute('UPDATE orders SET city=? WHERE id=?', (chats.NO_CITY, self.oid))
        self.press('ag:y:' + p['id'], 2);self.assertEqual(len(asked()), 1)
        button = 'ag:c:' + self.oid + ':0';self.assertIn(button, asked()[0]['payload']);self.assertLessEqual(len(button.encode()), 64)
        self.assertIn('владелец или менеджер', self.press(button, 3));self.assertIn('привяжите', self.press(button, 50));self.assertEqual(core_city(), chats.NO_CITY)
        self.assertEqual(self.press('ag:c:' + self.oid + ':99', 2), 'Кнопка недоступна.')
        self.assertEqual(self.press(button, 2), 'Записал: Москва');self.assertEqual(core_city(), 'Москва')

    def test_button_removes(self):
        p = self.agreed();self.assertEqual(self.press('ag:n:' + p['id'], 2), 'Убрано из календаря')
        self.assertEqual(self.rows('SELECT status FROM calendar_event')[0]['status'], 'cancelled')

    def test_voice_reply_corrects_and_replaces_the_card(self):
        p = self.agreed()
        self.say(reply=p['card_message_id'], voice={'file_id': 'v1', 'duration': 4, 'file_size': 900})
        with patch.dict('os.environ', {'RENN_STT_URL': 'http://127.0.0.1:1/x'}), patch.object(bot, 'download', return_value=b'ogg'), patch.object(ai, 'transcribe', return_value='Нет, съёмка будет послезавтра в два'):
            self.assertTrue(worker.transcribe_next())
        with patch.object(ai, 'ask_json', return_value={'items': [{'action': 'create', 'ref': '', 'kind': 'shoot', 'title': 'x', 'day_words': 'послезавтра', 'time_words': 'в два', 'place': '', 'format': '', 'agreed': True, 'message': 2}]}):
            self.assertTrue(worker.analyze_next())  # a reply to a card does not wait for a pause
        worker.flush()
        e = self.rows('SELECT * FROM calendar_event');self.assertEqual(len(e), 1)
        self.assertEqual((e[0]['day'], e[0]['start_time'], e[0]['place'], e[0]['status'], e[0]['title']), ('2099-12-28', '14:00', 'Китай-город', 'tentative', 'Съёмка подкаста'))
        self.assertEqual([x['status'] for x in self.rows('SELECT status FROM proposal ORDER BY created_at')], ['corrected', 'pending'])
        self.assertEqual({m for m, _ in self.sent[-2:]}, {'editMessageText', 'sendMessage'})

    def test_confirmed_event_changes_only_after_confirmation(self):
        p = self.agreed();self.press('ag:y:' + p['id'], 2);self.say('перенесли на 30-е, давайте')
        self.analyze({'action': 'update', 'ref': 'E1', 'day_words': '30-е'})
        self.assertEqual(self.rows('SELECT day FROM calendar_event')[0]['day'], '2099-12-28')
        self.assertIn('Было: пн, 28 декабря', self.sent[-1][1]['text'])
        q = self.rows("SELECT * FROM proposal WHERE status='pending'")[0]
        self.assertEqual(self.press('ag:y:' + q['id'], 2), 'Изменено')
        self.assertEqual(self.rows('SELECT day,start_time,status FROM calendar_event')[0], {'day': '2099-12-30', 'start_time': '12:00', 'status': 'confirmed'})

    def test_cancel_and_keep(self):
        self.agreed();self.say('съёмка отменяется');self.analyze({'action': 'cancel', 'ref': 'E1'})
        q = self.rows("SELECT * FROM proposal WHERE status='pending'")[0];self.assertEqual(q['intent'], 'cancel')
        self.press('ag:n:' + q['id'], 2)
        again = self.rows("SELECT * FROM proposal WHERE status='pending'")[0]
        self.assertEqual((again['intent'], self.rows('SELECT status FROM calendar_event')[0]['status']), ('create', 'tentative'))

    def test_nothing_is_made_from_invented_past_or_undecided_words(self):
        self.bind();self.say('Может в среду? Вчера хорошо сняли')
        self.analyze({'day_words': 'в четверг'}, {'day_words': 'в среду', 'agreed': False}, {'day_words': 'вчера'}, {'action': 'cancel', 'ref': 'E7'}, {'day_words': ''})
        self.assertEqual(self.rows('SELECT * FROM calendar_event'), [])
        self.assertEqual(self.rows('SELECT analyzed FROM tg_message')[0]['analyzed'], 1)

    def test_same_event_is_not_added_twice_but_new_details_are(self):
        self.agreed();self.say('да, в понедельник, в 12')
        self.analyze({'day_words': 'в понедельник', 'time_words': 'в 12'})
        self.assertEqual(len(self.rows('SELECT * FROM proposal')), 1)
        self.say('в понедельник с 12 до 18');self.analyze({'day_words': 'в понедельник', 'time_words': 'с 12 до 18'})
        self.assertEqual([e['end_time'] for e in self.rows('SELECT end_time FROM calendar_event')], ['18:00'])

    def test_yes_said_to_the_card_confirms_only_for_those_who_may(self):
        p = self.agreed();self.say('да, верно', user=50, reply=p['card_message_id']);self.analyze()
        self.assertEqual(self.rows('SELECT status FROM calendar_event')[0]['status'], 'tentative')
        self.say('Да, верно', user=2, reply=p['card_message_id']);self.analyze()
        self.assertEqual(self.rows('SELECT status FROM calendar_event')[0]['status'], 'confirmed')

    def test_unclear_reply_to_a_card_is_answered(self):
        p = self.agreed();self.say('там всё не так вообще', reply=p['card_message_id']);self.analyze()
        self.assertIn('Не понял', self.sent[-1][1]['text'])

    def test_model_off_keeps_the_queue_and_bad_answer_does_not_block_it(self):
        self.bind();self.say('в понедельник снимаем')
        with core.connect() as c:c.execute("UPDATE tg_message SET received_at='2000'")
        with patch.object(ai, 'ask_json', side_effect=ai.Unavailable('off')), self.assertRaises(ai.Unavailable):worker.analyze_next()
        self.assertEqual(self.rows('SELECT analyzed FROM tg_message')[0]['analyzed'], 0)
        with patch.object(ai, 'ask_json', side_effect=ai.BadAnswer('?')):worker.analyze_next()
        self.assertEqual(self.rows('SELECT analyzed FROM tg_message')[0]['analyzed'], 1)

    def test_talk_waits_for_a_pause_and_for_the_voice(self):
        self.bind();self.say('в понедельник снимаем')
        with patch.object(ai, 'ask_json') as ask:
            self.assertFalse(worker.analyze_next())
            with core.connect() as c:c.execute("UPDATE tg_message SET stt='queued',received_at='2000'")
            self.assertFalse(worker.analyze_next());ask.assert_not_called()

    def test_unclear_date_is_asked(self):
        self.bind();self.say('Договорились, снимаем на следующей неделе');self.analyze({'day_words': 'на следующей неделе'})
        self.assertIn('Какое это число', self.sent[-1][1]['text']);self.assertEqual(self.rows('SELECT * FROM calendar_event'), [])

    def test_add_by_hand_is_read_at_once(self):
        self.bind();mid = self.say('ну чё, в среду тогда');self.say('/add', reply_to_message={'message_id': mid});self.say('/add')
        with patch.object(ai, 'ask_json', return_value={'items': [{'action': 'create', 'ref': '', 'kind': 'shoot', 'title': 'Съёмка', 'day_words': 'в среду', 'time_words': '', 'place': '', 'format': '', 'agreed': True, 'message': 2}]}):
            self.assertTrue(worker.analyze_next())
        self.assertEqual(self.rows('SELECT day FROM calendar_event')[0]['day'], '2099-12-30')
        self.assertIn('Договорились: ну чё', self.rows('SELECT text FROM tg_message ORDER BY id')[1]['text'])
        worker.flush();self.assertTrue(any('Напишите, что добавить' in str(p) for _, p in self.sent))

    def test_daily_limit(self):
        self.bind();self.say('в понедельник снимаем')
        with core.connect() as c:c.execute("UPDATE tg_message SET received_at='2000'")
        with patch.dict('os.environ', {'RENN_AI_DAILY_LLM': '1'}), patch.object(ai, 'ask_json', return_value={'items': []}) as ask:
            worker.analyze_next()
            with core.connect() as c:c.execute('UPDATE tg_message SET analyzed=0')
            self.assertFalse(worker.analyze_next());self.assertEqual(ask.call_count, 1)

    def test_one_reminder_for_an_unanswered_card(self):
        self.agreed();before = len(self.sent)
        with core.connect() as c:c.execute("UPDATE proposal SET created_at='2000'")
        worker.flush();worker.flush();self.assertEqual(len(self.sent), before + 1);self.assertIn('не подтверждено', self.sent[-1][1]['text'])


class SiteTests(Base):
    def test_calendar_shows_only_own_projects_and_the_talk_follows_the_producer_switch(self):
        p = self.agreed()
        with core.connect() as c:
            self.assertEqual(len(chats.calendar(c, self.mgr)['events']), 1);self.assertEqual(len(chats.calendar(c, self.owner)['events']), 1)
            self.assertEqual(chats.calendar(c, self.other), {'events': [], 'chats': []})
            seen = chats.calendar(c, self.prod);self.assertEqual((len(seen['events']), seen['chats']), (1, []))
            with self.assertRaises(PermissionError):chats.transcript(c, self.prod, GROUP)
            with self.assertRaises(PermissionError):chats.transcript(c, self.other, GROUP)
            with self.assertRaises(PermissionError):chats.calendar(c, {'id': 'e', 'role': 'employee'})
            shoots.set_producer_chat(c, self.mgr, self.oid, True)
            self.assertEqual(len(chats.transcript(c, self.prod, GROUP)['messages']), 1)
            with self.assertRaises(PermissionError):chats.decide(c, self.other, p['id'], True)
            chats.decide(c, self.mgr, p['id'], True);self.assertIsNone(chats.calendar(c, self.mgr)['events'][0]['waiting'])

    def test_deleting_a_project_removes_its_talk_and_events(self):
        self.agreed()
        with core.connect() as c:
            owner_admin.delete_order(c, self.owner, self.oid)
            for t in ('tg_chat', 'tg_message', 'proposal'):self.assertEqual(c.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0], 0)
            self.assertEqual(c.execute('SELECT status FROM calendar_event').fetchone()[0], 'cancelled')


class GoogleTests(Base):
    def test_not_configured_sends_nothing(self):
        self.agreed();self.assertEqual(gcal.flush(), {'status': 'off'})

    def test_insert_after_404_then_delete(self):
        p = self.agreed();calls = []
        def http(method, url, body=None, headers=None):
            calls.append((method, json.loads(body) if body else None))
            if method == 'PUT':raise urllib.error.HTTPError(url, 404, '', {}, None)
            return {}
        with patch.object(gcal, 'configured', return_value=True), patch.object(gcal, '_access', return_value='t'), patch.object(gcal, '_http', http):
            self.assertEqual(gcal.flush()['sent'], 1);self.assertEqual(gcal.flush()['sent'], 0)
            event = calls[1][1];self.assertEqual((calls[1][0], event['status'], event['start']['dateTime']), ('POST', 'tentative', '2099-12-28T09:00:00+00:00'))
            self.assertRegex(event['id'], '^[0-9a-f]{32}$')
            self.press('ag:n:' + p['id'], 2);gcal.flush();self.assertEqual(calls[-1][0], 'DELETE')


class AiTests(unittest.TestCase):
    def test_remote_addresses_are_refused_unless_named(self):
        for url in ('https://api.openai.com/v1', 'http://8.8.8.8/v1', 'http://example.org'):
            with self.assertRaises(ai.Unavailable):ai._check_host(url)
        ai._check_host('http://127.0.0.1:11434/v1');ai._check_host('http://192.168.1.5:8000')
        with patch.dict('os.environ', {'RENN_AI_ALLOW_HOSTS': 'gpu.renn.example'}):ai._check_host('https://gpu.renn.example/v1')

    def test_answer_is_cleaned_and_asked_twice_when_broken(self):
        good = {'choices': [{'message': {'content': '<think>x</think>```json\n{"items": []}\n```'}}]};bad = {'choices': [{'message': {'content': 'не знаю'}}]}
        with patch.object(ai, '_post', side_effect=[bad, good]):self.assertEqual(ai.ask_json('s', 'u', agreements.SCHEMA), {'items': []})
        with patch.object(ai, '_post', side_effect=[bad, bad]), self.assertRaises(ai.BadAnswer):ai.ask_json('s', 'u', agreements.SCHEMA)


if __name__ == '__main__':unittest.main()
