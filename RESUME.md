# RESUME — TOKOKU POS (D:\KANTOR\Python\TOKOKU)

Dokumen ini untuk **memulai session baru** tanpa membaca ulang seluruh riwayat. Tanggal: 14 Nov 2026.

---

## 1. Repo & environment

| Item | Nilai |
|---|---|
| Path | `D:\KANTOR\Python\TOKOKU` |
| Branch | `main` |
| Origin | `https://github.com/ilikcute/TOKOKU.git` |
| DB dev | MySQL `localhost:3306/pos_inventory_db` (user `root`, tanpa password) — `.env` `ALLOW_SQLITE_FALLBACK=false` (fail-fast) |
| DB test | MySQL `localhost:3306/pos_inventory_test` (dari `tests/conftest.py`, override `TOKOKU_TEST_DATABASE_URL`) |
| DB fallback | `tokoku.db` (SQLite) — seed standar: `admin`(Admin), `kasir1`(Cashier), `spv1`(Supervisor), `gudang1`(Warehouse) |
| Test | `python -m pytest -q --timeout=300 -p no:cacheprovider` (±7 menit, ~1050+ tes) |
| Build dist | `python tools\build_all_distributions.py` (±220 detik) |
| Dok. routing | `docs/ROUTING_MAP.md` + `docs/routing_map.html` → regenerate `python tools\generate_routing_map.py` |

## 2. Konvensi kerja (dari `AGENTS.md` — ponytail, lazy senior dev)

- **Kode terbaik adalah kode yang tidak pernah ditulis.** Solusi terkecil yang benar-benar solve.
- **Selesai = perubahan + pemanggil + tes + fixture.** Jangan tinggalkan caller/test yang rusak.
- **Hapus lebih baik daripada tambah.** Tidak ada abstraksi/opsi/config yang tidak diminta.
- **Pakai yang sudah ada di repo** (helper, komponen, pola) sebelum membuat yang baru.
- **Bug fix:** grep semua pemanggil dulu, perbaiki akar masalah di kode bersama.
- **Logika non-trivial (branch/loop/parser/uang/keamanan) wajib punya 1 tes kecil.**
- **Shortcut dengan batas diketahui** → komentar `shortcut: <batas>, < kapan upgrade>`.
- **Tidak boleh dipotong:** validasi di trust boundary, error handling anti data-loss, keamanan, aksesibilitas, kalibrasi hardware, apa pun yang diminta user.
- Balasan diakhiri 1–2 baris: apa yang **dilewati/tidak dicek** + risiko yang harus diketahui user.

## 3. State git saat ini

```
e9f29e2 fix(member): selaraskan UI dan tes dengan MEMBER-001 (diskon eceran member nol)
b2c2975 feat(ui/report): standarisasi toolbar inventori, perbaikan kartu stok, dan analisis KPI manajer
e146645 fix: buka Mode Siaga dengan kata sandi akun sendiri (kasir) atau supervisor
fb21569 fix: tangani error jurnal periode EOM LOCKED dan perbaiki dashboard
eb302ac fix: remediasi 10 temuan audit keamanan, sinkronisasi, dan laporan
```

- `main` = `origin/main` = `e9f29e2`. Working tree bersih (hanya `RESUME.md` yang untracked).
- `b2c2975` dibuat oleh sesi OpenCode lain — menambah flag `Role.is_manager`, KPI manajer di dashboard, perbaikan laporan kartu stok, endpoint alias `/health`, dan **MEMBER-001 (diskon eceran member ditiadakan)**.
- `e9f29e2` (sesi ini) menyelaraskan UI + tes dengan MEMBER-001 dan mengembalikan baseline hijau.
- `dist/` **dibangun ulang dari `e9f29e2`** (14 Nov 16:33) — cocok dengan yang di-push.

## 4. Yang terakhir diselesaikan — bug "Mode Siaga (Ctrl+L) password selalu salah"

**Gejala:** login sebagai kasir → Ctrl+L → masukkan password sendiri → "salah"; password admin → juga "salah".

**Akar masalah:** `StandbyDialog` memanggil `POST /api/auth/verify-supervisor` dengan username kasir dan **tanpa** `required_permission`. Endpoint itu menolak role Cashier dengan **403** walau password benar, dan dialog memetakan semua error jadi teks generik "Kata sandi salah!". Password admin mustahil berhasil karena dialog selalu mengirim username kasir dan tidak punya kolom username.

