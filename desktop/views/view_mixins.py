import tkinter as tk
import customtkinter as ctk
from typing import Optional, Union, List, Dict, Any

from desktop.api_client import non_blocking_busy
from desktop.locale_id import get_today_wib
from desktop.styles import (
    safe_after,
    BG_SURFACE_CARD,
    BORDER_DEFAULT,
    COLOR_PRIMARY,
    FONT_SIZE_BODY,
    FONT_SIZE_H2,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    font_px,
    format_rupiah,
)
from desktop.spacing import SP_0, SP_4, SP_12, SP_16


class KPICardMixin:
    """
    Mixin komponen terpadu untuk membuat kartu ringkasan metrik (KPI Card)
    pada seluruh halaman laporan dan audit desktop TOKOKU.
    """
    def _create_kpi_card(
        self,
        parent,
        col_idx: Union[int, str] = 0,
        title: str = "",
        default_val: str = "0",
        text_color: str = COLOR_PRIMARY,
        bg_pill: Optional[str] = None,
        border_color: Optional[str] = None,
        *args,
        **kwargs
    ) -> tk.Label:
        # Alternatif signature: (self, parent, title, value, color)
        if isinstance(col_idx, str):
            text_color = default_val if (isinstance(default_val, str) and default_val.startswith("#")) else (bg_pill or COLOR_PRIMARY)
            default_val = title
            title = col_idx
            col_idx = 0

        card = ctk.CTkFrame(
            parent,
            fg_color=BG_SURFACE_CARD,
            corner_radius=12,
            border_width=1,
            border_color=border_color or BORDER_DEFAULT
        )
        use_pack = False
        try:
            if hasattr(parent, "pack_slaves") and parent.pack_slaves():
                use_pack = True
        except Exception:
            pass

        if use_pack:
            card.pack(side="left", fill="both", expand=True, padx=SP_4)
        else:
            card.grid(row=0, column=col_idx, sticky="nsew", padx=SP_4 if col_idx > 0 else (SP_0, SP_4))

        inner = tk.Frame(card, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_12)
        inner.pack(fill="both", expand=True)

        lbl_title = tk.Label(
            inner,
            text=title,
            font=font_px(FONT_SIZE_BODY),
            fg=TEXT_SECONDARY,
            bg=BG_SURFACE_CARD
        )
        lbl_title.pack(anchor="w")

        lbl_val = tk.Label(
            inner,
            text=default_val,
            font=font_px(FONT_SIZE_H2, "bold"),
            fg=text_color,
            bg=BG_SURFACE_CARD
        )
        lbl_val.pack(anchor="w", pady=(SP_4, SP_0))
        lbl_val.title_label = lbl_title
        return lbl_val


class SupplierResolverMixin:
    """
    Mixin terpadu untuk konversi label combobox supplier menjadi ID numerik
    pada modul-modul pengadaan dan inventori.
    """
    def _resolve_supplier_id(self, supplier_label: Optional[str]) -> Optional[int]:
        """Ubah label combobox supplier menjadi ID numerik (None bila 'Semua Supplier' atau kosong)."""
        if not supplier_label or supplier_label in ("Semua Supplier", "-- Pilih Supplier --", ""):
            return None
        head = str(supplier_label).split("-", 1)[0].strip()
        if head.isdigit():
            return int(head)
        suppliers = getattr(self, "suppliers", []) or []
        for s in suppliers:
            if isinstance(s, dict) and s.get("name") == supplier_label:
                return s.get("id")
        return None


class SearchDebounceMixin:
    """
    Mixin terpadu untuk mendebounce kueri input pencarian teks pada tampilan data master & laporan.
    Mendukung pembatalan otomatis (cancel) timer job saat widget dihancurkan (destroy).
    """
    def _debounce_search(self, callback, delay_ms: int = 300, job_attr: str = "_search_job"):
        self.cancel_debounce(job_attr)
        if not hasattr(self, "_debounce_job_attrs") or self._debounce_job_attrs is None:
            self._debounce_job_attrs = set()
        self._debounce_job_attrs.add(job_attr)
        def _run_debounced():
            with non_blocking_busy():
                callback()

        new_job = safe_after(self, delay_ms, _run_debounced)
        setattr(self, job_attr, new_job)

    def cancel_debounce(self, job_attr: str = "_search_job"):
        existing_job = getattr(self, job_attr, None)
        if existing_job:
            try:
                self.after_cancel(existing_job)
            except Exception:
                pass
            setattr(self, job_attr, None)

    def destroy(self):
        attrs = set(getattr(self, "_debounce_job_attrs", None) or ()) | {"_search_job"}
        for attr in attrs:
            self.cancel_debounce(attr)
        try:
            super().destroy()
        except Exception:
            pass


