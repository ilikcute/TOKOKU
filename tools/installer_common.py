"""
Common utilities for TOKOKU installer wizards.
Provides shared helper functions for path detection and Windows shortcut creation.
"""

import os
import sys
import subprocess


def get_base_dir():
    """Mengembalikan direktori lokasi installer dijalankan."""
    if getattr(sys, 'frozen', False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def create_windows_shortcut(target_path, shortcut_path, icon_path=None, description="TOKOKU POS"):
    """Membuat Windows Shortcut (.lnk) menggunakan PowerShell WScript.Shell."""
    try:
        ps_target = target_path.replace("'", "''")
        ps_lnk = shortcut_path.replace("'", "''")
        work_dir = os.path.dirname(target_path).replace("'", "''")
        ps_desc = str(description or "TOKOKU POS").replace("\r", " ").replace("\n", " ").replace("'", "''")

        icon_cmd = ""
        if icon_path and os.path.exists(icon_path):
            ps_icon = icon_path.replace("'", "''")
            icon_cmd = f"$s.IconLocation = '{ps_icon}';"

        ps_script = (
            f"$ws = New-Object -ComObject WScript.Shell; "
            f"$s = $ws.CreateShortcut('{ps_lnk}'); "
            f"$s.TargetPath = '{ps_target}'; "
            f"$s.WorkingDirectory = '{work_dir}'; "
            f"$s.Description = '{ps_desc}'; "
            f"{icon_cmd} "
            f"$s.Save()"
        )
        cmd = ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", ps_script]
        subprocess.run(cmd, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), check=True)
        return True
    except Exception as e:
        print(f"Gagal membuat shortcut {shortcut_path}: {e}")
        return False
