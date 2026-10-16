# 🖥️ FRONTEND.md — Panduan Pengembangan Frontend TOKOKU (Desktop App)

**Panduan Developer untuk merevisi / menambah fitur pada aplikasi Desktop kasir TOKOKU.**

| | |
|---|---|
| **Nama Produk** | TOKOKU — Enterprise Retail POS & Inventory Desktop System |
| **Versi Dokumen** | 2.6 |
| **Tanggal** | 2026-10-16 |
| **Basis Dokumen** | Kode **aktual** pada folder `desktop/` (code-as-source-of-truth) |
| **Platform UI** | **Desktop App** (Tkinter + CustomTkinter + ttkbootstrap) — BUKAN web app |
| **Backend** | FastAPI lokal (dijalankan otomatis oleh `desktop_app.py`, 16 router, 170 endpoint) |
| **Pelengkap** | [`PRD.md`](PRD.md) · [`ERD.md`](ERD.md) (43 tabel) · [`ROUTING_MAP.md`](ROUTING_MAP.md) (68 fitur, 94 kelas form) |

---

## 1. Ringkasan & Lingkup

TOKOKU adalah **aplikasi desktop** (native GUI, bukan browser). Seluruh antarmuka dibuat dengan **tkinter** sebagai fondasi, diperkaya **CustomTkinter (CTk)** untuk kartu/input modern, dan **ttkbootstrap** untuk tema `ttk` (Treeview, Combobox, Notebook). Aplikasi berjalan sebagai satu proses Python; backend FastAPI dieksekusi di *background thread* yang sama saat `server_url` menunjuk ke `localhost`.

### 1.1 Struktur Folder Frontend

```
TOKOKU/
├─ desktop_app.py              # Entry point: cek dependensi, auto-start backend, buka MainWindow
└─ desktop/
   ├─ main_window.py           # MainWindow(tk.Tk): menu, header, sidebar, view-stack, shortcut
   ├─ styles.py                # Design tokens (font, warna semantic) + helper styling/theme
   ├─ spacing.py               # Spacing tokens terstandarisasi (termasuk SP_14 = 14px)
   ├─ config.py                # station_config.json -> client_config (konfigurasi stasiun kasir)
   ├─ api_client.py            # APIClient: 161 metode HTTP + async runner (run_in_background)
   ├─ locale_id.py             # Format Indonesia: Rupiah, tanggal, WIB (now_wib, today_wib)
   ├─ license_core.py          # Lisensi Ed25519, hardware fingerprint multi-NIC, anti rollback
   ├─ export_helper.py         # Export CSV (utf-8-sig, ;, sanitasi formula injection) & XLSX
   ├─ thermal_printer.py       # Cetak struk/label via spooler Windows (ESC/POS silent print, TSPL)
   ├─ receipt_formatter.py     # Format teks struk 58mm / 80mm, X/Z-Report, kas voucher
   ├─ telegram_notifier.py     # Notifikasi Telegram (11 kategori event bisnis)
   └─ views/
      ├─ __init__.py           # Re-export helper (button, paginator)
      ├─ button_helper.py      # UIButton + create_btn_* (primary/success/danger/...) default size 'md'
      ├─ modal_helper.py       # StandardModal (Toplevel seragam dengan header teal & ESC binding)
      ├─ pagination_helper.py  # TablePaginator (15/25/50/100/Semua + guard performa >500)
      ├─ datepicker_modal.py   # Modern Tkinter calendar date picker modal
      ├─ accounting_coa_view.py # Bagan Akun Standar (Chart of Accounts / CoA)
      ├─ accounting_journal_view.py # Buku Besar & Jurnal Umum (General Ledger)
      ├─ accounting_opening_balance_modal.py # Saldo Awal & Modal Usaha
      ├─ report_financial_view.py # Laporan Keuangan (Neraca, LR, Ekuitas, Arus Kas, Catatan)
      ├─ report_tax_recap_view.py # Rekapitulasi PPN & e-Faktur Pajak SPT Masa 1111
      ├─ activation_dialog.py  # Dialog aktivasi lisensi kasir Ed25519
      ├─ *63 view file total*  # 68 fitur menu navigasi & 94 kelas form/dialog
      └─ utils/
         └─ barcode_generator.py  # Generate gambar barcode Code-128
```

### 1.2 Statistik Singkat (2026-10-16)

| Aspek | Nilai |
|---|---|
| Instansiasi view di `main_window.py` (`self.views`) | 36 view unik + alias modul |
| File `.py` di `desktop/views/` | **63** |
| Fitur Menu Navigasi (`FEATURE_REGISTRY`) | **68** |
| Kelas Form & View | **94** |
| Method `api_client` | **161** |
| Panggilan HTTP/endpoint backend | **170** |
| Model Tabel Database | **43** (rujuk `ERD.md`) |
| Permission Keys RBAC | **52** dalam 9 grup (rujuk `app/permissions_registry.py`) |
| Baris kode terbesar | `inventory_view.py` (3549), `pricetag_view.py` (2140), `pos_view.py` (1665), `main_window.py` (1356) |

---

## 2. Arsitektur Aplikasi

### 2.1 Alur Proses

```
desktop_app.py
   ├─ 1. check_dependencies()      → pastikan fastapi/uvicorn/ctk/pillow dll ada
   ├─ 2. is_server_online(url)     → GET /api/health
   ├─ 3. (jika localhost & offline) start_background_server()
   │       → uvicorn.Server("main:app") di background thread (daemon)
   └─ 4. MainWindow() .mainloop()  → GUI utama
```

`desktop_app.py` **menyalakan backend otomatis** jika `server_url` (dari `client_config`) menunjuk ke `localhost`/`127.0.0.1` dan belum aktif. Ini membuat distribusi "satu proses": GUI + REST backend hidup dalam satu instalasi.

### 2.2 MainWindow — Wilayah Layar

`MainWindow(tk.Tk)` dibangun berurutan: `_build_menu_bar()` → `_build_header()` → `_build_app_body()` → `_bind_global_shortcuts()` (baris 142-145).

