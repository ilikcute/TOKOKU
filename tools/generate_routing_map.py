#!/usr/bin/env python3
"""
generate_routing_map.py — Peta Routing & Mapping Form TOKOKU (dibuat otomatis dari kode)

Menelusuri rantai lengkap:

    Menu Bar & Quick Action (desktop/navigation_registry.py)
      -> MainWindow.switch_to_tab / _open_*            (desktop/main_window.py)
      -> View / Dialog                                 (desktop/views/*.py)
      -> api_client.<method>                           (desktop/api_client.py)
      -> HTTP  /api/...                                (URL)
      -> fungsi router FastAPI                         (app/routers/*_router.py)
      -> tabel database                                (app/models.py)

Cara pakai (dari root proyek):

    python tools/generate_routing_map.py

Output:
    docs/ROUTING_MAP.md      -> dokumen Markdown (untuk di-commit / dibaca di editor)
    docs/routing_map.html    -> penjelajah interaktif (buka di browser, ada pencarian)

Skrip ini HANYA membaca kode (ast) — tidak menjalankan aplikasi dan tidak butuh
koneksi database. Jalankan ulang setiap kali menambah/mengubah form atau endpoint
supaya peta selalu sama dengan kode.
"""
import ast
import importlib
import json
import os
import re
import sys
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

STOP_METHODS = {"switch_to_tab", "_guard", "has_permission"}
# Kelas pembantu UI (bukan form) — tidak dihitung sebagai "form anak"
HELPER_FILES = {"desktop/views/button_helper.py", "desktop/views/pagination_helper.py", "desktop/views/modal_helper.py"}


def rd(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


def norm(path):
    path = path.split("?")[0]
    path = re.sub(r"\{[^}]*\}", "{}", path)
    return path.rstrip("/") or "/"


def const_str(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(v.value if isinstance(v, ast.Constant) else "{}" for v in node.values)
    return None


# =============================================================================
# 1. MODELS  (class -> nama tabel)
# =============================================================================
def load_models():
    tree = ast.parse(rd("app/models.py"))
    classes, tables = {}, {}
    for n in tree.body:
        if isinstance(n, ast.ClassDef):
            classes[n.name] = n.lineno
            for s in n.body:
                if isinstance(s, ast.Assign) and any(getattr(t, "id", None) == "__tablename__" for t in s.targets):
                    tables[n.name] = s.value.value
    return classes, tables


# =============================================================================
# 2. ROUTERS  (endpoint FastAPI)
# =============================================================================
def load_endpoints(model_classes, tables):
    endpoints = []
    rdir = os.path.join(ROOT, "app", "routers")
    for fname in sorted(os.listdir(rdir)):
        if not fname.endswith("_router.py"):
            continue
        rel = f"app/routers/{fname}"
        src = rd(rel)
        tree = ast.parse(src)
        prefix = ""
        for n in tree.body:
            if isinstance(n, ast.Assign) and isinstance(n.value, ast.Call) and getattr(n.value.func, "id", None) == "APIRouter":
                for kw in n.value.keywords:
                    if kw.arg == "prefix":
                        prefix = kw.value.value
        for n in tree.body:
            if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for d in n.decorator_list:
                if (isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute)
                        and d.func.attr in ("get", "post", "put", "delete", "patch")
                        and getattr(d.func.value, "id", None) == "router"):
                    sub = d.args[0].value if d.args else ""
                    defaults_src = " ".join(ast.get_source_segment(src, a) or "" for a in n.args.defaults)
                    mp = re.search(r"require_permission\((?:\[([^\]]*)\]|([\"'][^\"']+[\"']))\)", defaults_src)
                    mr = re.search(r"require_role\(\[([^\]]*)\]\)", defaults_src)
                    if mp:
                        raw = mp.group(1) if mp.group(1) is not None else mp.group(2)
                        roles = [x.strip().strip("\"'") for x in raw.split(",") if x.strip()]
                    elif mr:
                        roles = [x.strip().strip("\"'") for x in mr.group(1).split(",") if x.strip()]
                    elif "get_current_user_optional" in defaults_src:
                        roles = ["(opsional)"]
                    elif "get_current_user" in defaults_src:
                        roles = ["(semua login)"]
                    else:
                        roles = ["(publik)"]
                    # hanya isi fungsi (bukan tanda tangan) agar `current_user: User` tidak dihitung sebagai tabel
                    names = {x.id for st in n.body for x in ast.walk(st) if isinstance(x, ast.Name)}
                    used_models = sorted(tables.get(k, k) for k in model_classes if k in names)
                    endpoints.append(dict(
                        method=d.func.attr.upper(), path=prefix + sub, npath=norm(prefix + sub),
                        file=rel, func=n.name, line=n.lineno, roles=roles, tables=used_models,
                        doc=(ast.get_docstring(n) or "").split("\n")[0][:140],
                    ))
    return endpoints


# =============================================================================
# 3. API CLIENT  (method -> HTTP + path)
# =============================================================================
def load_api_methods():
    tree = ast.parse(rd("desktop/api_client.py"))
    methods, wrappers = {}, {}
    for c in tree.body:
        if isinstance(c, ast.ClassDef) and c.name == "APIClient":
            for fn in c.body:
                if not isinstance(fn, ast.FunctionDef):
                    continue
                for call in ast.walk(fn):
                    if (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
                            and call.func.attr == "request"
                            and getattr(call.func.value, "id", None) == "self" and len(call.args) >= 2):
                        mth, pth = const_str(call.args[0]), const_str(call.args[1])
                        if mth and pth and pth.startswith("/api"):
                            methods.setdefault(fn.name, []).append(
                                dict(method=mth.upper(), path=pth, npath=norm(pth), line=fn.lineno))
                # wrapper: method yang memanggil method api_client lain (mis. get_all_products)
                inner = {x.func.attr for x in ast.walk(fn)
                         if isinstance(x, ast.Call) and isinstance(x.func, ast.Attribute)
                         and getattr(x.func.value, "id", None) == "self"}
                wrappers[fn.name] = inner
    for name, inner in wrappers.items():
        if name not in methods:
            for other in inner:
                if other in methods:
                    methods.setdefault(name, []).extend(methods[other])
    return methods


# =============================================================================
# 4. DESKTOP CLASSES  (view / dialog)
# =============================================================================
def load_desktop_classes():
    files = ["desktop/main_window.py"] + [
        f"desktop/views/{f}" for f in sorted(os.listdir(os.path.join(ROOT, "desktop", "views")))
        if f.endswith(".py") and f != "__init__.py"
    ]
    classes, by_name = {}, defaultdict(list)
    for rel in files:
        src = rd(rel)
        tree = ast.parse(src)
        for n in tree.body:
            if isinstance(n, ast.ClassDef):
                key = f"{rel}::{n.name}"
                bases = [ast.unparse(b) for b in n.bases]
                api = {x.attr for x in ast.walk(n) if isinstance(x, ast.Attribute)
                       and isinstance(x.value, ast.Name) and x.value.id == "api_client"}
                defs = {x.name for x in n.body if isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef))}
                joined = " ".join(bases)
                if n.name == "MainWindow":
                    kind = "Window utama"
                elif "Frame" in joined:
                    kind = "View (halaman)"
                elif "Toplevel" in joined or "Modal" in joined or "Dialog" in joined:
                    kind = "Dialog / Modal"
                else:
                    kind = "Kelas lain"
                classes[key] = dict(key=key, file=rel, name=n.name, line=n.lineno, bases=bases, kind=kind,
                                    doc=(ast.get_docstring(n) or "").split("\n")[0][:130],
                                    api_own=api, defs=defs, node=n)
                by_name[n.name].append(key)
    # relasi "membuka" (instansiasi kelas lain)
    for key, c in classes.items():
        opens = set()
        for node in ast.walk(c["node"]):
            if isinstance(node, ast.Call):
                nm = node.func.id if isinstance(node.func, ast.Name) else (
                    node.func.attr if isinstance(node.func, ast.Attribute) else None)
                if nm in by_name and nm != c["name"] and nm != "MainWindow" and by_name[nm][0].rsplit("::", 1)[0] not in HELPER_FILES:
                    opens.add(by_name[nm][0])
        c["opens_own"] = opens
    return classes, by_name


