import importlib.util
from pathlib import Path
import unittest
from unittest.mock import Mock
import xml.etree.ElementTree as ET

spec=importlib.util.spec_from_file_location('verify_app',Path(__file__).resolve().parents[1]/'scripts/verify-app.py')
verify=importlib.util.module_from_spec(spec);spec.loader.exec_module(verify)

class AppVerifierTests(unittest.TestCase):
    def test_foreign_overlay_labels_are_not_app_controls(self):
        tree=ET.fromstring('<hierarchy><node package="other.app" text="对话" clickable="true"/><node package="local.phone.assistant" text="对话" clickable="false"/></hierarchy>')
        self.assertIsNone(verify.own_node(tree,'对话',True))
        self.assertEqual(verify.own_node(tree,'对话').get('package'),verify.PACKAGE)
    def test_scrolled_chat_can_return_to_heading_without_tapping_content(self):
        tree=ET.fromstring('<hierarchy><node package="local.phone.assistant" class="android.widget.ScrollView" scrollable="true" bounds="[0,100][720,1000]"/></hierarchy>')
        adb=Mock()
        self.assertTrue(verify.scroll_to_top(adb,tree))
        adb.assert_called_once_with('shell','input','swipe','360','150','360','950','300')
    def test_invalid_bounds_and_foreign_scroll_are_not_used(self):
        with self.assertRaises(RuntimeError):verify.center(ET.fromstring('<node bounds="[0,10][0,10]"/>'))
        adb=Mock()
        tree=ET.fromstring('<hierarchy><node package="other.app" class="android.widget.ScrollView" scrollable="true" bounds="[0,100][720,1000]"/></hierarchy>')
        self.assertFalse(verify.scroll_to_top(adb,tree));adb.assert_not_called()
