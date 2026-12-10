import csv
import importlib.util
import os
import re
import sys
from decimal import Decimal, ROUND_HALF_UP
from datetime import datetime, date
from typing import List, Any

_openpyxl_guard_installed = False


def has_openpyxl() -> bool:
    """Cek ketersediaan openpyxl tanpa mengimpornya (0ms cold-import overhead)."""
    return importlib.util.find_spec("openpyxl") is not None


def _install_openpyxl_save_guard(openpyxl_mod=None) -> None:
    global _openpyxl_guard_installed
    if _openpyxl_guard_installed:
        return
    try:
        mod = openpyxl_mod if openpyxl_mod is not None else sys.modules.get("openpyxl")
        if mod is None:
            return
        _orig_wb_save = mod.Workbook.save

        def _safe_wb_save(self, filename):
            if isinstance(filename, (str, bytes, os.PathLike)):
                pdir = os.path.dirname(filename)
                if pdir and not os.path.exists(pdir):
                    try:
                        os.makedirs(pdir, exist_ok=True)
                    except Exception:
                        pass
            try:
                return _orig_wb_save(self, filename)
            except PermissionError as pe:
                fname = os.path.basename(filename) if isinstance(filename, (str, bytes, os.PathLike)) else "file"
                raise PermissionError(
                    f"Akses ditolak saat menyimpan file '{fname}'. "
                    f"Pastikan file tersebut tidak sedang dibuka di Microsoft Excel atau program lain, "
                    f"dan pastikan folder tujuan dapat ditulisi (seperti Documents atau Desktop)."
                ) from pe

        mod.Workbook.save = _safe_wb_save
        _openpyxl_guard_installed = True
    except Exception:
        pass


def load_openpyxl():
    """Lazy-import openpyxl & styles hanya saat user benar-benar mengekspor/mengimpor Excel."""
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter
    _install_openpyxl_save_guard(openpyxl)
    return openpyxl, Font, PatternFill, Alignment, Border, Side, get_column_letter

def get_safe_export_dir() -> str:
    """
    Mengembalikan direktori aman yang pasti dapat ditulisi (writable) oleh akun non-admin.
    Memprioritaskan folder Dokumen resmi Windows (termasuk jika dialihkan ke OneDrive),
    lalu Desktop, lalu user home directory.
    """
    if sys.platform == "win32":
        try:
            import ctypes.wintypes
            buf = ctypes.create_unicode_buffer(ctypes.wintypes.MAX_PATH)
            # CSIDL_PERSONAL = 5 (My Documents)
            ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf)
            if buf.value and os.path.exists(buf.value) and os.access(buf.value, os.W_OK):
                return buf.value
        except Exception:
            pass

    candidates = [
        os.path.join(os.path.expanduser("~"), "Documents"),
        os.path.join(os.path.expanduser("~"), "Desktop"),
        os.path.expanduser("~")
    ]
    for d in candidates:
        if d and os.path.exists(d) and os.access(d, os.W_OK):
            return d
    return os.path.expanduser("~")

def is_safe_export_dir(path: str) -> bool:
    """Memeriksa apakah folder aman untuk ditulisi dan bukan folder sistem/Program Files."""
    if not path or not isinstance(path, str):
        return False
    # Folder Program Files diproteksi Administrator / UAC
    prog_files = [os.environ.get("ProgramFiles", ""), os.environ.get("ProgramFiles(x86)", "")]
    abs_path = os.path.abspath(path).lower()
    for pf in prog_files:
        if pf and abs_path.startswith(os.path.abspath(pf).lower()):
            return False
    return os.path.exists(path) and os.access(path, os.W_OK)

def format_export_error(err: Exception, filepath: str = "") -> str:
    """
    Mengubah pesan exception teknis (khususnya PermissionError / file lock) menjadi
    instruksi bahasa Indonesia yang ramah dan solutif bagi pengguna.
    """
    err_str = str(err)
    if isinstance(err, PermissionError) or "permission denied" in err_str.lower() or "[errno 13]" in err_str.lower():
        fname = os.path.basename(filepath) if filepath else "file tersebut"
        return (
            f"Akses ditolak saat menyimpan {fname}.\n\n"
            f"Penyebab umum:\n"
            f"1. File sedang dibuka di Microsoft Excel atau program lain. Silakan tutup file terlebih dahulu.\n"
            f"2. Folder tujuan membutuhkan izin Administrator. Silakan simpan di folder Dokumen atau Desktop Anda."
        )
    return err_str

def ask_save_as_filename(**kwargs) -> str:
    """Wrapper filedialog.asksaveasfilename yang memastikan default initialdir ke folder Dokumen."""
    from tkinter import filedialog
    init_dir = kwargs.get("initialdir")
    if not init_dir or not is_safe_export_dir(init_dir):
        kwargs["initialdir"] = get_safe_export_dir()
    return filedialog.asksaveasfilename(**kwargs)

