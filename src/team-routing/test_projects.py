import unittest, tempfile, pathlib, json
from unittest.mock import patch
import core, auth, documents, projects

class ProjectTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); r = pathlib.Path(self.tmp.name)
        self.patches = [patch.object(core, 'DB', r / 'core.sqlite'), patch.object(auth, 'DB', r / 'auth.sqlite')]
        for p in self.patches: p.start()
        core.init(); auth.init()
        self.owner_id = auth.create_user('owner', 'test-password-long', 'owner')
        self.mgr_id = auth.create_user('mgr', 'test-password-long', 'manager')
        self.other_id = auth.create_user('other', 'test-password-long', 'manager')
        self.prod_id = auth.create_user('producer', 'test-password-long', 'manager')
        self.owner = {'id': self.owner_id, 'role': 'owner', 'permissions': ['*']}
        self.mgr = {'id': self.mgr_id, 'role': 'manager', 'permissions': ['tasks:approve']}
        self.other = {'id': self.other_id, 'role': 'manager', 'permissions': ['tasks:approve']}
        self.prod = {'id': self.prod_id, 'role': 'manager', 'permissions': ['tasks:approve']}
        with core.connect() as c:
            self.cam = self.person(c, 'Оператор Один', ['camera'], verified=1)
            self.cam2 = self.person(c, 'Оператор Два', ['camera'], verified=1)
            self.unverified = self.person(c, 'Новичок', ['camera'], verified=0)

    def person(self, c, name, roles, verified):
        ident = core.uid()
        profile = {'roles': roles, 'skills': [], 'city': 'Москва', 'mobility': 'travel', 'tasks': ['shoot'], 'rate': 5000, 'rate_unit': 'shift8', 'currency': 'RUB'}
        c.execute('INSERT INTO specialist(id,name,profile,verified,created_at) VALUES(?,?,?,?,?)', (ident, name, json.dumps(profile), verified, core.now()))
        return ident

    def tearDown(self):
        for p in reversed(self.patches): p.stop()
        self.tmp.cleanup()

    def make(self, actor=None, **extra):
        body = dict(title='Между странами', kind='shoot', city='Москва, Тбилиси', start='2099-12-20T10:00', end='2099-12-22T20:00', timezone='Europe/Moscow', brief='Выпуск ток-шоу'); body.update(extra)
        with core.connect() as c: return projects.create(c, actor or self.mgr, body)['order_id']

    def test_create_with_link_and_visibility(self):
        oid = self.make(links=[{'title': 'Документ продюсера', 'url': 'https://docs.google.com/document/d/abc/edit'}])
        with core.connect() as c:
            card = projects.card(c, self.mgr, oid)
            self.assertEqual(card['links'][0]['title'], 'Документ продюсера'); self.assertEqual(card['level'], 'manager')
            self.assertEqual([p['id'] for p in projects.listing(c, self.mgr)], [oid])
            self.assertEqual(projects.listing(c, self.other), [])
            self.assertEqual(len(projects.listing(c, self.owner)), 1)
            with self.assertRaises(PermissionError): projects.card(c, self.other, oid)

    def test_link_validation(self):
        oid = self.make()
        with core.connect() as c:
            for bad in ('javascript:alert(1)', 'ftp://x.y/z', 'https://a b.c', '', None):
                with self.assertRaises(ValueError): projects.add_link(c, self.mgr, oid, 't', bad)

    def test_bad_input_is_rejected(self):
        with core.connect() as c:
            for patch_ in ({'title': ''}, {'kind': 'bogus'}, {'start': '2099-12-22T20:00', 'end': '2099-12-20T10:00'}, {'city': ''}):
                body = dict(title='T', kind='shoot', city='C', start='2099-12-20T10:00', end='2099-12-21T10:00', timezone='UTC'); body.update(patch_)
                with self.assertRaises(ValueError): projects.create(c, self.mgr, body)
            with self.assertRaises(PermissionError): projects.create(c, {'id': 'x', 'role': 'employee'}, {})

    def test_producer_sees_but_cannot_change(self):
        oid = self.make()
        with core.connect() as c:
            projects.add_producer(c, self.mgr, oid, self.prod_id)
            self.assertEqual(projects.card(c, self.prod, oid)['level'], 'producer')
            self.assertEqual([p['id'] for p in projects.listing(c, self.prod)], [oid])
            projects.add_link(c, self.prod, oid, 'От продюсера', 'https://example.com/x')
            with self.assertRaises(PermissionError): projects.add_role(c, self.prod, oid, 'camera', 1000)
            with self.assertRaises(PermissionError): projects.add_producer(c, self.prod, oid, self.other_id)
            with self.assertRaises(PermissionError): projects.remove_link(c, self.prod, oid, 'x')
            with self.assertRaises(ValueError): projects.add_producer(c, self.mgr, oid, self.owner_id)

    def test_producer_reads_project_documents_only(self):
        oid = self.make()
        import base64
        with core.connect() as c:
            projects.add_producer(c, self.mgr, oid, self.prod_id)
            documents.schema(c)
            documents.upload(c, self.mgr, 'order', oid, 'call_sheet', 'Вызывной лист', 'sheet.txt', base64.b64encode(b'hello').decode())
            self.assertEqual(len(documents.listing(c, self.prod, oid)), 1)
            self.assertEqual(documents.listing(c, self.other, oid), [])

    def test_direct_assignment_and_conflicts(self):
        oid = self.make(); oid2 = self.make(title='Параллельный')
        with core.connect() as c:
            slot = projects.add_role(c, self.mgr, oid, 'camera', 20000)['slot_id']
            slot2 = projects.add_role(c, self.mgr, oid, 'camera', 20000)['slot_id']
            projects.assign(c, self.mgr, oid, slot, self.cam)
            card = projects.card(c, self.mgr, oid)
            self.assertEqual(card['slots'][0]['assigned']['name'], 'Оператор Один')
            with self.assertRaises(ValueError): projects.assign(c, self.mgr, oid, slot2, self.cam)        # same person, same dates, already busy
            with self.assertRaises(ValueError): projects.assign(c, self.mgr, oid, slot2, self.unverified)   # not verified
            slot3 = projects.add_role(c, self.mgr, oid2, 'camera', 20000)['slot_id']
            with self.assertRaises(ValueError): projects.assign(c, self.mgr, oid2, slot3, self.cam)         # overlapping project
            projects.assign(c, self.mgr, oid, slot2, self.cam2)
            self.assertEqual(c.execute('SELECT status FROM orders WHERE id=?', (oid,)).fetchone()[0], 'staffed')
            with self.assertRaises(PermissionError): projects.assign(c, self.other, oid, slot2, self.cam)

    def test_unassign_frees_the_role(self):
        oid = self.make()
        with core.connect() as c:
            slot = projects.add_role(c, self.mgr, oid, 'camera', 20000)['slot_id']
            projects.assign(c, self.mgr, oid, slot, self.cam)
            projects.unassign(c, self.mgr, oid, slot)
            self.assertIsNone(projects.card(c, self.mgr, oid)['slots'][0]['assigned'])
            projects.assign(c, self.mgr, oid, slot, self.cam2)
            self.assertEqual(projects.card(c, self.mgr, oid)['slots'][0]['assigned']['name'], 'Оператор Два')

    def test_manual_team_does_not_trigger_offers(self):
        oid = self.make()
        with core.connect() as c: projects.add_role(c, self.mgr, oid, 'camera', 20000)
        core.tick()
        with core.connect() as c: self.assertEqual(c.execute('SELECT COUNT(*) FROM offer').fetchone()[0], 0)


