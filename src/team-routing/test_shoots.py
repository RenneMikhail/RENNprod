import unittest, tempfile, pathlib, json
from unittest.mock import patch
import core, auth, documents, projects, shoots, shoot_delivery, bot, telegram_link

BOARD = {'v': 3, 'films': [{'id': 'short', 'name': 'Короткий контент', 'doc': 'Короткий контент'}], 'shoots': [
    {'id': 'sf', 'film': 'short', 'map': {'img': 'img/sf_map.jpg', 'cr': 'Google Maps', 'legend': [['1', 'Psychiatry', '401 Quarry Rd']]}, 'date': '14.12', 'city': 'Стэнфорд', 'inst': 'Stanford Medicine', 'address': '401 Quarry Rd', 'operator': 'Оператор SF',
     'kit': ['Sony FX3', '70-180 f2.8'],
     'speakers': [{'name': 'Anna Lembke, MD', 'kind': 'Врач', 'role': 'Профессор', 'fit': 'кабинет, книги'}],
     'locs': [{'id': 'l1', 'pin': '1', 'name': 'Кабинет', 'en': "Dr. Lembke's office", 'fit': 'hi', 'status': 'sel', 'ask': 'none',
               'photos': [['https://example.org/a.jpg', 'кабинет'], ['javascript:alert(1)', 'bad'], ['img/office.jpg', 'локально'], ['img/missing.jpg', 'нет файла']],
               'links': [['карта', 'https://maps.example.org/x'], ['плохая', 'javascript:1']]},
              {'id': 'l2', 'name': 'Библиотека', 'en': 'Lane Library', 'fit': 'mid', 'status': 'rej', 'ask': 'none'}]},
    {'id': 'bos', 'date': '11.12', 'city': 'Бостон', 'inst': '', 'operator': 'Оператор Бостон', 'speakers': [{'name': '?', 'pending': True}], 'locs': []}]}


class ShootTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); r = pathlib.Path(self.tmp.name)
        self.patches = [patch.object(core, 'DB', r / 'core.sqlite'), patch.object(auth, 'DB', r / 'auth.sqlite')]
        for p in self.patches: p.start()
        core.init(); auth.init()
        self.mgr = {'id': auth.create_user('mgr', 'test-password-long', 'manager'), 'role': 'manager', 'permissions': ['tasks:approve'], 'username': 'mgr'}
        self.prod = {'id': auth.create_user('prod', 'test-password-long', 'manager'), 'role': 'manager', 'permissions': ['tasks:approve'], 'username': 'prod'}
        self.stranger = {'id': auth.create_user('stranger', 'test-password-long', 'manager'), 'role': 'manager', 'permissions': ['tasks:approve']}
        with core.connect() as c:
            self.op1 = self.person(c, 'Оператор Один', 101)
            self.op2 = self.person(c, 'Оператор Два', 102)
            self.oid = projects.create(c, self.mgr, dict(title='Интервью', kind='shoot', city='США', start='2099-12-10T10:00', end='2099-12-20T10:00', timezone='UTC'))['order_id']
            projects.add_producer(c, self.mgr, self.oid, self.prod['id'])
            telegram_link.schema(c)
            c.execute('INSERT INTO telegram_account VALUES(?,?)', (self.mgr['id'], 900))
        self.e1 = {'id': 'acc1', 'role': 'employee', 'specialist_id': self.op1, 'permissions': ['self:read'], 'username': 'op1'}
        self.e2 = {'id': 'acc2', 'role': 'employee', 'specialist_id': self.op2, 'permissions': ['self:read'], 'username': 'op2'}

    def person(self, c, name, tg):
        ident = core.uid()
        c.execute('INSERT INTO specialist(id,name,profile,verified,telegram_id,created_at) VALUES(?,?,?,?,?,?)', (ident, name, json.dumps({'city': 'X'}), 1, tg, core.now()))
        return ident

    def tearDown(self):
        for p in reversed(self.patches): p.stop()
        self.tmp.cleanup()

    def shoot(self, operator=None):
        with core.connect() as c:
            sid = shoots.create_shoot(c, self.mgr, self.oid, {'city': 'Стэнфорд', 'date_text': '14.12', 'address': '401 Quarry Rd', 'drive_url': 'https://drive.google.com/drive/folders/x'})['id']
            if operator:shoots.update_shoot(c, self.mgr, sid, {'operator_id': operator})
        return sid

    def notices(self, kind=None):
        with core.connect() as c:
            return [dict(r) for r in c.execute('SELECT * FROM shoot_notice' + (' WHERE kind=?' if kind else ''), (kind,) if kind else ())]

    def test_import_is_idempotent_and_filters_bad_photos(self):
        media = pathlib.Path(self.tmp.name) / 'media'; src = pathlib.Path(self.tmp.name) / 'img'; src.mkdir()
        (src / 'office.jpg').write_bytes(b'jpg'); (src / 'sf_map.jpg').write_bytes(b'jpg'); (src / 'evil.sh').write_text('x')
        self.patches.append(patch.object(shoots, 'MEDIA', media)); self.patches[-1].start()
        self.assertEqual(shoots.copy_media(src), 2)
        with core.connect() as c:
            r1 = shoots.import_board(c, self.mgr, self.oid, BOARD)
            r2 = shoots.import_board(c, self.mgr, self.oid, BOARD)
            ov = shoots.project_overview(c, self.mgr, self.oid)
            sf = next(s for s in ov['shoots'] if s['city'] == 'Стэнфорд')
            v = shoots.view(c, self.mgr, sf['id'])
        self.assertEqual((r1['created'], r2['created'], r2['updated']), (2, 0, 2))
        self.assertEqual(len(ov['shoots']), 2)
        self.assertEqual(len(v['speakers']), 1)
        self.assertEqual([l['status'] for l in v['locations']], ['sel', 'rej'])
        self.assertEqual(v['locations'][0]['photos'], [['https://example.org/a.jpg', 'кабинет'], ['/shoot-media/office.jpg', 'локально']])
        self.assertEqual(v['locations'][0]['pin'], '1')
        self.assertEqual(v['map'], {'img': '/shoot-media/sf_map.jpg', 'cr': 'Google Maps', 'legend': [['1', 'Psychiatry', '401 Quarry Rd']]})
        self.assertEqual(sf['locations'], 1)
        self.assertEqual(v['locations'][0]['links'], [['карта', 'https://maps.example.org/x']])
        self.assertEqual(sf['film'], 'Короткий контент'); self.assertEqual(v['film']['name'], 'Короткий контент'); self.assertEqual(len(ov['films']), 1)

    def test_operator_sees_only_own_shoot_and_chosen_location(self):
        sid = self.shoot(self.op1)
        with core.connect() as c:
            chosen = shoots.save_location(c, self.mgr, sid, {'name': 'Кабинет', 'contact': 'secret@uni', 'fit': 'hi'})['id']
            shoots.save_location(c, self.prod, sid, {'name': 'Холл'})
            shoots.publish_brief(c, self.mgr, sid, 'Снимаем интервью', chosen)
            v = shoots.view(c, self.e1, sid)
            self.assertEqual([l['name'] for l in v['locations']], ['Кабинет'])
            self.assertNotIn('contact', v['locations'][0])
            self.assertIsNone(v.get('brief_history'))
            with self.assertRaises(PermissionError): shoots.view(c, self.e2, sid)
            with self.assertRaises(PermissionError): shoots.view(c, self.stranger, sid)
            with self.assertRaises(PermissionError): shoots.publish_brief(c, self.e1, sid, 'x')
            with self.assertRaises(PermissionError): shoots.set_location_status(c, self.prod, sid, chosen, 'rej')
            self.assertEqual([s['id'] for s in shoots.my_shoots(c, self.e1)], [sid])
            self.assertEqual(shoots.my_shoots(c, self.e2), [])

    def test_producer_chat_visibility_is_a_switch(self):
        sid = self.shoot(self.op1)
        with core.connect() as c:
            shoots.post_message(c, self.e1, sid, 'Где парковка?')
            self.assertIsNone(shoots.view(c, self.prod, sid)['messages'])
            with self.assertRaises(PermissionError): shoots.post_message(c, self.prod, sid, 'Привет')
            with self.assertRaises(PermissionError): shoots.set_producer_chat(c, self.prod, self.oid, True)
            shoots.set_producer_chat(c, self.mgr, self.oid, True)
            self.assertEqual(shoots.view(c, self.prod, sid)['messages'][0]['body'], 'Где парковка?')
        self.assertEqual([n['chat_id'] for n in self.notices('message')], [900])

    def test_brief_versions_and_ack(self):
        sid = self.shoot(self.op1)
        with core.connect() as c:
            b1 = shoots.publish_brief(c, self.mgr, sid, 'v1')
            b2 = shoots.publish_brief(c, self.mgr, sid, 'v2')
            with self.assertRaises(ValueError): shoots.ack_brief(c, self.e1, sid, b1['id'])
            self.assertEqual(shoots.ack_brief(c, self.e1, sid, b2['id'])['version'], 2)
            v = shoots.view(c, self.mgr, sid)
            self.assertTrue(v['brief']['acked']); self.assertEqual(len(v['brief_history']), 2)
            shoots.publish_brief(c, self.mgr, sid, 'v3')
            self.assertFalse(shoots.view(c, self.mgr, sid)['brief']['acked'])
            self.assertEqual(shoots.view(c, self.mgr, sid)['status'], 'brief')
        self.assertEqual(len(self.notices('brief')), 3)
        self.assertEqual(self.notices('ack')[0]['chat_id'], 900)

    def test_setup_check_flow(self):
        sid = self.shoot(self.op1)
        with core.connect() as c:
            with self.assertRaises(ValueError): shoots.submit_setup(c, self.e1, sid, [], [0])
            ch = shoots.submit_setup(c, self.e1, sid, ['https://example.org/frame.jpg'], [0, 1, 1], 'готово')['id']
            with self.assertRaises(PermissionError): shoots.decide_setup(c, self.prod, ch, 'ok')
            shoots.decide_setup(c, self.mgr, ch, 'fix', 'Опусти камеру')
            with self.assertRaises(ValueError): shoots.decide_setup(c, self.mgr, ch, 'ok')
            ch2 = shoots.submit_setup(c, self.e1, sid, ['https://example.org/frame2.jpg'])['id']
            shoots.decide_setup(c, self.mgr, ch2, 'ok')
            v = shoots.view(c, self.mgr, sid)
        self.assertEqual(v['status'], 'filming')
        self.assertEqual([x['status'] for x in v['checks']], ['ok', 'fix'])
        self.assertEqual(v['checks'][1]['checklist'], [0, 1])
        self.assertEqual({n['kind'] for n in self.notices()}, {'setup', 'setup_fix', 'setup_ok'})

    def test_stage_and_validation(self):
        with core.connect() as c:
            with self.assertRaises(ValueError): shoots.create_shoot(c, self.mgr, self.oid, {'city': ''})
            with self.assertRaises(ValueError): shoots.create_shoot(c, self.mgr, self.oid, {'city': 'X', 'drive_url': 'javascript:1'})
            with self.assertRaises(PermissionError): shoots.create_shoot(c, self.prod, self.oid, {'city': 'X'})
            with self.assertRaises(ValueError): shoots.set_stage(c, self.mgr, self.oid, 'party')
            shoots.set_stage(c, self.mgr, self.oid, 'shooting')
            self.assertEqual(shoots.project_overview(c, self.prod, self.oid)['stage'], 'shooting')
            self.assertEqual(shoots.project_overview(c, self.mgr, self.oid)['regulation']['camera'][0], ['Фокусное', '70 мм'])

    def test_request_letter_skips_rejected(self):
        with core.connect() as c:
            shoots.import_board(c, self.mgr, self.oid, BOARD)
            sid = c.execute("SELECT id FROM shoot WHERE ext_id='sf'").fetchone()[0]
            letter = shoots.request_letter(c, self.prod, sid)
        self.assertEqual(letter['count'], 1)
        self.assertIn("Dr. Lembke's office (preferred)", letter['letter'])
        self.assertNotIn('Lane Library', letter['letter'])

    def test_delivery_and_telegram_round_trip(self):
        sid = self.shoot(self.op1)
        with core.connect() as c:
            b = shoots.publish_brief(c, self.mgr, sid, 'Снимаем в кабинете')
        sent = []
        def fake(method, payload):
            sent.append((method, payload));return {'message_id': 500 + len(sent)}
        with patch.object(bot, 'call', fake):
            self.assertEqual(shoot_delivery.flush()['sent'], 1)
        self.assertEqual(sent[0][1]['chat_id'], 101)
        self.assertEqual(sent[0][1]['reply_markup']['inline_keyboard'][0][0]['callback_data'], 'sb:' + b['id'])
        # Operator presses «Прочитал», then replies to the brief with a question.
        with core.connect() as c:
            self.assertIn('прочитанное', bot.shoot_callback('sb:' + b['id'], 101, c))
            self.assertEqual(bot.shoot_callback('sb:' + b['id'], 102, c), 'Это ТЗ назначено другому оператору')
            msg = {'chat': {'id': 101, 'type': 'private'}, 'from': {'id': 101}, 'text': 'Где парковка?', 'reply_to_message': {'message_id': 501}}
            self.assertEqual(bot.handle(msg, c), 'Вопрос передан менеджеру.')
            # A photo without a reply goes to the only active shoot.
            photo = {'chat': {'id': 101, 'type': 'private'}, 'from': {'id': 101}, 'photo': [{'file_id': 'small', 'file_size': 1}, {'file_id': 'big', 'file_size': 9}]}
            self.assertIn('отправлено менеджеру', bot.handle(photo, c))
            self.assertIn('добавлено', bot.handle(dict(photo, photo=[{'file_id': 'side', 'file_size': 5}]), c))
            check = c.execute('SELECT * FROM setup_check').fetchone()
            self.assertEqual(json.loads(check['photos']), [['tg', 'big'], ['tg', 'side']])
            # A stranger's photo is refused.
            self.assertIn('только от оператора', bot.handle(dict(photo, chat={'id': 555, 'type': 'private'}, **{'from': {'id': 555}}), c))
        sent.clear()
        with patch.object(bot, 'call', fake):shoot_delivery.flush()
        kinds = [m for m, _ in sent]
        self.assertIn('sendPhoto', kinds)
        setup_msg = next(p for m, p in sent if m == 'sendPhoto' and 'reply_markup' in p)
        self.assertEqual(setup_msg['chat_id'], 900)
        with core.connect() as c:
            self.assertEqual(bot.shoot_callback(f"sc:{check['id']}:ok", 555, c), 'Нет права принимать кадр по этой съёмке.')
            self.assertIn('Кадр принят', bot.shoot_callback(f"sc:{check['id']}:ok", 900, c))
            self.assertEqual(shoots.view(c, self.mgr, sid)['status'], 'filming')
            self.assertEqual(shoots.view(c, self.mgr, sid)['messages'][0]['body'], 'Где парковка?')

    def test_day_plan_and_window(self):
        sid = self.shoot(self.op1)
        with core.connect() as c:
            a = shoots.save_location(c, self.mgr, sid, {'name': 'Кабинет'})['id']
            b = shoots.save_location(c, self.mgr, sid, {'name': 'Двор'})['id']
            shoots.set_schedule(c, self.mgr, sid, {'start': '09:00', 'window_end': '15:00', 'points': [
                {'location_id': a, 'interview': True}, {'location_id': b, 'beauty': True, 'travel': 10}]})
            d = shoots.view(c, self.e1, sid)['day']
            # 15 arrive + 120 setup + 90 interview + 10 travel + 15 arrive + 120 beauty + 30 wrap = 400 min
            self.assertEqual([x['kind'] for x in d['blocks']], ['arrive', 'setup', 'interview', 'travel', 'arrive', 'beauty', 'wrap'])
            self.assertEqual((d['total'], d['end'], d['fits']), (400, '15:40', False))
            self.assertEqual(d['blocks'][3]['where'], 'Двор')
            shoots.set_timing_norms(c, self.mgr, self.oid, {'setup': 60, 'interview': 60, 'arrive': 0, 'beauty': 60, 'wrap': 0, 'travel': 20})
            d = shoots.view(c, self.mgr, sid)['day']
            self.assertEqual((d['total'], d['fits']), (190, True))
            for bad in ({'start': '9am'}, {'points': [{'label': 'X'}]}, {'points': [{'interview': True}]}, {'points': [{'label': 'X', 'interview': True, 'travel': -1}]}):
                with self.assertRaises(ValueError): shoots.set_schedule(c, self.mgr, sid, bad)
            with self.assertRaises(PermissionError): shoots.set_schedule(c, self.prod, sid, {'points': []})
            with self.assertRaises(PermissionError): shoots.set_timing_norms(c, self.prod, self.oid, {})
            with self.assertRaises(ValueError): shoots.set_timing_norms(c, self.mgr, self.oid, {'setup': 'two hours'})

    def test_print_pack_for_producer(self):
        with core.connect() as c:
            shoots.import_board(c, self.mgr, self.oid, BOARD)
            pack = shoots.print_pack(c, self.prod, self.oid)
            with self.assertRaises(PermissionError): shoots.print_pack(c, self.stranger, self.oid)
        self.assertEqual(pack['title'], 'Интервью')
        sf = next(s for s in pack['shoots'] if s['city'] == 'Стэнфорд')
        self.assertEqual([l['name'] for l in sf['locations']], ['Кабинет'])  # rejected rooms are left out
        self.assertNotIn('messages', sf)
        self.assertEqual(pack['films'][0]['shoots'], [sf['id']])

    def test_stale_brief_notice_is_dropped(self):
        sid = self.shoot(self.op1)
        with core.connect() as c:
            shoots.publish_brief(c, self.mgr, sid, 'v1'); shoots.publish_brief(c, self.mgr, sid, 'v2')
        sent = []
        with patch.object(bot, 'call', lambda m, p: sent.append(p) or {'message_id': 1}):shoot_delivery.flush()
        self.assertEqual(len(sent), 1); self.assertIn('версия 2', sent[0]['text'])


if __name__ == '__main__':
    unittest.main()
