"""
Helper Terpusat Data Table (ttk.Treeview) TOKOKU POS
====================================================
Menyediakan utilitas terstandarisasi dan ringan untuk seluruh tabel aplikasi:
1. Zebra Striping global ('oddrow' / 'evenrow') menggunakan design tokens styles.py,
   termasuk auto-tagging saat insert dan auto-retagging saat delete di tengah tabel.
2. Auto-Fit Lebar Kolom Fleksibel Global:
   - Mengukur lebar header dan konten baris aktif secara cepat (dengan cache ukuran teks).
   - Menetapkan minwidth = fit_width sehingga kolom tidak pernah terpotong pada layar sempit
     (horizontal scrollbar aktif mulus bila tabel lebar).
   - Menetapkan stretch=True hanya pada kolom teks fleksibel agar tabel memenuhi 100% lebar
     kontainer di layar lebar tanpa membuat kolom utilitas ('No', 'Qty', 'Status') ikut melar.
   - Menghormati kolom tersembunyi (width=0) dan kolom stretch eksplisit milik view.
3. Builder `create_scrolled_treeview` dengan urutan pack scrollbar yang aman anti-terpotong.
"""

import time
import tkinter as tk
from tkinter import ttk
import tkinter.font as tkfont
from typing import Any, Dict, Iterable, Optional, Sequence, Tuple

from desktop.logger import get_logger
from desktop.styles import (
    BG_ROW_EVEN,
    BG_ROW_ODD,
    FONT_NAME,
    FONT_SIZE_BODY,
    font_px,
    get_zebra_tag,
    scale_dpi,
)

logger = get_logger("tokoku.gui.table_helper")

# Token identifikasi peran kolom untuk klasifikasi otomatis fleksibel vs tetap
_TINY_COLS = frozenset({"no", "#", "check", "chk", "sel", "select"})
_FIXED_COLS = frozenset({
    "no", "#", "check", "chk", "id", "qty", "unit", "satuan", "status", "ppn",
    "tier", "role", "kode", "code", "sku", "barcode", "date", "tgl", "tanggal",
    "waktu", "time", "datetime", "created_at", "updated_at", "start_time",
    "end_time", "shift", "shifts", "trxs", "days", "period", "periode", "margin",
    "stock", "stok", "min_stock", "max_stock", "total_stock", "stock_warehouse",
    "stock_display", "buy_price", "sell_price", "price", "harga", "diskon",
    "discount", "subtotal", "total", "grand_total", "debit", "credit", "kredit",
    "balance", "saldo", "tax", "tax_base", "tax_amount", "dpp", "nominal",
    "amount", "asset_value", "book_value", "acquisition_cost", "useful_life",
    "accumulated_depreciation", "salvage_value", "is_cash", "is_system",
    "is_active", "normal", "normal_balance", "void_qty", "void_amt", "void_pct",
    "risk", "diff_qty", "diff_rp", "diff_amount", "discrepancy", "grace_period",
})
_FLEX_SUBSTRINGS = (
    "name", "nama", "desc", "ket", "keterangan", "notes", "catatan",
    "customer", "pelanggan", "supplier", "pemasok", "category", "kategori",
    "rack", "rak", "address", "alamat", "store", "toko", "cabang", "product",
    "produk", "barang", "title", "judul", "group", "golongan", "brand", "merk",
    "model", "tipe", "type", "jenis", "user", "kasir", "petugas", "ref", "doc",
    "detail", "reason", "alasan", "subject",
)

# Cache font & lebar teks terikat pada root Tk (aman untuk multi-root test & < 5 ms)
_MAX_PX_CACHE = 4096