def with_inheritance(classes, by_name):
    """Gabungkan api / opens / def dari kelas induk (mis. AccountingAPView <- AccountingLedgerView)."""
    def ancestors(key, seen=None):
        seen = seen or set()
        for b in classes[key]["bases"]:
            base_name = b.split(".")[-1]
            for bk in by_name.get(base_name, []):
                if bk not in seen and bk != key:
                    seen.add(bk)
                    ancestors(bk, seen)
        return seen
    for key, c in classes.items():
        anc = ancestors(key)
        c["ancestors"] = anc
        c["api"] = set(c["api_own"]).union(*[classes[a]["api_own"] for a in anc]) if anc else set(c["api_own"])
        c["opens"] = set(c["opens_own"]).union(*[classes[a]["opens_own"] for a in anc]) if anc else set(c["opens_own"])
        c["all_defs"] = set(c["defs"]).union(*[classes[a]["defs"] for a in anc]) if anc else set(c["defs"])


def descendants(classes, key, seen=None):
    seen = seen if seen is not None else set()
    for o in classes[key]["opens"]:
        if o not in seen:
            seen.add(o)
            descendants(classes, o, seen)
    return seen


# =============================================================================
# 5. MAIN WINDOW  (aksi menu -> dialog)
# =============================================================================
def load_main_window_actions(classes, by_name):
    mw = classes["desktop/main_window.py::MainWindow"]["node"]
    methods = {fn.name: fn for fn in mw.body if isinstance(fn, ast.FunctionDef)}
    direct, calls = {}, {}
    for name, fn in methods.items():
        ops, cs = set(), set()
        for node in ast.walk(fn):
            if isinstance(node, ast.Call):
                nm = node.func.id if isinstance(node.func, ast.Name) else (
                    node.func.attr if isinstance(node.func, ast.Attribute) else None)
                if nm in by_name and nm != "MainWindow" and by_name[nm][0].rsplit("::", 1)[0] not in HELPER_FILES:
                    ops.add(by_name[nm][0])
                # Tangkap kelas view yang diteruskan sebagai argumen ke open_standalone_report(..., ViewClass)
                if nm == "open_standalone_report":
                    for arg in list(node.args) + [kw.value for kw in node.keywords]:
                        if isinstance(arg, ast.Name) and arg.id in by_name and arg.id != "MainWindow":
                            if by_name[arg.id][0].rsplit("::", 1)[0] not in HELPER_FILES:
                                ops.add(by_name[arg.id][0])
                if isinstance(node.func, ast.Attribute) and getattr(node.func.value, "id", None) == "self":
                    if node.func.attr in methods and node.func.attr not in STOP_METHODS:
                        cs.add(node.func.attr)
        direct[name], calls[name] = ops, cs

    def closure(name, depth=0, seen=None):
        seen = seen or set()
        out = set(direct.get(name, set()))
        if depth < 3:
            for c in calls.get(name, ()):
                if c not in seen and c.startswith(("_open_", "_show_", "_do_", "_run_", "_toggle")):
                    seen.add(c)
                    out |= closure(c, depth + 1, seen)
        return out
    return {n: dict(line=methods[n].lineno, opens=sorted(direct[n]) or sorted(closure(n)),
                    reach=sorted(closure(n))) for n in methods}, set(methods)


# =============================================================================
# 6. RAKIT DATA
# =============================================================================
def build():
    model_classes, tables = load_models()
    endpoints = load_endpoints(model_classes, tables)
    ep_index = defaultdict(list)
    for i, e in enumerate(endpoints):
        e["id"] = i
        ep_index[(e["method"], e["npath"])].append(i)
    api_methods = load_api_methods()
    classes, by_name = load_desktop_classes()
    with_inheritance(classes, by_name)
    actions, mw_methods = load_main_window_actions(classes, by_name)

    nr = importlib.import_module("desktop.navigation_registry")
    FR, MC, SB = nr.FEATURE_REGISTRY, nr.MENU_CASCADES, nr.SIDEBAR_ORDER
    mw_src = rd("desktop/main_window.py")

    # endpoint yang dipanggil tiap kelas
    for c in classes.values():
        eps, apis = [], []
        for a in sorted(c["api"]):
            if a in api_methods:
                apis.append(a)
                for m in api_methods[a]:
                    for eid in ep_index.get((m["method"], m["npath"]), []):
                        if (eid, a) not in eps:
                            eps.append((eid, a))
        c["ep_pairs"] = eps
        c["api_used"] = apis

    callers = defaultdict(set)
    for key, c in classes.items():
        for eid, _ in c["ep_pairs"]:
            callers[eid].add(key)

    # kelas -> siapa yang membuka
    opened_by = defaultdict(set)
    for key, c in classes.items():
        for o in c["opens"]:
            opened_by[o].add(key)

    # fitur -> kelas target
    features = {}
    special_notes = {
        "cash_movement": ("shift", "Membuka dialog arus kas laci (ShiftView.open_cash_movement_dialog) pada sesi shift aktif."),
        "shift_open": ("shift", "Berpindah ke tab shift lalu memanggil ShiftView.open_shift_dialog()."),
        "shift_close": ("shift", "Membuka dialog tutup shift (ShiftView.open_close_shift_dialog) pada sesi shift aktif."),
        "report_sales_detail": ("report_sales", "Membuka ReportSalesView dalam mode Detail per Nota (initial_mode='details')."),
        "report_sales_items": ("report_sales", "Membuka ReportSalesView dalam mode Rekap per Produk/SKU (initial_mode='items')."),
        "report_tax": ("report_tax_recap", "Membuka jendela laporan mandiri ReportTaxRecapView."),
        "report_accounting_ap": ("accounting_ap", "Sama dengan tab accounting_ap (menu Keuangan)."),
        "report_accounting_ar": ("accounting_ar", "Sama dengan tab accounting_ar (menu Keuangan)."),
        "report_stock_overview": ("report_stock_overview", "Laporan gabungan Saldo & Posisi Stok, Kartu Riwayat Stok, dan Rekapitulasi Mutasi (LPPTK)."),
    }
    cat_of = {}
    for m in MC:
        for it in m["items"]:
            cat_of[it] = m["label"]
    for key, f in FR.items():
        roots, kind, note = [], "aksi", ""
        v = f.get("view")
        alias_key = special_notes.get(key, (None, ""))[0]
        if v:
            ck = v["module"].replace(".", "/") + ".py::" + v["class_name"]
            if ck in classes:
                roots.append(ck)
            kind = "tab"
        elif alias_key and alias_key in FR and FR[alias_key].get("view"):
            v2 = FR[alias_key]["view"]
            ck = v2["module"].replace(".", "/") + ".py::" + v2["class_name"]
            if ck in classes:
                roots.append(ck)
            kind = "tab"
        act = f.get("action") or (f.get("sidebar") or {}).get("action")
        if act and act in actions and not roots:
            roots = list(actions[act]["opens"])
            kind = "dialog" if roots else "aksi"
        if key in special_notes:
            note = special_notes[key][1]
        if f.get("sub_items"):
            kind = "submenu"
        features[key] = dict(
            key=key, title=f.get("title", key), icon=f.get("icon", ""), perm=f.get("perm"),
            category=cat_of.get(key, "Quick Action / lainnya" if f.get("sidebar") else "-"),
            tab=f.get("tab"), action=act, kind=kind, roots=roots, note=note,
            sidebar=(f.get("sidebar") or {}).get("title"), sidebar_order=(f.get("sidebar") or {}).get("order"),
            admin_only=bool(f.get("admin_only")),
        )
    return dict(model_classes=model_classes, tables=tables, endpoints=endpoints, api_methods=api_methods,
                classes=classes, by_name=by_name, features=features, MC=MC, SB=SB, FR=FR, actions=actions,
                mw_methods=mw_methods, mw_src=mw_src, callers=callers, opened_by=opened_by, ep_index=ep_index)