**Perbaikan (commit `e146645`, 6 file, +195/−10):**
- `app/routers/auth_router.py` → `POST /api/auth/verify-self`: re-autentikasi **akun sesi aktif** (`Depends(get_current_user)`), cukup password, tanpa syarat role. Lockout 5×/15 menit (pakai `failed_login_attempts`/`locked_until` yang sama dengan login). Balas **400** (bukan 401) supaya JWT valid tidak dianggap expired oleh klien.
- `app/schemas.py` → `VerifySelfSchema(password: str)`.
- `desktop/api_client.py` → `verify_self(password)`.
- `desktop/views/standby_dialog.py` → field **Username** baru (terisi otomatis username kasir, bisa diubah ke admin/supervisor); akun sendiri → `verify_self`, akun lain → `verify_supervisor`; **pesan error asli server ditampilkan** (bukan teks generik); tinggi dialog 420→480.
- `tests/test_standby_verify_self.py` (baru, 5 kasus) + penyesuaian 1 baris `tests/test_ui_phase4_master_and_auxiliary_dialogs.py`.

**Status verifikasi:** full suite saat itu **1054 passed, 2 skipped**. Tes yang sekarang: `tests/test_standby_verify_self.py` + `tests/test_ui_phase4_master_and_auxiliary_dialogs.py` → 16 passed.

**Cara pakai setelah fix:** kasir → isi password sendiri (username sudah terisi) → "Buka Kunci". Admin → **ubah field Username ke `admin`** lalu isi password admin → "Buka Kunci" (override supervisor, sesi kasir tidak berubah).

## 5. Keputusan yang sudah diambil — JANGAN diubah tanpa alasan baru

1. **Lisensi: Ed25519 only, tanpa fallback SHA-256.** (`app/routers/license_router.py`) Rotasi kunci ⇒ lisensi lama harus diterbitkan ulang.
2. **Identitas sinkronisasi dipaksa dari user terautentikasi** (`app/sync_service.py` → `forced_user_id`/`forced_store_id` dari `current_user`), bukan dari payload client.
3. **Dashboard SSOT retur = `SalesReturn` / `SalesReturnDetail`** (`app/routers/dashboard_router.py`), bukan tabel legacy.
4. **MEMBER-001: diskon eceran member (Silver/Gold/Platinum) = 0** di server & desktop; manfaat tier hanya lewat harga grosir bertingkat di Master Produk. Detail & konsekuensi di §10.
5. **Endpoint Mode Siaga = `verify-self` + `verify-supervisor` (bukan `unlock-standby`).** Sesi lain sempat menulis implementasi pesaing `POST /api/auth/unlock-standby` (publik tanpa autentikasi; lockout di-key pada `current_username` yang dikontrol penyerang; password dicoba ke **semua** akun admin/supervisor) → membuka celah *password spraying* admin tanpa batas dan bertentangan dengan pola lockout per-akun repo ini. **Ditolak dan dikembalikan ke versi ter-commit.**
6. **Role/izin:** `require_permission(...)` untuk endpoint sensitif; role punya kolom `is_manager` (ditambahkan `b2c2975`); Admin selalu `is_manager=True` dan `update_role` menaikkan `token_version` pengguna role tsb. → izin lama langsung gugur.
7. **Sidebar fisik sudah dihapus** (digantikan Quick Action Launcher di Dashboard) ⇒ `FEATURE_REGISTRY` tidak lagi punya blok `"sidebar"` untuk `dashboard`/`pricetag`; `get_sidebar_item_info("dashboard")` mengembalikan title `"Halaman Utama / Dashboard"`.

## 6. Pola penting di codebase ini