def _get_root_cache(tree: ttk.Treeview) -> Tuple[Dict[str, tkfont.Font], Dict[Tuple[int, str], int]]:
    """Mengambil / membuat cache font & pixel-width pada Tk root agar aman lintas session/test."""
    try:
        tk_root = tree._root()
    except Exception:
        tk_root = tree
    fonts = getattr(tk_root, "_tokoku_tree_fonts", None)
    if fonts is None:
        fonts = {}
        setattr(tk_root, "_tokoku_tree_fonts", fonts)
    px_cache = getattr(tk_root, "_tokoku_tree_px_cache", None)
    if px_cache is None:
        px_cache = {}
        setattr(tk_root, "_tokoku_tree_px_cache", px_cache)
    return fonts, px_cache


def _get_tree_fonts(tree: ttk.Treeview) -> Tuple[tkfont.Font, tkfont.Font]:
    """Mengambil objek Font untuk body & heading ttk.Treeview (ter-cache per Tk root)."""
    font_cache, _ = _get_root_cache(tree)
    style_name = str(tree.cget("style") or "") or "Treeview"
    hd_key = f"{style_name}::hd"
    if style_name not in font_cache or hd_key not in font_cache:
        try:
            style = ttk.Style(tree)
            body_spec = style.lookup(style_name, "font") or font_px(FONT_SIZE_BODY)
            hd_spec = style.lookup(f"{style_name}.Heading", "font") or font_px(FONT_SIZE_BODY, "bold")
        except Exception:
            body_spec = font_px(FONT_SIZE_BODY)
            hd_spec = font_px(FONT_SIZE_BODY, "bold")
        try:
            font_cache[style_name] = tkfont.Font(root=tree, font=body_spec)
        except Exception:
            font_cache[style_name] = tkfont.Font(root=tree, font=font_px(FONT_SIZE_BODY))
        try:
            font_cache[hd_key] = tkfont.Font(root=tree, font=hd_spec)
        except Exception:
            font_cache[hd_key] = tkfont.Font(root=tree, font=font_px(FONT_SIZE_BODY, "bold"))
    return font_cache[style_name], font_cache[hd_key]


def _measure_px(px_cache: Dict[Tuple[int, str], int], font_obj: tkfont.Font, text: str) -> int:
    """Mengukur lebar piksel teks secara cepat dengan bounded cache per Tk root."""
    if not text:
        return 0
    s = str(text)
    if "\n" in s:
        s = max(s.splitlines(), key=len, default="")
    key = (id(font_obj), s)
    cached = px_cache.get(key)
    if cached is not None:
        return cached
    try:
        px = int(font_obj.measure(s))
    except Exception:
        px = len(s) * scale_dpi(7)
    if len(px_cache) >= _MAX_PX_CACHE:
        px_cache.clear()
    px_cache[key] = px
    return px


def apply_zebra_striping(tree: ttk.Treeview) -> None:
    """Mengonfigurasi tag 'oddrow' dan 'evenrow' memakai token warna resmi styles.py."""
    if not tree or not hasattr(tree, "tag_configure"):
        return
    try:
        tree.tag_configure("oddrow", background=BG_ROW_ODD)
        tree.tag_configure("evenrow", background=BG_ROW_EVEN)
    except tk.TclError:
        pass


def reapply_zebra_striping(tree: ttk.Treeview, parent: str = "") -> None:
    """Memperbarui ulang tag zebra striping berurutan tanpa menghapus tag status khusus."""
    if not tree or not hasattr(tree, "winfo_exists"):
        return
    try:
        if not tree.winfo_exists():
            return
        children = tree.get_children(parent)
    except tk.TclError:
        return

    if not children:
        return

    orig_item = getattr(tree, "_tokoku_orig_item", tree.item)
    tree._tokoku_next_idx = len(children)
    tree._tokoku_internal_retagging = True
    try:
        for idx, iid in enumerate(children):
            cur_tags = orig_item(iid, "tags") or ()
            if isinstance(cur_tags, str):
                cur_tags = (cur_tags,) if cur_tags else ()
            clean_tags = [t for t in cur_tags if t not in ("oddrow", "evenrow")]
            new_tags = (get_zebra_tag(idx), *clean_tags)
            if tuple(cur_tags) != new_tags:
                orig_item(iid, tags=new_tags)
    except tk.TclError:
        pass
    finally:
        tree._tokoku_internal_retagging = False