# =============================================================================
# 7. TEMUAN OTOMATIS (health check mapping)
# =============================================================================
def findings(D):
    out = []
    FR, classes, feats = D["FR"], D["classes"], D["features"]
    from app.permissions_registry import APP_MODULE_PERMISSIONS
    perm_keys = {p["key"] for p in APP_MODULE_PERMISSIONS}

    # a. permission key tidak terdaftar
    bad = sorted({(k, p) for k, f in FR.items() for p in (f.get("perm") or []) if p not in perm_keys})
    out.append(dict(level="ok" if not bad else "warn", title="Permission key di menu vs permissions_registry",
                    text="Semua permission key yang dipakai menu sudah terdaftar di app/permissions_registry.py." if not bad
                    else "Permission key dipakai menu tapi TIDAK ada di permissions_registry: " + ", ".join(f"{k}→{p}" for k, p in bad)))
    used = {p for f in FR.values() for p in (f.get("perm") or [])}
    unused = sorted(perm_keys - used)
    if unused:
        corpus = ""
        for base in ("desktop", "app"):
            for dp, _, fns in os.walk(os.path.join(ROOT, base)):
                for fn in fns:
                    if fn.endswith(".py") and fn not in ("permissions_registry.py", "navigation_registry.py"):
                        with open(os.path.join(dp, fn), encoding="utf-8", errors="ignore") as fh:
                            corpus += fh.read()
        nowhere = [p for p in unused if f'"{p}"' not in corpus and f"'{p}'" not in corpus]
        somewhere = [p for p in unused if p not in nowhere]
        if nowhere:
            out.append(dict(level="info", title="Permission terdaftar tapi tidak dipakai di mana pun",
                            text=", ".join(nowhere) + " — muncul sebagai centang di form Hak Akses, tetapi tidak dicek oleh menu, view, maupun backend. "
                                 "Mencentang/tidak mencentangnya tidak berpengaruh apa pun."))
        if somewhere:
            out.append(dict(level="info", title="Permission tidak dipakai menu, tapi dicek langsung di kode",
                            text=", ".join(somewhere) + " — bukan lewat FEATURE_REGISTRY (mis. dicek di dalam view)."))

    # b. aksi menu yang tidak punya handler
    missing = []
    for k, f in FR.items():
        for a in [f.get("action"), (f.get("sidebar") or {}).get("action")]:
            if a and a not in D["mw_methods"] and a not in FR and f'"{a}"' not in D["mw_src"]:
                missing.append(f"{k}→{a}")
    out.append(dict(level="ok" if not missing else "bad", title="Aksi menu tanpa handler di MainWindow",
                    text="Semua 'action' di FEATURE_REGISTRY punya handler (method atau cabang if/elif di MainWindow)." if not missing
                    else "Tidak ditemukan handler untuk: " + ", ".join(missing)))

    # c. loader registry tidak dipakai
    mism = []
    hard = {"pos": "load_catalog", "shift": "refresh_shift_ui", "procurement": "load_all_data"}
    for k, f in FR.items():
        v = f.get("view")
        if not v:
            continue
        ck = v["module"].replace(".", "/") + ".py::" + v["class_name"]
        if ck not in classes:
            continue
        real = hard.get(k, "load_data")
        registry_loader = v.get("loader", "load_data")
        c = classes[ck]
        has_real = real in c["all_defs"]
        if registry_loader != real or not has_real:
            mism.append((k, registry_loader, real, has_real, c["name"]))
    if mism:
        lines = []
        for k, rl, real, has_real, cname in mism:
            if has_real:
                lines.append(f"`{k}`: registry menulis loader `{rl}`, padahal yang dipanggil `switch_to_tab` = `{real}` ({cname}.{real})")
            else:
                lines.append(f"`{k}`: {cname} tidak punya method `{real}()`, jadi tidak ada auto-refresh saat tab dibuka ulang "
                             f"(data hanya dimuat dari __init__ / tombol Refresh)")
        out.append(dict(level="warn", title="Field 'loader' di FEATURE_REGISTRY tidak dipakai",
                        text="Field ini hanya disalin ke TAB_DEFINITIONS dan tidak pernah dipanggil. Yang menentukan adalah if/elif di MainWindow.switch_to_tab "
                             "(pos→load_catalog, shift→refresh_shift_ui, procurement→load_all_data, lainnya→load_data bila ada).",
                        items=lines))

    # d. endpoint backend yang tidak dipanggil desktop
    unc = [e for e in D["endpoints"] if not D["callers"].get(e["id"]) and not any(
        e["method"] == m["method"] and e["npath"] == m["npath"] for ms in D["api_methods"].values() for m in ms)]
    if unc:
        out.append(dict(level="info", title=f"{len(unc)} endpoint backend tidak dipanggil oleh desktop/api_client.py",
                        text="Bukan error. Endpoint mobile (/api/inventory/mobile/opname, /api/accounting/fixed-assets/opname/mobile, QR code, & auth token) melayani web/integrasi; sisanya cadangan/legacy.",
                        items=[f"{e['method']} {e['path']} → {e['file'].split('/')[-1]}:{e['line']} {e['func']}()" for e in unc]))

    # e. method api_client yang tidak punya endpoint backend
    ep_index = D["ep_index"]
    dead = [(a, m) for a, ms in D["api_methods"].items() for m in ms if (m["method"], m["npath"]) not in ep_index]
    out.append(dict(level="ok" if not dead else "bad", title="Method api_client tanpa endpoint di backend",
                    text=f"Semua {len(D['api_methods'])} method api_client cocok dengan endpoint di app/routers/ (tidak ada 404 karena salah path)." if not dead
                    else "Method api_client berikut memanggil path yang tidak ada di backend: " + ", ".join(f"{a}→{m['method']} {m['path']}" for a, m in dead)))

    # f. dialog lama yang tidak terpakai di MainWindow
    reg_actions = {f.get("action") for f in FR.values()} | {(f.get("sidebar") or {}).get("action") for f in FR.values()}
    orphan = [n for n in D["actions"] if re.match(r"_open_.*_(dialog|modal)$", n) and n not in reg_actions
              and not re.search(r"self\.%s\b" % n, D["mw_src"].replace(f"def {n}", ""))]
    if orphan:
        out.append(dict(level="info", title="Method dialog di MainWindow yang tidak dipanggil siapa pun",
                        text="Kemungkinan sisa kode lama (fitur sudah dipindah jadi tab/view sendiri). Aman dihapus setelah dicek.",
                        items=[f"MainWindow.{n}() — main_window.py:{D['actions'][n]['line']}" for n in orphan]))

    # g. fitur tanpa target form
    return out


