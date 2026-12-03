"""
Interactive UI Components (Phases C, D, F, G)
Provides non-blocking toasts, hover tooltips, searchable glossary window,
pre-trade confirmation modal, and visual safety risk meter.
"""

import tkinter as tk
from tkinter import ttk
from typing import Optional, Dict, Any, Callable

from ui.theme import (
    COLOR_BG_MAIN, COLOR_SURFACE_CARD, COLOR_SURFACE_ELEVATED,
    COLOR_BORDER, COLOR_TEXT_PRIMARY, COLOR_TEXT_SECONDARY, COLOR_TEXT_MUTED,
    COLOR_ACCENT_BLUE, COLOR_ACCENT_GREEN, COLOR_ACCENT_RED, COLOR_ACCENT_AMBER,
    COLOR_ACCENT_CYAN,
    FONT_BODY, FONT_BODY_BOLD, FONT_CAPTION, FONT_CAPTION_BOLD, FONT_HEADING, FONT_SUBHEADING
)
from ui.copy import GLOSSARY


# -----------------------------------------------------------------------------
# 1. TOOLTIP COMPONENT
# -----------------------------------------------------------------------------
class Tooltip:
    """Non-intrusive hover tooltip for any Tkinter/ttk widget."""

    def __init__(self, widget: tk.Widget, text: str, delay_ms: int = 400):
        self.widget = widget
        self.text = text
        self.delay_ms = delay_ms
        self.tip_window: Optional[tk.Toplevel] = None
        self._after_id = None

        self.widget.bind("<Enter>", self._schedule_tip)
        self.widget.bind("<Leave>", self._hide_tip)
        self.widget.bind("<ButtonPress>", self._hide_tip)

    def _schedule_tip(self, event=None):
        self._cancel_tip()
        self._after_id = self.widget.after(self.delay_ms, self._show_tip)

    def _cancel_tip(self):
        if self._after_id:
            self.widget.after_cancel(self._after_id)
            self._after_id = None

    def _show_tip(self):
        if self.tip_window or not self.text:
            return

        x = self.widget.winfo_rootx() + 15
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 5

        self.tip_window = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.wm_geometry(f"+{x}+{y}")
        tw.attributes("-topmost", True)

        frame = tk.Frame(tw, bg=COLOR_SURFACE_ELEVATED, highlightbackground=COLOR_BORDER, highlightthickness=1)
        frame.pack(fill="both", expand=True)

        lbl = tk.Label(
            frame,
            text=self.text,
            justify="left",
            bg=COLOR_SURFACE_ELEVATED,
            fg=COLOR_TEXT_PRIMARY,
            font=FONT_CAPTION,
            wraplength=280,
            padx=8,
            pady=5
        )
        lbl.pack()

    def _hide_tip(self, event=None):
        self._cancel_tip()
        if self.tip_window:
            self.tip_window.destroy()
            self.tip_window = None


def add_info_icon(parent: tk.Widget, tooltip_text: str, side: str = "left", padx: int = 4) -> tk.Label:
    """Renders a neat circular '?' help icon with instant hover tooltip."""
    lbl = tk.Label(
        parent,
        text="ⓘ",
        font=("Segoe UI", 9),
        fg=COLOR_TEXT_MUTED,
        bg=parent.cget("bg"),
        cursor="hand2"
    )
    lbl.pack(side=side, padx=padx)
    Tooltip(lbl, tooltip_text)
    return lbl


# -----------------------------------------------------------------------------
# 2. NON-BLOCKING TOAST NOTIFICATIONS (Phase G)
# -----------------------------------------------------------------------------
class ToastManager:
    """Displays floating non-blocking notification pills in the bottom-right corner."""

    def __init__(self, root: tk.Tk):
        self.root = root
        self.active_toasts = []

    def show(self, title: str, message: str, level: str = "INFO", duration_ms: int = 4000):
        toast = tk.Toplevel(self.root)
        toast.wm_overrideredirect(True)
        toast.attributes("-topmost", True)

        color_map = {
            "SUCCESS": (COLOR_ACCENT_GREEN, "✔"),
            "DANGER": (COLOR_ACCENT_RED, "🚨"),
            "WARNING": (COLOR_ACCENT_AMBER, "⚠️"),
            "INFO": (COLOR_ACCENT_BLUE, "ℹ")
        }
        accent, icon = color_map.get(level.upper(), (COLOR_ACCENT_BLUE, "ℹ"))

        card = tk.Frame(toast, bg=COLOR_SURFACE_CARD, highlightbackground=accent, highlightthickness=2)
        card.pack(fill="both", expand=True)

        header = tk.Frame(card, bg=COLOR_SURFACE_CARD)
        header.pack(fill="x", padx=10, pady=(6, 2))

        tk.Label(header, text=f"{icon} {title}", font=FONT_BODY_BOLD, fg=accent, bg=COLOR_SURFACE_CARD).pack(side="left")

        btn_close = tk.Label(header, text="✕", font=FONT_CAPTION, fg=COLOR_TEXT_MUTED, bg=COLOR_SURFACE_CARD, cursor="hand2")
        btn_close.pack(side="right")
        btn_close.bind("<Button-1>", lambda e: self._dismiss(toast))

        tk.Label(
            card, text=message, font=FONT_CAPTION, fg=COLOR_TEXT_SECONDARY,
            bg=COLOR_SURFACE_CARD, wraplength=260, justify="left"
        ).pack(anchor="w", padx=10, pady=(0, 8))

        # Position toast near bottom right of root
        toast.update_idletasks()
        rx = self.root.winfo_rootx() + self.root.winfo_width() - 310
        ry = self.root.winfo_rooty() + self.root.winfo_height() - (80 * (len(self.active_toasts) + 1))
        toast.wm_geometry(f"+{max(rx, 10)}+{max(ry, 10)}")

        self.active_toasts.append(toast)
        self.root.after(duration_ms, lambda: self._dismiss(toast))

    def _dismiss(self, toast):
        if toast in self.active_toasts:
            self.active_toasts.remove(toast)
        try:
            toast.destroy()
        except Exception:
            pass