- **Error envelope server:** `{"error": {"code", "message", "details", "request_id"}}` (handler di `main.py`). Legacy `{"detail": ...}` masih muncul di beberapa tempat. Di sisi client, `desktop/api_client.py` sudah menormalkan lewat `extract_error_message()`.
- **Client API:** `desktop/api_client.py` — `request()` (timeout + cache + mapping 401→`UnauthenticatedError`, 403→`ForbiddenError`, 409→`ConflictError`), `set_token(token, user)`, `run_in_background(task, on_done=, on_error=, root=)`.
- **Dialog override supervisor yang sudah ada:** `desktop/views/supervisor_override_dialog.py` memakai pola **username + password** → `api_client.verify_supervisor(...)`. Mode Siaga kini konsisten dengan pola itu.
- **Endpoint auth yang tersedia:** `/api/auth/login`, `/logout`, `/me`, `/verify-admin` (butuh token Admin), `/verify-supervisor` (username+password, role Admin/Supervisor), `/verify-self` (password akun sesi aktif).
- **Lockout:** `User.failed_login_attempts` + `User.locked_until` (DB, 5×/15 mnt) untuk login/verify-admin/verify-self; dict in-memory `_supervisor_verify_attempts` untuk supervisor (agar tidak melumpuhkan login global); `DUMMY_BCRYPT_HASH` untuk mitigasi timing attack.
- **Logout menaikkan `User.token_version`** → token lama mati.
- **Jurnal akuntansi:** posting gagal karena periode terkunci (EOM LOCKED) harus dilempar `HTTPException(400)` + `db.rollback()` — **jangan** `except Exception` polos (lalu 500). Sudah diterapkan di `create_goods_receipt`, `create_purchase_return`, `pos_sales_return`.

## 7. Build & rilis

```bash
python tools\build_all_distributions.py     # PyInstaller + Inno Setup 7
```

Artefak di `dist/` (dibangun 14 Nov dari `e9f29e2`):

| File | Ukuran |
|---|---|
| `Migrasi_Database_Produksi_TOKOKU.exe` | 37,88 MB |
| `TOKOKU_License_Generator.exe` | 22,19 MB |
| `TOKOKU_POS_Client_Setup.exe` | 31,61 MB |
| `TOKOKU_POS_Server_Setup.exe` | 46,01 MB |
| `TOKOKU_POS_Update_Setup.exe` | 31,60 MB |
| `TOKOKU_POS_Update.zip` | 38,71 MB |
| `dist/TOKOKU_POS/TOKOKU_POS.exe` (portable) | ikut ter-build |

**⚠️ Build script MERGE, bukan replace.** `build_pos_app()` menyalin `dist/TOKOKU_POS_Build` → `dist/TOKOKU_POS` dengan `os.makedirs(..., exist_ok=True)` **tanpa menghapus** folder target ⇒ file basi dari build sebelumnya ikut terkemas. Build 13 Nov (54 MB) memang tercemar file sisa; build bersih di worktree menghasilkan 1708 file / `_internal` 58,36 MB. **Selalu build di worktree bersih atau hapus `dist/TOKOKU_POS` dulu** — ini juga alasan ukuran artefak bisa turun drastis tanpa perubahan kode.

**⚠️ PENTING — build saat ada sesi lain di repo:** `dist/` dibangun dari *working tree*, bukan dari commit. Kalau sesi lain sedang menulis file, hasil build bisa berisi kode setengah jadi. Pola aman:
1. `git worktree add D:\KANTOR\Python\TOKOKU_build_<sha> <sha>`
2. build di dalam worktree itu (commit bersih)
3. salin `dist/` hasil build ke repo utama (termasuk hapus `dist/TOKOKU_POS` lama sebelum menyalin)
4. `git worktree remove <path> --force` + `git worktree prune`

Verifikasi hasil build: cek sumber yang dipakai (`git -C <worktree> log --oneline -1`), lalu pastikan string kunci ada/tidak (`Select-String` pada `.py` sumber — string di dalam `.exe` PyInstaller terkompresi, tidak bisa dicari langsung).

## 8. Risiko / hal yang diketahui

- **Installer tidak signed.** Code-signing belum pernah dipakai ⇒ warning SmartScreen saat install.
- **Rotasi kunci lisensi** ⇒ lisensi lama tidak berlaku, harus issued ulang.
- **Sesi OpenCode lain pernah aktif bersamaan di repo ini** (20:14–21:03, 13 Nov). Selalu `git status` + `git log` sebelum commit; jangan `git add -A` tanpa melihat `git diff` per file.
- `logs/error.log` & `logs/tokoku.log` di repo penuh noise tes/lokal — sengaja tidak dibersihkan.
- `tokoku.db` di root = fallback SQLite dev, **tidak** sinkron dengan MySQL pusat.
- Tidak ada uji manual/EXE yang pernah dijalankan untuk rilis ini.

## 9. Baseline test — ✅ HIJAU setelah perbaikan MEMBER-001

Full suite di `b2c2975` awalnya **MERAH: 9 failed, 1052 passed, 1 skipped**. Semua 9 kegagalan berasal dari `b2c2975` (bukan dari `e146645` — dibuktikan: di `e146645` file tes yang sama → 51/51 passed).