# =============================================================================
# 8. OUTPUT: STRUKTUR JSON KOMPAK (untuk HTML) & MARKDOWN
# =============================================================================
def compact(D):
    classes, endpoints = D["classes"], D["endpoints"]
    cls_out = {}
    for key, c in classes.items():
        cls_out[key] = dict(
            name=c["name"], file=c["file"], line=c["line"], kind=c["kind"], doc=c["doc"], bases=c["bases"],
            opens=sorted(c["opens"]), opened_by=sorted(D["opened_by"].get(key, [])),
            api=c["api_used"], eps=[[eid, a] for eid, a in c["ep_pairs"]],
        )
    ep_out = []
    for e in endpoints:
        ep_out.append(dict(id=e["id"], method=e["method"], path=e["path"], file=e["file"], func=e["func"], line=e["line"],
                           roles=e["roles"], tables=e["tables"], doc=e["doc"],
                           callers=sorted(D["callers"].get(e["id"], []))))
    feats = {}
    for k, f in D["features"].items():
        # semua kelas turunan (form anak) dari root
        all_cls, eids = [], []
        seen = set()
        for r in f["roots"]:
            for ck in [r] + sorted(descendants(classes, r)):
                if ck not in seen:
                    seen.add(ck)
                    all_cls.append(ck)
        for ck in all_cls:
            for eid, a in classes[ck]["ep_pairs"]:
                if eid not in eids:
                    eids.append(eid)
        feats[k] = dict(f, all_classes=all_cls, ep_ids=eids)
    return dict(
        features=feats,
        menus=[dict(label=m["label"], items=m["items"]) for m in D["MC"]],
        sidebar=D["SB"], classes=cls_out, endpoints=ep_out,
        findings=findings(D),
        stats=dict(features=len(D["features"]), classes=len(classes), endpoints=len(endpoints),
                   api_methods=len(D["api_methods"]), routers=len({e["file"] for e in endpoints}),
                   tables=len(D["tables"])),
    )


def md_escape(s):
    return str(s).replace("|", "\\|")


def ep_line(e):
    return f"`{e['method']} {e['path']}`"


