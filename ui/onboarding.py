"""
Onboarding & First-Run Wizard (Phase B)
Provides the interactive Welcome Wizard, Persistent Getting-Started Checklist Card,
and Guided Tour Callouts for first-time traders.
"""

import tkinter as tk
from tkinter import ttk
from typing import Optional, Callable, Dict, Any

from ui.theme import (
    COLOR_BG_MAIN, COLOR_SURFACE_CARD, COLOR_SURFACE_ELEVATED,
    COLOR_BORDER, COLOR_TEXT_PRIMARY, COLOR_TEXT_SECONDARY, COLOR_TEXT_MUTED,
    COLOR_ACCENT_BLUE, COLOR_ACCENT_GREEN, COLOR_ACCENT_CYAN,
    FONT_HEADING, FONT_SUBHEADING, FONT_BODY, FONT_BODY_BOLD, FONT_CAPTION, FONT_CAPTION_BOLD
)
from ui.copy import MARKET_DESCRIPTIONS
from ui.presets import BEGINNER_PRESETS


# -----------------------------------------------------------------------------
# 1. WELCOME ONBOARDING WIZARD (Phase B.1)
# -----------------------------------------------------------------------------
class WelcomeWizard(tk.Toplevel):
    """Multi-step beginner walkthrough modal that runs on first launch or via Help menu."""

    def __init__(self, parent: tk.Widget, on_finish: Callable[[str, str], None]):
        super().__init__(parent)
        self.title("Welcome to Universal Algo-Trader")
        self.geometry("640x520")
        self.configure(bg=COLOR_BG_MAIN)
        self.transient(parent)
        self.grab_set()

        self.on_finish = on_finish
        self.current_step = 1
        self.selected_market = tk.StringVar(value="US_STOCKS")
        self.selected_preset = tk.StringVar(value="cautious")

        # Container
        self.card = tk.Frame(self, bg=COLOR_SURFACE_CARD, highlightbackground=COLOR_BORDER, highlightthickness=1)
        self.card.pack(fill="both", expand=True, padx=20, pady=20)

        # Step indicator
        self.lbl_step = tk.Label(self.card, text="STEP 1 OF 4", font=FONT_CAPTION_BOLD, fg=COLOR_ACCENT_BLUE, bg=COLOR_SURFACE_CARD)
        self.lbl_step.pack(anchor="w", padx=20, pady=(16, 4))

        self.lbl_title = tk.Label(self.card, text="", font=FONT_HEADING, fg=COLOR_TEXT_PRIMARY, bg=COLOR_SURFACE_CARD)
        self.lbl_title.pack(anchor="w", padx=20, pady=(0, 10))

        # Dynamic body container
        self.body = tk.Frame(self.card, bg=COLOR_SURFACE_CARD)
        self.body.pack(fill="both", expand=True, padx=20, pady=6)

        # Bottom navigation
        nav_box = tk.Frame(self.card, bg=COLOR_SURFACE_CARD)
        nav_box.pack(fill="x", padx=20, pady=(10, 16))

        self.btn_skip = tk.Button(
            nav_box, text="Skip for Now", font=FONT_BODY,
            bg=COLOR_SURFACE_CARD, fg=COLOR_TEXT_MUTED, relief="flat", cursor="hand2",
            command=self._on_skip
        )
        self.btn_skip.pack(side="left")

        self.btn_next = tk.Button(
            nav_box, text="Next Step →", font=FONT_BODY_BOLD,
            bg=COLOR_ACCENT_BLUE, fg="#ffffff", activebackground="#1f6feb",
            relief="flat", cursor="hand2", padx=16, pady=6, command=self._on_next
        )
        self.btn_next.pack(side="right")

        self._render_step()

    def _render_step(self):
        for child in self.body.winfo_children():
            child.destroy()

        if self.current_step == 1:
            self.lbl_step.config(text="STEP 1 OF 4 — SAFETY FIRST")
            self.lbl_title.config(text="Welcome! Here is what you need to know:")

            msg1 = (
                "◈ This application is an automated analytical tool, not a magic money machine.\n\n"
                "🛡️ It always starts in PAPER MODE with simulated practice money.\n"
                "• You cannot lose real money while exploring or practicing.\n"
                "• All orders, stops, and take-profit targets are simulated on real market data.\n"
                "• Real-money live trading remains locked behind typed safety confirmations."
            )
            tk.Label(
                self.body, text=msg1, font=FONT_BODY, fg=COLOR_TEXT_SECONDARY,
                bg=COLOR_SURFACE_CARD, justify="left", wraplength=540, padx=8, pady=12
            ).pack(anchor="w")

        elif self.current_step == 2:
            self.lbl_step.config(text="STEP 2 OF 4 — CHOOSE YOUR MARKET")
            self.lbl_title.config(text="Which market would you like to scan first?")

            for m_key, m_info in MARKET_DESCRIPTIONS.items():
                box = tk.Frame(self.body, bg=COLOR_SURFACE_ELEVATED, highlightbackground=COLOR_BORDER, highlightthickness=1)
                box.pack(fill="x", pady=4, ipady=4)

                r = tk.Radiobutton(
                    box, text=f"{m_info['title']}  ({m_info['badge']})",
                    variable=self.selected_market, value=m_key,
                    font=FONT_BODY_BOLD, fg=COLOR_TEXT_PRIMARY, bg=COLOR_SURFACE_ELEVATED,
                    selectcolor=COLOR_BG_MAIN, activebackground=COLOR_SURFACE_ELEVATED
                )
                r.pack(anchor="w", padx=10, pady=(4, 0))

                tk.Label(
                    box, text=m_info["desc"], font=FONT_CAPTION,
                    fg=COLOR_TEXT_MUTED, bg=COLOR_SURFACE_ELEVATED, wraplength=500, justify="left"
                ).pack(anchor="w", padx=32, pady=(0, 4))

        elif self.current_step == 3:
            self.lbl_step.config(text="STEP 3 OF 4 — CHOOSE A PRESET")
            self.lbl_title.config(text="Select your trading style preset:")

            for p_key, preset in BEGINNER_PRESETS.items():
                box = tk.Frame(self.body, bg=COLOR_SURFACE_ELEVATED, highlightbackground=COLOR_BORDER, highlightthickness=1)
                box.pack(fill="x", pady=4, ipady=4)

                r = tk.Radiobutton(
                    box, text=f"{preset.name}  [{preset.badge}]",
                    variable=self.selected_preset, value=p_key,
                    font=FONT_BODY_BOLD, fg=COLOR_TEXT_PRIMARY, bg=COLOR_SURFACE_ELEVATED,
                    selectcolor=COLOR_BG_MAIN, activebackground=COLOR_SURFACE_ELEVATED
                )
                r.pack(anchor="w", padx=10, pady=(4, 0))

                tk.Label(
                    box, text=preset.summary, font=FONT_CAPTION,
                    fg=COLOR_TEXT_MUTED, bg=COLOR_SURFACE_ELEVATED, wraplength=500, justify="left"
                ).pack(anchor="w", padx=32, pady=(0, 4))

        elif self.current_step == 4:
            self.lbl_step.config(text="STEP 4 OF 4 — YOU ARE READY!")
            self.lbl_title.config(text="Your workspace is configured and ready.")

            msg4 = (
                "✔ Market Selected: " + MARKET_DESCRIPTIONS[self.selected_market.get()]["title"] + "\n"
                "✔ Trading Preset: " + BEGINNER_PRESETS[self.selected_preset.get()].name + "\n"
                "✔ Execution Mode: 🛡️ Practice Sandbox (Paper Trading)\n\n"
                "Next steps on your dashboard:\n"
                "1. Click '▶ START BOT' or 'SCAN NOW' to run your first automated market check.\n"
                "2. Click any row in the asset table to view its price chart and moving averages.\n"
                "3. Try placing a practice trade with '🛒 TEST BUY' to see trailing stops in action."
            )
            tk.Label(
                self.body, text=msg4, font=FONT_BODY, fg=COLOR_TEXT_SECONDARY,
                bg=COLOR_SURFACE_CARD, justify="left", wraplength=540, padx=8, pady=10
            ).pack(anchor="w")

            self.btn_next.config(text="Launch Dashboard 🚀", bg=COLOR_ACCENT_GREEN)

    def _on_next(self):
        if self.current_step < 4:
            self.current_step += 1
            self._render_step()
        else:
            self.on_finish(self.selected_market.get(), self.selected_preset.get())
            self.destroy()

    def _on_skip(self):
        self.on_finish(self.selected_market.get(), self.selected_preset.get())
        self.destroy()


