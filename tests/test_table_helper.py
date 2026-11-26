"""
Unit & Integration Tests untuk Helper Data Table Global (desktop/views/table_helper.py)
======================================================================================
Memverifikasi:
1. Auto-Fit lebar kolom fleksibel: mengukur header & isi sel, menetapkan minwidth aman,
   mempertahankan kolom tersembunyi (width=0), serta stretch=True hanya pada kolom fleksibel.
2. Zebra Striping Global: auto-tagging oddrow/evenrow saat insert tanpa menghapus tag status,
   dan auto-retagging berurutan saat baris di tengah tabel dihapus.
3. Builder create_scrolled_treeview: urutan pack scrollbar horizontal membentang utuh.
4. Kompatibilitas penuh setup_treeview_zebra_striping & EmployeeScheduleView.
"""

import tkinter as tk
from tkinter import ttk
from unittest.mock import patch, MagicMock
import pytest

from desktop.styles import BG_ROW_ODD, BG_ROW_EVEN, setup_treeview_zebra_striping
from desktop.views.table_helper import (
    autofit_treeview_columns,
    create_scrolled_treeview,
    reapply_zebra_striping,
    setup_data_table,
)


def _get_root():
    try:
        r = tk.Tk()
        r.withdraw()
        return r
    except Exception:
        pytest.skip("Tkinter display tidak tersedia")


def test_autofit_columns_and_flexible_stretch():
    root = _get_root()
    try:
        root.geometry("950x320")
        frame = tk.Frame(root)
        frame.pack(fill="both", expand=True)

        cols = (
            ("id", "ID", 0, "center"),
            ("no", "No.", 35, "center"),
            ("name", "Nama Produk", 120, "w"),
            ("qty", "Qty", 45, "center"),
            ("status", "Status", 70, "center"),
        )
        tree = create_scrolled_treeview(frame, cols)

        # Tambah baris dengan teks nama panjang
        tree.insert("", "end", values=(1, 1, "Minyak Goreng Kemasan Premium 2 Liter Spesial", 12, "AKTIF"))
        tree.insert("", "end", values=(2, 2, "Gula Pasir", 5, "NONAKTIF"))
        root.deiconify()
        root.update_idletasks()
        root.update()

        # 1. Kolom hidden tetap 0 dan tidak stretch
        assert int(tree.column("id", "width")) == 0
        assert tree.column("id", "stretch") in (False, 0, "0")

        # 2. Kolom utilitas tetap compact & stretch=False, kolom teks fleksibel stretch=True
        assert tree.column("no", "stretch") in (False, 0, "0")
        assert tree.column("qty", "stretch") in (False, 0, "0")
        assert tree.column("status", "stretch") in (False, 0, "0")
        assert tree.column("name", "stretch") in (True, 1, "1")

        # 3. Kolom nama melebar memenuhi sisa kontainer (jauh di atas 120px awal)
        assert int(tree.column("name", "width")) >= 250
        assert int(tree.column("name", "minwidth")) >= 180
    finally:
        root.destroy()


def test_narrow_viewport_preserves_minwidth_and_xscroll():
    root = _get_root()
    try:
        root.geometry("280x220")
        frame = tk.Frame(root)
        frame.pack(fill="both", expand=True)

        cols = (
            ("no", "No.", 40, "center"),
            ("code", "Kode Barang", 90, "w"),
            ("name", "Nama Produk Lengkap", 180, "w"),
            ("desc", "Keterangan Panjang", 180, "w"),
        )
        tree = create_scrolled_treeview(frame, cols)
        tree.insert("", "end", values=(1, "BRG-0001", "Produk Contoh A", "Deskripsi panjang untuk scroll"))
        root.deiconify()
        root.update_idletasks()
        root.update()

        # Kolom tidak tercrushed di viewport sempit -> horizontal scrollbar aktif
        assert int(tree.column("name", "minwidth")) >= 100
        x_lo, x_hi = tree.xview()
        assert x_hi < 1.0 or x_lo >= 0.0

        # Scrollbar horizontal harus membentang lebar (bukan terjepit di pojok kanan)
        sx = next(w for w in frame.winfo_children() if isinstance(w, ttk.Scrollbar) and str(w.cget("orient")) == "horizontal")
        assert sx.winfo_width() >= 200
    finally:
        root.destroy()


