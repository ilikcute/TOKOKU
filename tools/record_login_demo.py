"""
🎬 AUTOMATED DEMO VIDEO RECORDER FOR TOKOKU POS (DESKTOP GUI)
Merekam proses aplikasi saat pertama kali dibuka hingga masuk ke menu Login.
Output: Video MP4 resolusi tinggi (1080p, 30 FPS, H.264) & Still PNG screenshot.
"""

import os
import sys
import time
import math
import subprocess
import struct
import ctypes
from ctypes import wintypes
from PIL import Image, ImageDraw, ImageFilter
import tkinter as tk

# Pastikan path modul project terdeteksi
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from desktop.main_window import MainWindow

OUTPUT_VIDEO = os.path.join(PROJECT_ROOT, "dist", "demo_login_tokoku.mp4")
OUTPUT_POSTER = os.path.join(PROJECT_ROOT, "dist", "poster_tokoku_home.png")
OUTPUT_LOGIN_STILL = os.path.join(PROJECT_ROOT, "dist", "poster_tokoku_login.png")
FPS = 30
TARGET_WIDTH = 1920
TARGET_HEIGHT = 1080


def capture_hwnd_image(hwnd):
    """Mengambil frame bitmap langsung dari HWND jendela Windows melalui GDI PrintWindow."""
    rect = wintypes.RECT()
    ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect))
    w = max(1, rect.right - rect.left)
    h = max(1, rect.bottom - rect.top)
    x = rect.left
    y = rect.top

    hdc_window = ctypes.windll.user32.GetWindowDC(hwnd)
    hdc_mem = ctypes.windll.gdi32.CreateCompatibleDC(hdc_window)
    hbm = ctypes.windll.gdi32.CreateCompatibleBitmap(hdc_window, w, h)
    ctypes.windll.gdi32.SelectObject(hdc_mem, hbm)

    # PW_RENDERFULLCONTENT = 2
    ctypes.windll.user32.PrintWindow(hwnd, hdc_mem, 2)

    bmpinfo = bytearray(40)
    struct.pack_into('<LllHHLLllLL', bmpinfo, 0, 40, w, -h, 1, 32, 0, w * h * 4, 0, 0, 0, 0)
    buf = bytearray(w * h * 4)
    ctypes.windll.gdi32.GetDIBits(
        hdc_mem, hbm, 0, h,
        (ctypes.c_char * len(buf)).from_buffer(buf),
        (ctypes.c_char * 40).from_buffer(bmpinfo),
        0
    )

    im = Image.frombuffer('RGBA', (w, h), bytes(buf), 'raw', 'BGRA', 0, 1)

    ctypes.windll.gdi32.DeleteObject(hbm)
    ctypes.windll.gdi32.DeleteDC(hdc_mem)
    ctypes.windll.user32.ReleaseDC(hwnd, hdc_window)
    return im.convert('RGB'), x, y, w, h


def draw_cursor(im, x, y, clicking=False, pulse_radius=0):
    """Menggambar kursor mouse modern dengan drop shadow dan efek klik."""
    draw = ImageDraw.Draw(im)

    # Efek riak gelombang klik (Click ripple)
    if clicking or pulse_radius > 0:
        r = pulse_radius if pulse_radius > 0 else 14
        draw.ellipse([x - r, y - r, x + r, y + r], outline=(16, 185, 129), width=3)
        draw.ellipse([x - r * 0.6, y - r * 0.6, x + r * 0.6, y + r * 0.6], outline=(52, 211, 153), width=2)

    # Bentuk kursor pointer standar (Arrow)
    points = [
        (x, y),
        (x, y + 20),
        (x + 5, y + 16),
        (x + 10, y + 25),
        (x + 14, y + 23),
        (x + 9, y + 14),
        (x + 16, y + 14)
    ]
    # Shadow
    shadow_points = [(px + 2, py + 2) for px, py in points]
    draw.polygon(shadow_points, fill=(15, 23, 42, 120))
    # Body
    draw.polygon(points, fill=(15, 23, 42), outline=(255, 255, 255), width=2)


def get_widget_text(widget):
    try:
        return str(widget.cget("text"))
    except Exception:
        return ""


def ease_in_out_quad(t):
    """Fungsi interpolasi percepatan/perlambatan (Easing) untuk pergerakan kursor yang mulus."""
    if t < 0.5:
        return 2 * t * t
    return -1 + (4 - 2 * t) * t