def _snapshot_initial_columns(tree: ttk.Treeview, cols: Tuple[str, ...]) -> Dict[str, Dict[str, Any]]:
    """Menyimpan konfigurasi kolom awal agar auto-fit menghormati kolom hidden/explicit stretch."""
    last_cols = getattr(tree, "_tokoku_last_cols", None)
    init_map: Optional[Dict[str, Dict[str, Any]]] = getattr(tree, "_tokoku_init_cols", None)
    if init_map is None or last_cols != cols:
        init_map = {}
        for col_id in cols:
            try:
                cfg = tree.column(col_id)
                w = int(cfg.get("width", 100) or 0)
                mw = int(cfg.get("minwidth", 20) or 0)
                st_raw = cfg.get("stretch", 1)
                st = st_raw in (True, 1, "1", "true", "True")
                anc = str(cfg.get("anchor", "w") or "w")
            except Exception:
                w, mw, st, anc = 100, 20, True, "w"
            init_map[col_id] = {"width": w, "minwidth": mw, "stretch": st, "anchor": anc}
        tree._tokoku_init_cols = init_map
        tree._tokoku_last_cols = cols
    return init_map


def _resolve_flex_columns(
    cols: Tuple[str, ...],
    init_map: Dict[str, Dict[str, Any]],
    flex_cols: Optional[Iterable[str]] = None,
    fixed_cols: Optional[Iterable[str]] = None,
) -> Dict[str, bool]:
    """Menentukan kolom mana yang fleksibel (stretch=True) dan mana yang tetap (stretch=False)."""
    visible_cols = [
        c for c in cols
        if not (init_map[c]["width"] == 0 and (not init_map[c]["stretch"] or c.lower() == "id"))
    ]
    if not visible_cols:
        return {c: False for c in cols}

    if flex_cols is not None or fixed_cols is not None:
        flex_set = set(flex_cols) if flex_cols is not None else set()
        fixed_set = set(fixed_cols) if fixed_cols is not None else set()
        result = {}
        for c in cols:
            if c not in visible_cols:
                result[c] = False
            elif c in fixed_set:
                result[c] = False
            elif c in flex_set:
                result[c] = True
            else:
                result[c] = (flex_cols is None) and (c not in _FIXED_COLS)
        if not any(result.get(c) for c in visible_cols):
            result[visible_cols[0]] = True
        return result

    # Hormati bila view sudah mengatur campuran stretch=False dan stretch=True secara eksplisit
    stretch_vals = [init_map[c]["stretch"] for c in visible_cols]
    if any(stretch_vals) and not all(stretch_vals):
        return {c: (c in visible_cols and init_map[c]["stretch"]) for c in cols}

    result = {}
    for c in cols:
        if c not in visible_cols:
            result[c] = False
            continue
        cl = c.lower()
        if cl in _TINY_COLS or cl in _FIXED_COLS:
            result[c] = False
        elif any(tok in cl for tok in _FLEX_SUBSTRINGS):
            result[c] = True
        elif init_map[c]["anchor"] in ("center", "e"):
            result[c] = False
        else:
            result[c] = init_map[c]["width"] >= scale_dpi(120)

    # Jaminan fallback: minimal 1 kolom terlihat harus fleksibel agar mengisi layar lebar
    if not any(result.get(c) for c in visible_cols):
        left_cols = [c for c in visible_cols if init_map[c]["anchor"] == "w" and c.lower() not in _TINY_COLS]
        pick_pool = left_cols or [c for c in visible_cols if c.lower() not in _TINY_COLS] or visible_cols
        best = max(pick_pool, key=lambda c: init_map[c]["width"])
        result[best] = True

    return result


