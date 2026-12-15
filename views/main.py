#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Main Window for Inventarium - Laboratory Inventory Management System.

This module provides the main application window with menu and toolbar
for managing laboratory inventory, requests, and deliveries.

Author: 1966bc (Giuseppe Costanzi)
License: GNU GPL v3
Version: I (SQLite Edition)
"""
import tkinter as tk
from tkinter import ttk
from tkinter import messagebox

from i18n import _, LANGUAGES

from views import warehouse
from views import products
from views import categories
from views import suppliers
from views import locations
from views import conservations
from views import requests
from views import delivery
from views import stocks
from views import settings
from views import expiring
from views import barcode
from views import stats_dashboard
from views import stats_consumption
from views import stats_rotation
from views import stats_tat
from views import stats_suppliers
from views import stats_expiring
from views import custom_label
from views import funding_sources
from views import memos
from views import deliberations
from views import prices
from views import package_fundings
from views import report_fundings
from views import decision_assistant
from views import users


class Main(tk.Toplevel):
    """
    Main application window for Inventarium.

    Provides menu bar, toolbar, and status bar for accessing
    all inventory management functions.
    """

    def __init__(self, parent):
        super().__init__(name="main")

        self.protocol("WM_DELETE_WINDOW", self.on_window_close)
        self.parent = parent
        self.engine = self.nametowidget(".").engine
        self.status_bar_text = tk.StringVar()
        self.set_title()
        self.init_ui()
        self.init_toolbar()
        self.init_workspace()
        self.init_menu()
        self.init_status_bar()
        self.center_window()

    def set_title(self):
        """Set window title."""
        self.title(self.engine.app_title)

    def init_ui(self):
        """Initialize main UI frame."""
        self.main_frame = ttk.Frame(self)
        self.main_frame.pack(fill=tk.BOTH, expand=1)
        self.configure(background=self.engine.CANVAS)

        self.content_frame = ttk.Frame(self.main_frame)
        self.content_frame.pack(side=tk.TOP, fill=tk.BOTH, expand=True)

    def init_toolbar(self):
        """Create a compact navigation with only the most-used functions."""
        navigation = ttk.Frame(self.content_frame, style="Sidebar.TFrame", padding=(10, 10), width=205)
        navigation.pack(side=tk.LEFT, fill=tk.Y)
        navigation.pack_propagate(False)

        ttk.Label(
            navigation,
            text=_("Function Navigation"),
            style="SidebarTitle.TLabel",
        ).pack(fill=tk.X, pady=(0, 8))
        groups = (
            (_("Inventory Operations"), (
                (_("Stock Query"), self.on_warehouse),
                (_("Barcode / Label Status"), self.on_barcode),
                (_("Expiration Management"), self.on_expiring),
            )),
            (_("Purchasing Operations"), (
                (_("Purchase Requests"), self.on_open_requests),
                (_("Delivery Registration"), self.on_deliveries),
                (_("Inventory Decision Assistant"), self.on_decision_assistant),
            )),
            (_("Statistics"), (
                (_("Dashboard"), self.on_stats_dashboard),
            )),
        )

        for group_title, buttons in groups:
            ttk.Label(
                navigation,
                text=group_title,
                style="SidebarGroup.TLabel",
            ).pack(fill=tk.X, pady=(7, 2))
            for text, callback in buttons:
                ttk.Button(
                    navigation,
                    text=text,
                    command=callback,
                    style="Nav.TButton",
                ).pack(fill=tk.X, pady=1)

        ttk.Button(
            navigation,
            text=_("Exit"),
            command=self.on_window_close,
            style="Exit.TButton",
        ).pack(side=tk.BOTTOM, fill=tk.X, pady=(6, 0))
        ttk.Button(navigation, text=_("Settings"), command=self.on_settings,
                   style="Nav.TButton").pack(side=tk.BOTTOM, fill=tk.X, pady=1)
        ttk.Separator(navigation, orient=tk.HORIZONTAL).pack(side=tk.BOTTOM, fill=tk.X, pady=6)

    def init_workspace(self):
        """Create the single-window tab workspace for primary pages."""
        self.minsize(1050, 650)
        workspace_area = ttk.Frame(self.content_frame, style="Content.TFrame")
        workspace_area.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True, padx=(4, 0))

        self.workspace = ttk.Notebook(workspace_area)
        self.workspace.pack(side=tk.TOP, fill=tk.BOTH, expand=True)

        welcome = ttk.Frame(self.workspace, padding=28, style="Content.TFrame")
        ttk.Label(
            welcome,
            text=_("Laboratory Inventory Management System"),
            style="Title.TLabel",
        ).pack(anchor=tk.W, pady=(0, 12))
        ttk.Label(
            welcome,
            text=_("Choose a function from the left navigation. Business pages open here as tabs."),
            wraplength=680,
            style="Body.TLabel",
        ).pack(anchor=tk.W)
        self.workspace.add(welcome, text=_("Home"))
        self.welcome_page = welcome
        self.bind_all("<Control-w>", self.close_current_workspace_page)

    def open_workspace_page(self, page, title):
        """Add or focus a primary business page without another OS window."""
        if str(page) not in self.workspace.tabs():
            self.workspace.add(page, text=title)
        else:
            self.workspace.tab(page, text=title)
        self.workspace.select(page)
        page.focus_set()

    def close_workspace_page(self, page):
        """Close a workspace tab while keeping the application running."""
        try:
            if str(page) in self.workspace.tabs():
                self.workspace.forget(page)
            page.destroy()
        except tk.TclError:
            pass

    def close_current_workspace_page(self, evt=None):
        """Close the selected business tab; keep the Home tab available."""
        selected = self.workspace.select()
        if not selected or selected == str(self.welcome_page):
            return
        try:
            page = self.nametowidget(selected)
            if hasattr(page, "on_cancel"):
                page.on_cancel()
            else:
                self.close_workspace_page(page)
        except (KeyError, tk.TclError):
            pass

    def init_menu(self):
        """Initialize a custom menu bar whose typography works on Windows."""
        menu_font = ("Microsoft YaHei UI", 11)
        top_menu_font = ("Microsoft YaHei UI", 12)
        self.option_add("*Menu.font", menu_font)
        menu_bar = tk.Frame(self.main_frame, background=self.engine.WHITE,
                            highlightthickness=0, bd=0)
        menu_bar.pack(side=tk.TOP, fill=tk.X, before=self.content_frame)

        def add_top_menu(label):
            button = tk.Menubutton(
                menu_bar,
                text=label,
                underline=999,
                font=top_menu_font,
                background=self.engine.WHITE,
                foreground=self.engine.TEXT,
                activebackground=self.engine.LIGHT_BLUE,
                activeforeground=self.engine.NAVY,
                relief=tk.FLAT,
                borderwidth=0,
                padx=12,
                pady=7,
                cursor="hand2",
            )
            menu = tk.Menu(button, tearoff=0, font=menu_font)
            button.configure(menu=menu)
            button.pack(side=tk.LEFT)
            return menu

        # File menu
        m_file = add_top_menu(_("File"))
        m_file.add_command(label=_("Settings"), underline=0, command=self.on_settings)
        m_file.add_command(label="用户与权限", command=self.on_users)

        # Database submenu
        m_database = tk.Menu(m_file, tearoff=0)
        m_file.add_cascade(label=_("Database"), underline=0, menu=m_database)
        m_database.add_command(label=_("Configure"), underline=0, command=self.on_config_database)
        m_database.add_command(label=_("Backup"), underline=0, command=self.on_backup)
        m_database.add_command(label=_("Compact"), underline=0, command=self.on_vacuum)

        m_file.add_command(label=_("Log"), underline=0, command=self.on_log)
        m_file.add_separator()
        m_file.add_command(label=_("Custom Label"), underline=0, command=self.on_custom_label)
        m_file.add_separator()

        # Language submenu
        m_lang = tk.Menu(m_file, tearoff=0)
        m_file.add_cascade(label=_("Language"), underline=0, menu=m_lang)
        current_lang = self.engine.get_setting("language", "it")
        self.language_var = tk.StringVar(value=current_lang)
        for code, name in LANGUAGES.items():
            m_lang.add_radiobutton(
                label=name,
                command=lambda c=code: self.on_change_language(c),
                value=code,
                variable=self.language_var
            )

        m_file.add_separator()
        m_file.add_command(label=_("Exit"), underline=0, command=self.on_exit)

        # Warehouse menu
        m_warehouse = add_top_menu(_("Warehouse"))
        m_warehouse.add_command(label=_("Stock"), underline=0, command=self.on_warehouse)
        m_warehouse.add_command(label=_("Print Stock"), underline=0, command=self.on_stocks)
        m_warehouse.add_command(label=_("Unload"), underline=0, command=self.on_barcode)
        m_warehouse.add_separator()
        m_warehouse.add_command(label=_("Expiring"), underline=0, command=self.on_expiring)
        m_warehouse.add_command(label=_("Memos"), underline=0, command=self.on_memos)

        # Requests menu
        m_requests = add_top_menu(_("Requests"))
        m_requests.add_command(label=_("Requests"), underline=0, command=self.on_open_requests)
        m_requests.add_separator()
        m_requests.add_command(label=_("Deliveries"), underline=0, command=self.on_deliveries)
        m_requests.add_separator()
        m_requests.add_command(label=_("Inventory Decision Assistant"), command=self.on_decision_assistant)

        # Admin menu
        m_admin = add_top_menu(_("Master Data"))
        m_admin.add_command(label=_("Products"), underline=0, command=self.on_products)
        m_admin.add_command(label=_("Suppliers"), underline=0, command=self.on_suppliers)
        m_admin.add_command(label=_("Categories"), underline=0, command=self.on_categories)
        m_admin.add_command(label=_("Storage Conditions"), underline=0, command=self.on_conservations)
        m_admin.add_command(label=_("Locations"), underline=0, command=self.on_locations)
        m_admin.add_command(label=_("Funding Sources"), underline=0, command=self.on_funding_sources)

        # Purchases menu
        m_purchases = add_top_menu(_("Purchases"))
        m_purchases.add_command(label=_("Deliberations"), underline=0, command=self.on_deliberations)
        m_purchases.add_command(label=_("Price List"), underline=0, command=self.on_prices)
        m_purchases.add_separator()
        m_purchases.add_command(label=_("Package Fundings"), underline=0, command=self.on_package_fundings)
        m_purchases.add_separator()
        m_purchases.add_command(label=_("Fundings Report"), underline=0, command=self.on_report_fundings)

        # Statistics menu
        m_stats = add_top_menu(_("Statistics"))
        m_stats.add_command(label=_("Dashboard"), underline=0, command=self.on_stats_dashboard)
        m_stats.add_separator()
        m_stats.add_command(label=_("Consumption"), underline=0, command=self.on_stats_consumption)
        m_stats.add_command(label=_("Rotation"), underline=0, command=self.on_stats_rotation)
        m_stats.add_command(label=_("Times (TAT)"), underline=0, command=self.on_stats_tat)
        m_stats.add_separator()
        m_stats.add_command(label=_("Suppliers"), underline=0, command=self.on_stats_suppliers)
        m_stats.add_command(label=_("Expiring"), underline=0, command=self.on_stats_expiring)

        # Help menu
        m_help = add_top_menu("?")
        m_help.add_command(label=_("About"), underline=0, command=self.on_about)
        m_help.add_command(label=_("License"), underline=0, command=self.on_license)
        m_help.add_separator()
        m_help.add_command(label=_("Python Version"), underline=0, command=self.on_python_version)
        m_help.add_command(label=_("Tkinter Version"), underline=0, command=self.on_tkinter_version)

        self.custom_menu_bar = menu_bar

    def init_status_bar(self):
        """Initialize status bar."""
        self.refresh_status_bar()
        self.status = ttk.Label(
            self,
            textvariable=self.status_bar_text,
            style="StatusBar.TLabel"
        )
        self.status.pack(side=tk.BOTTOM, fill=tk.X)

    def refresh_status_bar(self):
        """Refresh organization details immediately after settings change."""
        company = _(self.engine.get_setting("company_name", ""))
        lab = _(self.engine.get_setting("lab_name", ""))
        if company and lab:
            status_text = f"{company} - {lab}"
        elif company:
            status_text = company
        elif lab:
            status_text = lab
        else:
            status_text = f"{_('Ready')} - {self.engine.get_today()}"
        if self.engine.current_user:
            status_text += f"　|　{self.engine.current_user['display_name']}（{self.engine.current_role_label()}）"
        self.status_bar_text.set(status_text)

    def on_open(self):
        """Called when window opens."""
        self.engine.dict_instances["main"] = self

    # -------------------------------------------------------------------------
    # Menu callbacks - Warehouse
    # -------------------------------------------------------------------------

    def on_warehouse(self):
        """Open stock view."""
        obj = warehouse.UI(self)
        obj.on_open()

    def on_stocks(self):
        obj = stocks.UI(self)
        obj.on_open()

    def on_expiring(self):
        """Show expiring batches."""
        obj = expiring.UI(self)
        obj.on_open()

    def on_memos(self):
        """Open memos board."""
        memos.UI(self)

    def on_barcode(self):
        """Open barcode scanner to unload labels."""
        obj = barcode.UI(self)
        obj.on_open()

    def on_custom_label(self):
        """Open custom label generator."""
        if not self.engine.is_printer_enabled():
            messagebox.showinfo(
                self.engine.app_title,
                _("Printing disabled on this workstation."),
                parent=self
            )
            return
        obj = custom_label.UI(self)
        obj.on_open()

    # -------------------------------------------------------------------------
    # Menu callbacks - Requests
    # -------------------------------------------------------------------------

    def on_open_requests(self):
        """View open requests."""
        obj = requests.UI(self)
        obj.on_open()

    def on_deliveries(self):
        """Manage deliveries."""
        obj = delivery.UI(self)
        obj.on_open()

    def on_decision_assistant(self):
        """Open deterministic inventory and purchase-gap assistant."""
        decision_assistant.UI(self)

    # -------------------------------------------------------------------------
    # Menu callbacks - Admin
    # -------------------------------------------------------------------------

    def on_products(self):
        """Open products management."""
        obj = products.UI(self)
        obj.on_open()

    def on_suppliers(self):
        """Manage suppliers."""
        obj = suppliers.UI(self)
        obj.on_open()

    def on_categories(self):
        """Manage categories."""
        obj = categories.UI(self)
        obj.on_open()

    def on_conservations(self):
        """Manage conservations."""
        obj = conservations.UI(self)
        obj.on_open()

    def on_locations(self):
        """Manage locations."""
        obj = locations.UI(self)
        obj.on_open()

    def on_funding_sources(self):
        """Manage funding sources."""
        obj = funding_sources.UI(self)
        obj.on_open()

    # -------------------------------------------------------------------------
    # Menu callbacks - Purchases
    # -------------------------------------------------------------------------

    def on_deliberations(self):
        """Manage deliberations."""
        obj = deliberations.UI(self)
        obj.on_open()

    def on_prices(self):
        """Manage price list."""
        obj = prices.UI(self)
        obj.on_open()

    def on_package_fundings(self):
        """Manage package funding sources."""
        obj = package_fundings.UI(self)
        obj.on_open()

    def on_report_fundings(self):
        """Show funding sources report."""
        obj = report_fundings.UI(self)
        obj.on_open()

    # -------------------------------------------------------------------------
    # Menu callbacks - Statistics
    # -------------------------------------------------------------------------

    def on_stats_dashboard(self):
        """Open statistics dashboard."""
        obj = stats_dashboard.UI(self)
        obj.on_open()

    def on_stats_consumption(self):
        """Open consumption statistics."""
        obj = stats_consumption.UI(self)
        obj.on_open()

    def on_stats_rotation(self):
        """Open rotation/ABC analysis."""
        obj = stats_rotation.UI(self)
        obj.on_open()

    def on_stats_tat(self):
        """Open TAT analysis."""
        obj = stats_tat.UI(self)
        obj.on_open()

    def on_stats_suppliers(self):
        """Open suppliers analysis."""
        obj = stats_suppliers.UI(self)
        obj.on_open()

    def on_stats_expiring(self):
        """Open expiring analysis."""
        obj = stats_expiring.UI(self)
        obj.on_open()

    # -------------------------------------------------------------------------
    # Menu callbacks - Help
    # -------------------------------------------------------------------------

    def on_about(self):
        """Show about dialog."""
        import inventarium
        msg = (
            f"{self.engine.app_title}\n\n"
            f"版本：{inventarium.__version__}\n"
            f"发布日期：{inventarium.__date__}\n"
            f"状态：{_(inventarium.__status__)}\n\n"
            f"作者：{inventarium.__author__}\n"
            f"邮箱：{inventarium.__email__}\n\n"
            f"许可证：{inventarium.__license__}\n"
            f"{inventarium.__copyright__}"
        )
        messagebox.showinfo(self.engine.app_title, msg, parent=self)

    def on_python_version(self):
        """Show Python version."""
        import sys
        msg = "Python 版本：" + ".".join(map(str, sys.version_info[:3]))
        messagebox.showinfo(self.engine.app_title, msg, parent=self)

    def on_tkinter_version(self):
        """Show Tkinter version."""
        msg = f"Tkinter 补丁版本：\n{self.tk.call('info', 'patchlevel')}"
        messagebox.showinfo(self.engine.app_title, msg, parent=self)

    def on_license(self):
        """Show license window."""
        from views.license import UI
        ui = UI(self)
        ui.on_open()

    # -------------------------------------------------------------------------
    # Utility methods
    # -------------------------------------------------------------------------

    def on_todo(self, feature):
        """Placeholder for unimplemented features."""
        msg = f"{feature}\n\nTo be implemented..."
        messagebox.showinfo(self.engine.app_title, msg, parent=self)

    def on_settings(self):
        """Open settings dialog."""
        if not self.engine.can("admin"):
            messagebox.showwarning(self.engine.app_title, "只有管理员可以修改系统设置。", parent=self)
            return
        obj = settings.UI(self)
        obj.on_open()

    def on_users(self):
        """Open administrator-only user management."""
        if not self.engine.can("admin"):
            messagebox.showwarning(self.engine.app_title, "只有管理员可以管理用户与权限。", parent=self)
            return
        users.UI(self)

    def on_config_database(self):
        """Configure database path."""
        import inventarium

        # Get current path
        current_path = inventarium.load_db_path() or ""

        # Show config dialog
        dialog = inventarium.ConfigDialog(self)
        dialog.db_path.set(current_path)
        dialog.title(_("Configure Database Path"))
        self.wait_window(dialog)

        if dialog.result is not None and dialog.result != current_path:
            # Save new path
            inventarium.save_db_path(dialog.result)

            # Ask to restart
            if messagebox.askyesno(
                self.engine.app_title,
                _("Database path updated.") + "\n\n" +
                _("Restart the application to use the new database.") + "\n\n" +
                _("Restart now?"),
                parent=self
            ):
                self.nametowidget(".").on_exit(silent=True)

    def on_backup(self):
        """Backup database to user-selected location."""
        import shutil
        import datetime
        import inventarium
        from tkinter import filedialog

        # Generate default filename with timestamp
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        default_name = f"inventarium_backup_{timestamp}.db"

        # Ask user where to save
        filename = filedialog.asksaveasfilename(
            parent=self,
            defaultextension=".db",
            filetypes=[("SQLite Database", "*.db"), (_("All files"), "*.*")],
            initialfile=default_name,
            title=_("Save Database Backup")
        )

        if filename:
            try:
                # Get source database path from config
                source_db = inventarium.load_db_path()

                # Copy database
                shutil.copy2(source_db, filename)

                messagebox.showinfo(
                    self.engine.app_title,
                    _("Backup completed!") + f"\n\n{filename}",
                    parent=self
                )
            except Exception as e:
                messagebox.showerror(
                    self.engine.app_title,
                    _("Error during backup:") + f"\n{e}",
                    parent=self
                )

    def on_vacuum(self):
        """Compact the database using VACUUM."""
        import os
        import inventarium

        try:
            db_path = inventarium.load_db_path()
            size_before = os.path.getsize(db_path)

            # Run VACUUM
            self.engine.write("VACUUM")

            size_after = os.path.getsize(db_path)
            saved = size_before - size_after

            # Format sizes for display
            def fmt_size(s):
                if s >= 1024 * 1024:
                    return f"{s / (1024 * 1024):.1f} MB"
                elif s >= 1024:
                    return f"{s / 1024:.1f} KB"
                return f"{s} bytes"

            messagebox.showinfo(
                self.engine.app_title,
                f"{_('Database compacted!')}\n\n"
                f"{_('Before')}: {fmt_size(size_before)}\n"
                f"{_('After')}: {fmt_size(size_after)}\n"
                f"{_('Saved')}: {fmt_size(saved)}",
                parent=self
            )
        except Exception as e:
            messagebox.showerror(
                self.engine.app_title,
                f"{_('Error during compaction')}:\n{e}",
                parent=self
            )

    def on_log(self):
        """Open log file."""
        self.engine.get_log_file()

    def refresh(self):
        """Refresh main window data."""
        pass

    def center_window(self):
        """Center window on screen."""
        width = min(1180, self.winfo_screenwidth() - 40)
        height = min(760, self.winfo_screenheight() - 80)
        screen_width = self.winfo_screenwidth()
        screen_height = self.winfo_screenheight()
        x = (screen_width - width) // 2
        y = (screen_height - height) // 2
        self.geometry(f"{width}x{height}+{x}+{y}")

    def on_window_close(self):
        """Hide the window first, then close without a hidden prompt."""
        try:
            self.withdraw()
            self.update_idletasks()
        except tk.TclError:
            pass
        self.nametowidget(".").on_exit(silent=True, immediate=True)

    def on_change_language(self, lang_code):
        """Change application language (requires restart)."""
        current = self.engine.get_setting("language", "it")
        if lang_code == current:
            return

        # Save new language
        self.engine.set_setting("language", lang_code)

        # Ask to restart
        if messagebox.askyesno(
            self.engine.app_title,
            _("Application restart is required to apply the new language.\n\nRestart now?"),
            parent=self
        ):
            self.nametowidget(".").on_exit(silent=True)

    def on_exit(self):
        """Exit application."""
        self.nametowidget(".").on_exit()
