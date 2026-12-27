"""Synthetic role/keyboard/matching tests. No real DB or Telegram transport."""
import json,pathlib,tempfile,unittest
from unittest.mock import patch
import core,bot
EXTRA={'designer':'Дизайнер','gaffer':'Гаффер','lighting':'Осветитель','driver':'Водитель','costume':'Костюмер','makeup':'Гримёр'}
EXPECTED=['camera','editor','sound','manager','generative','event','cg','fpv',*EXTRA]
class RoleCatalogTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(dir=core.ROOT);self.db=pathlib.Path(self.tmp.name)/'synthetic.sqlite';core.init(self.db);core.seed(self.db)
  self.dp=patch.object(core,'DB',self.db);self.dp.start();self.transport=patch.object(bot,'call');self.mock=self.transport.start()
 def tearDown(self):
  self.mock.assert_not_called();self.transport.stop();self.dp.stop();self.tmp.cleanup()
 def profile(self,role):
  return {'name':'TEST '+role,'city':'Другой тестовый город','roles':[role],'skills':['cg'],'tasks':['shoot','edit','generate','event'],'mobility':'remote','equipment':'none','rate':10000,'rate_unit':'shift12','currency':'RUB','languages':['ru'],'email':'synthetic@example.invalid','timezone':'UTC','portfolio':'https://example.invalid/portfolio','portfolio_role':role}
 def test_catalog_labels_and_profile_validation(self):
  self.assertEqual(core.ROLES,EXPECTED);self.assertEqual(len(set(core.ROLES)),14)
  for role,label in EXTRA.items():
   with self.subTest(role=role):self.assertEqual(core.ROLE_LABELS[role],label);self.assertEqual(core.validate(self.profile(role))['roles'],[role])
  with self.assertRaises(ValueError):core.validate(self.profile('invented-role'))
 def test_nonfinite_rates_rejected(self):
  for rate in ['nan','NaN','inf','-inf',float('nan'),float('inf')]:
   with self.subTest(rate=str(rate)):
    profile=self.profile('camera');profile['rate']=rate
    with self.assertRaises(ValueError):core.validate(profile)
 def test_remote_designer_cg_ai_editor_but_no_physical_crew(self):
  for role in EXPECTED:
   with self.subTest(role=role):
    sid=core.register(self.profile(role));slot={'id':'synthetic','order_id':'simple','role':role,'skills':'["cg"]','budget':12000}
    with core.connect() as c:
     c.execute('UPDATE specialist SET verified=1 WHERE id=?',(sid,));ids=[s['id'] for s in core.candidates(c,slot)]
    self.assertEqual(sid in ids,role in ['editor','generative','cg','designer'])
 def test_remote_designer_keeps_verification_budget_conflict_checks(self):
  sid=core.register(self.profile('designer'));slot={'id':'synthetic','order_id':'simple','role':'designer','skills':'["cg"]','budget':12000}
  def eligible():
   with core.connect() as c:return sid in [s['id'] for s in core.candidates(c,slot)]
  self.assertFalse(eligible())
  with core.connect() as c:c.execute('UPDATE specialist SET verified=1 WHERE id=?',(sid,))
  self.assertTrue(eligible());slot['budget']=9999;self.assertFalse(eligible());slot['budget']=12000
  core.block(sid,'2099-12-01T08:00','2099-12-01T09:00','UTC');self.assertFalse(eligible())
if __name__=='__main__':unittest.main(verbosity=2)