def autofit_treeview_columns(
    tree: ttk.Treeview,
    *,
    flex_cols: Optional[Iterable[str]] = None,
    fixed_cols: Optional[Iterable[str]] = None,
    min_col_width: int = 44,
    max_col_width: int = 440,
    cell_pad: int = 20,
    header_pad: int = 24,
    max_sample_rows: int = 80,
) -> None:
    """
    Menyesuaikan lebar setiap kolom ttk.Treeview secara otomatis & fleksibel:
    - Mengukur lebar teks header dan nilai sel (maks `max_sample_rows` baris).
    - Mengatur `width` dan `minwidth` ke ukuran ideal terbaca agar tidak terpotong.
    - Mengaktifkan `stretch=True` secara selektif hanya pada kolom fleksibel.
    """
    if not tree or not hasattr(tree, "winfo_exists"):
        return
    try:
        if not tree.winfo_exists():
            return
        cols = tuple(tree["columns"] or ())
    except tk.TclError:
        return
    if not cols:
        return

    opts = getattr(tree, "_tokoku_table_opts", {}) or {}
    eff_flex = flex_cols if flex_cols is not None else opts.get("flex_cols")
    eff_fixed = fixed_cols if fixed_cols is not None else opts.get("fixed_cols")
    min_px_default = scale_dpi(opts.get("min_col_width", min_col_width))
    max_px = scale_dpi(opts.get("max_col_width", max_col_width))
    c_pad_px = scale_dpi(opts.get("cell_pad", cell_pad))
    h_pad_px = scale_dpi(opts.get("header_pad", header_pad))
    sample_cap = int(opts.get("max_sample_rows", max_sample_rows))

    t_start = time.perf_counter()
    init_map = _snapshot_initial_columns(tree, cols)
    flex_map = _resolve_flex_columns(cols, init_map, eff_flex, eff_fixed)
    body_font, hd_font = _get_tree_fonts(tree)
    _, px_cache = _get_root_cache(tree)

    try:
        children = tree.get_children("")
    except tk.TclError:
        return
    sampled = children[:sample_cap] if sample_cap > 0 else children
    has_rows = len(sampled) > 0

    col_max_text_px = [0] * len(cols)
    if has_rows:
        orig_item = getattr(tree, "_tokoku_orig_item", tree.item)
        num_cols = len(cols)
        seen_per_col = [set() for _ in range(num_cols)]
        for iid in sampled:
            try:
                vals = orig_item(iid, "values")
            except tk.TclError:
                continue
            if not vals:
                continue
            for ci in range(min(num_cols, len(vals))):
                v = vals[ci]
                if v is None:
                    continue
                s = str(v).strip()
                if not s or s in seen_per_col[ci]:
                    continue
                seen_per_col[ci].add(s)
                w = _measure_px(px_cache, body_font, s)
                if w > col_max_text_px[ci]:
                    col_max_text_px[ci] = w

    for ci, col_id in enumerate(cols):
        init_info = init_map[col_id]
        # Hormati kolom hidden (width=0)
        if init_info["width"] == 0 and (not init_info["stretch"] or col_id.lower() == "id"):
            try:
                cur = tree.column(col_id)
                if int(cur.get("width", 0)) != 0 or cur.get("stretch") not in (False, 0, "0"):
                    tree.column(col_id, width=0, minwidth=0, stretch=False)
            except tk.TclError:
                pass
            continue

        try:
            hdr_text = str(tree.heading(col_id, "text") or "")
        except tk.TclError:
            hdr_text = ""

        hdr_w = (_measure_px(px_cache, hd_font, hdr_text) + h_pad_px) if hdr_text else scale_dpi(32)
        is_tiny = col_id.lower() in _TINY_COLS
        col_min_px = scale_dpi(32) if is_tiny else min_px_default
        col_max_px = scale_dpi(76) if is_tiny else max_px

        if has_rows:
            content_w = (col_max_text_px[ci] + c_pad_px) if col_max_text_px[ci] > 0 else 0
            fit_w = min(col_max_px, max(col_min_px, hdr_w, content_w))
        else:
            # Tabel kosong / sebelum terisi: pertahankan minimal lebar awal & lebar header
            init_w = max(init_info["width"], init_info["minwidth"])
            fit_w = min(col_max_px, max(col_min_px, hdr_w, init_w))

        is_flex = flex_map.get(col_id, False)
        try:
            cur = tree.column(col_id)
            cur_w = int(cur.get("width", 0) or 0)
            cur_min = int(cur.get("minwidth", 0) or 0)
            cur_st = cur.get("stretch") in (True, 1, "1", "true", "True")
            if cur_w != fit_w or cur_min != fit_w or cur_st != is_flex:
                tree.column(col_id, width=fit_w, minwidth=fit_w, stretch=is_flex)
        except tk.TclError:
            pass

    tree._tokoku_fitted_cols = cols
    if has_rows:
        tree._tokoku_fitted_with_rows = True
    elapsed_ms = (time.perf_counter() - t_start) * 1000.0
    if elapsed_ms >= 40.0:
        logger.warning(f"[PERF] autofit_treeview_columns cols={len(cols)} rows={len(sampled)}: {elapsed_ms:.1f}ms")


