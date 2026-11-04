#!/usr/bin/env python3
"""
generate_routing_map.py — Peta Routing & Mapping Form TOKOKU (dibuat otomatis dari kode)

Menelusuri rantai lengkap:
    Menu Bar & Quick Action (desktop/navigation_registry.py)
      -> MainWindow.switch_to_tab / _open_*            (desktop/main_window.py)
      -> View / Dialog                                 (desktop/views/*.py)
      -> api_client.<method>                           (desktop/api_client.py)
      -> HTTP /api/...                                 (URL)
      -> fungsi router FastAPI                         (app/routers/*_router.py)
      -> service layer helpers                         (app/services/*_service.py)
      -> tabel database                                (app/models.py)

Cara pakai (dari root proyek):
    python tools/generate_routing_map.py

Output:
    docs/ROUTING_MAP.md      -> dokumen Markdown (untuk prompt AI / review Git)
    docs/routing_map.html    -> penjelajah interaktif HTML/JS mandiri
"""

from __future__ import annotations

import ast
from collections import defaultdict
from dataclasses import asdict, dataclass, field
import importlib
import json
import os
import re
import sys
from typing import Any, Dict, List, Optional, Set, Tuple

# Inisialisasi Root direktori proyek
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

STOP_METHODS: Set[str] = {"switch_to_tab", "_guard", "has_permission"}
HELPER_FILES: Set[str] = {
    "desktop/views/button_helper.py",
    "desktop/views/pagination_helper.py",
    "desktop/views/modal_helper.py",
}


# =============================================================================
# DATA STRUCTURES / SCHEMAS (Sangat ramah AI Coding & Type-Safe)
# =============================================================================

@dataclass
class EndpointDef:
    id: int
    method: str
    path: str
    npath: str
    file: str
    func: str
    line: int
    roles: List[str]
    tables: List[str]
    request_schema: Optional[str] = None
    response_model: Optional[str] = None
    doc: str = ""
    callers: List[str] = field(default_factory=list)


@dataclass
class DesktopClassDef:
    key: str
    file: str
    name: str
    line: int
    bases: List[str]
    kind: str
    doc: str
    api_own: Set[str] = field(default_factory=set)
    defs: Set[str] = field(default_factory=set)
    opens_own: Set[str] = field(default_factory=set)
    ancestors: Set[str] = field(default_factory=set)
    api: Set[str] = field(default_factory=set)
    opens: Set[str] = field(default_factory=set)
    all_defs: Set[str] = field(default_factory=set)
    ep_pairs: List[Tuple[int, str]] = field(default_factory=list)
    api_used: List[str] = field(default_factory=list)
    node: Optional[ast.ClassDef] = None


@dataclass
class FeatureDef:
    key: str
    title: str
    icon: str
    perm: Optional[List[str]]
    category: str
    tab: Optional[str]
    action: Optional[str]
    kind: str
    roots: List[str]
    note: str
    sidebar: Optional[str]
    sidebar_order: Optional[int]
    admin_only: bool
    all_classes: List[str] = field(default_factory=list)
    ep_ids: List[int] = field(default_factory=list)


# =============================================================================
# HELPER FUNCTIONS
# =============================================================================

def rd(rel: str) -> str:
    """Membaca file relatif dari root proyek dengan encoding UTF-8."""
    path = os.path.join(ROOT, rel)
    if not os.path.exists(path):
        return ""
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def norm(path: str) -> str:
    """Normalisasi path API (menghapus query string dan mengabaikan nama parameter {param})."""
    path = path.split("?")[0]
    path = re.sub(r"\{[^}]*\}", "{}", path)
    return path.rstrip("/") or "/"


