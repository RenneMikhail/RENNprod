"""The knowledge folder: words for topics and equipment, links between the files, numbers."""
import pathlib, tempfile, unittest
import knowledge
from knowledge import calc, export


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

    def test_gear_is_not_seen_in_ordinary_words(self):
        for line, want in {'Rosco 216': 'light', 'DJI Transmission': 'video', 'Anton Bauer Dionic 90': 'power', 'Мегафон': 'audio', 'Гримваген': 'transport', 'Караван': 'transport', 'Matthews C-stand': 'light',
                           'Фрост': 'light', 'Чайнабол': 'light', 'Хрень': None, 'сотня метров': None, 'стандартный тариф': None, 'мистер': None}.items():
            with self.subTest(line=line):self.assertEqual((knowledge.gear(line) or {}).get('category'), want)

    def test_roles(self):
        for text, want in {'DoP': ['dop'], 'creative prod': ['producer'], 'Stylist': ['stylist'], 'Оператор-постановщик / монтажёр': ['dop', 'editor'], '2-й режиссёр': ['ad1'], 'звукорежиссёр': ['sound'],
                           'режиссёр монтажа': ['editor'], 'второй оператор': ['camera'], 'видеограф и пилот дрона': ['camera', 'fpv'], 'Стилист по волосам': ['makeup'], 'Paul': [], 'ассистент продюсера': ['admin'], 'ассистент гафера': ['lighting'], 'помощник колориста': [], 'assistant to the director': [], "producer's assistant": [], 'ассистент оператора': ['ac1'],
                           'ассистент режиссёра': ['ad1'], 'композ': ['cg'], 'композитор': ['composer'], 'хромакей': ['cg'], 'кейтеринг': ['catering'], 'продюсер и ассистент колориста': ['producer'], 'всем привет': []}.items():
            with self.subTest(text=text):self.assertEqual(knowledge.roles_of(text), want)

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

    def test_roles_agree(self):
        fields = {f['id'] for f in knowledge.load('fields')['fields']};documents = {d['id'] for d in knowledge.load('documents')['documents']}
        roles = knowledge.names('roles');words = {}
        self.assertEqual({r for d in knowledge.load('departments')['departments'] for r in d['roles']}, set(roles))
        for name in roles:
            r = knowledge.load(f'roles/{name}')
            with self.subTest(role=name):
                self.assertEqual(r['id'], name)
                self.assertLessEqual(set(r['makes']) | set(r['gets']), fields | documents)
                self.assertIsNotNone(knowledge.who_answers(name, {'manager'}))
                for w in r['words']:self.assertEqual(words.setdefault(w.lstrip('='), name), name, w)
                for q in r['questions']:
                    self.assertLessEqual(len(q['text']), 120);self.assertLessEqual(set(q['fills']) | set(q['needs']), fields)

    def test_formats_agree(self):
        roles = set(knowledge.names('roles'));self.assertLessEqual({'podcast', 'interview', 'report', 'commercial', 'event'}, set(knowledge.names('formats')))
        for name in knowledge.names('formats'):
            with self.subTest(format=name):
                for s in knowledge.load(f'formats/{name}')['stages']:
                    self.assertLessEqual(set(s['joins']) | {d['who'] for d in s['decisions']} | {h['from'] for h in s['handoffs']} | {t for h in s['handoffs'] for t in h['to']}, roles)

    def test_every_fact_has_a_known_source(self):
        known = {s['id'] for s in knowledge.load('sources')['sources']} | {'inference'}
        def bases(x):
            if isinstance(x, dict):yield from ([x['basis']] if 'basis' in x else []);yield from (b for v in x.values() for b in bases(v))
            if isinstance(x, list):yield from (b for v in x for b in bases(v))
        for folder in ('roles', 'formats'):
            for name in knowledge.names(folder):
                with self.subTest(name=name):
                    data = knowledge.load(f'{folder}/{name}');self.assertLessEqual(set(bases(data)) | set(data['sources']), known)
        self.assertLessEqual({l['basis'] for l in knowledge.load('links')['links']} | {m['source'] for m in knowledge.load('camera_modes')['modes']}, known)

    def test_sources_say_who_speaks_and_opinions_have_a_strong_one(self):
        data = knowledge.load('sources');level = {s['id']: s['level'] for s in data['sources']};roles = set(knowledge.names('roles'))
        self.assertEqual(len(level), len(data['sources']));self.assertLessEqual(set(level.values()), set(data['levels']))
        for s in data['sources']:
            with self.subTest(source=s['id']):self.assertTrue(s['level'] == 'weak' or s['url'].startswith('https://'))
        for name in roles:
            with self.subTest(role=name):self.assertTrue([e for e in knowledge.load(f'roles/{name}')['experts'] if level[e['basis']] != 'weak'])
        for d in knowledge.load('debates')['debates']:
            with self.subTest(debate=d['id']):self.assertLessEqual(set(d['roles']), roles);self.assertGreater(len(d['views']), 1);self.assertLessEqual({v['basis'] for v in d['views']}, set(level))
        for v in knowledge.load('videos')['videos']:self.assertLessEqual(set(v['roles']), roles)

    def test_links_agree(self):
        fields = {f['id'] for f in knowledge.load('fields')['fields']};documents = {d['id'] for d in knowledge.load('documents')['documents']};roles = set(knowledge.names('roles'))
        for l in knowledge.load('links')['links']:
            with self.subTest(link=l['id']):
                self.assertLessEqual(set(l['when_changed']) | set(l['needs']), fields);self.assertLessEqual(set(l['makes']), fields | documents)
                self.assertLessEqual({*l['tell'], l['confirm']}, roles)
                if l['calc']:self.assertTrue(callable(getattr(calc, l['calc'])))