# -----------------------------------------------------------------------------
# 3. SEARCHABLE GLOSSARY WINDOW (Phase C & G)
# -----------------------------------------------------------------------------
class GlossaryWindow(tk.Toplevel):
    """Searchable trading & algorithm glossary modal dialog."""

    def __init__(self, parent: tk.Widget):
        super().__init__(parent)
        self.title("Universal Algo-Trader — Plain-English Trading Glossary")
        self.geometry("640x520")
        self.configure(bg=COLOR_BG_MAIN)
        self.transient(parent)
        self.focus_force()

        header = tk.Frame(self, bg=COLOR_SURFACE_CARD, highlightbackground=COLOR_BORDER, highlightthickness=1)
        header.pack(fill="x", padx=14, pady=10)

        tk.Label(header, text="📖 TRADING GLOSSARY FOR BEGINNERS", font=FONT_HEADING, fg=COLOR_ACCENT_BLUE, bg=COLOR_SURFACE_CARD).pack(anchor="w", padx=12, pady=(10, 2))
        tk.Label(header, text="Search any trading term below to understand what it means and how the bot uses it.", font=FONT_CAPTION, fg=COLOR_TEXT_MUTED, bg=COLOR_SURFACE_CARD).pack(anchor="w", padx=12, pady=(0, 10))

        search_bar = tk.Frame(self, bg=COLOR_BG_MAIN)
        search_bar.pack(fill="x", padx=14, pady=(0, 8))

        tk.Label(search_bar, text="🔍 Search Term:", font=FONT_BODY_BOLD, fg=COLOR_TEXT_PRIMARY, bg=COLOR_BG_MAIN).pack(side="left", padx=(0, 8))
        self.var_search = tk.StringVar()
        entry = tk.Entry(search_bar, textvariable=self.var_search, font=FONT_BODY, bg=COLOR_SURFACE_ELEVATED, fg=COLOR_TEXT_PRIMARY, insertbackground=COLOR_TEXT_PRIMARY, relief="flat", highlightbackground=COLOR_BORDER, highlightthickness=1)
        entry.pack(side="left", fill="x", expand=True)
        entry.bind("<KeyRelease>", lambda e: self._refresh_list())

        content = tk.Frame(self, bg=COLOR_BG_MAIN)
        content.pack(fill="both", expand=True, padx=14, pady=(0, 10))

        # Terms listbox on left
        list_frame = tk.Frame(content, bg=COLOR_SURFACE_CARD, highlightbackground=COLOR_BORDER, highlightthickness=1, width=200)
        list_frame.pack(side="left", fill="y", padx=(0, 8))
        list_frame.pack_propagate(False)

        self.listbox = tk.Listbox(list_frame, bg=COLOR_SURFACE_CARD, fg=COLOR_TEXT_PRIMARY, selectbackground="#26354a", selectforeground="#ffffff", font=FONT_BODY, relief="flat", borderwidth=0)
        self.listbox.pack(fill="both", expand=True, padx=4, pady=4)
        self.listbox.bind("<<ListboxSelect>>", self._on_select_term)

        # Definition pane on right
        detail_frame = tk.Frame(content, bg=COLOR_SURFACE_CARD, highlightbackground=COLOR_BORDER, highlightthickness=1)
        detail_frame.pack(side="left", fill="both", expand=True)

        self.lbl_term = tk.Label(detail_frame, text="Select a term on the left", font=FONT_HEADING, fg=COLOR_ACCENT_CYAN, bg=COLOR_SURFACE_CARD)
        self.lbl_term.pack(anchor="w", padx=14, pady=(12, 2))

        self.lbl_cat = tk.Label(detail_frame, text="", font=FONT_CAPTION_BOLD, fg=COLOR_TEXT_MUTED, bg=COLOR_SURFACE_CARD)
        self.lbl_cat.pack(anchor="w", padx=14, pady=(0, 8))

        self.txt_desc = tk.Text(detail_frame, bg=COLOR_SURFACE_CARD, fg=COLOR_TEXT_SECONDARY, font=FONT_BODY, wrap="word", relief="flat", borderwidth=0)
        self.txt_desc.pack(fill="both", expand=True, padx=14, pady=(0, 12))

        self._refresh_list()

    def _refresh_list(self):
        query = self.var_search.get().strip().lower()
        self.listbox.delete(0, "end")
        for term in sorted(GLOSSARY.keys()):
            if not query or query in term.lower() or query in GLOSSARY[term]["summary"].lower():
                self.listbox.insert("end", term)
        if self.listbox.size() > 0:
            self.listbox.selection_set(0)
            self._on_select_term()

    def _on_select_term(self, event=None):
        sel = self.listbox.curselection()
        if not sel:
            return
        term = self.listbox.get(sel[0])
        item = GLOSSARY.get(term, {})
        self.lbl_term.config(text=term)
        self.lbl_cat.config(text=f"Category: {item.get('category', 'General')}")

        self.txt_desc.config(state="normal")
        self.txt_desc.delete("1.0", "end")
        self.txt_desc.insert("1.0", f"Summary:\n{item.get('summary', '')}\n\nHow it works:\n{item.get('details', '')}")
        self.txt_desc.config(state="disabled")


