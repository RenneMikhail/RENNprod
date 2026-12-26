import json, unittest
from unittest.mock import patch
import ai, chats, core, deals, edits, intake_delivery, public_links, worker
from test_chats import Base as ChatBase

MONEY = {'client_price': 3000, 'client_currency': 'USD', 'editor_cost': 80000, 'editor_currency': 'RUB'}


class EditBase(ChatBase):
    def setUp(self):
        super().setUp()
        with core.connect() as c:edits.schema(c);deals.schema(c)

    def run_(self, fn, *args, **kw):
        with core.connect() as c:return fn(c, *args, **kw)

    def order(self, **extra):
        ident = self.run_(edits.save, self.mgr, {'title': 'Launch film', 'client_name': 'SECRET-CLIENT', 'client_contact': 'secret@client', 'editor_name': 'SECRET-EDITOR', 'editor_contact': '@secret_editor', 'brief': 'Собрать ролик', **MONEY, **extra})['id']
        return self.run_(edits.get, self.mgr, ident)


class EditTests(EditBase):
    def review(self):
        o = self.order();self.run_(edits.set_status, self.mgr, o['id'], 'assigned');self.run_(edits.editor_start, o['editor_token']);self.run_(edits.editor_upload, o['editor_token'], 'https://video.example/1.mp4', 'готово')
        return self.run_(edits.get, self.mgr, o['id'])

    def test_whole_round_goes_through_the_manager(self):
        o = self.review();v = o['versions'][0]['id'];self.assertEqual((o['status'], o['turn']), ('internal_review', 'manager'))
        self.assertEqual(self.run_(edits.public, o['client_token'])['versions'], [])
        with self.assertRaises(ValueError):self.run_(edits.client_answer, o['client_token'], v, True)
        self.run_(edits.send_version, self.mgr, v);self.run_(edits.client_answer, o['client_token'], v, False, [{'ms': 85000, 'text': 'Make the logo bigger'}])
        self.assertEqual(self.run_(edits.public, o['editor_token'])['versions'][0]['comments'], [])
        with self.assertRaises(ValueError):self.run_(edits.client_answer, o['client_token'], v, True)
        with patch.object(ai, 'ask_json', return_value={'ru': 'Сделать логотип крупнее'}):self.assertTrue(worker.translate_next());self.assertFalse(worker.translate_next())
        c = self.run_(edits.get, self.mgr, o['id'])['versions'][0]['comments'][0];self.assertEqual((c['text'], c['text_ru']), ('Make the logo bigger', 'Сделать логотип крупнее'))
        self.run_(edits.pass_on, self.mgr, v, [{'id': c['id'], 'text': 'Логотип крупнее на 20%'}], 'Проверь звук')
        seen = self.run_(edits.public, o['editor_token'])['versions'][0]['comments'];self.assertEqual([(m['ms'], m['text']) for m in seen], [(85000, 'Логотип крупнее на 20%'), (None, 'Проверь звук')])
        self.assertNotIn('Проверь звук', json.dumps(self.run_(edits.public, o['client_token']), ensure_ascii=False))
        self.run_(edits.editor_done, o['editor_token'], c['id'], True);self.run_(edits.editor_upload, o['editor_token'], 'https://video.example/2.mp4')
        o = self.run_(edits.get, self.mgr, o['id']);self.assertEqual((o['versions'][0]['n'], o['rounds_used']), (2, 1))
        self.run_(edits.send_version, self.mgr, o['versions'][0]['id']);self.run_(edits.client_answer, o['client_token'], o['versions'][0]['id'], True)
        self.assertEqual(self.run_(edits.get, self.mgr, o['id'])['status'], 'approved')
        with self.assertRaises(ValueError):self.run_(edits.editor_upload, o['editor_token'], 'https://video.example/3.mp4')
        notes = [r['chat_id'] for r in self.rows("SELECT chat_id FROM chat_outbox WHERE kind='text'")];self.assertEqual(set(notes), {2});self.assertEqual(len(notes), 4)

    def test_neither_side_learns_about_the_other(self):
        o = self.review();self.run_(edits.send_version, self.mgr, o['versions'][0]['id'])
        client, editor = (json.dumps(self.run_(edits.public, o[k]), ensure_ascii=False) for k in ('client_token', 'editor_token'))
        for hidden in ('SECRET-EDITOR', 'secret_editor', '80000', 'готово', o['editor_token'], 'Собрать'):self.assertNotIn(hidden, client)
        for hidden in ('SECRET-CLIENT', 'secret@client', '3000', o['client_token']):self.assertNotIn(hidden, editor)

    def test_links_and_access(self):
        o = self.order()
        for bad in ('', None, 'x' * 32, o['id']):
            with self.assertRaises(PermissionError):self.run_(edits.public, bad)
        self.run_(edits.new_link, self.mgr, o['id'], 'client')
        with self.assertRaises(PermissionError):self.run_(edits.public, o['client_token'])
        self.run_(edits.public, o['editor_token'])
        with self.assertRaises(PermissionError):self.run_(edits.client_answer, o['editor_token'], 'x', True)
        for fn in (edits.get, lambda c, a, i:edits.set_status(c, a, i, 'paid')):
            with self.assertRaises(PermissionError):self.run_(fn, self.other, o['id'])
        self.assertEqual(self.run_(edits.listing, self.other)['orders'], []);self.assertEqual(len(self.run_(edits.listing, self.owner)['orders']), 1)
        with self.assertRaises(PermissionError):self.run_(edits.listing, {'id': 'x', 'role': 'employee'})

    def test_margin_needs_a_rate(self):
        self.assertIsNone(self.order()['margin']);self.assertEqual(self.order(rate=80, fees=300)['margin'], 1700);self.assertEqual(self.order(editor_currency='USD', editor_cost=700)['margin'], 2300)
        d = self.run_(edits.listing, self.mgr);self.assertEqual((d['margin'], d['margin_unknown']), ({'USD': 4000}, 1))

    def test_bad_input(self):
        for bad in ({'title': ''}, {'client_price': -1}, {'client_price': 1.5}, {'rate': 0}, {'rounds': 99}, {'source_url': 'javascript:alert(1)'}, {'deadline_client': '31.12'}, {'client_currency': 'XXX'}):
            with self.subTest(bad), self.assertRaises(ValueError):self.order(**bad)