```
+=====================================================================+
|  MENU BAR (AutoNumberedMenuBar)  — 10 menu cascade                  |
|  Aplikasi|Pengaturan|Operasional|Master Data|Pembelian|Keuangan|    |
|  Penjualan|Tutup Periode|Transaksi Lain|Laporan-laporan|About       |
+=====================================================================+
|  HEADER  — bg=BG_HEADER_WHITE                                       |
|  [Kiri: nama toko+alamat+telp] [Tengah: jam & tanggal WIB]          |
|  [Kanan: store Combobox + badge License/Shift/User/Station]         |
+=====================================================================+
|  BODY  (bg=BG_MAIN_CANVAS)                                          |
|  +----------SIDEBAR (225px / 54px collapsed, teal)+------------------+
|  | MENU UTAMA      |  CONTENT TOPBAR (42px)                         |
|  | 12 nav buttons  |  [☰][⬅][TITLE]                [Kiosk]          |
|  +-----------------+  +--------------------------------------------+ |
|                      |  VIEW STACK (grid, semua view di (0,0))      | |
|  NAV: Login,         |  navigasi via widget.tkraise()               | |
|  Dashboard, POS,     |  home_canvas = lock screen saat logout        | |
|  Retur, Pembelian,   |                                              | |
|  ReturBeli, Inventori|                                              | |
|  MasterData, Label,  |                                              | |
|  Shift, EOD, Keluar  |                                              | |
|                      +--------------------------------------------+ |
+======================+=============================================+
```

### 2.3 Inti: View-Stack & Navigasi

- **Tanpa framework/MVC**: tidak ada base class formal, tidak ada dependency injection, tidak ada router web.
- Semua view adalah `tk.Frame` dan **diinstansiasi eager saat startup** (bukan lazy), lalu di-`grid` di koordinat yang sama di atas `view_stack`.
- Navigasi antar view dilakukan dengan **`view.tkraise()`** (menaikkan view ke atas tumpukan), dikelola `switch_to_tab()`.
- Auth dijaga dua lapis: `switch_to_tab()` (baris 764) dan handler klik item sidebar (`_on_nav_btn_click`). Keduanya membuka `LoginDialog` jika `current_user is None`.
- `home_canvas` adalah layar kunci (lock) saat belum login.

### 2.4 State Global (hidup di `MainWindow`)

| Atribut | Tipe | Asal / Siklus | Dipakai |
|---|---|---|---|
| `current_user` | `dict` (`username`, `full_name`, `role`) | `_on_login_success()` / `_do_logout()` | gating menu, header badge, semua view |
| `active_shift` | `dict` (`shift_number`, `register_no`) | `refresh_active_shift()` via `get_active_shift(register_no=station_id)` | header, POS, shift |
| `stores` | `list[dict]` | `get_stores()` | combobox header |
| `active_view_key` | `str` | `switch_to_tab()` | shortcut & topbar |

`client_config` (dari `desktop.config`) adalah **single source of truth** konfigurasi stasiun, diisi dari `station_config.json` (lihat Bab 6.1).

---

## 3. Desain Sistem — Design Tokens & Theme

Semua token terpusat di `desktop/styles.py` dan **wajib dipakai** agar UI konsisten (jangan hardcode warna).

### 3.1 Font

Dideteksi otomatis via `get_best_font_family()` dengan urutan: `Segoe UI → Roboto → Helvetica Neue → Arial → Tahoma`.

| Konstanta | Nilai | Pemakaian |
|---|---|---|
| `FONT_NAME` | auto (umumnya "Segoe UI") | font utama semua teks |
| `FONT_MONO_NAME` | "Consolas" | angka total / tabular |
| `FONT_TITLE` | `(FONT_NAME,16,"bold")` | judul view |
| `FONT_SUBTITLE` | `(FONT_NAME,11,"bold")` | sub-judul |
| `FONT_LARGE_TOTAL` | `(FONT_MONO_NAME,22,"bold")` | total besar (POS/dashboard) |
| `FONT_BOLD` / `FONT_REGULAR` / `FONT_SMALL` / `FONT_MONO` | 10bold / 10 / 9 / 10mono | elemen umum |

### 3.2 Palet Warna (Semantic Tokens)

**Surface**
| Token | Hex | Penggunaan |
|---|---|---|
| `BG_APP_CANVAS` / `BG_MAIN` | `#f1f5f9` | latar window/canvas |
| `BG_SIDEBAR_TEAL` | `#0f766e` | brand sidebar / header modal |
| `BG_SIDEBAR_HOVER` / `BG_SIDEBAR_ACTIVE` | `#115e59` / `#134e4a` | hover / aktif |
| `BG_HEADER_WHITE` / `BG_STATUS_BAR` | `#ffffff` / `#e2e8f0` | header / footer |
| `BG_SURFACE_CARD` / `BG_CARD` | `#ffffff` | kartu, container, form |
| `BG_INPUT_FIELD` / `BG_INPUT_MUTED` / `BG_INPUT_DISABLED` | `#ffffff` / `#f8fafc` / `#e2e8f0` | input / grup / disabled |
| `BG_MODAL_CANVAS` / `BG_MODAL_HEADER` / `BG_MODAL_CARD` | `#f1f5f9` / `#0f766e` / `#ffffff` | modal |

**Tipografi** (kontras divalidasi WCAG)
| Token | Hex | Rasio di putih |
|---|---|---|
| `TEXT_PRIMARY` | `#0f172a` | 16.5:1 (heading/value) |
| `TEXT_SECONDARY` | `#1e293b` | 13.0:1 (label tetap) |
| `TEXT_MUTED` | `#475569` | 7.0:1 (helper/metadata) |
| `TEXT_PLACEHOLDER` | `#64748b` | 4.6:1 (placeholder) |
| `TEXT_ON_DARK` | `#ffffff` | hanya utk bg gelap |

**Border**
| Token | Hex | Penggunaan |
|---|---|---|
| `BORDER_DEFAULT` | `#cbd5e1` | border 1px normal |
| `BORDER_FOCUS` | `#0284c7` | ring fokus 2px |
| `BORDER_ERROR` | `#dc2626` | ring error 2px |

**Status / aksi**
| Token | Hex | Makna |
|---|---|---|
| `COLOR_PRIMARY` / `COLOR_CYAN` | `#0f766e` | brand |
| `COLOR_BLUE` | `#0284c7` (+hover `#0369a1`) | tombol utama |
| `COLOR_SUCCESS` / `GREEN` | `#16a34a` / hover `#15803d` | sukses |
| `COLOR_WARNING` / `YELLOW` | `#d97706` / hover `#b45309` | peringatan |
| `COLOR_DANGER` / `RED` | `#dc2626` / hover `#b91c1c` | bahaya/hapus |
| `COLOR_PURPLE` | `#7c3aed` | aksen |

