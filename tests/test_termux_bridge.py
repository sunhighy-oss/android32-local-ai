import importlib.util
from pathlib import Path
import tempfile
import unittest

spec=importlib.util.spec_from_file_location('termux_bridge',Path(__file__).resolve().parents[1]/'scripts/termux-bridge.py')
bridge=importlib.util.module_from_spec(spec);spec.loader.exec_module(bridge)

class TermuxBridgeTests(unittest.TestCase):
    def test_backup_duplicate_keys_and_preserve_other_settings(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'termux.properties'
            original='# allow-external-apps = false\nfont-size=17\nallow-external-apps=false\nallow-external-apps : false\n'
            path.write_text(original)
            result=bridge.configure_properties(path)
            self.assertEqual(Path(result['backup']).read_text(),original)
            self.assertEqual(path.read_text(),'# allow-external-apps = false\nfont-size=17\nallow-external-apps = true\n')
            self.assertFalse(bridge.configure_properties(path)['changed'])
    def test_missing_file_and_unterminated_last_line(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'new/termux.properties'
            self.assertTrue(bridge.configure_properties(path)['enabled'])
            path.write_text('font-size=17')
            bridge.configure_properties(path)
            self.assertEqual(path.read_text(),'font-size=17\nallow-external-apps = true\n')
    def test_symlink_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as folder:
            target=Path(folder)/'target';target.write_text('private')
            path=Path(folder)/'termux.properties';path.symlink_to(target)
            with self.assertRaises(ValueError):bridge.configure_properties(path)
            self.assertEqual(target.read_text(),'private')