def _schedule_refresh(tree: ttk.Treeview, *, retag: bool = False, autofit: bool = False, delay_ms: int = 0) -> None:
    """Menjadwalkan pembaruan zebra striping dan auto-fit secara ter-debounce (1x per batch via after_idle)."""
    if retag:
        tree._tokoku_need_retag = True
    if autofit:
        tree._tokoku_need_autofit = True

    existing_job = getattr(tree, "_tokoku_refresh_job", None)
    if existing_job:
        return

    def _run():
        tree._tokoku_refresh_job = None
        try:
            if not tree.winfo_exists():
                return
        except tk.TclError:
            return

        need_retag = getattr(tree, "_tokoku_need_retag", False)
        need_fit = getattr(tree, "_tokoku_need_autofit", False)
        tree._tokoku_need_retag = False
        tree._tokoku_need_autofit = False

        opts = getattr(tree, "_tokoku_table_opts", {}) or {}
        if need_retag and opts.get("zebra", True):
            reapply_zebra_striping(tree)
        if need_fit and opts.get("autofit", True):
            autofit_treeview_columns(tree)

    try:
        tree._tokoku_refresh_job = tree.after_idle(_run) if delay_ms <= 0 else tree.after(delay_ms, _run)
    except tk.TclError:
        pass


def setup_data_table(
    tree: ttk.Treeview,
    columns_spec: Optional[Sequence[Tuple[Any, ...]]] = None,
    *,
    flex_cols: Optional[Iterable[str]] = None,
    fixed_cols: Optional[Iterable[str]] = None,
    zebra: bool = True,
    autofit: bool = True,
    min_col_width: int = 44,
    max_col_width: int = 440,
    cell_pad: int = 20,
    header_pad: int = 24,
    max_sample_rows: int = 80,
) -> ttk.Treeview:
    """
    Mengonfigurasi ttk.Treeview secara seragam dengan Zebra Striping + Auto-Fit Fleksibel Global.

    Opsional: `columns_spec` dapat berupa iterable tuple:
    `(col_id, heading_text, base_width, anchor)` atau `(col_id, heading_text, base_width, anchor, stretch)`.
    """
    if not tree:
        return tree

    if columns_spec:
        col_ids = tuple(spec[0] for spec in columns_spec)
        try:
            tree.configure(columns=col_ids)
        except tk.TclError:
            pass
        for spec in columns_spec:
            col_id, heading_txt = spec[0], spec[1]
            width = int(spec[2]) if len(spec) > 2 else 100
            anchor = spec[3] if len(spec) > 3 else "w"
            scaled_w = 0 if width == 0 else scale_dpi(width)
            col_kw: Dict[str, Any] = {"width": scaled_w, "anchor": anchor}
            if len(spec) > 4:
                col_kw["stretch"] = bool(spec[4])
            elif scaled_w == 0:
                col_kw["stretch"] = False
            try:
                tree.heading(col_id, text=heading_txt, anchor=anchor)
                tree.column(col_id, **col_kw)
            except tk.TclError:
                pass

    tree._tokoku_table_opts = {
        "flex_cols": flex_cols,
        "fixed_cols": fixed_cols,
        "zebra": zebra,
        "autofit": autofit,
        "min_col_width": min_col_width,
        "max_col_width": max_col_width,
        "cell_pad": cell_pad,
        "header_pad": header_pad,
        "max_sample_rows": max_sample_rows,
    }

    if zebra:
        apply_zebra_striping(tree)

    if not getattr(tree, "_tokoku_table_hooked", False):
        tree._tokoku_table_hooked = True
        orig_insert = tree.insert
        orig_delete = tree.delete
        orig_item = tree.item
        tree._tokoku_orig_item = orig_item

        def _wrapped_insert(parent, index, iid=None, **kw):
            opts = getattr(tree, "_tokoku_table_opts", {}) or {}
            use_zebra = opts.get("zebra", True)
            need_retag_after = False
            if use_zebra:
                existing_tags = kw.get("tags") or ()
                if isinstance(existing_tags, str):
                    existing_tags = (existing_tags,) if existing_tags else ()
                else:
                    existing_tags = tuple(existing_tags)

                if not any(t in ("oddrow", "evenrow") for t in existing_tags):
                    try:
                        if index == "end" and parent == "":
                            row_idx = getattr(tree, "_tokoku_next_idx", None)
                            if row_idx is None:
                                row_idx = len(tree.get_children(parent))
                            tree._tokoku_next_idx = row_idx + 1
                        elif isinstance(index, int):
                            row_idx = index
                            need_retag_after = True
                        else:
                            row_idx = len(tree.get_children(parent))
                            need_retag_after = True
                    except tk.TclError:
                        row_idx = 0
                    # Letakkan tag zebra lebih awal agar tag status setelahnya tetap bisa menimpa bila perlu
                    kw["tags"] = (get_zebra_tag(row_idx), *existing_tags)

            res = orig_insert(parent, index, iid=iid, **kw)
            need_fit = False
            if opts.get("autofit", True):
                try:
                    cur_cols = tuple(tree["columns"] or ())
                except tk.TclError:
                    cur_cols = ()
                need_fit = (
                    cur_cols != getattr(tree, "_tokoku_fitted_cols", None)
                    or not getattr(tree, "_tokoku_fitted_with_rows", False)
                )
            _schedule_refresh(
                tree,
                retag=need_retag_after,
                autofit=need_fit,
            )
            return res

        def _wrapped_delete(*items):
            if not items:
                return None
            res = orig_delete(*items)
            tree._tokoku_next_idx = None
            opts = getattr(tree, "_tokoku_table_opts", {}) or {}
            # Jadwalkan retag via after_idle tanpa memanggil get_children("") di setiap delete (hindari O(N^2))
            _schedule_refresh(
                tree,
                retag=opts.get("zebra", True),
                autofit=False,
            )
            return res

        def _wrapped_item(item_id, option=None, **kw):
            res = orig_item(item_id, option=option, **kw) if option is not None else orig_item(item_id, **kw)
            if kw and "values" in kw and not getattr(tree, "_tokoku_internal_retagging", False):
                opts = getattr(tree, "_tokoku_table_opts", {}) or {}
                if opts.get("autofit", True):
                    _schedule_refresh(tree, retag=False, autofit=True)
            return res

        tree.insert = _wrapped_insert
        tree.delete = _wrapped_delete
        tree.item = _wrapped_item

        def _on_first_map(_event=None):
            if not getattr(tree, "_tokoku_mapped_fit", False):
                tree._tokoku_mapped_fit = True
                _schedule_refresh(tree, retag=False, autofit=True, delay_ms=0)

        try:
            tree.bind("<Map>", _on_first_map, add="+")
        except tk.TclError:
            pass

    if autofit:
        try:
            tree.after_idle(lambda: autofit_treeview_columns(tree))
        except tk.TclError:
            pass

    return tree


