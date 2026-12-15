"""Login and mandatory password-change dialogs."""
import tkinter as tk
from tkinter import ttk, messagebox


class PasswordChangeDialog(tk.Toplevel):
    def __init__(self, parent, auth, user):
        super().__init__(parent)
        self.auth = auth
        self.user = user
        self.result = False
        self.title("首次登录修改密码")
        self.resizable(False, False)
        self.protocol("WM_DELETE_WINDOW", self.cancel)
        self.transient(parent)
        self.grab_set()

        frame = ttk.Frame(self, padding=20)
        frame.pack(fill=tk.BOTH, expand=True)
        ttk.Label(frame, text="首次登录必须修改初始密码。",
                  font=("Microsoft YaHei UI", 11, "bold")).grid(row=0, column=0, columnspan=2, pady=(0, 12))
        ttk.Label(frame, text="新密码：").grid(row=1, column=0, sticky=tk.W, pady=5)
        ttk.Label(frame, text="确认密码：").grid(row=2, column=0, sticky=tk.W, pady=5)
        self.password = tk.StringVar()
        self.confirm = tk.StringVar()
        first = ttk.Entry(frame, textvariable=self.password, show="●", width=28)
        first.grid(row=1, column=1, pady=5)
        ttk.Entry(frame, textvariable=self.confirm, show="●", width=28).grid(row=2, column=1, pady=5)
        ttk.Button(frame, text="保存新密码", command=self.save, style="App.TButton").grid(
            row=3, column=0, columnspan=2, sticky=tk.EW, pady=(12, 0)
        )
        first.focus_set()
        self.bind("<Return>", lambda _e: self.save())
        self.update_idletasks()
        self.geometry(f"+{(self.winfo_screenwidth()-self.winfo_width())//2}+{(self.winfo_screenheight()-self.winfo_height())//2}")

    def save(self):
        if self.password.get() != self.confirm.get():
            messagebox.showwarning("修改密码", "两次输入的密码不一致。", parent=self)
            return
        try:
            self.auth.change_password(self.user["user_id"], self.password.get())
        except ValueError as exc:
            messagebox.showwarning("修改密码", str(exc), parent=self)
            return
        self.user["must_change_password"] = False
        self.result = True
        self.destroy()

    def cancel(self):
        self.result = False
        self.destroy()


class LoginDialog(tk.Toplevel):
    def __init__(self, parent, auth):
        super().__init__(parent)
        self.auth = auth
        self.result = None
        self.title("Inventarium 用户登录")
        self.resizable(False, False)
        self.protocol("WM_DELETE_WINDOW", self.cancel)
        self.grab_set()

        frame = ttk.Frame(self, padding=24)
        frame.pack(fill=tk.BOTH, expand=True)
        ttk.Label(frame, text="实验室库存管理系统",
                  font=("Microsoft YaHei UI", 16, "bold")).grid(row=0, column=0, columnspan=2, pady=(0, 18))
        ttk.Label(frame, text="用户名：").grid(row=1, column=0, sticky=tk.W, pady=6)
        ttk.Label(frame, text="密码：").grid(row=2, column=0, sticky=tk.W, pady=6)
        self.username = tk.StringVar(value="admin")
        self.password = tk.StringVar()
        user_entry = ttk.Entry(frame, textvariable=self.username, width=30)
        user_entry.grid(row=1, column=1, pady=6)
        password_entry = ttk.Entry(frame, textvariable=self.password, show="●", width=30)
        password_entry.grid(row=2, column=1, pady=6)
        ttk.Button(frame, text="登录", command=self.login, style="App.TButton").grid(
            row=3, column=0, columnspan=2, sticky=tk.EW, pady=(14, 8)
        )
        ttk.Label(frame, text="首次使用：admin / Admin@123",
                  foreground="#64748B").grid(row=4, column=0, columnspan=2)
        password_entry.focus_set()
        self.bind("<Return>", lambda _e: self.login())
        self.bind("<Escape>", lambda _e: self.cancel())
        self.update_idletasks()
        self.geometry(f"+{(self.winfo_screenwidth()-self.winfo_width())//2}+{(self.winfo_screenheight()-self.winfo_height())//2}")

    def login(self):
        try:
            user = self.auth.authenticate(self.username.get(), self.password.get())
        except ValueError:
            user = None
        if not user:
            messagebox.showerror("登录失败", "用户名或密码错误，连续失败 5 次将锁定 5 分钟。", parent=self)
            self.password.set("")
            return
        if user["must_change_password"]:
            dialog = PasswordChangeDialog(self, self.auth, user)
            self.wait_window(dialog)
            if not dialog.result:
                return
        self.result = user
        self.destroy()

    def cancel(self):
        self.result = None
        self.destroy()