def main():
    os.makedirs(os.path.dirname(OUTPUT_VIDEO), exist_ok=True)
    print("=" * 60)
    print("[*] MEMULAI AUTOMATED DEMO RECORDING - TOKOKU POS")
    print(f"[*] Target Video: {OUTPUT_VIDEO}")
    print(f"[*] Resolusi: {TARGET_WIDTH}x{TARGET_HEIGHT} @ {FPS} FPS")
    print("=" * 60)

    # Jalankan aplikasi Desktop
    app = MainWindow()
    app.update()

    # Siapkan pipe FFmpeg
    ffmpeg_cmd = [
        "ffmpeg", "-y",
        "-f", "rawvideo",
        "-vcodec", "rawvideo",
        "-s", f"{TARGET_WIDTH}x{TARGET_HEIGHT}",
        "-pix_fmt", "rgb24",
        "-r", str(FPS),
        "-i", "-",
        "-c:v", "libx264",
        "-pix_fmt", "yuv420p",
        "-preset", "medium",
        "-crf", "18",
        OUTPUT_VIDEO
    ]

    pipe = subprocess.Popen(ffmpeg_cmd, stdin=subprocess.PIPE)

    h_main = ctypes.windll.user32.GetParent(app.winfo_id()) or app.winfo_id()

    def get_current_frame():
        app.update()
        im_main, mx, my, mw, mh = capture_hwnd_image(h_main)

        # Cek jika ada Toplevel modal (LoginDialog)
        modals = [w for w in app.winfo_children() if isinstance(w, tk.Toplevel) and w.winfo_viewable()]
        for modal in modals:
            h_modal = ctypes.windll.user32.GetParent(modal.winfo_id()) or modal.winfo_id()
            im_modal, tx, ty, tw, th = capture_hwnd_image(h_modal)
            rel_x = tx - mx
            rel_y = ty - my
            im_main.paste(im_modal, (rel_x, rel_y))

        # Resize jika diperlukan ke canvas 1920x1080
        if im_main.size != (TARGET_WIDTH, TARGET_HEIGHT):
            frame = im_main.resize((TARGET_WIDTH, TARGET_HEIGHT), Image.Resampling.LANCZOS)
        else:
            frame = im_main
        return frame, mx, my

    # 1. Simpan Poster Home Screen
    initial_frame, main_x, main_y = get_current_frame()
    initial_frame.save(OUTPUT_POSTER)
    print(f"[OK] Poster layar awal tersimpan: {OUTPUT_POSTER}")

    # Koordinat tombol "KLIK DISINI UNTUK LOGIN"
    btn = None
    if hasattr(app, "lock_screen_frame"):
        for child in app.lock_screen_frame.winfo_children():
            for grand in child.winfo_children():
                if "LOGIN" in get_widget_text(grand).upper():
                    btn = grand
                    break

    if btn:
        btn_rx = btn.winfo_rootx() - main_x + btn.winfo_width() // 2
        btn_ry = btn.winfo_rooty() - main_y + btn.winfo_height() // 2
    else:
        btn_rx = TARGET_WIDTH // 2
        btn_ry = TARGET_HEIGHT // 2

    # Timeline Gerakan Kursor
    # Titik awal kursor
    cur_x = 200.0
    cur_y = TARGET_HEIGHT - 200.0

    print("[*] Merekam Scene 1: Program Pertama Kali Dibuka (Home Terkunci)...")
    # Fase 1: Diam 2.0 detik menunjukkan Home Screen
    for _ in range(int(2.0 * FPS)):
        f, _, _ = get_current_frame()
        draw_cursor(f, int(cur_x), int(cur_y))
        pipe.stdin.write(f.tobytes())

    print("[*] Merekam Scene 2: Pergerakan Kursor Menuju Tombol Login...")
    # Fase 2: Bergerak menuju tombol login (1.8 detik)
    move_frames = int(1.8 * FPS)
    start_x, start_y = cur_x, cur_y
    for i in range(move_frames):
        t = ease_in_out_quad((i + 1) / move_frames)
        cur_x = start_x + (btn_rx - start_x) * t
        cur_y = start_y + (btn_ry - start_y) * t

        f, _, _ = get_current_frame()
        draw_cursor(f, int(cur_x), int(cur_y))
        pipe.stdin.write(f.tobytes())

    # Diam sejenak di atas tombol (0.4 detik)
    for _ in range(int(0.4 * FPS)):
        f, _, _ = get_current_frame()
        draw_cursor(f, int(cur_x), int(cur_y))
        pipe.stdin.write(f.tobytes())

    print("[*] Merekam Scene 3: Klik Tombol Login & Animasi Tekan...")
    # Efek Klik (0.3 detik)
    for p in range(int(0.3 * FPS)):
        pulse = 10 + p * 4
        f, _, _ = get_current_frame()
        draw_cursor(f, int(cur_x), int(cur_y), clicking=True, pulse_radius=pulse)
        pipe.stdin.write(f.tobytes())

    # Buka modal login
    app._open_login_modal()
    app.update()

    # Dapatkan referensi LoginDialog
    login_dialog = None
    for w in app.winfo_children():
        if isinstance(w, tk.Toplevel) and w.winfo_viewable():
            login_dialog = w
            break

    print("[*] Merekam Scene 4: Transisi & Tampilan Menu Login...")
    # Diam 1.5 detik menampilkan dialog Login yang baru terbuka
    login_still, _, _ = get_current_frame()
    login_still.save(OUTPUT_LOGIN_STILL)
    print(f"[OK] Screenshot menu login tersimpan: {OUTPUT_LOGIN_STILL}")

    for _ in range(int(1.5 * FPS)):
        f, _, _ = get_current_frame()
        draw_cursor(f, int(cur_x), int(cur_y))
        pipe.stdin.write(f.tobytes())

    # Jika dialog login terdeteksi, gerakkan kursor untuk mengisi Username & Password
    if login_dialog and hasattr(login_dialog, "ent_username") and hasattr(login_dialog, "ent_password"):
        print("[*] Merekam Scene 5: Interaksi Pengisian Form Akun Kasir/Admin...")
        u_box = login_dialog.ent_username
        p_box = login_dialog.ent_password

        # Bergerak ke Username field
        target_ux = u_box.winfo_rootx() - main_x + 60
        target_uy = u_box.winfo_rooty() - main_y + u_box.winfo_height() // 2

        move_u_frames = int(0.8 * FPS)
        sx, sy = cur_x, cur_y
        for i in range(move_u_frames):
            t = ease_in_out_quad((i + 1) / move_u_frames)
            cur_x = sx + (target_ux - sx) * t
            cur_y = sy + (target_uy - sy) * t
            f, _, _ = get_current_frame()
            draw_cursor(f, int(cur_x), int(cur_y))
            pipe.stdin.write(f.tobytes())

        # Ketik username 'admin'
        u_box.delete(0, tk.END)
        for char in "admin":
            u_box.insert(tk.END, char)
            for _ in range(4):  # jeda ketik halus
                f, _, _ = get_current_frame()
                draw_cursor(f, int(cur_x), int(cur_y))
                pipe.stdin.write(f.tobytes())

        # Bergerak ke Password field
        target_px = p_box.winfo_rootx() - main_x + 60
        target_py = p_box.winfo_rooty() - main_y + p_box.winfo_height() // 2

        move_p_frames = int(0.6 * FPS)
        sx, sy = cur_x, cur_y
        for i in range(move_p_frames):
            t = ease_in_out_quad((i + 1) / move_p_frames)
            cur_x = sx + (target_px - sx) * t
            cur_y = sy + (target_py - sy) * t
            f, _, _ = get_current_frame()
            draw_cursor(f, int(cur_x), int(cur_y))
            pipe.stdin.write(f.tobytes())

        # Ketik password
        p_box.delete(0, tk.END)
        for char in "123456":
            p_box.insert(tk.END, char)
            for _ in range(4):
                f, _, _ = get_current_frame()
                draw_cursor(f, int(cur_x), int(cur_y))
                pipe.stdin.write(f.tobytes())

        # Bergerak ke tombol "MASUK" di dialog
        btn_submit = None
        for child in login_dialog.winfo_children():
            for grand in child.winfo_children():
                if "MASUK" in get_widget_text(grand).upper() or "LOGIN" in get_widget_text(grand).upper():
                    btn_submit = grand
                    break

        if btn_submit:
            target_bx = btn_submit.winfo_rootx() - main_x + btn_submit.winfo_width() // 2
            target_by = btn_submit.winfo_rooty() - main_y + btn_submit.winfo_height() // 2

            move_b_frames = int(0.8 * FPS)
            sx, sy = cur_x, cur_y
            for i in range(move_b_frames):
                t = ease_in_out_quad((i + 1) / move_b_frames)
                cur_x = sx + (target_bx - sx) * t
                cur_y = sy + (target_by - sy) * t
                f, _, _ = get_current_frame()
                draw_cursor(f, int(cur_x), int(cur_y))
                pipe.stdin.write(f.tobytes())

    print("[*] Merekam Scene 6: Tampilan Akhir Dialog Login Siap Masuk...")
    # Tampilan akhir selama 2.0 detik
    for _ in range(int(2.0 * FPS)):
        f, _, _ = get_current_frame()
        draw_cursor(f, int(cur_x), int(cur_y))
        pipe.stdin.write(f.tobytes())

    # Tutup pipe FFmpeg dan tutup aplikasi
    pipe.stdin.close()
    pipe.wait()
    app.destroy()

    print("=" * 60)
    print(f"[OK] VIDEO DEMO BERHASIL DIREKAM: {OUTPUT_VIDEO}")
    print(f"[OK] Ukuran File Video: {os.path.getsize(OUTPUT_VIDEO) / (1024 * 1024):.2f} MB")
    print("=" * 60)


if __name__ == "__main__":
    main()
