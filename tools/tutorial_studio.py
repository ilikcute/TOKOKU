"""
Engine Perekam Video Tutorial Desktop TOKOKU (4K 3840x2160 / 1080p H.264 + AAC).
Menangkap MainWindow + modal/jendela laporan via Win32 PrintWindow,
mendukung rekaman live-action (ketik per karakter, klik, keycap badge),
kursor halus, highlight kontrol, spotlight zoom, subtitle sinkron WordBoundary (edge-tts),
serta watermark, intro, dan outro identitas developer.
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
QUALITY_PRESETS = {
    "4k": (3840, 2160, 16),
    "1080p": (1920, 1080, 18),
}
VIDEO_W, VIDEO_H, FPS = 3840, 2160, 30
TTS_VOICE = "id-ID-GadisNeural"
TTS_RATE = "-8%"
MIN_PAUSE = 0.9
INTRO_SEC = 2.2
OUTRO_SEC = 3.0
DEFAULT_WATERMARK = "Copyright by : Likin - ilikcute@gmail.com WA +62 895-3346-26789 - Esoft"
DEFAULT_DEV_CONTACT = "Likin  •  WA +62 895-3346-26789  •  ilikcute@gmail.com"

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


def capture_window_composited(
    main_win,
    video_w: int = VIDEO_W,
    video_h: int = VIDEO_H,
) -> Tuple[Image.Image, Tuple[int, int, float, int, int]]:
    """Tangkap MainWindow beserta seluruh Toplevel modal/laporan terbuka lalu peta ke video_w x video_h."""
    import tkinter as tk

    main_win.update_idletasks()
    main_hwnd = _get_hwnd(main_win)
    base_img, base_rect = _grab_window_raw(main_hwnd)
    if base_img is None:
        return Image.new("RGB", (video_w, video_h), (241, 245, 249)), (0, 0, 1.0, 0, 0)

    pad_x = max(0, min(14, main_win.winfo_rootx() - base_rect[0]))
    if base_img.height - pad_x > 200 and base_img.width - 2 * pad_x > 300:
        base_img = base_img.crop((pad_x, 0, base_img.width - pad_x, base_img.height - pad_x))
        orig_x, orig_y = base_rect[0] + pad_x, base_rect[1]
    else:
        orig_x, orig_y = base_rect[0], base_rect[1]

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
            ch_img, ch_rect = _grab_window_raw(_get_hwnd(top))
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
    if (src_w, src_h) != (video_w, video_h):
        canvas = Image.new("RGB", (video_w, video_h), (241, 245, 249))
        scale = min(video_w / src_w, video_h / src_h)
        new_w, new_h = int(round(src_w * scale)), int(round(src_h * scale))
        resized = base_img.resize((new_w, new_h), Image.Resampling.LANCZOS)
        off_x, off_y = (video_w - new_w) // 2, (video_h - new_h) // 2
        canvas.paste(resized, (off_x, off_y))
        return canvas, (orig_x, orig_y, scale, off_x, off_y)
    return base_img, (orig_x, orig_y, 1.0, 0, 0)


def widget_rect_in_video(
    widget,
    geom_info: Tuple[int, int, float, int, int],
    video_w: int = VIDEO_W,
    video_h: int = VIDEO_H,
) -> Optional[Tuple[int, int, int, int]]:
    """Konversi satu widget atau daftar widget Tk/CTk menjadi bounding box pada kanvas video."""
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
            boxes.append((
                int(round(wx1 * scale + off_x)),
                int(round(wy1 * scale + off_y)),
                int(round((wx1 + ww) * scale + off_x)),
                int(round((wy1 + wh) * scale + off_y)),
            ))
        except Exception:
            continue
    if not boxes:
        return None
    x1 = max(8, min(video_w - 24, min(b[0] for b in boxes)))
    y1 = max(8, min(video_h - 24, min(b[1] for b in boxes)))
    x2 = max(x1 + 20, min(video_w - 8, max(b[2] for b in boxes)))
    y2 = max(y1 + 20, min(video_h - 8, max(b[3] for b in boxes)))
    return (x1, y1, x2, y2)


def _safe_unlink(path: Path, retries: int = 5):
    for i in range(retries):
        try:
            path.unlink(missing_ok=True)
            return
        except PermissionError:
            if i < retries - 1:
                time.sleep(0.25 * (i + 1))


async def _synthesize_tts_file(text: str, out_mp3: Path, out_timing_json: Path):
    """Sintesis audio MP3 sekaligus menyimpan timestamp WordBoundary untuk sinkronisasi subtitle."""
    last_err = None
    for attempt in range(4):
        tmp_mp3 = out_mp3.parent / f"{out_mp3.stem}.{os.getpid()}.{attempt}.part"
        timings: List[dict] = []
        try:
            _safe_unlink(tmp_mp3)
            comm = edge_tts.Communicate(
                text, voice=TTS_VOICE, rate=TTS_RATE, boundary="WordBoundary"
            )
            with open(tmp_mp3, "wb") as fp:
                async for chunk in comm.stream():
                    ctype = chunk.get("type")
                    if ctype == "audio":
                        fp.write(chunk["data"])
                    elif ctype == "WordBoundary":
                        off = float(chunk.get("offset", 0)) / 10_000_000.0
                        dur = float(chunk.get("duration", 0)) / 10_000_000.0
                        wtxt = str(chunk.get("text", "")).strip()
                        if wtxt:
                            timings.append({"start": round(off, 4), "end": round(off + max(0.05, dur), 4), "text": wtxt})
            if tmp_mp3.exists() and tmp_mp3.stat().st_size > 256:
                for r in range(5):
                    try:
                        os.replace(tmp_mp3, out_mp3)
                        break
                    except PermissionError:
                        if r == 4:
                            raise
                        await asyncio.sleep(0.3 * (r + 1))
                out_timing_json.write_text(json.dumps(timings, ensure_ascii=False), encoding="utf-8")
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
        return ImageFont.truetype(fname, max(10, int(size)))
    except Exception:
        return ImageFont.load_default()


# Penekanan otomatis: shortcut [F1]/[Ctrl+L] dan nominal Rp
_AUTO_EMPH = re.compile(r"(\[[^\]]+\]|Rp\s?[\d.,]+(?:\s?rb)?)")
_PUNCT_BREAK = re.compile(r"[.,;:!?]$")


def strip_emphasis(text: str) -> str:
    return text.replace("**", "")


def _build_synced_cues(
    narration: str,
    word_timings: List[dict],
    audio_dur: float,
    max_words: int = 10,
) -> List[Tuple[float, float, str]]:
    """Kelompokkan WordBoundary menjadi cue frase sinkron dengan suara (fallback proporsional per kalimat)."""
    cues: List[Tuple[float, float, str]] = []
    if word_timings:
        buf: List[dict] = []
        for idx, wt in enumerate(word_timings):
            buf.append(wt)
            txt = wt["text"]
            should_break = (
                len(buf) >= max_words
                or (len(buf) >= 4 and _PUNCT_BREAK.search(txt))
                or idx == len(word_timings) - 1
            )
            if should_break:
                start_s = max(0.0, float(buf[0]["start"]))
                end_s = max(start_s + 0.25, float(buf[-1]["end"]))
                phrase = " ".join(x["text"] for x in buf)
                phrase = re.sub(r"\s+([.,;:!?])", r"\1", phrase)
                cues.append((start_s, end_s, phrase))
                buf = []
        # Rapatkan jeda kecil antar cue agar subtitle tidak berkedip
        for i in range(len(cues) - 1):
            s0, e0, t0 = cues[i]
            s1, _e1, _t1 = cues[i + 1]
            if s1 > e0 and s1 - e0 < 0.6:
                cues[i] = (s0, s1, t0)
        return cues

    # Fallback: bagi narasi per kalimat/klausa proporsional panjang teks
    parts = [p.strip() for p in re.split(r"(?<=[.!?;:])\s+", narration.strip()) if p.strip()]
    if not parts:
        return [(0.0, audio_dur, narration.strip())]
    total_chars = max(1, sum(len(p) for p in parts))
    t = 0.0
    for p in parts:
        span = max(0.5, audio_dur * (len(p) / total_chars))
        cues.append((t, min(audio_dur, t + span), p))
        t += span
    if cues:
        s_last, _e_last, t_last = cues[-1]
        cues[-1] = (s_last, audio_dur, t_last)
    return cues


def _fmt_srt_time(seconds: float) -> str:
    ms_total = max(0, int(round(seconds * 1000)))
    hh, rem = divmod(ms_total, 3_600_000)
    mm, rem = divmod(rem, 60_000)
    ss, ms = divmod(rem, 1000)
    return f"{hh:02d}:{mm:02d}:{ss:02d},{ms:03d}"


def _caption_words(caption: str) -> List[List[Tuple[str, bool]]]:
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
class LiveFrame:
    frame_rgb: np.ndarray
    hold_frames: int = 2
    keycap: Optional[str] = None
    target_rect: Optional[Tuple[int, int, int, int]] = None
    click: bool = False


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
    word_timings: List[dict] = field(default_factory=list)
    live_frames: Optional[List[LiveFrame]] = None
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


def _draw_cursor(frame_bgr: np.ndarray, cx: int, cy: int, ui_scale: float = 1.0, ripple: float = 0.0):
    if 0.0 < ripple < 1.0:
        rad = int(round((12 + 34 * ripple) * ui_scale))
        overlay = frame_bgr.copy()
        cv2.circle(overlay, (cx, cy), rad, (15, 118, 110), max(2, int(round(3 * ui_scale))), cv2.LINE_AA)
        alpha = max(0.0, 0.78 * (1.0 - ripple))
        cv2.addWeighted(overlay, alpha, frame_bgr, 1.0 - alpha, 0, frame_bgr)

    s = ui_scale
    pts = np.array([
        [cx, cy],
        [cx, cy + int(28 * s)],
        [cx + int(8 * s), cy + int(21 * s)],
        [cx + int(15 * s), cy + int(32 * s)],
        [cx + int(20 * s), cy + int(29 * s)],
        [cx + int(13 * s), cy + int(18 * s)],
        [cx + int(22 * s), cy + int(17 * s)],
    ], dtype=np.int32)
    cv2.fillPoly(frame_bgr, [pts], (15, 23, 42), cv2.LINE_AA)
    cv2.polylines(frame_bgr, [pts], True, (255, 255, 255), max(1, int(round(2 * s))), cv2.LINE_AA)


def _rgba_to_premul(overlay: Image.Image) -> Tuple[np.ndarray, np.ndarray]:
    arr = np.array(overlay, dtype=np.float32)
    patch_bgr_f32 = arr[:, :, [2, 1, 0]]
    alpha_norm = arr[:, :, 3:4] / 255.0
    return patch_bgr_f32 * alpha_norm, 1.0 - alpha_norm


def _stamp_roi(img_bgr: np.ndarray, premul: np.ndarray, inv_alpha: np.ndarray, x1: int, y1: int):
    ph, pw = premul.shape[:2]
    vh, vw = img_bgr.shape[:2]
    if x1 < 0 or y1 < 0 or x1 + pw > vw or y1 + ph > vh:
        return
    roi = img_bgr[y1:y1 + ph, x1:x1 + pw].astype(np.float32)
    img_bgr[y1:y1 + ph, x1:x1 + pw] = (roi * inv_alpha + premul).astype(np.uint8)


def _build_watermark_patch(text: str, ui_scale: float, max_w: int = 3840) -> Tuple[np.ndarray, np.ndarray]:
    stroke_w = max(1, int(round(2 * ui_scale)))
    font_size = max(14, int(round(34 * ui_scale)))
    min_size = max(12, int(round(16 * ui_scale)))
    target_max_w = int(max_w * 0.90)
    dummy = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    font = _load_font(True, font_size)
    bbox = dummy.textbbox((0, 0), text, font=font, stroke_width=stroke_w)
    while (bbox[2] - bbox[0]) > target_max_w and font_size > min_size:
        font_size -= 2
        font = _load_font(True, font_size)
        bbox = dummy.textbbox((0, 0), text, font=font, stroke_width=stroke_w)
    pad = max(2, int(round(4 * ui_scale)))
    pw = max(1, (bbox[2] - bbox[0]) + pad * 2)
    ph = max(1, (bbox[3] - bbox[1]) + pad * 2)
    overlay = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    draw.text(
        (-bbox[0] + pad, -bbox[1] + pad),
        text,
        font=font,
        fill=(15, 23, 42, 77),
        stroke_width=stroke_w,
        stroke_fill=(255, 255, 255, 64),
    )
    return _rgba_to_premul(overlay)


def _build_keycap_patch(label: str, ui_scale: float) -> Tuple[np.ndarray, np.ndarray]:
    text = f"⌨  {label}" if not label.startswith("Tekan") else label
    font = _load_font(True, int(round(26 * ui_scale)))
    dummy = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    tw = int(dummy.textlength(text, font=font))
    pad_x = int(round(20 * ui_scale))
    pad_y = int(round(10 * ui_scale))
    pw = tw + pad_x * 2
    ph = int(round(36 * ui_scale)) + pad_y * 2
    overlay = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    rad = int(round(12 * ui_scale))
    bw = max(2, int(round(3 * ui_scale)))
    draw.rounded_rectangle([0, 0, pw - 1, ph - 1], radius=rad, fill=(15, 118, 110, 235), outline=(253, 224, 71, 255), width=bw)
    draw.text((pad_x, pad_y), text, font=font, fill=(255, 255, 255, 255))
    return _rgba_to_premul(overlay)


def _build_caption_patch(
    menu_label: str,
    step_no: int,
    total_steps: int,
    title: str,
    spoken_text: str,
    ui_scale: float,
) -> Tuple[np.ndarray, np.ndarray]:
    bar_w = int(round(1760 * ui_scale))
    line_h = int(round(48 * ui_scale))
    font_title = _load_font(True, int(round(28 * ui_scale)))
    font_cap = _load_font(True, int(round(34 * ui_scale)))
    stroke_cap = max(3, int(round(5 * ui_scale)))
    stroke_hdr = max(2, int(round(4 * ui_scale)))

    measure = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    space_w = measure.textlength(" ", font=font_cap)
    max_w = bar_w - int(48 * ui_scale)
    lines, cur, cur_w = [], [], 0.0
    for word in _caption_words(spoken_text):
        ww = sum(measure.textlength(p, font=font_cap) for p, _ in word)
        need = ww if not cur else cur_w + space_w + ww
        if cur and need > max_w:
            lines.append((cur, cur_w))
            cur, cur_w = [word], ww
        else:
            cur.append(word)
            cur_w = need
    if cur:
        lines.append((cur, cur_w))

    bar_h = int(round((104 if len(lines) <= 1 else 152) * ui_scale))
    overlay = Image.new("RGBA", (bar_w, bar_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    stroke_dark = (15, 23, 42, 255)
    shadow = (0, 0, 0, 175)
    white, gold = (255, 255, 255, 255), (253, 224, 71, 255)

    def _txt(xy, s, font, fill, stroke):
        off = max(1, int(round(2 * ui_scale)))
        draw.text((xy[0] + off, xy[1] + off), s, fill=shadow, font=font, stroke_width=stroke, stroke_fill=shadow)
        draw.text(xy, s, fill=fill, font=font, stroke_width=stroke, stroke_fill=stroke_dark)

    header_txt = f"[{menu_label} • {step_no}/{total_steps}]  {strip_emphasis(title)}"
    hb = draw.textbbox((0, 0), header_txt, font=font_title, stroke_width=stroke_hdr)
    _txt((max(int(12 * ui_scale), (bar_w - (hb[2] - hb[0])) // 2), int(4 * ui_scale)), header_txt, font_title, (94, 234, 212, 255), stroke_hdr)

    y_line = int(48 * ui_scale)
    for line_words, line_w in lines[:2]:
        x = max(12.0 * ui_scale, (bar_w - line_w) / 2.0)
        for word in line_words:
            for piece, emph in word:
                _txt((x, y_line), piece, font_cap, gold if emph else white, stroke_cap)
                x += draw.textlength(piece, font=font_cap)
            x += space_w
        y_line += line_h

    return _rgba_to_premul(overlay)


def _wrap_text(draw: ImageDraw.ImageDraw, text: str, font, max_w: int) -> List[str]:
    words = text.split()
    lines, cur = [], ""
    for w in words:
        cand = w if not cur else f"{cur} {w}"
        if draw.textlength(cand, font=font) <= max_w:
            cur = cand
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def _build_intro_slate(
    video_w: int,
    video_h: int,
    menu_label: str,
    title: str,
    summary: str,
    dev_name: str,
    dev_location: str,
) -> np.ndarray:
    s = video_w / 1920.0
    img = Image.new("RGB", (video_w, video_h), (15, 23, 42))
    draw = ImageDraw.Draw(img)
    # Aksen atas teal
    draw.rectangle([0, 0, video_w, int(14 * s)], fill=(15, 118, 110))
    draw.rectangle([0, video_h - int(10 * s), video_w, video_h], fill=(15, 118, 110))

    f_badge = _load_font(True, int(28 * s))
    f_title = _load_font(True, int(62 * s))
    f_sum = _load_font(False, int(30 * s))
    f_dev = _load_font(True, int(24 * s))

    badge_txt = f"TUTORIAL TOKOKU POS  •  {menu_label.upper()}"
    bw = int(draw.textlength(badge_txt, font=f_badge)) + int(64 * s)
    bx1 = (video_w - bw) // 2
    by1 = int(280 * s)
    draw.rounded_rectangle([bx1, by1, bx1 + bw, by1 + int(64 * s)], radius=int(32 * s), fill=(15, 118, 110))
    draw.text((bx1 + int(32 * s), by1 + int(14 * s)), badge_txt, font=f_badge, fill=(255, 255, 255))

    y = by1 + int(110 * s)
    for ln in _wrap_text(draw, title, f_title, int(1520 * s))[:2]:
        lw = draw.textlength(ln, font=f_title)
        draw.text(((video_w - lw) / 2, y), ln, font=f_title, fill=(255, 255, 255))
        y += int(78 * s)

    y += int(24 * s)
    for ln in _wrap_text(draw, summary, f_sum, int(1380 * s))[:3]:
        lw = draw.textlength(ln, font=f_sum)
        draw.text(((video_w - lw) / 2, y), ln, font=f_sum, fill=(203, 213, 225))
        y += int(46 * s)

    dev_txt = f"Dikembangkan oleh {dev_name}  •  {dev_location}"
    dw = draw.textlength(dev_txt, font=f_dev)
    draw.text(((video_w - dw) / 2, int(920 * s)), dev_txt, font=f_dev, fill=(94, 234, 212))
    return cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)


def _build_outro_slate(
    video_w: int,
    video_h: int,
    title: str,
    dev_name: str,
    dev_location: str,
    dev_contact: str,
) -> np.ndarray:
    s = video_w / 1920.0
    img = Image.new("RGB", (video_w, video_h), (15, 23, 42))
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 0, video_w, int(14 * s)], fill=(15, 118, 110))
    draw.rectangle([0, video_h - int(10 * s), video_w, video_h], fill=(15, 118, 110))

    card_w, card_h = int(1080 * s), int(460 * s)
    cx1, cy1 = (video_w - card_w) // 2, (video_h - card_h) // 2
    draw.rounded_rectangle(
        [cx1, cy1, cx1 + card_w, cy1 + card_h],
        radius=int(24 * s),
        fill=(30, 41, 59),
        outline=(94, 234, 212),
        width=max(2, int(3 * s)),
    )

    f_done = _load_font(True, int(44 * s))
    f_sub = _load_font(False, int(26 * s))
    f_dev = _load_font(True, int(38 * s))
    f_info = _load_font(False, int(26 * s))

    def _center(text, y, font, fill):
        tw = draw.textlength(text, font=font)
        draw.text(((video_w - tw) / 2, y), text, font=font, fill=fill)

    _center("Tutorial Selesai", cy1 + int(58 * s), f_done, (94, 234, 212))
    _center(title[:62], cy1 + int(124 * s), f_sub, (226, 232, 240))
    draw.line([cx1 + int(120 * s), cy1 + int(188 * s), cx1 + card_w - int(120 * s), cy1 + int(188 * s)], fill=(71, 85, 105), width=max(1, int(2 * s)))
    _center(dev_name, cy1 + int(224 * s), f_dev, (255, 255, 255))
    _center(f"TOKOKU POS Enterprise  •  {dev_location}", cy1 + int(292 * s), f_info, (203, 213, 225))
    _center(dev_contact, cy1 + int(346 * s), f_info, (253, 224, 71))
    return cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)


class _ActionRecorder:
    """Perekam aksi langsung (ketik per karakter, tekan tombol, klik) untuk transaksi realistis."""

    def __init__(self, director: TutorialDirector, live_frames: List[LiveFrame]):
        self._d = director
        self._frames = live_frames

    def snap(
        self,
        hold_frames: int = 4,
        keycap: Optional[str] = None,
        target=None,
        click: bool = False,
        settle: float = 0.08,
    ):
        if settle > 0:
            self._d.pump(settle)
        img, geom = capture_window_composited(self._d.win, self._d.video_w, self._d.video_h)
        rect = widget_rect_in_video(target, geom, self._d.video_w, self._d.video_h) if target is not None else None
        self._frames.append(LiveFrame(np.array(img), max(1, int(hold_frames)), keycap, rect, click))

    def type_text(
        self,
        entry,
        text: str,
        clear_first: bool = True,
        chars_per_snap: int = 1,
        hold_frames: int = 2,
        keycap: Optional[str] = None,
        target=None,
        on_change: Optional[Callable[[], None]] = None,
    ):
        if entry is None:
            return
        try:
            entry.focus_set()
        except Exception:
            pass
        if clear_first:
            try:
                entry.delete(0, "end")
            except Exception:
                pass
        step = max(1, int(chars_per_snap))
        for i in range(0, len(text), step):
            chunk = text[i:i + step]
            try:
                entry.insert("end", chunk)
                if on_change:
                    on_change()
                else:
                    entry.event_generate("<KeyRelease>")
            except Exception:
                pass
            self.snap(hold_frames=hold_frames, keycap=keycap, target=target or entry, settle=0.05)

    def press_key(
        self,
        key_label: str,
        callback: Optional[Callable[[], None]] = None,
        hold_frames: int = 10,
        target=None,
        settle_after: float = 0.25,
    ):
        self.snap(hold_frames=max(4, hold_frames // 2), keycap=f"Tekan [{key_label}]", target=target, settle=0.06)
        if callback is not None:
            try:
                callback()
            except Exception:
                pass
        self.snap(hold_frames=hold_frames, keycap=f"Tekan [{key_label}]", target=target, settle=settle_after)

    def click(
        self,
        widget,
        callback: Optional[Callable[[], None]] = None,
        hold_frames: int = 8,
        settle_after: float = 0.25,
    ):
        self.snap(hold_frames=6, target=widget, click=True, settle=0.06)
        if callback is not None:
            try:
                callback()
            except Exception:
                pass
        self.snap(hold_frames=hold_frames, target=widget, click=False, settle=settle_after)


class TutorialDirector:
    def __init__(
        self,
        main_win,
        out_dir: Path,
        quality: str = "4k",
        dev_name: str = "Esoft",
        dev_location: str = "Semarang, Indonesia",
        dev_contact: str = "",
        watermark_text: str = "",
    ):
        self.win = main_win
        self.out_dir = out_dir
        self.quality = quality if quality in QUALITY_PRESETS else "4k"
        self.video_w, self.video_h, self.crf = QUALITY_PRESETS[self.quality]
        self.ui_scale = self.video_w / 1920.0
        self.dev_name = dev_name
        self.dev_location = dev_location
        self.dev_contact = dev_contact or DEFAULT_DEV_CONTACT
        self.watermark_text = watermark_text or DEFAULT_WATERMARK
        self.wm_premul, self.wm_inv_alpha = _build_watermark_patch(
            self.watermark_text, self.ui_scale, max_w=self.video_w
        )
        self._keycap_cache: dict = {}

        self.videos_dir = out_dir / "videos"
        self.subtitles_dir = out_dir / "subtitles"
        self.stills_dir = out_dir / "stills"
        self.work_dir = out_dir / "_work"
        self.tts_cache_dir = self.work_dir / "tts_cache"
        for d in (self.videos_dir, self.subtitles_dir, self.stills_dir, self.work_dir, self.tts_cache_dir):
            d.mkdir(parents=True, exist_ok=True)
        self.chapters: List[ChapterMeta] = []

    def _get_keycap_patch(self, label: str) -> Tuple[np.ndarray, np.ndarray]:
        if label not in self._keycap_cache:
            self._keycap_cache[label] = _build_keycap_patch(label, self.ui_scale)
        return self._keycap_cache[label]

    def pump(self, seconds: float = 0.35):
        end = time.time() + seconds
        while time.time() < end:
            try:
                self.win.update()
            except Exception:
                break
            time.sleep(0.025)

    def _get_tts_mp3(self, text: str) -> Tuple[Path, float, List[dict]]:
        key = hashlib.sha256(f"{TTS_VOICE}|{TTS_RATE}|WB|{text}".encode("utf-8")).hexdigest()[:16]
        mp3_path = self.tts_cache_dir / f"{key}.mp3"
        timing_path = self.tts_cache_dir / f"{key}.json"
        if not mp3_path.exists() or mp3_path.stat().st_size <= 256 or not timing_path.exists():
            mp3_path.unlink(missing_ok=True)
            timing_path.unlink(missing_ok=True)
            asyncio.run(_synthesize_tts_file(text, mp3_path, timing_path))
        dur = probe_media_duration(mp3_path)
        try:
            timings = json.loads(timing_path.read_text(encoding="utf-8"))
            if not isinstance(timings, list):
                timings = []
        except Exception:
            timings = []
        return mp3_path, dur, timings

    def _make_silence_wav(self, out_wav: Path, duration_sec: float):
        subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error",
                "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
                "-t", f"{duration_sec:.4f}",
                "-ar", "44100", "-ac", "2", str(out_wav),
            ],
            check=True,
        )

    def _stamp_overlays(self, out_bgr: np.ndarray, cap_patch, dock_top: bool, keycap: Optional[str]):
        cap_premul, cap_inv = cap_patch
        ch, cw = cap_premul.shape[:2]
        wm_h, wm_w = self.wm_premul.shape[:2]
        gap = int(round(4 * self.ui_scale))
        margin_edge = int(round(10 * self.ui_scale))
        cap_x1 = (self.video_w - cw) // 2
        wm_x1 = (self.video_w - wm_w) // 2
        if dock_top:
            cap_y1 = margin_edge
            wm_y1 = cap_y1 + ch + gap
        else:
            wm_y1 = self.video_h - wm_h - margin_edge
            cap_y1 = wm_y1 - gap - ch
        _stamp_roi(out_bgr, cap_premul, cap_inv, cap_x1, cap_y1)
        _stamp_roi(out_bgr, self.wm_premul, self.wm_inv_alpha, wm_x1, wm_y1)

        if keycap:
            kc_premul, kc_inv = self._get_keycap_patch(keycap)
            kc_x1 = int(32 * self.ui_scale)
            kc_y1 = (
                wm_y1 + wm_h + int(round(12 * self.ui_scale))
                if dock_top
                else max(int(round(24 * self.ui_scale)), cap_y1 - kc_premul.shape[0] - int(round(12 * self.ui_scale)))
            )
            _stamp_roi(out_bgr, kc_premul, kc_inv, kc_x1, kc_y1)

    def record_chapter(
        self,
        slug: str,
        menu_label: str,
        chapter_title: str,
        summary: str,
        actions_fn: Callable[[object], None],
    ) -> ChapterMeta:
        print(f"\n=== Merekam Tutorial [{self.quality.upper()}]: {menu_label} ({slug}) ===")
        still_dir = self.stills_dir / slug
        still_dir.mkdir(parents=True, exist_ok=True)
        for old_png in still_dir.glob("*.png"):
            try:
                old_png.unlink()
            except Exception:
                pass
        beats_spec: List[RecordedBeat] = []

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
                img, geom = capture_window_composited(self._d.win, self._d.video_w, self._d.video_h)
                rect = widget_rect_in_video(target, geom, self._d.video_w, self._d.video_h) if target is not None else None
                self._append_beat(title, narration, caption, img, rect, zoom, click, pause_after, highlight, spotlight, None)

            def action_beat(
                self,
                title: str,
                narration: str,
                caption: str,
                run_fn: Callable[[_ActionRecorder], None],
                target=None,
                zoom: float = 1.0,
                pause_after: float = MIN_PAUSE,
                highlight: bool = True,
                spotlight: Optional[bool] = None,
            ):
                live_frames: List[LiveFrame] = []
                rec = _ActionRecorder(self._d, live_frames)
                run_fn(rec)
                if not live_frames:
                    rec.snap(hold_frames=6, target=target)
                final_lf = live_frames[-1]
                img = Image.fromarray(final_lf.frame_rgb)
                rect = final_lf.target_rect
                if rect is None and target is not None:
                    _, geom = capture_window_composited(self._d.win, self._d.video_w, self._d.video_h)
                    rect = widget_rect_in_video(target, geom, self._d.video_w, self._d.video_h)
                self._append_beat(title, narration, caption, img, rect, zoom, final_lf.click, pause_after, highlight, spotlight, live_frames)

            def _append_beat(self, title, narration, caption, img, rect, zoom, click, pause_after, highlight, spotlight, live_frames):
                step_no = len(beats_spec) + 1
                safe = "".join(c if c.isalnum() else "_" for c in title.lower()).strip("_")[:36]
                still_file = still_dir / f"{step_no:02d}_{safe}.png"
                img.save(still_file)
                mp3_path, audio_dur, word_timings = self._d._get_tts_mp3(narration)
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
                        word_timings=word_timings,
                        live_frames=live_frames,
                        pause_after=max(pause_after, MIN_PAUSE),
                        highlight=highlight,
                        spotlight=spotlight,
                    )
                )

        actions_fn(_SceneCtx(self))
        if not beats_spec:
            raise RuntimeError(f"Tidak ada beat terekam untuk chapter {slug}")

        intro_frames = int(round(INTRO_SEC * FPS))
        outro_frames = int(round(OUTRO_SEC * FPS))
        intro_dur = intro_frames / float(FPS)
        outro_dur = outro_frames / float(FPS)

        intro_wav = self.work_dir / f"{slug}_intro.wav"
        outro_wav = self.work_dir / f"{slug}_outro.wav"
        self._make_silence_wav(intro_wav, intro_dur)
        self._make_silence_wav(outro_wav, outro_dur)

        beat_durations: List[float] = []
        audio_parts: List[Path] = [intro_wav]
        srt_entries: List[str] = []
        srt_idx = 1
        timeline_offset = intro_dur

        for b in beats_spec:
            min_live = (sum(lf.hold_frames for lf in b.live_frames) / float(FPS)) if b.live_frames else 0.0
            n_frames = max(
                int(round(FPS * (b.audio_dur + b.pause_after))),
                int(round(FPS * max(1.6, min_live + 0.4))),
            )
            exact_dur = n_frames / float(FPS)
            beat_durations.append(exact_dur)

            cues = _build_synced_cues(b.narration, b.word_timings, b.audio_dur)
            for cs, ce, ctxt in cues:
                srt_entries.append(
                    f"{srt_idx}\n{_fmt_srt_time(timeline_offset + cs)} --> {_fmt_srt_time(timeline_offset + min(exact_dur, ce))}\n{ctxt}\n"
                )
                srt_idx += 1
            timeline_offset += exact_dur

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
        audio_parts.append(outro_wav)

        concat_txt = self.work_dir / f"{slug}_audio.txt"
        concat_txt.write_text("\n".join(f"file '{p.as_posix()}'" for p in audio_parts), encoding="utf-8")
        full_wav = self.work_dir / f"{slug}_full.wav"
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c:a", "pcm_s16le", str(full_wav)],
            check=True,
        )

        # Simpan .srt sinkron di subfolder terpisah agar tidak memicu double-subtitle pada MP4 burn-in
        srt_path = self.subtitles_dir / f"{slug}.srt"
        srt_path.write_text("\n".join(srt_entries), encoding="utf-8")
        (self.videos_dir / f"{slug}.srt").unlink(missing_ok=True)

        out_mp4 = self.videos_dir / f"{slug}.mp4"
        ff_proc = subprocess.Popen(
            [
                "ffmpeg", "-y", "-v", "error",
                "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{self.video_w}x{self.video_h}", "-r", str(FPS), "-i", "-",
                "-i", str(full_wav),
                "-c:v", "libx264", "-preset", "superfast", "-tune", "stillimage", "-crf", str(self.crf), "-profile:v", "high", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k", "-af", "aresample=async=1:first_pts=0",
                "-movflags", "+faststart", "-shortest",
                str(out_mp4),
            ],
            stdin=subprocess.PIPE,
        )

        intro_bytes = _build_intro_slate(
            self.video_w, self.video_h, menu_label, chapter_title, summary, self.dev_name, self.dev_location
        ).tobytes()
        for _ in range(intro_frames):
            ff_proc.stdin.write(intro_bytes)

        cur_x, cur_y = float(self.video_w // 2), float(self.video_h // 2)
        cur_scale, cur_fx, cur_fy = 1.0, float(self.video_w // 2), float(self.video_h // 2)
        total_steps = len(beats_spec)
        s = self.ui_scale
        cap_h_ref = int(round(152 * s)) + self.wm_premul.shape[0] + int(round(18 * s))

        for b, exact_dur in zip(beats_spec, beat_durations):
            n_frames = int(round(exact_dur * FPS))
            cues = _build_synced_cues(b.narration, b.word_timings, b.audio_dur)
            cue_patches = [
                (cs, ce, _build_caption_patch(menu_label, b.step_no, total_steps, b.title, ctxt, s))
                for cs, ce, ctxt in cues
            ]

            def _cue_for_time(t_sec: float) -> Tuple[int, Tuple[np.ndarray, np.ndarray]]:
                for ci, (cs, ce, patch) in enumerate(cue_patches):
                    if cs <= t_sec <= ce:
                        return ci, patch
                if cue_patches and t_sec < cue_patches[0][0]:
                    return 0, cue_patches[0][2]
                return max(0, len(cue_patches) - 1), cue_patches[-1][2]

            if b.target_rect:
                tx1, ty1, tx2, ty2 = b.target_rect
                tw = max(40 * s, tx2 - tx1)
                th = max(32 * s, ty2 - ty1)
                goal_x, goal_y = (tx1 + tx2) / 2.0, (ty1 + ty2) / 2.0
                max_fit_scale = max(1.0, min((self.video_w - 120 * s) / tw, (self.video_h - 200 * s) / th))
                goal_scale = max(1.0, min(b.zoom, max_fit_scale)) if b.zoom > 1.01 else 1.0
            else:
                goal_x, goal_y = float(self.video_w // 2), float(self.video_h // 2)
                goal_scale = b.zoom

            goal_fx = goal_x
            if b.target_rect and goal_scale > 1.04:
                crop_h_goal = self.video_h / goal_scale
                safe_top = b.target_rect[1] - 28.0 * s
                goal_fy = min(goal_y + crop_h_goal * 0.05, safe_top + crop_h_goal / 2.0)
            else:
                goal_fy = goal_y

            start_x, start_y = cur_x, cur_y
            start_scale, start_fx, start_fy = cur_scale, cur_fx, cur_fy

            # Petakan indeks frame -> LiveFrame bila ada rekaman live-action
            live_schedule: List[Optional[LiveFrame]] = []
            if b.live_frames:
                for lf in b.live_frames:
                    live_schedule.extend([lf] * lf.hold_frames)

            move_frames = min(n_frames, int(0.8 * FPS))
            hl_start = int(0.12 * FPS)
            hl_full = hl_start + int(0.22 * FPS)
            click_end = min(n_frames, move_frames + int(0.45 * FPS))
            use_spotlight = (
                b.spotlight if b.spotlight is not None
                else bool(b.target_rect and b.highlight and (goal_scale > 1.04 or (b.target_rect[2] - b.target_rect[0]) < self.video_w * 0.78))
            )
            settle_at = max(
                len(live_schedule),
                move_frames,
                click_end if b.click else 0,
                hl_full if (b.target_rect and b.highlight and use_spotlight) else hl_start,
            )
            static_base_bgr = cv2.cvtColor(b.frame_rgb, cv2.COLOR_RGB2BGR)
            live_bgr_cache: dict = {}
            cached_bytes_by_cue: dict = {}

            for f_idx in range(n_frames):
                cue_idx, cap_patch = _cue_for_time(f_idx / float(FPS))
                settled = f_idx >= settle_at
                if settled and cue_idx in cached_bytes_by_cue:
                    ff_proc.stdin.write(cached_bytes_by_cue[cue_idx])
                    continue

                lf = live_schedule[f_idx] if f_idx < len(live_schedule) else None
                if lf is not None:
                    lf_id = id(lf)
                    if lf_id not in live_bgr_cache:
                        live_bgr_cache[lf_id] = cv2.cvtColor(lf.frame_rgb, cv2.COLOR_RGB2BGR)
                    work_bgr = live_bgr_cache[lf_id].copy()
                    active_rect = lf.target_rect or b.target_rect
                    active_keycap = lf.keycap
                    active_click = lf.click
                else:
                    work_bgr = static_base_bgr.copy()
                    active_rect = b.target_rect
                    active_keycap = None
                    active_click = b.click and move_frames <= f_idx <= click_end

                t_move = _ease_in_out(f_idx / max(1, move_frames))
                if lf is not None and lf.target_rect is not None:
                    cx = (lf.target_rect[0] + lf.target_rect[2]) / 2.0
                    cy = (lf.target_rect[1] + lf.target_rect[3]) / 2.0
                else:
                    cx = start_x + (goal_x - start_x) * t_move
                    cy = start_y + (goal_y - start_y) * t_move
                sc = start_scale + (goal_scale - start_scale) * t_move
                fx = start_fx + (goal_fx - start_fx) * t_move
                fy = start_fy + (goal_fy - start_fy) * t_move

                if active_rect and b.highlight and (f_idx >= hl_start or lf is not None):
                    pad = int(5 * s)
                    rx1, ry1 = max(4, active_rect[0] - pad), max(4, active_rect[1] - pad)
                    rx2, ry2 = min(self.video_w - 4, active_rect[2] + pad), min(self.video_h - 4, active_rect[3] + pad)
                    if use_spotlight:
                        fade = 1.0 if lf is not None else min(1.0, (f_idx - hl_start) / max(1, hl_full - hl_start))
                        dimmed = cv2.convertScaleAbs(work_bgr, alpha=1.0 - 0.24 * fade, beta=0)
                        dimmed[ry1:ry2, rx1:rx2] = work_bgr[ry1:ry2, rx1:rx2]
                        work_bgr = dimmed
                    cv2.rectangle(work_bgr, (rx1, ry1), (rx2, ry2), (15, 23, 42), max(2, int(5 * s)), cv2.LINE_AA)
                    cv2.rectangle(work_bgr, (rx1, ry1), (rx2, ry2), (166, 184, 20), max(2, int(3 * s)), cv2.LINE_AA)

                ripple = 0.0
                if active_click:
                    ripple = 0.45 if lf is not None else (f_idx - move_frames) / max(1, (click_end - move_frames))
                _draw_cursor(work_bgr, int(round(cx)), int(round(cy)), ui_scale=s, ripple=ripple)

                dock_top = False
                if sc > 1.01:
                    crop_w = int(round(self.video_w / sc))
                    crop_h = int(round(self.video_h / sc))
                    c_x1 = int(round(max(0, min(self.video_w - crop_w, fx - crop_w / 2.0))))
                    c_y1 = int(round(max(0, min(self.video_h - crop_h, fy - crop_h / 2.0))))
                    roi = work_bgr[c_y1:c_y1 + crop_h, c_x1:c_x1 + crop_w]
                    out_bgr = cv2.resize(roi, (self.video_w, self.video_h), interpolation=cv2.INTER_CUBIC)
                    if active_rect and b.highlight:
                        mapped_y2 = (active_rect[3] - c_y1) * (self.video_h / float(crop_h))
                        dock_top = mapped_y2 > (self.video_h - cap_h_ref - int(28 * s))
                else:
                    out_bgr = work_bgr
                    if active_rect and b.highlight and goal_scale <= 1.01:
                        dock_top = active_rect[3] > (self.video_h - cap_h_ref - int(28 * s)) and (active_rect[3] - active_rect[1]) < self.video_h * 0.65

                self._stamp_overlays(out_bgr, cap_patch, dock_top=dock_top, keycap=active_keycap)
                frame_bytes = out_bgr.tobytes()
                ff_proc.stdin.write(frame_bytes)
                if settled:
                    cached_bytes_by_cue[cue_idx] = frame_bytes

            cur_x, cur_y, cur_scale, cur_fx, cur_fy = goal_x, goal_y, goal_scale, goal_fx, goal_fy

        outro_bytes = _build_outro_slate(
            self.video_w, self.video_h, chapter_title, self.dev_name, self.dev_location, self.dev_contact
        ).tobytes()
        for _ in range(outro_frames):
            ff_proc.stdin.write(outro_bytes)

        ff_proc.stdin.close()
        ret = ff_proc.wait()
        if ret != 0:
            raise RuntimeError(f"FFmpeg encode gagal untuk {slug} (exit={ret})")

        for p in [*audio_parts, concat_txt, full_wav]:
            try:
                p.unlink(missing_ok=True)
            except Exception:
                pass

        total_dur = intro_dur + sum(beat_durations) + outro_dur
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
        print(f"  [OK] {out_mp4} ({self.video_w}x{self.video_h}, {total_dur:.1f}s, {len(beats_spec)} langkah, {srt_idx - 1} cue SRT)")
        return meta

    def write_guides(self):
        """Hasilkan file teks Panduan Lengkap (Markdown) & portal pemutar HTML lokal."""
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
            f"> Tersedia **{total_vid} Video Tutorial** ({self.video_w}x{self.video_h}) oleh **{self.dev_name}** — {self.dev_location} ({self.dev_contact}).",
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
                "---", "",
                f"## [{ch.menu_label}] {ch.title}",
                f"**Video:** `{ch.video_rel}` ({ch.duration_sec:.1f} detik)",
                "", ch.summary, "",
            ])
            for st in ch.steps:
                md_lines.extend([
                    f"### Langkah {st['step_no']}: {st['title']}",
                    f"- **Ringkasan Layar:** {st['caption']}",
                    f"- **Penjelasan Lengkap:** {st['narration']}",
                    f"- **Tangkapan Layar:** ![{st['title']}]({st['still']})",
                    "",
                ])

        (self.out_dir / "PANDUAN_LENGKAP_TOKOKU.md").write_text("\n".join(md_lines), encoding="utf-8")

        seen_menus = []
        for ch in all_chapters:
            if ch.menu_label not in seen_menus:
                seen_menus.append(ch.menu_label)
        nav_pills = [f'<button class="pill active" onclick="filterMenu(\'ALL\', this)">Semua Halaman ({total_vid})</button>']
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
                    <span class="badge">{ch.menu_label}</span>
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
  footer {{ text-align: center; padding: 24px; color: #475569; font-size: 13px; }}
</style>
</head>
<body>
  <header>
    <h1>Pusat Video Tutorial &amp; Panduan TOKOKU POS (Per Halaman)</h1>
    <p>{total_vid} Video Tutorial ({self.video_w}x{self.video_h}) • Simulasi Transaksi Nyata • Subtitle Sinkron Bahasa Indonesia</p>
  </header>
  <nav class="filters">{''.join(nav_pills)}</nav>
  <main>{''.join(cards_html)}</main>
  <footer>Dikembangkan oleh <strong>{self.dev_name}</strong> ({self.dev_location}) • {self.dev_contact}</footer>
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