# -----------------------------------------------------------------------------
# 2. PERSISTENT GETTING-STARTED CHECKLIST (Phase B.2)
# -----------------------------------------------------------------------------
class GettingStartedChecklistCard(tk.Frame):
    """
    Dashboard card that tracks 5 beginner milestones:
    [ ] Pick a market
    [ ] Run your first scan
    [ ] Look at a chart
    [ ] Place a practice trade
    [ ] Run a backtest
    Automatically checks items off and hides once all 5 are completed.
    """

    def __init__(self, parent: tk.Widget, state: Dict[str, bool], on_update: Callable[[], None]):
        super().__init__(parent, bg=COLOR_SURFACE_CARD, highlightbackground=COLOR_BORDER, highlightthickness=1)
        self.state = state
        self.on_update = on_update

        self.header = tk.Frame(self, bg=COLOR_SURFACE_CARD)
        self.header.pack(fill="x", padx=12, pady=(8, 4))

        tk.Label(self.header, text="🎯 GETTING STARTED CHECKLIST", font=FONT_SUBHEADING, fg=COLOR_ACCENT_CYAN, bg=COLOR_SURFACE_CARD).pack(side="left")

        completed_count = sum(1 for v in self.state.values() if v)
        self.lbl_progress = tk.Label(self.header, text=f"{completed_count}/5 Completed", font=FONT_CAPTION_BOLD, fg=COLOR_TEXT_MUTED, bg=COLOR_SURFACE_CARD)
        self.lbl_progress.pack(side="right")

        self.items_container = tk.Frame(self, bg=COLOR_SURFACE_CARD)
        self.items_container.pack(fill="x", padx=12, pady=(0, 8))

        self.item_defs = [
            ("pick_market", "Pick a market to trade (e.g. US Stocks, Crypto)"),
            ("first_scan", "Run your first automated market scan"),
            ("inspect_chart", "Click an asset in the scanner to inspect its chart"),
            ("practice_trade", "Place a safe practice trade with 'Test Buy'"),
            ("run_backtest", "Test your strategy in the Backtest Lab")
        ]

        self._render_items()

    def mark_completed(self, item_key: str):
        if item_key in self.state and not self.state[item_key]:
            self.state[item_key] = True
            self._render_items()
            self.on_update()

    def _render_items(self):
        for child in self.items_container.winfo_children():
            child.destroy()

        completed_count = sum(1 for v in self.state.values() if v)
        self.lbl_progress.config(text=f"{completed_count}/5 Completed")

        for key, text in self.item_defs:
            is_done = self.state.get(key, False)
            icon = "☑" if is_done else "☐"
            color = COLOR_ACCENT_GREEN if is_done else COLOR_TEXT_SECONDARY
            font = FONT_CAPTION_BOLD if is_done else FONT_CAPTION

            row = tk.Frame(self.items_container, bg=COLOR_SURFACE_CARD)
            row.pack(fill="x", pady=1)

            tk.Label(row, text=icon, font=font, fg=color, bg=COLOR_SURFACE_CARD).pack(side="left", padx=(0, 6))
            tk.Label(row, text=text, font=font, fg=color, bg=COLOR_SURFACE_CARD).pack(side="left")