class ManualQueuePickerMixin:
    """
    Mixin bersama untuk modal pilih produk 4-5 tab (AddManualBarcodeDialog &
    AddManualPriceTagDialog): lookup master, format item listbox, navigasi
    listbox, cache kategori promo, serta toggle/select-all baris Treeview.
    """
    def _value_text(self, p):
        code = str(p.get("code") or p.get("sku") or "-").strip()
        raw_bc = p.get("barcode")
        barcode = str(raw_bc).strip() if (raw_bc is not None and str(raw_bc).strip() and str(raw_bc).strip().lower() != "none") else "-"
        desc = str(p.get("name") or "").strip()
        price = float(p.get("sell_price") or 0)
        return f"{code} - {barcode} - {desc} - {format_rupiah(price)}"

    def _apply_master_lookups(self, cats, racks, promos):
        self.categories_list = cats or []
        self.racks_list = racks or []
        self.promotions_list = promos or []
        if hasattr(self, "parent_view") and hasattr(self.parent_view, "category_cache"):
            self.parent_view.category_cache = self.categories_list

        cat_vals = ["Semua Kategori"] + [c.get("name", "") for c in self.categories_list if c.get("name")]
        if hasattr(self, "cb_cat"):
            self.cb_cat.configure(values=cat_vals)
            if cat_vals:
                self.cb_cat.current(0)

        rack_vals = ["Pilih Rak Display..."] + [f"{r.get('code', '')} - {r.get('name', '')}" for r in self.racks_list if r.get("name")]
        if hasattr(self, "cb_rack"):
            self.cb_rack.configure(values=rack_vals)
            if rack_vals:
                self.cb_rack.current(0)

        promo_vals = ["SEMUA PROMOSI AKTIF"] + [f"[{p.get('code', '')}] {p.get('name', '')}" for p in self.promotions_list if p.get("name")]
        if hasattr(self, "cb_promo"):
            self.cb_promo.configure(values=promo_vals)
            if promo_vals:
                self.cb_promo.current(0)

    def _collect_promo_items(self, target_promos, api_client, store_id):
        promo_items = []
        seen_pids = set()
        cat_cache = {}
        # Bangun lookup lokal dari cache katalog yang sudah ada agar tidak menembak N HTTP get_product()
        local_catalog = (
            getattr(self, "catalog_cache", None)
            or getattr(self, "master_products", None)
            or getattr(self, "products", None)
            or []
        )
        local_prod_map = {
            p.get("id"): p for p in local_catalog if isinstance(p, dict) and p.get("id") is not None
        }
        today_str = get_today_wib().strftime("%Y-%m-%d")

        for pr in target_promos:
            s_dt = str(pr.get("start_date") or "")[:10]
            e_dt = str(pr.get("end_date") or "")[:10]
            if (s_dt and s_dt > today_str) or (e_dt and e_dt < today_str):
                continue
            p_id = pr.get("product_id")
            c_id = pr.get("category_id")
            disc_amt = float(pr.get("discount_amount") or 0)
            disc_pct = float(pr.get("discount_percent") or 0)
            p_name = pr.get("name") or "Promosi"
            p_type = pr.get("promo_type") or "DIRECT_DISCOUNT"
            period_str = f"{str(pr.get('start_date') or '')[:10]} s/d {str(pr.get('end_date') or '')[:10]}"

            prods_to_process = []
            if p_id:
                p = local_prod_map.get(p_id)
                if not p and pr.get("product_name"):
                    fallback_price = pr.get("product_sell_price") or pr.get("sell_price")
                    if fallback_price is None and not pr.get("reward_product_id"):
                        fallback_price = pr.get("reward_product_sell_price")
                    if fallback_price is not None:
                        p = {
                            "id": p_id,
                            "name": pr.get("product_name"),
                            "code": pr.get("product_sku"),
                            "barcode": pr.get("product_barcode"),
                            "unit": pr.get("reward_product_unit") or "PCS",
                            "sell_price": float(fallback_price or 0),
                        }
                if not p and hasattr(api_client, "get_product"):
                    p = api_client.get_product(p_id)
                    if p:
                        local_prod_map[p_id] = p
                if p:
                    prods_to_process.append(p)
                elif pr.get("product_name"):
                    prods_to_process.append({
                        "id": p_id,
                        "name": pr.get("product_name"),
                        "code": pr.get("product_sku"),
                        "barcode": pr.get("product_barcode"),
                        "unit": pr.get("reward_product_unit") or "PCS",
                        "sell_price": 0.0,
                    })
            elif c_id:
                if c_id not in cat_cache:
                    cat_res = api_client.get_products(store_id=store_id, category_id=c_id, limit=200, include_forecasting=False)
                    cat_cache[c_id] = cat_res.get("items", cat_res) if isinstance(cat_res, dict) else (cat_res or [])
                prods_to_process.extend(cat_cache[c_id])

            for prod in prods_to_process:
                pid = prod.get("id")
                if not pid or pid in seen_pids:
                    continue
                seen_pids.add(pid)
                reg_p = float(prod.get("sell_price") or 0)
                if disc_amt > 0:
                    promo_p = max(0.0, reg_p - disc_amt)
                elif disc_pct > 0:
                    promo_p = max(0.0, reg_p * (1.0 - (disc_pct / 100.0)))
                else:
                    promo_p = reg_p

                raw_bc = prod.get("barcode")
                bc_val = str(raw_bc).strip() if (raw_bc is not None and str(raw_bc).strip() and str(raw_bc).strip().lower() != "none") else "-"
                promo_items.append({
                    "id": pid,
                    "product_id": pid,
                    "product_raw": prod,
                    "code": prod.get("code") or prod.get("sku") or (f"{pid:08d}" if isinstance(pid, int) else "-"),
                    "barcode": bc_val,
                    "name": prod.get("name") or "-",
                    "unit": prod.get("unit") or "PCS",
                    "reg_price": reg_p,
                    "promo_price": promo_p,
                    "promo_name": p_name,
                    "promo_type": p_type,
                    "period": period_str,
                })

        return promo_items

    def _move_listbox_selection(self, direction):
        count = self.lb_results.size()
        if count == 0:
            return
        sel = self.lb_results.curselection()
        idx = sel[0] if sel else 0
        new_idx = max(0, idx - 1) if direction == "Up" else min(count - 1, idx + 1)
        self.lb_results.selection_clear(0, "end")
        self.lb_results.selection_set(new_idx)
        self.lb_results.activate(new_idx)
        self.lb_results.see(new_idx)

    def _update_tree_row_symbol(self, tree, row_id, is_checked):
        vals = list(tree.item(row_id, "values"))
        if vals:
            vals[0] = "[x]" if is_checked else "[ ]"
            tree.item(row_id, values=vals)

    def _toggle_tree_checked(self, tree, checked_map, row_id, update_cb):
        if not row_id:
            return
        try:
            pid = int(row_id)
        except (TypeError, ValueError):
            return
        checked_map[pid] = not checked_map.get(pid, False)
        self._update_tree_row_symbol(tree, row_id, checked_map[pid])
        update_cb()

    def _toggle_selected_tree_checked(self, tree, checked_map, update_cb):
        sel = tree.selection()
        if sel:
            self._toggle_tree_checked(tree, checked_map, sel[0], update_cb)

    def _set_all_tree_checked(self, tree, checked_map, state: bool, update_cb):
        for item_id in tree.get_children():
            try:
                pid = int(item_id)
            except (TypeError, ValueError):
                continue
            checked_map[pid] = state
            self._update_tree_row_symbol(tree, item_id, state)
        update_cb()