def create_scrolled_treeview(
    parent,
    columns_spec: Sequence[Tuple[Any, ...]],
    *,
    selectmode: str = "browse",
    height: Optional[int] = None,
    xscroll: bool = True,
    yscroll: bool = True,
    flex_cols: Optional[Iterable[str]] = None,
    fixed_cols: Optional[Iterable[str]] = None,
    zebra: bool = True,
    autofit: bool = True,
    **tree_kwargs,
) -> ttk.Treeview:
    """
    Builder terstandarisasi untuk membuat ttk.Treeview lengkap dengan scrollbar vertikal/horizontal
    (urutan pack dijamin benar agar horizontal scrollbar selalu membentang penuh di bawah tabel),
    Zebra Striping, dan Auto-Fit Lebar Kolom Fleksibel Global.
    """
    col_ids = tuple(spec[0] for spec in columns_spec)
    kw: Dict[str, Any] = {
        "columns": col_ids,
        "show": "headings",
        "selectmode": selectmode,
    }
    if height is not None:
        kw["height"] = height
    kw.update(tree_kwargs)

    tree = ttk.Treeview(parent, **kw)
    setup_data_table(
        tree,
        columns_spec=columns_spec,
        flex_cols=flex_cols,
        fixed_cols=fixed_cols,
        zebra=zebra,
        autofit=autofit,
    )

    # Scrollbar WAJIB di-pack sebelum Treeview agar xscroll membentang utuh di sisi bawah
    if yscroll:
        scroll_y = ttk.Scrollbar(parent, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scroll_y.set)
        scroll_y.pack(side="right", fill="y")
    if xscroll:
        scroll_x = ttk.Scrollbar(parent, orient="horizontal", command=tree.xview)
        tree.configure(xscrollcommand=scroll_x.set)
        scroll_x.pack(side="bottom", fill="x")

    tree.pack(side="left", fill="both", expand=True)
    return tree


