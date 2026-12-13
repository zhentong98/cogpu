"""Check menu saves, cancellation and deliberate bypass consent."""
from contextlib import redirect_stdout
from io import StringIO
from unittest import TestCase
from unittest.mock import patch

from lib import preferences


class MenuTests(TestCase):
    def run_menu(self, choices):
        with patch.object(preferences,"load",return_value=preferences.DEFAULTS.copy()), \
             patch.object(preferences,"save") as save, patch("builtins.input",side_effect=choices), \
             redirect_stdout(StringIO()):
            preferences.menu()
            return save

    def test_save_all_choices(self):
        self.run_menu(["1","2","2","5","3","2","4","90","s","YOLO"]).assert_called_once_with(
            {"model":"atomic","context":"256k","bypass":"on","wait":"90"})

    def test_cancel_and_reset(self):
        self.run_menu(["1","2","q"]).assert_not_called()
        self.run_menu(["3","on","s","no","s"]).assert_called_once_with(preferences.DEFAULTS)
        self.run_menu(["1","atomic","r","s"]).assert_called_once_with(preferences.DEFAULTS)

    def test_invalid_wait_keeps_last_valid_value(self):
        self.run_menu(["4","0","4","1.5","s"]).assert_called_once_with(preferences.DEFAULTS)