### 3.3 Cara Mentema Widget

- **`tk.Label`** → `bg=BG_*`, `fg=TEXT_*`, `font=FONT_*` langsung.
- **`ctk.CTkFrame`** → `fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT`.
- **`ctk.CTkEntry`** → `fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, placeholder_text_color=TEXT_PLACEHOLDER, border_color=BORDER_DEFAULT`.

Helper state (dari `styles.py`):
- `attach_focus_lifecycle(entry)` — bind `<FocusIn>/<FocusOut>` untuk transisi border.
- `set_entry_state(entry, state_type, error_msg, helper_label)` — `normal|error|disabled|readonly`.
- `setup_treeview_zebra_striping(tree)` + `get_zebra_tag(i)` — zebra baris ganjil/genap.

Theme: `apply_ttk_theme(root, theme_name)` / `switch_theme(root, theme_name)` dengan mode `flatly` (default, light) / `darkly` (dark) / `litera` (light). Deteksi gelap via `"dark" in theme_name.lower()`. Tersimpan di `client_config["theme"]`.

---

## 4. Komponen UI Standar (Helper Wajib Pakai)

> Jangan mem-build tombol/modal/tabel dari nol; gunakan helper berikut agar seragam dan hemat waktu.

### 4.1 Tombol — `desktop/views/button_helper.py`

`UIButton(tk.Button)` punya hover feedback. Factory:
```python
from desktop.views.button_helper import (
    create_btn_primary, create_btn_success, create_btn_danger,
    create_btn_secondary, create_btn_warning, create_btn_outline, create_btn_dark,
)
create_btn_primary(parent, text="Simpan", command=cb, size="md").pack(...)
create_btn_success(parent, text="+ Add", command=cb, size="sm").pack(side="right", padx=2)
```

| Function | Warna bg / hover |
|---|---|
| `create_btn_primary` | biru `#0284c7` / `#0369a1` |
| `create_btn_success` | hijau `#059669` / `#047857` |
| `create_btn_danger` | merah `#dc2626` / `#b91c1c` |
| `create_btn_warning` | kuning `#d97706` / `#b45309` |
| `create_btn_secondary` | slate `#64748b` / `#475569` |
| `create_btn_dark` | teal gelap `#004d40` |
| `create_btn_outline` | putih + border 1px |

Ukuran (`size`): `sm` (8pt), `md` (9pt), `lg` (10pt), `xl` (11pt) — selalu `bold`.

### 4.2 Modal — `desktop/views/modal_helper.py`

```python
from desktop.views.modal_helper import StandardModal
dlg = StandardModal(parent, title="Tambah Satuan", width=520, height=420,
                    icon_symbol="⚖️", subtitle=None, resizable=False, on_close=callback)
# dlg.header_frame  -> header teal
# dlg.card_container-> CTkFrame putih utk konten form
# dlg.bottom_bar    -> bar aksi bawah (Cancel otomatis ada)
dlg.close_modal()   # release grab + destroy + fire on_close_callback
```

Otomatis: `grab_set()`, terpusat via `center_window()`, batasi ukuran agar muat layar kecil (1366x768), ikon window, dan `<Escape>` menutup.

### 4.3 Tabel → Paginasi — `desktop/views/pagination_helper.py`

`TablePaginator(parent, on_page_changed_callback, page_size=25)` menyediakan tombol Awal/Prev/Next/Akhir, indikator halaman, dan pemilih `15/25/50/100/Semua`. Guard: opsi "Semua" untuk >500 baris menampilkan konfirmasi performa (`MAX_UNCONFIRMED_ALL_ITEMS=500`).

```python
self.paginator = TablePaginator(tree_card, self._render_table, page_size=25,
                                bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
self.paginator.pack(fill="x", side="bottom", padx=12, pady=(0,6))
# dalam _render_table:
page_items, start_idx = self.paginator.get_slice(self.items)
# saaat muat: self.paginator.set_loading(True/False)
```

Pola tabel wajib:
- `ttk.Treeview(... show="headings", selectmode="browse")` + kolom `No.` di kiri.
- `setup_treeview_zebra_striping(tree)`.
- `<Double-1>` untuk aksi (edit/lihat); `<KeyRelease>` pada search untuk filter live.
- Scrollbar vertikal `ttk.Scrollbar` di samping tree.

### 4.4 Skala Spasi Standar — `desktop/spacing.py`

Modul murni (tanpa ketergantungan `tkinter`) sebagai satu sumber kebenaran konstanta jarak dan spasi antarmuka. Wajib digunakan untuk seluruh nilai `padx`, `pady`, dan `gap`:

| Token | Nilai | Penggunaan Rekomendasi |
|---|---|---|
| `SP_0` / `SP_2` | 0px / 2px | Reset padding / `BUTTON_GAP_DENSE` (antar tombol rapat) |
| `SP_4` / `SP_6` | 4px / 6px | `ROW_GAP_Y` (jarak baris) / `BUTTON_GAP` (jarak antar tombol standar) |
| `SP_8` / `SP_10` | 8px / 10px | `FORM_ROW_PADY` (jarak vertikal form) / `FIELD_GAP_X` (label ke input) |
| `SP_12` / `SP_14` | 12px / 14px | Padding internal kartu dan cell / pemisah proporsional |
| `SP_16` / `SP_20` | 16px / 20px | `PAGE_PADDING` horizontal / margin kontainer besar |
| `SP_24` / `SP_32` | 24px / 32px | Pemisah seksi utama halaman dashboard / POS |

Helper layout:
- `pad(h, v=None)` — Tuple padding seragam `(h, v)`.
- `hpad(v)` — Padding horizontal saja `(v, SP_0)`.
- `vpad(v)` — Padding vertikal saja `(SP_0, v)`.

---

## 5. Pola View & Cara Menambah/Merevisi View

### 5.1 Kontrak Implisit View

Tidak ada base class. Setiap view berupa `tk.Frame` dengan kontrak minimal:

