import os,pathlib,subprocess,sys,tempfile,unittest,importlib
import access

class DeployConfigTests(unittest.TestCase):
    def tearDown(self):
        for k in ('RENN_SECURE','RENN_ALLOWED_HOSTS'):os.environ.pop(k,None)
        importlib.reload(access)
    def test_default_is_loopback_only_and_not_secure(self):
        self.assertEqual(access.allowed_hosts(8766),{'127.0.0.1:8766'})
        self.assertEqual(access.secure_cookie('a=b; HttpOnly'),'a=b; HttpOnly')
        self.assertEqual(access.SCHEME,'http')
    def test_env_adds_public_host_and_secure_cookie(self):
        os.environ['RENN_SECURE']='1';os.environ['RENN_ALLOWED_HOSTS']='crm.example.test, other.example.test:8443'
        importlib.reload(access)
        self.assertEqual(access.allowed_hosts(8766),{'127.0.0.1:8766','crm.example.test','other.example.test:8443'})
        self.assertTrue(access.secure_cookie('a=b').endswith('; Secure'))
        self.assertEqual(access.SCHEME,'https')

class DataDirTests(unittest.TestCase):
    def test_folder_named_only_in_the_settings_file_is_used_everywhere(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp=pathlib.Path(tmp).resolve();(tmp/'env').write_text(f'RENN_DATA_DIR={tmp}/company\n')
            env={k:v for k,v in os.environ.items() if not k.startswith('RENN_')};env['RENN_PROD_ENV_FILE']=str(tmp/'env')
            code='import core,auth,documents,shoots,control;core.init();auth.init();print(core.DB,auth.DB,documents.STORE,shoots.MEDIA,control.DATA)'
            out=subprocess.run([sys.executable,'-c',code],env=env,cwd=pathlib.Path(access.__file__).parent,capture_output=True,text=True)
            self.assertEqual(out.returncode,0,out.stderr);self.assertTrue(all(x.startswith(str(tmp/'company')) for x in out.stdout.split()),out.stdout);self.assertTrue((tmp/'company'/'routing.sqlite3').exists())

if __name__=='__main__':unittest.main()