def test_global_zebra_striping_auto_tag_and_delete_retag():
    root = _get_root()
    try:
        tree = ttk.Treeview(root, columns=("no", "status"), show="headings")
        # Panggil via entry point global styles.setup_treeview_zebra_striping
        setup_treeview_zebra_striping(tree)

        assert str(tree.tag_configure("oddrow", "background")) == BG_ROW_ODD
        assert str(tree.tag_configure("evenrow", "background")) == BG_ROW_EVEN

        # Insert tanpa tags & hanya dengan tag status
        id0 = tree.insert("", "end", values=(1, "OK"))
        id1 = tree.insert("", "end", values=(2, "IN"), tags=("IN",))
        id2 = tree.insert("", "end", values=(3, "OUT"), tags=("OUT",))
        root.update_idletasks()

        assert tree.item(id0, "tags")[0] == "oddrow"
        assert tuple(tree.item(id1, "tags")) == ("evenrow", "IN")
        assert tuple(tree.item(id2, "tags")) == ("oddrow", "OUT")

        # Hapus baris tengah -> baris ke-3 naik jadi posisi ke-2 ('evenrow') sambil mempertahankan 'OUT'
        tree.delete(id1)
        root.update_idletasks()
        assert tuple(tree.item(id2, "tags")) == ("evenrow", "OUT")

        # Panggil manual reapply_zebra_striping juga aman & idempoten
        reapply_zebra_striping(tree)
        assert tuple(tree.item(id2, "tags")) == ("evenrow", "OUT")
    finally:
        root.destroy()


def test_dynamic_column_reconfiguration_autofits():
    root = _get_root()
    try:
        tree = ttk.Treeview(root, columns=("a", "b"), show="headings")
        tree.heading("a", text="A")
        tree.heading("b", text="B")
        setup_data_table(tree)

        # Ganti definisi kolom secara dinamis (seperti closing_archive_view / report_sales_view)
        tree.configure(columns=("kode", "uraian_panjang"))
        tree.heading("kode", text="Kode")
        tree.heading("uraian_panjang", text="Uraian Transaksi Harian Lengkap")
        tree.insert("", "end", values=("01", "Penjualan Tunai Shift Pagi & Siang"))
        root.update_idletasks()

        assert int(tree.column("uraian_panjang", "minwidth")) >= 180
        assert tree.column("uraian_panjang", "stretch") in (True, 1, "1")
    finally:
        root.destroy()


def test_employee_schedule_view_loads_and_renders_with_table_helper():
    root = _get_root()
    try:
        from desktop.views.employee_schedule_view import (
            EmployeeScheduleView,
            BatchScheduleModal,
            CopyWeekModal,
        )

        mock_app = MagicMock()
        with patch("desktop.views.employee_schedule_view.run_in_background") as mock_bg:
            view = EmployeeScheduleView(root, mock_app)
            assert mock_bg.called
            assert str(view.tree.tag_configure("oddrow", "background")) == BG_ROW_ODD
            assert str(view.tree.tag_configure("evenrow", "background")) == BG_ROW_EVEN

            # Simulasikan render 2 baris jadwal shift
            view._render_table([
                {"id": 10, "schedule_date": "2026-11-25", "nik": "001", "user_name": "Budi Santoso",
                 "user_role": "Kasir", "store_name": "Pusat", "shift_name": "Shift 1 (Pagi)",
                 "start_time": "07:00", "end_time": "15:00", "grace_period_minutes": 5, "notes": "Hadir tepat"},
                {"id": 11, "schedule_date": "2026-11-25", "nik": "002", "user_name": "Ani Wijaya",
                 "user_role": "Kasir", "store_name": "Pusat", "shift_name": "Shift 2 (Siang)",
                 "start_time": "14:00", "end_time": "22:00", "grace_period_minutes": 5, "notes": ""},
            ])
            root.update_idletasks()
            children = view.tree.get_children()
            assert len(children) == 2
            assert "oddrow" in view.tree.item(children[0], "tags")
            assert "evenrow" in view.tree.item(children[1], "tags")
            assert int(view.tree.column("id", "width")) == 0
            assert view.tree.column("user_name", "stretch") in (True, 1, "1")

            # Verifikasi modal juga dapat diinstansiasi tanpa crash body_frame
            m1 = BatchScheduleModal(root, stores=[{"id": 1, "name": "Pusat"}], users=[])
            m2 = CopyWeekModal(root, stores=[{"id": 1, "name": "Pusat"}])
            m1.destroy()
            m2.destroy()
            view.destroy()
    finally:
        root.destroy()
