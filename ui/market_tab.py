"""
Dedicated Asset-Class Market Tab (US Stocks, Crypto 24/7, India NSE, Forex & Gold)
Provides:
- Market context banner (hours, regime, broker compatibility, scan button)
- Searchable, filterable, sortable asset scanner table
- Live "Why This Signal?" plain-English explainer card for the selected asset
- Interactive price + indicator chart with Buy/Sell markers & beginner caption
- Quick 1-click actions: Open in Live Terminal, Practice Buy, Run Backtest
"""

import tkinter as tk
from tkinter import ttk, messagebox
from typing import Dict, Any, Optional

import matplotlib
matplotlib.use("TkAgg")
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

from execution.markets import MARKET_PRESETS
from ui.theme import (
    COLOR_BG_MAIN, COLOR_SURFACE_CARD, COLOR_SURFACE_ELEVATED, COLOR_BORDER,
    COLOR_TEXT_PRIMARY, COLOR_TEXT_SECONDARY, COLOR_TEXT_MUTED,
    COLOR_ACCENT_BLUE, COLOR_ACCENT_GREEN, COLOR_ACCENT_RED, COLOR_ACCENT_AMBER,
    COLOR_ACCENT_CYAN, COLOR_ACCENT_PURPLE,
    FONT_HEADING, FONT_SUBHEADING, FONT_BODY, FONT_BODY_BOLD,
    FONT_CAPTION, FONT_CAPTION_BOLD, FONT_CODE_BOLD,
    ACTIVE_THEME
)
from ui.copy import MARKET_DESCRIPTIONS, get_signal_display
from ui.widgets import Tooltip, add_info_icon