class DealTests(EditBase):
    def request(self):
        with core.connect() as c:
            i = intake_delivery.save(c, {'kind': 'client', 'source': 'shooting-landing', 'service': 'editing', 'locale': 'en', 'idea': 'Need a film', 'contact': 'me@client', 'city': 'Austin'});deals.schema(c);return deals.for_intake(c, i)

    def test_from_request_to_editing_order(self):
        t = self.request();p = self.run_(deals.public, t);self.assertEqual((p['state'], p['manager'], p['lang'], p['title']), ('preparing', None, 'en', 'Video editing'))
        self.run_(deals.client_message, t, 'Hello?');d = self.run_(deals.listing, self.mgr)['deals'][0];self.assertTrue(d['waiting']);self.assertEqual(d['contact'], '')
        self.assertEqual({r['chat_id'] for r in self.rows('SELECT chat_id FROM chat_outbox')}, {1})
        with self.assertRaises(ValueError):self.run_(deals.reply, self.mgr, d['id'], 'x')
        self.run_(deals.take, self.mgr, d['id'])
        with self.assertRaises(ValueError):self.run_(deals.take, self.other, d['id'])
        with self.assertRaises(PermissionError):self.run_(deals.get, self.other, d['id'])
        draft = {'id': d['id'], 'title': 'Film', 'lang': 'en', 'summary': 'Edit', 'dates': 'January', 'price_from': 2000, 'price_to': 3000, 'currency': 'USD', 'note': 'SECRET-NOTE',
                 'samples': [{'title': 'A', 'url': 'https://video.example/a', 'label': 'reference'}], 'storyboard': [{'text': 'Opening', 'url': ''}]}
        self.run_(deals.save, self.mgr, draft);self.assertIsNone(self.run_(deals.public, t)['offer'])
        self.run_(deals.send, self.mgr, d['id']);self.run_(deals.public, t, True);self.assertEqual(self.run_(deals.get, self.mgr, d['id'])['viewed_at'], '')
        p = self.run_(deals.public, t);self.assertEqual((p['offer']['price_from'], p['offer']['samples'][0]['label'], p['state']), (2000, 'reference', 'offer'));self.assertNotIn('SECRET-NOTE', json.dumps(p));self.assertTrue(self.run_(deals.get, self.mgr, d['id'])['viewed_at'])
        self.run_(deals.save, self.mgr, {**draft, 'price_from': 2500});self.assertEqual(self.run_(deals.public, t)['offer']['price_from'], 2000)
        self.run_(deals.send, self.mgr, d['id'])
        with self.assertRaises(ValueError):self.run_(deals.client_yes, t, p['version'])
        self.run_(deals.client_yes, t, p['version'] + 1);made = self.run_(deals.to_edit, self.mgr, d['id']);self.assertEqual(self.run_(deals.to_edit, self.mgr, d['id']), made)
        self.assertEqual(self.run_(edits.get, self.mgr, made['id'])['client_lang'], 'en')

    def test_every_sample_says_whose_work_it_is(self):
        base = {'title': 'x', 'samples': [{'title': 'A', 'url': 'https://video.example/a'}]}
        with self.assertRaises(ValueError):self.run_(deals.save, self.mgr, base)
        with self.assertRaises(ValueError):self.run_(deals.save, self.mgr, {'title': 'x', 'price_from': 5, 'price_to': 1})
        ident = self.run_(deals.save, self.mgr, {'title': 'x'})['id']
        with self.assertRaises(ValueError):self.run_(deals.send, self.mgr, ident)

    def test_client_messages_are_capped(self):
        t = self.request()
        for _ in range(50):self.run_(deals.client_message, t, 'x')
        with self.assertRaises(ValueError):self.run_(deals.client_message, t, 'x')


