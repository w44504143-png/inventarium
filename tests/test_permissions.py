import sqlite3
import tempfile
import unittest
from pathlib import Path

from engine import Engine


ROOT = Path(__file__).resolve().parents[1]


class DatabasePermissionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "permissions.db"
        con = sqlite3.connect(self.db)
        con.executescript((ROOT / "sql" / "init.sql").read_text(encoding="utf-8"))
        con.close()
        Engine._instance = None
        self.engine = Engine(str(self.db))

    def tearDown(self):
        if self.engine.con is not None:
            self.engine.con.set_authorizer(None)
            self.engine.close()
        Engine._instance = None
        self.tmp.cleanup()

    def test_viewer_cannot_modify_business_data(self):
        self.engine.set_current_user({"role": "viewer"})
        with self.assertRaises(sqlite3.DatabaseError):
            self.engine.con.execute("UPDATE products SET status=status")

    def test_operator_can_modify_business_but_not_settings(self):
        self.engine.set_current_user({"role": "operator"})
        self.engine.con.execute("UPDATE products SET status=status")
        with self.assertRaises(sqlite3.DatabaseError):
            self.engine.con.execute("UPDATE settings SET value=value")

    def test_admin_can_modify_settings(self):
        self.engine.set_current_user({"role": "admin"})
        self.engine.con.execute("UPDATE settings SET value=value")


if __name__ == "__main__":
    unittest.main()
