import io, json, unittest, zipfile
from unittest.mock import patch
import ai, bot, chats, core, gear, kits, knowledge, worker
from test_chats import Base, GROUP

LIST = """Загадка 3 шт
КАМЕРА:
Sony FX6 - 2 шт
Объектив Sony GM 24-70 x2
Штатив Sachtler – 2
СВЕТ
1. Aputure 600d Pro 2 шт.
3) Astera Titan комплект 8 шт
Рама 6х6 с фростом
Кабель 32А 25м 4шт
Генератор 60 кВт
Газель 1 шт
Итого: 40 позиций"""


class GearTests(Base):
    def sort(self, answer=('other',)):
        with patch.object(ai, 'ask_json', return_value={'kinds': list(answer)}) as ask:self.assertTrue(worker.gear_next())
        worker.flush();return ask

    def keys(self):return [b['callback_data'] for _, p in self.sent if p.get('chat_id') == 2 and 'список техники' in p.get('text', '') for r in p['reply_markup'].get('inline_keyboard', []) for b in r]

    def files(self):return [p for m, p in self.sent if m == 'file']

    def setUp(self):
        super().setUp()
        p = patch.object(bot, 'send_file', lambda chat, name, raw, caption, thread=None:self.sent.append(('file', {'chat_id': chat, 'name': name, 'raw': raw, 'caption': caption})) or {'message_id': 1});p.start();self.addCleanup(p.stop)

    def test_lines(self):
        for text, want in (('Sony FX6 - 2 шт', ('Sony FX6', 2)), ('Объектив 24-70 x2', ('Объектив 24-70', 2)), ('• 4 x C-stand', ('C-stand', 4)), ('Aputure 600 (2 шт)', ('Aputure 600', 2)), ('Рама 6х6', ('Рама 6х6', 1)), ('Объектив 24-70', ('Объектив 24-70', 1)), ('Микрофон: 3', ('Микрофон', 3))):
            with self.subTest(text):i = gear.line(text);self.assertEqual((i['name'], i['qty']), want)
        for text in ('Итого 5', '+7 900 000 00 00', 'https://a.example', '12.12.2099', ''):self.assertIsNone(gear.line(text))
        self.assertEqual({k: gear.line('1  Aputure 600d   2   4 500   9 000')[k] for k in ('name', 'qty', 'price')}, {'name': 'Aputure 600d', 'qty': 2, 'price': 4500})
        self.assertIsNone(gear.line('Aputure 600d\t2\t4500\t8000')['price'])  # the sum does not agree: no price

    def test_only_the_table_of_a_rental_estimate_is_read(self):
        text = '''                         Адрес: г. Энск, Примерная улица д.1, стр.2
                         Режим работы: круглосуточно, без выходных
   №:     Наименование товаров и услуг:                          Ед.   Кол-во   Цена за     Кол-во     Сумма,
                                                                                 сутки     суток       руб.
    1     Sony a7S III body                                      шт.       1       2500        11        2500
    2     LED прибор Amaran Halo 300X 2700-6500K                 шт.       2        600        11        1200
    3     Стойка на колесах Avenger A5017 Roller Stand 17 (1.0-2.4 м / 12 кг)    шт.    1    150    11    150
    4     Столик для ноутбука Manfrotto MLTSA4301B Laptop Deck   шт.       1        150        2        300
    5     Аккумулятор Sony NP-FZ100                              шт.       1         0         11         0
                                         Итого:                    4000        руб. 00 коп
1. Срок аренды имущества установлен с 22:00 01.02.2030 г. по 22:00 02.02.2030 г.
3. Арендатор возмещает оценочную стоимость'''
        items = gear.parse(text);self.assertEqual([(i['qty'], i['price']) for i in items], [(1, 2500), (2, 600), (1, 150), (1, 150), (1, 0)]);self.assertEqual(items[4]['name'], 'Аккумулятор Sony NP-FZ100');self.assertTrue(gear.looks_like_list(items, ''))

    def test_every_section_of_the_dictionary_exists_in_the_estimate(self):
        for k in knowledge.load('gear_words')['words']:self.assertIn(gear.SAME.get(k, k), kits.CATEGORIES)

    def test_a_list_is_saved_after_a_yes_and_each_gets_his_part(self):
        self.press('ag:y:' + self.agreed()['id'], 2);quiet = len([1 for _, p in self.sent if p.get('chat_id') == GROUP]);self.say(LIST)
        ask = self.sort();self.assertEqual(ask.call_args[0][1], '1. Загадка');self.assertIn('Загадка → Другое', str(self.sent));data = self.keys();self.assertEqual(len(data), 2);self.assertTrue(all(len(d.encode()) <= 64 for d in data))
        self.assertIn('владелец или менеджер', self.press(data[0], 3, chat=2));self.assertEqual(self.rows('SELECT * FROM estimate'), [])
        self.assertEqual(self.press(data[0], 2, chat=2), 'Сохранено');self.assertIn('уже есть решение', self.press(data[0], 2, chat=2));worker.flush()
        items = {i['name']: i for i in json.loads(self.rows('SELECT items FROM estimate')[0]['items'])};self.assertEqual(items['Sony FX6']['qty'], 2);self.assertEqual(items['Загадка']['category'], 'other');self.assertIn('не указано', items['Генератор 60 кВт']['note'])
        self.assertEqual(len(self.files()), 3);full, light, move = [gear.file_text(f['raw'], f['name']) for f in self.files()]
        self.assertIn('Sony FX6', full);self.assertIn('Цена', full);self.assertIn('Aputure', light);self.assertIn('Кабель', light);self.assertNotIn('Sony FX6', light);self.assertNotIn('Цена', light + move);self.assertIn('Газель', move)
        self.assertEqual(len([1 for _, p in self.sent if p.get('chat_id') == GROUP]) - quiet, 1)  # only the reaction to the agreement

    def test_the_gaffer_adds_lines(self):
        self.agreed();self.say(LIST);self.sort();self.press(self.keys()[0], 2, chat=2)
        self.say('Кабель 32А 25м: 6\nC-stand 40: 10\nФрост: 2\nAputure 300d: 1');self.sort();add = next(k for k in self.keys() if k.startswith('gl:a:'));self.press(add, 2, chat=2)
        items = {i['name']: i for i in json.loads(self.rows('SELECT items FROM estimate')[0]['items'])}
        self.assertEqual((items['Кабель 32А 25м']['qty'], items['Sony FX6']['qty'], items['C-stand 40']['note']), (6, 2, 'добавлено: U50'))

    def test_a_list_without_a_shoot_waits_and_talk_is_not_a_list(self):
        self.bind();self.say(LIST);self.sort();self.assertIn('Съёмки в календаре ещё нет', self.sent[-1][1]['text']);self.assertEqual(self.keys() if self.sent[-1][1].get('reply_markup') else [], [])
        self.say('Снимаем в понедельник');self.analyze({'day_words': 'в понедельник'});self.press('ag:y:' + self.rows('SELECT id FROM proposal')[0]['id'], 2);worker.flush()
        self.assertEqual(self.rows('SELECT status FROM gear_list')[0]['status'], 'asked')
        self.say('Привет\nКак дела\nЗавтра увидимся\nКамеру возьму');self.assertEqual(len(self.rows('SELECT 1 FROM gear_list')), 1)

    def test_a_file(self):
        self.agreed();doc = {'file_id': 'd', 'file_name': 'Список техники.xlsx', 'file_size': 9};raw = gear.xlsx([['Наименование', 'Кол-во', 'Цена', 'Сумма'], ['Aputure 600d', 2, 4500, 9000], ['Sony FX6', 1, 7000, 7000], ['Штатив', 2, 500, 1000], ['Микрофон', 1, 300, 300]])
        self.say(document=doc)
        with patch.object(bot, 'download', return_value=raw):self.sort()
        self.press(self.keys()[0], 2, chat=2);items = json.loads(self.rows('SELECT items FROM estimate')[0]['items']);self.assertEqual([(i['name'], i['qty'], i['price']) for i in items if i['category'] == 'light'], [('Aputure 600d', 2, 4500)])
        self.say(document={**doc, 'file_name': 'смета.pdf'})
        with patch.object(bot, 'download', return_value=b'%PDF-1.4'):self.sort()
        self.assertIn('скан или картинка', self.sent[-1][1]['text']);self.assertIsNone(gear.file_text(b'junk', 'a.xlsx'))


if __name__ == '__main__':unittest.main()