```python
class SomeView(tk.Frame):
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app      # akses current_user, active_shift, switch_to_tab, dll.
        self._build_ui()              # bangun widget (sekali, saat init)

    def _build_ui(self):
        ...                           # susun toolbar card + tree card + paginator

    def load_data(self):
        ...                           # dipanggil switch_to_tab() saat view diaktifkan
```

### 5.2 Pola Layout Standar (lihat `master_unit_view.py`, `master_category_view.py`)

```
view (tk.Frame, bg=BG_MAIN)
 └─ container (tk.Frame, padx=16, pady=12)
     ├─ unified_card (CTkFrame putih, corner_radius=8, border 1)
     │   └─ u_inner → r1: [Judul] .......... [btn Refresh] [btn + Add]
     │              → r2: [Search Entry] [Filter Combobox] [Reset]
     └─ tree_card (CTkFrame putih)
         ├─ tree_box → ttk.Treeview + ttk.Scrollbar (zebra)
         └─ TablePaginator
```

### 5.3 Checklist Mendaftarkan View Baru (6 langkah)

Semua di `desktop/main_window.py`:

1. **Buat file** `desktop/views/my_new_view.py` → `class MyNewView(tk.Frame)` (kontrak di atas).
2. **Import** di `main_window.py` (blok import teratas).
3. **Daftar instance** di `self.views` (sekitar baris 543-575), opsional tambah alias:
   ```python
   self.views["my_new"] = MyNewView(self.view_stack, self)
   self.views["my_new_alias"] = self.views["my_new"]
   ```
4. **Judul** di dict `titles` dalam `switch_to_tab()` (baris ~783).
5. **Cabang loader** di `switch_to_tab()` (baris ~830-884):
   ```python
   elif tab_name in ("my_new", "my_new_alias"):
       self.views["my_new"].load_data()
   ```
6. **Tambahkan navigasi**: item di `nav_items` (sidebar, baris 449-462) dan/atau aksi di `_build_menu_bar()` (menu cascade), lengkap dengan label `["F-k"]` bila buat shortcut POS.

> Alias banyak dipakai untuk memetakan satu view ke beberapa key menu, contoh:
> `self.views["master_data"] = self.views["master_products"]`, `self.views["accounts_payable"] = self.views["accounting_ap"]`.

### 5.4 Snippet Nyata: Daftar View (baris 543-600)

```python
self.views = {
    "dashboard": DashboardView(self.view_stack, self),
    "pos": POSView(self.view_stack, self),
    "inventory": InventoryView(self.view_stack, self),
    "master_products": MasterProductView(self.view_stack, self),
    "master_customers": MasterCustomerView(self.view_stack, self),
    ...
    "accounting_ap": AccountingAPView(self.view_stack, self),
    "accounting_ar": AccountingARView(self.view_stack, self)
}
for view in self.views.values():
    view.grid(row=0, column=0, sticky="nsew")
```

### 5.5 Snippet Nyata: switch_to_tab (baris 764-884)

```python
def switch_to_tab(self, tab_name):
    if not self.current_user and tab_name != "home":
        messagebox.showwarning("Akses Ditolak",
            "Silakan login terlebih dahulu untuk mengakses menu dan transaksi kasir!", parent=self)
        self._open_login_modal()
        return
    if tab_name not in self.views:
        return
    self.active_view_key = tab_name
    view = self.views[tab_name]
    view.tkraise()
    ...
    self.lbl_current_view_title.configure(text=titles.get(tab_name, "TOKOKU SYSTEM"))
    # tombol back hanya untuk sub-menu (bukan pos/dashboard)
    if tab_name in ("pos", "dashboard"):
        self.btn_back_home.pack_forget()
    else:
        self.btn_back_home.pack(side="left", padx=12, pady=5)
    # loader async hanya untuk view yang dibuka
    if tab_name == "pos":
        self.enter_kiosk_mode()
        if not getattr(self, "is_sidebar_collapsed", False):
            self.toggle_sidebar()
        self.views["pos"].load_catalog()
        self.views["pos"].focus_scanner()
    elif tab_name == "dashboard":
        self.views["dashboard"].load_data()
    elif ...:   # cabang per view
```

---

## 6. Interaksi Backend (ApiClient & Async)

> ⚠️ Aturan emas: **Semua I/O jaringan harus async.** Jangan pernah memanggil API di main thread — akan membekukan GUI.

### 6.1 Konfigurasi Stasiun (base URL)

`desktop/config.py` membaca `station_config.json`:

```python
DEFAULT_CONFIG = {
    "server_url": "http://localhost:8000",
    "station_id": "POS-01",
    "store_id": 1,
    "store_name": "TOKOKU - Cabang Utama Merdeka",
    "auto_print_receipt": True,
}
client_config = load_client_config()   # merge JSON di atas default
```

Kunci tambahan yang disimpan runtime: `sidebar_collapsed`, `theme`, `store_address`, `store_phone`, `printer_name`, `scanner_port`, `station_name`, `receipt_*`, `telegram_*`. `save_client_config(...)` dipanggil tiap mutasi.

`api_client.py` mengambil base URL: `client_config.get("server_url", "http://localhost:8000")`.

### 6.2 Kelas APIClient & Error

- `APIClient.__init__(base_url=None)` menyiapkan `requests.Session` (fallback `urllib` bila `requests` tak ada).
- `set_token(token, user)` → set session header `Authorization: Bearer <token>`.
- `set_session_expired_handler(cb)` → callback dijalankan saat respon `401` (tidak untuk `/api/auth/login`).
- `request(method, path, data, params)` → GET/POST/PUT/DELETE dengan `timeout=10`, lalu:
  - `401` → `UnauthenticatedError` (+ panggil handler session expired)
  - `403` → `ForbiddenError`
  - `409` → `ConflictError`
  - lain → `APIError(message, status_code, error_code, raw_response)`
  - `Timeout` → APIError (504), `ConnectionError` → APIError (503)

Keyaki Exception hierarchy: `UnauthenticatedError`, `ForbiddenError`, `ConflictError` semuanya subclass `APIError`.

**Pola error envelope backend** (`main.py`) yang wajib dipahami:
```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Data input tidak valid. Silakan periksa formulir.",
    "details": ["field: pesan"],
    "request_id": "req-xxxxxxxxxxxx"
  }
}
```
Code umum: `BAD_REQUEST`, `UNAUTHENTICATED`, `FORBIDDEN`, `NOT_FOUND`, `CONFLICT`, `UNPROCESSABLE_ENTITY`, `VALIDATION_ERROR`, `DATABASE_INTEGRITY_CONFLICT`, `INTERNAL_SERVER_ERROR`.