def safe_save_workbook(wb: Any, filepath: str) -> str:
    """
    Menyimpan openpyxl workbook ke filepath.
    Menjamin parent directory ada dan mengubah PermissionError menjadi pesan yang jelas.
    """
    parent_dir = os.path.dirname(filepath)
    if parent_dir and not os.path.exists(parent_dir):
        try:
            os.makedirs(parent_dir, exist_ok=True)
        except Exception:
            pass
    try:
        wb.save(filepath)
        return filepath
    except PermissionError as pe:
        fname = os.path.basename(filepath)
        raise PermissionError(
            f"Akses ditolak saat menyimpan file '{fname}'. "
            f"Pastikan file tersebut tidak sedang dibuka di Microsoft Excel atau program lain, "
            f"dan pastikan folder tujuan dapat ditulisi (seperti Documents atau Desktop)."
        ) from pe

_guards_installed = False

def install_safe_file_export_guards() -> None:
    """
    Memasang proteksi global pada Tkinter filedialog dan openpyxl:
    1. filedialog.asksaveasfilename: otomatis default ke folder Dokumen (mencegah error UAC Program Files).
    2. openpyxl.Workbook.save: auto-create parent folder & pesan ramah saat file terkunci oleh Excel.
    """
    global _guards_installed
    # Guard openpyxl.Workbook.save dipasang segera jika openpyxl sudah dimuat di memori;
    # jika belum, tidak dipaksa import saat startup (hemat ~570ms) dan otomatis dipasang oleh load_openpyxl().
    if "openpyxl" in sys.modules:
        _install_openpyxl_save_guard(sys.modules["openpyxl"])
    if _guards_installed:
        return
    _guards_installed = True

    # 1. Guard filedialog.asksaveasfilename
    try:
        import tkinter.filedialog as fd
        from tkinter import filedialog

        _orig_save_as = fd.asksaveasfilename

        def _safe_asksaveasfilename(**options):
            init_dir = options.get("initialdir")
            if not init_dir or not is_safe_export_dir(init_dir):
                options["initialdir"] = get_safe_export_dir()
            return _orig_save_as(**options)

        fd.asksaveasfilename = _safe_asksaveasfilename
        filedialog.asksaveasfilename = _safe_asksaveasfilename
    except Exception:
        pass

# Auto-install saat modul diimport
install_safe_file_export_guards()