**Keputusan user (14 Nov 2026): kebijakan MEMBER-001 (diskon eceran member DITIADAKAN) DIPERTAHANKAN** → tes lama yang masih mengharapkan diskon 2/5/10% diperbarui, bukan production code yang dikembalikan.

**Perubahan produksi (menjaga UI tidak menjanjikan diskon yang tak berlaku):**
- `desktop/config.py` — `get_pricetag_member_discount_pct()`: fallback tier `2.0` → `0.0` + docstring diperbarui. Tanpa ini, tier tak dikenal diam-diam memberi diskon 2% di label rak.
- `desktop/views/pos_view.py` — badge member tidak lagi menampilkan `-3.5%` (jadi `Member: Budi (GOLD)`); panel promo tidak lagi menulis "Diskon Member tetap berlaku".

**Perubahan tes:**
- `tests/test_split_bill_and_qris.py` — total split bill 95.000 → 100.000 (tanpa diskon): cash 45.000 + QRIS 55.000; cash 25.000 + kredit 75.000 (AR tetap 75.000); tier Gold/Silver/Platinum → diskon Rp 0; fixture EOD 200.000/70.000.
- `tests/test_pos_indomaret_layout.py` — Grand Total 28.950 → 30.000; kembalian 21.050 → 20.000; `final_amount` 30.000.
- `tests/test_ppn_fase3_pricetag.py` — `member_price` 10.878 → 11.100 (tanpa diskon tier). *Urutan "diskon dulu baru PPN" tetap ter-cover* oleh `test_ekstraksi_data_label_menghitung_ppn_setelah_diskon` (lewat diskon promo).
- `tests/test_pricetag_grid_and_border.py` — `member_price` 14.700 → 15.000, `period_str` "MEMBER 2%" → "HARGA REGULER".
- `tests/test_m8_emoji_fallback.py` — registry direfaktor di `b2c2975` (sidebar fisik → Quick Action Launcher, blok `sidebar` untuk `dashboard` dihapus): title `"DASHBOARD"` → `"Halaman Utama / Dashboard"`, patch target `FEATURE_REGISTRY["dashboard"]["sidebar"]` → `FEATURE_REGISTRY["dashboard"]`.

**Status:** full suite **1060 passed, 2 skipped** (399 s) di `e9f29e2` — baseline hijau.
Tes yang semula gagal: `tests/test_m8_emoji_fallback.py tests/test_pos_indomaret_layout.py tests/test_ppn_fase3_pricetag.py tests/test_pricetag_grid_and_border.py tests/test_split_bill_and_qris.py` → **51 passed**.

## 10. Kebijakan harga aktif (menggantikan MEMBER-001, 21 Nov 2026)

- **Harga grosir bertingkat berlaku untuk SEMUA konsumen** tanpa melihat tier pelanggan. `tier_silver_min_qty/price`, `tier_gold_*`, `tier_platinum_*` di Master Produk kini dipilih berdasarkan qty: tier dengan `min_qty` terpenuhi dan harga termurah yang dipakai (server: `resolve_wholesale_tier_price()` di `app/routers/pos_router.py`; desktop: `pos_view._recalculate_promos()`).
- **Member hanya mendapat potongan harga** di atas harga efektif (grosir bila qty memenuhi, jika tidak harga normal). Sumber persentase: `customers.discount_percent` bila > 0, jika tidak `CUSTOMER_TIER_DISCOUNTS` (Silver 2%, Gold 5%, Platinum 10%), dibatasi maksimum 20%. `MEMBER-001` (diskon member nol) sudah tidak berlaku. Nilai `discount_percent` diisi lewat API customer oleh Admin/Supervisor (`customer_pricing_manage`); form edit desktop tidak mengirim field ini sehingga diskon khusus yang sudah ada tidak terhapus.
- **Promosi dihitung setelah harga grosir** (persentase/ Nominal promo memakai harga efektif). Promo `is_stackable` tetap digabung dengan potongan member; jika tidak stackable, dipilih yang lebih besar. Urutan ini menjaga laba: semua diskon tetap melewati floor HPP per baris, dan diskon nota selalu dibatasi HPP (flag `floor_price_protection` tidak lagi bisa mematikan proteksi ini).
- **Harga tier / promo tidak boleh di bawah HPP.** Harga tier di-clamp ke `buy_price`; tier yang tidak lebih murah dari `sell_price` diabaikan. Jika hasil akhir tetap di bawah HPP karena data lama, server memotong diskon sampai batas HPP, bukan membiarkan margin minus.
- Label rak (`thermal_printer.py`, `pricetag_view.py`) memakai `get_pricetag_member_discount_pct()` yang membaca `CUSTOMER_TIER_DISCOUNTS` (default tier label Silver 2%).
- Istilah tier di modal kebijakan promo POS (`pos_view.py` ≈ baris 649–655) masih memakai kata "Member Tier"; perlu penyesuaian copy bila toko ingin istilah "Grosir".