import threading, http.client, server
from http.server import ThreadingHTTPServer

class ProjectHttpTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); r = pathlib.Path(self.tmp.name)
        self.patches = [patch.object(core, 'DB', r / 'core.sqlite'), patch.object(auth, 'DB', r / 'auth.sqlite')]
        for p in self.patches: p.start()
        core.init(); auth.init()
        with core.connect() as c:
            sid = core.uid(); c.execute('INSERT INTO specialist(id,name,profile,verified,created_at) VALUES(?,?,?,?,?)', (sid, 'Сотрудник', json.dumps({'roles': ['camera']}), 1, core.now()))
        auth.create_user('mgr', 'test-password-long', 'manager'); auth.create_user('emp', 'test-password-long', 'employee', specialist_id=sid)
        self.prod_id = auth.create_user('producer', 'test-password-long', 'manager')
        self.http = ThreadingHTTPServer(('127.0.0.1', 0), server.Handler); self.port = self.http.server_port
        self.t = threading.Thread(target=self.http.serve_forever, daemon=True); self.t.start()

    def tearDown(self):
        self.http.shutdown(); self.http.server_close(); self.t.join()
        for p in reversed(self.patches): p.stop()
        self.tmp.cleanup()

    def request(self, path, body=None, cookie=None, csrf=True):
        c = http.client.HTTPConnection('127.0.0.1', self.port); h = {}
        if body is not None: h['Content-Type'] = 'application/json'
        if csrf: h['X-Local-Session'] = server.SESSION
        if cookie: h['Cookie'] = cookie
        c.request('POST' if body is not None else 'GET', path, json.dumps(body) if body is not None else None, h)
        r = c.getresponse(); out = (r.status, r.read(), r.getheader('Set-Cookie'), r.getheader('Location')); c.close(); return out

    def login(self, name):
        status, _, cookie, _ = self.request('/api/login', {'username': name, 'password': 'test-password-long'}, csrf=False)
        self.assertEqual(status, 200); return cookie.split(';')[0]

    def test_manager_creates_project_over_http_and_employee_is_blocked(self):
        mgr = self.login('mgr')
        status, raw, _, _ = self.request('/api/projects/create', {'title': 'Между странами', 'kind': 'shoot', 'city': 'Москва', 'start': '2099-12-20T10:00', 'end': '2099-12-21T10:00', 'timezone': 'Europe/Moscow', 'links': [{'title': 'Док', 'url': 'https://docs.google.com/document/d/x/edit'}]}, cookie=mgr)
        self.assertEqual(status, 200, raw); oid = json.loads(raw)['order_id']
        status, raw, _, _ = self.request('/api/projects/get', {'order': oid}, cookie=mgr)
        self.assertEqual(json.loads(raw)['links'][0]['title'], 'Док')
        self.assertEqual(self.request('/api/projects/add', {}, cookie=mgr)[0], 404)
        status, raw, _, _ = self.request('/api/projects/producer/add', {'order': oid, 'account': self.prod_id}, cookie=mgr); self.assertEqual(status, 200, raw)
        prod = self.login('producer')
        self.assertEqual(self.request('/api/projects/get', {'order': oid}, cookie=prod)[0], 200)
        self.assertEqual(self.request('/api/projects/assign', {'order': oid, 'slot': 'x', 'specialist': 'y'}, cookie=prod)[0], 403)
        emp = self.login('emp')
        self.assertEqual(self.request('/api/projects/list', {}, cookie=emp)[0], 403)
        self.assertEqual(self.request('/projects', cookie=emp)[0], 303)
        self.assertEqual(self.request('/projects', cookie=mgr)[0], 200)
        self.assertEqual(self.request('/api/projects/list', {})[0], 401)

if __name__ == '__main__': unittest.main()
