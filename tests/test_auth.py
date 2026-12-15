import sqlite3
import unittest

from auth import AuthService
from schema_migrations import ensure_schema


def dict_factory(cursor, row):
    return {column[0]: row[index] for index, column in enumerate(cursor.description)}


class AuthenticationTest(unittest.TestCase):
    def setUp(self):
        self.con = sqlite3.connect(":memory:")
        self.con.row_factory = dict_factory
        ensure_schema(self.con)
        self.auth = AuthService(self.con)

    def tearDown(self):
        self.con.close()

    def test_bootstrap_admin_authenticates_and_requires_change(self):
        user = self.auth.authenticate("admin", "Admin@123")
        self.assertEqual(user["role"], "admin")
        self.assertTrue(user["must_change_password"])

    def test_password_is_salted_and_not_stored_as_plaintext(self):
        row = self.con.execute("SELECT password_hash,salt FROM app_users WHERE username='admin'").fetchone()
        self.assertNotEqual(row["password_hash"], "Admin@123")
        self.assertEqual(len(row["salt"]), 32)

    def test_create_and_authenticate_each_role(self):
        for role in ("admin", "operator", "viewer"):
            username = f"user_{role}"
            self.auth.create_user(username, role, role, "Password123")
            self.assertEqual(self.auth.authenticate(username, "Password123")["role"], role)

    def test_five_failures_lock_account(self):
        for _ in range(5):
            self.assertIsNone(self.auth.authenticate("admin", "Wrong123"))
        row = self.con.execute("SELECT locked_until FROM app_users WHERE username='admin'").fetchone()
        self.assertTrue(row["locked_until"])
        self.assertIsNone(self.auth.authenticate("admin", "Admin@123"))

    def test_change_password_clears_mandatory_change(self):
        user = self.auth.authenticate("admin", "Admin@123")
        self.auth.change_password(user["user_id"], "Changed123")
        changed = self.auth.authenticate("admin", "Changed123")
        self.assertFalse(changed["must_change_password"])


if __name__ == "__main__":
    unittest.main()
