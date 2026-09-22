#!/usr/bin/env python3
"""
detect_missing_horizontal_scroll.py
====================================
Alat bantu audit M7: mendeteksi ttk.Treeview yang total lebar kolomnya
melebihi ambang tertentu (default 600px) TAPI tidak memiliki
`xscrollcommand` (scroll horizontal) terpasang dalam scope yang sama.

Cara pakai:
    python tools/detect_missing_horizontal_scroll.py [path_ke_folder_desktop] [--threshold 600]

Contoh:
    python tools/detect_missing_horizontal_scroll.py desktop
    python tools/detect_missing_horizontal_scroll.py desktop --threshold 700
    python tools/detect_missing_horizontal_scroll.py desktop --all

Cara kerja (ringkas):
  1. Parse tiap file .py dengan modul `ast` (bukan regex) agar akurat
     terhadap struktur kode (menghindari false-positive dari komentar/string).
  2. Untuk tiap fungsi/method, telusuri urutan statement:
       - Tandai variabel yang dibuat dari `ttk.Treeview(...)`.
       - Kumpulkan semua `var.column("...", width=N, ...)` milik variabel itu,
         mendukung width berupa literal int ATAU panggilan `scale_dpi(N)`.
       - Tandai jika ada `var.configure(..., xscrollcommand=...)`,
         `var.config(..., xscrollcommand=...)`, atau `var["xscrollcommand"] = ...`
         di scope (fungsi) yang sama.
  3. Treeview dengan total lebar kolom > threshold DAN tanpa xscrollcommand
     dilaporkan sebagai kandidat yang butuh scroll horizontal.

Batasan yang disadari:
  - Ini heuristik statis, BUKAN pengukuran render sungguhan.
  - Jika scroll horizontal dipasang lewat helper kustom, skrip ini bisa
    false-negative. Periksa manual sebelum menambal.
  - Width dari ekspresi selain int literal / scale_dpi(int) tidak dihitung.
"""

import ast
import argparse
import sys
from pathlib import Path
from dataclasses import dataclass, field


@dataclass
class TreeviewInfo:
    var_name: str
    file: str
    class_name: str
    func_name: str
    created_lineno: int
    column_widths: list = field(default_factory=list)
    skipped_columns: list = field(default_factory=list)
    has_xscroll: bool = False
    xscroll_lineno: int = None

    @property
    def total_width(self):
        return sum(w for _, w in self.column_widths)


def _resolve_width(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return int(node.value)
    if isinstance(node, ast.Call):
        func_name = None
        if isinstance(node.func, ast.Name):
            func_name = node.func.id
        elif isinstance(node.func, ast.Attribute):
            func_name = node.func.attr
        if func_name in ("scale_dpi",) and node.args:
            inner = _resolve_width(node.args[0])
            if inner is not None:
                return inner
    return None


def _get_col_id(call_node):
    if call_node.args:
        first = call_node.args[0]
        if isinstance(first, ast.Constant):
            return str(first.value)
    return "?"


def _find_class_name(node, parents):
    for p in reversed(parents):
        if isinstance(p, ast.ClassDef):
            return p.name
    return "(module level)"


def analyze_file(filepath: Path, threshold: int):
    try:
        src = filepath.read_text(encoding="utf-8")
    except Exception as e:
        return [], [f"[SKIP] {filepath}: gagal dibaca ({e})"]
    try:
        tree = ast.parse(src, filename=str(filepath))
    except SyntaxError as e:
        return [], [f"[SKIP] {filepath}: syntax error ({e})"]

    results = []
    warnings = []

    parent_map = {}
    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            parent_map[child] = parent

    def get_ancestors(node):
        chain = []
        cur = node
        while cur in parent_map:
            cur = parent_map[cur]
            chain.append(cur)
        return chain

    func_nodes = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]

    for func in func_nodes:
        class_name = _find_class_name(func, get_ancestors(func))
        treeviews = {}

        for node in ast.walk(func):
            # 1. Deteksi pembuatan Treeview
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
                call = node.value
                if isinstance(call.func, ast.Attribute) and call.func.attr == "Treeview" and len(node.targets) == 1:
                    target = node.targets[0]
                    var_name = None
                    if isinstance(target, ast.Name):
                        var_name = target.id
                    elif isinstance(target, ast.Attribute):
                        var_name = (f"self.{target.attr}"
                                    if isinstance(target.value, ast.Name) and target.value.id == "self"
                                    else target.attr)
                    if var_name:
                        treeviews[var_name] = TreeviewInfo(
                            var_name=var_name, file=str(filepath), class_name=class_name,
                            func_name=func.name, created_lineno=node.lineno
                        )
                    for kw in call.keywords:
                        if kw.arg == "xscrollcommand" and var_name in treeviews:
                            treeviews[var_name].has_xscroll = True
                            treeviews[var_name].xscroll_lineno = node.lineno

            # 2. Deteksi var.column
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "column":
                base = node.func.value
                var_name = None
                if isinstance(base, ast.Name):
                    var_name = base.id
                elif isinstance(base, ast.Attribute) and isinstance(base.value, ast.Name) and base.value.id == "self":
                    var_name = f"self.{base.attr}"
                if var_name in treeviews:
                    col_id = _get_col_id(node)
                    width_val = None
                    for kw in node.keywords:
                        if kw.arg == "width":
                            width_val = _resolve_width(kw.value)
                    if width_val is not None:
                        treeviews[var_name].column_widths.append((col_id, width_val))
                    elif any(kw.arg == "width" for kw in node.keywords):
                        treeviews[var_name].skipped_columns.append(col_id)

            # 3. Deteksi configure/config xscrollcommand
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ("configure", "config"):
                base = node.func.value
                var_name = None
                if isinstance(base, ast.Name):
                    var_name = base.id
                elif isinstance(base, ast.Attribute) and isinstance(base.value, ast.Name) and base.value.id == "self":
                    var_name = f"self.{base.attr}"
                if var_name in treeviews:
                    for kw in node.keywords:
                        if kw.arg == "xscrollcommand":
                            treeviews[var_name].has_xscroll = True
                            treeviews[var_name].xscroll_lineno = node.lineno

            # 4. Deteksi var["xscrollcommand"] = ...
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Subscript):
                        base = target.value
                        var_name = base.id if isinstance(base, ast.Name) else None
                        key_node = target.slice
                        key_val = None
                        if isinstance(key_node, ast.Constant):
                            key_val = key_node.value
                        elif hasattr(ast, "Index") and isinstance(key_node, ast.Index):
                            if isinstance(key_node.value, ast.Constant):
                                key_val = key_node.value.value
                        if var_name in treeviews and key_val == "xscrollcommand":
                            treeviews[var_name].has_xscroll = True
                            treeviews[var_name].xscroll_lineno = node.lineno

        for tv in treeviews.values():
            if tv.column_widths or tv.skipped_columns:
                results.append(tv)

    return results, warnings