def get_tree_state_overlay(tree):
    overlay = getattr(tree, '_page_state_overlay', None)
    if overlay is not None:
        try:
            if overlay.winfo_exists():
                return overlay
        except Exception:
            pass
    from desktop.widgets.loading_overlay import PageStateOverlay
    overlay = PageStateOverlay(tree.master)
    tree._page_state_overlay = overlay
    return overlay

def sync_tree_empty_state(tree, title='Belum ada data', subtitle='Data belum tersedia atau tidak cocok dengan filter.', action_text=None, on_action=None, bordered=False):
    try:
        if not tree or not tree.winfo_exists():
            return
        overlay = get_tree_state_overlay(tree)
        if len(tree.get_children()) == 0:
            overlay.show_empty(title=title, subtitle=subtitle, action_text=action_text, on_action=on_action, bordered=bordered)
        else:
            overlay.hide()
    except Exception:
        pass

def show_tree_loading(tree, title='Memuat data...', subtitle='Mohon tunggu sebentar.'):
    try:
        if tree and tree.winfo_exists():
            get_tree_state_overlay(tree).show_loading(title=title, subtitle=subtitle)
    except Exception:
        pass

def show_tree_error(tree, message='Gagal memuat data.', on_retry=None, offline=False):
    try:
        if not tree or not tree.winfo_exists():
            return
        ov = get_tree_state_overlay(tree)
        msg_l = str(message or '').lower()
        if offline or any(k in msg_l for k in ('offline', 'connection', 'koneksi', 'timeout')):
            ov.show_offline(subtitle=str(message), on_retry=on_retry)
        else:
            ov.show_error(subtitle=str(message), on_retry=on_retry)
    except Exception:
        pass
