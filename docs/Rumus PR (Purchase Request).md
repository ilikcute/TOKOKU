# Rumus Perhitungan Qty Order — Purchase Request (PR)

> Dokumentasi rumusan penghitungan jumlah barang yang diajukan dalam form Pengajuan Permintaan Pembelian (PR).
> Sumber: `product_router.py:875-899` (backend) & `procurement_pr_view.py:384-399` (frontend fallback).

---

## 1. Sumber Data (Database)

Tabel **`products`** — kolom terkait perhitungan:

| Kolom | Default | Deskripsi |
|---|---|---|
| `min_warehouse_stock` | 10 | Stok minimum gudang |
| `min_display_stock` | 5 | Stok minimum display toko |
| `max_warehouse_stock` | 100 | Stok maksimum gudang |
| `max_display_stock` | 50 | Stok maksimum display toko |
| `order_fraction` | 1 | Kelipatan order (1 = pcs, 6 = lusin, 12 = dus, 24 = karton) |
| `min_order_qty` | 1 | MOQ — Minimum Order Quantity dari supplier |
| `lead_time_days` | 3 | Estimasi hari pengiriman supplier |
| `safety_stock_days` | 3 | Hari cadangan buffer stok pengaman |
| `target_coverage_days` | 14 | Target hari kecukupan stok toko |

Stok real-time dari tabel **`product_stocks`** (per gudang/toko, dengan pembagian warehouse vs display via `rack_shelf.is_display_rack`).

---

## 2. Variabel Kunci

| Variabel | Rumus | Keterangan |
|---|---|---|
| **ADS** | `sold_30d / 30` | Rata-rata penjualan per hari (30 hari terakhir) |
| **SOH** | `warehouse_stock + display_stock` | Stok on hand real-time |
| **effective_lead** | `lead_time_days` (supplier) | Hari pengiriman, default 3 |
| **safety_days** | `safety_stock_days` | Hari buffer pengaman, default 3 |
| **coverage_days** | `target_coverage_days` | Target hari kecukupan, default 14 |
| **static_max** | `max_warehouse_stock + max_display_stock` | Batas maks stok statis |
| **fraction** | `order_fraction` | Kelipatan order |
| **moq** | `min_order_qty` | Minimal order dari supplier |

---

## 3. Perhitungan Dynamic Stock Level

### Jika ADS > 0 (ada riwayat penjualan):

```
dyn_min = max(ceil(ADS × effective_lead + ADS × safety_days), min_warehouse_stock)
dyn_max = max(ceil(ADS × coverage_days + ADS × safety_days), static_max)
```

### Jika ADS = 0 (belum ada penjualan):

```
dyn_min = min_warehouse_stock   (default 10)
dyn_max = static_max            (default 150)
```

---

## 4. Perhitungan Qty Order (Suggested Order Qty)

```
deficit = max(0, dyn_max - SOH)
```

| Kondisi | Rumus | Keterangan |
|---|---|---|
| `SOH ≤ dyn_min` | `max(ceil(deficit / fraction) × fraction, moq)` | Stok di bawah minimum → WAJIB order, minimal MOQ |
| `SOH > dyn_min` dan `deficit > 0` | `ceil(deficit / fraction) × fraction` | Stok ada tapi belum max → order sisa |
| `deficit = 0` | `0` | Stok aman, tidak perlu order |

> **`ceil()`** = pembulatan ke atas ke kelipatan terdekat.

---

## 5. Contoh Perhitungan

### Contoh 1: Produk Butuh Restock

```
Produk    : Aqua Galon 19L
Data      : min_wh=10, max_wh=100, max_disp=50, fraction=12 (dus), moq=12
Penjualan : 156 unit / 30 hari

ADS       = 156 / 30 = 5.2 unit/hr
dyn_min   = max(ceil(5.2×3 + 5.2×3), 10) = max(32, 10) = 32
dyn_max   = max(ceil(5.2×14 + 5.2×3), 150) = max(89, 150) = 150
SOH       = 8 unit
deficit   = 150 - 8 = 142

SOH (8) ≤ dyn_min (32) → WAJIB ORDER
Qty Order = max(ceil(142/12) × 12, 12) = max(144, 12) = 144 unit (12 dus)
```

### Contoh 2: Stok Sedang (Perlu Tambahan Sedikit)