def main():
    parser = argparse.ArgumentParser(description="Deteksi ttk.Treeview lebar tanpa scroll horizontal.")
    parser.add_argument("path", nargs="?", default=".", help="Folder root untuk discan (default: .)")
    parser.add_argument("--threshold", type=int, default=600, help="Ambang total lebar kolom px (default: 600)")
    parser.add_argument("--all", action="store_true", help="Tampilkan semua Treeview (termasuk yang sempit)")
    args = parser.parse_args()

    root = Path(args.path)
    if not root.exists():
        print(f"Path tidak ditemukan: {root}", file=sys.stderr)
        sys.exit(1)

    py_files = sorted(f for f in root.rglob("*.py") if "__pycache__" not in f.parts)

    all_results, all_warnings = [], []
    for f in py_files:
        results, warnings = analyze_file(f, args.threshold)
        all_results.extend(results)
        all_warnings.extend(warnings)

    problems = sorted([tv for tv in all_results if tv.total_width > args.threshold and not tv.has_xscroll],
                      key=lambda tv: -tv.total_width)
    ok_but_wide = [tv for tv in all_results if tv.total_width > args.threshold and tv.has_xscroll]
    narrow = [tv for tv in all_results if tv.total_width <= args.threshold]

    print("=" * 88)
    print(f" AUDIT M7: Treeview lebar tanpa scroll horizontal  (threshold={args.threshold}px)")
    print(f" Discan: {len(py_files)} file .py di bawah '{root}'")
    print("=" * 88)

    if not problems:
        print("\n[OK] Tidak ditemukan Treeview > threshold TANPA xscrollcommand.\n")
    else:
        print(f"\n[!]  Ditemukan {len(problems)} Treeview BERMASALAH (lebar > {args.threshold}px, TIDAK ada scroll horizontal):\n")
        for tv in problems:
            print(f"  • {tv.file}")
            print(f"      class      : {tv.class_name}")
            print(f"      method     : {tv.func_name}()  (baris {tv.created_lineno})")
            print(f"      variabel   : {tv.var_name}")
            extra = (f" (+{len(tv.skipped_columns)} kolom tidak terukur)" if tv.skipped_columns else "")
            print(f"      total lebar: {tv.total_width}px dari {len(tv.column_widths)} kolom terukur{extra}")
            print(f"      kolom      : {', '.join(f'{c}={w}' for c, w in tv.column_widths)}")
            print()

    if ok_but_wide:
        print(f"[i]  {len(ok_but_wide)} Treeview lebar TAPI SUDAH punya scroll horizontal:")
        for tv in ok_but_wide:
            print(f"  • {tv.file} :: {tv.class_name}.{tv.func_name}() var={tv.var_name} "
                  f"({tv.total_width}px, xscrollcommand baris {tv.xscroll_lineno})")
        print()

    if getattr(args, "all", False) and narrow:
        print(f"[i]  {len(narrow)} Treeview sempit (<= {args.threshold}px, dianggap aman):")
        for tv in narrow:
            print(f"  • {tv.file} :: {tv.class_name}.{tv.func_name}() var={tv.var_name} ({tv.total_width}px)")
        print()

    if all_warnings:
        print("--- File dilewati ---")
        for w in all_warnings:
            print(" ", w)
        print()

    print("-" * 88)
    print(f"Ringkasan: {len(all_results)} Treeview dianalisis | "
          f"{len(problems)} bermasalah | {len(ok_but_wide)} lebar-aman | {len(narrow)} sempit")
    print("-" * 88)
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
