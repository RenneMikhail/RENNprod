"""Chains: the code decides, the model only proposes a written way, edits from Obsidian come back whole."""
import contextlib, copy, io, json, shutil, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import ai, flow, knowledge


class FileTests(unittest.TestCase):
    def test_every_shoot_day_covers_weather_and_lost_material(self):
        for f in (p.stem for p in (knowledge.ROOT / 'formats').glob('*.json')):
            stages = [s['id'] for s in flow._stages(f)]
            if 'day' not in stages:continue
            ways = {e['id'] for b in flow.of_stage(f, 'day') for e in b['exceptions']};self.assertLessEqual({'call.4', 'call.5'}, ways, f)
            self.assertEqual(sum(b['id'] in ('copies', 'copies_day') for s in stages for b in flow.of_stage(f, s)), 1, f)  # the copies are asked about exactly once

    def test_branches_agree_with_the_rest(self):
        fields = {f['id'] for f in knowledge.load('fields')['fields']};roles = set(knowledge.names('roles'));formats = knowledge.names('formats')
        stages = {s['id'] for f in formats for s in flow._stages(f)};ids = [b['id'] for b in flow.branches()]
        self.assertEqual(len(ids), len(set(ids)))
        for b in flow.branches():
            with self.subTest(branch=b['id']):
                self.assertIn(b['stage'], stages);w = b['when'];self.assertEqual(len({'missing', 'known', 'more', 'ask'} & set(w)), 1)
                self.assertLessEqual({f for k in ('missing', 'known', 'more') for f in w.get(k, [])}, fields)
                if b['formats'] != 'all':self.assertLessEqual(set(b['formats']), set(formats))
                for e in (b['then'], *b['exceptions']):self.assertIn(e['who'], roles);self.assertIn(e['to'], stages | {'next'})
                for e in b['exceptions']:self.assertTrue(e['id'].startswith(b['id'] + '.'))

    def test_every_arrow_has_both_ends(self):
        for f in knowledge.names('formats'):
            g = flow.graph(f);ids = [n['id'] for n in g['nodes']]
            with self.subTest(format=f):
                self.assertEqual(len(ids), len(set(ids)));self.assertLessEqual({e[k] for e in g['edges'] for k in ('from', 'to')}, set(ids))
                boxes = [(n['x'], n['y'], n['x'] + n['w'], n['y'] + n['h']) for n in g['nodes']]
                self.assertFalse([1 for i, a in enumerate(boxes) for b in boxes[i + 1:] if a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]], 'cards overlap')


class DecideTests(unittest.TestCase):
    def state(self, stage, facts, answers=None, format='commercial'):return {r['id']: r for r in flow.decide(format, stage, facts, answers)}

    def test_numbers(self):
        self.assertEqual(self.state('estimate', {'estimate_total': '320 000 ₽', 'budget_limit': 300000})['over']['state'], 'then')
        self.assertEqual(self.state('estimate', {'estimate_total': 300000, 'budget_limit': 300000})['over']['state'], 'go')
        self.assertEqual(self.state('prep', {'light_power_w': 8100, 'power_available_w': 10000})['power']['state'], 'then')
        self.assertEqual(self.state('prep', {'light_power_w': 8000, 'power_available_w': 10000})['power']['state'], 'go')
        for unknown in ({}, {'estimate_total': 5}, {'estimate_total': '200–300 тысяч', 'budget_limit': 250000}, {'estimate_total': '5000 €', 'budget_limit': '300 000 ₽'}, {'estimate_total': True, 'budget_limit': 5}):self.assertEqual(self.state('estimate', unknown)['over']['state'], 'ask', unknown)

        self.assertEqual(self.state('prep', {'light_power_w': '9 кВт', 'power_available_w': '10 000 Вт'})['power']['state'], 'then')

    def test_no_is_not_a_filled_field(self):
        self.assertEqual([self.state('prep', {'location_permit': v, 'risks': v})[i]['state'] for v in ('Пока нет.', 'есть, до 18:00') for i in ('permit', 'risk')], ['then', 'go', 'go', 'then'])

    def test_fields_and_answers(self):
        row = self.state('prep', {})['place'];self.assertEqual((row['state'], row['who'], row['to']), ('then', 'location', 'prep'))
        self.assertEqual(self.state('prep', {'location': 'Студия'})['place']['state'], 'go')
        self.assertEqual([self.state('day', {}, a)['call']['state'] for a in ({}, {'call': True}, {'call': False})], ['ask', 'go', 'then'])

    def test_way_to_a_stage_that_is_not_there(self):
        self.assertEqual(flow.target('podcast', 'approve', 'edit'), 'edit');self.assertEqual(flow.target('podcast', 'edit', 'estimate'), 'approve');self.assertIsNone(flow.target('podcast', 'deliver', 'next'))


class ExceptionTests(unittest.TestCase):
    def ask(self, way, quote, message='Гость застрял в пробке, будет через час'):
        with patch.object(ai, 'ask_json', return_value={'way': way, 'quote': quote}) as asked:
            out = flow.exception('interview', 'day', message);self.schema = asked.call_args[0][2];return out

    def test_only_written_ways(self):
        out = self.ask('call.1', 'застрял в пробке');self.assertEqual((out['who'], out['to']), ('director', 'handover'))
        self.assertEqual(set(self.schema['properties']['way']['enum']), {'call.1', 'call.2', 'call.3', 'call.4', 'call.5', 'none'})
        self.assertIsNone(self.ask('none', ''));self.assertIsNone(self.ask('call.9', 'застрял'))

    def test_words_that_nobody_said(self):self.assertIsNone(self.ask('call.2', 'камера сломалась'));self.assertIsNone(self.ask('call.1', ' '))


class ObsidianTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.dir = Path(self.tmp.name)
        shutil.copytree(knowledge.ROOT, self.dir / 'knowledge')
        for p in (patch.object(knowledge, 'ROOT', self.dir / 'knowledge'), patch.object(flow, 'BRANCHES', self.dir / 'knowledge' / 'branches.json')):p.start();self.addCleanup(p.stop)
        knowledge.load.cache_clear();self.addCleanup(knowledge.load.cache_clear)
        self.vault = self.dir / 'vault';self.run_('export', self.vault);self.podcast = self.vault / 'Видеоподкаст.canvas'

    def run_(self, *a):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):self.code = flow.main([str(x) for x in a])
        return out.getvalue()

    def edit(self, change, file=None):
        file = file or self.podcast;c = json.loads(file.read_text());change(c, {n['id']: n for n in c['nodes']});file.write_text(json.dumps(c))

    def branch(self, i):return next(b for b in flow.branches() if b['id'] == i)

    def test_nothing_changed(self):
        for f in knowledge.names('formats'):self.assertEqual(flow.from_canvas(f, flow.to_canvas(f))[1:], ([], []), f)

    def test_texts_role_arrow_and_place(self):
        def change(c, n):
            n['then:place']['text'] = '**То** Показать пять вариантов\n\nРешает: Продюсер';n['then:place']['x'] = 5000
            c['edges'] = [e for e in c['edges'] if e['fromNode'] != 'then:place'] + [{'id': 'z', 'fromNode': 'then:place', 'toNode': 'stage:idea'}]
        self.edit(change);before = copy.deepcopy(flow.branches());self.assertIn('пять вариантов', self.run_('check', self.podcast));self.assertEqual(flow.branches(), before)
        self.run_('apply', self.podcast);self.assertEqual(self.branch('place')['then'], {'text': 'Показать пять вариантов', 'who': 'producer', 'to': 'idea'})
        self.assertEqual(sum(a != b for a, b in zip(before, flow.branches())), 1)
        self.run_('export', self.vault);self.assertEqual({n['id']: n for n in json.loads(self.podcast.read_text())['nodes']}['then:place']['x'], 5000)
        self.assertIn('пять вариантов', (self.vault / 'Интервью.canvas').read_text())

    def test_new_and_removed_exception(self):
        def change(c, n):
            c['nodes'] = [x for x in c['nodes'] if x['id'] != 'exception:call.1'] + [{'id': 'a1', 'type': 'text', 'text': 'Исключение: пошёл дождь\nТо: снимаем под навесом\nРешает: гафер', 'x': 0, 'y': 0, 'width': 200, 'height': 100}]
            c['edges'] = [e for e in c['edges'] if 'exception:call.1' not in (e['fromNode'], e['toNode'])] + [{'id': 'z', 'fromNode': 'if:call', 'toNode': 'a1'}]
        self.edit(change);self.run_('apply', self.podcast);e = self.branch('call')['exceptions']
        self.assertEqual([x['id'] for x in e], ['call.2', 'call.3', 'call.4', 'call.5', 'call.6']);self.assertEqual(e[-1], {'id': 'call.6', 'text': 'снимаем под навесом', 'if': 'пошёл дождь', 'who': 'gaffer', 'to': 'next'})
        self.assertIn('Правок нет', self.run_('check', self.podcast))

    def test_doubt_writes_nothing(self):
        def change(c, n):n['then:place']['text'] = 'То сделать\nРешает: волшебник';c['nodes'].append({'id': 'lost', 'type': 'text', 'text': 'мысль', 'x': 0, 'y': 0, 'width': 9, 'height': 9})
        before = (knowledge.ROOT / 'branches.json').read_bytes();self.edit(change);out = self.run_('apply', self.podcast)
        self.assertIn('волшебник', out);self.assertIn('ни к чему не привязана', out);self.assertEqual(self.code, 1);self.assertEqual((knowledge.ROOT / 'branches.json').read_bytes(), before)
        self.assertIn('Видеоподкаст', self.run_('export', self.vault));self.assertIn('волшебник', json.loads(self.podcast.read_text())['nodes'][next(i for i, n in enumerate(json.loads(self.podcast.read_text())['nodes']) if n['id'] == 'then:place')]['text'])

    def test_code_check_is_read_only(self):
        self.edit(lambda c, n:n['if:power'].update(text=n['if:power']['text'].replace('80% от', '50% от')));self.assertIn('программист', self.run_('apply', self.podcast));self.assertEqual(self.branch('power')['when']['share'], 0.8)

    def test_two_canvases(self):
        """The conditions are shared, so an old canvas must not bring old words back."""
        other = self.vault / 'Интервью.canvas'
        self.edit(lambda c, n:n['then:place'].update(text='То Первая правка\nРешает: Продюсер'));self.edit(lambda c, n:n['then:music'].update(text='То Вторая правка\nРешает: Монтажёр'), other)
        self.run_('apply', self.podcast);self.run_('apply', other)
        self.assertEqual((self.branch('place')['then']['text'], self.branch('music')['then']['text']), ('Первая правка', 'Вторая правка'))
        third = self.vault / 'Репортаж.canvas';self.edit(lambda c, n:n['then:place'].update(text='То Третья правка\nРешает: Продюсер'), third)
        self.assertIn('уже поправили', self.run_('apply', third));self.assertEqual(self.branch('place')['then']['text'], 'Первая правка')


if __name__ == '__main__':unittest.main()
