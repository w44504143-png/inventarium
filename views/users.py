"""Administrator-only local user management dialog."""
import sqlite3
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog

from auth import ROLE_LABELS
from views.child_view import ChildView


class UI(ChildView):
    def __init__(self, parent):
        super().__init__(parent, name="users")
        self.title("用户与权限管理")
        self.geometry("760x460")
        self.resizable(True, True)
        self._build()
        self.load_users()
        self.show()

    def _build(self):
        frame = ttk.Frame(self, padding=12)
        frame.pack(fill=tk.BOTH, expand=True)
        cols = ("username", "display_name", "role", "active", "last_login")
        self.tree = ttk.Treeview(frame, columns=cols, show="headings", height=14)
        for col, label, width in zip(cols, ("用户名", "姓名", "角色", "状态", "最后登录"), (120, 140, 100, 80, 180)):
            self.tree.heading(col, text=label)
            self.tree.column(col, width=width, anchor=tk.CENTER)
        self.tree.pack(fill=tk.BOTH, expand=True)

        form = ttk.LabelFrame(frame, text="新增用户", padding=8)
        form.pack(fill=tk.X, pady=(10, 6))
        self.username = tk.StringVar()
        self.display_name = tk.StringVar()
        self.role = tk.StringVar(value="operator")
        ttk.Label(form, text="用户名").grid(row=0, column=0, padx=4)
        ttk.Entry(form, textvariable=self.username, width=16).grid(row=0, column=1, padx=4)
        ttk.Label(form, text="姓名").grid(row=0, column=2, padx=4)
        ttk.Entry(form, textvariable=self.display_name, width=18).grid(row=0, column=3, padx=4)
        ttk.Label(form, text="角色").grid(row=0, column=4, padx=4)
        ttk.Combobox(form, textvariable=self.role, state="readonly", width=12,
                     values=("admin", "operator", "viewer")).grid(row=0, column=5, padx=4)
        ttk.Button(form, text="新增", command=self.add_user, style="App.TButton").grid(row=0, column=6, padx=8)

        actions = ttk.Frame(frame)
        actions.pack(fill=tk.X)
        ttk.Button(actions, text="启用/停用", command=self.toggle_active).pack(side=tk.LEFT, padx=4)
        ttk.Button(actions, text="重置密码", command=self.reset_password).pack(side=tk.LEFT, padx=4)
        ttk.Button(actions, text="关闭", command=self.on_cancel, style="Secondary.TButton").pack(side=tk.RIGHT, padx=4)

    def load_users(self):
        self.tree.delete(*self.tree.get_children())
        for row in self.engine.auth.list_users():
            self.tree.insert("", tk.END, iid=str(row["user_id"]), values=(
                row["username"], row["display_name"], ROLE_LABELS[row["role"]],
                "启用" if row["active"] else "停用", row["last_login"] or "从未登录",
            ))

    def add_user(self):
        password = simpledialog.askstring("初始密码", "请输入至少 8 位初始密码：", show="●", parent=self)
        if not password:
            return
        try:
            self.engine.auth.create_user(self.username.get(), self.display_name.get(), self.role.get(), password)
        except (ValueError, sqlite3.IntegrityError) as exc:
            messagebox.showerror("新增失败", str(exc), parent=self)
            return
        self.username.set("")
        self.display_name.set("")
        self.load_users()

    def _selected_id(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showwarning("用户管理", "请先选择用户。", parent=self)
            return None
        return int(selected[0])

    def toggle_active(self):
        user_id = self._selected_id()
        if user_id is None or user_id == self.engine.current_user["user_id"]:
            return
        active = self.tree.item(str(user_id), "values")[3] != "启用"
        self.engine.auth.set_active(user_id, active)
        self.load_users()

    def reset_password(self):
        user_id = self._selected_id()
        if user_id is None:
            return
        password = simpledialog.askstring("重置密码", "请输入至少 8 位新密码：", show="●", parent=self)
        if not password:
            return
        try:
            self.engine.auth.reset_password(user_id, password)
        except ValueError as exc:
            messagebox.showerror("重置失败", str(exc), parent=self)
            return
        messagebox.showinfo("用户管理", "密码已重置，用户下次登录必须修改密码。", parent=self)

