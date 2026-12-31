import importlib.util,subprocess,sys,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
class ProfileTests(unittest.TestCase):
    def test_existing_config_is_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            target=Path(directory)/'config.json';target.write_text('existing-user-config')
            result=subprocess.run([sys.executable,str(ROOT/'tools/create_profile.py'),'--output',str(target),'--model','model.gguf','--llama-bin','llama-server','--music-dir','Music'],capture_output=True)
            self.assertNotEqual(result.returncode,0);self.assertEqual(target.read_text(),'existing-user-config')
    def test_profile_does_not_auto_start_or_enable_wake(self):
        spec=importlib.util.spec_from_file_location('profile',ROOT/'tools/create_profile.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
        config=m.profile('m','b','songs')
        for key in ['llm_autostart','llm_prewarm','wake_enabled','speak']:self.assertFalse(config[key])
        self.assertEqual(config['threads'],2)
if __name__=='__main__':unittest.main()