def const_str(node: ast.AST) -> Optional[str]:
    """Mengekstraksi string konstan dari AST literal atau f-string sederhana."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(v.value if isinstance(v, ast.Constant) else "{}" for v in node.values)
    return None


# =============================================================================
# AST ANALYZER ENGINE (Modular, Objek Berorientasi, Andal)
# =============================================================================

class ASTProjectAnalyzer:
    def __init__(self, root_dir: str):
        self.root_dir = root_dir
        self.model_classes: Dict[str, int] = {}
        self.tables: Dict[str, str] = {}
        self.service_tables: Dict[str, Set[str]] = defaultdict(set)
        self.endpoints: List[EndpointDef] = []
        self.ep_index: Dict[Tuple[str, str], List[int]] = defaultdict(list)
        self.api_methods: Dict[str, List[Dict[str, Any]]] = {}
        self.classes: Dict[str, DesktopClassDef] = {}
        self.by_name: Dict[str, List[str]] = defaultdict(list)
        self.actions: Dict[str, Dict[str, Any]] = {}
        self.mw_methods: Set[str] = set()
        self.mw_src: str = ""
        self.features: Dict[str, FeatureDef] = {}
        self.callers: Dict[int, Set[str]] = defaultdict(set)
        self.opened_by: Dict[str, Set[str]] = defaultdict(set)
        self.menu_cascades: List[Dict[str, Any]] = []
        self.sidebar_order: List[str] = []
        self.feature_registry: Dict[str, Any] = {}

    def analyze(self) -> None:
        self._load_models()
        self._load_service_dependencies()
        self._load_endpoints()
        self._load_api_methods()
        self._load_desktop_classes()
        self._resolve_inheritance()
        self._load_main_window_actions()
        self._link_classes_to_endpoints()
        self._load_navigation_registry()

    def _load_models(self) -> None:
        src = rd("app/models.py")
        if not src:
            return
        tree = ast.parse(src)
        for n in tree.body:
            if isinstance(n, ast.ClassDef):
                self.model_classes[n.name] = n.lineno
                for s in n.body:
                    if isinstance(s, ast.Assign):
                        for t in s.targets:
                            if getattr(t, "id", None) == "__tablename__" and isinstance(s.value, ast.Constant):
                                self.tables[n.name] = s.value.value

    def _load_service_dependencies(self) -> None:
        """Menelusuri relasi model database yang diakses di app/services/*_service.py."""
        sdir = os.path.join(self.root_dir, "app", "services")
        if not os.path.exists(sdir):
            return
        for fname in sorted(os.listdir(sdir)):
            if not fname.endswith("_service.py"):
                continue
            module_name = fname[:-3]
            src = rd(f"app/services/{fname}")
            tree = ast.parse(src)
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    names = {x.id for st in node.body for x in ast.walk(st) if isinstance(x, ast.Name)}
                    used_models = {self.tables.get(k, k) for k in self.model_classes if k in names}
                    call_key = f"{module_name}.{node.name}"
                    self.service_tables[call_key] = used_models

    def _load_endpoints(self) -> None:
        rdir = os.path.join(self.root_dir, "app", "routers")
        if not os.path.exists(rdir):
            return
        ep_id = 0
        for fname in sorted(os.listdir(rdir)):
            if not fname.endswith("_router.py"):
                continue
            rel = f"app/routers/{fname}"
            src = rd(rel)
            tree = ast.parse(src)
            prefix = ""
            for n in tree.body:
                if (isinstance(n, ast.Assign) and isinstance(n.value, ast.Call)
                        and getattr(n.value.func, "id", None) == "APIRouter"):
                    for kw in n.value.keywords:
                        if kw.arg == "prefix" and isinstance(kw.value, ast.Constant):
                            prefix = kw.value.value

            for n in tree.body:
                if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                for d in n.decorator_list:
                    if (isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute)
                            and d.func.attr in ("get", "post", "put", "delete", "patch")
                            and getattr(d.func.value, "id", None) == "router"):
                        sub = d.args[0].value if d.args and isinstance(d.args[0], ast.Constant) else ""
                        full_path = prefix + sub

                        # Ekstraksi response_model
                        resp_model = None
                        for kw in d.keywords:
                            if kw.arg == "response_model":
                                resp_model = ast.unparse(kw.value)

                        # Ekstraksi permission & role guard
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

                        # Ekstraksi tabel langsung dari body fungsi
                        names = {x.id for st in n.body for x in ast.walk(st) if isinstance(x, ast.Name)}
                        used_models = {self.tables.get(k, k) for k in self.model_classes if k in names}

                        # Ekstraksi tabel turunan dari Service Layer yang dipanggil
                        for st in n.body:
                            for node in ast.walk(st):
                                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                                    owner = getattr(node.func.value, "id", None)
                                    if owner and f"{owner}.{node.func.attr}" in self.service_tables:
                                        used_models.update(self.service_tables[f"{owner}.{node.func.attr}"])

                        # Ekstraksi request body schema (parameter tipe Pydantic non-Depends)
                        req_schema = None
                        for arg in n.args.args:
                            if arg.annotation and arg.arg not in ("db", "current_user", "request", "background_tasks"):
                                ann = ast.unparse(arg.annotation)
                                if "Depends" not in ann and "Session" not in ann:
                                    req_schema = ann
                                    break

                        doc = (ast.get_docstring(n) or "").split("\n")[0][:140]
                        endpoint = EndpointDef(
                            id=ep_id,
                            method=d.func.attr.upper(),
                            path=full_path,
                            npath=norm(full_path),
                            file=rel,
                            func=n.name,
                            line=n.lineno,
                            roles=roles,
                            tables=sorted(used_models),
                            request_schema=req_schema,
                            response_model=resp_model,
                            doc=doc,
                        )
                        self.endpoints.append(endpoint)
                        self.ep_index[(endpoint.method, endpoint.npath)].append(ep_id)
                        ep_id += 1

    def _load_api_methods(self) -> None:
        src = rd("desktop/api_client.py")
        if not src:
            return
        tree = ast.parse(src)
        wrappers: Dict[str, Set[str]] = {}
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
                                self.api_methods.setdefault(fn.name, []).append(
                                    dict(method=mth.upper(), path=pth, npath=norm(pth), line=fn.lineno)
                                )
                    inner = {
                        x.func.attr for x in ast.walk(fn)
                        if isinstance(x, ast.Call) and isinstance(x.func, ast.Attribute)
                        and getattr(x.func.value, "id", None) == "self"
                    }
                    wrappers[fn.name] = inner

        for name, inner in wrappers.items():
            if name not in self.api_methods:
                for other in inner:
                    if other in self.api_methods:
                        self.api_methods.setdefault(name, []).extend(self.api_methods[other])

    def _load_desktop_classes(self) -> None:
        vdir = os.path.join(self.root_dir, "desktop", "views")
        view_files = [
            f"desktop/views/{f}" for f in sorted(os.listdir(vdir))
            if f.endswith(".py") and f != "__init__.py"
        ] if os.path.exists(vdir) else []
        files = ["desktop/main_window.py"] + view_files

        for rel in files:
            src = rd(rel)
            if not src:
                continue
            tree = ast.parse(src)
            for n in tree.body:
                if isinstance(n, ast.ClassDef):
                    key = f"{rel}::{n.name}"
                    bases = [ast.unparse(b) for b in n.bases]
                    api = {
                        x.attr for x in ast.walk(n)
                        if isinstance(x, ast.Attribute) and isinstance(x.value, ast.Name) and x.value.id == "api_client"
                    }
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

                    cls_def = DesktopClassDef(
                        key=key,
                        file=rel,
                        name=n.name,
                        line=n.lineno,
                        bases=bases,
                        kind=kind,
                        doc=(ast.get_docstring(n) or "").split("\n")[0][:130],
                        api_own=api,
                        defs=defs,
                        node=n,
                    )
                    self.classes[key] = cls_def
                    self.by_name[n.name].append(key)

        for key, c in self.classes.items():
            opens = set()
            if c.node:
                for node in ast.walk(c.node):
                    if isinstance(node, ast.Call):
                        nm = node.func.id if isinstance(node.func, ast.Name) else (
                            node.func.attr if isinstance(node.func, ast.Attribute) else None
                        )
                        if (nm in self.by_name and nm != c.name and nm != "MainWindow"
                                and self.by_name[nm][0].rsplit("::", 1)[0] not in HELPER_FILES):
                            opens.add(self.by_name[nm][0])
            c.opens_own = opens

    def _resolve_inheritance(self) -> None:
        def ancestors(key: str, seen: Optional[Set[str]] = None) -> Set[str]:
            seen = seen or set()
            for b in self.classes[key].bases:
                base_name = b.split(".")[-1]
                for bk in self.by_name.get(base_name, []):
                    if bk not in seen and bk != key:
                        seen.add(bk)
                        ancestors(bk, seen)
            return seen

        for key, c in self.classes.items():
            anc = ancestors(key)
            c.ancestors = anc
            c.api = set(c.api_own).union(*[self.classes[a].api_own for a in anc]) if anc else set(c.api_own)
            c.opens = set(c.opens_own).union(*[self.classes[a].opens_own for a in anc]) if anc else set(c.opens_own)
            c.all_defs = set(c.defs).union(*[self.classes[a].defs for a in anc]) if anc else set(c.defs)

    def _load_main_window_actions(self) -> None:
        mw_key = "desktop/main_window.py::MainWindow"
        if mw_key not in self.classes or not self.classes[mw_key].node:
            return
        mw = self.classes[mw_key].node
        methods = {fn.name: fn for fn in mw.body if isinstance(fn, ast.FunctionDef)}
        direct, calls = {}, {}
        for name, fn in methods.items():
            ops, cs = set(), set()
            for node in ast.walk(fn):
                if isinstance(node, ast.Call):
                    nm = node.func.id if isinstance(node.func, ast.Name) else (
                        node.func.attr if isinstance(node.func, ast.Attribute) else None
                    )
                    if (nm in self.by_name and nm != "MainWindow"
                            and self.by_name[nm][0].rsplit("::", 1)[0] not in HELPER_FILES):
                        ops.add(self.by_name[nm][0])
                    if isinstance(node.func, ast.Attribute) and getattr(node.func.value, "id", None) == "self":
                        if node.func.attr in methods and node.func.attr not in STOP_METHODS:
                            cs.add(node.func.attr)
            direct[name], calls[name] = ops, cs

        def closure(name: str, depth: int = 0, seen: Optional[Set[str]] = None) -> Set[str]:
            seen = seen or set()
            out = set(direct.get(name, set()))
            if depth < 3:
                for c in calls.get(name, ()):
                    if c not in seen and c.startswith(("_open_", "_show_", "_do_", "_run_", "_toggle")):
                        seen.add(c)
                        out |= closure(c, depth + 1, seen)
            return out

        self.actions = {
            n: dict(line=methods[n].lineno, opens=sorted(direct[n]) or sorted(closure(n)), reach=sorted(closure(n)))
            for n in methods
        }
        self.mw_methods = set(methods.keys())
        self.mw_src = rd("desktop/main_window.py")

    def _link_classes_to_endpoints(self) -> None:
        for c in self.classes.values():
            eps, apis = [], []
            for a in sorted(c.api):
                if a in self.api_methods:
                    apis.append(a)
                    for m in self.api_methods[a]:
                        for eid in self.ep_index.get((m["method"], m["npath"]), []):
                            if (eid, a) not in eps:
                                eps.append((eid, a))
            c.ep_pairs = eps
            c.api_used = apis

        for key, c in self.classes.items():
            for eid, _ in c.ep_pairs:
                self.callers[eid].add(key)
                self.endpoints[eid].callers.append(key)

        for key, c in self.classes.items():
            for o in c.opens:
                self.opened_by[o].add(key)

    def _load_navigation_registry(self) -> None:
        try:
            nr = importlib.import_module("desktop.navigation_registry")
            self.feature_registry = nr.FEATURE_REGISTRY
            self.menu_cascades = nr.MENU_CASCADES
            self.sidebar_order = nr.SIDEBAR_ORDER
        except Exception as e:
            print(f"[!] Warning: Tidak dapat mengimpor desktop.navigation_registry: {e}")
            return

        special_notes = {
            "pembelian": ("procurement", "Pintasan Quick Action 'PEMBELIAN (PO)' membuka tab Pengadaan lalu memilih sub-tab ke-2 (PO)."),
            "retur_buy": ("procurement", "Pintasan Quick Action 'RETUR PEMBELIAN' membuka tab Pengadaan lalu memilih sub-tab ke-4 (Retur)."),
            "master_data": ("master_products", "Pintasan Quick Action 'MASTER DATA' langsung membuka tab master_products."),
            "retur_sales": ("sales_return", "Pintasan Quick Action 'RETUR PENJUALAN' memanggil open_pos_sales_return() -> tab sales_return."),
            "report_accounting_ap": ("accounting_ap", "Sama dengan tab accounting_ap (menu Keuangan)."),
            "report_accounting_ar": ("accounting_ar", "Sama dengan tab accounting_ar (menu Keuangan)."),
            "report_stock_inventory": ("inventory", "Membuka tab inventory (halaman Stok & Inventori)."),
        }

        cat_of = {}
        for m in self.menu_cascades:
            for it in m["items"]:
                cat_of[it] = m["label"]

        for key, f in self.feature_registry.items():
            roots, kind, note = [], "aksi", ""
            v = f.get("view")
            alias_key = special_notes.get(key, (None, ""))[0]
            if v:
                ck = v["module"].replace(".", "/") + ".py::" + v["class_name"]
                if ck in self.classes:
                    roots.append(ck)
                kind = "tab"
            elif alias_key and alias_key in self.feature_registry and self.feature_registry[alias_key].get("view"):
                v2 = self.feature_registry[alias_key]["view"]
                ck = v2["module"].replace(".", "/") + ".py::" + v2["class_name"]
                if ck in self.classes:
                    roots.append(ck)
                kind = "tab"

            act = f.get("action") or (f.get("sidebar") or {}).get("action")
            if act and act in self.actions and not roots:
                roots = list(self.actions[act]["opens"])
                kind = "dialog" if roots else "aksi"
            if key in special_notes:
                note = special_notes[key][1]
            if f.get("sub_items"):
                kind = "submenu"

            feat = FeatureDef(
                key=key,
                title=f.get("title", key),
                icon=f.get("icon", ""),
                perm=f.get("perm"),
                category=cat_of.get(key, "Quick Action / lainnya" if f.get("sidebar") else "-"),
                tab=f.get("tab"),
                action=act,
                kind=kind,
                roots=roots,
                note=note,
                sidebar=(f.get("sidebar") or {}).get("title"),
                sidebar_order=(f.get("sidebar") or {}).get("order"),
                admin_only=bool(f.get("admin_only")),
            )
            self.features[key] = feat


# =============================================================================
# DESCENDANTS & FINDINGS LOGIC
# =============================================================================

def get_descendants(classes: Dict[str, DesktopClassDef], key: str, seen: Optional[Set[str]] = None) -> Set[str]:
    seen = seen if seen is not None else set()
    for o in classes[key].opens:
        if o not in seen and o in classes:
            seen.add(o)
            get_descendants(classes, o, seen)
    return seen


def generate_findings(analyzer: ASTProjectAnalyzer) -> List[Dict[str, Any]]:
    out = []
    classes = analyzer.classes
    FR = analyzer.feature_registry

    try:
        from app.permissions_registry import APP_MODULE_PERMISSIONS
        perm_keys = {p["key"] for p in APP_MODULE_PERMISSIONS}
    except Exception:
        perm_keys = set()

    # a. Permission key tidak terdaftar
    bad = sorted({(k, p) for k, f in FR.items() for p in (f.get("perm") or []) if p not in perm_keys})
    out.append(dict(
        level="ok" if not bad else "warn",
        title="Permission key di menu vs permissions_registry",
        text="Semua permission key yang dipakai menu sudah terdaftar di app/permissions_registry.py." if not bad
        else "Permission key dipakai menu tapi TIDAK ada di permissions_registry: " + ", ".join(f"{k}→{p}" for k, p in bad)
    ))

    # b. Aksi menu tanpa handler
    missing = []
    for k, f in FR.items():
        for a in [f.get("action"), (f.get("sidebar") or {}).get("action")]:
            if a and a not in analyzer.mw_methods and a not in FR and f'"{a}"' not in analyzer.mw_src:
                missing.append(f"{k}→{a}")
    out.append(dict(
        level="ok" if not missing else "bad",
        title="Aksi menu tanpa handler di MainWindow",
        text="Semua 'action' di FEATURE_REGISTRY punya handler di MainWindow." if not missing
        else "Tidak ditemukan handler untuk: " + ", ".join(missing)
    ))

    # c. Endpoint backend yang tidak dipanggil desktop
    unc = [e for e in analyzer.endpoints if not analyzer.callers.get(e.id) and not any(
        e.method == m["method"] and e.npath == m["npath"]
        for ms in analyzer.api_methods.values() for m in ms
    )]
    if unc:
        out.append(dict(
            level="info",
            title=f"{len(unc)} endpoint backend tidak dipanggil oleh desktop/api_client.py",
            text="Bukan error. Melayani web/mobile opname atau disiapkan untuk integrasi eksternal.",
            items=[f"{e.method} {e.path} → {e.file.split('/')[-1]}:{e.line} {e.func}()" for e in unc]
        ))

    # d. Method api_client yang tidak punya endpoint backend
    dead = [
        (a, m) for a, ms in analyzer.api_methods.items() for m in ms
        if (m["method"], m["npath"]) not in analyzer.ep_index
    ]
    out.append(dict(
        level="ok" if not dead else "bad",
        title="Method api_client tanpa endpoint di backend",
        text=f"Semua {len(analyzer.api_methods)} method api_client cocok dengan endpoint di app/routers/." if not dead
        else "Method api_client memanggil path yang tidak ada: " + ", ".join(f"{a}→{m['method']} {m['path']}" for a, m in dead)
    ))

    return out


# =============================================================================
# SERIALIZATION & EXPORT (COMPACT JSON, MARKDOWN, HTML)
# =============================================================================

def build_compact_dataset(analyzer: ASTProjectAnalyzer) -> Dict[str, Any]:
    cls_out = {}
    for key, c in analyzer.classes.items():
        cls_out[key] = dict(
            name=c.name,
            file=c.file,
            line=c.line,
            kind=c.kind,
            doc=c.doc,
            bases=c.bases,
            opens=sorted(c.opens),
            opened_by=sorted(analyzer.opened_by.get(key, [])),
            api=c.api_used,
            eps=[[eid, a] for eid, a in c.ep_pairs],
        )

    ep_out = []
    for e in analyzer.endpoints:
        ep_out.append(dict(
            id=e.id,
            method=e.method,
            path=e.path,
            file=e.file,
            func=e.func,
            line=e.line,
            roles=e.roles,
            tables=e.tables,
            request_schema=e.request_schema,
            response_model=e.response_model,
            doc=e.doc,
            callers=sorted(analyzer.callers.get(e.id, [])),
        ))

    feats = {}
    for k, f in analyzer.features.items():
        all_cls, eids = [], []
        seen = set()
        for r in f.roots:
            if r in analyzer.classes:
                for ck in [r] + sorted(get_descendants(analyzer.classes, r)):
                    if ck not in seen:
                        seen.add(ck)
                        all_cls.append(ck)
        for ck in all_cls:
            for eid, a in analyzer.classes[ck].ep_pairs:
                if eid not in eids:
                    eids.append(eid)
        f.all_classes = all_cls
        f.ep_ids = eids
        feats[k] = asdict(f)

    return dict(
        features=feats,
        menus=[dict(label=m["label"], items=m["items"]) for m in analyzer.menu_cascades],
        sidebar=analyzer.sidebar_order,
        classes=cls_out,
        endpoints=ep_out,
        findings=generate_findings(analyzer),
        stats=dict(
            features=len(analyzer.features),
            classes=len(analyzer.classes),
            endpoints=len(analyzer.endpoints),
            api_methods=len(analyzer.api_methods),
            routers=len({e.file for e in analyzer.endpoints}),
            tables=len(analyzer.tables),
        ),
    )


def md_escape(s: Any) -> str:
    return str(s or "").replace("|", "\\|")


def to_markdown(J: Dict[str, Any]) -> str:
    L = []
    A = L.append
    S = J["stats"]
    F, C, E = J["features"], J["classes"], J["endpoints"]

    A("# ROUTING_MAP.md — Peta Routing & Mapping Form TOKOKU\n")
    A("> **Dibuat otomatis** oleh `tools/generate_routing_map.py` langsung dari analisis AST kode.\n")
    A(f"**Ringkasan:** {S['features']} fitur menu · {S['classes']} kelas form/view · {S['api_methods']} method `api_client` · {S['endpoints']} endpoint di {S['routers']} router · {S['tables']} model tabel.\n")

    A("## 0. Alur Arsitektur Sistem\n")
    A("```")
    A("Menu / Quick Action   desktop/navigation_registry.py   FEATURE_REGISTRY (judul, izin, target)")
    A("   │  klik")
    A("   ▼")
    A("MainWindow            desktop/main_window.py           switch_to_tab() / _open_*_dialog()")
    A("   │  cek izin (has_permission) → buat view (LazyViewRegistry) → panggil load_data()")
    A("   ▼")
    A("View / Dialog         desktop/views/*.py               class ...View / ...Dialog")
    A("   │  run_in_background(lambda: api_client.xxx(...))")
    A("   ▼")
    A("api_client            desktop/api_client.py            def xxx(): self.request('GET','/api/...')")
    A("   │  HTTP + Bearer token (JWT)")
    A("   ▼")
    A("Router FastAPI        app/routers/*_router.py          @router.get('/...') + require_permission(...)")
    A("   │  delegasi proses bisnis")
    A("   ▼")
    A("Service Layer         app/services/*_service.py        fungsi kalkulasi HPP, Jurnal, Stok")
    A("   │  akses database ORM")
    A("   ▼")
    A("Model / Tabel         app/models.py                    class Xxx(Base): __tablename__ = '...'")
    A("```\n")

    A("## 1. Peta per Menu (Menu Bar & Quick Action Launcher)\n")
    A("| Menu | Izin (perm) | Form utama | Form anak | Endpoint | Catatan |")
    A("|---|---|---|---|---|---|")
    for m in J["menus"]:
        for k in m["items"]:
            f = F[k]
            roots = [f"`{C[r]['file'].replace('desktop/', '')}:{C[r]['line']}` **{C[r]['name']}**" for r in f["roots"] if r in C] or ["—"]
            kids = [C[c]["name"] for c in f["all_classes"] if c not in f["roots"] and c in C]
            perm = ", ".join(f"`{p}`" for p in (f["perm"] or [])) or "_bebas_"
            note = f["note"] or ("Khusus Admin." if f["admin_only"] else "")
            A(f"| {f['icon']} {md_escape(f['title'])} <br>`{k}` | {perm} | {'<br>'.join(roots)} | {md_escape(', '.join(kids)) or '—'} | {len(f['ep_ids']) or '—'} | {md_escape(note)} |")
    A("")

    A("## 2. Katalog Form & Tampilan Desktop\n")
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
                A(f"- Dibuka dari: {', '.join('`' + C[o]['name'] + '`' for o in c['opened_by'] if o in C)}")
            if c["opens"]:
                A(f"- Membuka: {', '.join('`' + C[o]['name'] + '`' for o in c['opens'] if o in C)}")
            if c["eps"]:
                A("")
                A("| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |")
                A("|---|---|---|---|---|")
                for eid, a in c["eps"]:
                    e = E[eid]
                    A(f"| `{a}()` | `{e['method']} {e['path']}` | `{e['file'].split('/')[-1]}:{e['line']}` {e['func']}() | {md_escape(', '.join(e['roles']))} | {md_escape(', '.join(e['tables'])) or '—'} |")
            A("")

    A("## 3. Katalog Endpoint Backend (Dependency Mapping)\n")
    by_router = defaultdict(list)
    for e in E:
        by_router[e["file"]].append(e)
    for rf in sorted(by_router):
        A(f"### `{rf}`\n")
        A("| Endpoint | Method | Role | Schema Request | Tabel Terkait | Dipakai Oleh Form |")
        A("|---|---|---|---|---|---|")
        for e in by_router[rf]:
            users = ", ".join(sorted({C[c]["name"] for c in e["callers"] if c in C})) or "— (tidak dipanggil desktop)"
            req = f"`{e['request_schema']}`" if e.get("request_schema") else "—"
            A(f"| `{e['path']}` | `{e['method']}` | {md_escape(', '.join(e['roles']))} | {req} | {md_escape(', '.join(e['tables'])) or '—'} | {md_escape(users)} |")
        A("")

    A("## 4. Temuan Pemeriksaan Integritas Kode\n")
    icon = dict(ok="✅", warn="⚠️", bad="❌", info="ℹ️")
    for f in J["findings"]:
        A(f"- {icon[f['level']]} **{f['title']}** — {f['text']}")
        for it in f.get("items", []):
            A(f"    - {it}")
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
main{max-width:1200px;margin:0 auto;padding:0 60px}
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
  <p class="sub">Dibuat otomatis dari analisis AST kode. Klik menu untuk melihat form, file, dan endpoint yang terhubung.</p>
  <div class="stats" id="stats"></div>
  <div class="flow" id="flow"></div>
  <div class="note"><b>RBAC Granular Terpadu:</b> Menu di desktop dikunci oleh <i>permission key</i> (<span class="mono">navigation_registry.py</span>), dan backend menegakkan hak akses dengan <i>permission key</i> yang sama lewat <span class="mono">require_permission(...)</span> (Admin otomatis memiliki akses penuh).</div>
</header>
<main>
  <div class="tabs" id="tabs"></div>
  <input class="search" id="q" type="search" placeholder="Cari menu, form, file, endpoint, tabel…" autocomplete="off">
  <div id="view"></div>
</main>
<script>
const DATA = __DATA__;
const $ = (s, r=document) => r.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const C = DATA.classes, E = DATA.endpoints, F = DATA.features;
let tab = "menu", q = "";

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

const TABS = [["menu","Per Menu"],["form","Per Form"],["endpoint","Per Endpoint"],["temuan","Temuan"]];
function renderTabs(){
  $("#tabs").innerHTML = TABS.map(([k,l]) => `<button class="tab ${tab===k?'active':''}" data-k="${k}" type="button">${l}${k==='temuan'?` (${DATA.findings.filter(f=>f.level!=='ok').length})`:''}</button>`).join(""); 
  document.querySelectorAll(".tab").forEach(b => b.onclick = () => { tab = b.dataset.k; $("#q").style.display = (tab==="temuan")?"none":""; render(); });
}
const loc = c => `${esc(c.file)}:${c.line}`;
const meth = m => `<span class="m ${m}">${m}</span>`;

function epTable(ids, pairs){
  if(!ids.length) return '<div class="key">Tidak memanggil endpoint.</div>';
  const via = {}; (pairs||[]).forEach(([id,a]) => { (via[id] = via[id] || []).push(a); });
  return `<div class="scroll"><table><thead><tr><th></th><th>Endpoint</th><th>api_client</th><th>Fungsi router</th><th>Role</th><th>Tabel</th></tr></thead><tbody>` +
   ids.map(id => { const e = E[id]; return `<tr><td>${meth(e.method)}</td><td><code>${esc(e.path)}</code></td><td>${(via[id]||[]).map(a=>`<code>${esc(a)}()</code>`).join(" ")}</td><td class="mono">${esc(e.file.split("/").pop())}:${e.line} ${esc(e.func)}()</td><td>${esc(e.roles.join(", "))}</td><td>${esc(e.tables.join(", "))||"—"}</td></tr>`; }).join("") + `</tbody></table></div>`;
}
function classLink(k){ const c = C[k]; return `<span class="link" data-goto="${esc(k)}">${esc(c.name)}</span>`; }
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

function render(){
  renderTabs();
  const v = $("#view");
  v.innerHTML = ({menu:renderMenu, form:renderForm, endpoint:renderEndpoint, temuan:renderTemuan})[tab]();
  v.querySelectorAll("[data-goto]").forEach(el => el.onclick = () => {
    tab = "form"; q = ""; $("#q").value = ""; $("#q").style.display=""; render();
    const t = document.getElementById("cls-" + el.dataset.goto);
    if(t){ t.open = true; t.scrollIntoView({block:"center"}); }
  });
}

$("#q").addEventListener("input", e => { q = e.target.value.trim().toLowerCase(); render(); });
$("#theme").onclick = () => {
  const r = document.documentElement;
  const cur = r.dataset.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark":"light");
  r.dataset.theme = cur === "dark" ? "light" : "dark";
};
render();
</script>
</body>
</html>
"""


# =============================================================================
# MAIN ENTRYPOINT
# =============================================================================

def main() -> None:
    analyzer = ASTProjectAnalyzer(ROOT)
    analyzer.analyze()

    compact_dataset = build_compact_dataset(analyzer)

    docs_dir = os.path.join(ROOT, "docs")
    os.makedirs(docs_dir, exist_ok=True)

    md_path = os.path.join(docs_dir, "ROUTING_MAP.md")
    html_path = os.path.join(docs_dir, "routing_map.html")

    # Tulis file Markdown
    with open(md_path, "w", encoding="utf-8") as fh:
        fh.write(to_markdown(compact_dataset))

    # Tulis file HTML interaktif
    payload = json.dumps(compact_dataset, ensure_ascii=False, default=str).replace("</", "<\\/")
    with open(html_path, "w", encoding="utf-8") as fh:
        fh.write(HTML_TEMPLATE.replace("__DATA__", payload))

    stats = compact_dataset["stats"]
    print(f"OK  {stats['features']} fitur | {stats['classes']} kelas | {stats['api_methods']} api_client | {stats['endpoints']} endpoint")
    print(f"    -> {os.path.relpath(md_path, ROOT)}")
    print(f"    -> {os.path.relpath(html_path, ROOT)}")

    for f in compact_dataset["findings"]:
        if f["level"] in ("warn", "bad"):
            print(f"    [{f['level'].upper()}] {f['title']}")


if __name__ == "__main__":
    main()