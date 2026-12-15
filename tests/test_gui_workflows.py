"""Real Tk GUI workflow tests using a disposable database."""
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

from auth import AuthService
from engine import _EngineMeta
from inventarium import App
from schema_migrations import ensure_schema


ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(sys.platform == "win32", "Tk GUI smoke test currently targets Windows")
class GUIWorkflowTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "gui-test.db"
        con = sqlite3.connect(self.db)
        con.row_factory = lambda cursor, row: {
            column[0]: row[index] for index, column in enumerate(cursor.description)
        }
        con.executescript((ROOT / "sql" / "init.sql").read_text(encoding="utf-8"))
        ensure_schema(con)
        user = AuthService(con).authenticate("admin", "Admin@123")
        AuthService(con).change_password(user["user_id"], "GuiTest123")
        viewer_id = AuthService(con).create_user("viewer", "只读验收员", "viewer", "Viewer123")
        con.execute("UPDATE app_users SET must_change_password=0 WHERE user_id=?", (viewer_id,))
        con.execute("UPDATE settings SET value='zh_CN' WHERE key='language'")
        con.commit()
        con.close()
        Engine = __import__("engine").Engine
        Engine._instance = None
        _EngineMeta._instance = None

    def tearDown(self):
        Engine = __import__("engine").Engine
        Engine._instance = None
        _EngineMeta._instance = None
        self.tmp.cleanup()

    @staticmethod
    def _login(dialog):
        dialog.username.set("admin")
        dialog.password.set("GuiTest123")
        dialog.login()

    def test_login_navigation_widgets_and_close_workflows(self):
        app = App(db_path_override=str(self.db), login_automation=self._login)
        try:
            app.update()
            main = app.nametowidget(".main")
            self.assertEqual(main.engine.current_user["role"], "admin")
            self.assertIn("管理员", main.status_bar_text.get())

            page_openers = (
                main.on_warehouse,
                main.on_barcode,
                main.on_expiring,
                main.on_open_requests,
                main.on_deliveries,
                main.on_decision_assistant,
                main.on_products,
                main.on_suppliers,
                main.on_categories,
                main.on_locations,
                main.on_stats_dashboard,
                main.on_stats_consumption,
                main.on_stats_rotation,
                main.on_stats_tat,
            )
            for open_page in page_openers:
                open_page()
                app.update()

            self.assertEqual(len(main.workspace.tabs()), 1 + len(page_openers))
            self.assertEqual(len(main.custom_menu_bar.winfo_children()), 7)

            buttons = []
            checkbuttons = []

            def walk(widget):
                for child in widget.winfo_children():
                    if child.winfo_class() == "TButton":
                        buttons.append(child)
                    elif child.winfo_class() == "TCheckbutton":
                        checkbuttons.append(child)
                    walk(child)

            walk(main)
            self.assertTrue(buttons)
            self.assertTrue(all(str(button.cget("text")).strip() for button in buttons))
            self.assertTrue(checkbuttons)

            while len(main.workspace.tabs()) > 1:
                main.workspace.select(main.workspace.tabs()[-1])
                main.close_current_workspace_page()
                app.update()
            self.assertEqual(len(main.workspace.tabs()), 1)
        finally:
            try:
                app.nametowidget(".main").on_window_close()
            except Exception:
                app.destroy()

    @staticmethod
    def _login_viewer(dialog):
        dialog.username.set("viewer")
        dialog.password.set("Viewer123")
        dialog.login()

    def test_viewer_has_visible_read_only_interface(self):
        app = App(db_path_override=str(self.db), login_automation=self._login_viewer)
        try:
            app.update()
            main = app.nametowidget(".main")
            self.assertEqual(main.engine.current_user["role"], "viewer")
            self.assertIn("只读用户", main.status_bar_text.get())
            main.on_products()
            app.update()
            product_page = main.workspace.nametowidget("products")
            states = {
                str(child.cget("text")): str(child.cget("state"))
                for child in product_page.winfo_children()[0].winfo_children()[-1].winfo_children()
                if child.winfo_class() == "TButton"
            }
            self.assertEqual(states.get("新增"), "disabled")
            self.assertEqual(states.get("编辑"), "disabled")
            self.assertNotEqual(states.get("刷新"), "disabled")
        finally:
            try:
                app.nametowidget(".main").on_window_close()
            except Exception:
                app.destroy()


if __name__ == "__main__":
    unittest.main()
