import unittest
from datetime import date, timedelta
import chats, core, kits
from test_chats import Base


class KitTests(Base):
    def setUp(self):
        super().setUp()
        with core.connect() as c:kits.schema(c);self.event = chats.add_event(c, -1, self.oid, {'kind': 'shoot', 'title': 'Съёмка подкаста', 'day': '2099-12-28', 'start_time': '12:00', 'format': 'podcast'})

    def run_(self, fn, *args, **kw):
        with core.connect() as c:return fn(c, *args, **kw)

    def test_every_format_has_a_valid_list(self):
        for f in chats.FORMATS:
            with self.subTest(f):items = self.run_(kits._lines, f, 'Москва');self.assertTrue(items);kits._clean(items)

    def test_unknown_prices_are_never_zero_and_prices_belong_to_a_city(self):
        d = self.run_(kits.estimate, self.mgr, self.event);self.assertGreater(d['totals']['unknown'], 0);self.assertEqual(d['totals']['sums'][0]['currency'], 'RUB')
        far = self.run_(kits.estimate, self.mgr, self.event, city='Барселона');self.assertEqual(far['totals']['sums'], []);self.assertTrue(all(i['price'] is None for i in far['items']))

    def test_currencies_are_not_added_and_old_prices_are_marked(self):
        line = {'category': 'light', 'name': 'Свет', 'qty': 2, 'price': 100, 'currency': 'EUR', 'checked_at': (date.today() - timedelta(days=91)).isoformat()}
        d = self.run_(kits.save_estimate, self.mgr, self.event, 'podcast', 'Барселона', [line, {**line, 'currency': 'USD', 'price_max': 150, 'checked_at': date.today().isoformat()}, {**line, 'on': False}])
        self.assertEqual(d['totals'], {'sums': [{'currency': 'EUR', 'min': 200, 'max': 200}, {'currency': 'USD', 'min': 200, 'max': 300}], 'unknown': 0});self.assertEqual([i['stale'] for i in d['items']], [True, False, True])
        for bad in ({'qty': -1}, {'qty': True}, {'price': 1.5}, {'currency': 'GBP'}, {'category': 'x'}, {'name': ''}):
            with self.subTest(bad), self.assertRaises(ValueError):kits._clean([{**line, **bad}])

    def test_discount_is_for_equipment_only_and_is_remembered(self):
        base = {'qty': 1, 'price': 1000, 'currency': 'RUB'};items = [{**base, 'category': 'camera', 'name': 'Камера'}, {**base, 'category': 'crew', 'name': 'Оператор'}]
        d = self.run_(kits.save_estimate, self.mgr, self.event, 'podcast', 'Москва', items, False, 30);self.assertEqual((d['totals']['sums'][0]['min'], d['after_discount'][0]['min']), (2000, 1700))
        with core.connect() as c:other = chats.add_event(c, -1, self.oid, {'kind': 'shoot', 'day': '2099-12-30', 'format': 'podcast'})
        self.assertEqual(self.run_(kits.estimate, self.mgr, other)['discount'], 30)
        for bad in (-1, 91, 1.5, True, '30'):
            with self.subTest(bad), self.assertRaises(ValueError):self.run_(kits.save_estimate, self.mgr, self.event, 'podcast', 'Москва', items, False, bad)

    def test_template_is_kept_for_the_next_shoot(self):
        self.run_(kits.save_estimate, self.mgr, self.event, 'podcast', 'Москва', [{'category': 'camera', 'name': 'Наша камера', 'qty': 4}], True)
        with core.connect() as c:other = chats.add_event(c, -1, self.oid, {'kind': 'shoot', 'day': '2099-12-30', 'format': 'podcast'})
        self.assertEqual([(i['name'], i['qty']) for i in self.run_(kits.estimate, self.mgr, other)['items']], [('Наша камера', 4)])

    def test_money_is_hidden_from_the_producer_and_the_group(self):
        for who in (self.prod, self.other):
            with self.assertRaises(PermissionError):self.run_(kits.estimate, who, self.event)
        with core.connect() as c:
            p = chats._pending(c, self.event);chats.decide(c, self.mgr, p['id'], True)
            text = chats.card(c, c.execute('SELECT * FROM proposal').fetchone())[0]
        self.assertIn('Техника, черновик', text);self.assertIn('Штатив', text)
        for hidden in ('₽', '4285', 'Оператор'):self.assertNotIn(hidden, text)

    def test_partners_are_private_until_shared(self):
        p = {'name': 'Рентал', 'kind': 'rental', 'city': 'Москва', 'contact': '@rental'};ident = self.run_(kits.save_partner, self.mgr, p)['id']
        self.assertEqual(self.run_(kits.partners, self.owner), [])
        self.run_(kits.save_partner, self.mgr, {**p, 'id': ident, 'shared': True});self.assertEqual(len(self.run_(kits.partners, self.owner)), 1)
        with self.assertRaises(PermissionError):self.run_(kits.save_partner, self.owner, {**p, 'id': ident})
        with self.assertRaises(PermissionError):self.run_(kits.remove_partner, self.owner, ident)
        self.run_(kits.remove_partner, self.mgr, ident);self.assertEqual(self.run_(kits.partners, self.mgr), [])

    def test_texts_name_what_is_missing(self):
        general = self.run_(kits.messages, self.mgr, self.event);self.assertEqual(len(general), 2);self.assertEqual(general[0]['missing'], ['место']);self.assertIn('___', general[0]['text'])
        for city, language, body in (('Москва', 'en', ''), ('Москва', 'ru', 'Нужно {дата}: {список} {другое}'), ('Барселона', 'es', '')):self.run_(kits.save_partner, self.mgr, {'name': language, 'kind': 'rental', 'city': city, 'language': language, 'body': body})
        out = {m['name']: m['text'] for m in self.run_(kits.messages, self.mgr, self.event)}
        self.assertEqual(set(out), {'en', 'ru'});self.assertIn('28.12.2099', out['en']);self.assertIn('28 декабря', out['ru']);self.assertIn('{другое}', out['ru']);self.assertNotIn('Оператор', out['ru'])


if __name__ == '__main__':unittest.main()