def to_markdown(J):
    L = []
    A = L.append
    S = J["stats"]
    F, C, E = J["features"], J["classes"], J["endpoints"]
    A("# ROUTING_MAP.md — Peta Routing & Mapping Form TOKOKU\n")
    A("> **Dibuat otomatis** oleh `tools/generate_routing_map.py` langsung dari kode. Jangan edit manual — jalankan ulang skripnya setelah mengubah form/endpoint.\n")
    A(f"**Ringkasan:** {S['features']} fitur menu · {S['classes']} kelas form/view · {S['api_methods']} method `api_client` · {S['endpoints']} endpoint di {S['routers']} router · {S['tables']} model tabel.\n")
    A("## 0. Alur satu klik\n")
    A("```")
    A("Menu / Quick Action   desktop/navigation_registry.py   FEATURE_REGISTRY  (judul, izin, target)")
    A("   │  klik")
    A("   ▼")
    A("MainWindow            desktop/main_window.py           switch_to_tab(tab) / _open_*_dialog()")
    A("   │  cek izin (has_permission) → buat view (LazyViewRegistry) → panggil load_data()")
    A("   ▼")
    A("View / Dialog         desktop/views/<nama>_view.py     class ...View / ...Dialog")
    A("   │  run_in_background(lambda: api_client.xxx(...))")
    A("   ▼")
    A("api_client            desktop/api_client.py            def xxx(): self.request('GET','/api/...')")
    A("   │  HTTP + Bearer token (JWT)")
    A("   ▼")
    A("Router FastAPI        app/routers/<domain>_router.py   @router.get('/...')  def fungsi()")
    A("   │  require_permission(...) → cek izin granular RBAC")
    A("   ▼")
    A("Model / Tabel         app/models.py                    class Xxx(Base): __tablename__ = '...'")
    A("```\n")
    A("**Sinkronisasi Hak Akses (RBAC Granular Terpadu):**\n")
    A("1. *Desktop* memakai **permission key** (`perm` di `FEATURE_REGISTRY`, daftar di `app/permissions_registry.py`) → menentukan menu & form mana yang tampil / aktif.")
    A("2. *Backend* menegakkan **permission key** yang sama lewat `require_permission(...)` di tiap endpoint (Role Admin otomatis memiliki hak akses penuh). Pengguna dan role kustom yang dikonfigurasi melalui modul Hak Akses Desktop langsung berlaku secara granular di backend API.\n")

    # ---- 1. per menu
    A("## 1. Peta per menu (Menu bar & Quick Action Launcher)\n")
    A("Kolom **Form utama** = kelas yang dibuka; **Form anak** = dialog/modal yang dibuka dari dalamnya; **Endpoint** = jumlah endpoint unik yang bisa dipanggil dari form utama + form anak.\n")

    def cls_ref(ck):
        c = C[ck]
        return f"`{c['file'].replace('desktop/', '')}:{c['line']}` **{c['name']}**"

    for m in J["menus"]:
        A(f"### {m['label']}\n")
        A("| Menu | Izin (perm) | Form utama | Form anak | Endpoint | Catatan |")
        A("|---|---|---|---|---|---|")
        for k in m["items"]:
            f = F[k]
            roots = [cls_ref(r) for r in f["roots"]] or ["— (aksi langsung, tanpa form)" if f["kind"] == "aksi" else "—"]
            kids = [C[c]["name"] for c in f["all_classes"] if c not in f["roots"]]
            perm = ", ".join(f"`{p}`" for p in (f["perm"] or [])) or "_bebas_"
            note = f["note"]
            if f["kind"] == "submenu":
                note = "Sub-menu tema tampilan."
            if f["admin_only"]:
                note = (note + " " if note else "") + "Khusus Admin."
            A(f"| {f['icon']} {md_escape(f['title'])} <br>`{k}` | {perm} | {'<br>'.join(roots)} | {md_escape(', '.join(kids)) or '—'} | {len(f['ep_ids']) or '—'} | {md_escape(note)} |")
        A("")
    A(f"### Shortcut Quick Action Dashboard ({len(J['sidebar'])} Aturan Hak Akses Cepat)\n")
    A(f"> Catatan: Sidebar navigasi fisik ditiadakan (Zero-Sidebar Reflow). {len(J['sidebar'])} entri ini menjadi pintasan cepat (Quick Action) di Dashboard utama serta Single Source of Truth penguncian RBAC pintasan.\n")
    A("| # | Pintasan Quick Action | Fitur | Tujuan |")
    A("|---|---|---|---|")
    for i, k in enumerate(J["sidebar"], 1):
        f = F[k]
        tgt = ", ".join(C[r]["name"] for r in f["roots"]) or f["action"] or "-"
        A(f"| {i} | {md_escape(f['sidebar'] or f['title'])} | `{k}` | {md_escape(tgt)} {('— ' + md_escape(f['note'])) if f['note'] else ''} |")
    A("")

    # ---- 2. per form
    A("## 2. Katalog form / view (per kelas)\n")
    A("Setiap form: lokasi file, siapa yang membuka, form anak yang dibuka, dan endpoint yang dipanggil (dari `api_client`).\n")
    by_file = defaultdict(list)
    for ck, c in C.items():
        by_file[c["file"]].append(ck)
    for fname in sorted(by_file):
        A(f"### `{fname}`\n")
        for ck in sorted(by_file[fname], key=lambda x: C[x]["line"]):
            c = C[ck]
            A(f"**{c['name']}** — {c['kind']} · baris {c['line']}" + (f" · turunan dari `{', '.join(c['bases'])}`" if c["bases"] else ""))
            if c["doc"]:
                A(f"_{md_escape(c['doc'])}_")
            if c["opened_by"]:
                A(f"- Dibuka dari: {', '.join('`' + C[o]['name'] + '`' for o in c['opened_by'])}")
            if c["opens"]:
                A(f"- Membuka: {', '.join('`' + C[o]['name'] + '`' for o in c['opens'])}")
            if c["eps"]:
                A("")
                A("| api_client | Endpoint | Fungsi router | Role | Tabel |")
                A("|---|---|---|---|---|")
                for eid, a in c["eps"]:
                    e = E[eid]
                    A(f"| `{a}()` | {ep_line(e)} | `{e['file'].split('/')[-1]}:{e['line']}` {e['func']}() | {md_escape(', '.join(e['roles']))} | {md_escape(', '.join(e['tables'])) or '—'} |")
            A("")

    # ---- 3. per endpoint
    A("## 3. Katalog endpoint (kebalikan: endpoint → form yang memakainya)\n")
    A("Gunakan ini sebelum mengubah endpoint: kolom **Dipakai oleh** menunjukkan form yang akan terpengaruh. "
      "Kolom **Tabel** = model yang disebut langsung di fungsi router (logika di service/helper tidak ditelusuri).\n")
    by_router = defaultdict(list)
    for e in E:
        by_router[e["file"]].append(e)
    for rf in sorted(by_router):
        A(f"### `{rf}`\n")
        A("| Endpoint | Fungsi | Role | Tabel | Dipakai oleh |")
        A("|---|---|---|---|---|")
        for e in by_router[rf]:
            users = ", ".join(sorted({C[c]["name"] for c in e["callers"]})) or "— (tidak dipanggil desktop)"
            A(f"| {ep_line(e)} | `{e['func']}()` :{e['line']} | {md_escape(', '.join(e['roles']))} | {md_escape(', '.join(e['tables'])) or '—'} | {md_escape(users)} |")
        A("")

    # ---- 4. temuan
    A("## 4. Temuan pemeriksaan otomatis\n")
    icon = dict(ok="✅", warn="⚠️", bad="❌", info="ℹ️")
    for f in J["findings"]:
        A(f"- {icon[f['level']]} **{f['title']}** — {f['text']}")
        for it in f.get("items", []):
            A(f"    - {it}")
    A("")

    # ---- 5. checklist
    A("## 5. Checklist menambah form / menu baru\n")
    A("1. **Izin** — tambah entri di `app/permissions_registry.py` (`APP_MODULE_PERMISSIONS`) supaya muncul di form Hak Akses.")
    A("2. **Registry** — tambah fitur di `FEATURE_REGISTRY` (`desktop/navigation_registry.py`): `perm`, `tab`, `view{module,class_name}` atau `action`.")
    A("3. **Menu** — daftarkan key-nya di `MENU_CASCADES` (menu bar) dan/atau `SIDEBAR_ORDER` + blok `sidebar` (pintasan Quick Action Dashboard).")
    A("4. **View** — buat kelas di `desktop/views/xxx_view.py` (perlu method `load_data()` agar otomatis refresh saat tab dibuka).")
    A("5. **api_client** — tambah method di `desktop/api_client.py` (`self.request(METHOD, '/api/...')`).")
    A("6. **Router** — tambah endpoint di `app/routers/xxx_router.py` (+ `include_router` di `main.py` bila router baru) dan atur `require_permission(...)`.")
    A("7. **Model** — bila butuh tabel baru: `app/models.py` + `MigrationStep` idempoten di `app/migrations.py`.")
    A("8. **Verifikasi** — jalankan `pytest tests/test_feature_registry_single_source_of_truth.py` lalu `python tools/generate_routing_map.py` dan cek bagian Temuan.")
    A("")
    return "\n".join(L)


