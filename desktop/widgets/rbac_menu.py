"""
RBAC-Aware Auto-Numbered Menu Widgets for Tkinter
Mendukung penomoran otomatis abjad (A, B, C...) untuk Top-level Menubar
dan numerik (1, 2, 3...) untuk Sub-menu, serta kontrol hak akses granular (RBAC).
"""

import tkinter as tk
from desktop.logger import get_logger
from desktop.styles import EMOJI_SUPPORTED, sanitize_emoji

logger = get_logger("tokoku.gui.rbac_menu")

def _format_menu_icon(icon: str) -> str:
    if not icon:
        return ""
    if not EMOJI_SUPPORTED:
        return sanitize_emoji(icon, force=True).strip()
    return icon




class AutoNumberedMenuBar(tk.Menu):
    """
    Menubar tingkat atas (Top-level Menubar) yang mendukung penomoran abjad dinamis (A., B., C...)
    secara otomatis untuk setiap cascade menu utama yang ditambahkan, serta mendukung evaluasi
    izin RBAC granular (update_permissions) untuk mengaktifkan/menonaktifkan cascade.
    """
    def __init__(self, master=None, **kwargs):
        kwargs.setdefault("tearoff", 0)
        super().__init__(master, **kwargs)
        self._cascades = []  # List of dict: {idx, label, raw_label, menu, perm_keys}

    def add_cascade_menu(self, label, menu, perm_keys=None, **kwargs):
        entry_idx = len(self._cascades)
        letter = chr(ord('A') + entry_idx)
        full_label = f"{letter}. {label}"
        self.add_cascade(label=full_label, menu=menu, **kwargs)
        self._cascades.append({
            "idx": entry_idx,
            "label": full_label,
            "raw_label": label,
            "menu": menu,
            "perm_keys": perm_keys
        })

    def update_permissions(self, has_perm_func, is_logged_in: bool):
        """
        Memperbarui status aktif (normal/disabled) setiap cascade menu berdasarkan hak akses pengguna
        dan ketersediaan submenu yang bisa diakses di dalamnya.
        """
        for cascade in self._cascades:
            entry_idx = cascade["idx"]
            menu = cascade["menu"]
            perm_keys = cascade.get("perm_keys")
            raw_label = cascade.get("raw_label", "")

            # Update seluruh aksi & submenu di dalam menu anak terlebih dahulu
            sub_active = False
            if hasattr(menu, "update_permissions"):
                sub_active = menu.update_permissions(has_perm_func, is_logged_in)
            else:
                sub_active = is_logged_in

            if not is_logged_in:
                # Saat logout: hanya menu Aplikasi & About yang cascade utamanya bisa diklik
                can_access = (raw_label in ("Aplikasi", "About"))
            else:
                # Saat login:
                if raw_label in ("Aplikasi", "About"):
                    can_access = True
                elif perm_keys is not None:
                    can_access = has_perm_func(perm_keys) and sub_active
                else:
                    # Cascade aktif hanya jika ada minimal 1 submenu aktif di dalamnya
                    can_access = sub_active

            try:
                self.entryconfig(entry_idx, state="normal" if can_access else "disabled")
            except Exception as e:
                logger.debug(f"Gagal konfigurasi state cascade '{raw_label}' (idx={entry_idx}): {e}")


class AutoNumberedMenu(tk.Menu):
    """
    Subclass tk.Menu yang mendukung penomoran otomatis (1., 2., 3...)
    secara dinamis untuk setiap aksi menu dan cascade submenu,
    serta menyimpan metadata izin RBAC (perm_keys) untuk granular disable/enable per item.
    """
    def __init__(self, master=None, **kwargs):
        kwargs.setdefault("tearoff", 0)
        super().__init__(master, **kwargs)
        self._item_index = 0
        self._items = []  # List of dict: {idx, type, perm_keys, menu, label}

    def add_action(self, icon, label, command=None, accelerator=None, perm_keys=None, **kwargs):
        self._item_index += 1
        num_str = f"{self._item_index}. "
        eff_icon = _format_menu_icon(icon)
        full_label = f"{eff_icon} {num_str}{label}".strip() if eff_icon else f"{num_str}{label}"
        if accelerator:
            self.add_command(label=full_label, command=command, accelerator=accelerator, **kwargs)
        else:
            self.add_command(label=full_label, command=command, **kwargs)
        entry_idx = self.index("end")
        self._items.append({
            "idx": entry_idx,
            "type": "command",
            "perm_keys": perm_keys,
            "label": full_label
        })

    def add_cascade_menu(self, icon, label, menu, perm_keys=None, **kwargs):
        self._item_index += 1
        num_str = f"{self._item_index}. "
        eff_icon = _format_menu_icon(icon)
        full_label = f"{eff_icon} {num_str}{label}".strip() if eff_icon else f"{num_str}{label}"
        self.add_cascade(label=full_label, menu=menu, **kwargs)
        entry_idx = self.index("end")
        self._items.append({
            "idx": entry_idx,
            "type": "cascade",
            "perm_keys": perm_keys,
            "menu": menu,
            "label": full_label
        })

    def add_sub_action(self, icon, sub_code, label, command=None, perm_keys=None, **kwargs):
        eff_icon = _format_menu_icon(icon)
        full_label = f"{eff_icon} {sub_code} {label}".strip() if eff_icon else f"{sub_code} {label}"
        self.add_command(label=full_label, command=command, **kwargs)
        entry_idx = self.index("end")
        self._items.append({
            "idx": entry_idx,
            "type": "command",
            "perm_keys": perm_keys,
            "label": full_label
        })


    def update_permissions(self, has_perm_func, is_logged_in: bool) -> bool:
        """
        Memperbarui status state="normal" / state="disabled" untuk setiap item pada menu ini
        berdasarkan hak akses akun yang login. Mengembalikan True jika ada minimal 1 item aktif.
        """
        any_enabled = False
        for item in self._items:
            entry_idx = item["idx"]
            perm_keys = item.get("perm_keys")
            itype = item.get("type", "command")

            if itype == "cascade" and "menu" in item:
                sub_menu = item["menu"]
                sub_active = False
                if hasattr(sub_menu, "update_permissions"):
                    sub_active = sub_menu.update_permissions(has_perm_func, is_logged_in)
                else:
                    sub_active = is_logged_in

                if not is_logged_in:
                    can_access = False
                elif perm_keys is not None:
                    can_access = has_perm_func(perm_keys) and sub_active
                else:
                    can_access = sub_active

                state = "normal" if can_access else "disabled"
                try:
                    self.entryconfig(entry_idx, state=state)
                except Exception as e:
                    logger.debug(f"Gagal konfigurasi submenu cascade '{item.get('label')}': {e}")
                if state == "normal":
                    any_enabled = True
            else:
                if not is_logged_in:
                    # Item publik saat logout (seperti 'Keluar Aplikasi' atau 'Login')
                    label_str = item.get("label", "")
                    if "Keluar" in label_str or "Login" in label_str or "Tentang" in label_str or "Pintas" in label_str:
                        can_access = True
                    else:
                        can_access = False
                else:
                    if perm_keys is None:
                        can_access = True  # Item umum bagi user yang sudah login
                    else:
                        can_access = has_perm_func(perm_keys)

                state = "normal" if can_access else "disabled"
                try:
                    self.entryconfig(entry_idx, state=state)
                except Exception as e:
                    logger.debug(f"Gagal konfigurasi menu item '{item.get('label')}': {e}")
                if state == "normal":
                    any_enabled = True

        return any_enabled