# -----------------------------------------------------------------------------
# 4. PRE-TRADE CONFIRMATION MODAL (Phase F)
# -----------------------------------------------------------------------------
class PreTradeConfirmDialog(tk.Toplevel):
    """Friendly pre-trade review modal showing exact risk, cost, and stop loss."""

    def __init__(self, parent: tk.Widget, symbol: str, qty: float, price: float, stop_loss: float, currency: str = "$"):
        super().__init__(parent)
        self.title("Confirm Practice Trade")
        self.geometry("440x360")
        self.configure(bg=COLOR_BG_MAIN)
        self.transient(parent)
        self.grab_set()
        self.confirmed = False

        cost = qty * price
        max_loss = max(cost - (qty * stop_loss), 0.0)
        loss_pct = (max_loss / cost * 100.0) if cost > 0 else 0.0

        card = tk.Frame(self, bg=COLOR_SURFACE_CARD, highlightbackground=COLOR_BORDER, highlightthickness=1)
        card.pack(fill="both", expand=True, padx=16, pady=16)

        tk.Label(card, text="🛒 REVIEW PRACTICE TRADE", font=FONT_HEADING, fg=COLOR_ACCENT_BLUE, bg=COLOR_SURFACE_CARD).pack(anchor="w", padx=14, pady=(12, 4))
        tk.Label(card, text="Verify the trade parameters below before the practice order is placed:", font=FONT_CAPTION, fg=COLOR_TEXT_MUTED, bg=COLOR_SURFACE_CARD).pack(anchor="w", padx=14, pady=(0, 12))

        # Details table
        rows = [
            ("Asset / Symbol:", symbol),
            ("Trade Action:", "BUY (Long position)"),
            ("Quantity:", f"{qty:g} units"),
            ("Estimated Price:", f"{currency}{price:,.2f}"),
            ("Total Trade Cost:", f"{currency}{cost:,.2f}"),
            ("Automatic Safety Stop (SL):", f"{currency}{stop_loss:,.2f}"),
            ("Maximum Potential Loss:", f"{currency}{max_loss:,.2f} (-{loss_pct:.1f}%)")
        ]
        for lbl_t, val_t in rows:
            r_frame = tk.Frame(card, bg=COLOR_SURFACE_CARD)
            r_frame.pack(fill="x", padx=14, pady=2)
            tk.Label(r_frame, text=lbl_t, font=FONT_BODY, fg=COLOR_TEXT_SECONDARY, bg=COLOR_SURFACE_CARD).pack(side="left")
            color = COLOR_ACCENT_RED if "Loss" in lbl_t else COLOR_TEXT_PRIMARY
            tk.Label(r_frame, text=val_t, font=FONT_BODY_BOLD, fg=color, bg=COLOR_SURFACE_CARD).pack(side="right")

        # Action buttons
        btn_box = tk.Frame(card, bg=COLOR_SURFACE_CARD)
        btn_box.pack(fill="x", padx=14, pady=(18, 12))

        btn_cancel = tk.Button(
            btn_box, text="Cancel", font=FONT_BODY,
            bg=COLOR_SURFACE_ELEVATED, fg=COLOR_TEXT_SECONDARY,
            relief="flat", cursor="hand2", padx=12, pady=6, command=self._on_cancel
        )
        btn_cancel.pack(side="left")

        btn_confirm = tk.Button(
            btn_box, text="✔ Confirm & Place Trade", font=FONT_BODY_BOLD,
            bg=COLOR_ACCENT_BLUE, fg="#ffffff", activebackground="#1f6feb",
            relief="flat", cursor="hand2", padx=14, pady=6, command=self._on_confirm
        )
        btn_confirm.pack(side="right")

    def _on_confirm(self):
        self.confirmed = True
        self.destroy()

    def _on_cancel(self):
        self.confirmed = False
        self.destroy()
