"""
Migrasi/kelola Token Telegram antara station_config.json (plaintext) dan
station_secrets.enc (terenkripsi).

Cara pakai:
    python -m tools.encrypt_telegram_token                  # migrasi plaintext -> terenkripsi
    python -m tools.encrypt_telegram_token --set <TOKEN>    # simpan/set token baru (terenkripsi)
    python -m tools.encrypt_telegram_token --show           # tampilkan token saat ini (terenkripsi)
    python -m tools.encrypt_telegram_token --clear          # hapus token terenkripsi

Proses migrasi:
  1. Membaca station_config.json; bila mengandung telegram_bot_token plaintext -> lanjut.
  2. Backup station_config.json -> station_config.json.bak-<timestamp>.
  3. Menyimpan token ke station_secrets.enc (terenkripsi dengan TELEGRAM_ENCRYPTION_KEY).
  4. Menghapus field telegram_bot_token dari station_config.json.
"""

import argparse
import json
import os
import shutil
import sys
from datetime import datetime

if getattr(sys, "frozen", False):
    _ROOT_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    _ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_FILE = os.path.join(_ROOT_DIR, "station_config.json")

from desktop.secrets_store import (
    _restrict_windows_acl,
    save_encrypted_token,
    load_encrypted_token,
    clear_encrypted_token,
    has_encryption_key,
)

OK = "[OK]"
ERR = "[ERR]"
WARN = "[!]"


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description="Kelola Token Telegram terenkripsi")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--set", metavar="TOKEN", help="Simpan token baru (terenkripsi)")
    group.add_argument("--show", action="store_true", help="Tampilkan token saat ini")
    group.add_argument("--clear", action="store_true", help="Hapus token terenkripsi")
    args = parser.parse_args()

    if args.set:
        if not has_encryption_key():
            print(f"{ERR} TELEGRAM_ENCRYPTION_KEY belum di-set di .env. Batalkan.")
            return 1
        try:
            save_encrypted_token(args.set.strip())
        except Exception as e:
            print(f"{ERR} Gagal menyimpan token terenkripsi: {e}")
            return 1
        print(f"{OK} Token baru disimpan terenkripsi di station_secrets.enc.")
        return 0

    if args.show:
        token = load_encrypted_token()
        if token:
            if ":" in token and len(token.split(":", 1)[1]) > 10:
                pfx, sec = token.split(":", 1)
                masked = f"{pfx}:{sec[:3]}***{sec[-4:]}"
            else:
                masked = "***"
            print(f"{OK} Token saat ini (terenkripsi tersimpan): {masked}")
        else:
            print(f"{WARN} Tidak ada token terenkripsi tersimpan.")
        return 0

    if args.clear:
        clear_encrypted_token()
        print(f"{OK} station_secrets.enc dihapus.")
        return 0

    if not has_encryption_key():
        print(f"{ERR} TELEGRAM_ENCRYPTION_KEY belum di-set di .env. Batalkan.")
        print("  Generate: python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\"")
        return 1

    if not os.path.exists(CONFIG_FILE):
        print(f"{WARN} station_config.json tidak ditemukan. Tidak ada yang dimigrasi.")
        return 0

    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            cfg = json.load(f)
    except Exception as e:
        print(f"{ERR} Gagal membaca {CONFIG_FILE}: {e}")
        return 1

    token = cfg.get("telegram_bot_token")
    if not token or not str(token).strip():
        print(f"{WARN} Tidak ada telegram_bot_token plaintext di station_config.json (sudah bersih?).")
        print("  Jika token belum tersimpan terenkripsi, isi ulang lewat dialog konfigurasi Telegram.")
        return 0

    token = str(token).strip()
    try:
        save_encrypted_token(token)
    except Exception as e:
        print(f"{ERR} Gagal menyimpan token terenkripsi: {e}")
        return 1

    backup = f"{CONFIG_FILE}.bak-{datetime.now():%Y%m%d%H%M%S}"
    shutil.copy2(CONFIG_FILE, backup)
    try:
        os.chmod(backup, 0o600)
    except OSError:
        pass
    _restrict_windows_acl(backup)
    print(f"{OK} Backup dibuat (terproteksi ACL): {backup}")

    cfg.pop("telegram_bot_token", None)
    tmp_cfg = f"{CONFIG_FILE}.tmp"
    with open(tmp_cfg, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
    os.replace(tmp_cfg, CONFIG_FILE)

    print(f"{OK} Token Telegram dipindah ke station_secrets.enc dan dihapus dari station_config.json.")
    return 0


if __name__ == "__main__":
    sys.exit(main())