Penerjemahan ke teks Indonesia: `extract_error_message(resp, res_json)` (4 tier: envelope → `detail` → plaintext → HTTP fallback).

### 6.3 Async Runner (Wajib) — `run_in_background`

```python
def run_in_background(task_fn, on_done=None, on_error=None, root=None, on_complete=None):
    # jalankan task_fn di thread daemon; hasil dikirim via _UI_QUEUE
    # start_ui_pump(root) memproses queue di main thread setiap 30ms
```

Pola kanonik `load_data`:

```python
def load_data(self):
    def _fetch():
        return api_client.get_units()          # jalan di worker thread

    def _update_ui(units):                      # jalan di UI thread via queue
        if not self.winfo_exists():             # widget masih hidup?
            return
        self.units = units
        self._render_table()

    def _on_err(e):
        if not self.winfo_exists():
            return
        messagebox.showerror("Gagal Memuat", str(e), parent=self)

    run_in_background(_fetch, on_done=_update_ui, on_error=_on_err, root=self)
```

Aturan:
- **Jangan sentuh widget Tk dari dalam `_fetch`** — hanya dari `on_done`/`on_error`.
- Selalu cek `self.winfo_exists()` di callback UI.
- Tampilkan indikator loading saat memuat (mis. `paginator.set_loading(True)` atau label "⏳ Memuat data dari server...").

### 6.4 Contoh Eksekusi Simpan (create/update)

```python
def _save(self, payload):
    def _fetch():
        return api_client.create_unit(payload["code"], payload["name"])

    def _ok(res):
        if not self.winfo_exists(): return
        dlg.close_modal()
        messagebox.showinfo("Berhasil", "Data tersimpan.", parent=self)
        self.load_data()

    def _err(e):
        if not self.winfo_exists(): return
        messagebox.showerror("Gagal", str(e), parent=self)

    run_in_background(_fetch, on_done=_ok, on_error=_err, root=self._window())
```

> Hindari double-submit: nonaktifkan tombol simpan saat proses berjalan, atau kirim `idempotency_key` (transaksi/BPB/retur).

### 6.5 Kamus Method ApiClient (124 method)

Group master (produk/master/relasi):

| Method | HTTP + Path | Tujuan |
|---|---|---|
| `login(username, password)` | `POST /api/auth/login` | autentikasi pengguna |
| `get_stores` / `create_store` / `update_store` / `delete_store` | `GET/POST /api/stores` · `PUT/DELETE /api/stores/{id}` | CRUD cabang |
| `get_racks(store_id, is_display_rack)` | `GET /api/stores/racks` | daftar rak |
| `create_rack` | `POST /api/stores/racks` | tambah rak |
| `delete_rack(rack_id)` | `DELETE /api/stores/racks/{id}` | hapus rak |
| `get_rack_planogram(rack_id)` | `GET /api/stores/racks/{id}/planogram` | isi/denah rak |
| `get_categories` / `create_category` / `update_category` / `delete_category` | .../`api/products/categories` | CRUD kategori |
| `get_units` / `create_unit` / `update_unit` / `delete_unit` | .../`api/products/units` | CRUD satuan |
| `get_products(store_id, query, category_id, rack_id, limit, offset, page, include_forecasting)` | `GET /api/products` | pencarian produk (paged) |
| `create_product` / `update_product` / `delete_product` | `POST/PUT/DELETE /api/products[...]` | CRUD produk |
| `bulk_import_products(items, store_id)` | `POST /api/products/bulk-import` | impor massal |
| `scan_product(code, store_id)` | `GET /api/pos/scan` | scan barcode/SKU |
| `get_price_tag_queue(status)` / `add_to_price_tag_queue` / `mark_price_tags_printed(ids)` / `delete_price_tag_queue` / `clear_completed_price_tags` | berbagai `/api/products/price-tags/...` | antrean label harga |
| `get_promotions` / `simulate_promotion(data)` / `create_promotion` / `update_promotion` / `delete_promotion` | `/api/products/promotions...` | promosi & simulasi |
| `get_customers(...)` / `get_customer` / `lookup_customer` / `create_customer` / `update_customer` / `delete_customer` / `adjust_customer_points` | `/api/customers...` | CRUD pelanggan + poin |
| `get_suppliers` / `create_supplier` / `update_supplier` / `delete_supplier` | `/api/procurement/suppliers...` | CRUD supplier |

Group POS & shift:

| Method | Path | Tujuan |
|---|---|---|
| `get_active_shift(register_no, store_id)` | `GET /api/shifts/active` | shift aktif |
| `open_shift(...)` | `POST /api/shifts/open` | buka shift |
| `record_cash_movement(shift_id, type, amount, notes)` | `POST /api/shifts/cash-movement` | arus kas shift |
| `close_shift(shift_id, actual_cash, note)` | `POST /api/shifts/close` | tutup shift |
| `get_x_report(shift_id)` | `GET /api/shifts/{id}/x-report` | X-Report |
| `get_shift_history(store_id, limit)` | `GET /api/shifts` | riwayat shift |
| `checkout(shift_id, store_id, customer_name, payment_method, pay_amount, items, idempotency_key, customer_id)` | `POST /api/pos/checkout` | selesaikan transaksi |
| `get_pos_transactions(...)` | `GET /api/pos/transactions` | riwayat transaksi |
| `get_pos_transaction(transaction_no)` | `GET /api/pos/transactions/{no}` | detail transaksi |
| `pos_sales_return(...)` | `POST /api/pos/return` | retur penjualan |

Group inventory (stok/opname/reporting):

