"""
Engine Perekam Video Tutorial Desktop TOKOKU (1920x1080 H.264 + AAC Bahasa Indonesia).
Menangkap MainWindow + modal/jendela laporan secara presisi via Win32 PrintWindow,
menambahkan kursor halus, highlight kontrol, spotlight zoom, keterangan layar,
serta narasi suara Bahasa Indonesia (edge-tts).
"""

from __future__ import annotations

import asyncio
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
import re
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, List, Optional, Tuple

import cv2
import edge_tts
import numpy as np
from PIL import Image, ImageDraw, ImageFont

PROJECT_ROOT = Path(__file__).resolve().parent.parent
VIDEO_W, VIDEO_H, FPS = 1920, 1080, 30
TTS_VOICE = "id-ID-GadisNeural"
TTS_RATE = "-8%"  # tempo pelan agar viewer pemula mudah mengikuti
MIN_PAUSE = 1.0     # jeda minimum antar langkah (detik)
CAPTION_BAR_W, CAPTION_BAR_H = 1760, 212
CAPTION_LINE_H = 50

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


def _get_hwnd(win) -> int:
    wid = win.winfo_id()
    return user32.GetParent(wid) or wid


def _grab_window_raw(hwnd: int) -> Tuple[Optional[Image.Image], Tuple[int, int, int, int]]:
    rect = wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return None, (0, 0, 0, 0)
    w, h = rect.right - rect.left, rect.bottom - rect.top
    if w <= 0 or h <= 0:
        return None, (0, 0, 0, 0)

    hdc_win = user32.GetWindowDC(hwnd)
    hdc_mem = gdi32.CreateCompatibleDC(hdc_win)
    hbmp = gdi32.CreateCompatibleBitmap(hdc_win, w, h)
    old_obj = gdi32.SelectObject(hdc_mem, hbmp)
    user32.PrintWindow(hwnd, hdc_mem, 2)  # PW_RENDERFULLCONTENT = 2

    bmi = _BITMAPINFOHEADER(ctypes.sizeof(_BITMAPINFOHEADER), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
    buf = ctypes.create_string_buffer(w * h * 4)
    gdi32.GetDIBits(hdc_mem, hbmp, 0, h, buf, ctypes.byref(bmi), 0)
    img = Image.frombuffer("RGBA", (w, h), buf, "raw", "BGRA", 0, 1).convert("RGB")

    gdi32.SelectObject(hdc_mem, old_obj)
    gdi32.DeleteObject(hbmp)
    gdi32.DeleteDC(hdc_mem)
    user32.ReleaseDC(hwnd, hdc_win)
    return img, (rect.left, rect.top, rect.right, rect.bottom)


def capture_window_composited(main_win) -> Tuple[Image.Image, Tuple[int, int, int, int]]:
    """
    Tangkap MainWindow beserta seluruh Toplevel modal/laporan terbuka secara utuh,
    lalu komposisi menjadi 1920x1080 tanpa bingkai bayangan DWM.
    Mengembalikan (image_1920x1080, (src_origin_x, src_origin_y, src_w, src_h)).
    """
    import tkinter as tk

    main_win.update_idletasks()
    main_hwnd = _get_hwnd(main_win)
    base_img, base_rect = _grab_window_raw(main_hwnd)
    if base_img is None:
        return Image.new("RGB", (VIDEO_W, VIDEO_H), (241, 245, 249)), (0, 0, VIDEO_W, VIDEO_H)

    # Pangkas margin bayangan DWM (kiri/kanan/bawah), pertahankan titlebar & menu bar di atas
    pad_x = max(0, min(14, main_win.winfo_rootx() - base_rect[0]))
    pad_top = 0
    if base_img.height - pad_x > 200 and base_img.width - 2 * pad_x > 300:
        crop_box = (pad_x, pad_top, base_img.width - pad_x, base_img.height - pad_x)
        base_img = base_img.crop(crop_box)
        orig_x, orig_y = base_rect[0] + pad_x, base_rect[1] + pad_top
    else:
        orig_x, orig_y = base_rect[0], base_rect[1]

    # Tempelkan semua child Toplevel aktif (termasuk modal milik view di dalam view_stack)
    def _collect_toplevels(parent) -> list:
        out = []
        for ch in parent.winfo_children():
            if isinstance(ch, tk.Toplevel):
                out.append(ch)
            out.extend(_collect_toplevels(ch))
        return out

    for top in _collect_toplevels(main_win):
        try:
            if not top.winfo_exists() or not top.winfo_ismapped():
                continue
            ch_hwnd = _get_hwnd(top)
            ch_img, ch_rect = _grab_window_raw(ch_hwnd)
            if ch_img is None:
                continue
            ch_pad = max(0, min(12, top.winfo_rootx() - ch_rect[0]))
            if ch_img.width - 2 * ch_pad > 60 and ch_img.height - ch_pad > 60:
                ch_img = ch_img.crop((ch_pad, 0, ch_img.width - ch_pad, ch_img.height - ch_pad))
                paste_x = ch_rect[0] + ch_pad - orig_x
            else:
                paste_x = ch_rect[0] - orig_x
            paste_y = ch_rect[1] - orig_y
            base_img.paste(ch_img, (paste_x, paste_y))
        except Exception:
            continue

    src_w, src_h = base_img.size
    if (src_w, src_h) != (VIDEO_W, VIDEO_H):
        # Peta proporsional dalam kanvas 1920x1080 tanpa distorsi
        canvas = Image.new("RGB", (VIDEO_W, VIDEO_H), (241, 245, 249))
        scale = min(VIDEO_W / src_w, VIDEO_H / src_h)
        new_w, new_h = int(round(src_w * scale)), int(round(src_h * scale))
        resized = base_img.resize((new_w, new_h), Image.Resampling.LANCZOS)
        off_x, off_y = (VIDEO_W - new_w) // 2, (VIDEO_H - new_h) // 2
        canvas.paste(resized, (off_x, off_y))
        return canvas, (orig_x, orig_y, scale, off_x, off_y)
    return base_img, (orig_x, orig_y, 1.0, 0, 0)


def widget_rect_in_video(widget, geom_info: Tuple) -> Optional[Tuple[int, int, int, int]]:
    """Konversi satu widget atau daftar widget Tk/CTk menjadi bounding box (x1, y1, x2, y2) di 1920x1080."""
    if widget is None:
        return None
    widgets = list(widget) if isinstance(widget, (list, tuple)) else [widget]
    orig_x, orig_y, scale, off_x, off_y = geom_info
    boxes = []
    for w in widgets:
        if w is None:
            continue
        try:
            if not w.winfo_exists() or not w.winfo_ismapped():
                continue
            wx1 = w.winfo_rootx() - orig_x
            wy1 = w.winfo_rooty() - orig_y
            ww = max(16, w.winfo_width())
            wh = max(16, w.winfo_height())
            vx1 = int(round(wx1 * scale + off_x))
            vy1 = int(round(wy1 * scale + off_y))
            vx2 = int(round((wx1 + ww) * scale + off_x))
            vy2 = int(round((wy1 + wh) * scale + off_y))
            boxes.append((vx1, vy1, vx2, vy2))
        except Exception:
            continue
    if not boxes:
        return None
    x1 = max(8, min(VIDEO_W - 24, min(b[0] for b in boxes)))
    y1 = max(8, min(VIDEO_H - 24, min(b[1] for b in boxes)))
    x2 = max(x1 + 20, min(VIDEO_W - 8, max(b[2] for b in boxes)))
    y2 = max(y1 + 20, min(VIDEO_H - 8, max(b[3] for b in boxes)))
    return (x1, y1, x2, y2)


def _safe_unlink(path: Path, retries: int = 5):
    for i in range(retries):
        try:
            path.unlink(missing_ok=True)
            return
        except PermissionError:
            if i < retries - 1:
                time.sleep(0.25 * (i + 1))

async def _synthesize_tts_file(text: str, out_mp3: Path):
    last_err = None
    for attempt in range(4):
        tmp_mp3 = out_mp3.parent / f"{out_mp3.stem}.{os.getpid()}.{attempt}.part"
        try:
            _safe_unlink(tmp_mp3)
            comm = edge_tts.Communicate(text, voice=TTS_VOICE, rate=TTS_RATE)
            await comm.save(str(tmp_mp3))
            if tmp_mp3.exists() and tmp_mp3.stat().st_size > 256:
                for r in range(5):
                    try:
                        os.replace(tmp_mp3, out_mp3)
                        break
                    except PermissionError:
                        if r == 4:
                            raise
                        await asyncio.sleep(0.3 * (r + 1))
                return
        except Exception as exc:
            last_err = exc
        finally:
            if tmp_mp3.exists():
                _safe_unlink(tmp_mp3)
        if attempt < 3:
            await asyncio.sleep(1.2 * (attempt + 1))
    raise RuntimeError(f"Gagal sintesis suara TTS setelah 4 percobaan: {last_err}")


def probe_media_duration(path: Path) -> float:
    out = subprocess.check_output(
        [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", str(path),
        ],
        text=True,
    ).strip()
    return max(0.8, float(out))


def _load_font(bold: bool, size: int) -> ImageFont.FreeTypeFont:
    fname = r"C:\Windows\Fonts\segoeuib.ttf" if bold else r"C:\Windows\Fonts\segoeui.ttf"
    try:
        return ImageFont.truetype(fname, size)
    except Exception:
        return ImageFont.load_default()


FONT_BADGE = _load_font(True, 24)
FONT_TITLE = _load_font(True, 34)
FONT_CAPTION = _load_font(True, 36)

# Penekanan otomatis: shortcut [F1]/[Ctrl+L] dan nominal Rp
_AUTO_EMPH = re.compile(r"(\[[^\]]+\]|Rp\s?[\d.,]+(?:\s?rb)?)")


def strip_emphasis(text: str) -> str:
    return text.replace("**", "")


def _caption_words(caption: str) -> List[List[Tuple[str, bool]]]:
    """Pecah caption jadi kata; tiap kata = potongan (teks, ditekankan?) tanpa spasi di antaranya."""
    runs: List[Tuple[str, bool]] = []
    for i, part in enumerate(caption.split("**")):
        if i % 2:
            runs.append((part, True))
            continue
        for j, chunk in enumerate(_AUTO_EMPH.split(part)):
            if chunk:
                runs.append((chunk, bool(j % 2)))
    words, cur = [], []
    for text, emph in runs:
        for piece in re.split(r"(\s+)", text):
            if not piece:
                continue
            if piece.isspace():
                if cur:
                    words.append(cur)
                    cur = []
            else:
                cur.append((piece, emph))
    if cur:
        words.append(cur)
    return words


@dataclass
class RecordedBeat:
    step_no: int
    title: str
    caption: str
    narration: str
    still_path: str
    frame_rgb: np.ndarray
    target_rect: Optional[Tuple[int, int, int, int]]
    zoom: float
    click: bool
    audio_mp3: Path
    audio_dur: float
    pause_after: float = MIN_PAUSE
    highlight: bool = True
    spotlight: Optional[bool] = None


@dataclass
class ChapterMeta:
    slug: str
    menu_label: str
    title: str
    summary: str
    video_rel: str
    duration_sec: float
    steps: List[dict] = field(default_factory=list)


def _ease_in_out(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 3 * t * t - 2 * t * t * t


def _draw_cursor(frame_bgr: np.ndarray, cx: int, cy: int, ripple: float = 0.0):
    if 0.0 < ripple < 1.0:
        rad = int(12 + 34 * ripple)
        overlay = frame_bgr.copy()
        cv2.circle(overlay, (cx, cy), rad, (15, 118, 110), 3, cv2.LINE_AA)
        alpha = max(0.0, 0.75 * (1.0 - ripple))
        cv2.addWeighted(overlay, alpha, frame_bgr, 1.0 - alpha, 0, frame_bgr)

    # Panah kursor modern berbingkai putih agar jelas di segala warna latar
    pts = np.array([
        [cx, cy],
        [cx, cy + 28],
        [cx + 8, cy + 21],
        [cx + 15, cy + 32],
        [cx + 20, cy + 29],
        [cx + 13, cy + 18],
        [cx + 22, cy + 17],
    ], dtype=np.int32)
    cv2.fillPoly(frame_bgr, [pts], (15, 23, 42), cv2.LINE_AA)
    cv2.polylines(frame_bgr, [pts], True, (255, 255, 255), 2, cv2.LINE_AA)


def _build_caption_patch(
    menu_label: str,
    step_no: int,
    total_steps: int,
    title: str,
    caption: str,
) -> Tuple[np.ndarray, np.ndarray]:
    """Subtitle 36px ber-outline tebal tanpa kotak latar; kata kunci disorot emas."""
    bar_w, bar_h = CAPTION_BAR_W, CAPTION_BAR_H
    overlay = Image.new("RGBA", (bar_w, bar_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    stroke_dark = (15, 23, 42, 255)
    shadow = (0, 0, 0, 170)
    white, gold = (255, 255, 255, 255), (253, 224, 71, 255)

    def _txt(xy, s, font, fill, stroke=6):
        draw.text((xy[0] + 2, xy[1] + 3), s, fill=shadow, font=font, stroke_width=stroke, stroke_fill=shadow)
        draw.text(xy, s, fill=fill, font=font, stroke_width=stroke, stroke_fill=stroke_dark)

    header_txt = f"[{menu_label} • {step_no}/{total_steps}]  {strip_emphasis(title)}"
    hb = draw.textbbox((0, 0), header_txt, font=FONT_TITLE, stroke_width=5)
    _txt((max(12, (bar_w - (hb[2] - hb[0])) // 2), 6), header_txt, FONT_TITLE, (94, 234, 212, 255), stroke=5)

    space_w = draw.textlength(" ", font=FONT_CAPTION)
    max_w = bar_w - 48
    lines, cur, cur_w = [], [], 0.0
    for word in _caption_words(caption):
        ww = sum(draw.textlength(p, font=FONT_CAPTION) for p, _ in word)
        need = ww if not cur else cur_w + space_w + ww
        if cur and need > max_w:
            lines.append((cur, cur_w))
            cur, cur_w = [word], ww
        else:
            cur.append(word)
            cur_w = need
    if cur:
        lines.append((cur, cur_w))

    y_line = 60
    for line_words, line_w in lines[:3]:
        x = max(12.0, (bar_w - line_w) / 2.0)
        for word in line_words:
            for piece, emph in word:
                _txt((x, y_line), piece, FONT_CAPTION, gold if emph else white)
                x += draw.textlength(piece, font=FONT_CAPTION)
            x += space_w
        y_line += CAPTION_LINE_H

    arr = np.array(overlay, dtype=np.float32)  # RGBA
    patch_bgr_f32 = arr[:, :, [2, 1, 0]]
    alpha_norm = arr[:, :, 3:4] / 255.0
    return patch_bgr_f32 * alpha_norm, 1.0 - alpha_norm


def _stamp_caption_patch(
    img_bgr: np.ndarray,
    premul_bgr_f32: np.ndarray,
    inv_alpha_norm: np.ndarray,
    dock_top: bool = False,
) -> np.ndarray:
    """Tempelkan patch keterangan pre-render hanya pada region bilah (50x lebih cepat)."""
    ph, pw = premul_bgr_f32.shape[:2]
    x1 = (VIDEO_W - pw) // 2
    y1 = 14 if dock_top else (VIDEO_H - ph - 16)
    roi = img_bgr[y1 : y1 + ph, x1 : x1 + pw].astype(np.float32)
    blended = roi * inv_alpha_norm + premul_bgr_f32
    img_bgr[y1 : y1 + ph, x1 : x1 + pw] = blended.astype(np.uint8)
    return img_bgr


class TutorialDirector:
    def __init__(self, main_win, out_dir: Path):
        self.win = main_win
        self.out_dir = out_dir
        self.videos_dir = out_dir / "videos"
        self.stills_dir = out_dir / "stills"
        self.work_dir = out_dir / "_work"
        self.tts_cache_dir = self.work_dir / "tts_cache"
        for d in (self.videos_dir, self.stills_dir, self.work_dir, self.tts_cache_dir):
            d.mkdir(parents=True, exist_ok=True)
        self.chapters: List[ChapterMeta] = []

    def pump(self, seconds: float = 0.35):
        end = time.time() + seconds
        while time.time() < end:
            try:
                self.win.update()
            except Exception:
                break
            time.sleep(0.025)

    def _get_tts_mp3(self, text: str) -> Tuple[Path, float]:
        key = hashlib.sha256(f"{TTS_VOICE}|{TTS_RATE}|{text}".encode("utf-8")).hexdigest()[:16]
        mp3_path = self.tts_cache_dir / f"{key}.mp3"
        if not mp3_path.exists() or mp3_path.stat().st_size <= 256:
            mp3_path.unlink(missing_ok=True)
            asyncio.run(_synthesize_tts_file(text, mp3_path))
        dur = probe_media_duration(mp3_path)
        return mp3_path, dur

    def record_chapter(
        self,
        slug: str,
        menu_label: str,
        chapter_title: str,
        summary: str,
        actions_fn: Callable[[dict], None],
    ) -> ChapterMeta:
        print(f"\n=== Merekam Tutorial: {menu_label} ({slug}) ===")
        still_dir = self.stills_dir / slug
        still_dir.mkdir(parents=True, exist_ok=True)
        for old_png in still_dir.glob("*.png"):
            try:
                old_png.unlink()
            except Exception:
                pass
        beats_spec: List[dict] = []

        class _SceneCtx:
            def __init__(self, director: TutorialDirector):
                self._d = director

            def pump(self, sec: float = 0.35):
                self._d.pump(sec)

            def beat(
                self,
                title: str,
                narration: str,
                caption: str,
                target=None,
                zoom: float = 1.0,
                click: bool = False,
                settle: float = 0.45,
                pause_after: float = MIN_PAUSE,
                highlight: bool = True,
                spotlight: Optional[bool] = None,
            ):
                self._d.pump(settle)
                img, geom = capture_window_composited(self._d.win)
                rect = widget_rect_in_video(target, geom) if target is not None else None

                still_dir = self._d.stills_dir / slug
                still_dir.mkdir(parents=True, exist_ok=True)
                step_no = len(beats_spec) + 1
                safe = "".join(c if c.isalnum() else "_" for c in title.lower()).strip("_")[:36]
                still_file = still_dir / f"{step_no:02d}_{safe}.png"
                img.save(still_file)

                mp3_path, audio_dur = self._d._get_tts_mp3(narration)
                beats_spec.append(
                    RecordedBeat(
                        step_no=step_no,
                        title=title,
                        caption=caption,
                        narration=narration,
                        still_path=str(still_file.relative_to(self._d.out_dir)).replace("\\", "/"),
                        frame_rgb=np.array(img),
                        target_rect=rect,
                        zoom=max(1.0, min(2.2, zoom)),
                        click=click,
                        audio_mp3=mp3_path,
                        audio_dur=audio_dur,
                        pause_after=max(pause_after, MIN_PAUSE),
                        highlight=highlight,
                        spotlight=spotlight,
                    )
                )

        ctx = _SceneCtx(self)
        actions_fn(ctx)

        if not beats_spec:
            raise RuntimeError(f"Tidak ada beat terekam untuk chapter {slug}")

        # Bangun 1 trek audio WAV presisi (44.1kHz stereo) + daftar durasi per beat
        beat_durations: List[float] = []
        audio_parts: List[Path] = []
        for b in beats_spec:
            n_frames = max(int(round(FPS * (b.audio_dur + b.pause_after))), int(round(FPS * 1.6)))
            exact_dur = n_frames / float(FPS)
            beat_durations.append(exact_dur)

            padded_wav = self.work_dir / f"{slug}_b{b.step_no:02d}.wav"
            subprocess.run(
                [
                    "ffmpeg", "-y", "-v", "error", "-i", str(b.audio_mp3),
                    "-af", f"apad=whole_dur={exact_dur:.4f}",
                    "-t", f"{exact_dur:.4f}",
                    "-ar", "44100", "-ac", "2", str(padded_wav),
                ],
                check=True,
            )
            audio_parts.append(padded_wav)

        concat_txt = self.work_dir / f"{slug}_audio.txt"
        concat_txt.write_text(
            "\n".join(f"file '{p.as_posix()}'" for p in audio_parts),
            encoding="utf-8",
        )
        full_wav = self.work_dir / f"{slug}_full.wav"
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c:a", "pcm_s16le", str(full_wav)],
            check=True,
        )

        # Render frame 1920x1080 @30fps dan pipe langsung ke ffmpeg H.264 + AAC
        out_mp4 = self.videos_dir / f"{slug}.mp4"
        ff_proc = subprocess.Popen(
            [
                "ffmpeg", "-y", "-v", "error",
                "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{VIDEO_W}x{VIDEO_H}", "-r", str(FPS), "-i", "-",
                "-i", str(full_wav),
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-shortest",
                str(out_mp4),
            ],
            stdin=subprocess.PIPE,
        )

        cur_x, cur_y = float(VIDEO_W // 2), float(VIDEO_H // 2)
        cur_scale, cur_fx, cur_fy = 1.0, float(VIDEO_W // 2), float(VIDEO_H // 2)
        total_steps = len(beats_spec)

        for b, exact_dur in zip(beats_spec, beat_durations):
            n_frames = int(round(exact_dur * FPS))
            base_bgr = cv2.cvtColor(b.frame_rgb, cv2.COLOR_RGB2BGR)
            if b.target_rect:
                tx1, ty1, tx2, ty2 = b.target_rect
                tw = max(40, tx2 - tx1)
                th = max(32, ty2 - ty1)
                goal_x = (tx1 + tx2) / 2.0
                goal_y = (ty1 + ty2) / 2.0
                # Hitung zoom aman agar elemen target tetap utuh di kanvas sambil menyingkir dari bilah keterangan
                max_fit_scale = max(1.0, min((VIDEO_W - 120) / tw, (VIDEO_H - 200) / th))
                goal_scale = max(1.0, min(b.zoom, max_fit_scale)) if b.zoom > 1.01 else 1.0
            else:
                goal_x, goal_y = float(VIDEO_W // 2), float(VIDEO_H // 2)
                goal_scale = b.zoom

            # Geser fokus kamera sedikit ke bawah agar kontrol target naik menjauhi caption bawah
            goal_fx = goal_x
            if b.target_rect and goal_scale > 1.04:
                crop_h_goal = VIDEO_H / goal_scale
                safe_top = b.target_rect[1] - 28.0
                shifted_y = goal_y + crop_h_goal * 0.05
                goal_fy = min(shifted_y, safe_top + crop_h_goal / 2.0)
            else:
                goal_fy = goal_y

            start_x, start_y = cur_x, cur_y
            start_scale, start_fx, start_fy = cur_scale, cur_fx, cur_fy

            move_frames = min(n_frames, int(0.85 * FPS))
            hl_start = int(0.14 * FPS)
            hl_full = hl_start + int(0.25 * FPS)
            click_end = min(n_frames, move_frames + int(0.45 * FPS))
            use_spotlight = (
                b.spotlight if b.spotlight is not None
                else bool(b.target_rect and b.highlight and (goal_scale > 1.04 or (b.target_rect[2] - b.target_rect[0]) < VIDEO_W * 0.78))
            )
            premul_cap, inv_alpha_cap = _build_caption_patch(menu_label, b.step_no, total_steps, b.title, b.caption)
            settle_at = max(
                move_frames,
                click_end if b.click else 0,
                hl_full if (b.target_rect and b.highlight and use_spotlight) else hl_start,
            )
            cached_settled_bytes = None

            for f_idx in range(n_frames):
                if cached_settled_bytes is not None:
                    ff_proc.stdin.write(cached_settled_bytes)
                    continue

                t_move = _ease_in_out(f_idx / max(1, move_frames))
                cx = start_x + (goal_x - start_x) * t_move
                cy = start_y + (goal_y - start_y) * t_move
                sc = start_scale + (goal_scale - start_scale) * t_move
                fx = start_fx + (goal_fx - start_fx) * t_move
                fy = start_fy + (goal_fy - start_fy) * t_move

                work_bgr = base_bgr.copy()
                if b.target_rect and b.highlight and f_idx >= hl_start:
                    x1, y1, x2, ty2_h = b.target_rect
                    rx1, ry1 = max(4, x1 - 5), max(4, y1 - 5)
                    rx2, ry2 = min(VIDEO_W - 4, x2 + 5), min(VIDEO_H - 4, ty2_h + 5)
                    if use_spotlight:
                        fade = min(1.0, (f_idx - hl_start) / max(1, hl_full - hl_start))
                        dimmed = cv2.convertScaleAbs(work_bgr, alpha=1.0 - 0.26 * fade, beta=0)
                        dimmed[ry1:ry2, rx1:rx2] = work_bgr[ry1:ry2, rx1:rx2]
                        work_bgr = dimmed
                    cv2.rectangle(work_bgr, (rx1, ry1), (rx2, ry2), (15, 23, 42), 5, cv2.LINE_AA)
                    cv2.rectangle(work_bgr, (rx1, ry1), (rx2, ry2), (166, 184, 20), 3, cv2.LINE_AA)

                ripple = 0.0
                if b.click and move_frames <= f_idx <= click_end:
                    ripple = (f_idx - move_frames) / max(1, (click_end - move_frames))

                _draw_cursor(work_bgr, int(round(cx)), int(round(cy)), ripple=ripple)

                dock_top = False
                if sc > 1.01:
                    crop_w = int(round(VIDEO_W / sc))
                    crop_h = int(round(VIDEO_H / sc))
                    c_x1 = int(round(max(0, min(VIDEO_W - crop_w, fx - crop_w / 2.0))))
                    c_y1 = int(round(max(0, min(VIDEO_H - crop_h, fy - crop_h / 2.0))))
                    roi = work_bgr[c_y1 : c_y1 + crop_h, c_x1 : c_x1 + crop_w]
                    out_bgr = cv2.resize(roi, (VIDEO_W, VIDEO_H), interpolation=cv2.INTER_CUBIC)
                    if b.target_rect and b.highlight:
                        mapped_y2 = (b.target_rect[3] - c_y1) * (VIDEO_H / float(crop_h))
                        dock_top = mapped_y2 > (VIDEO_H - CAPTION_BAR_H - 24)
                else:
                    out_bgr = work_bgr
                    if b.target_rect and b.highlight and (goal_scale <= 1.01):
                        dock_top = b.target_rect[3] > (VIDEO_H - CAPTION_BAR_H - 24) and (b.target_rect[3] - b.target_rect[1]) < VIDEO_H * 0.65

                out_bgr = _stamp_caption_patch(out_bgr, premul_cap, inv_alpha_cap, dock_top=dock_top)
                frame_bytes = out_bgr.tobytes()
                ff_proc.stdin.write(frame_bytes)
                if f_idx >= settle_at:
                    cached_settled_bytes = frame_bytes

        ff_proc.stdin.close()
        ret = ff_proc.wait()
        if ret != 0:
            raise RuntimeError(f"FFmpeg encode gagal untuk {slug} (exit={ret})")

        # Subtitle sudah di-burn-in ke MP4; jangan tulis .srt senama di videos/ agar player tidak menampilkan double subtitle.
        (self.videos_dir / f"{slug}.srt").unlink(missing_ok=True)

        # Bersihkan WAV sementara per-chapter
        for p in [*audio_parts, concat_txt, full_wav]:
            try:
                p.unlink(missing_ok=True)
            except Exception:
                pass

        total_dur = sum(beat_durations)
        meta = ChapterMeta(
            slug=slug,
            menu_label=menu_label,
            title=chapter_title,
            summary=summary,
            video_rel=f"videos/{slug}.mp4",
            duration_sec=round(total_dur, 2),
            steps=[
                {
                    "step_no": b.step_no,
                    "title": strip_emphasis(b.title),
                    "caption": strip_emphasis(b.caption),
                    "narration": b.narration,
                    "still": b.still_path,
                    "duration_sec": round(d, 2),
                }
                for b, d in zip(beats_spec, beat_durations)
            ],
        )
        self.chapters.append(meta)
        ch_dir = self.work_dir / "chapters"
        ch_dir.mkdir(parents=True, exist_ok=True)
        (ch_dir / f"{slug}.json").write_text(
            json.dumps({
                "slug": meta.slug,
                "menu_label": meta.menu_label,
                "title": meta.title,
                "summary": meta.summary,
                "video_rel": meta.video_rel,
                "duration_sec": meta.duration_sec,
                "steps": meta.steps,
            }, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"  [OK] {out_mp4} ({total_dur:.1f}s, {len(beats_spec)} langkah)")
        return meta

    def write_guides(self):
        """Hasilkan file teks Panduan Lengkap (Markdown) & portal pemutar HTML lokal (gabung seluruh chapter JSON)."""
        ch_dir = self.work_dir / "chapters"
        merged = {}
        if ch_dir.exists():
            for jf in sorted(ch_dir.glob("*.json")):
                data = json.loads(jf.read_text(encoding="utf-8"))
                merged[data["slug"]] = ChapterMeta(**data)
        for ch in self.chapters:
            merged[ch.slug] = ch
        all_chapters = [merged[k] for k in sorted(merged.keys())]

        total_vid = len(all_chapters)
        md_lines = [
            "# Panduan Lengkap & Video Tutorial Aplikasi TOKOKU POS (Per Halaman)",
            "",
            f"> Tersedia **{total_vid} Video Tutorial** terstruktur per halaman/modul aplikasi desktop TOKOKU lengkap dengan narasi suara Bahasa Indonesia, efek zoom in/zoom out, highlight visual, keterangan di layar, dan langkah penggunaan tertulis.",
            "",
            "## Daftar Halaman & Video Tutorial",
            "",
            "| No | Kelompok Menu | Judul Halaman / Tutorial | Durasi | File Video |",
            "|---|---|---|---|---|",
        ]
        for idx, ch in enumerate(all_chapters, 1):
            md_lines.append(
                f"| {idx} | **{ch.menu_label}** | {ch.title} | {ch.duration_sec:.1f} dtk | [{ch.video_rel}]({ch.video_rel}) |"
            )

        md_lines.append("")
        for idx, ch in enumerate(all_chapters, 1):
            md_lines.extend([
                "---",
                "",
                f"## {idx}. [{ch.menu_label}] {ch.title}",
                f"**Video:** `{ch.video_rel}` ({ch.duration_sec:.1f} detik)",
                "",
                ch.summary,
                "",
            ])
            for st in ch.steps:
                md_lines.extend([
                    f"### Langkah {st['step_no']}: {st['title']}",
                    f"- **Ringkasan Layar:** {st['caption']}",
                    f"- **Penjelasan Lengkap:** {st['narration']}",
                    f"- **Tangkapan Layar:** ![{st['title']}]({st['still']})",
                    "",
                ])

        md_path = self.out_dir / "PANDUAN_LENGKAP_TOKOKU.md"
        md_path.write_text("\n".join(md_lines), encoding="utf-8")

        # Kelompokkan tombol pintas filter berdasarkan Kelompok Menu
        seen_menus = []
        for ch in all_chapters:
            if ch.menu_label not in seen_menus:
                seen_menus.append(ch.menu_label)
        nav_pills = ['<button class="pill active" onclick="filterMenu(\'ALL\', this)">Semua Halaman (' + str(total_vid) + ')</button>']
        for ml in seen_menus:
            cnt = sum(1 for c in all_chapters if c.menu_label == ml)
            safe_ml = ml.replace("'", "\\'")
            nav_pills.append(f'<button class="pill" onclick="filterMenu(\'{safe_ml}\', this)">{ml} ({cnt})</button>')

        cards_html = []
        for idx, ch in enumerate(all_chapters, 1):
            steps_li = "\n".join(
                f"<li><strong>{st['step_no']}. {st['title']}</strong> — {st['caption']}</li>"
                for st in ch.steps
            )
            poster_attr = f' poster="{ch.steps[0]["still"]}"' if ch.steps else ""
            cards_html.append(
                f"""
                <section class="card" id="{ch.slug}" data-menu="{ch.menu_label}">
                  <div class="card-head">
                    <span class="badge">{idx:02d}. {ch.menu_label}</span>
                    <h2>{ch.title}</h2>
                    <span class="dur">{ch.duration_sec:.1f} detik • {len(ch.steps)} langkah</span>
                  </div>
                  <p class="summary">{ch.summary}</p>
                  <video controls preload="metadata"{poster_attr}>
                    <source src="{ch.video_rel}" type="video/mp4">
                  </video>
                  <ol class="steps">{steps_li}</ol>
                </section>
                """
            )

        html_doc = f"""<!doctype html>
<html lang="id">
<head>
<meta charset="utf-8">
<title>Video Tutorial TOKOKU POS ({total_vid} Halaman)</title>
<style>
  body {{ font-family: 'Segoe UI', sans-serif; margin: 0; background: #f1f5f9; color: #0f172a; }}
  header {{ background: #0f766e; color: #fff; padding: 26px 40px; }}
  header h1 {{ margin: 0 0 6px; font-size: 25px; }}
  header p {{ margin: 0; color: #ccfbf1; }}
  nav.filters {{ max-width: 1120px; margin: 18px auto 0; padding: 0 20px; display: flex; flex-wrap: wrap; gap: 8px; }}
  .pill {{ border: 1px solid #cbd5e1; background: #fff; color: #0f172a; padding: 6px 14px; border-radius: 999px; font-size: 13px; font-weight: 600; cursor: pointer; }}
  .pill.active {{ background: #0f766e; color: #fff; border-color: #0f766e; }}
  main {{ max-width: 1120px; margin: 18px auto 32px; padding: 0 20px; display: grid; gap: 24px; }}
  .card {{ background: #fff; border: 1px solid #cbd5e1; border-radius: 12px; padding: 22px; }}
  .card-head {{ display: flex; flex-wrap: wrap; align-items: center; gap: 12px; margin-bottom: 8px; }}
  .badge {{ background: #0f766e; color: #fff; padding: 4px 12px; border-radius: 999px; font-weight: 700; font-size: 13px; }}
  .card-head h2 {{ margin: 0; font-size: 20px; flex: 1; }}
  .dur {{ color: #475569; font-size: 13px; font-weight: 600; }}
  .summary {{ color: #334155; margin: 0 0 14px; }}
  video {{ width: 100%; border-radius: 8px; border: 1px solid #cbd5e1; background: #0f172a; }}
  .steps {{ margin: 14px 0 0; padding-left: 22px; color: #1e293b; line-height: 1.6; }}
</style>
</head>
<body>
  <header>
    <h1>Pusat Video Tutorial &amp; Panduan TOKOKU POS (Per Halaman)</h1>
    <p>{total_vid} Video Tutorial dengan Efek Zoom In/Out, Simulasi Data Dummy, &amp; Narasi Bahasa Indonesia</p>
  </header>
  <nav class="filters">
    {''.join(nav_pills)}
  </nav>
  <main>
    {''.join(cards_html)}
  </main>
  <script>
    function filterMenu(menu, btn) {{
      document.querySelectorAll('.pill').forEach(b => b.classList.remove('active'));
      if (btn) btn.classList.add('active');
      document.querySelectorAll('section.card').forEach(c => {{
        c.style.display = (menu === 'ALL' || c.dataset.menu === menu) ? '' : 'none';
      }});
    }}
  </script>
</body>
</html>
"""
        (self.out_dir / "index.html").write_text(html_doc, encoding="utf-8")
