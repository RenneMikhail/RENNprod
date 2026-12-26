import unittest,tempfile,pathlib,threading,http.client,json
from unittest.mock import patch
from http.server import ThreadingHTTPServer
import core,auth,server,projects,shoots
class ShootHTTPTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();r=pathlib.Path(self.tmp.name);self.patches=[patch.object(core,'DB',r/'core.sqlite'),patch.object(auth,'DB',r/'auth.sqlite')]
  for p in self.patches:p.start()
  core.init();auth.init()
  with core.connect() as c:
   self.op=core.uid();self.other=core.uid()
   for i in (self.op,self.other):c.execute('INSERT INTO specialist(id,name,profile,verified,created_at) VALUES(?,?,?,?,?)',(i,'Op '+i[:4],'{}',1,core.now()))
  mid=auth.create_user('manager','test-password-long','manager');auth.create_user('op','test-password-long','employee',specialist_id=self.op);auth.create_user('other','test-password-long','employee',specialist_id=self.other)
  self.mgr={'id':mid,'role':'manager','permissions':['tasks:approve']}
  with core.connect() as c:
   oid=projects.create(c,self.mgr,dict(title='T',kind='shoot',city='X',start='2099-12-10T10:00',end='2099-12-11T10:00',timezone='UTC'))['order_id']
   self.sid=shoots.create_shoot(c,self.mgr,oid,{'city':'Бостон','operator_id':self.op})['id']
  self.http=ThreadingHTTPServer(('127.0.0.1',0),server.Handler);self.port=self.http.server_port;self.t=threading.Thread(target=self.http.serve_forever,daemon=True);self.t.start()
 def tearDown(self):
  self.http.shutdown();self.http.server_close();self.t.join()
  for p in reversed(self.patches):p.stop()
  self.tmp.cleanup()
 def request(self,path,body=None,cookie=None,csrf=True):
  c=http.client.HTTPConnection('127.0.0.1',self.port);headers={'Content-Type':'application/json'} if body is not None else {}
  if csrf:headers['X-Local-Session']=server.SESSION
  if cookie:headers['Cookie']=cookie
  c.request('POST' if body is not None else 'GET',path,json.dumps(body) if body is not None else None,headers);r=c.getresponse();out=(r.status,r.read(),r.getheader('Set-Cookie'));c.close();return out
 def login(self,name):
  return self.request('/api/login',{'username':name,'password':'test-password-long'},csrf=False)[2].split(';')[0]
 def test_calendar_routes(self):
  op=self.login('op');mgr=self.login('manager')
  self.assertEqual(self.request('/api/calendar/list',{})[0],401);self.assertEqual(self.request('/api/calendar/list',{},cookie=op)[0],403)
  self.assertEqual(self.request('/api/calendar/list',{},cookie=mgr,csrf=False)[0],403)
  self.assertEqual(self.request('/flow',cookie=op)[0],303);self.assertEqual(self.request('/flow',cookie=mgr)[0],200);self.assertEqual(self.request('/calendar',cookie=op)[0],303);self.assertEqual(self.request('/calendar',cookie=mgr)[0],200)
  import chats
  with core.connect() as c:
   chats.schema(c);chats.add_event(c,-1,c.execute('SELECT id FROM orders').fetchone()[0],{'kind':'shoot','day':'2099-12-28','start_time':'12:00'})
  e=json.loads(self.request('/api/calendar/list',{},cookie=mgr)[1])['events'][0]
  self.assertEqual(self.request('/api/calendar/decide',{'id':e['waiting']['id'],'yes':True},cookie=op)[0],403)
  self.assertEqual(self.request('/api/calendar/decide',{'id':e['waiting']['id'],'yes':True},cookie=mgr)[0],200)
  self.assertEqual(self.request('/api/calendar/decide',{'id':e['waiting']['id'],'yes':True},cookie=mgr)[0],400)
  self.assertEqual(json.loads(self.request('/api/calendar/list',{},cookie=mgr)[1])['events'][0]['status'],'confirmed')
 def test_client_and_edit_routes(self):
  mgr=self.login('manager');op=self.login('op');post=lambda path,body,**k:self.request(path,body,**k)
  for page in ('/edits','/clients'):self.assertEqual(self.request(page,cookie=mgr)[0],200);self.assertEqual(self.request(page,cookie=op)[0],303)
  for page in ('/offer','/review'):self.assertEqual(self.request(page)[0],200)
  self.assertEqual(post('/api/edits/list',{})[0],401);self.assertEqual(post('/api/edits/list',{},cookie=op)[0],403);self.assertEqual(post('/api/clients/list',{},cookie=op)[0],403)
  r=json.loads(post('/api/intake',{'kind':'client','source':'shooting-landing','service':'reels','locale':'ru','idea':'x','contact':'y','city':'z'})[1]);token=r['page'].split('#')[1]
  self.assertEqual(json.loads(post('/api/public/offer/get',{'token':token})[1])['state'],'preparing')
  self.assertEqual(post('/api/public/offer/get',{'token':token},csrf=False)[0],403);self.assertEqual(post('/api/public/offer/get',{'token':'a'*32})[0],403);self.assertEqual(post('/api/public/offer/message',{'token':token,'text':''})[0],400);self.assertEqual(post('/api/public/nope',{'token':token})[0],404)
  o=json.loads(post('/api/edits/save',{'title':'t'},cookie=mgr)[1]);d=json.loads(post('/api/edits/get',o,cookie=mgr)[1]);self.assertEqual(json.loads(post('/api/public/edit/get',{'token':d['client_token']})[1])['side'],'client')
 def test_kit_routes(self):
  op=self.login('op');mgr=self.login('manager')
  self.assertEqual(self.request('/kit',cookie=mgr)[0],200);self.assertEqual(self.request('/api/kit/partners',{},cookie=op)[0],403)
  self.assertEqual(self.request('/api/kit/partner/save',{'name':'A','kind':'rental','city':'B'},cookie=mgr)[0],200);self.assertEqual(self.request('/api/kit/partner/save',{'name':''},cookie=mgr)[0],400)
  self.assertEqual(len(json.loads(self.request('/api/kit/partners',{},cookie=mgr)[1])['partners']),1);self.assertEqual(self.request('/api/kit/get',{'event':'нет'},cookie=mgr)[0],400)
 def test_operator_routes(self):
  op=self.login('op');other=self.login('other');mgr=self.login('manager')
  self.assertEqual(self.request('/api/shoots/get',{'id':self.sid})[0],401)
  st,raw,_=self.request('/api/shoots/mine',{},cookie=op);self.assertEqual(st,200);self.assertEqual(json.loads(raw)['shoots'][0]['id'],self.sid)
  self.assertEqual(self.request('/api/shoots/get',{'id':self.sid},cookie=other)[0],403)
  self.assertEqual(self.request('/api/shoots/get',{'id':self.sid},cookie=op,csrf=False)[0],403)
  self.assertEqual(self.request('/api/shoots/brief/publish',{'id':self.sid,'body':'x'},cookie=op)[0],403)
  self.assertEqual(self.request('/api/shoots/brief/publish',{'id':self.sid,'body':'ТЗ'},cookie=mgr)[0],200)
  self.assertEqual(json.loads(self.request('/api/shoots/brief/ack',{'id':self.sid},cookie=op)[1])['version'],1)
  self.assertEqual(self.request('/api/shoots/message',{'id':self.sid,'body':'Вопрос'},cookie=op)[0],200)
  self.assertEqual(self.request('/api/shoots/nope',{},cookie=op)[0],404)
  page=self.request('/shoots',cookie=op);self.assertEqual(page[0],200);self.assertIn(b'employee',page[1]);self.assertNotIn(b'__SESSION__',page[1])
  self.assertEqual(self.request('/shoots')[0],303)
  self.assertEqual(self.request('/shoots/print',cookie=op)[0],303)
  self.assertEqual(self.request('/shoots/print',cookie=mgr)[0],200)
  with core.connect() as c:order=c.execute('SELECT order_id FROM shoot').fetchone()[0]
  self.assertEqual(self.request('/api/shoots/print',{'order':order},cookie=op)[0],403)
  self.assertEqual(json.loads(self.request('/api/shoots/print',{'order':order},cookie=mgr)[1])['shoots'][0]['city'],'Бостон')
  self.assertEqual(self.request('/shoot-media/x.jpg')[0],401)
  self.assertEqual(self.request('/shoot-media/../auth.sqlite',cookie=op)[0],404)
