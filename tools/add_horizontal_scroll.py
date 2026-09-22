#!/usr/bin/env python3
"""
add_horizontal_scroll.py  (v2)
================================
Auto-fixer M7: menambahkan scroll horizontal ke ttk.Treeview yang belum memilikinya.
HANYA menangani blok yang terdapat `.column(` di antara Treeview dan scrollbar
(untuk menghindari false-positive pada tk.Canvas yang juga pakai orient=vertical).

Cara pakai:
    python tools/add_horizontal_scroll.py desktop [--dry-run]
"""

import re
import sys
import argparse
from pathlib import Path

# ---------------------------------------------------------------------------
# Regex
# ---------------------------------------------------------------------------
RE_SCROLLBAR_Y = re.compile(
    r'^(?P<indent>[ \t]*)(?P<sy_var>[\w]+)\s*=\s*ttk\.Scrollbar\('
    r'(?P<parent>[^,)]+),\s*orient=["\']vertical["\']\s*,\s*command=(?P<tree>[\w.]+)\.yview'
    r'(?P<tail>[^)]*)\)\s*$'
)

RE_CONFIGURE_Y = re.compile(
    r'^(?P<indent>[ \t]*)(?P<tree>[\w.]+)\.(?P<method>configure|config)\((?P<args>[^)]*yscrollcommand\s*=[^)]*)\)\s*$'
)

RE_TREE_PACK_LEFT = re.compile(
    r'^(?P<indent>[ \t]*)(?P<tree>[\w.]+)\.pack\(side=["\']left["\']'
)


def _find_treeview_vars_in_block(lines: list, start: int, end: int) -> set:
    """Return variabel yang dibuat dari ttk.Treeview() dalam range baris."""
    tv_vars = set()
    for line in lines[start:end]:
        m = re.match(r'^\s*([\w.]+)\s*=\s*ttk\.Treeview\(', line)
        if m:
            tv_vars.add(m.group(1).strip())
    return tv_vars


def transform_file(path: Path, dry_run: bool = False) -> bool:
    src = path.read_text(encoding="utf-8")
    lines = src.splitlines(keepends=True)
    changed = False
    result = []
    i = 0

    while i < len(lines):
        line = lines[i]
        m_sy = RE_SCROLLBAR_Y.match(line.rstrip('\r\n'))

        if m_sy:
            sy_var = m_sy.group("sy_var")
            parent = m_sy.group("parent").strip()
            tree   = m_sy.group("tree").strip()
            indent = m_sy.group("indent")
            tail   = m_sy.group("tail").strip()

            # --- Guard 1: tree harus berupa Treeview, bukan Canvas ---
            # Cek dalam 60 baris sebelumnya apakah ada assignment tree = ttk.Treeview(
            lookbehind_start = max(0, i - 60)
            tv_vars = _find_treeview_vars_in_block(lines, lookbehind_start, i)
            # Normalisasi: self.foo -> self.foo, foo -> foo
            tree_bare = tree.split(".")[-1] if "." in tree else tree
            is_treeview = any(
                v == tree or v.endswith(f".{tree_bare}") or v == f"self.{tree_bare}"
                for v in tv_vars
            )
            if not is_treeview:
                result.append(line)
                i += 1
                continue

            # --- Guard 2: sudah ada xscrollcommand? ---
            lookahead = "".join(lines[i:min(i + 35, len(lines))])
            if "xscrollcommand" in lookahead:
                result.append(line)
                i += 1
                continue

            # --- Guard 3: harus ada .column( dalam 40 baris sebelumnya ---
            col_block = "".join(lines[lookbehind_start:i])
            if ".column(" not in col_block:
                result.append(line)
                i += 1
                continue

            # Nama variabel scroll_x
            sx_var = (sy_var.replace("scroll_y", "scroll_x")
                            .replace("_y", "_x"))
            if sx_var == sy_var:
                sx_var = sy_var + "_x"

            tail_part = (", " + tail) if tail else ""
            sx_line = f'{indent}{sx_var} = ttk.Scrollbar({parent}, orient="horizontal", command={tree}.xview{tail_part})\n'

            result.append(line)   # scroll_y = ... (tidak berubah)
            result.append(sx_line)
            changed = True
            i += 1

            # Patch configure / pack dalam 20 baris ke depan
            j = i
            while j < min(i + 20, len(lines)):
                l = lines[j]
                ls = l.rstrip('\r\n')

                m_cfg = RE_CONFIGURE_Y.match(ls)
                if m_cfg and m_cfg.group("tree") == tree and "xscrollcommand" not in l:
                    old_args = m_cfg.group("args")
                    new_args = re.sub(
                        r'(yscrollcommand\s*=\s*\w+\.set)',
                        rf'\1, xscrollcommand={sx_var}.set',
                        old_args, count=1
                    )
                    result.append(f'{m_cfg.group("indent")}{tree}.{m_cfg.group("method")}({new_args})\n')
                    j += 1
                    continue

                m_tp = RE_TREE_PACK_LEFT.match(ls)
                if m_tp and m_tp.group("tree") == tree:
                    result.append(f'{m_tp.group("indent")}{sx_var}.pack(side="bottom", fill="x")\n')
                    result.append(l)
                    j += 1
                    continue

                result.append(l)
                j += 1

            i = j
            continue

        result.append(line)
        i += 1

    if changed:
        new_src = "".join(result)
        if dry_run:
            import difflib
            diff = difflib.unified_diff(
                src.splitlines(keepends=True),
                new_src.splitlines(keepends=True),
                fromfile=str(path),
                tofile=str(path) + " (patched)",
                n=2
            )
            sys.stdout.writelines(diff)
        else:
            path.write_text(new_src, encoding="utf-8")
    return changed


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("path", nargs="?", default="desktop")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    root = Path(args.path)
    if not root.exists():
        print(f"Path tidak ditemukan: {root}", file=sys.stderr)
        sys.exit(1)

    py_files = sorted(f for f in root.rglob("*.py") if "__pycache__" not in f.parts)
    patched = []
    for f in py_files:
        if transform_file(f, dry_run=args.dry_run):
            patched.append(f)
            if not args.dry_run:
                print(f"  [OK] Patched: {f}")

    print(f"\n{'[DRY-RUN] ' if args.dry_run else ''}Total diubah: {len(patched)} file dari {len(py_files)} dipindai")


if __name__ == "__main__":
    main()
