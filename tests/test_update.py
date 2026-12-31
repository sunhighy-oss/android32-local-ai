import hashlib
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
spec=importlib.util.spec_from_file_location('apply_update',Path(__file__).resolve().parents[1]/'scripts/apply-update.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)

class UpdateTests(unittest.TestCase):
    def test_preserve_config_and_backup_then_reject_corruption(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); project=root/'project';project.mkdir();config=root/'config.json'
            original={'asr_audio_ctx':512,'speak':True,'music_dir':'/my/music'}
            config.write_text(json.dumps(original));(project/'old.py').write_text('x=1')
            stage=root/'stage1';stage.mkdir();(stage/'old.py').write_text('x=2')
            (stage/'manifest.json').write_text(json.dumps({'old.py':hashlib.sha256(b'x=2').hexdigest()}))
            backup=module.apply(stage,project,config)
            self.assertEqual(json.loads(config.read_text()),original)
            self.assertEqual((backup/'old.py').read_text(),'x=1')
            self.assertEqual((project/'old.py').read_text(),'x=2')
            (stage/'old.py').write_text('x=3')
            with self.assertRaises(ValueError):module.apply(stage,project,config)
            self.assertEqual((project/'old.py').read_text(),'x=2')

    def test_enable_cues_preserves_other_settings(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);project=root/'project';project.mkdir();config=root/'config.json';config.write_text(json.dumps({'asr_audio_ctx':512,'speak':True}))
            stage=root/'bundle';stage.mkdir();manifest={}
            for name in ['record-start.wav','record-stop.wav']:
                relative='assets/audio/'+name;target=stage/relative;target.parent.mkdir(parents=True,exist_ok=True)
                source=Path(__file__).resolve().parents[1]/relative;target.write_bytes(source.read_bytes());manifest[relative]=hashlib.sha256(target.read_bytes()).hexdigest()
            (stage/'manifest.json').write_text(json.dumps(manifest))
            backup=module.apply(stage,project,config,capture_cues=True);updated=json.loads(config.read_text())
            self.assertEqual(updated['asr_audio_ctx'],512);self.assertTrue(updated['speak'])
            self.assertEqual(updated['record_start_sound'],str(project/'assets/audio/record-start.wav'))
            self.assertEqual(json.loads((backup/'device-config.json').read_text()),{'asr_audio_ctx':512,'speak':True})

    def test_missing_cue_bundle_does_not_change_config(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);project=root/'project';project.mkdir();config=root/'config.json';config.write_text('{"speak": true}')
            stage=root/'bundle';stage.mkdir();(stage/'manifest.json').write_text('{}')
            with self.assertRaises(ValueError):module.apply(stage,project,config,capture_cues=True)
            self.assertEqual(json.loads(config.read_text()),{'speak':True});self.assertFalse((project/'.updates').exists())
