# -*- coding: utf-8 -*-
"""
Tools Module - Style and utilities for Inventarium.

This module provides style configuration and helper methods.
Used as a mixin class inherited by Engine.

Author: 1966bc (Giuseppe Costanzi)
License: GNU GPL v3
Version: I (SQLite Edition)
"""
import tkinter as tk
from tkinter import ttk
from tkinter import font as tkfont
from typing import List


class Tools:
    """Style configuration and utilities."""

    # Palette follows the UI wireframe in the design specification.
    NAVY = "#1E3F68"
    BLUE = "#5B9BD5"
    LIGHT_BLUE = "#D6E2F3"
    CANVAS = "#F7F9FC"
    PANEL = "#EEF2F6"
    WHITE = "#FFFFFF"
    TEXT = "#1F2937"
    MUTED = "#64748B"
    GREEN = "#70AD47"
    ORANGE = "#ED7D31"
    RED = "#C62828"
    BASE_BG_RGB = (247, 249, 252)

    def __init__(self) -> None:
        """Initialize shared style instance."""
        self._style = ttk.Style()

    def __str__(self) -> str:
        return f"class: {self.__class__.__name__}"

    def set_style(self, style: ttk.Style) -> None:
        """Set a unified theme and styles for the application widgets."""
        style.theme_use("clam")

        bg_color = self.CANVAS
        font = ("Microsoft YaHei UI", 10)
        style.configure(".", background=bg_color, foreground=self.TEXT, font=font)

        style.configure("TFrame", background=bg_color)
        style.configure("TLabel", background=bg_color, foreground=self.TEXT)
        style.configure("Content.TFrame", background=self.WHITE)
        style.configure("Sidebar.TFrame", background=self.PANEL)
        style.configure("Header.TFrame", background=self.NAVY)
        style.configure("HeaderTitle.TLabel", background=self.NAVY,
                        foreground=self.WHITE, font=("Microsoft YaHei UI", 15, "bold"))
        style.configure("HeaderNav.TLabel", background=self.NAVY,
                        foreground=self.WHITE, font=("Microsoft YaHei UI", 10, "bold"))
        style.configure("SidebarTitle.TLabel", background=self.PANEL,
                        foreground=self.NAVY, font=("Microsoft YaHei UI", 11, "bold"))
        style.configure("SidebarGroup.TLabel", background=self.PANEL,
                        foreground=self.MUTED, font=("Microsoft YaHei UI", 9, "bold"))
        style.configure("Title.TLabel", background=self.WHITE,
                        foreground=self.NAVY, font=("Microsoft YaHei UI", 18, "bold"))
        style.configure("Body.TLabel", background=self.WHITE, foreground=self.TEXT)

        # Treeview styling
        style.configure("Treeview", background=self.WHITE, fieldbackground=self.WHITE,
                        foreground=self.TEXT, rowheight=28)
        style.map("Treeview",
                  background=[("selected", self.NAVY)],
                  foreground=[("selected", self.WHITE)])

        style.configure("Treeview.Heading",
                        background=self.LIGHT_BLUE,
                        foreground=self.TEXT,
                        relief=tk.FLAT,
                        padding=(6, 7),
                        font=("Microsoft YaHei UI", 10, "bold"))
        style.map("Treeview.Heading", background=[("active", "#C5D6ED")])

        style.layout("Treeview", [('Treeview.treearea', {'sticky': 'nswe'})])

        # StatusBar styling
        style.configure("StatusBar.TFrame",
                        relief=tk.FLAT,
                        padding=4,
                        background=self.NAVY)

        style.configure("StatusBar.TLabel",
                        background=self.NAVY,
                        foreground=self.WHITE,
                        padding=(6, 4),
                        relief=tk.SUNKEN,
                        font=("Microsoft YaHei UI", 11, "bold"))

        # Application widget styles
        style.configure("App.TLabel",
                        background=bg_color,
                        padding=2,
                        anchor=tk.W,
                        font=font)

        style.configure("App.TLabelframe",
                        background=bg_color,
                        relief=tk.GROOVE,
                        padding=2,
                        foreground=self.NAVY,
                        font=("Microsoft YaHei UI", 10, "bold"))

        style.configure("App.TLabelframe.Label",
                        background=bg_color,
                        font=font)

        style.configure("Buttons.TFrame",
                        background=bg_color,
                        padding=8,
                        relief=tk.GROOVE)

        style.configure("App.TFrame",
                        background=bg_color,
                        padding=8,
                        relief=tk.GROOVE)

        style.configure("App.TRadiobutton",
                        background=bg_color,
                        padding=4,
                        font=font)

        style.configure("App.TCheckbutton",
                        background=bg_color,
                        padding=4,
                        font=font)
        self._install_checkmark_indicator(style)

        style.configure("App.TCombobox",
                        font="TkFixedFont")

        style.configure("App.TButton", background=self.BLUE, foreground=self.WHITE,
                        font=("Microsoft YaHei UI", 10, "bold"), padding=(10, 6))
        style.map("App.TButton",
                  background=[("pressed", "#3E7FB8"), ("active", "#4C8FC8"),
                              ("disabled", "#CBD5E1")],
                  foreground=[("disabled", "#64748B")])
        style.configure("Nav.TButton", background=self.WHITE, foreground=self.NAVY,
                        anchor=tk.W, padding=(10, 6), font=font)
        style.map("Nav.TButton",
                  background=[("pressed", self.LIGHT_BLUE), ("active", "#E0EAF6")],
                  foreground=[("active", self.NAVY)])
        style.configure("Success.TButton", background=self.GREEN, foreground=self.WHITE,
                        font=("Microsoft YaHei UI", 10, "bold"), padding=(10, 6))
        style.map("Success.TButton",
                  background=[("active", "#5E963C"), ("disabled", "#CBD5E1")],
                  foreground=[("disabled", "#475569")])
        style.configure("Warning.TButton", background=self.ORANGE, foreground=self.WHITE,
                        font=("Microsoft YaHei UI", 10, "bold"), padding=(10, 6))
        style.map("Warning.TButton",
                  background=[("active", "#D96C25"), ("disabled", "#CBD5E1")],
                  foreground=[("disabled", "#475569")])
        style.configure("Secondary.TButton", background="#D9D9D9", foreground=self.TEXT,
                        font=font, padding=(10, 6))
        style.map("Secondary.TButton", background=[("active", "#C7C7C7")])
        style.configure("Exit.TButton", background=self.RED, foreground=self.WHITE,
                        font=("Microsoft YaHei UI", 10, "bold"), padding=(10, 6))
        style.map("Exit.TButton", background=[("pressed", "#8E1B1B"), ("active", "#A92222")])

        style.configure("TNotebook", background=bg_color, borderwidth=0)
        style.configure("TNotebook.Tab", background=self.PANEL, foreground=self.TEXT,
                        padding=(12, 7), font=font)
        style.map("TNotebook.Tab",
                  background=[("selected", self.WHITE), ("active", self.LIGHT_BLUE)],
                  foreground=[("selected", self.NAVY)])

    def fit_treeview_headings(self, root, horizontal_padding: int = 28) -> None:
        """Keep translated Treeview headings readable at any Windows DPI scale.

        Tk column widths are pixels, while the original screens used fixed values
        sized for short English captions.  Measure the active heading font and
        raise each column's width/minimum only when its translated caption needs
        more room.
        """
        style = ttk.Style(root)
        heading_font = style.lookup("Treeview.Heading", "font") or "TkDefaultFont"
        font = tkfont.Font(root=root, font=heading_font)

        def walk(widget):
            for child in widget.winfo_children():
                if isinstance(child, ttk.Treeview):
                    for column in child.cget("columns"):
                        caption = str(child.heading(column, "text") or "")
                        required = font.measure(caption) + horizontal_padding
                        current = int(child.column(column, "width"))
                        minimum = int(child.column(column, "minwidth"))
                        child.column(
                            column,
                            width=max(current, required),
                            minwidth=max(minimum, required),
                        )
                walk(child)

        walk(root)

    def _install_checkmark_indicator(self, style: ttk.Style) -> None:
        """Use a conventional tick instead of clam's cross indicator."""
        unchecked = tk.PhotoImage(width=18, height=18)
        checked = tk.PhotoImage(width=18, height=18)

        for image in (unchecked, checked):
            image.put(self.WHITE, to=(0, 0, 18, 18))
            image.put(self.MUTED, to=(1, 1, 17, 2))
            image.put(self.MUTED, to=(1, 16, 17, 17))
            image.put(self.MUTED, to=(1, 1, 2, 17))
            image.put(self.MUTED, to=(16, 1, 17, 17))

        checked.put(self.BLUE, to=(2, 2, 16, 16))
        # Draw a two-pixel white check mark: (4,9) -> (8,13) -> (14,5).
        tick_pixels = (
            (4, 9), (5, 10), (6, 11), (7, 12), (8, 13),
            (8, 12), (9, 11), (10, 10), (11, 9), (12, 8), (13, 7), (14, 6),
        )
        for x, y in tick_pixels:
            checked.put(self.WHITE, to=(x, y, x + 2, y + 2))

        # Keep references for the lifetime of the Engine/style.
        self._checkbox_images = (unchecked, checked)
        try:
            style.element_create(
                "Course.Checkbutton.indicator", "image", unchecked,
                ("selected", checked),
            )
        except tk.TclError:
            pass

        layout = [
            ("Checkbutton.padding", {
                "sticky": "nswe",
                "children": [
                    ("Course.Checkbutton.indicator", {"side": "left", "sticky": ""}),
                    ("Checkbutton.focus", {
                        "side": "left", "sticky": "w",
                        "children": [("Checkbutton.label", {"sticky": "nswe"})],
                    }),
                ],
            }),
        ]
        style.layout("App.TCheckbutton", layout)
        style.layout("TCheckbutton", layout)

    def create_button(self, parent, text: str, command, width: int = 10,
                       underline: int = 0, **kwargs) -> ttk.Button:
        """
        Create a standard application button.

        Args:
            parent: Parent widget
            text: Button text
            command: Callback function
            width: Button width (default 10)
            underline: Index of character to underline for Alt+key (default 0)
            **kwargs: Additional button options

        Returns:
            ttk.Button with standard application style
        """
        btn = ttk.Button(
            parent,
            text=text,
            command=command,
            width=width,
            underline=underline,
            style="App.TButton",
            **kwargs
        )
        return btn

    def get_rgb(self, r: int, g: int, b: int) -> str:
        """Convert RGB integers to a Tkinter-friendly hex color."""
        return "#%02x%02x%02x" % (r, g, b)

    def get_base_bg_color_hex(self) -> str:
        """Returns the application's base background color in Tkinter hex format."""
        return self.get_rgb(*self.BASE_BG_RGB)

    def fixed_map(self, option: str) -> List[tuple]:
        """Fix style map for Treeview to support themed widgets in Tk 8.6.9."""
        style = ttk.Style()
        return [elm for elm in style.map('Treeview', query_opt=option)]

    def get_validate_integer(self, caller) -> tuple:
        """Return validation tuple for integer fields."""
        return (caller.register(self.validate_integer), '%d', '%P', '%S')

    def validate_integer(self, action: str, value_if_allowed: str, text: str) -> bool:
        """Validate integer input in real time."""
        if action == '1':  # Insert
            if text in '0123456789':
                try:
                    int(value_if_allowed)
                    return True
                except ValueError:
                    return False
            return False
        return True

    def get_validate_float(self, caller) -> tuple:
        """Return validation tuple for float fields."""
        return (caller.register(self.validate_float), '%d', '%P', '%S')

    def validate_float(self, action: str, value_if_allowed: str, text: str) -> bool:
        """Validate float input in real time. Accepts comma or dot as decimal separator."""
        if action == '1':  # Insert
            if text in '0123456789.,':
                # Replace comma with dot for validation
                test_value = value_if_allowed.replace(',', '.')
                # Allow single dot/comma even if not yet a valid float
                if test_value == '.' or test_value == '':
                    return True
                try:
                    float(test_value)
                    return True
                except ValueError:
                    return False
            return False
        return True

    @staticmethod
    def clean_text(value: str, compress: bool = True) -> str:
        """
        Normalize a textual input.

        Operations:
            - Strip leading/trailing whitespace.
            - Optionally collapse multiple internal spaces.

        Args:
            value: Raw string value.
            compress: If True, collapse multiple spaces into a single one.

        Returns:
            Normalized string (empty string if input is falsy).
        """
        if not value:
            return ""

        s = value.strip()

        if compress:
            s = " ".join(s.split())

        return s

    def center_window(self, window) -> None:
        """Center a window relative to its parent."""
        window.update_idletasks()
        parent = window.parent
        parent_x = parent.winfo_rootx()
        parent_y = parent.winfo_rooty()
        parent_width = parent.winfo_width()
        parent_height = parent.winfo_height()
        # Use reqwidth/reqheight - works even when window is withdrawn
        # Also consider minsize if set (returns (0,0) if not set)
        min_w, min_h = window.wm_minsize()
        width = max(window.winfo_reqwidth(), min_w)
        height = max(window.winfo_reqheight(), min_h)
        x = parent_x + (parent_width - width) // 2
        y = parent_y + (parent_height - height) // 2
        window.geometry(f"{width}x{height}+{x}+{y}")
