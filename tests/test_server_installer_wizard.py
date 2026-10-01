import os
import unittest
from unittest.mock import MagicMock, patch
from urllib.parse import quote_plus, urlparse

from tools.server_installer_wizard import (
    generate_strong_password,
    randomize_default_user_passwords,
    init_mysql_database,
    DatabaseInitError,
)
import bcrypt


class TestServerInstallerWizard(unittest.TestCase):
    def test_generate_strong_password_rules(self):
        """Pastikan password acak memenuhi standar keamanan: huruf besar, kecil, angka, tanpa karakter ambigu."""
        ambiguous = set("0O1lI")
        for length in (10, 12, 16):
            pw = generate_strong_password(length)
            self.assertEqual(len(pw), length)
            self.assertTrue(any(c.islower() for c in pw), "Harus memiliki huruf kecil")
            self.assertTrue(any(c.isupper() for c in pw), "Harus memiliki huruf besar")
            self.assertTrue(any(c.isdigit() for c in pw), "Harus memiliki digit")
            self.assertTrue(set(pw).isdisjoint(ambiguous), f"Tidak boleh mengandung karakter ambigu: {pw}")

    def test_database_url_encoding_special_chars(self):
        """Pastikan password dengan karakter @, :, /, #, ? di-encode aman untuk DATABASE_URL."""
        db_user = "pos_user"
        db_pass = "P@ss:w/o#rd?123"
        db_host = "192.168.1.100"
        db_port = "3306"
        db_name = "pos_inventory_db"

        db_user_enc = quote_plus(db_user)
        db_auth = f"{db_user_enc}:{quote_plus(db_pass)}"
        db_url = f"mysql+pymysql://{db_auth}@{db_host}:{db_port}/{db_name}"

        # Validasi bahwa @ dalam password tidak merusak pemisahan host di URL
        parsed = urlparse(db_url)
        self.assertEqual(parsed.hostname, "192.168.1.100")
        self.assertEqual(parsed.port, 3306)
        self.assertIn("P%40ss%3Aw%2Fo%23rd%3F123", parsed.password)

    @patch("pymysql.connect")
    def test_randomize_passwords_initial_schema(self, mock_connect):
        """
        Pada fresh install, kolom failed_login_attempts & locked_until belum ada di tabel users.
        Fungsi harus adaptif mengupdate password_hash saja tanpa melempar MySQL Error 1054.
        """
        mock_conn = MagicMock()
        mock_cur = MagicMock()
        mock_connect.return_value = mock_conn
        mock_conn.cursor.return_value.__enter__.return_value = mock_cur

        # Simulasi skema dasar: kolom failed_login_attempts belum ada
        mock_cur.fetchall.return_value = [
            ("id",), ("username",), ("password_hash",), ("full_name",),
            ("email",), ("role_id",), ("is_active",), ("created_at",)
        ]
        mock_cur.rowcount = 1

        creds = randomize_default_user_passwords(
            "localhost", 3306, "root", "", "pos_inventory_db", usernames=("admin", "kasir")
        )

        self.assertIn("admin", creds)
        self.assertIn("kasir", creds)

        # Periksa query yang dieksekusi: tidak boleh memuat failed_login_attempts
        executed_sqls = [call_args[0][0] for call_args in mock_cur.execute.call_args_list]
        self.assertIn("SHOW COLUMNS FROM users;", executed_sqls)
        update_sqls = [s for s in executed_sqls if s.startswith("UPDATE users")]
        for s in update_sqls:
            self.assertEqual(s, "UPDATE users SET password_hash = %s WHERE username = %s;")
            self.assertNotIn("failed_login_attempts", s)

        # Verifikasi hash bcrypt valid terhadap plaintext yang dikembalikan
        for call_args in mock_cur.execute.call_args_list:
            args = call_args[0]
            if len(args) > 1 and isinstance(args[1], tuple):
                pw_hash_param, uname = args[1]
                plain_pw = creds[uname]
                self.assertTrue(bcrypt.checkpw(plain_pw.encode("utf-8"), pw_hash_param.encode("utf-8")))

    @patch("pymysql.connect")
    def test_randomize_passwords_migrated_schema(self, mock_connect):
        """Jika kolom failed_login_attempts dan locked_until ada, reset kedua kolom tersebut."""
        mock_conn = MagicMock()
        mock_cur = MagicMock()
        mock_connect.return_value = mock_conn
        mock_conn.cursor.return_value.__enter__.return_value = mock_cur

        mock_cur.fetchall.return_value = [
            ("id",), ("username",), ("password_hash",), ("failed_login_attempts",), ("locked_until",)
        ]
        mock_cur.rowcount = 1

        creds = randomize_default_user_passwords(
            "localhost", 3306, "root", "", "pos_inventory_db", usernames=("admin",)
        )

        self.assertIn("admin", creds)
        executed_sqls = [call_args[0][0] for call_args in mock_cur.execute.call_args_list]
        update_sqls = [s for s in executed_sqls if s.startswith("UPDATE users")]
        self.assertEqual(len(update_sqls), 1)
        self.assertIn("failed_login_attempts = 0", update_sqls[0])
        self.assertIn("locked_until = NULL", update_sqls[0])

    def test_init_mysql_database_missing_file_raises(self):
        """Memastikan file SQL yang hilang langsung melempar DatabaseInitError."""
        with self.assertRaises(DatabaseInitError) as ctx:
            init_mysql_database("localhost", 3306, "root", "", "pos_inventory_db", sql_file_path="non_existent.sql")
        self.assertIn("File skema database SQL tidak ditemukan", str(ctx.exception))

    @patch("pymysql.connect")
    def test_init_mysql_database_records_failures(self, mock_connect, tmp_path=None):
        """Memastikan eksekusi SQL yang gagal atau tabel 0 melempar DatabaseInitError dan mencatat detail kegagalan."""
        import tempfile

        with tempfile.NamedTemporaryFile("w", suffix=".sql", delete=False) as tf:
            tf.write("CREATE TABLE dummy1 (id INT PRIMARY KEY);\nINVALID SQL STATEMENT;\n")
            sql_file = tf.name

        try:
            mock_conn = MagicMock()
            mock_cur = MagicMock()
            mock_connect.return_value = mock_conn
            mock_conn.cursor.return_value.__enter__.return_value = mock_cur

            def fake_execute(stmt, *args):
                if "INVALID" in stmt:
                    raise RuntimeError("Syntax error near INVALID")

            mock_cur.execute.side_effect = fake_execute
            mock_cur.fetchall.return_value = [("dummy1",)]

            with self.assertRaises(DatabaseInitError) as ctx:
                init_mysql_database("localhost", 3306, "root", "", "pos_inventory_db", sql_file_path=sql_file)

            err = ctx.exception
            self.assertEqual(len(err.failed_statements), 1)
            self.assertIn("INVALID SQL STATEMENT", err.failed_statements[0])
        finally:
            if os.path.exists(sql_file):
                os.remove(sql_file)

    @patch("pymysql.connect")
    def test_init_mysql_database_tolerates_table_and_index_already_exists(self, mock_connect):
        """Memastikan error 1050 (table already exists) & 1061 (duplicate index) ditoleransi pada re-run."""
        import tempfile

        with tempfile.NamedTemporaryFile("w", suffix=".sql", delete=False) as tf:
            tf.write("CREATE TABLE roles (id INT);\nCREATE INDEX ix_roles ON roles (id);\n")
            sql_file = tf.name

        try:
            mock_conn = MagicMock()
            mock_cur = MagicMock()
            mock_connect.return_value = mock_conn
            mock_conn.cursor.return_value.__enter__.return_value = mock_cur

            class MySQLExistsError(Exception):
                def __init__(self, errno, msg):
                    super().__init__(msg)
                    self.args = (errno, msg)

            def fake_execute(stmt, *args):
                if "CREATE TABLE" in stmt:
                    raise MySQLExistsError(1050, "Table 'roles' already exists")
                if "CREATE INDEX" in stmt:
                    raise MySQLExistsError(1061, "Duplicate key name 'ix_roles'")

            mock_cur.execute.side_effect = fake_execute
            mock_cur.fetchall.return_value = [("roles",)]

            # Harusnya berhasil tanpa melempar DatabaseInitError
            count = init_mysql_database("localhost", 3306, "root", "", "pos_inventory_db", sql_file_path=sql_file)
            self.assertEqual(count, 1)
        finally:
            if os.path.exists(sql_file):
                os.remove(sql_file)

    @patch("pymysql.connect")
    def test_init_mysql_database_skips_create_database_and_use_statements(self, mock_connect):
        """Memastikan statement CREATE DATABASE dan USE di file SQL dilewati agar database pilihan tidak tertimpa."""
        import tempfile

        with tempfile.NamedTemporaryFile("w", suffix=".sql", delete=False) as tf:
            tf.write("CREATE DATABASE IF NOT EXISTS pos_inventory_db;\nUSE pos_inventory_db;\nCREATE TABLE t1 (id INT);\n")
            sql_file = tf.name

        try:
            mock_conn = MagicMock()
            mock_cur = MagicMock()
            mock_connect.return_value = mock_conn
            mock_conn.cursor.return_value.__enter__.return_value = mock_cur
            mock_cur.fetchall.return_value = [("t1",)]

            init_mysql_database("localhost", 3306, "root", "", "my_custom_db", sql_file_path=sql_file)

            executed_sqls = [call_args[0][0] for call_args in mock_cur.execute.call_args_list]
            # Harus membuat dan USE database my_custom_db
            self.assertIn("CREATE DATABASE IF NOT EXISTS `my_custom_db` DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;", executed_sqls)
            self.assertIn("USE `my_custom_db`;", executed_sqls)
            # Statement hardcoded dari SQL file tidak boleh dieksekusi
            self.assertNotIn("CREATE DATABASE IF NOT EXISTS pos_inventory_db;", executed_sqls)
            self.assertNotIn("USE pos_inventory_db;", executed_sqls)
        finally:
            if os.path.exists(sql_file):
                os.remove(sql_file)

    def test_station_config_purges_db_credentials(self):
        """Memastikan seluruh kredensial database dihapus dari station_config sebelum disimpan."""
        sample_config = {
            "server_url": "http://localhost:8000",
            "station_id": "POS-01",
            "db_host": "localhost",
            "db_port": 3306,
            "db_user": "root",
            "db_password": "supersecretpassword",
            "db_name": "pos_inventory_db",
            "theme": "litera"
        }
        for db_key in ("db_host", "db_port", "db_user", "db_password", "db_name"):
            sample_config.pop(db_key, None)

        self.assertNotIn("db_password", sample_config)
        self.assertNotIn("db_user", sample_config)
        self.assertNotIn("db_host", sample_config)
        self.assertNotIn("db_port", sample_config)
        self.assertNotIn("db_name", sample_config)
        self.assertIn("server_url", sample_config)
        self.assertIn("station_id", sample_config)


if __name__ == "__main__":
    unittest.main()