```
Produk    : Indomie Goreng Dus
Data      : min_wh=15, max_wh=60, max_disp=30, fraction=6 (dus), moq=6
Penjualan : 360 unit / 30 hari

ADS       = 360 / 30 = 12.0 unit/hr
dyn_min   = max(ceil(12×3 + 12×3), 15) = max(72, 15) = 72
dyn_max   = max(ceil(12×14 + 12×3), 90) = max(204, 90) = 204
SOH       = 80 unit
deficit   = 204 - 80 = 124

SOH (80) > dyn_min (72) tapi deficit > 0 → ORDER TAMBAHAN
Qty Order = ceil(124/6) × 6 = 126 unit (21 dus)
```

### Contoh 3: Stok Aman

```
Produk    : Teh Pucuk 350ml
Data      : min_wh=10, max_wh=30, max_disp=20, fraction=24 (karton), moq=24
Penjualan : 24 unit / 30 hari

ADS       = 24 / 30 = 0.8 unit/hr
dyn_min   = max(ceil(0.8×3 + 0.8×3), 10) = max(5, 10) = 10
dyn_max   = max(ceil(0.8×14 + 0.8×3), 50) = max(14, 50) = 50
SOH       = 48 unit
deficit   = 50 - 48 = 2 → masih ada sisa kecil

SOH (48) > dyn_min (10) dan deficit kecil
Qty Order = ceil(2/24) × 24 = 24 unit (1 karton)
```

> **Catatan**: Produk stok aman (SOH ≥ dyn_max) **disembunyikan** dari tabel bulk-select di modal PR, sehingga user tidak perlu centang manual untuk item yang tidak perlu dipesan.

---

## 6. Flow Diagram

```
                          ┌─────────────────┐
                          │  Load Produk     │
                          │  per Supplier    │
                          └────────┬────────┘
                                   │
                          ┌────────▼────────┐
                          │  Hitung ADS     │
                          │  (30 hari)      │
                          └────────┬────────┘
                                   │
                    ┌──────────────┼──────────────┐
                    │              │              │
              ┌─────▼─────┐ ┌─────▼─────┐ ┌─────▼─────┐
              │ ADS > 0   │ │ ADS = 0   │ │ ADS = 0   │
              │ Compute   │ │ SOH ≤ min │ │ SOH > min │
              │ dyn_min   │ │           │ │           │
              │ dyn_max   │ │           │ │           │
              └─────┬─────┘ └─────┬─────┘ └─────┬─────┘
                    │              │              │
                    └──────────────┼──────────────┘
                                   │
                          ┌────────▼────────┐
                          │  SOH ≥ dyn_max? │
                          └───┬─────────┬───┘
                          Yes │         │ No
                    ┌─────────▼──┐  ┌───▼──────────┐
                    │ Sembunyikan│  │ Tampilkan    │
                    │ dari tabel │  │ di tabel PR  │
                    └────────────┘  └───┬──────────┘
                                        │
                              ┌─────────▼─────────┐
                              │  Hitung deficit    │
                              │  = dyn_max - SOH  │
                              └─────────┬─────────┘
                                        │
                          ┌─────────────┼─────────────┐
                          │             │             │
                    ┌─────▼─────┐ ┌────▼────┐ ┌─────▼─────┐
                    │SOH ≤ dyn  │ │deficit>0│ │deficit = 0│
                    │    min    │ │         │ │           │
                    │ max(ceil  │ │ ceil    │ │ qty = 0   │
                    │(def/f)×f, │ │(d/f)×f  │ │           │
                    │    moq)   │ │         │ │           │
                    └───────────┘ └─────────┘ └───────────┘
```

---

## 7. Backend vs Frontend

| Aspek | Backend (`product_router.py`) | Frontend (`procurement_pr_view.py`) |
|---|---|---|
| Kapan hitung | Saat `GET /api/products` | Saat supplier dipilih di modal PR |
| Data penjualan | Query langsung ke `transaction_details` (30 hari) | Ambil dari `avg_daily_sales` (sudah dihitung backend) |
| Output field | `suggested_order_qty` di JSON response | Pre-fill Qty Order di tabel bulk-select |
| Fallback | — | Jika `suggested_order_qty = 0`, hitung ulang sendiri (rumus sama) |

---

## 8. Catatan Penting

- **`order_fraction`**: Jika = 1, qty bebas (pcs). Jika = 6/12/24/40, qty harus kelipatan angka tersebut (dus/karton).
- **MOQ**: Jika hasil perhitungan < MOQ, qty otomatis dinaikkan ke MOQ.
- **Produk tanpa supplier** (`supplier_id = NULL`): Tidak muncul di bulk-select saat supplier dipilih.
- **Produk inactive** (`is_active = false`): Tidak ikut query backend.
- **Default value**: Jika kolom di DB kosong/null, fallback ke default (min=10, max=100+50, fraction=1, moq=1, safety=3, coverage=14).
