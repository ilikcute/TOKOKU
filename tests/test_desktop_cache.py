"""Unit test untuk infrastruktur cache desktop (Batch 1 optimasi API calls)."""
import time
import threading

import pytest

from desktop.cache import TTLCache, MISS


def test_ttl_cache_basic_get_set():
    c = TTLCache(ttl_seconds=60)
    c.set("a", [1, 2, 3])
    assert c.get("a") == [1, 2, 3]
    assert c.get("missing") is None
    assert c.get("missing", MISS) is MISS


def test_ttl_cache_expiry():
    c = TTLCache(ttl_seconds=0.1)
    c.set("a", 1)
    assert c.get("a") == 1
    time.sleep(0.15)
    assert c.get("a") is None


def test_ttl_cache_custom_ttl():
    c = TTLCache(ttl_seconds=60)
    c.set("a", 1, ttl_seconds=0.1)
    time.sleep(0.15)
    assert c.get("a") is None


def test_ttl_cache_invalidate_single():
    c = TTLCache(ttl_seconds=60)
    c.set("a", 1)
    c.set("b", 2)
    c.invalidate("a")
    assert c.get("a") is None
    assert c.get("b") == 2


def test_ttl_cache_invalidate_all():
    c = TTLCache(ttl_seconds=60)
    c.set("a", 1)
    c.set("b", 2)
    c.invalidate()
    assert c.get("a") is None
    assert c.get("b") is None


def test_ttl_cache_invalidate_prefix():
    c = TTLCache(ttl_seconds=60)
    c.set("racks:1", ["r1"])
    c.set("racks:2", ["r2"])
    c.set("stores", ["s1"])
    c.invalidate_prefix("racks:")
    assert c.get("racks:1") is None
    assert c.get("racks:2") is None
    assert c.get("stores") == ["s1"]


def test_ttl_cache_thread_safety():
    c = TTLCache(ttl_seconds=60)
    errors = []

    def worker(n):
        try:
            for i in range(500):
                c.set(f"k{n}", i)
                c.get(f"k{n}")
                c.invalidate_prefix("k")
        except Exception as e:  # pragma: no cover - failure path
            errors.append(e)

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors


class _FakeResp:
    ok = True
    status_code = 200
    content = b'{"items": [1, 2]}'

    def json(self):
        return {"items": [1, 2]}


class _FakeSession:
    def __init__(self):
        self.calls = 0

    def get(self, url, params=None, timeout=None):
        self.calls += 1
        return _FakeResp()

    def post(self, url, json=None, params=None, timeout=None):
        self.calls += 1
        return _FakeResp()


def test_api_client_configures_connection_pooling():
    from desktop.api_client import APIClient, HTTPAdapter

    client = APIClient(base_url="http://localhost:9999")
    adapter = client.session.get_adapter("http://localhost:9999")
    assert isinstance(adapter, HTTPAdapter)
    assert adapter._pool_maxsize >= 20


def test_api_client_request_uses_cache():
    from desktop.api_client import APIClient

    client = APIClient(base_url="http://x")
    fake = _FakeSession()
    client.session = fake

    r1 = client.request("GET", "/api/stores", use_cache=True, cache_key="stores")
    r2 = client.request("GET", "/api/stores", use_cache=True, cache_key="stores")

    assert r1 == {"items": [1, 2]}
    assert r2 == {"items": [1, 2]}
    assert fake.calls == 1, f"expected 1 network call, got {fake.calls}"


def test_api_client_cache_only_for_get():
    from desktop.api_client import APIClient

    client = APIClient(base_url="http://x")
    fake = _FakeSession()
    client.session = fake

    client.request("POST", "/api/stores", data={"name": "X"},
                   use_cache=True, cache_key="stores")
    assert fake.calls == 1
    # POST tidak menyentuh cache, sehingga GET berikutnya tetap memanggil network
    client.request("GET", "/api/stores", use_cache=True, cache_key="stores")
    assert fake.calls == 2


def test_api_client_invalidate_cache_forces_refetch():
    from desktop.api_client import APIClient

    client = APIClient(base_url="http://x")
    fake = _FakeSession()
    client.session = fake

    client.request("GET", "/api/stores", use_cache=True, cache_key="stores")
    client.invalidate_cache("stores")
    client.request("GET", "/api/stores", use_cache=True, cache_key="stores")
    assert fake.calls == 2


def test_api_client_default_timeouts_per_method():
    from desktop.api_client import APIClient

    assert APIClient.DEFAULT_TIMEOUTS["GET"] == 25
    assert APIClient.DEFAULT_TIMEOUTS["POST"] == 25
    assert APIClient.DEFAULT_TIMEOUTS["PUT"] == 25
    assert APIClient.DEFAULT_TIMEOUTS["DELETE"] == 25


def test_api_client_suppliers_cache_hit():
    from desktop.api_client import APIClient

    client = APIClient(base_url="http://x")
    fake = _FakeSession()
    client.session = fake

    client.get_suppliers()
    client.get_suppliers()
    assert fake.calls == 1


def test_api_client_suppliers_filtered_not_cached():
    from desktop.api_client import APIClient

    client = APIClient(base_url="http://x")
    fake = _FakeSession()
    client.session = fake

    client.get_suppliers(q="abc")
    client.get_suppliers(q="abc")
    assert fake.calls == 2


def test_api_client_create_supplier_invalidates_cache():
    from desktop.api_client import APIClient

    client = APIClient(base_url="http://x")
    fake = _FakeSession()
    client.session = fake

    client.get_suppliers()
    assert fake.calls == 1
    client.create_supplier({"name": "PT Baru"})
    client.get_suppliers()
    assert fake.calls == 3