# -----------------------------------------------------------------------------
# 3. INTERACTIVE GUIDED TOUR (Phase B.3)
# -----------------------------------------------------------------------------
class GuidedTourModal(tk.Toplevel):
    """Step-by-step guided tour walking through each major dashboard component."""

    def __init__(self, parent: tk.Widget):
        super().__init__(parent)
        self.title("Guided Tour — Universal Algo-Trader")
        self.geometry("560x340")
        self.configure(bg=COLOR_BG_MAIN)
        self.transient(parent)
        self.grab_set()

        self.tour_step = 0
        self.steps = [
            (
                "1. High-Visibility Safety Banner",
                "The banner at the very top clearly shows your mode.\n"
                "Green indicates safe Paper Mode with simulated money.\n"
                "Real money trading is locked unless explicitly enabled."
            ),
            (
                "2. Top Dashboard Metric Cards",
                "Four simple cards track your Account Value, Today's Profit/Loss, "
                "Active Open Positions, and Safety Circuit Breaker status at a glance."
            ),
            (
                "3. Market Asset Scanner Table",
                "The scanner monitors all assets in your chosen market and identifies trends. "
                "It ranks signals from Strong Buy to Strong Sell with a plain-English explanation."
            ),
            (
                "4. Live Technical Chart",
                "Clicking any asset in the scanner displays its recent prices and moving averages. "
                "Blue and orange lines show short-term and long-term price directions."
            ),
            (
                "5. Open Positions & Trailing Stops",
                "When a trade is entered, it appears in Open Positions with an automatic Stop-Loss "
                "that ratchets up as the price rises to lock in your gains."
            )
        ]

        self.card = tk.Frame(self, bg=COLOR_SURFACE_CARD, highlightbackground=COLOR_BORDER, highlightthickness=1)
        self.card.pack(fill="both", expand=True, padx=16, pady=16)

        self.lbl_step_num = tk.Label(self.card, text="", font=FONT_CAPTION_BOLD, fg=COLOR_ACCENT_BLUE, bg=COLOR_SURFACE_CARD)
        self.lbl_step_num.pack(anchor="w", padx=16, pady=(12, 2))

        self.lbl_title = tk.Label(self.card, text="", font=FONT_HEADING, fg=COLOR_TEXT_PRIMARY, bg=COLOR_SURFACE_CARD)
        self.lbl_title.pack(anchor="w", padx=16, pady=(0, 8))

        self.lbl_text = tk.Label(self.card, text="", font=FONT_BODY, fg=COLOR_TEXT_SECONDARY, bg=COLOR_SURFACE_CARD, justify="left", wraplength=480)
        self.lbl_text.pack(anchor="w", padx=16, pady=8)

        nav = tk.Frame(self.card, bg=COLOR_SURFACE_CARD)
        nav.pack(fill="x", padx=16, pady=(14, 12))

        self.btn_next = tk.Button(
            nav, text="Next Tip →", font=FONT_BODY_BOLD,
            bg=COLOR_ACCENT_BLUE, fg="#ffffff", relief="flat", cursor="hand2",
            padx=14, pady=5, command=self._next_tip
        )
        self.btn_next.pack(side="right")

        self._render_tip()

    def _render_tip(self):
        title, desc = self.steps[self.tour_step]
        self.lbl_step_num.config(text=f"TOUR STEP {self.tour_step + 1} OF {len(self.steps)}")
        self.lbl_title.config(text=title)
        self.lbl_text.config(text=desc)
        if self.tour_step == len(self.steps) - 1:
            self.btn_next.config(text="Finish Tour ✔", bg=COLOR_ACCENT_GREEN)
        else:
            self.btn_next.config(text="Next Tip →", bg=COLOR_ACCENT_BLUE)

    def _next_tip(self):
        if self.tour_step < len(self.steps) - 1:
            self.tour_step += 1
            self._render_tip()
        else:
            self.destroy()
