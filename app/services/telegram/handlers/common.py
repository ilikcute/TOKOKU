from __future__ import annotations

from dataclasses import dataclass
import html
from typing import Any, Protocol

from app.services.telegram.auth import TelegramUserContext


@dataclass(frozen=True)
class SalesSummaryData:
    period_label: str
    store_label: str
    gross_sales: int
    discount_total: int
    return_total: int
    net_sales: int
    transaction_count: int
    payment_breakdown: dict[str, int]  # misal: {"TUNAI": 1250000, "QRIS": 850000}


@dataclass(frozen=True)
class CashDrawerData:
    store_label: str
    shift_status: str  # misal: "OPEN", "CLOSED / EOD DONE"
    opening_cash: int
    cash_sales: int
    cash_in: int
    cash_out: int
    expected_cash: int
    actual_cash: int | None
    variance: int | None
    last_eod_at: str | None


@dataclass(frozen=True)
class CriticalStockItem:
    sku: str
    name: str
    store_name: str
    current_stock: float
    min_stock: float
    unit: str = "pcs"


@dataclass(frozen=True)
class ProductLookupItem:
    sku: str
    barcode: str | None
    name: str
    unit: str
    sell_price: int
    hpp: int | None  # diisi hanya jika diizinkan oleh RBAC
    stock_by_store: dict[str, float]  # {"Cabang Pusat": 24.0, "Cabang Timur": 5.0}


@dataclass(frozen=True)
class ProfitSummaryData:
    period_label: str
    store_label: str
    net_sales: int
    hpp_total: int
    gross_profit: int
    margin_pct: float


class TelegramReportPort(Protocol):
    """Kontrak read-only yang diimplementasikan oleh adapter service TOKOKU."""

    async def get_sales_summary(
        self,
        period: str,
        store_ids: list[int] | None,
    ) -> SalesSummaryData: ...

    async def get_cash_drawer_status(
        self,
        store_ids: list[int] | None,
    ) -> list[CashDrawerData]: ...

    async def get_critical_stock(
        self,
        store_ids: list[int] | None,
        limit: int = 15,
    ) -> list[CriticalStockItem]: ...

    async def search_products(
        self,
        keyword: str,
        store_ids: list[int] | None,
        include_hpp: bool,
        limit: int = 5,
    ) -> list[ProductLookupItem]: ...

    async def get_profit_summary(
        self,
        period: str,
        store_ids: list[int] | None,
    ) -> ProfitSummaryData: ...

    async def list_stores(self) -> list[tuple[int, str]]: ...

    async def export_report(
        self,
        kind: str,
        period_token: str,
        store_ids: list[int] | None,
        include_hpp: bool,
    ) -> tuple[str, bytes, str]: ...


def format_idr(amount: int | float | None) -> str:
    if amount is None:
        return "-"
    val = int(round(amount))
    sign = "-" if val < 0 else ""
    return f"{sign}Rp{abs(val):,}".replace(",", ".")


def format_qty(qty: float) -> str:
    if float(qty).is_integer():
        return str(int(qty))
    return f"{qty:.2f}".rstrip("0").rstrip(".")


def resolve_target_stores(
    user: TelegramUserContext,
    requested_store_id: int | None = None,
) -> tuple[list[int] | None, str | None]:
    """
    Menentukan daftar store_id efektif berdasarkan RBAC user dan isolasi cabang.
    - Return (None, None) berarti akses seluruh cabang (hanya untuk OWNER).
    - Return ([id1, ...], None) berarti dibatasi ke daftar store_id tersebut.
    - Return (None, pesan_error) berarti akses ditolak.
    """
    if requested_store_id is not None:
        if not user.can_access_store(requested_store_id):
            return None, "Akses ditolak: Anda tidak memiliki izin untuk cabang yang diminta."
        return [requested_store_id], None

    if user.role == "OWNER" and user.allowed_stores is None:
        return None, None

    if not user.allowed_stores:
        return None, "Akun Anda belum terikat ke cabang manapun. Hubungi admin/owner."

    return list(user.allowed_stores), None


def build_main_menu_text(user: TelegramUserContext) -> str:
    """Menyusun teks menu utama konsisten untuk /menu dan tombol kembali ke menu."""
    role_label = html.escape(user.role)
    store_info = (
        "Semua Cabang"
        if user.allowed_stores is None
        else f"Cabang ID: {', '.join(str(s) for s in user.allowed_stores)}"
    )
    laba_hint = "\n• <code>/laba [today|week|month] [store_id]</code>" if user.can_view_margin_and_hpp() else ""
    return (
        "<b>📋 Menu Utama TOKOKU Bot</b>\n"
        f"Role: <code>{role_label}</code> | Cakupan: <code>{html.escape(store_info)}</code>\n\n"
        "Pilih laporan di bawah atau gunakan perintah langsung:\n"
        "• <code>/omzet [today|week|month] [store_id]</code>\n"
        "• <code>/kas [store_id]</code>\n"
        "• <code>/stok_kritis [store_id]</code>\n"
        "• <code>/cek &lt;keyword/SKU/barcode&gt;</code>"
        f"{laba_hint}\n"
        "• <code>/export &lt;penjualan|stok_kritis|kas&gt; [periode]</code>"
    )


