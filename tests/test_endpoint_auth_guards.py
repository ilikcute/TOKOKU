"""
Endpoint yang sebelumnya tidak mewajibkan autentikasi.

Temuan audit 4a/4b:
- `/api/dashboard/summary` dapat diakses tanpa login.
- `/api/shifts/cash-movements/categories` dapat diakses tanpa login.

Keduanya kini memasang dependency auth. Test ini memakai alur login JWT sungguhan
(tanpa override `get_current_user`) supaya kontrak yang diuji persis sama dengan
perilaku produksi: tanpa token harus 401, dengan token sah harus 200.
"""
import pytest
from fastapi.testclient import TestClient

from main import app

PROTECTED = [
    "/api/dashboard/summary?store_id=1",
    "/api/shifts/cash-movements/categories",
]


@pytest.fixture(scope="module")
def admin_token():
    client = TestClient(app)
    for pwd in ["123", "GIBRAN", "admin", "admin123", "secret"]:
        res = client.post("/api/auth/token", data={"username": "admin", "password": pwd})
        if res.status_code == 200:
            return client, res.json()["access_token"]
    pytest.skip("Admin test user tidak tersedia pada fixture test")


@pytest.fixture(scope="module")
def client_and_token(admin_token):
    client, token = admin_token
    return client, {"Authorization": f"Bearer {token}"}


@pytest.mark.parametrize("url", PROTECTED)
def test_endpoint_requires_authentication(client_and_token, url):
    """Tanpa header Authorization harus ditolak 401 (regresi audit 4a/4b)."""
    client, headers = client_and_token
    res = client.get(url)
    assert res.status_code == 401, f"{url} bisa diakses tanpa autentikasi: {res.status_code} {res.text}"


@pytest.mark.parametrize("url", PROTECTED)
def test_endpoint_rejects_invalid_token(client_and_token, url):
    """Token ngawur harus ditolak, bukan diperlakukan sebagai akses sah."""
    client, _ = client_and_token
    res = client.get(url, headers={"Authorization": "Bearer bukan-token-yang-sah"})
    assert res.status_code == 401, f"{url} menerima token tidak valid: {res.status_code}"


@pytest.mark.parametrize("url", PROTECTED)
def test_endpoint_rejects_malformed_authorization_header(client_and_token, url):
    client, _ = client_and_token
    for bad in ("", "Bearer", "Basic abc123", "bearer", token_without_scheme()):
        res = client.get(url, headers={"Authorization": bad} if bad else {})
        assert res.status_code == 401, f"{url} menerima header '{bad}': {res.status_code}"


def token_without_scheme():
    return "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxIn0.abc"


@pytest.mark.parametrize("url", PROTECTED)
def test_endpoint_accepts_authenticated_admin(client_and_token, url):
    """Dengan user sah, endpoint tetap berfungsi seperti sebelumnya."""
    client, headers = client_and_token
    res = client.get(url, headers=headers)
    assert res.status_code == 200, f"{url} gagal untuk user terautentikasi: {res.text}"
    assert res.json() is not None


def test_cash_movement_categories_payload_shape(client_and_token):
    """Kategori kas tetap memuat daftar expense & income seperti sebelumnya."""
    client, headers = client_and_token
    body = client.get("/api/shifts/cash-movements/categories", headers=headers).json()
    assert "expense_categories" in body
    assert "income_categories" in body
    assert isinstance(body["expense_categories"], list)
    assert isinstance(body["income_categories"], list)
    assert body["expense_categories"], "daftar kategori pengeluaran tidak boleh kosong"
    assert body["income_categories"], "daftar kategori pemasukan tidak boleh kosong"
