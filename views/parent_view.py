"""Embedded base class for primary Inventarium business pages."""
import tkinter as tk
from tkinter import ttk


class ParentView(ttk.Frame):
    """A primary page hosted in the main window's tab workspace."""

    _instance = None
    _VIEWER_WRITE_ACTIONS = {
        "新增", "编辑", "删除", "保存", "入库", "出库", "取消批次", "取消物资",
        "标签入库", "批次标签", "注销批次", "创建采购草稿", "确认选中建议",
        "add", "edit", "delete", "save", "create purchase draft",
        "confirm selected suggestion", "cancel batch", "cancel item",
    }

    def __new__(cls, parent, *args, **kwargs):
        if cls._instance is not None:
            try:
                if cls._instance.winfo_exists():
                    cls._instance.lift()
                    cls._instance.focus_set()
                    return cls._instance
            except Exception:
                pass
        obj = super().__new__(cls)
        cls._instance = obj
        return obj

    def __init__(self, parent, name=None):
        self._reusing = getattr(self, "_is_init", False)
        if self._reusing:
            self.parent = parent
            return

        main = self._find_main(parent)
        if main is None or not hasattr(main, "workspace"):
            raise RuntimeError("Primary pages require the Inventarium main workspace")

        super().__init__(main.workspace, name=name)
        self._is_init = True
        self.parent = parent
        self.main_window = main
        self.engine = main.engine
        self._page_title = name or self.__class__.__name__
        self.bind("<Escape>", self.on_cancel)

    @staticmethod
    def _find_main(widget):
        current = widget
        while current is not None:
            if hasattr(current, "workspace") and hasattr(current, "engine"):
                return current
            current = getattr(current, "parent", None)
        try:
            top = widget.winfo_toplevel()
            return top if hasattr(top, "workspace") else None
        except Exception:
            return None

    def show(self):
        self._apply_role_permissions()
        self.main_window.open_workspace_page(self, self._page_title)

    def _apply_role_permissions(self):
        """Expose read-only access in the UI as well as at the database layer."""
        if not self.engine.current_user or self.engine.current_user.get("role") != "viewer":
            return

        def walk(widget):
            for child in widget.winfo_children():
                if child.winfo_class() == "TButton":
                    text = str(child.cget("text")).strip().lower()
                    if text in self._VIEWER_WRITE_ACTIONS:
                        child.configure(state=tk.DISABLED)
                walk(child)

        walk(self)

    def title(self, value=None):
        if value is None:
            return self._page_title
        self._page_title = str(value)
        try:
            if str(self) in self.main_window.workspace.tabs():
                self.main_window.workspace.tab(self, text=self._page_title)
        except tk.TclError:
            pass

    def minsize(self, *args):
        return None

    def maxsize(self, *args):
        return None

    def resizable(self, *args):
        return None

    def attributes(self, *args):
        """Keep legacy page calls harmless now that pages are embedded."""
        return None

    def geometry(self, *args):
        return ""

    def protocol(self, *args):
        return None

    def withdraw(self):
        return None

    def deiconify(self):
        return None

    def lift(self, *args):
        try:
            self.main_window.workspace.select(self)
        except Exception:
            pass

    def focus_set(self):
        try:
            super().focus_set()
        except tk.TclError:
            pass

    def on_cancel(self, evt=None):
        try:
            self.main_window.close_workspace_page(self)
        except Exception:
            try:
                self.destroy()
            except tk.TclError:
                pass
        type(self)._instance = None
        self._is_init = False