class OutageTests(EditBase):
    def test_the_group_is_told_once(self):
        self.bind();self.say('Снимаем завтра в 12');worker.outage(True);worker.outage(True);count = lambda:len(self.rows("SELECT 1 FROM chat_outbox WHERE payload LIKE '%временно не работает%'"));self.assertEqual(count(), 0)
        with core.connect() as c:c.execute("UPDATE ai_outage SET since='2000'")
        worker.outage(True);worker.outage(True);self.assertEqual(count(), 1);worker.outage(False);self.assertEqual(self.rows('SELECT * FROM ai_outage'), [])

    def test_model_server_needs_an_encrypted_way(self):
        with patch.dict('os.environ', {'RENN_AI_ALLOW_HOSTS': 'gpu.renn.example,100.70.1.2,8.8.8.8'}):
            ai._check_host('https://gpu.renn.example/v1');ai._check_host('http://100.70.1.2:11434/v1')
            for url in ('http://gpu.renn.example/v1', 'http://8.8.8.8/v1', 'http://100.70.1.3/v1'):
                with self.subTest(url), self.assertRaises(ai.Unavailable):ai._check_host(url)

    def test_invented_place_and_unclear_words(self):
        self.bind();self.say('Снимаем в понедельник после обеда на Китай-городе');self.analyze({'day_words': 'в понедельник', 'time_words': 'после обеда', 'place': 'Патриаршие пруды'})
        e = self.rows('SELECT * FROM calendar_event')[0];self.assertEqual((e['place'], e['start_time']), ('', ''));self.assertIn('после обеда', self.rows('SELECT quote FROM proposal')[0]['quote'].split('время не понял')[1])
        self.say('перенесли на следующей неделе');self.analyze({'action': 'update', 'ref': 'E1', 'day_words': 'на следующей неделе'})
        self.assertTrue(any('Какое это число' in r['payload'] for r in self.rows('SELECT payload FROM chat_outbox')))

    def test_number_endings_and_misquoted_dates(self):
        self.agreed();self.say('Перенесли на 30-е, время то же');self.analyze({'action': 'update', 'ref': 'E1', 'day_words': '30-го'})
        self.assertEqual(self.rows('SELECT day FROM calendar_event')[0]['day'], '2099-12-30')
        self.say('Съёмку переносим');self.analyze({'action': 'update', 'ref': 'E1', 'day_words': 'в четверг'});self.assertIn('Какое это число', self.rows('SELECT payload FROM chat_outbox ORDER BY id DESC LIMIT 1')[0]['payload'])
        self.assertEqual(self.rows('SELECT day FROM calendar_event')[0]['day'], '2099-12-30')

    def test_misspelt_words_weeks_and_copied_dates(self):
        self.bind();self.say('Снимаем послезафтра в 12, ок?');self.analyze({'day_words': 'послезавтра', 'time_words': 'в 12'});self.assertEqual(self.rows('SELECT day FROM calendar_event')[0]['day'], '2099-12-28')
        self.say('Давайте в 14');self.analyze({'action': 'update', 'ref': 'E1', 'day_words': 'пн', 'time_words': 'в 14'})
        self.assertEqual(self.rows('SELECT start_time FROM calendar_event')[0]['start_time'], '14:00');self.assertFalse(any('Какое это число' in r['payload'] for r in self.rows('SELECT payload FROM chat_outbox')))
        self.say('Созвон через неделю в субботу');self.analyze({'kind': 'call', 'title': 'Созвон', 'day_words': 'в субботу'});self.assertEqual(self.rows("SELECT day FROM calendar_event WHERE kind='call'"), [])  # 2 or 9 January: people say which
        self.say('Интервью 15 января без четверти два');self.analyze({'kind': 'deadline', 'format': 'interview', 'day_words': '15 января без четверти'});self.assertEqual(len(self.rows("SELECT 1 FROM calendar_event WHERE kind='shoot' AND day='2100-01-15' AND start_time='13:45'")), 1)
        self.say('Договорились, встречаемся');self.analyze({'kind': 'meeting', 'title': 'Встреча', 'day_words': 'в среду'});self.assertTrue(any('Какое это число' in r['payload'] for r in self.rows('SELECT payload FROM chat_outbox')));self.assertEqual(self.rows("SELECT 1 FROM calendar_event WHERE kind='meeting'"), [])

    def test_an_hour_given_as_a_day_and_a_place_in_one_word(self):
        self.bind();self.say('Снимаем подкаст в понедельник в 12 на китайгороде');self.analyze({'day_words': 'в понедельник', 'time_words': 'в 12', 'place': 'Китай-город'})
        event = lambda:self.rows('SELECT day,start_time,place FROM calendar_event')[0];self.assertEqual(event(), {'day': '2099-12-28', 'start_time': '12:00', 'place': 'Китай-город'})
        for text, words, extra, want in (('нет, в 14', 'в 14', '', '14:00'), ('нет, в 15:00', 'в 15:00', 'в 15:00', '15:00'), ('нет, в два часа дня', 'в два часа дня', '', '14:00'), ('нет, в 16 часов', 'нет', 'в 16 часов', '16:00')):
            with self.subTest(text):
                card = self.rows("SELECT card_message_id FROM proposal WHERE status='pending'")[0]['card_message_id'];self.say(text, reply=card);self.analyze({'action': 'update', 'ref': 'E1', 'day_words': words, 'time_words': extra})
                self.assertEqual((event()['day'], event()['start_time']), ('2099-12-28', want))
        self.assertFalse(any('Какое это число' in r['payload'] for r in self.rows('SELECT payload FROM chat_outbox')))

    def test_an_arrival_does_not_move_the_shoot(self):
        p = self.agreed();self.press('ag:y:' + p['id'], 2);texts = lambda:[r['payload'] for r in self.rows('SELECT payload FROM chat_outbox')]
        pending = lambda:self.rows("SELECT * FROM proposal WHERE status='pending'")
        for text, words in (('Давайте я подъеду в 15', 'в 15'), ('Опоздаю, буду в 13:30', 'в 13:30')):
            with self.subTest(text):
                before = len(texts());self.say(text);self.analyze({'action': 'update', 'ref': 'E1', 'time_words': words}, {'time_words': words, 'day_words': 'сегодня'})
                self.assertEqual(pending(), []);self.assertEqual(len(texts()), before + 1);self.assertIn('это время приезда', texts()[-1])
        before = len(texts());self.say('Я приеду в 11');self.analyze({'action': 'update', 'ref': 'E1', 'time_words': 'в 11'});self.assertEqual((pending(), len(texts())), ([], before))
        self.say('Я приеду в 15, давайте перенесём съёмку');self.analyze({'action': 'update', 'ref': 'E1', 'day_words': 'сегодня', 'time_words': 'в 15'})
        self.assertEqual(json.loads(pending()[0]['payload'])['start_time'], '15:00');self.assertFalse(any('Какое это число' in t for t in texts()))
        with core.connect() as c:self.assertIn('Предлагает: U50. Решает менеджер.', chats.card(c, c.execute("SELECT * FROM proposal WHERE status='pending'").fetchone())[0])

    def test_an_address_in_a_map_link_is_read_and_survives_an_arrival(self):
        import agreements
        from urllib.parse import quote
        link = 'https://yandex.ru/maps/213/moscow/?ll=37.6%2C55.7&text=' + quote('Примерная улица, 16к2') + '&z=17'
        self.assertEqual(agreements.readable('Вот ' + link), 'Вот адрес по ссылке: Примерная улица, 16к2');self.assertEqual(agreements.readable('https://a.example/x?text=abcd'), 'ссылка')
        self.assertEqual(agreements.readable('https://www.google.com/maps/place/' + quote('Парк Победы') + '/@1,2'), 'адрес по ссылке: Парк Победы')
        p = self.agreed();self.press('ag:y:' + p['id'], 2)
        self.say('Ко скольки сможешь подъехать? Адрес изменился ' + link, user=2);self.say('в 15')
        self.analyze({'action': 'update', 'ref': 'E1', 'day_words': 'послезавтра', 'time_words': 'в 15', 'place': 'Примерная улица, 16к2'})
        waiting = self.rows("SELECT payload FROM proposal WHERE status='pending'");self.assertEqual([json.loads(w['payload']) for w in waiting], [{'place': 'Примерная улица, 16к2'}])
        texts = [r['payload'] for r in self.rows('SELECT payload FROM chat_outbox')];self.assertTrue(any('это время приезда' in t for t in texts));self.assertFalse(any('Какое это число' in t for t in texts))

    def test_roles_are_shown_in_the_group(self):
        self.bind();self.say('Привет');self.say('Привет', user=3);self.say('/roles', user=2);text = self.rows('SELECT payload FROM chat_outbox ORDER BY id DESC LIMIT 1')[0]['payload']
        for line in ('U50: роль не назначена', 'U3: продюсер', 'U2: менеджер проекта'):self.assertIn(line, text)

    def test_a_format_alone_makes_no_card(self):
        self.agreed();before = len(self.rows('SELECT 1 FROM proposal'));self.say('На подкаст беру две петлички');self.analyze({'action': 'update', 'ref': 'E1', 'format': 'podcast'})
        self.assertEqual(len(self.rows('SELECT 1 FROM proposal')), before);self.assertEqual(self.rows('SELECT format FROM calendar_event')[0]['format'], 'podcast')


if __name__ == '__main__':unittest.main()