def format_decimal_for_export(val: Any) -> str:
    """
    Format angka moneter untuk CSV Excel deterministik.
    Contoh:
      Decimal("3500") -> "3500.00"
      Decimal("3500.5") -> "3500.50"
      Decimal("0") -> "0.00"
      Decimal("-3500") -> "-3500.00"
    """
    if val is None:
        return "0.00"
    try:
        d = Decimal(str(val)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        return f"{d:.2f}"
    except Exception:
        return "0.00"

def format_wib_datetime(dt_val: Any) -> str:
    """Format tanggal & jam ke zona waktu Asia/Jakarta (WIB)"""
    if dt_val is None:
        return "-"
    if isinstance(dt_val, str):
        return dt_val.replace("T", " ").split(".")[0]
    if isinstance(dt_val, (datetime, date)):
        return dt_val.strftime("%Y-%m-%d %H:%M:%S") if isinstance(dt_val, datetime) else dt_val.strftime("%Y-%m-%d")
    return str(dt_val)

def sanitize_csv_cell(cell: Any) -> str:
    """
    Sanitasi sel teks dari potensi CSV / Formula Injection (CWE-1236).
    Mencegah eksekusi formula di Excel jika sel teks diawali '=', '+', '-', '@', '\\t', atau '\\r'.
    Jika nilai adalah angka numerik sah, nilai tidak di-escape.
    """
    if cell is None:
        return ""
    if isinstance(cell, Decimal):
        return format_decimal_for_export(cell)
    if isinstance(cell, (datetime, date)):
        return format_wib_datetime(cell)
    if isinstance(cell, (int, float)):
        return str(cell)

    s = str(cell)
    stripped = s.lstrip()
    if s and (s[0] in ("=", "+", "-", "@", "\t", "\r", "\n") or (stripped and stripped[0] in ("=", "+", "-", "@"))):
        # Jika string diawali tanda + atau - namun sebenarnya angka valid (misal "-1500" atau "+25.5")
        if s[0] in ("+", "-") and not s[0].isspace():
            try:
                float(s)
                return s
            except ValueError:
                pass
        return f"'{s}"
    return s


def sanitize_excel_row(row: List[Any]) -> List[Any]:
    """Sanitasi sel teks dalam baris Excel dari Formula Injection (CWE-1236) sambil menjaga tipe numerik."""
    out = []
    for v in row:
        if isinstance(v, str):
            out.append(sanitize_csv_cell(v))
        elif isinstance(v, (int, float, Decimal, bool, type(None), datetime, date)):
            out.append(v)
        else:
            out.append(sanitize_csv_cell(str(v)))
    return out


def export_records_to_csv(filepath: str, headers: List[str], rows: List[List[Any]], delimiter: str = ";") -> str:
    """
    Mengekspor data tabel laporan ke file CSV dengan UTF-8-BOM (utf-8-sig).
    Kompatibel langsung dengan Microsoft Excel tanpa kerusakan karakter / desimal
    dan aman dari kerentanan CSV / Formula Injection (CWE-1236).
    """
    parent_dir = os.path.dirname(filepath)
    if parent_dir and not os.path.exists(parent_dir):
        try:
            os.makedirs(parent_dir, exist_ok=True)
        except Exception:
            pass

    try:
        with open(filepath, mode="w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f, delimiter=delimiter, quoting=csv.QUOTE_MINIMAL)
            writer.writerow([sanitize_csv_cell(h) for h in headers])
            for row in rows:
                clean_row = [sanitize_csv_cell(c) for c in row]
                writer.writerow(clean_row)
    except PermissionError as pe:
        fname = os.path.basename(filepath)
        raise PermissionError(
            f"Akses ditolak saat menyimpan file '{fname}'. "
            f"Pastikan file tersebut tidak sedang dibuka di program lain, "
            f"dan pastikan folder tujuan dapat ditulisi (seperti Documents atau Desktop)."
        ) from pe

    return filepath


def export_treeview_to_csv(
    tree: Any = None,
    filepath: str = "",
    headers: Any = None,
    rows: Any = None
) -> str:
    """
    Ekspor data Treeview (atau headers & rows kustom) ke CSV ber-BOM UTF-8 (utf-8-sig)
    dan sanitasi formula injection (CWE-1236).
    """
    if headers is None and tree is not None:
        cols = tree["columns"]
        headers = [tree.heading(c)["text"] for c in cols]
    if rows is None and tree is not None:
        rows = [tree.item(item_id)["values"] for item_id in tree.get_children()]
    return export_records_to_csv(filepath, headers or [], rows or [])


def export_treeview_to_excel(
    tree: Any = None,
    filepath: str = "",
    title: str = "Laporan",
    headers: Any = None,
    header_color: str = "0F766E",
    rows: Any = None
) -> str:
    """
    Ekspor data Treeview (atau rows kustom) ke file Excel (.xlsx) dengan styling resmi TOKOKU:
    - Header warna tegas, font bold putih, zebra striping #F8FAFC.
    - Kolom otomatis disesuaikan lebarnya (auto-width).
    - Ditulis dengan proteksi aman folder Dokumen & penanganan izin.
    """
    openpyxl, Font, PatternFill, Alignment, Border, Side, get_column_letter = load_openpyxl()

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = re.sub(r"[:\\/?*\[\]]", "-", str(title or "Laporan"))[:31].strip() or "Laporan"

    if headers is None and tree is not None:
        cols = tree["columns"]
        headers = [tree.heading(c)["text"] for c in cols]
    headers = headers or []

    # Title row
    ws.append([sanitize_csv_cell(title)])
    ws.cell(row=1, column=1).font = Font(name="Segoe UI", size=13, bold=True, color="0F766E")
    ws.append([])

    start_row = 3
    ws.append(sanitize_excel_row(headers))
    header_fill = PatternFill(start_color=header_color, end_color=header_color, fill_type="solid")
    header_font = Font(name="Segoe UI", size=10, bold=True, color="FFFFFF")
    thin_border = Border(
        left=Side(style='thin', color='CBD5E1'),
        right=Side(style='thin', color='CBD5E1'),
        top=Side(style='thin', color='CBD5E1'),
        bottom=Side(style='thin', color='CBD5E1')
    )

    for col_idx in range(1, len(headers) + 1):
        c = ws.cell(row=start_row, column=col_idx)
        c.fill = header_fill
        c.font = header_font
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = thin_border

    if rows is None and tree is not None:
        rows = [tree.item(item_id)["values"] for item_id in tree.get_children()]
    rows = rows or []

    alt_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
    regular_font = Font(name="Segoe UI", size=9)

    for r_idx, row_vals in enumerate(rows, start=start_row + 1):
        safe_row = [sanitize_csv_cell(v) if isinstance(v, str) else v for v in row_vals]
        ws.append(safe_row)
        is_alt = (r_idx % 2 == 0)
        for c_idx in range(1, len(row_vals) + 1):
            cell = ws.cell(row=r_idx, column=c_idx)
            cell.font = regular_font
            cell.border = thin_border
            if is_alt:
                cell.fill = alt_fill

    for col in ws.columns:
        col_letter = get_column_letter(col[0].column)
        max_len = 0
        for cell in col:
            val_str = str(cell.value or "")
            if len(val_str) > max_len:
                max_len = len(val_str)
        ws.column_dimensions[col_letter].width = min(45, max(10, max_len + 3))

    safe_save_workbook(wb, filepath)
    return filepath
