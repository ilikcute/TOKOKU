"""
TOKOKU PRODUCTION MIGRATOR ENTRY POINT
File ini menjadi entry-point compiler PyInstaller untuk menghasilkan Migrasi_Database_Produksi_TOKOKU.exe
"""
import os
import sys

# Ensure project root is in sys.path
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

os.environ["ALLOW_SQLITE_FALLBACK"] = "true"

from migration_tools.migration_tool_gui import main

if __name__ == "__main__":
    main()