class CalcTests(unittest.TestCase):
    def test_footage(self):
        self.assertEqual(calc.footage_gb(100, 90, spare=1), 67.5)
        self.assertEqual(calc.footage_gb(100, 90, cameras=2, spare=1), 135)
        self.assertEqual(calc.bitrate('XAVC S-I', '4K', 25, 'Sony FX3'), 250)
        self.assertEqual(calc.bitrate('ProRes 422 HQ', 'UHD', 24), 707);self.assertEqual(calc.bitrate('ProRes 422 HQ', 'UHD', 23.98, 'ARRI ALEXA 35'), 817)

    def test_unknown_mode_is_not_guessed(self):
        self.assertIsNone(calc.bitrate('Blackmagic RAW', '6K', 24, 'Pyxis'));self.assertIsNone(calc.bitrate('XAVC S-I', '4K', 25))

    def test_drives_and_cards(self):
        self.assertEqual(calc.drives(800), {'size_tb': 1, 'per_copy': 1, 'total': 3});self.assertEqual(calc.drives(950)['size_tb'], 2)
        self.assertEqual(calc.drives(20000), {'size_tb': 16, 'per_copy': 2, 'total': 6});self.assertEqual(calc.cards(250, 120, 160, cameras=2), 4)
        self.assertEqual(calc.copy_hours(900, 250), 2.0)

    def test_minutes_power_upload_day(self):
        self.assertEqual(calc.record_minutes(10, 'interview', cameras=2), 20);self.assertIsNone(calc.record_minutes(10))
        self.assertEqual(calc.power([(600, 4), (300, 2)], 3500), {'need_w': 3000, 'limit_w': 2800, 'fits': False});self.assertIsNone(calc.power([(600, 1)])['fits'])
        self.assertTrue(calc.upload(6, 12)['fits']);self.assertEqual(calc.day_minutes(20, 15), 540)


class QuestionsTests(unittest.TestCase):
    known = ['date', 'location', 'camera_model']

    def test_each_question_goes_to_one_person_who_is_there(self):
        asked = knowledge.questions(['producer', 'camera', 'editor'], 3, 'prep', self.known, 'podcast')
        self.assertLessEqual({q['ask'] for q in asked}, {'producer', 'camera', 'editor'});self.assertEqual(len({q['id'] for q in asked}), len(asked))
        self.assertIn(('dop', 'camera'), {(q['role'], q['ask']) for q in asked})

    def test_known_answers_and_big_shoot_questions_are_not_asked(self):
        asked = knowledge.questions(['manager', 'camera'], 2, 'prep', self.known, 'interview')
        self.assertFalse({'line_producer', 'ad1', 'logistics', 'stream_tech', 'vfx_supervisor'} & {q['role'] for q in asked})
        again = knowledge.questions(['manager', 'camera'], 2, 'prep', self.known + [f for q in asked for f in q['fills']], 'interview')
        self.assertFalse({q['id'] for q in asked if q['fills']} & {q['id'] for q in again})

    def test_checks_and_approvals_come_out_and_do_not_fill_the_field_again(self):
        asked = {q['id']: q for q in knowledge.questions(['producer', 'art'], 20, 'estimate', ['gear_list', 'gear_cost', 'art_budget'], 'commercial')}
        self.assertEqual((asked['producer.3']['kind'], asked['producer.3']['fills'], asked['producer.3']['about']), ('approve', [], ['art_budget']));self.assertIn('producer.2', asked)
        asked = {q['id']: q for q in knowledge.questions(['sound', 'manager'], 5, 'prep', ['sound_people'], 'interview')}
        self.assertEqual(asked['sound.1']['kind'], 'check')
        self.assertFalse([q for q in knowledge.questions(['manager'], 5, 'confirm', ['shoot_date', 'address', 'start_time'], 'interview') if q['id'] in ('manager.2', 'manager.3', 'manager.4')])

    def test_every_question_can_come_out(self):
        fields = {f['id'] for f in knowledge.load('fields')['fields']}
        for name in knowledge.names('roles'):
            for q in knowledge.load(f'roles/{name}')['questions']:
                if q['kind'] == 'card':continue
                known = fields - set(q['fills']) | set(q['needs'])
                with self.subTest(question=q['id']):self.assertIn(q['id'], {x['id'] for x in knowledge.questions([name], 30, q['stage'], known, next(iter(knowledge.load('question_scope')['only'].get(q['id'], [])), None))})

class ExportTests(unittest.TestCase):
    def test_markdown_for_other_projects(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(export.write(folder), ['base.md', 'montage.md'])
            montage, base = [pathlib.Path(folder, f).read_text(encoding='utf-8') for f in ('montage.md', 'base.md')]
        self.assertIn('## Монтажёр', montage);self.assertNotIn('## Гафер', montage);self.assertIn('## Гафер', base)
        rule = knowledge.load('roles/editor')['rules'][0]
        self.assertIn(rule['text'], montage);self.assertIn(f"стр. {rule['page']})", montage)


if __name__ == '__main__':unittest.main()
