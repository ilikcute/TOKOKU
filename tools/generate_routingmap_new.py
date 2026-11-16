"""
DEPRECATED: File ini merupakan salinan usang dan digantikan oleh tools/generate_routing_map.py.
Silakan gunakan tools/generate_routing_map.py sebagai generator routing map resmi.
"""
import runpy
from pathlib import Path

if __name__ == "__main__":
    target = Path(__file__).resolve().parent / "generate_routing_map.py"
    runpy.run_path(str(target), run_name="__main__")