## 11. Yang belum dikerjakan / catatan terbuka

- Tidak ada uji manual GUI untuk Mode Siaga (kasir + admin) di EXE hasil build.
- `docs/ROUTING_MAP.md` perlu regenerate bila endpoint/permission berubah lagi.
- Belum ada test UI yang benar-benar mengklik alur unlock Mode Siaga (hanya cek state widget).
- Label rak & panel promo untuk pelanggan member: belum ada uji manual apakah masih sempat menampilkan "MEMBER 2%" dari data lama.

## 12. Mulai dari mana (contoh)

```bash
cd D:\KANTOR\Python\TOKOKU
git status && git log --oneline -3
python -m pytest -q --timeout=300 -p no:cacheprovider     # pastikan baseline hijau
```

Selalu pull sebelum mulai: `git pull --ff-only origin main`.

## 13. Penyelarasan modul promosi (commit `d2747aa`, 14 Nov 2026)

**Kebijakan promo berlaku:** hanya `DIRECT_DISCOUNT` (potongan langsung) dan `BUY_X_GET_Y` (BOGO). Target wajib SKU spesifik (`product_id`), `MIN_PURCHASE` ditolak backend, BOGO memberi baris hadiah 100% (bukan diskon tunai barang pemicu), proteksi floor price/HPP aktif di create/update/keranjang.

**Bug yang diperbaiki:**
- `simulate_promotion` BOGO: `discount_member_rp` dipakai tanpa inisialisasi -> `UnboundLocalError` (HTTP 500). Kini diinisialisasi per item.
- Simulasi BOGO kini konsisten: `harga normal - diskon hadiah = harga akhir`, margin dihitung per paket (pemicu + hadiah), pesan kerugian memakai HPP efektif per unit.
- `list_promotions` tanpa `is_active` dulu hanya promo aktif, sehingga filter "Semua Status" di Master Promo tidak pernah menampilkan promo nonaktif. Kini default = semua status; POS tetap memanggil `is_active=True`, price tag memfilter sendiri.
- Master Promo: kontrol mati dihapus (checkbox "Stackable", simulator tier "SILVER 2%/GOLD 5%/PLATINUM 10%" yang tidak lagi dipakai backend), kolom "Min Belanja"/"Stacking" dihapus, `reward_info` ditampilkan di simulator.
- Edit BOGO: field diskon %/nominal/min belanja kini selalu nonaktif (sebelumnya hanya saat buat baru).
- Price tag (`thermal_printer._extract_pricetag_item_data`, `pricetag_view` 3 titik) hanya mencocokkan promo `DIRECT_DISCOUNT`; BOGO tidak lagi dicetak seolah ada potongan harga.

**Tes:** `tests/test_promotion_engine.py` + regresi `test_promo_simulation_bogo_reward_package`; `tests/test_fase5_master_pagination.py` diperbarui (default = semua status). Target promo: 33 passed. Full suite: 1064 passed, 1 skipped, 1 flake `test_main_window_pos_guards_and_no_double_fire` (gagal karena `desktop/main_window.py` diedit paralel saat suite berjalan; lulus saat dijalankan ulang terpisah).

**Sengaja dibiarkan (data lama):** cabang `MIN_PURCHASE` seluruh nota di `pos_router` dan modal detail promo POS, `reward_qty` belum diekspos di form (selalu 1), ikon tag promo 🏷️ (server) vs 🎁 (desktop) belum diseragamkan.
**Distribusi:** dibangun ulang dari worktree bersih di `d2747aa` (14 Nov 2026, 20:33-20:44): Client 31.60 MB, Server 46.01 MB, Update Setup 31.60 MB, Update.zip 38.71 MB (1709 file), Migrator 37.89 MB, License Generator 22.19 MB, portable `dist/TOKOKU_POS/TOKOKU_POS.exe` 14.64 MB. Worktree build sudah dihapus.
