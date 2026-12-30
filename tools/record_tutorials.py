"""
Generator Video Tutorial Lengkap Aplikasi Desktop TOKOKU POS per Halaman.
Penggunaan:
  python tools/record_tutorials.py --only 02_01_kasir_pos --out demo-out-pilot --skip-guides
  python tools/record_tutorials.py --quality 4k --source dummy
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import threading
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _collect_all_toplevels(root) -> list:
    import tkinter as tk
    from desktop.styles import is_widget_alive

    found = []
    for ch in list(root.winfo_children()):
        if isinstance(ch, tk.Toplevel) and is_widget_alive(ch):
            found.append(ch)
        if is_widget_alive(ch):
            found.extend(_collect_all_toplevels(ch))
    return found


def _close_extra_windows(win):
    from desktop.styles import is_widget_alive

    if hasattr(win, "_open_report_windows"):
        for w in list(win._open_report_windows.values()):
            if is_widget_alive(w):
                try:
                    w.destroy()
                except Exception:
                    pass
        win._open_report_windows.clear()

    for ch in reversed(_collect_all_toplevels(win)):
        if is_widget_alive(ch):
            try:
                ch.destroy()
            except Exception:
                pass
    try:
        win.is_standby_active = False
    except Exception:
        pass
    try:
        if getattr(win, "is_kiosk_mode", False):
            win.exit_kiosk_mode()
    except Exception:
        pass


def _find_first_toplevel(win):
    tops = [c for c in _collect_all_toplevels(win) if c.winfo_ismapped()]
    return tops[-1] if tops else None


def _walk_widgets(root):
    if root is None:
        return
    yield root
    try:
        for ch in root.winfo_children():
            yield from _walk_widgets(ch)
    except Exception:
        pass


def _pump_until(ctx, predicate, max_sec: float = 4.0, step: float = 0.08) -> bool:
    deadline = time.time() + max_sec
    while time.time() < deadline:
        try:
            if predicate():
                ctx.pump(0.15)
                return True
        except Exception:
            pass
        ctx.pump(step)
    return False


def _select_row(tree, idx: int = 0):
    if tree is None:
        return None
    try:
        rows = tree.get_children()
        if not rows:
            return None
        target_idx = idx if 0 <= idx < len(rows) else (len(rows) - 1 if idx < 0 else 0)
        iid = rows[target_idx]
        tree.selection_set(iid)
        tree.focus(iid)
        tree.see(iid)
        return iid
    except Exception:
        return None


def _find_widget_by_text(root, substr: str):
    key = substr.lower()
    for w in _walk_widgets(root):
        try:
            txt = str(w.cget("text"))
            if key in txt.lower():
                return w
        except Exception:
            continue
    return None


def _find_view_in_top(top, attr_hint: str = ""):
    if top is None:
        return None
    for w in _walk_widgets(top):
        if w is not top and (not attr_hint or hasattr(w, attr_hint)):
            if hasattr(w, "tree") or hasattr(w, "notebook") or hasattr(w, "load_data"):
                return w
    return top


def _start_isolated_server(db_path: str) -> tuple[int, threading.Thread]:
    import uvicorn
    from main import app

    port = _find_free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    t = threading.Thread(target=server.run, daemon=True, name="TutorialUvicornServer")
    t.start()

    import requests

    for _ in range(60):
        try:
            r = requests.get(f"http://127.0.0.1:{port}/api/health", timeout=0.5)
            if r.status_code == 200:
                break
        except Exception:
            time.sleep(0.15)
    return port, server


def _launch_main_window(port: int, tut_ctx: dict):
    import tkinter.messagebox as mb
    import desktop.config as d_cfg
    from desktop.api_client import api_client

    # Jaga station_config.json & cegah kebocoran token/HWID/kredensial lokal di layar tutorial
    d_cfg.save_client_config = lambda *a, **kw: True
    d_cfg.client_config["server_url"] = f"http://127.0.0.1:{port}"
    d_cfg.client_config["idle_timeout_seconds"] = 0
    d_cfg.client_config["store_id"] = tut_ctx.get("store_id", 1)
    d_cfg.client_config["store_name"] = tut_ctx.get("store_name", "TOKOKU NUSANTARA")
    d_cfg.client_config["qris_static_payload"] = tut_ctx.get("qris_static_payload", "")
    d_cfg.client_config["telegram_bot_token"] = ""
    d_cfg.client_config["telegram_chat_ids"] = []
    api_client.base_url = f"http://127.0.0.1:{port}"

    # Sanitasi info lisensi/HWID & config sensitif (.env/token) agar tidak tampil di video tutorial
    import desktop.license_core as lic_core
    import desktop.secrets_store as sec_store
    import desktop.telegram_notifier as tg_not
    import desktop.views.activation_dialog as act_dlg
    import desktop.views.database_config_dialog as db_cfg_dlg

    for _fn in list(dir(tg_not)):
        if _fn.startswith("send_") and callable(getattr(tg_not, _fn, None)):
            setattr(tg_not, _fn, lambda *a, **kw: False)
    demo_lic = {
        "status": "TRIAL", "days_remaining": 30, "hwid": "HW-DEMO-0001",
        "serial": "", "customer_name": tut_ctx.get("store_name", "TOKOKU NUSANTARA"), "phone": "024-3551234",
    }
    lic_core.get_machine_hardware_id = lambda: "HW-DEMO-0001"
    lic_core.check_license_status = lambda: dict(demo_lic)
    lic_core.read_license_backup = lambda: None
    act_dlg.get_machine_hardware_id = lambda: "HW-DEMO-0001"
    act_dlg.check_license_status = lambda: dict(demo_lic)
    act_dlg.read_license_backup = lambda: None
    sec_store.load_encrypted_token = lambda: ""
    db_cfg_dlg.parse_database_url = lambda: {
        "host": "127.0.0.1", "port": "3306", "database": "pos_inventory_demo",
        "user": "tokoku_demo", "password": "",
    }
    db_cfg_dlg.read_current_database_url = lambda: "mysql+pymysql://tokoku_demo@127.0.0.1:3306/pos_inventory_demo"

    # Cegah dialog messagebox memblokir eksekusi otomatis
    mb.showinfo = lambda *a, **kw: None
    mb.showwarning = lambda *a, **kw: None
    mb.showerror = lambda *a, **kw: None
    mb.askyesno = lambda *a, **kw: True

    import desktop.main_window as mw_mod

    mw_mod.save_client_config = lambda *a, **kw: True
    mw_mod.messagebox = mb
    mw_mod.check_license_status = lambda: dict(demo_lic)

    from desktop.main_window import MainWindow

    MainWindow._check_auth = lambda self: None
    MainWindow.check_pending_eod_notification = lambda self: None

    login_res = api_client.login("admin", "admin123")
    user = login_res["user"]

    win = MainWindow()
    win._on_login_success(user)
    win._update_license_badge(dict(demo_lic))
    _orig_switch = win.switch_to_tab

    def _sync_switch(tab_name, on_ready=None):
        _orig_switch(tab_name, on_ready=on_ready)
        if hasattr(win.views, "is_instantiated") and tab_name in win.views:
            deadline = time.time() + 6.0
            while time.time() < deadline and not win.views.is_instantiated(tab_name):
                try:
                    win.update()
                except Exception:
                    break
                time.sleep(0.03)
            for _ in range(3):
                try:
                    win.update()
                except Exception:
                    break
                time.sleep(0.02)

    win.switch_to_tab = _sync_switch
    win.update()
    return win


def main():
    parser = argparse.ArgumentParser(description="Rekam Video Tutorial TOKOKU POS (Per Halaman)")
    parser.add_argument("--only", help="Slug chapter dipisah koma, misal: 02_01_kasir_pos", default=None)
    parser.add_argument("--quality", choices=["4k", "1080p"], default="4k", help="Resolusi output video (default: 4k)")
    parser.add_argument("--dev-name", default="Esoft", help="Nama developer untuk intro & outro")
    parser.add_argument("--dev-location", default="Semarang, Indonesia", help="Lokasi developer untuk intro & outro")
    parser.add_argument("--dev-contact", default="Likin  •  WA +62 895-3346-26789  •  ilikcute@gmail.com", help="Kontak developer")
    parser.add_argument("--watermark", default="", help="Teks watermark tengah transparan (kosong = default Copyright Esoft)")
    parser.add_argument("--skip-seed", action="store_true", help="Pakai DB tutorial yang sudah ada")
    parser.add_argument("--skip-guides", action="store_true", help="Jangan regenerasi index.html/PANDUAN_LENGKAP dulu")
    parser.add_argument("--clean-guides", action="store_true", help="Hapus metadata chapter lama sebelum menulis panduan baru")
    parser.add_argument("--resume", action="store_true", help="Lewati chapter yang video MP4 dan metadata JSON-nya sudah ada")
    parser.add_argument(
        "--source", choices=["dummy", "existing"], default="dummy",
        help="dummy: data contoh aman (default); existing: salinan read-only DB produksi (.env) + dummy",
    )
    parser.add_argument("--out", help="Direktori output", default=str(PROJECT_ROOT / "demo-out"))
    args = parser.parse_args()

    out_dir = Path(args.out).resolve()
    db_path = out_dir / "_work" / "tutorial.db"
    source_db_url = None
    if args.source == "existing":
        from dotenv import dotenv_values
        source_db_url = os.environ.get("DATABASE_URL") or dotenv_values(PROJECT_ROOT / ".env").get("DATABASE_URL")
    os.environ["DATABASE_URL"] = f"sqlite:///{db_path.as_posix()}"
    os.environ["ALLOW_SQLITE_FALLBACK"] = "true"

    from tools.tutorial_seed import seed_tutorial_database

    if not args.skip_seed or not db_path.exists():
        seed_tutorial_database(str(db_path), source_db_url)
    ctx_file = db_path.parent / "tutorial_context.json"
    tut_ctx = json.loads(ctx_file.read_text(encoding="utf-8")) if ctx_file.exists() else {}

    port, _server = _start_isolated_server(str(db_path))
    print(f"[Tutorial Server] Aktif pada http://127.0.0.1:{port} (DB: {db_path.name}, source={args.source})")

    from tools.tutorial_studio import TutorialDirector
    from tools.tutorial_pages import build_page_chapters

    win = _launch_main_window(port, tut_ctx)
    director = TutorialDirector(
        win,
        out_dir,
        quality=args.quality,
        dev_name=args.dev_name,
        dev_location=args.dev_location,
        dev_contact=args.dev_contact,
        watermark_text=args.watermark,
    )
    chapters = build_page_chapters(win, {
        "close_extra_windows": _close_extra_windows,
        "find_first_toplevel": _find_first_toplevel,
        "find_view_in_top": _find_view_in_top,
        "find_widget_by_text": _find_widget_by_text,
        "pump_until": _pump_until,
        "select_row": _select_row,
        "walk_widgets": _walk_widgets,
        "tutorial_context": tut_ctx,
    })

    if args.only:
        tokens = [t.strip() for t in args.only.split(",") if t.strip()]
        selected = [c for c in chapters if any(t == c[0] or t in c[0] for t in tokens)]
    else:
        selected = chapters
    if not selected:
        raise SystemExit(f"Chapter '{args.only}' tidak ditemukan. Pilihan: {[c[0] for c in chapters]}")

    if args.clean_guides:
        ch_dir = director.work_dir / "chapters"
        if ch_dir.exists():
            for jf in ch_dir.glob("*.json"):
                jf.unlink(missing_ok=True)

    failed: list[tuple[str, str]] = []
    try:
        for slug, label, title, summary, fn in selected:
            out_mp4 = director.videos_dir / f"{slug}.mp4"
            meta_json = director.work_dir / "chapters" / f"{slug}.json"
            if args.resume and out_mp4.exists() and out_mp4.stat().st_size > 1024 and meta_json.exists():
                print(f"[SKIP-RESUME] {slug} sudah selesai ({out_mp4.stat().st_size // 1024} KB)")
                continue
            try:
                director.record_chapter(slug, label, title, summary, fn)
            except Exception as exc:
                if len(selected) == 1:
                    raise
                print(f"[GAGAL] {slug}: {exc}")
                failed.append((slug, str(exc)))
                _close_extra_windows(win)
        if not args.skip_guides:
            director.write_guides()
    finally:
        _close_extra_windows(win)
        try:
            win.destroy()
        except Exception:
            pass

    print(f"\nSelesai! {len(director.chapters)} video tutorial [{args.quality.upper()}] tersimpan di: {director.videos_dir}")
    print(f"Subtitle SRT    : {director.subtitles_dir}")
    if not args.skip_guides:
        print(f"Panduan Markdown: {out_dir / 'PANDUAN_LENGKAP_TOKOKU.md'}")
        print(f"Portal Pemutar  : {out_dir / 'index.html'}")
    if failed:
        print(f"\nPERINGATAN: {len(failed)} chapter gagal:")
        for f_slug, f_err in failed:
            print(f"  - {f_slug}: {f_err}")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