| Method | Path | Tujuan |
|---|---|---|
| `start_stock_opname(...)` / `get_active_stock_opname` / `get_stock_opname_sessions` / `get_stock_opname_detail` | `/api/inventory/opname...` | siklus opname |
| `submit_stock_opname_counts` / `add_stock_opname_item` / `lock_stock_opname_draft` / `submit_stock_opname_revision` / `get_stock_opname_revisions` / `get_stock_opname_reconciliation` / `finalize_stock_opname` / `cancel_stock_opname` | `/api/inventory/opname/{id}/...` | alur input & revisi KKSO |
| `get_low_stock_alerts(store_id)` | `GET /api/inventory/low-stock-alerts` | peringatan stok menipis |
| `get_stock_card(product_id, store_id, ...)` | `GET /api/inventory/stock-card` | kartu stok |
| `get_daily_stock_balances` / `get_monthly_stock_balances` | `/api/inventory/daily-balances`, `/api/inventory/monthly-balances` | saldo |
| `recalculate_inventory(store_id, start_date)` | `POST /api/inventory/recalculate` | hitung ulang stok |

Group EOD/EOM & dashboard:

| Method | Path | Tujuan |
|---|---|---|
| `close_the_day(store_id, closing_date, notes)` | `POST /api/eod/close-the-day` | tutup hari (Z-Report) |
| `get_eod_history` | `GET /api/eod/history` | riwayat EOD |
| `get_z_report(closing_no)` | `GET /api/eod/z-report/{no}` / `GET /api/eod/{no}` | isi Z-Report |
| `close_month(...)` | `POST /api/eod/close-month` | tutup bulan (EOM) |
| `get_monthly_closings` | `GET /api/eod/monthly/history` | riwayat EOM |
| `get_monthly_report(closing_no)` | `GET /api/eod/monthly-report/{no}` | isi laporan EOM |
| `get_dashboard_summary(store_id)` | `GET /api/dashboard/summary` | ringkasan dashboard |

Group procurement (PR→PO→BPB→Retur):

| Method | Path | Tujuan |
|---|---|---|
| `get_purchase_requests(store_id, status)` / `create_purchase_request(data)` / `approve_purchase_request(request_id, status, approved_items, notes)` | `/api/procurement/requests...` | PR + approval |
| `get_purchase_orders(store_id)` / `create_purchase_order(data)` | `/api/procurement/orders...` | PO |
| `get_goods_receipts` / `create_goods_receipt` | `/api/procurement/receipts...` | BPB |
| `get_purchase_returns` / `create_purchase_return` | `/api/procurement/returns...` | retur pembelian |

Group auth/RBAC/terminal:

| Method | Path | Tujuan |
|---|---|---|
| `get_available_permissions` | `GET /api/auth/permissions/list` | daftar hak akses |
| `get_roles` / `create_role` / `update_role` / `delete_role` | `/api/auth/roles...` | CRUD peran |
| `get_users` / `create_user` / `update_user` / `delete_user` | `/api/auth/users...` | CRUD pengguna |
| `get_terminals(store_id)` / `get_terminal(terminal_id)` | `/api/terminals...` | daftar/detail terminal |

Group accounting (hutang/piutang):

| Method | Path | Tujuan |
|---|---|---|
| `get_accounts_payable(store_id)` / `get_accounts_payable_detail(payable_id)` / `pay_accounts_payable_installment(payable_id, ...)` | `/api/accounting/payables...` | buku utang + cicilan |
| `get_accounts_receivable` / `get_accounts_receivable_detail` / `pay_accounts_receivable_installment` | `/api/accounting/receivables...` | buku piutang + cicilan |
| `get_accounting_summary` | `GET /api/accounting/summary` | ringkasan utang/piutang |

Group buku besar & laporan keuangan (financial):

| Method | Path | Tujuan |
|---|---|---|
| `get_coa(is_active, account_type)` / `create_account(data)` / `update_account(id, data)` / `delete_account(id)` | `/api/financial/coa...` | Bagan Akun Standar (CoA) CRUD |
| `get_journal(...)` / `get_all_journal(...)` / `get_journal_entry(id)` / `create_manual_journal(data)` | `/api/financial/journal...` | Buku Besar & Jurnal Umum (GL) |
| `get_trial_balance(store_id, as_of)` | `GET /api/financial/trial-balance` | Neraca Saldo (Trial Balance) |
| `get_opening_balance(store_id, year)` / `post_opening_balance(data)` | `/api/financial/opening-balance...` | Saldo Awal Neraca & Modal |
| `get_balance_sheet(store_id, as_of, consolidated)` | `GET /api/financial/reports/balance-sheet` | Laporan Neraca (Posisi Keuangan) |
| `get_income_statement(store_id, start, end, consolidated)` | `GET /api/financial/reports/income-statement` | Laporan Laba Rugi Komprehensif |
| `get_equity_statement(store_id, year, consolidated)` | `GET /api/financial/reports/equity` | Laporan Perubahan Ekuitas Modal |
| `get_cash_flow_statement(store_id, start, end, consolidated)` | `GET /api/financial/reports/cash-flow` | Laporan Arus Kas (Direct Method) |
| `get_financial_notes(store_id, year, consolidated)` | `GET /api/financial/reports/notes` | Catatan Atas Laporan Keuangan (CALK) |
| `recalculate_average_cost(store_id, start_date)` | `POST /api/financial/recalculate-avg-cost` | Rekalkulasi Moving Average Costing |

Group PPN ritel & e-faktur pajak:

| Method | Path | Tujuan |
|---|---|---|
| `get_ppn_config()` | `GET /api/settings/ppn` | Konfigurasi tarif & mode PPN 12% |
| `get_tax_recap(store_id, start_date, end_date)` | `GET /api/accounting/tax-recap` | Rekapitulasi Pajak & SPT Masa 1111 |
| `get_tax_details(store_id, start_date, end_date, ...)` | `GET /api/accounting/tax-details` | Rincian DPP & PPN per transaksi |
| `export_efaktur_csv(store_id, start_date, end_date, doc_type)` | `GET /api/accounting/efaktur/export-csv` | Ekspor CSV standar e-Faktur DJP |

Group lisensi & aktivasi:

| Method | Path | Tujuan |
|---|---|---|
| `activate_license(app_code, install_date, user_name, phone, hwid, serial)` | `POST /api/license/activate` | Aktivasi lisensi stasiun kasir |
| `verify_license(app_code, hwid, serial, signature, ...)` | `POST /api/license/verify` | Verifikasi integritas tanda tangan Ed25519 |

Group sync & settings:

