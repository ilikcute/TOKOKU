import pytest
import tkinter as tk
from unittest.mock import MagicMock, patch

from desktop.views.telegram_config_dialog import TelegramConfigDialog

def test_telegram_config_dialog_instantiation():
    root = tk.Tk()
    root.withdraw()
    try:
        dlg = TelegramConfigDialog(root)
        assert dlg.winfo_exists()
        assert dlg.ent_bot_token.get() != ""
        assert len(dlg.tree.get_children()) >= 1
        # Test selecting recipient
        dlg._reset_to_new_recipient()
        assert dlg.selected_recipient is None
        assert dlg.ent_chat_id.get() == ""
        dlg.destroy()
    finally:
        root.destroy()
