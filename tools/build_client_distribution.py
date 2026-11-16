"""
DEPRECATED: File ini digantikan oleh tools/build_all_distributions.py.
Gunakan tools/build_all_distributions.py untuk membangun seluruh distribusi secara otomatis.
"""
from pathlib import Path
import runpy

if __name__ == "__main__":
    target = Path(__file__).resolve().parent / "build_all_distributions.py"
    runpy.run_path(str(target), run_name="__main__")