| Method | Path | Tujuan |
|---|---|---|
| `get_sync_status` | `GET /api/sync/status` | status mirror SQLite |
| `trigger_offline_mirror` | `POST /api/sync/mirror-to-sqlite` | salin ke SQLite offline |
| `upload_offline_transactions` | `POST /api/sync/upload-offline-trxs` | unggah transaksi offline |
| `factory_reset_database` | `POST /api/settings/factory-reset` | reset basis data pabrik |
| `get_server_network_info` | `GET /api/inventory/server-info` | info jaringan server |

---

## 7. Keyboard Shortcuts & Mode POS

Pintasan diikat di `main_window._bind_global_shortcuts()` (baris 971-979) dan bagian dalam POS.

### 7.1 Global (main window)

| Kunci | Handler | Aksi |
|---|---|---|
| `F1` | `_shortcut_f1` | buka terminal POS (skip bila sudah di POS) |
| `F2` | `_shortcut_scanner` | fokus input scanner barcode |
| `Ctrl+B` | `toggle_sidebar` | lipat/buka sidebar |
| `F4` | `_shortcut_pay` | pilih metode tunai (skip bila di POS) |
| `F8` | `_shortcut_pay_qris` | pilih QRIS (skip bila di POS) |
| `F11` | `toggle_kiosk_fullscreen` | mode fullscreen/kiosk |
| `Escape` | `close_active_view` | kembali (hanya jika ada view aktif) |

Semua shortcut (kecuali Escape) **membutuhkan login** — membuka `LoginDialog` bila `current_user is None`.

### 7.2 Di dalam dialog bayar (`payment_dialog.py`)

| Kunci | Aksi |
|---|---|
| `F4` | pilih Tunai |
| `F7` | pilih Debit / EDC Bank |
| `F8` | pilih QRIS |
| `Alt+K` | pilih Kredit / Tempo (Buku Piutang AR) |
| `F12` / `Enter` | selesaikan pembayaran |
| `Escape` | batal/tutup dialog |

### 7.3 Khusus POS (`pos_view.py`)

- `F9` — metode Debit/EDC
- `F12` — selesaikan transaksi
- `Del` — hapus item keranjang terpilih

> Saat membuka POS: aplikasi **otomatis masuk kiosk fullscreen dan melipat sidebar** agar area kasir lebar penuh (`enter_kiosk_mode()` + `toggle_sidebar()`), lalu `load_catalog()` dan `focus_scanner()`.

---

## 8. Percetakan, Ekspor & Notifikasi

### 8.1 Cetak Struk — `thermal_printer.py` + `receipt_formatter.py`

- `print_receipt_silent(...)` — cetak struk via spooler Windows (raw ESC/POS). **Harus dijalankan di thread** agar tidak membekukan UI saat proses cetak.
- `get_installed_windows_printers()` / `get_default_windows_printer()` — daftar printer terpasang.
- `receipt_formatter.py` — `ReceiptFormatter` menyusun teks struk; lebar `ReceiptWidth.CHARS_58 = 32` dan `CHARS_80 = 48`.
  - `format_sale_receipt`: struk penjualan POS dengan breakdown metode bayar & diskon.
  - `format_cash_voucher`: slip bukti Bukti Kas Keluar (BKK) / Bukti Kas Masuk (BKM) lengkap dengan nomor voucher dan tanda tangan kasir & penyetor/penerima.
  - `format_x_report`: slip laporan X-Report penutupan shift kasir dengan rekonsiliasi arus kas laci.
  - `format_z_report`: slip laporan Z-Report penutupan hari toko (EOD).
- `utils/barcode_generator.py` — `create_barcode_image(text, module_width, height)` (Code-128), otomatis menyesuaikan lebar untuk 58mm/80mm.
- `_extract_pricetag_item_data` + `print_pricetag_thermal_pos` / `print_pricetag_label_printer` / `print_pricetag_a4_sheet` — cetak label harga (thermal, label, A4).

### 8.2 Ekspor — `export_helper.py`

```python
export_records_to_csv(filepath, headers, rows)   # utf-8-sig + delimiter ';' (Excel ID) + sanitasi formula injection
format_decimal_for_export(val)                    # Decimal -> string rapi
format_wib_datetime(dt_val)                       # ISO -> WIB, format Indonesia
```
Untuk laporan kaya format gunakan **`openpyxl`** (sudah di requirements; contoh `report_sales_view.export_excel`).

### 8.3 Notifikasi Telegram — `telegram_notifier.py`

- `send_telegram_msg`, `send_telegram_broadcast`, `get_active_bot_token`, `get_telegram_recipients`.
- Konektor siap pakai: `send_sale_notification`, `send_shift_open_notification`, `send_shift_close_notification`, `send_cash_movement_notification`, `send_eod_notification`, `send_eom_notification`, `send_goods_receipt_notification`, `send_purchase_return_notification`, `send_sales_return_notification`, `send_low_stock_notification`, `send_backup_notification`, `send_activation_notification`.
- Kredensial/recipient disimpan via `client_config["telegram_*"]` (lihat `telegram_config_dialog.py`).

### 8.4 Lisensi & Kriptografi Asimetris — `license_core.py`

- Hardware fingerprint (`get_machine_hardware_id`, multi-MAC), blok aktivasi 5 bagian, storage ganda (Windows registry + file backup `tokoku.lic`), anti clock-rollback (trial tersembunyi).
- **Kriptografi Asimetris Ed25519**: Verifikasi digital signature menggunakan public key `MASTER_ED25519_PUBLIC_KEY_HEX` yang tertanam di client, memastikan lisensi diterbitkan secara sah oleh tim pengembang tanpa risiko kebocoran private key.
- Status lisensi: `ACTIVATED` / `TRIAL` / `EXPIRED` — dicek saat launch (`check_license_status`); bila `EXPIRED` aplikasi terkunci hingga aktivasi melalui `ActivationDialog`.

### 8.5 Sistem Logging & Diagnostik Terpadu — `app/logger.py` & `desktop/views/log_viewer_dialog.py`

- **Dual Rotating File Handler**:
  - `logs/tokoku.log`: Menyimpan rekaman aktivitas operasional aplikasi, navigasi tab, komunikasi API, dan proses background (Rotasi otomatis per 10MB, maksimal 5 backup).
  - `logs/error.log`: Khusus mengisolasi pesan kesalahan tingkat `ERROR` dan `CRITICAL` lengkap dengan stack trace (Rotasi per 5MB, maksimal 5 backup).
