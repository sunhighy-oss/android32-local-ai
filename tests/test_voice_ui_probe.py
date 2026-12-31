import importlib.util
from pathlib import Path
import unittest
import xml.etree.ElementTree as ET

spec=importlib.util.spec_from_file_location('voice_ui_probe',Path(__file__).resolve().parents[1]/'scripts/probe-voice-ui.py')
probe=importlib.util.module_from_spec(spec);spec.loader.exec_module(probe)

class VoiceUIProbeTests(unittest.TestCase):
    def test_input_method_window_owner_is_kept_without_other_window_contents(self):
        dump='''  Window #0 Window{aaa u0 InputMethod}:
    mOwnerUid=10072 mShowToOwnerOnly=true package=com.example.keyboard
    mAttrs=WM.LayoutParams{ty=INPUT_METHOD}
    user text must not be retained
  Window #1 Window{bbb u0 other.app}:
    mOwnerUid=10073
'''
        details=probe.input_window_details(dump)
        self.assertEqual(len(details),1)
        self.assertTrue(any('com.example.keyboard' in line for line in details[0]))
        self.assertFalse(any('user text' in line or '10073' in line for line in details[0]))
    def test_offline_button_owner_is_distinct_from_host_and_keyboard(self):
        data=probe.voice_controls('<hierarchy><node package="host.app" text="提问"/><node package="keyboard.app" text="空格"/><node package="voice.app" text="离线模式" clickable="true" class="android.widget.Button"/></hierarchy>')
        self.assertEqual(data['offline_control_packages'],['voice.app'])
        self.assertEqual(len(data['visible_packages']),3)
    def test_editable_and_password_content_is_excluded(self):
        data=probe.voice_controls('<hierarchy><node package="host.app" class="android.widget.EditText" text="私人语音问题"/><node package="host.app" password="true" text="离线秘密"/><node package="voice.app" text="选择离线模式"/></hierarchy>')
        self.assertEqual([x['text'] for x in data['voice_controls']],['选择离线模式'])
    def test_unavailable_ui_is_not_converted_to_no_controls(self):
        with self.assertRaises(ET.ParseError):probe.voice_controls('cat: file not found')