HTML_TEMPLATE = r"""<!doctype html>
<html lang="id">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>TOKOKU — Peta Routing & Form</title>
<style>
:root{--bg:#f6f7f9;--card:#ffffff;--fg:#1c2430;--muted:#5d6b7c;--border:#dde2e9;--accent:#0f766e;--accent-soft:#e0f2ef;--warn:#b45309;--warn-soft:#fef3e2;--bad:#b91c1c;--bad-soft:#fdecec;--ok:#15803d;--ok-soft:#e6f5ec;--info:#1d4ed8;--info-soft:#e8effd;--code:#f0f2f5;--get:#15803d;--post:#1d4ed8;--put:#b45309;--del:#b91c1c}
@media (prefers-color-scheme: dark){:root:not([data-theme="light"]){--bg:#0f141a;--card:#171e27;--fg:#e6ebf1;--muted:#93a1b3;--border:#2a3441;--accent:#2dd4bf;--accent-soft:#12302d;--warn:#fbbf24;--warn-soft:#33270f;--bad:#f87171;--bad-soft:#3a1717;--ok:#4ade80;--ok-soft:#12291a;--info:#7aa2ff;--info-soft:#172038;--code:#1f2833;--get:#4ade80;--post:#7aa2ff;--put:#fbbf24;--del:#f87171}}
:root[data-theme="dark"]{--bg:#0f141a;--card:#171e27;--fg:#e6ebf1;--muted:#93a1b3;--border:#2a3441;--accent:#2dd4bf;--accent-soft:#12302d;--warn:#fbbf24;--warn-soft:#33270f;--bad:#f87171;--bad-soft:#3a1717;--ok:#4ade80;--ok-soft:#12291a;--info:#7aa2ff;--info-soft:#172038;--code:#1f2833;--get:#4ade80;--post:#7aa2ff;--put:#fbbf24;--del:#f87171}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
header{padding:20px 20px 8px;max-width:1200px;margin:0 auto}
h1{margin:0 0 4px;font-size:22px}
.sub{color:var(--muted);margin:0 0 14px}
.stats{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:14px}
.chip{background:var(--card);border:1px solid var(--border);border-radius:999px;padding:3px 12px;font-size:12px;color:var(--muted)}
.chip b{color:var(--fg)}
main{max-width:1200px;margin:0 auto;padding:0 20px 60px}
.flow{display:flex;flex-wrap:wrap;gap:6px;align-items:stretch;margin:6px 0 10px}
.step{flex:1 1 150px;background:var(--card);border:1px solid var(--border);border-radius:10px;padding:8px 10px;min-width:150px}
.step .t{font-weight:600;font-size:12px;color:var(--accent);text-transform:uppercase;letter-spacing:.03em}
.step .p{font-family:ui-monospace,Consolas,monospace;font-size:11.5px;color:var(--muted);word-break:break-all}
.step .d{font-size:12.5px;margin-top:2px}
.arrow{align-self:center;color:var(--muted)}
.note{background:var(--info-soft);border:1px solid var(--border);border-radius:10px;padding:8px 12px;font-size:13px;margin:8px 0 14px}
.tabs{display:flex;gap:4px;border-bottom:1px solid var(--border);margin:14px 0;flex-wrap:wrap}
.tab{background:none;border:0;color:var(--muted);padding:8px 14px;cursor:pointer;font:inherit;border-bottom:2px solid transparent}
.tab.active{color:var(--accent);border-bottom-color:var(--accent);font-weight:600}
.search{width:100%;padding:9px 12px;border:1px solid var(--border);border-radius:8px;background:var(--card);color:var(--fg);font:inherit;margin-bottom:12px}
.group{margin-bottom:14px}
.group>h2{font-size:13px;text-transform:uppercase;letter-spacing:.04em;color:var(--muted);margin:16px 0 6px}
details{background:var(--card);border:1px solid var(--border);border-radius:10px;margin-bottom:6px}
summary{cursor:pointer;padding:9px 12px;display:flex;flex-wrap:wrap;gap:8px;align-items:center;list-style:none}
summary::-webkit-details-marker{display:none}
summary::before{content:"▸";color:var(--muted);font-size:11px;width:10px}
details[open]>summary::before{content:"▾"}
.ttl{font-weight:600}
.key{font-family:ui-monospace,Consolas,monospace;font-size:11.5px;color:var(--muted)}
.badge{font-size:11px;border-radius:6px;padding:1px 7px;background:var(--accent-soft);color:var(--accent);white-space:nowrap}
.badge.k{background:var(--code);color:var(--muted)}
.badge.warn{background:var(--warn-soft);color:var(--warn)}
.body{padding:2px 14px 12px;border-top:1px solid var(--border)}
.sec{margin-top:10px}
.sec h4{margin:0 0 4px;font-size:12px;color:var(--muted);text-transform:uppercase;letter-spacing:.03em}
code,.mono{font-family:ui-monospace,Consolas,monospace;font-size:12px;background:var(--code);padding:1px 5px;border-radius:4px}
.tree{margin:0;padding-left:18px}
.tree li{margin:2px 0}
.scroll{overflow-x:auto}
td.mono{background:none;font-family:ui-monospace,Consolas,monospace;font-size:12px}
table{border-collapse:collapse;width:100%;font-size:12.5px}
th,td{text-align:left;padding:5px 8px;border-bottom:1px solid var(--border);vertical-align:top}
th{color:var(--muted);font-weight:600;font-size:11.5px;white-space:nowrap}
.m{font-weight:700;font-size:11px;padding:1px 6px;border-radius:5px;background:var(--code)}
.m.GET{color:var(--get)}.m.POST{color:var(--post)}.m.PUT{color:var(--put)}.m.DELETE{color:var(--del)}
.f{padding:10px 12px;border:1px solid var(--border);border-radius:10px;background:var(--card);margin-bottom:8px}
.f.ok{background:var(--ok-soft)}.f.warn{background:var(--warn-soft)}.f.bad{background:var(--bad-soft)}.f.info{background:var(--info-soft)}
.f .h{font-weight:600}
.f ul{margin:6px 0 0;padding-left:18px}
.trace{counter-reset:s;list-style:none;padding:0;margin:8px 0}
.trace li{counter-increment:s;background:var(--card);border:1px solid var(--border);border-radius:10px;padding:8px 12px 8px 40px;margin-bottom:6px;position:relative}
.trace li::before{content:counter(s);position:absolute;left:12px;top:8px;width:20px;height:20px;border-radius:50%;background:var(--accent);color:var(--bg);text-align:center;font-size:12px;font-weight:700;line-height:20px}
.link{color:var(--accent);cursor:pointer;text-decoration:underline dotted}
.empty{color:var(--muted);padding:20px;text-align:center}
.tt{position:fixed;right:14px;top:12px}
.tt button{background:var(--card);color:var(--muted);border:1px solid var(--border);border-radius:8px;padding:4px 10px;cursor:pointer;font:inherit;font-size:12px}
</style>
</head>
<body>
<div class="tt"><button id="theme" type="button">Tema</button></div>
<header>
  <h1>TOKOKU — Peta Routing &amp; Form</h1>
  <p class="sub">Dibuat otomatis dari kode. Klik menu untuk melihat form, file, dan endpoint yang terhubung.</p>
  <div class="stats" id="stats"></div>
  <div class="flow" id="flow"></div>
  <div class="note"><b>RBAC Granular Terpadu:</b> Menu di desktop dikunci oleh <i>permission key</i> (<span class="mono">navigation_registry.py</span>), dan backend menegakkan hak akses dengan <i>permission key</i> yang sama lewat <span class="mono">require_permission(...)</span> (Admin otomatis memiliki akses penuh).</div>
</header>
<main>
  <div class="tabs" id="tabs"></div>
  <input class="search" id="q" type="search" aria-label="Cari menu, form, file, endpoint, atau tabel" placeholder="Cari menu, form, file, endpoint, tabel…" autocomplete="off">
  <div id="view"></div>
</main>
<script>
const DATA = __DATA__;
const $ = (s, r=document) => r.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const C = DATA.classes, E = DATA.endpoints, F = DATA.features;
let tab = "menu", q = "";

// header
$("#stats").innerHTML = [["fitur menu", DATA.stats.features],["form/kelas", DATA.stats.classes],["method api_client", DATA.stats.api_methods],["endpoint", DATA.stats.endpoints],["router", DATA.stats.routers],["tabel", DATA.stats.tables]]
  .map(([l,v]) => `<span class="chip"><b>${v}</b> ${l}</span>`).join("");
const flow = [
  ["Menu / Quick Action","desktop/navigation_registry.py","FEATURE_REGISTRY: judul, izin, target"],
  ["MainWindow","desktop/main_window.py","switch_to_tab() / _open_*_dialog()"],
  ["View / Dialog","desktop/views/*.py","kelas …View / …Dialog"],
  ["api_client","desktop/api_client.py","self.request(METHOD, '/api/…')"],
  ["Router FastAPI","app/routers/*_router.py","@router.get/post… + require_permission"],
  ["Model / Tabel","app/models.py","class … __tablename__"]
];
$("#flow").innerHTML = flow.map((s,i) => `<div class="step"><div class="t">${s[0]}</div><div class="p">${s[1]}</div><div class="d">${s[2]}</div></div>` + (i<flow.length-1?'<div class="arrow">→</div>':'')).join("");

const TABS = [["menu","Per Menu"],["form","Per Form"],["endpoint","Per Endpoint"],["temuan","Temuan"],["bug","Alur: user baru"]];
function renderTabs(){ $("#tabs").innerHTML = TABS.map(([k,l]) => `<button class="tab ${tab===k?'active':''}" data-k="${k}" type="button">${l}${k==='temuan'?` (${DATA.findings.filter(f=>f.level!=='ok').length})`:''}</button>`).join(""); 
  document.querySelectorAll(".tab").forEach(b => b.onclick = () => { tab = b.dataset.k; $("#q").style.display = (tab==="bug"||tab==="temuan")?"none":""; render(); }); }
const loc = c => `${esc(c.file)}:${c.line}`;
const meth = m => `<span class="m ${m}">${m}</span>`;
function epTable(ids, pairs){
  if(!ids.length) return '<div class="key">Tidak memanggil endpoint.</div>';
  const via = {}; (pairs||[]).forEach(([id,a]) => { (via[id] = via[id] || []).push(a); });
  return `<div class="scroll"><table><thead><tr><th></th><th>Endpoint</th><th>api_client</th><th>Fungsi router</th><th>Role</th><th>Tabel</th></tr></thead><tbody>` +
   ids.map(id => { const e = E[id]; return `<tr><td>${meth(e.method)}</td><td><code>${esc(e.path)}</code></td><td>${(via[id]||[]).map(a=>`<code>${esc(a)}()</code>`).join(" ")}</td><td class="mono">${esc(e.file.split("/").pop())}:${e.line} ${esc(e.func)}()</td><td>${esc(e.roles.join(", "))}</td><td>${esc(e.tables.join(", "))||"—"}</td></tr>`; }).join("") + `</tbody></table></div>`;
}
function classLink(k){ const c = C[k]; return `<button type="button" class="link" style="background:none;border:0;padding:0;font:inherit;" data-goto="${esc(k)}">${esc(c.name)}</button>`; }
function match(text){ return !q || text.toLowerCase().includes(q); }

function renderMenu(){
  let html = "", any = false;
  const groups = DATA.menus.map(m => [m.label, m.items]);
  groups.push(["Quick Action Launcher (Dashboard)", DATA.sidebar]);
  for(const [label, items] of groups){
    let inner = "";
    for(const k of items){
      const f = F[k];
      const hay = [k, f.title, f.perm && f.perm.join(" "), f.roots.map(r=>C[r].name+" "+C[r].file).join(" "), f.all_classes.map(r=>C[r].name).join(" "), f.ep_ids.map(i=>E[i].path).join(" ")].join(" ");
      if(!match(hay)) continue; any = true;
      const roots = f.roots.map(r => C[r]);
      const kids = f.all_classes.filter(c => !f.roots.includes(c));
      inner += `<details><summary><span>${esc(f.icon)}</span><span class="ttl">${esc(f.sidebar && (label.startsWith("Sidebar") || label.includes("Quick Action")) ? f.sidebar : f.title)}</span><span class="key">${esc(k)}</span>
        <span class="badge">${f.kind}</span>${f.ep_ids.length?`<span class="badge k">${f.ep_ids.length} endpoint</span>`:""}${f.admin_only?'<span class="badge warn">khusus Admin</span>':""}</summary>
        <div class="body">
          <div class="sec"><h4>Izin (perm)</h4>${(f.perm||[]).length ? f.perm.map(p=>`<code>${esc(p)}</code>`).join(" ") : "bebas (semua login)"}</div>
          ${f.note?`<div class="sec"><h4>Catatan</h4>${esc(f.note)}</div>`:""}
          <div class="sec"><h4>Dibuka lewat</h4>${f.tab?`tab <code>${esc(f.tab)}</code> → <code>MainWindow.switch_to_tab("${esc(f.tab)}")</code>`:""}${f.action?` aksi <code>${esc(f.action)}</code>`:""}${!f.tab&&!f.action?"—":""}</div>
          <div class="sec"><h4>Form utama</h4>${roots.length?`<ul class="tree">${roots.map(c=>`<li><b>${esc(c.name)}</b> <span class="key">${loc(c)}</span></li>`).join("")}</ul>`:"— (aksi langsung, tanpa form)"}</div>
          ${kids.length?`<div class="sec"><h4>Form anak (dibuka dari dalamnya)</h4><ul class="tree">${kids.map(k2=>`<li>${classLink(k2)} <span class="key">${loc(C[k2])}</span></li>`).join("")}</ul></div>`:""}
          <div class="sec"><h4>Endpoint yang bisa dipanggil</h4>${epTable(f.ep_ids, f.all_classes.flatMap(c=>C[c].eps))}</div>
        </div></details>`;
    }
    if(inner) html += `<div class="group"><h2>${esc(label)}</h2>${inner}</div>`;
  }
  return any ? html : '<div class="empty">Tidak ada hasil.</div>';
}
function renderForm(){
  const byFile = {};
  Object.entries(C).forEach(([k,c]) => { (byFile[c.file] = byFile[c.file] || []).push(k); });
  let html = "", any = false;
  for(const file of Object.keys(byFile).sort()){
    let inner = "";
    for(const k of byFile[file].sort((a,b)=>C[a].line-C[b].line)){
      const c = C[k];
      const hay = [c.name,c.file,c.doc,c.api.join(" "),c.eps.map(([i])=>E[i].path).join(" ")].join(" ");
      if(!match(hay)) continue; any = true;
      inner += `<details id="cls-${esc(k)}"><summary><span class="ttl">${esc(c.name)}</span><span class="badge">${esc(c.kind)}</span><span class="key">:${c.line}</span>${c.eps.length?`<span class="badge k">${c.eps.length} endpoint</span>`:""}</summary>
        <div class="body">
          ${c.doc?`<div class="sec">${esc(c.doc)}</div>`:""}
          ${c.bases.length?`<div class="sec"><h4>Turunan dari</h4><code>${esc(c.bases.join(", "))}</code></div>`:""}
          ${c.opened_by.length?`<div class="sec"><h4>Dibuka dari</h4>${c.opened_by.map(classLink).join(", ")}</div>`:""}
          ${c.opens.length?`<div class="sec"><h4>Membuka</h4>${c.opens.map(classLink).join(", ")}</div>`:""}
          <div class="sec"><h4>Endpoint</h4>${epTable(c.eps.map(p=>p[0]).filter((v,i,a)=>a.indexOf(v)===i), c.eps)}</div>
        </div></details>`;
    }
    if(inner) html += `<div class="group"><h2>${esc(file)}</h2>${inner}</div>`;
  }
  return any ? html : '<div class="empty">Tidak ada hasil.</div>';
}
function renderEndpoint(){
  const byFile = {};
  E.forEach(e => { (byFile[e.file] = byFile[e.file] || []).push(e); });
  let html = "", any = false;
  for(const file of Object.keys(byFile).sort()){
    const rows = byFile[file].filter(e => match([e.path,e.func,e.file,e.tables.join(" "),e.roles.join(" "),e.callers.map(c=>C[c].name).join(" ")].join(" ")));
    if(!rows.length) continue; any = true;
    html += `<div class="group"><h2>${esc(file)}</h2><div class="scroll"><table><thead><tr><th></th><th>Endpoint</th><th>Fungsi</th><th>Role</th><th>Tabel</th><th>Dipakai oleh form</th></tr></thead><tbody>` +
      rows.map(e => `<tr><td>${meth(e.method)}</td><td><code>${esc(e.path)}</code></td><td class="mono">${esc(e.func)}():${e.line}</td><td>${esc(e.roles.join(", "))}</td><td>${esc(e.tables.join(", "))||"—"}</td><td>${e.callers.length?e.callers.map(classLink).join(", "):'<span class="key">tidak dipanggil desktop</span>'}</td></tr>`).join("") + `</tbody></table></div></div>`;
  }
  return any ? html : '<div class="empty">Tidak ada hasil.</div>';
}
function renderTemuan(){
  const icon = {ok:"✅",warn:"⚠️",bad:"❌",info:"ℹ️"};
  return DATA.findings.map(f => `<div class="f ${f.level}"><div class="h">${icon[f.level]} ${esc(f.title)}</div><div>${esc(f.text)}</div>${(f.items||[]).length?`<ul>${f.items.map(i=>`<li>${esc(i).replace(/`([^`]+)`/g,"<code>$1</code>")}</li>`).join("")}</ul>`:""}</div>`).join("");
}
function renderBug(){
  const g = (name) => Object.entries(C).find(([k,c]) => c.name===name);
  const ep = (m,p) => E.find(e => e.method===m && e.path===p);
  const rb = g("RBACDialog")[1], uf = g("UserFormDialog")[1];
  const post = ep("POST","/api/auth/users"), get = ep("GET","/api/auth/users");
  return `<p class="sub">Studi kasus (dianalisis 19 Sep 2026): user baru berhasil didaftarkan tetapi tidak tampil di daftar. Nama file, nomor baris, endpoint, dan role diambil otomatis dari kode; penjelasan perilaku ditulis dari pembacaan kode saat itu.</p>
  <ol class="trace">
    <li><b>Menu:</b> Pengaturan → <i>Hak Akses &amp; Pengguna</i> — fitur <code>settings_rbac</code>, izin <code>settings_rbac</code>, aksi <code>MainWindow._open_rbac_dialog()</code>.</li>
    <li><b>Form utama:</b> <code>RBACDialog</code> <span class="key">${loc(rb)}</span> — tab "Daftar Pengguna Sistem", tabel <code>tree_users</code> dengan paginasi 15 baris/halaman. Memuat data lewat <code>_load_initial_data()</code> dan <code>_load_users()</code> → <code>api_client.get_users()</code>.</li>
    <li><b>Form anak:</b> <code>UserFormDialog</code> <span class="key">${loc(uf)}</span> — tombol "Simpan Pengguna" → <code>_do_save()</code> → <code>api_client.create_user(payload)</code>. Setelah sukses memanggil <code>on_saved()</code> = <code>RBACDialog._load_users</code>.</li>
    <li><b>Simpan (POST):</b> ${meth("POST")} <code>${esc(post.path)}</code> → <span class="mono">${esc(post.file)}:${post.line} ${esc(post.func)}()</span> · role: ${esc(post.roles.join(", "))} · tabel: ${esc(post.tables.join(", "))}</li>
    <li><b>Muat daftar (GET):</b> ${meth("GET")} <code>${esc(get.path)}</code> → <span class="mono">${esc(get.file)}:${get.line} ${esc(get.func)}()</span> · role: ${esc(get.roles.join(", "))}. Query <code>db.query(User).all()</code> <b>tanpa ORDER BY</b> → user baru selalu di urutan paling akhir.</li>
    <li><b>Render:</b> <code>RBACDialog._render_users_table()</code> memotong data per halaman lewat <code>TablePaginator.get_slice()</code>. Halaman aktif <b>tidak berpindah</b> ke halaman terakhir setelah user baru ditambahkan — bila total user &gt; 15, user baru ada di halaman 2 (klik "Akhir ⏭️").</li>
  </ol>
  <div class="f warn"><div class="h">⚠️ Tidak ada handler error pada refresh daftar</div><div><code>_load_users()</code> dan <code>_load_roles()</code> memanggil <code>run_in_background(...)</code> tanpa <code>on_error</code>. Jika GET gagal (timeout 20 dtk, token kedaluwarsa, server sibuk) daftar tetap lama tanpa pesan apa pun — sementara popup "berhasil didaftarkan" sudah tampil dari POST.</div></div>`;
}
function render(){
  renderTabs();
  const v = $("#view");
  v.innerHTML = ({menu:renderMenu, form:renderForm, endpoint:renderEndpoint, temuan:renderTemuan, bug:renderBug})[tab]();
  v.querySelectorAll("[data-goto]").forEach(el => el.onclick = () => { tab = "form"; q = ""; $("#q").value = ""; $("#q").style.display=""; render();
    const t = document.getElementById("cls-" + el.dataset.goto); if(t){ t.open = true; t.scrollIntoView({block:"center"}); } });
}
$("#q").addEventListener("input", e => { q = e.target.value.trim().toLowerCase(); render(); });
$("#theme").onclick = () => { const r = document.documentElement; const cur = r.dataset.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark":"light"); r.dataset.theme = cur === "dark" ? "light" : "dark"; };
render();
</script>
</body>
</html>
"""


def main():
    D = build()
    J = compact(D)
    docs = os.path.join(ROOT, "docs")
    os.makedirs(docs, exist_ok=True)
    md_path = os.path.join(docs, "ROUTING_MAP.md")
    html_path = os.path.join(docs, "routing_map.html")
    with open(md_path, "w", encoding="utf-8") as fh:
        fh.write(to_markdown(J))
    payload = json.dumps(J, ensure_ascii=False, default=str).replace("</", "<\\/")
    with open(html_path, "w", encoding="utf-8") as fh:
        fh.write(HTML_TEMPLATE.replace("__DATA__", payload))
    S = J["stats"]
    print(f"OK  {S['features']} fitur | {S['classes']} kelas | {S['api_methods']} api_client | {S['endpoints']} endpoint")
    print(f"    -> {os.path.relpath(md_path, ROOT)}")
    print(f"    -> {os.path.relpath(html_path, ROOT)}")
    for f in J["findings"]:
        if f["level"] in ("warn", "bad"):
            print(f"    [{f['level'].upper()}] {f['title']}")


if __name__ == "__main__":
    main()
