import pytest
from fastapi.testclient import TestClient
from pymysql.err import OperationalError as PyMySQLOperationalError
from sqlalchemy.exc import OperationalError

from main import app

client = TestClient(app, raise_server_exceptions=False)


def test_operational_error_1205_lock_wait_timeout():
    """Memastikan bahwa OperationalError (1205 Lock wait timeout) menghasilkan HTTP 409 dengan format respons JSON yang ramah."""
    
    @app.get("/api/test-lock-timeout")
    def simulate_lock_timeout():
        orig_err = PyMySQLOperationalError(1205, "Lock wait timeout exceeded; try restarting transaction")
        raise OperationalError("SELECT ... FOR UPDATE", {}, orig_err)

    res = client.get("/api/test-lock-timeout")
    assert res.status_code == 409
    body = res.json()
    assert "error" in body
    assert body["error"]["code"] == "DATABASE_LOCK_TIMEOUT"
    assert "terkunci oleh transaksi/proses lain" in body["error"]["message"]


def test_operational_error_generic():
    """Memastikan bahwa OperationalError umum selain lock wait timeout menghasilkan HTTP 500 dengan kode DATABASE_OPERATIONAL_ERROR."""
    
    @app.get("/api/test-db-down")
    def simulate_db_down():
        orig_err = PyMySQLOperationalError(2003, "Can't connect to MySQL server")
        raise OperationalError("SELECT 1", {}, orig_err)

    res = client.get("/api/test-db-down")
    assert res.status_code == 500
    body = res.json()
    assert "error" in body
    assert body["error"]["code"] == "DATABASE_OPERATIONAL_ERROR"
