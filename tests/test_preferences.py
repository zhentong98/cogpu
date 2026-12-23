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

    def test_named_model_is_checked_first(self):
        with patch.object(preferences.models, "check", side_effect=[RuntimeError("not found"), {"model": "Org/M:Q4_0"}]):
            save = self.run_menu(["1", "org/x", "1", "org/m", "s"])
        save.assert_called_once_with({**preferences.DEFAULTS, "model": "Org/M:Q4_0"})
        self.assertEqual(preferences.validate(save.call_args.args[0])["model"], "Org/M:Q4_0")
        with self.assertRaises(ValueError):
            preferences.validate({**preferences.DEFAULTS, "model": "a/b c"})

    def test_tested_models_can_be_picked_by_number(self):
        for number, name in enumerate(preferences.models.TRIED, 3):
            with patch.object(preferences.models, "check", side_effect=lambda value: {"model": value}):
                self.run_menu(["1", str(number), "s"]).assert_called_once_with({**preferences.DEFAULTS, "model": name})

    def test_cancel_and_reset(self):
        self.run_menu(["1","2","q"]).assert_not_called()
        self.run_menu(["3","on","s","no","s"]).assert_called_once_with(preferences.DEFAULTS)
        self.run_menu(["1","atomic","r","s"]).assert_called_once_with(preferences.DEFAULTS)

    def test_invalid_wait_keeps_last_valid_value(self):
        self.run_menu(["4","0","4","1.5","s"]).assert_called_once_with(preferences.DEFAULTS)
