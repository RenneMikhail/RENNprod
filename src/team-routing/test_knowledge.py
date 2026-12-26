"""The knowledge folder: words for topics and equipment, links between the files, numbers."""
import unittest
import knowledge


class WordsTests(unittest.TestCase):
    def test_topics(self):
        for title, want in {'СВЕТ': 'light', 'КАМЕРА': 'camera', 'ХУДОЖКА': 'art', 'POST PROD': 'post', 'ПРОДАКШН': 'production', 'КАСТИНГ': 'casting', 'РЕЖИССУРА': 'direction',
                            'ЛОКАЦИЯ': 'location', 'СТИЛЬ': 'style', 'БЭКИ': 'backstage', 'ПРОЕКТ': 'general', 'Звук': 'sound', 'флудилка': 'general'}.items():
            with self.subTest(title=title):self.assertEqual(knowledge.department_of_topic(title), want)

    def test_gear(self):
        for line, want in {'Aputure 600d, 2 шт.': 'light', '4x C-Stand': 'light', 'Френель 650 Вт': 'light', 'Sony FX3': 'camera', 'Объектив Sigma 24-70': 'lens', 'Фильтр ND 82 мм': 'lens',
                           'Карта памяти CFexpress 480 ГБ': 'media', 'Аккумулятор V-mount': 'power', 'Штатив Sachtler': 'support', 'DJI Ronin RS4': 'support', 'Петличка Sennheiser': 'audio',
                           'Кабель XLR 5 м': 'audio', 'Удлинитель 10 м': 'electric', 'Генератор 6 кВт': 'generator', 'Монитор режиссёра 17"': 'video', 'Blackmagic ATEM Mini': 'stream', 'DJI Mavic 3': 'drone',
                           'Долли с рельсами': 'grip', 'Рация Motorola': 'other', 'Хейзер': 'sfx', 'Газель': 'transport', 'Фотофон белый 2,7 м': 'art', 'Гаффер-тейп': 'consumable'}.items():
            with self.subTest(line=line):self.assertEqual((knowledge.gear(line) or {}).get('category'), want)
        for line in ('Привет, во сколько завтра?', 'экран', ''):self.assertIsNone(knowledge.gear(line))

    def test_no_paths_outside(self):
        with self.assertRaises(ValueError):knowledge.load('../../../package')


class FilesTests(unittest.TestCase):
    def test_documents_and_fields_agree(self):
        fields = {f['id']: f for f in knowledge.load('fields')['fields']}
        departments = {d['id'] for d in knowledge.load('departments')['departments']}
        for d in knowledge.load('documents')['documents']:
            with self.subTest(document=d['id']):
                self.assertLessEqual(set(d['fields']) | set(d['ready_when']), set(fields))
                if d['departments'] != 'all':self.assertLessEqual(set(d['departments']), departments)
                if not d['show_prices']:self.assertFalse([f for f in d['fields'] if fields[f]['private']])


if __name__ == '__main__':unittest.main()