class MarketTab(tk.Frame):
    """Reusable, polished market cockpit tab for a specific MARKET_PRESETS key."""

    def __init__(self, parent, gui, engine, market_key: str):
        super().__init__(parent, bg=COLOR_BG_MAIN)
        self.gui = gui
        self.engine = engine
        self.market_key = market_key
        self.preset_info = MARKET_PRESETS.get(market_key, {})
        self.market_desc = MARKET_DESCRIPTIONS.get(market_key, {})

        self.symbols = [s.upper() for s in self.preset_info.get("symbols", [])]
        self.selected_symbol = self.symbols[0] if self.symbols else "SPY"
        self.currency = self.preset_info.get("currency", "$")

        self.var_search = tk.StringVar()
        self.var_filter = tk.StringVar(value="ALL")
        self.var_chart_mode = tk.StringVar(value="beginner")

        self._last_chart_sym = ""
        self._last_chart_version = -1

        self._build_ui()

    def _build_ui(self):
        # 1. Top Market Info & Action Ribbon
        top_card = tk.Frame(
            self, bg=COLOR_SURFACE_CARD, highlightbackground=COLOR_BORDER, highlightthickness=1
        )
        top_card.pack(fill="x", padx=6, pady=(6, 4))

        left_info = tk.Frame(top_card, bg=COLOR_SURFACE_CARD)
        left_info.pack(side="left", fill="x", expand=True, padx=12, pady=8)

        title_row = tk.Frame(left_info, bg=COLOR_SURFACE_CARD)
        title_row.pack(anchor="w")

        tk.Label(
            title_row,
            text=self.market_desc.get("title", self.preset_info.get("name", self.market_key)),
            font=FONT_HEADING, fg=COLOR_TEXT_PRIMARY, bg=COLOR_SURFACE_CARD
        ).pack(side="left")

        tk.Label(
            title_row,
            text=f"  •  {self.market_desc.get('badge', f'{len(self.symbols)} Assets')}",
            font=FONT_CAPTION_BOLD, fg=COLOR_ACCENT_CYAN, bg=COLOR_SURFACE_CARD
        ).pack(side="left", padx=(4, 10))

        self.lbl_regime_pill = tk.Label(
            title_row,
            text="Regime: Ready",
            font=FONT_CAPTION_BOLD, fg=COLOR_TEXT_SECONDARY, bg=COLOR_SURFACE_ELEVATED,
            padx=8, pady=2
        )
        self.lbl_regime_pill.pack(side="left")
        Tooltip(self.lbl_regime_pill, "Shows whether the overall benchmark market is in an uptrend (Bullish) or downtrend (Bearish).")

        tk.Label(
            left_info,
            text=self.market_desc.get("desc", f"Hours: {self.preset_info.get('market_hours', 'Standard')}"),
            font=FONT_CAPTION, fg=COLOR_TEXT_MUTED, bg=COLOR_SURFACE_CARD
        ).pack(anchor="w", pady=(2, 0))

        right_acts = tk.Frame(top_card, bg=COLOR_SURFACE_CARD)
        right_acts.pack(side="right", padx=12, pady=8)

        self.btn_scan_market = tk.Button(
            right_acts, text="⚡ SCAN THIS MARKET", font=FONT_BODY_BOLD,
            bg=COLOR_ACCENT_BLUE, fg="#ffffff", activebackground="#1f6feb",
            relief="flat", cursor="hand2", padx=12, pady=5,
            command=self._on_scan_this_market
        )
        self.btn_scan_market.pack(side="left", padx=(0, 6))
        Tooltip(self.btn_scan_market, f"Switch active bot scanner to {self.market_desc.get('title', self.market_key)} and fetch fresh signals.")

        btn_guide = tk.Button(
            right_acts, text="💡 Signal Guide", font=FONT_CAPTION_BOLD,
            bg=COLOR_SURFACE_ELEVATED, fg=COLOR_ACCENT_CYAN,
            relief="flat", cursor="hand2", padx=8, pady=5,
            command=self.gui._open_signals_guide
        )
        btn_guide.pack(side="left")

        # 2. Main Split Workspace: Left Table | Right Signal Explainer & Chart
        paned = tk.PanedWindow(self, orient="horizontal", bg=COLOR_BG_MAIN, sashwidth=5, sashrelief="flat")
        paned.pack(fill="both", expand=True, padx=6, pady=(0, 6))

        # --- LEFT: Scanner Table ---
        left_panel = tk.Frame(paned, bg=COLOR_SURFACE_CARD, highlightbackground=COLOR_BORDER, highlightthickness=1)
        paned.add(left_panel, minsize=560, stretch="always")

        toolbar = tk.Frame(left_panel, bg=COLOR_SURFACE_CARD)
        toolbar.pack(fill="x", padx=10, pady=6)

        tk.Label(
            toolbar, text="ASSET SCANNER", font=FONT_SUBHEADING,
            fg=COLOR_TEXT_PRIMARY, bg=COLOR_SURFACE_CARD
        ).pack(side="left")
        add_info_icon(toolbar, "Click any row to inspect the plain-English explanation and chart on the right.")

        filter_box = tk.Frame(toolbar, bg=COLOR_SURFACE_CARD)
        filter_box.pack(side="right")

        tk.Label(filter_box, text="Search:", font=FONT_CAPTION_BOLD, fg=COLOR_TEXT_MUTED, bg=COLOR_SURFACE_CARD).pack(side="left", padx=(0, 3))
        entry_search = tk.Entry(
            filter_box, textvariable=self.var_search, font=FONT_CAPTION,
            bg=COLOR_SURFACE_ELEVATED, fg=COLOR_TEXT_PRIMARY, insertbackground=COLOR_TEXT_PRIMARY,
            relief="flat", width=10
        )
        entry_search.pack(side="left", padx=(0, 8), ipady=2)
        entry_search.bind("<KeyRelease>", lambda e: self.refresh())

        self.filter_chips_frame = tk.Frame(filter_box, bg=COLOR_SURFACE_CARD)
        self.filter_chips_frame.pack(side="left")
        self._build_filter_chips()

        table_frame = tk.Frame(left_panel, bg=COLOR_SURFACE_CARD)
        table_frame.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        cols = ("sym", "price", "chg", "signal", "conf", "reason", "holding")
        self.tree = ttk.Treeview(table_frame, columns=cols, show="headings", height=16)
        self.tree.heading("sym", text="Asset ↕", command=lambda: self._sort_col("sym"))
        self.tree.heading("price", text="Price ↕", command=lambda: self._sort_col("price"))
        self.tree.heading("chg", text="Change ↕", command=lambda: self._sort_col("chg"))
        self.tree.heading("signal", text="Bot Signal ↕", command=lambda: self._sort_col("signal"))
        self.tree.heading("conf", text="Conf. ↕", command=lambda: self._sort_col("conf"))
        self.tree.heading("reason", text="Why (Plain English)", command=lambda: self._sort_col("reason"))
        self.tree.heading("holding", text="Owned", command=lambda: self._sort_col("holding"))

        self.tree.column("sym", width=90, anchor="w")
        self.tree.column("price", width=85, anchor="e")
        self.tree.column("chg", width=70, anchor="e")
        self.tree.column("signal", width=115, anchor="center")
        self.tree.column("conf", width=55, anchor="center")
        self.tree.column("reason", width=230, anchor="w")
        self.tree.column("holding", width=95, anchor="center")

        self.tree.tag_configure("TAG_STRONG_BUY", foreground=ACTIVE_THEME.color_bullish, font=FONT_BODY_BOLD)
        self.tree.tag_configure("TAG_BUY", foreground="#7ee787", font=FONT_BODY_BOLD)
        self.tree.tag_configure("TAG_HOLD", foreground=COLOR_ACCENT_AMBER)
        self.tree.tag_configure("TAG_SELL", foreground="#ff7b72", font=FONT_BODY_BOLD)
        self.tree.tag_configure("TAG_STRONG_SELL", foreground=ACTIVE_THEME.color_bearish, font=FONT_BODY_BOLD)

        scroll_y = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll_y.set)
        scroll_y.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self._on_row_select)

        # --- RIGHT: Plain-English Signal Explainer + Chart ---
        right_panel = tk.Frame(paned, bg=COLOR_BG_MAIN)
        paned.add(right_panel, minsize=430, width=480)

        # Signal Explainer Card
        explainer = tk.Frame(right_panel, bg=COLOR_SURFACE_CARD, highlightbackground=COLOR_BORDER, highlightthickness=1)
        explainer.pack(fill="x", pady=(0, 4))

        exp_hdr = tk.Frame(explainer, bg=COLOR_SURFACE_CARD)
        exp_hdr.pack(fill="x", padx=12, pady=(8, 4))

        self.lbl_exp_asset = tk.Label(
            exp_hdr, text=f"{self.selected_symbol}", font=FONT_HEADING,
            fg=COLOR_TEXT_PRIMARY, bg=COLOR_SURFACE_CARD
        )
        self.lbl_exp_asset.pack(side="left")

        self.lbl_exp_badge = tk.Label(
            exp_hdr, text="● AWAITING SCAN", font=FONT_CAPTION_BOLD,
            fg=COLOR_TEXT_PRIMARY, bg=COLOR_SURFACE_ELEVATED, padx=8, pady=2
        )
        self.lbl_exp_badge.pack(side="right")

        self.lbl_exp_body = tk.Label(
            explainer,
            text="Click '⚡ SCAN THIS MARKET' above or select an asset row to see a plain-English breakdown of the trend, indicator spread, and safety filters.",
            font=FONT_CAPTION, fg=COLOR_TEXT_SECONDARY, bg=COLOR_SURFACE_ELEVATED,
            wraplength=440, justify="left", padx=10, pady=8
        )
        self.lbl_exp_body.pack(fill="x", padx=12, pady=(0, 8))

        # Action Strip inside Explainer
        act_strip = tk.Frame(explainer, bg=COLOR_SURFACE_CARD)
        act_strip.pack(fill="x", padx=12, pady=(0, 8))

        btn_live = tk.Button(
            act_strip, text="📈 Open in Live Terminal", font=FONT_CAPTION_BOLD,
            bg=COLOR_ACCENT_BLUE, fg="#ffffff", relief="flat", cursor="hand2", padx=8, pady=3,
            command=self._open_in_live_terminal
        )
        btn_live.pack(side="left", padx=(0, 4))

        self.btn_buy_asset = tk.Button(
            act_strip, text=f"🛒 Practice Buy", font=FONT_CAPTION_BOLD,
            bg=COLOR_ACCENT_GREEN, fg="#ffffff", relief="flat", cursor="hand2", padx=8, pady=3,
            command=self._buy_selected_asset
        )
        self.btn_buy_asset.pack(side="left", padx=4)

        btn_bt = tk.Button(
            act_strip, text="🧪 Backtest", font=FONT_CAPTION_BOLD,
            bg=COLOR_SURFACE_ELEVATED, fg=COLOR_ACCENT_PURPLE, relief="flat", cursor="hand2", padx=8, pady=3,
            command=self._backtest_selected_asset
        )
        btn_bt.pack(side="left", padx=4)

        # Mini Technical Chart Card
        chart_card = tk.Frame(right_panel, bg=COLOR_SURFACE_CARD, highlightbackground=COLOR_BORDER, highlightthickness=1)
        chart_card.pack(fill="both", expand=True)

        ch_hdr = tk.Frame(chart_card, bg=COLOR_SURFACE_CARD)
        ch_hdr.pack(fill="x", padx=10, pady=(6, 2))

        self.lbl_chart_hdr = tk.Label(
            ch_hdr, text=f"Price & Trend Chart — {self.selected_symbol}",
            font=FONT_BODY_BOLD, fg=COLOR_TEXT_PRIMARY, bg=COLOR_SURFACE_CARD
        )
        self.lbl_chart_hdr.pack(side="left")

        for mode_lbl, mode_val in [("Simple", "beginner"), ("Detailed", "pro")]:
            tk.Radiobutton(
                ch_hdr, text=mode_lbl, variable=self.var_chart_mode, value=mode_val,
                font=FONT_CAPTION, bg=COLOR_SURFACE_CARD, fg=COLOR_TEXT_PRIMARY,
                selectcolor=COLOR_SURFACE_ELEVATED, activebackground=COLOR_SURFACE_CARD,
                command=lambda: self._render_chart(force=True)
            ).pack(side="right", padx=2)

        self.fig = Figure(figsize=(5.5, 3.4), dpi=96, facecolor=COLOR_SURFACE_CARD)
        self.fig.subplots_adjust(top=0.92, bottom=0.14, left=0.11, right=0.96, hspace=0.18)
        self.ax_price = self.fig.add_subplot(2, 1, 1, facecolor=COLOR_SURFACE_CARD)
        self.ax_spread = self.fig.add_subplot(2, 1, 2, facecolor=COLOR_SURFACE_CARD, sharex=self.ax_price)

        self.canvas = FigureCanvasTkAgg(self.fig, master=chart_card)
        self.canvas.get_tk_widget().pack(fill="both", expand=True, padx=6, pady=2)

        self.lbl_chart_caption = tk.Label(
            chart_card,
            text="💡 Blue = short-term average | Orange = long-term average | ▲ = Buy | ▼ = Sell",
            font=FONT_CAPTION, fg=COLOR_TEXT_MUTED, bg=COLOR_SURFACE_CARD, pady=4
        )
        self.lbl_chart_caption.pack(fill="x")

        self._render_empty_chart()

    def _build_filter_chips(self):
        for child in self.filter_chips_frame.winfo_children():
            child.destroy()
        is_beg = self.gui.is_beginner_mode
        chips = ["ALL", "BUYING", "SELLING", "I OWN"] if is_beg else ["ALL", "CROSSOVERS", "BULLISH", "BEARISH", "HOLDINGS"]
        if self.var_filter.get() not in chips:
            self.var_filter.set("ALL")
        for f in chips:
            tk.Radiobutton(
                self.filter_chips_frame, text=f, variable=self.var_filter, value=f,
                font=FONT_CAPTION, bg=COLOR_SURFACE_CARD, fg=COLOR_TEXT_PRIMARY,
                selectcolor=COLOR_SURFACE_ELEVATED, activebackground=COLOR_SURFACE_CARD,
                command=self.refresh
            ).pack(side="left", padx=1)

    def rebuild_mode_copy(self):
        self._build_filter_chips()
        self.refresh()
        self._update_explainer()
        self._render_chart(force=True)

    def _get_market_data(self):
        """Gets live stats & historical DataFrames for this specific market from engine or cached snapshot."""
        if self.engine.market_preset == self.market_key:
            return (
                self.engine.stock_stats,
                self.engine.historical_dfs,
                self.engine.regime_status,
            )
        snap = self.engine.market_snapshots.get(self.market_key, {})
        return (
            snap.get("stock_stats", {}),
            snap.get("historical_dfs", {}),
            snap.get("regime_status", "Not scanned yet"),
        )

    def refresh(self):
        stats_map, _, regime = self._get_market_data()
        self.lbl_regime_pill.config(
            text=regime,
            fg=COLOR_ACCENT_GREEN if "BULLISH" in regime else (COLOR_ACCENT_RED if "BEARISH" in regime else COLOR_TEXT_SECONDARY)
        )

        # Update tag colors for colorblind support
        self.tree.tag_configure("TAG_STRONG_BUY", foreground=ACTIVE_THEME.color_bullish, font=FONT_BODY_BOLD)
        self.tree.tag_configure("TAG_STRONG_SELL", foreground=ACTIVE_THEME.color_bearish, font=FONT_BODY_BOLD)

        self.tree.delete(*self.tree.get_children())
        filt = self.var_filter.get()
        kw = self.var_search.get().strip().lower()
        curr = self.currency
        is_beg = self.gui.is_beginner_mode
        inserted = 0

        for sym in self.symbols:
            st = stats_map.get(sym, {})
            price = st.get("price", 0.0)
            chg_pct = st.get("change_pct", 0.0)
            sig_code = st.get("signal", 0)
            conf = st.get("confidence", 50.0)
            reason = st.get("reason", "Click 'Scan This Market' to analyze")

            sig_disp = get_signal_display(sig_code, is_beginner=is_beg)
            sig_lbl = sig_disp["label"]

            holding_txt = "Flat"
            if self.engine.market_preset == self.market_key and sym in self.engine.sim_positions:
                qty = self.engine.sim_positions[sym]["qty"]
                cost = self.engine.sim_positions[sym]["avg_cost"]
                pl = (price - cost) * qty if price > 0 else 0.0
                holding_txt = f"{qty:g} ({curr}{pl:+,.0f})"

            if filt in ["BUYING", "BULLISH"] and sig_code <= 0:
                continue
            if filt in ["SELLING", "BEARISH"] and sig_code >= 0:
                continue
            if filt in ["I OWN", "HOLDINGS"] and holding_txt == "Flat":
                continue
            if filt == "CROSSOVERS" and sig_code == 0:
                continue

            if kw and (kw not in sym.lower() and kw not in sig_lbl.lower() and kw not in reason.lower()):
                continue

            p_str = f"{curr}{price:,.2f}" if price > 0 else "--"
            c_str = f"{chg_pct:+.2f}%" if price > 0 else "--"
            conf_str = f"{conf:.0f}%" if price > 0 else "--"
            tag = (
                "TAG_STRONG_BUY" if sig_code == 2 else
                "TAG_BUY" if sig_code == 1 else
                "TAG_STRONG_SELL" if sig_code == -2 else
                "TAG_SELL" if sig_code == -1 else
                "TAG_HOLD"
            )
            self.tree.insert("", "end", iid=sym, values=(sym, p_str, c_str, sig_lbl, conf_str, reason, holding_txt), tags=(tag,))
            inserted += 1

        if inserted == 0:
            self.tree.insert("", "end", values=(
                "No matches", "--", "--", "● Wait", "--", "Try clearing search or choosing 'ALL' filter.", "--"
            ))

        self._update_explainer()
        self._render_chart()

    def _on_row_select(self, event=None):
        sel = self.tree.selection()
        if not sel:
            return
        sym = sel[0]
        if sym not in self.symbols:
            return
        self.selected_symbol = sym
        if self.engine.market_preset == self.market_key:
            self.engine.set_selected_symbol(sym)
        self.gui.bt_symbol.set(sym)
        if hasattr(self.gui, "checklist_card") and self.gui.checklist_card:
            self.gui.checklist_card.mark_completed("inspect_chart")
        self._update_explainer()
        self._render_chart(force=True)

    def _update_explainer(self):
        stats_map, _, _ = self._get_market_data()
        sym = self.selected_symbol
        st = stats_map.get(sym, {})
        curr = self.currency
        is_beg = self.gui.is_beginner_mode

        if not st:
            self.lbl_exp_asset.config(text=f"{sym} — Awaiting Scan")
            self.lbl_exp_badge.config(text="● NOT SCANNED", bg=COLOR_SURFACE_ELEVATED, fg=COLOR_TEXT_MUTED)
            self.lbl_exp_body.config(
                text=f"Click '⚡ SCAN THIS MARKET' to download live candles for {sym} and compute trend signals and safety checks."
            )
            return

        price = st.get("price", 0.0)
        chg = st.get("change_pct", 0.0)
        sig_code = st.get("signal", 0)
        conf = st.get("confidence", 50.0)
        reason = st.get("reason", "Standing aside")
        fast_v = st.get("fast", price)
        slow_v = st.get("slow", price)
        spread = st.get("spread", 0.0)
        sig_disp = get_signal_display(sig_code, is_beginner=is_beg)

        self.lbl_exp_asset.config(text=f"{sym}  {curr}{price:,.2f}  ({chg:+.2f}%)")

        if sig_code >= 1:
            badge_bg, badge_fg = "#194d33", "#ffffff"
        elif sig_code <= -1:
            badge_bg, badge_fg = "#4d1919", "#ffffff"
        else:
            badge_bg, badge_fg = COLOR_SURFACE_ELEVATED, COLOR_ACCENT_AMBER

        self.lbl_exp_badge.config(text=f"{sig_disp['label']} ({conf:.0f}%)", bg=badge_bg, fg=badge_fg)

        trend_cmp = "above" if fast_v >= slow_v else "below"
        action_hint = (
            "Consider a small practice entry with automatic Stop-Loss." if sig_code >= 1 else
            "Momentum is weakening; avoid buying or take profits." if sig_code <= -1 else
            "No decisive trend edge yet. Waiting protects your cash."
        )

        body = (
            f"• Strategy Verdict: {sig_disp['description']}\n"
            f"• Why: {reason}\n"
            f"• Trend Check: Short-term avg ({curr}{fast_v:,.2f}) is {trend_cmp} long-term avg ({curr}{slow_v:,.2f}) [Gap: {spread:+.2f}].\n"
            f"• Suggested Action: {action_hint}"
        )
        self.lbl_exp_body.config(text=body)
        self.btn_buy_asset.config(text=f"🛒 Practice Buy ({sym})")

    def _render_empty_chart(self):
        self.ax_price.clear()
        self.ax_spread.clear()
        self.ax_price.set_facecolor(COLOR_SURFACE_CARD)
        self.ax_spread.set_facecolor(COLOR_SURFACE_CARD)
        self.ax_price.text(
            0.5, 0.5, "Click 'SCAN THIS MARKET' to load live price chart",
            color=COLOR_TEXT_MUTED, ha="center", va="center", transform=self.ax_price.transAxes, fontsize=9
        )
        for ax in (self.ax_price, self.ax_spread):
            for sp in ax.spines.values():
                sp.set_color(COLOR_BORDER)
            ax.tick_params(colors=COLOR_TEXT_MUTED, labelsize=7)
        self.canvas.draw_idle()

    def _render_chart(self, force: bool = False):
        _, dfs_map, _ = self._get_market_data()
        sym = self.selected_symbol
        df = dfs_map.get(sym)
        if df is None or df.empty:
            if force:
                self._render_empty_chart()
            return

        if not force and sym == self._last_chart_sym and self.engine.data_version == self._last_chart_version:
            return
        self._last_chart_sym = sym
        self._last_chart_version = self.engine.data_version

        self.lbl_chart_hdr.config(text=f"{sym} ({self.engine.timeframe.upper()}) — {self.engine.active_strategy.name}")
        self.ax_price.clear()
        self.ax_spread.clear()
        self.ax_price.set_facecolor(COLOR_SURFACE_CARD)
        self.ax_spread.set_facecolor(COLOR_SURFACE_CARD)

        bars = min(len(df), 90)
        dates = df.index[-bars:]
        close = df["Close"].iloc[-bars:]

        self.ax_price.plot(dates, close, color="#e6edf3", linewidth=1.4, label=f"{sym} Price")
        if "fast_sma" in df.columns:
            self.ax_price.plot(dates, df["fast_sma"].iloc[-bars:], color=COLOR_ACCENT_BLUE, linewidth=1.3, label="Short-Term Avg")
        if "slow_sma" in df.columns:
            self.ax_price.plot(dates, df["slow_sma"].iloc[-bars:], color=COLOR_ACCENT_AMBER, linewidth=1.3, label="Long-Term Avg")
        if "fast_ema" in df.columns:
            self.ax_price.plot(dates, df["fast_ema"].iloc[-bars:], color=COLOR_ACCENT_BLUE, linewidth=1.3, label="Fast EMA")
        if "slow_ema" in df.columns:
            self.ax_price.plot(dates, df["slow_ema"].iloc[-bars:], color=COLOR_ACCENT_AMBER, linewidth=1.3, label="Slow EMA")
        if "supertrend" in df.columns:
            self.ax_price.plot(dates, df["supertrend"].iloc[-bars:], color=COLOR_ACCENT_PURPLE, linewidth=1.3, linestyle="--", label="Supertrend")

        if "signal" in df.columns:
            sigs = df["signal"].iloc[-bars:]
            buys = dates[sigs >= 1]
            sells = dates[sigs <= -1]
            if len(buys) > 0:
                self.ax_price.scatter(buys, close.loc[buys], marker="^", color=ACTIVE_THEME.color_bullish, s=65, zorder=5, label="Buy")
            if len(sells) > 0:
                self.ax_price.scatter(sells, close.loc[sells], marker="v", color=ACTIVE_THEME.color_bearish, s=65, zorder=5, label="Sell")

        self.ax_price.grid(True, color="#21262d", linestyle=":", alpha=0.6)
        self.ax_price.tick_params(colors=COLOR_TEXT_MUTED, labelsize=7)
        self.ax_price.legend(facecolor=COLOR_SURFACE_ELEVATED, edgecolor=COLOR_BORDER, labelcolor=COLOR_TEXT_PRIMARY, fontsize=7, loc="upper left")

        if self.var_chart_mode.get() == "pro" and "spread" in df.columns:
            spread = df["spread"].iloc[-bars:]
            self.ax_spread.plot(dates, spread, color=COLOR_ACCENT_CYAN, linewidth=1.1, label="Momentum Gap")
            self.ax_spread.axhline(0, color=COLOR_TEXT_MUTED, linestyle=":", alpha=0.5)
            self.ax_spread.fill_between(dates, 0, spread, where=[s >= 0 for s in spread], color=COLOR_ACCENT_GREEN, alpha=0.2)
            self.ax_spread.fill_between(dates, 0, spread, where=[s < 0 for s in spread], color=COLOR_ACCENT_RED, alpha=0.2)
            self.ax_spread.grid(True, color="#21262d", linestyle=":", alpha=0.6)
            self.ax_spread.tick_params(colors=COLOR_TEXT_MUTED, labelsize=7)
            self.ax_spread.legend(facecolor=COLOR_SURFACE_ELEVATED, edgecolor=COLOR_BORDER, labelcolor=COLOR_TEXT_PRIMARY, fontsize=7)
        else:
            self.ax_spread.text(
                0.5, 0.5, "Select 'Detailed' above to view momentum spread oscillator",
                color=COLOR_TEXT_MUTED, ha="center", va="center", transform=self.ax_spread.transAxes, fontsize=8
            )

        for sp in self.ax_price.spines.values():
            sp.set_color(COLOR_BORDER)
        for sp in self.ax_spread.spines.values():
            sp.set_color(COLOR_BORDER)

        self.canvas.draw_idle()

    def _sort_col(self, col):
        reverse = getattr(self, f"_sort_rev_{col}", False)
        items = [(self.tree.set(k, col), k) for k in self.tree.get_children("")]
        try:
            items.sort(key=lambda t: float(t[0].replace("$", "").replace("₹", "").replace("%", "").replace(",", "").replace("+", "")), reverse=reverse)
        except ValueError:
            items.sort(reverse=reverse)
        for idx, (_, k) in enumerate(items):
            self.tree.move(k, "", idx)
        setattr(self, f"_sort_rev_{col}", not reverse)

    def _on_scan_this_market(self):
        self.gui.switch_active_market(self.market_key, trigger_scan=True)

    def _open_in_live_terminal(self):
        self.gui.open_asset_in_live_terminal(self.selected_symbol)

    def _buy_selected_asset(self):
        if self.engine.market_preset != self.market_key:
            self.engine.set_market(self.market_key, trigger_scan=False)
        self.engine.set_selected_symbol(self.selected_symbol)
        self.gui._on_force_test_buy()

    def _backtest_selected_asset(self):
        self.gui.bt_symbol.set(self.selected_symbol)
        self.gui._switch_to_backtest_tab()
