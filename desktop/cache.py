"""In-memory TTL cache dengan thread-safety untuk data master desktop.

Dipakai APIClient untuk menghindari network call berulang ke endpoint master
(supplier, store, kategori, satuan, rak) yang jarang berubah.

Catatan desain:
- Menggunakan ``time.monotonic()`` sehingga tidak terpengaruh perubahan jam sistem.
- Aman dipakai dari banyak thread karena ``run_in_background`` memakai worker thread.
- Nilai ``None`` tidak pernah disimpan; cache hanya untuk respons berhasil (biasanya list/dict).
"""

import threading
import time

# Sentinel untuk membedakan "cache miss" dari nilai yang benar-benar ``None``.
MISS = object()


class TTLCache:
    """Cache sederhana berbasis dict dengan masa hidup (TTL) per entri."""

    def __init__(self, ttl_seconds=60):
        self.ttl = ttl_seconds
        self._store = {}
        self._lock = threading.Lock()

    def get(self, key, default=None):
        """Ambil nilai dari cache. Mengembalikan ``default`` bila miss / kedaluwarsa."""
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                return default
            value, expires_at = entry
            if time.monotonic() >= expires_at:
                self._store.pop(key, None)
                return default
            return value

    def set(self, key, value, ttl_seconds=None):
        """Simpan nilai ke cache dengan TTL (default: TTL cache)."""
        ttl = self.ttl if ttl_seconds is None else ttl_seconds
        with self._lock:
            self._store[key] = (value, time.monotonic() + ttl)

    def invalidate(self, key=None):
        """Hapus satu entri bila ``key`` diberikan, atau seluruh cache bila ``None``."""
        with self._lock:
            if key is None:
                self._store.clear()
            else:
                self._store.pop(key, None)

    def invalidate_prefix(self, prefix):
        """Hapus seluruh entri yang kuncinya diawali ``prefix``."""
        with self._lock:
            for k in list(self._store.keys()):
                if isinstance(k, str) and k.startswith(prefix):
                    self._store.pop(k, None)

    def clear(self):
        """Kosongkan seluruh cache."""
        self.invalidate(None)

    def __contains__(self, key):
        return self.get(key, MISS) is not MISS

    def __len__(self):
        with self._lock:
            return len(self._store)