- **Penangkapan Exception Komprehensif**:
  - `sys.excepthook` & `threading.excepthook`: Menangkap crash pada Python runtime dan worker thread background tanpa terputus diam-diam.
  - `root.report_callback_exception`: Menangkap unhandled exception pada event listener Tkinter UI, mencatat stack trace ke log, dan menampilkan notifikasi ramah pengguna.
- **Akses & Utilitas GUI Kasir**:
  - Submenu Toolbar `About` -> `📋 Lihat Log Aktivitas Program` & `📂 Buka Folder File Log (logs/)`.
  - **LogViewerDialog**: Dialog modal terintegrasi dengan pewarnaan syntax konsol (merah untuk ERROR, kuning untuk WARNING, biru untuk INFO), filter mode cepat (Semua Aktivitas vs Khusus Error), pencarian kata kunci realtime, serta tombol pintas membuka log di Notepad atau File Explorer.


---

## 9. Konvensi Kode & Checklist Revisi

### 9.1 Konvensi & Keamanan Akses Menu (Granular RBAC)

- **Sistem Menu RBAC Berlapis**:
  - `AutoNumberedMenuBar` dan `AutoNumberedMenu` melacak hak akses (`perm_keys`) untuk setiap aksi menu (`add_action`) dan cascade (`add_cascade_menu`).
  - **Granular Item Lockout**: Sub-menu yang tidak diizinkan untuk role tertentu (misal: Buku Utang AP, Piutang AR, Master Produk, EOD Z-Report untuk Kasir) otomatis diset `state="disabled"` (abu-abu & tidak dapat diklik) sehingga mencegah kesalahan klik dan tidak memicu modal peringatan yang mengganggu.
  - **Cascade Auto-Disabling**: Jika suatu menu utama di toolbar (seperti *Keuangan* atau *Pengaturan*) tidak memiliki satupun submenu yang diizinkan untuk role yang sedang login, cascade menu utama tersebut otomatis dinonaktifkan (`state="disabled"`).
  - **Single Source of Truth**: Evaluasi izin divalidasi via `self.has_permission(perm_keys)` yang tersinkronisasi dengan `app/permissions_registry.py` dan `TAB_PERMISSION_MAP`.

- **Bahasa UI**: Bahasa Indonesia (label, pesan error `messagebox`, tombol). Format angka/uang/date via `locale_id.py` (`format_rupiah`, `format_date_id`, `format_datetime_id`, `get_now_wib`).
- **Waktu**: selalu WIB (`Asia/Jakarta`) via `locale_id`.
- **Import**: gunakan prefix absolut `from desktop.styles import ...`, `from desktop.views.button_helper import ...`.
- **Warna/font**: ambil dari `styles.py` — jangan hardcode hex baru; utamakan token yang sudah ada.
- **Uang**: `Numeric(15,2)`; kuantitas stok integer non-negatif.
- **Asinkronitas**: semua panggilan API lewat `run_in_background`; Tk hanya disentuh di callback UI.
- **Dokumen bisnis bersifat append-only**, master memakai soft-delete (`is_active`) — selaras ERD.

### 9.2 Checklist saat Merevisi Fitur

1. View mengikuti kontrak `__init__(parent, main_app)`, `_build_ui()`, `load_data()`.
2. Gunakan helper: `create_btn_*`, `StandardModal`, `TablePaginator`, token `styles`.
3. Tidak ada pemanggilan API yang memblokir di main thread.
4. Ada indikator loading saat memuat; callback memeriksa `winfo_exists()`.
5. Error disurface lewat `messagebox`/label, memanfaatkan `extract_error_message` (pesan dari envelope backend).
6. Pertimbangkan **shortcut** bila aksi milik alur kasir (POS/dialog bayar).
7. Side-effect bisnis (restok, shift, closing, poin pelanggan, notifikasi Telegram) sinkron dengan backend — jangan hanya tampil di layar.
8. Submit sensitif memakai `idempotency_key` / proteksi double-click.
9. Pergantian toko (combobox header) memicu refresh yang benar (`refresh_active_shift`, reload catalog POS).
10. Model/view baru ditambahkan ke `self.views` + `titles` + cabang loader + navigasi (sidebar &/atau menu).

---

## 10. Roadmap & Prioritas Frontend (Disusun dari Temuan Kode)

> Prioritas disusun dari fakta kode real, bukan backlog fiktif.

| Prioritas | Item | Area | Catatan |
|---|---|---|---|
| 🔴 Tinggi | **Pisahkan logika alur transaksi dari view POS** | Refactor | `pos_view.py` (1665 baris) & `inventory_view.py` (3549 baris) terlalu besar; pecah ke service/modul terpisah agar revisi aman |
| 🔴 Tinggi | **Formalkan base class / komposer view** | Arsitektur | Saat ini kontrak view implisit; contoh berat (banyak duplikasi toolbar+tree card) — buat helper `build_list_view()` utk master CRUD |
| 🟡 Sedang | **Konsolidasi navigasi sidebar vs menu bar** | UX | Dua jalur navigasi (12 nav + 10 menu) rawan tak sinkron; pusatkan definisi menu |
| 🟡 Sedang | **Standarisasi pemakaian `idempotency_key`** | Ketepatan | Sudah ada di `checkout`/retur/BPB; pastikan semua submit sensitif memakainya |
| 🟡 Sedang | **Sentralisasi notifikasi Telegram** | Konsistensi | Banyak `send_*_notification` tersebar; fasilitasi toggle global |
| 🟢 Rendah | **Adopsi `f`-string konsisten & query params typing** | Kualitas | Ada campuran lama; seragamkan |
| 🟢 Rendah | **Test UI terpaku pada helper** | Pengujian | Tambah smoke-test untuk `run_in_background` + render view utama |

**Urutan yang disarankan dalam satu sprint fokus frontend:**
Refactor POS → Formalkan base view → Konsolidasi navigasi → Standarisasi idempotency → Notifikasi.

---

*Panduan ini disusun dari kode aktual pada folder `desktop/` dan `desktop_app.py` (Desktop App, bukan web app). Sinergi dengan `PRD.md` (fitur) dan `ERD.md` (skema 39 tabel). Pembaruan dokumen mengikuti evolusi kode; setiap rilis fitur frontend sebaiknya memperbarui bagian kamus method & checklist di atas.*