def build_main_menu_keyboard(user: TelegramUserContext) -> dict[str, Any]:
    """Menyusun Inline Keyboard menu utama sesuai hak akses role."""
    rows: list[list[dict[str, str]]] = [
        [
            {"text": "📊 Omzet Hari Ini", "callback_data": "rpt:omzet:today:all"},
            {"text": "💰 Posisi Kas", "callback_data": "rpt:kas:today:all"},
        ],
        [
            {"text": "⚠️ Stok Kritis", "callback_data": "rpt:stok:crit:all"},
        ],
    ]

    if user.can_view_margin_and_hpp():
        rows[1].append({"text": "📈 Laba Kotor", "callback_data": "rpt:laba:today:all"})

    rows.append([{"text": "📥 Export Excel", "callback_data": "nav:export:menu:all"}])
    return {"inline_keyboard": rows}


def _build_branch_buttons(
    user: TelegramUserContext,
    prefix: str,
    period_token: str,
    store_token: str,
    stores: list[tuple[int, str]] | None,
) -> list[list[dict[str, str]]]:
    """Tambahkan baris tombol cabang jika OWNER memiliki > 1 cabang aktif."""
    if user.role != "OWNER" or user.allowed_stores is not None or not stores or len(stores) <= 1:
        return []
    row: list[dict[str, str]] = [
        {
            "text": ("✓ Semua" if store_token == "all" else "Semua"),
            "callback_data": f"{prefix}:{period_token}:all"[:64],
        }
    ]
    rows: list[list[dict[str, str]]] = [row]
    for sid, sname in stores[:6]:
        tok = str(sid)
        lbl = f"✓ {sname}" if store_token == tok else sname
        btn = {"text": lbl[:20], "callback_data": f"{prefix}:{period_token}:{tok}"[:64]}
        if len(rows[-1]) >= 3:
            rows.append([])
        rows[-1].append(btn)
    return rows


def build_period_keyboard(
    report_key: str,
    active_period: str = "today",
    store_token: str = "all",
    user: TelegramUserContext | None = None,
    stores: list[tuple[int, str]] | None = None,
) -> dict[str, Any]:
    """Tombol cepat ganti periode (+ pilih cabang untuk OWNER) via editMessageText."""
    periods = [
        ("Hari Ini", "today"),
        ("7 Hari", "week"),
        ("Bulan Ini", "month"),
    ]
    buttons = []
    for label, code in periods:
        prefix = "✓ " if code == active_period else ""
        buttons.append(
            {
                "text": f"{prefix}{label}",
                "callback_data": f"rpt:{report_key}:{code}:{store_token}"[:64],
            }
        )
    keyboard: list[list[dict[str, str]]] = [buttons]
    if user is not None:
        keyboard.extend(_build_branch_buttons(user, f"rpt:{report_key}", active_period, store_token, stores))
    keyboard.append([{"text": "⬅️ Menu Utama", "callback_data": "nav:menu:0:all"}])
    return {"inline_keyboard": keyboard}


def build_store_only_keyboard(
    report_key: str,
    tag_token: str,
    store_token: str,
    user: TelegramUserContext,
    stores: list[tuple[int, str]] | None = None,
    extra_rows: list[list[dict[str, str]]] | None = None,
) -> dict[str, Any]:
    keyboard = _build_branch_buttons(user, f"rpt:{report_key}", tag_token, store_token, stores)
    if extra_rows:
        keyboard.extend(extra_rows)
    keyboard.append([{"text": "⬅️ Menu Utama", "callback_data": "nav:menu:0:all"}])
    return {"inline_keyboard": keyboard}


def build_export_menu_keyboard(store_token: str = "all") -> dict[str, Any]:
    return {
        "inline_keyboard": [
            [
                {"text": "📊 Penjualan Hari Ini (.xlsx)", "callback_data": f"exp:penjualan:today:{store_token}"[:64]},
                {"text": "📊 Penjualan 7 Hari (.xlsx)", "callback_data": f"exp:penjualan:week:{store_token}"[:64]},
            ],
            [
                {"text": "📊 Penjualan Bulan Ini (.xlsx)", "callback_data": f"exp:penjualan:month:{store_token}"[:64]},
                {"text": "⚠️ Stok Kritis (.xlsx)", "callback_data": f"exp:stok_kritis:today:{store_token}"[:64]},
            ],
            [
                {"text": "💰 Posisi Kas (.xlsx)", "callback_data": f"exp:kas:today:{store_token}"[:64]},
            ],
            [{"text": "⬅️ Menu Utama", "callback_data": "nav:menu:0:all"}],
        ]
    }