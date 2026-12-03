"""
Live Trading Platform View (TradingView / Binance Pro style)
Features:
- Fully resizable horizontal & vertical PanedWindows (Watchlist | Chart | Order Ticket & L2 | Bottom Drawer)
- Always-visible Right Sidebar Order Ticket (BUY / SELL, Market / Limit, Qty presets, TP%, SL%, Live Risk Preview)
- Interactive Candlestick Chart:
  * Mouse-wheel zoom in/out around cursor with dynamic Y-axis auto-fit
  * Click-and-drag horizontal pan + interactive timeline slider + navigation controls
  * Live hover Crosshair + OHLCV / RSI HUD readout
  * Drawing tools: Add Markers (Buy / Sell / Note), Horizontal Price Lines, Diagonal Trendlines, Right-click erase
  * Auto-overlay of executed Orders (BUY/SELL markers) and Open Position Entry / SL / TP lines
- Resizable Bottom Drawer with tabs for Open Positions (live P&L) and Placed Orders History
"""

import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
import queue
import numpy as np
import pandas as pd
from datetime import datetime
from typing import Dict, Any, List, Optional

import matplotlib
matplotlib.use("TkAgg")
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

from services.live_market_service import LiveMarketService
from execution.markets import MARKET_PRESETS
from ui.theme import (
    COLOR_BG_MAIN, COLOR_SURFACE_CARD, COLOR_SURFACE_ELEVATED, COLOR_BORDER,
    COLOR_TEXT_PRIMARY, COLOR_TEXT_SECONDARY, COLOR_TEXT_MUTED,
    COLOR_ACCENT_BLUE, COLOR_ACCENT_GREEN, COLOR_ACCENT_RED, COLOR_ACCENT_AMBER,
    COLOR_ACCENT_CYAN, COLOR_ACCENT_PURPLE,
    FONT_FAMILY, FONT_SUBHEADING, FONT_BODY,
    FONT_BODY_BOLD, FONT_CAPTION, FONT_CAPTION_BOLD, FONT_CODE, FONT_CODE_BOLD,
)
from ui.widgets import Tooltip, add_info_icon

CANDLE_GREEN = "#26a69a"
CANDLE_RED = "#ef5350"
CHART_BG = "#131722"
CHART_GRID = "#21262d"


class LivePlatformView(tk.Frame):
    def __init__(self, parent, gui, engine):
        super().__init__(parent, bg=COLOR_BG_MAIN)
        self.gui = gui
        self.engine = engine
        self.live_service = LiveMarketService.get_instance()

        # Market & Chart state
        self.var_symbol = tk.StringVar(value="BTC-USD")
        self.var_timeframe = tk.StringVar(value="1h")
        self.var_chart_type = tk.StringVar(value="candles")
        self.var_show_ema = tk.BooleanVar(value=True)
        self.var_show_volume = tk.BooleanVar(value=True)
        self.var_show_rsi = tk.BooleanVar(value=True)
        self.var_streaming = tk.BooleanVar(value=True)
        self.var_watch_cat = tk.StringVar(value="All")

        # Interactive Chart Navigation & Drawing State
        self.var_tool_mode = tk.StringVar(value="pan")  # pan | marker | hline | trendline
        self.var_marker_kind = tk.StringVar(value="BUY")  # BUY | SELL | NOTE
        self.var_ask_marker_note = tk.BooleanVar(value=False)
        self._view_count = 45
        self._view_end: Optional[int] = None  # None = pinned to latest bar
        self._visible_start_idx = 0
        self._visible_end_idx = 0
        self._visible_timestamps: List[Any] = []
        self._drag_start_x_px: Optional[float] = None
        self._drag_start_end: Optional[int] = None
        self._trend_anchor: Optional[tuple] = None  # (timestamp_key, price)
        self._drawings_by_symbol: Dict[str, Dict[str, List[Dict[str, Any]]]] = {}
        self._ch_vlines: List[Any] = []
        self._ch_hline: Any = None
        self._is_updating_slider = False

        # Order Ticket State (Right Sidebar)
        self.var_order_side = tk.StringVar(value="BUY")
        self.var_order_type = tk.StringVar(value="MARKET")
        self.var_order_price = tk.StringVar(value="74750.00")
        self.var_order_qty = tk.StringVar(value="0.1")
        self.var_order_tp = tk.StringVar(value="5.0")
        self.var_order_sl = tk.StringVar(value="3.0")

        # Live data cache
        self._current_stats = dict(self.live_service.active_stats)
        self._current_df: Optional[pd.DataFrame] = None
        self._is_blinking = False
        self._watchlist_rows: Dict[str, Dict[str, Any]] = {}
        self._event_queue: "queue.Queue[tuple]" = queue.Queue()

        self._build_ui()
        self._setup_event_listeners()

        self._update_order_book_ui(self.live_service.order_book)
        for tr in reversed(self.live_service.recent_trades[:12]):
            self._add_trade_to_tape(tr)

        self.live_service.start()
        self.live_service.set_active_symbol("BTC-USD", days=7, timeframe="1h")

    # -------------------------------------------------------------------------
    # MAIN RESIZABLE WORKSPACE ARCHITECTURE
    # -------------------------------------------------------------------------
    def _build_ui(self):
        self._build_ticker_strip()
        self._build_platform_header()

        # Vertical PanedWindow: Upper (Watchlist | Chart | Order Ticket+Book) vs Bottom (Positions & Placed Orders)
        self.v_paned = tk.PanedWindow(
            self, orient="vertical", bg="#30363d", sashwidth=6, sashrelief="raised", bd=0
        )
        self.v_paned.pack(fill="both", expand=True, padx=4, pady=(2, 4))

        # Upper Container
        upper_frame = tk.Frame(self.v_paned, bg=COLOR_BG_MAIN)
        self.v_paned.add(upper_frame, minsize=290, stretch="always")

        # Horizontal PanedWindow inside Upper Container
        self.h_paned = tk.PanedWindow(
            upper_frame, orient="horizontal", bg="#30363d", sashwidth=6, sashrelief="raised", bd=0
        )
        self.h_paned.pack(fill="both", expand=True)

        # Left Pane: Watchlist
        self.left_col = tk.Frame(
            self.h_paned, bg=COLOR_SURFACE_CARD, highlightbackground=COLOR_BORDER, highlightthickness=1
        )
        self.h_paned.add(self.left_col, minsize=175, width=215)
        self._build_watchlist_panel()

        # Center Pane: Interactive Chart
        self.center_col = tk.Frame(
            self.h_paned, bg=CHART_BG, highlightbackground=COLOR_BORDER, highlightthickness=1
        )
        self.h_paned.add(self.center_col, minsize=430, stretch="always")
        self._build_chart_panel()

        # Right Pane: Order Ticket (Top - always visible!) + Order Book / Prints (Bottom, resizable)
        self.right_col = tk.Frame(
            self.h_paned, bg=COLOR_SURFACE_CARD, highlightbackground=COLOR_BORDER, highlightthickness=1
        )
        self.h_paned.add(self.right_col, minsize=280, width=315)
        self._build_right_trading_sidebar()

        # Bottom Pane: Resizable Open Positions & Orders Placed Drawer
        self.bottom_drawer = tk.Frame(
            self.v_paned, bg=COLOR_SURFACE_CARD, highlightbackground=COLOR_BORDER, highlightthickness=1
        )
        self.v_paned.add(self.bottom_drawer, minsize=120, height=165)
        self._build_bottom_drawer()

    # -------------------------------------------------------------------------
    # 1. TOP TICKER STRIP & PLATFORM HEADER
    # -------------------------------------------------------------------------
    def _build_ticker_strip(self):
        self.strip_frame = tk.Frame(
            self, bg="#0b0e14", height=28, highlightbackground=COLOR_BORDER, highlightthickness=1
        )
        self.strip_frame.pack(fill="x", padx=4, pady=(2, 1))
        self.strip_frame.pack_propagate(False)

        tk.Label(
            self.strip_frame, text="⚡ COINGECKO LIVE:", font=FONT_CAPTION_BOLD,
            fg=COLOR_ACCENT_CYAN, bg="#0b0e14"
        ).pack(side="left", padx=(8, 6))

        self.strip_container = tk.Frame(self.strip_frame, bg="#0b0e14")
        self.strip_container.pack(side="left", fill="both", expand=True)

        self.ticker_chips = {}
        default_coins = [
            ("BTC", 74750.0, 0.35), ("ETH", 2123.0, -0.60), ("SOL", 86.20, -1.20),
            ("BNB", 689.1, 0.32), ("DOGE", 0.0699, 0.72), ("XRP", 0.542, -0.78),
            ("AVAX", 22.45, 1.40), ("LINK", 14.80, 2.10),
        ]
        for sym, pr, chg in default_coins:
            self._render_ticker_chip(sym, pr, chg)

    def _render_ticker_chip(self, symbol: str, price: float, chg: float):
        clean_sym = symbol.upper()
        p_str = f"${price:,.2f}" if price >= 1.0 else f"${price:.4f}"
        c_str = f"{chg:+.2f}%"
        c_fg = CANDLE_GREEN if chg >= 0 else CANDLE_RED

        if clean_sym in self.ticker_chips:
            _, _, lbl_p, lbl_c = self.ticker_chips[clean_sym]
            lbl_p.config(text=p_str)
            lbl_c.config(text=c_str, fg=c_fg)
            return
        if len(self.ticker_chips) >= 10:
            return

        chip_btn = tk.Frame(self.strip_container, bg="#161b22", highlightbackground="#2d333b", highlightthickness=1, cursor="hand2")
        chip_btn.pack(side="left", padx=3, pady=2)

        lbl_sym = tk.Label(chip_btn, text=clean_sym, font=FONT_CAPTION_BOLD, fg=COLOR_TEXT_PRIMARY, bg="#161b22", cursor="hand2")
        lbl_sym.pack(side="left", padx=(5, 2))
        lbl_p = tk.Label(chip_btn, text=p_str, font=FONT_CAPTION, fg=COLOR_TEXT_SECONDARY, bg="#161b22", cursor="hand2")
        lbl_p.pack(side="left", padx=(1, 3))
        lbl_c = tk.Label(chip_btn, text=c_str, font=FONT_CAPTION_BOLD, fg=c_fg, bg="#161b22", cursor="hand2")
        lbl_c.pack(side="left", padx=(1, 5))

        target = f"{clean_sym}-USD"
        for w in (chip_btn, lbl_sym, lbl_p, lbl_c):
            w.bind("<Button-1>", lambda e, s=target: self._on_select_symbol(s))
        self.ticker_chips[clean_sym] = (chip_btn, lbl_sym, lbl_p, lbl_c)

    def _build_platform_header(self):
        hdr = tk.Frame(
            self, bg=COLOR_SURFACE_CARD, height=44, highlightbackground=COLOR_BORDER, highlightthickness=1
        )
        hdr.pack(fill="x", padx=4, pady=(0, 2))
        hdr.pack_propagate(False)

        left_box = tk.Frame(hdr, bg=COLOR_SURFACE_CARD)
        left_box.pack(side="left", padx=8, pady=4)

        self.lbl_live_beacon = tk.Label(left_box, text="● LIVE", font=FONT_CAPTION_BOLD, fg=COLOR_ACCENT_GREEN, bg=COLOR_SURFACE_CARD)
        self.lbl_live_beacon.pack(side="left", padx=(0, 6))

        asset_presets = (
            MARKET_PRESETS["CRYPTO_247"]["symbols"][:8]
            + MARKET_PRESETS["US_STOCKS"]["symbols"][:8]
            + MARKET_PRESETS["INDIA_NSE"]["symbols"][:4]
            + MARKET_PRESETS["COMMODITIES_FOREX"]["symbols"][:4]
        )
        self.cb_active_symbol = ttk.Combobox(left_box, textvariable=self.var_symbol, values=asset_presets, width=12, font=FONT_SUBHEADING)
        self.cb_active_symbol.pack(side="left")
        self.cb_active_symbol.bind("<<ComboboxSelected>>", lambda e: self._on_select_symbol(self.var_symbol.get()))
        self.cb_active_symbol.bind("<Return>", lambda e: self._on_select_symbol(self.var_symbol.get()))

        self.lbl_source_pill = tk.Label(
            left_box, text="CoinGecko Live", font=FONT_CAPTION_BOLD,
            fg=COLOR_ACCENT_CYAN, bg=COLOR_SURFACE_ELEVATED, padx=6, pady=2
        )
        self.lbl_source_pill.pack(side="left", padx=(6, 0))

        self.lbl_big_price = tk.Label(hdr, text="--", font=("Segoe UI", 14, "bold"), fg=CANDLE_GREEN, bg=COLOR_SURFACE_CARD)
        self.lbl_big_price.pack(side="left", padx=(10, 5))

        self.lbl_24h_change = tk.Label(hdr, text="--", font=FONT_CAPTION_BOLD, fg="#ffffff", bg=COLOR_SURFACE_ELEVATED, padx=6, pady=2)
        self.lbl_24h_change.pack(side="left", padx=(0, 8))

        stats_frame = tk.Frame(hdr, bg=COLOR_SURFACE_CARD)
        stats_frame.pack(side="left", padx=4)

        def _sub_stat(parent, label, default_val):
            b = tk.Frame(parent, bg=COLOR_SURFACE_CARD)
            b.pack(side="left", padx=6)
            tk.Label(b, text=label, font=FONT_CAPTION, fg=COLOR_TEXT_MUTED, bg=COLOR_SURFACE_CARD).pack(anchor="w")
            v = tk.Label(b, text=default_val, font=FONT_CAPTION_BOLD, fg=COLOR_TEXT_PRIMARY, bg=COLOR_SURFACE_CARD)
            v.pack(anchor="w")
            return v

        self.lbl_stat_high = _sub_stat(stats_frame, "24h High", "--")
        self.lbl_stat_low = _sub_stat(stats_frame, "24h Low", "--")
        self.lbl_stat_vol = _sub_stat(stats_frame, "24h Volume", "--")

        right_ctrls = tk.Frame(hdr, bg=COLOR_SURFACE_CARD)
        right_ctrls.pack(side="right", padx=8)

        self.tf_buttons = {}
        tf_frame = tk.Frame(right_ctrls, bg=COLOR_SURFACE_CARD)
        tf_frame.pack(side="left", padx=(0, 6))
        for tf, days in [("5m", 1), ("15m", 1), ("1h", 7), ("4h", 30), ("1d", 90)]:
            b = tk.Button(
                tf_frame, text=tf, font=FONT_CAPTION_BOLD,
                bg=COLOR_ACCENT_BLUE if tf == "1h" else COLOR_SURFACE_ELEVATED,
                fg="#ffffff" if tf == "1h" else COLOR_TEXT_PRIMARY,
                relief="flat", cursor="hand2", padx=5, pady=1,
                command=lambda t=tf, d=days: self._set_timeframe(t, d)
            )
            b.pack(side="left", padx=1)
            self.tf_buttons[tf] = b

        self.btn_chart_style = tk.Button(
            right_ctrls, text="🕯️ Candles", font=FONT_CAPTION_BOLD,
            bg=COLOR_SURFACE_ELEVATED, fg=COLOR_ACCENT_BLUE,
            relief="flat", cursor="hand2", padx=6, pady=1, command=self._toggle_chart_style
        )
        self.btn_chart_style.pack(side="left", padx=3)

        for lbl_t, var_t in [("EMA", self.var_show_ema), ("Vol", self.var_show_volume), ("RSI", self.var_show_rsi)]:
            tk.Checkbutton(
                right_ctrls, text=lbl_t, variable=var_t, font=FONT_CAPTION_BOLD,
                bg=COLOR_SURFACE_CARD, fg=COLOR_TEXT_PRIMARY, selectcolor=COLOR_SURFACE_ELEVATED,
                activebackground=COLOR_SURFACE_CARD, command=self._render_chart
            ).pack(side="left", padx=1)

        self.btn_stream = tk.Button(
            right_ctrls, text="⚡ Stream: ON", font=FONT_CAPTION_BOLD,
            bg="#1f4a30", fg="#ffffff", relief="flat", cursor="hand2", padx=6, pady=1,
            command=self._toggle_streaming
        )
        self.btn_stream.pack(side="left", padx=4)

    # -------------------------------------------------------------------------
    # 2A. LEFT WATCHLIST
    # -------------------------------------------------------------------------
    def _build_watchlist_panel(self):
        hdr = tk.Frame(self.left_col, bg=COLOR_SURFACE_CARD)
        hdr.pack(fill="x", padx=6, pady=4)
        tk.Label(hdr, text="WATCHLIST", font=FONT_CAPTION_BOLD, fg=COLOR_ACCENT_CYAN, bg=COLOR_SURFACE_CARD).pack(side="left")

        self.var_watch_search = tk.StringVar()
        entry_search = tk.Entry(
            self.left_col, textvariable=self.var_watch_search, font=FONT_CAPTION,
            bg=COLOR_SURFACE_ELEVATED, fg=COLOR_TEXT_PRIMARY, insertbackground=COLOR_TEXT_PRIMARY, relief="flat"
        )
        entry_search.pack(fill="x", padx=6, pady=(0, 3), ipady=2)
        entry_search.bind("<KeyRelease>", lambda e: self._refresh_watchlist_tree())

        cat_frame = tk.Frame(self.left_col, bg=COLOR_SURFACE_CARD)
        cat_frame.pack(fill="x", padx=6, pady=(0, 3))
        for cat in ["All", "Crypto", "Stocks", "NSE", "Forex"]:
            tk.Radiobutton(
                cat_frame, text=cat, variable=self.var_watch_cat, value=cat,
                font=FONT_CAPTION, bg=COLOR_SURFACE_ELEVATED, fg=COLOR_TEXT_PRIMARY,
                selectcolor=COLOR_ACCENT_BLUE, indicatoron=0, relief="flat", cursor="hand2",
                padx=3, pady=1, command=self._refresh_watchlist_tree
            ).pack(side="left", fill="x", expand=True, padx=1)

        cols = ("sym", "price", "chg")
        self.tree_watch = ttk.Treeview(self.left_col, columns=cols, show="headings", height=12)
        self.tree_watch.heading("sym", text="Asset")
        self.tree_watch.heading("price", text="Spot")
        self.tree_watch.heading("chg", text="24h%")

        self.tree_watch.column("sym", width=74, anchor="w")
        self.tree_watch.column("price", width=70, anchor="e")
        self.tree_watch.column("chg", width=50, anchor="e")

        self.tree_watch.tag_configure("UP", foreground=CANDLE_GREEN, font=FONT_CAPTION_BOLD)
        self.tree_watch.tag_configure("DOWN", foreground=CANDLE_RED, font=FONT_CAPTION_BOLD)

        scroll = ttk.Scrollbar(self.left_col, orient="vertical", command=self.tree_watch.yview)
        self.tree_watch.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y", padx=(0, 2), pady=2)
        self.tree_watch.pack(side="left", fill="both", expand=True, padx=4, pady=2)
        self.tree_watch.bind("<<TreeviewSelect>>", self._on_watchlist_select)

        self._seed_watchlist()
        self._refresh_watchlist_tree()

    def _seed_watchlist(self):
        seeds = [
            ("BTC-USD", "Crypto", "$", 74750.0, 0.35),
            ("ETH-USD", "Crypto", "$", 2123.0, -0.60),
            ("SOL-USD", "Crypto", "$", 86.20, -1.20),
            ("BNB-USD", "Crypto", "$", 689.10, 0.32),
            ("DOGE-USD", "Crypto", "$", 0.0699, 0.72),
            ("XRP-USD", "Crypto", "$", 0.5420, -0.78),
            ("AVAX-USD", "Crypto", "$", 22.45, 1.40),
            ("LINK-USD", "Crypto", "$", 14.80, 2.10),
            ("SPY", "Stocks", "$", 0.0, 0.0),
            ("QQQ", "Stocks", "$", 0.0, 0.0),
            ("NVDA", "Stocks", "$", 0.0, 0.0),
            ("AAPL", "Stocks", "$", 0.0, 0.0),
            ("MSFT", "Stocks", "$", 0.0, 0.0),
            ("TSLA", "Stocks", "$", 0.0, 0.0),
            ("RELIANCE.NS", "NSE", "₹", 0.0, 0.0),
            ("TCS.NS", "NSE", "₹", 0.0, 0.0),
            ("HDFCBANK.NS", "NSE", "₹", 0.0, 0.0),
            ("INFY.NS", "NSE", "₹", 0.0, 0.0),
            ("GLD", "Forex", "$", 0.0, 0.0),
            ("SLV", "Forex", "$", 0.0, 0.0),
            ("EURUSD=X", "Forex", "$", 0.0, 0.0),
            ("USDINR=X", "Forex", "₹", 0.0, 0.0),
        ]
        for sym, cat, curr, pr, chg in seeds:
            self._watchlist_rows[sym] = {"cat": cat, "curr": curr, "price": pr, "chg": chg}

    def _refresh_watchlist_tree(self):
        cat = self.var_watch_cat.get()
        kw = self.var_watch_search.get().strip().upper()
        self.tree_watch.delete(*self.tree_watch.get_children())

        for m_snap in list(self.engine.market_snapshots.values()) + [{"stock_stats": self.engine.stock_stats}]:
            for sym, st in m_snap.get("stock_stats", {}).items():
                if sym in self._watchlist_rows and st.get("price", 0) > 0:
                    self._watchlist_rows[sym]["price"] = st["price"]
                    self._watchlist_rows[sym]["chg"] = st.get("change_pct", 0.0)

        for sym, info in self._watchlist_rows.items():
            if cat != "All" and info["cat"] != cat:
                continue
            if kw and kw not in sym:
                continue
            pr = info["price"]
            chg = info["chg"]
            curr = info["curr"]
            p_str = (f"{curr}{pr:,.2f}" if pr >= 1.0 else f"{curr}{pr:.4f}") if pr > 0 else "Load"
            c_str = f"{chg:+.2f}%" if pr > 0 else "--"
            tag = "UP" if chg >= 0 else "DOWN"
            self.tree_watch.insert("", "end", iid=sym, values=(sym, p_str, c_str), tags=(tag,))

    def _on_watchlist_select(self, event):
        sel = self.tree_watch.selection()
        if sel:
            self._on_select_symbol(sel[0])

    # -------------------------------------------------------------------------
    # 2B. CENTER INTERACTIVE CHART (ZOOM, PAN, SCROLL, CROSSHAIR, MARKERS)
    # -------------------------------------------------------------------------
    def _build_chart_panel(self):
        # Drawing & Navigation Toolbar
        toolbar = tk.Frame(self.center_col, bg="#0d1117", height=30, highlightbackground=COLOR_BORDER, highlightthickness=1)
        toolbar.pack(fill="x", side="top")
        toolbar.pack_propagate(False)

        self.tool_buttons = {}
        tools = [
            ("pan", "🖱 Pan/Zoom", "Drag left/right to scroll candles; mouse wheel to zoom."),
            ("marker", "📍 Marker", "Click any candle to place a Buy ▲, Sell ▼, or Note 📌 marker."),
            ("hline", "➖ Price Line", "Click chart to place a horizontal support/resistance line."),
            ("trendline", "📐 Trendline", "Click two points on the chart to draw a trendline."),
        ]
        for mode, lbl, tip in tools:
            b = tk.Radiobutton(
                toolbar, text=lbl, variable=self.var_tool_mode, value=mode,
                font=FONT_CAPTION_BOLD, bg=COLOR_SURFACE_ELEVATED, fg=COLOR_TEXT_PRIMARY,
                selectcolor=COLOR_ACCENT_BLUE, indicatoron=0, relief="flat", cursor="hand2",
                padx=6, pady=1, command=self._on_tool_mode_changed
            )
            b.pack(side="left", padx=2, pady=3)
            Tooltip(b, tip)
            self.tool_buttons[mode] = b

        # Marker Type selector (visible / quick toggle)
        self.marker_kind_frame = tk.Frame(toolbar, bg="#0d1117")
        self.marker_kind_frame.pack(side="left", padx=(4, 2))
        for k_val, k_lbl, k_col in [("BUY", "▲Buy", CANDLE_GREEN), ("SELL", "▼Sell", CANDLE_RED), ("NOTE", "📌Note", COLOR_ACCENT_AMBER)]:
            rb = tk.Radiobutton(
                self.marker_kind_frame, text=k_lbl, variable=self.var_marker_kind, value=k_val,
                font=FONT_CAPTION_BOLD, bg="#0d1117", fg=k_col, selectcolor=COLOR_SURFACE_ELEVATED,
                activebackground="#0d1117", indicatoron=0, relief="flat", cursor="hand2", padx=4, pady=1,
                command=lambda: self.var_tool_mode.set("marker")
            )
            rb.pack(side="left", padx=1)

        tk.Checkbutton(
            toolbar, text="Ask Note", variable=self.var_ask_marker_note, font=FONT_CAPTION,
            bg="#0d1117", fg=COLOR_TEXT_MUTED, selectcolor=COLOR_SURFACE_ELEVATED,
            activebackground="#0d1117"
        ).pack(side="left", padx=(2, 4))

        btn_clear_draw = tk.Button(
            toolbar, text="🗑 Clear", font=FONT_CAPTION, bg=COLOR_SURFACE_ELEVATED, fg=COLOR_ACCENT_RED,
            relief="flat", cursor="hand2", padx=5, pady=1, command=self._clear_chart_drawings
        )
        btn_clear_draw.pack(side="left", padx=2)
        Tooltip(btn_clear_draw, "Clear custom markers/lines on this chart (or right-click nearest item).")

        # Right side of toolbar: Zoom/Pan controls & Live OHLC HUD
        nav_box = tk.Frame(toolbar, bg="#0d1117")
        nav_box.pack(side="right", padx=4)

        for lbl, cmd, tip in [
            ("◀", lambda: self._pan_bars(-10), "Scroll earlier"),
            ("▶", lambda: self._pan_bars(10), "Scroll newer"),
            ("🔍+", lambda: self._zoom_bars(0.7), "Zoom in"),
            ("🔍-", lambda: self._zoom_bars(1.4), "Zoom out"),
            ("🎯 Live", self._reset_chart_view, "Snap back to latest candles"),
        ]:
            btn = tk.Button(
                nav_box, text=lbl, font=FONT_CAPTION_BOLD, bg=COLOR_SURFACE_ELEVATED, fg=COLOR_TEXT_PRIMARY,
                relief="flat", cursor="hand2", padx=4, pady=1, command=cmd
            )
            btn.pack(side="left", padx=1)
            Tooltip(btn, tip)

        # OHLC Hover HUD bar inside chart area
        self.lbl_ohlc_hud = tk.Label(
            self.center_col,
            text="Hover over candles to inspect OHLCV | Scroll wheel = Zoom | Drag = Scroll time | Right-click = Erase drawing",
            font=FONT_CODE, fg=COLOR_TEXT_SECONDARY, bg="#0d1117", anchor="w", padx=8, pady=2
        )
        self.lbl_ohlc_hud.pack(fill="x", side="top")

        # Matplotlib Figure
        self.fig = Figure(figsize=(8, 4.8), dpi=100, facecolor=CHART_BG)
        self.fig.subplots_adjust(top=0.96, bottom=0.08, left=0.06, right=0.90, hspace=0.1)

        self.ax_price = self.fig.add_subplot(3, 1, 1, facecolor=CHART_BG)
        self.ax_vol = self.fig.add_subplot(3, 1, 2, facecolor=CHART_BG, sharex=self.ax_price)
        self.ax_rsi = self.fig.add_subplot(3, 1, 3, facecolor=CHART_BG, sharex=self.ax_price)

        self.canvas = FigureCanvasTkAgg(self.fig, master=self.center_col)
        self.canvas.get_tk_widget().pack(fill="both", expand=True)

        # Connect interactive mouse events
        self.canvas.mpl_connect("scroll_event", self._on_chart_scroll)
        self.canvas.mpl_connect("button_press_event", self._on_chart_press)
        self.canvas.mpl_connect("motion_notify_event", self._on_chart_motion)
        self.canvas.mpl_connect("button_release_event", self._on_chart_release)

        # Timeline Scrollbar Slider right below chart
        slider_row = tk.Frame(self.center_col, bg="#0b0e14")
        slider_row.pack(fill="x", side="bottom")
        tk.Label(slider_row, text="Timeline:", font=FONT_CAPTION, fg=COLOR_TEXT_MUTED, bg="#0b0e14").pack(side="left", padx=(6, 4))
        self.timeline_slider = tk.Scale(
            slider_row, from_=0, to=100, orient="horizontal", showvalue=False,
            bg="#0b0e14", fg=COLOR_TEXT_PRIMARY, troughcolor="#21262d",
            highlightthickness=0, bd=0, sliderlength=28, width=10,
            command=self._on_timeline_slider
        )
        self.timeline_slider.pack(side="left", fill="x", expand=True, padx=(0, 8), pady=2)

        self._render_empty_chart()

    def _on_tool_mode_changed(self):
        self._trend_anchor = None
        mode = self.var_tool_mode.get()
        hints = {
            "pan": "Pan/Zoom mode: drag left/right to scroll candles, mouse wheel to zoom.",
            "marker": f"Marker mode ({self.var_marker_kind.get()}): click any candle to add a marker (right-click removes).",
            "hline": "Price Line mode: click anywhere on price chart to drop a horizontal line.",
            "trendline": "Trendline mode: click start point, then click end point to draw a trendline.",
        }
        self.lbl_ohlc_hud.config(text=hints.get(mode, ""))

    def _get_symbol_drawings(self, symbol: str) -> Dict[str, List[Dict[str, Any]]]:
        if symbol not in self._drawings_by_symbol:
            self._drawings_by_symbol[symbol] = {"markers": [], "hlines": [], "trendlines": []}
        return self._drawings_by_symbol[symbol]

    def _clear_chart_drawings(self):
        sym = self.var_symbol.get()
        self._drawings_by_symbol[sym] = {"markers": [], "hlines": [], "trendlines": []}
        self._trend_anchor = None
        self._render_chart()

    def _pan_bars(self, delta: int):
        if self._current_df is None or self._current_df.empty:
            return
        total = len(self._current_df)
        cur_end = total if self._view_end is None else self._view_end
        new_end = max(min(self._view_count, total), min(total, cur_end + delta))
        self._view_end = None if new_end >= total else new_end
        self._render_chart()

    def _zoom_bars(self, factor: float):
        if self._current_df is None or self._current_df.empty:
            return
        total = len(self._current_df)
        new_count = int(round(self._view_count * factor))
        self._view_count = max(10, min(max(total, 10), new_count))
        self._render_chart()

    def _reset_chart_view(self):
        self._view_count = 45
        self._view_end = None
        self._trend_anchor = None
        self._render_chart()

    def _on_timeline_slider(self, val_str):
        if self._is_updating_slider or self._current_df is None or self._current_df.empty:
            return
        total = len(self._current_df)
        min_end = min(self._view_count, total)
        if total <= min_end:
            return
        pct = float(val_str) / 100.0
        new_end = int(round(min_end + pct * (total - min_end)))
        self._view_end = None if new_end >= total else new_end
        self._render_chart()

    def _on_chart_scroll(self, event):
        if self._current_df is None or self._current_df.empty or event.inaxes not in (self.ax_price, self.ax_vol, self.ax_rsi):
            return
        factor = 0.82 if event.button == "up" else 1.22
        self._zoom_bars(factor)

    def _on_chart_press(self, event):
        if self._current_df is None or self._current_df.empty:
            return
        if event.inaxes not in (self.ax_price, self.ax_vol, self.ax_rsi):
            return
        if event.xdata is None or event.ydata is None:
            return

        sym = self.var_symbol.get()
        drawings = self._get_symbol_drawings(sym)

        # Right-click erases nearest custom marker / hline / trendline
        if event.button == 3:
            removed = self._erase_nearest_drawing(drawings, event.xdata, event.ydata)
            if removed:
                self._render_chart()
            return

        if event.button != 1:
            return

        mode = self.var_tool_mode.get()
        if mode == "pan":
            self._drag_start_x_px = event.x
            total = len(self._current_df)
            self._drag_start_end = total if self._view_end is None else self._view_end
            return

        if event.inaxes != self.ax_price:
            return

        idx = int(round(event.xdata))
        if idx < 0 or idx >= len(self._visible_timestamps):
            return
        ts = self._visible_timestamps[idx]
        price_y = float(event.ydata)

        if mode == "marker":
            kind = self.var_marker_kind.get()
            note = ""
            if self.var_ask_marker_note.get() or kind == "NOTE":
                note = simpledialog.askstring("Add Chart Marker", f"Label for {kind} marker @ {price_y:,.2f}:", parent=self) or ""
            drawings["markers"].append({
                "ts": ts,
                "price": price_y,
                "kind": kind,
                "label": note.strip() or kind,
            })
            self._render_chart()
        elif mode == "hline":
            drawings["hlines"].append({"price": price_y, "label": f"Level {price_y:,.2f}"})
            self._render_chart()
        elif mode == "trendline":
            if self._trend_anchor is None:
                self._trend_anchor = (ts, price_y)
                self.lbl_ohlc_hud.config(text=f"Trendline start set @ {price_y:,.2f}. Click second point to finish...")
            else:
                ts1, y1 = self._trend_anchor
                drawings["trendlines"].append({"ts1": ts1, "y1": y1, "ts2": ts, "y2": price_y})
                self._trend_anchor = None
                self.lbl_ohlc_hud.config(text="Trendline added. Click again for a new trendline or switch to Pan/Zoom.")
                self._render_chart()

    def _erase_nearest_drawing(self, drawings: Dict[str, List[Dict[str, Any]]], xdata: float, ydata: float) -> bool:
        y_span = max(abs(self.ax_price.get_ylim()[1] - self.ax_price.get_ylim()[0]), 1e-6)
        best_type, best_idx, best_dist = None, -1, 0.08

        for i, h in enumerate(drawings["hlines"]):
            d = abs(h["price"] - ydata) / y_span
            if d < best_dist:
                best_type, best_idx, best_dist = "hlines", i, d

        for i, m in enumerate(drawings["markers"]):
            if m["ts"] in self._visible_timestamps:
                mx = self._visible_timestamps.index(m["ts"])
                dx = abs(mx - xdata) / max(len(self._visible_timestamps), 1)
                dy = abs(m["price"] - ydata) / y_span
                d = (dx ** 2 + dy ** 2) ** 0.5
                if d < best_dist:
                    best_type, best_idx, best_dist = "markers", i, d

        for i, tl in enumerate(drawings["trendlines"]):
            if tl["ts1"] in self._visible_timestamps and tl["ts2"] in self._visible_timestamps:
                x1, x2 = self._visible_timestamps.index(tl["ts1"]), self._visible_timestamps.index(tl["ts2"])
                mid_x, mid_y = (x1 + x2) / 2.0, (tl["y1"] + tl["y2"]) / 2.0
                dx = abs(mid_x - xdata) / max(len(self._visible_timestamps), 1)
                dy = abs(mid_y - ydata) / y_span
                d = (dx ** 2 + dy ** 2) ** 0.5
                if d < best_dist:
                    best_type, best_idx, best_dist = "trendlines", i, d

        if best_type and best_idx >= 0:
            drawings[best_type].pop(best_idx)
            return True
        return False

    def _on_chart_motion(self, event):
        if self._current_df is None or self._current_df.empty:
            return

        # Handle active click-drag panning
        if self._drag_start_x_px is not None and event.x is not None and self.var_tool_mode.get() == "pan":
            bbox = self.ax_price.get_window_extent()
            width_px = max(bbox.width, 100.0)
            dx_px = event.x - self._drag_start_x_px
            bars_shift = int(round(-(dx_px / width_px) * self._view_count))
            total = len(self._current_df)
            min_end = min(self._view_count, total)
            new_end = max(min_end, min(total, (self._drag_start_end or total) + bars_shift))
            new_view_end = None if new_end >= total else new_end
            if new_view_end != self._view_end:
                self._view_end = new_view_end
                self._render_chart()
            return

        if event.inaxes not in (self.ax_price, self.ax_vol, self.ax_rsi) or event.xdata is None:
            return

        idx = int(round(event.xdata))
        if idx < 0 or idx >= len(self._visible_timestamps):
            return

        # Update Crosshair lines quickly without full re-plot
        for vl in self._ch_vlines:
            vl.set_xdata([idx, idx])
            vl.set_visible(True)
        if self._ch_hline is not None and event.inaxes == self.ax_price and event.ydata is not None:
            self._ch_hline.set_ydata([event.ydata, event.ydata])
            self._ch_hline.set_visible(True)

        # Update OHLC HUD readout
        row_idx = self._visible_start_idx + idx
        if 0 <= row_idx < len(self._current_df):
            row = self._current_df.iloc[row_idx]
            ts = self._current_df.index[row_idx]
            ts_str = ts.strftime("%Y-%m-%d %H:%M") if hasattr(ts, "strftime") else str(ts)
            curr = self._current_stats.get("currency", "$")
            o, h, l, c = float(row["Open"]), float(row["High"]), float(row["Low"]), float(row["Close"])
            v = float(row["Volume"]) if "Volume" in row else 0.0
            chg_bar = ((c - o) / o * 100.0) if o > 0 else 0.0
            fmt = ",.2f" if c >= 1.0 else ".4f"
            self.lbl_ohlc_hud.config(
                text=f"{ts_str}  |  O: {curr}{o:{fmt}}  H: {curr}{h:{fmt}}  L: {curr}{l:{fmt}}  C: {curr}{c:{fmt}} ({chg_bar:+.2f}%)  Vol: {v:,.0f}",
                fg=CANDLE_GREEN if c >= o else CANDLE_RED
            )

        self.canvas.draw_idle()

    def _on_chart_release(self, event):
        self._drag_start_x_px = None
        self._drag_start_end = None

    def _render_empty_chart(self):
        self.ax_price.clear()
        self.ax_vol.clear()
        self.ax_rsi.clear()
        self._ch_vlines = []
        self._ch_hline = None
        for ax in [self.ax_price, self.ax_vol, self.ax_rsi]:
            ax.set_facecolor(CHART_BG)
            for spine in ax.spines.values():
                spine.set_color(COLOR_BORDER)
            ax.set_xticks([])
            ax.set_yticks([])
        self.ax_price.text(
            0.5, 0.5,
            f"Loading live candlesticks for {self.var_symbol.get()}...",
            color=COLOR_TEXT_MUTED, ha="center", va="center", transform=self.ax_price.transAxes, fontfamily=FONT_FAMILY
        )
        self.canvas.draw_idle()

    def _render_chart(self):
        df = self._current_df
        if df is None or df.empty:
            return

        total = len(df)
        vis_count = min(max(self._view_count, 10), total)
        end_idx = total if self._view_end is None else max(vis_count, min(total, self._view_end))
        start_idx = max(0, end_idx - vis_count)

        self._visible_start_idx = start_idx
        self._visible_end_idx = end_idx

        # Sync Timeline Slider
        if total > vis_count:
            pct = ((end_idx - vis_count) / (total - vis_count)) * 100.0
        else:
            pct = 100.0
        self._is_updating_slider = True
        self.timeline_slider.set(pct)
        self._is_updating_slider = False

        sub_df = df.iloc[start_idx:end_idx].copy()
        self._visible_timestamps = list(sub_df.index)
        n = len(sub_df)
        indices = np.arange(n)

        self.ax_price.clear()
        self.ax_vol.clear()
        self.ax_rsi.clear()

        self.ax_vol.set_visible(self.var_show_volume.get())
        self.ax_rsi.set_visible(self.var_show_rsi.get())

        for ax in [self.ax_price, self.ax_vol, self.ax_rsi]:
            ax.set_facecolor(CHART_BG)
            ax.grid(True, color=CHART_GRID, linestyle=":", alpha=0.6)
            for spine in ax.spines.values():
                spine.set_color(COLOR_BORDER)
            ax.tick_params(colors=COLOR_TEXT_MUTED, labelsize=8)

        opens = sub_df["Open"].values.astype(float)
        highs = sub_df["High"].values.astype(float)
        lows = sub_df["Low"].values.astype(float)
        closes = sub_df["Close"].values.astype(float)

        bullish = closes >= opens
        bearish = ~bullish

        if self.var_chart_type.get() == "candles":
            if np.any(bullish):
                self.ax_price.vlines(indices[bullish], lows[bullish], highs[bullish], color=CANDLE_GREEN, linewidth=1.2)
            if np.any(bearish):
                self.ax_price.vlines(indices[bearish], lows[bearish], highs[bearish], color=CANDLE_RED, linewidth=1.2)

            body_low = np.minimum(opens, closes)
            body_height = np.maximum(np.abs(closes - opens), np.maximum((highs - lows) * 0.015, 1e-6))
            if np.any(bullish):
                self.ax_price.bar(indices[bullish], body_height[bullish], bottom=body_low[bullish], color=CANDLE_GREEN, width=0.65, align="center")
            if np.any(bearish):
                self.ax_price.bar(indices[bearish], body_height[bearish], bottom=body_low[bearish], color=CANDLE_RED, width=0.65, align="center")
        else:
            self.ax_price.plot(indices, closes, color=COLOR_ACCENT_BLUE, linewidth=1.8, label=f"{self.var_symbol.get()} Price")
            self.ax_price.fill_between(indices, np.min(lows), closes, color=COLOR_ACCENT_BLUE, alpha=0.15)

        # Compute EMAs over full df then slice so indicators stay accurate when scrolled
        if self.var_show_ema.get():
            full_close = df["Close"].astype(float)
            ema9 = full_close.ewm(span=9, adjust=False).mean().iloc[start_idx:end_idx].values
            ema21 = full_close.ewm(span=21, adjust=False).mean().iloc[start_idx:end_idx].values
            self.ax_price.plot(indices, ema9, color=COLOR_ACCENT_CYAN, linewidth=1.2, label="EMA 9", alpha=0.9)
            self.ax_price.plot(indices, ema21, color=COLOR_ACCENT_AMBER, linewidth=1.2, label="EMA 21", alpha=0.9)
            if total >= 30:
                sma30 = full_close.rolling(window=30, min_periods=1).mean().iloc[start_idx:end_idx].values
                self.ax_price.plot(indices, sma30, color=COLOR_ACCENT_PURPLE, linewidth=1.1, linestyle="--", label="SMA 30", alpha=0.8)

        # Live spot line & right badge
        current_spot = float(self._current_stats.get("current_price") or closes[-1])
        spot_color = CANDLE_GREEN if current_spot >= opens[-1] else CANDLE_RED
        self.ax_price.axhline(current_spot, color=spot_color, linestyle="--", linewidth=1.0, alpha=0.8)
        fmt_spot = f" {current_spot:,.2f}" if current_spot >= 1.0 else f" {current_spot:.4f}"
        self.ax_price.text(
            1.005, current_spot, fmt_spot,
            color="#ffffff", fontsize=8, weight="bold", va="center",
            transform=self.ax_price.get_yaxis_transform(),
            bbox=dict(boxstyle="square,pad=0.2", facecolor=spot_color, edgecolor="none")
        )

        # Overlay Active Position Entry / SL / TP lines for this symbol
        sym = self.var_symbol.get()
        pos_map = self.engine.exit_manager.get_all_positions() if getattr(self.engine, "exit_manager", None) else {}
        if sym in pos_map:
            pos = pos_map[sym]
            entry_p = float(getattr(pos, "entry_price", 0.0))
            sl_p = float(getattr(pos, "current_stop", 0.0))
            tp_p = float(getattr(pos, "take_profit", 0.0))
            if entry_p > 0:
                self.ax_price.axhline(entry_p, color=COLOR_ACCENT_BLUE, linestyle="-.", linewidth=1.0, label=f"Entry {entry_p:,.2f}")
            if sl_p > 0:
                self.ax_price.axhline(sl_p, color=CANDLE_RED, linestyle=":", linewidth=1.1, label=f"SL {sl_p:,.2f}")
            if tp_p > 0:
                self.ax_price.axhline(tp_p, color=CANDLE_GREEN, linestyle=":", linewidth=1.1, label=f"TP {tp_p:,.2f}")

        # Overlay Executed Orders from engine.trade_history near visible range
        for tr in self.engine.trade_history[:25]:
            if tr.get("symbol") == sym and n > 0:
                tr_p = float(tr.get("price", 0.0))
                tr_side = tr.get("side", "BUY")
                m_char = "^" if tr_side == "BUY" else "v"
                m_col = CANDLE_GREEN if tr_side == "BUY" else CANDLE_RED
                x_pos = max(0, n - 1)
                self.ax_price.scatter([x_pos], [tr_p], marker=m_char, color=m_col, s=85, edgecolors="#ffffff", linewidths=0.8, zorder=7)
                self.ax_price.annotate(
                    f"{tr_side} @{tr_p:,.2f}", (x_pos, tr_p),
                    textcoords="offset points", xytext=(-42, 8 if tr_side == "BUY" else -12),
                    fontsize=7, color=m_col, weight="bold"
                )

        # Overlay User Custom Drawings (Markers, Horizontal Lines, Trendlines)
        drawings = self._get_symbol_drawings(sym)
        for h in drawings["hlines"]:
            hp = h["price"]
            self.ax_price.axhline(hp, color=COLOR_ACCENT_CYAN, linestyle="--", linewidth=1.1, alpha=0.85)
            self.ax_price.text(0.01, hp, f" {h['label']}", color=COLOR_ACCENT_CYAN, fontsize=7, va="bottom", transform=self.ax_price.get_yaxis_transform())

        for tl in drawings["trendlines"]:
            if tl["ts1"] in self._visible_timestamps and tl["ts2"] in self._visible_timestamps:
                x1, x2 = self._visible_timestamps.index(tl["ts1"]), self._visible_timestamps.index(tl["ts2"])
                self.ax_price.plot([x1, x2], [tl["y1"], tl["y2"]], color=COLOR_ACCENT_AMBER, linewidth=1.6, zorder=6)

        for mk in drawings["markers"]:
            if mk["ts"] in self._visible_timestamps:
                mx = self._visible_timestamps.index(mk["ts"])
                mp = mk["price"]
                kind = mk["kind"]
                if kind == "BUY":
                    m_style, m_col, dy = "^", "#00e676", 10
                elif kind == "SELL":
                    m_style, m_col, dy = "v", "#ff5252", -14
                else:
                    m_style, m_col, dy = "D", COLOR_ACCENT_AMBER, 10
                self.ax_price.scatter([mx], [mp], marker=m_style, color=m_col, s=95, edgecolors="#ffffff", linewidths=0.9, zorder=8)
                self.ax_price.annotate(
                    mk["label"], (mx, mp),
                    textcoords="offset points", xytext=(0, dy), ha="center",
                    fontsize=7, weight="bold", color=m_col,
                    bbox=dict(boxstyle="round,pad=0.15", facecolor="#0d1117", edgecolor=m_col, alpha=0.85)
                )

        # Fit Y-axis tightly around visible candles + live spot
        y_min = min(float(np.min(lows)), current_spot)
        y_max = max(float(np.max(highs)), current_spot)
        pad = max((y_max - y_min) * 0.08, y_max * 0.002)
        self.ax_price.set_ylim(y_min - pad, y_max + pad)
        self.ax_price.set_xlim(-0.8, max(n - 0.2, 1))
        self.ax_price.legend(facecolor=COLOR_SURFACE_CARD, edgecolor=COLOR_BORDER, labelcolor=COLOR_TEXT_PRIMARY, fontsize=7, loc="upper left")

        # Volume Subplot
        if self.var_show_volume.get():
            volumes = sub_df["Volume"].values.astype(float) if "Volume" in sub_df.columns else np.zeros(n)
            if np.any(bullish):
                self.ax_vol.bar(indices[bullish], volumes[bullish], color=CANDLE_GREEN, alpha=0.6, width=0.65)
            if np.any(bearish):
                self.ax_vol.bar(indices[bearish], volumes[bearish], color=CANDLE_RED, alpha=0.6, width=0.65)
            vol_ma = pd.Series(volumes).rolling(window=10, min_periods=1).mean()
            self.ax_vol.plot(indices, vol_ma, color=COLOR_ACCENT_BLUE, linewidth=1.0)
            self.ax_vol.set_ylabel("Vol", color=COLOR_TEXT_MUTED, fontsize=7)

        # RSI Subplot
        if self.var_show_rsi.get():
            full_close = df["Close"].astype(float)
            delta = full_close.diff()
            gain = (delta.where(delta > 0, 0)).rolling(window=14, min_periods=1).mean()
            loss = (-delta.where(delta < 0, 0)).rolling(window=14, min_periods=1).mean()
            rs = gain / loss.replace(0, np.nan)
            rsi_full = (100 - (100 / (1 + rs))).fillna(50)
            rsi = rsi_full.iloc[start_idx:end_idx].values

            self.ax_rsi.plot(indices, rsi, color=COLOR_ACCENT_PURPLE, linewidth=1.4, label=f"RSI 14: {rsi[-1]:.1f}")
            self.ax_rsi.axhline(70, color=CANDLE_RED, linestyle=":", linewidth=1.0, alpha=0.7)
            self.ax_rsi.axhline(30, color=CANDLE_GREEN, linestyle=":", linewidth=1.0, alpha=0.7)
            self.ax_rsi.fill_between(indices, 30, 70, color="#21262d", alpha=0.4)
            self.ax_rsi.set_ylim(10, 90)
            self.ax_rsi.set_ylabel("RSI", color=COLOR_TEXT_MUTED, fontsize=7)
            self.ax_rsi.legend(facecolor=COLOR_SURFACE_CARD, edgecolor=COLOR_BORDER, labelcolor=COLOR_TEXT_PRIMARY, fontsize=7, loc="upper left")

        fmt = "%H:%M" if self.var_timeframe.get() in ["1m", "5m", "15m", "1h", "4h"] else "%b %d"
        date_labels = sub_df.index.strftime(fmt).values if hasattr(sub_df.index, "strftime") else [f"B{i}" for i in indices]
        step = max(1, n // 6)
        tick_locs = indices[::step]
        active_bottom_ax = self.ax_rsi if self.var_show_rsi.get() else (self.ax_vol if self.var_show_volume.get() else self.ax_price)
        active_bottom_ax.set_xticks(tick_locs)
        active_bottom_ax.set_xticklabels([date_labels[i] for i in tick_locs], rotation=0, fontsize=8)

        if active_bottom_ax is not self.ax_price:
            self.ax_price.tick_params(labelbottom=False)
        if active_bottom_ax is not self.ax_vol:
            self.ax_vol.tick_params(labelbottom=False)

        # Lightweight Crosshair Artists (hidden until mouse hover)
        self._ch_vlines = [
            ax.axvline(0, color="#8b949e", linestyle="--", linewidth=0.7, alpha=0.65, visible=False)
            for ax in (self.ax_price, self.ax_vol, self.ax_rsi)
        ]
        self._ch_hline = self.ax_price.axhline(current_spot, color="#8b949e", linestyle="--", linewidth=0.7, alpha=0.65, visible=False)

        self.canvas.draw_idle()

    # -------------------------------------------------------------------------
    # 2C. RIGHT TRADING SIDEBAR (ORDER TICKET ON TOP + ORDER BOOK/PRINTS BELOW)
    # -------------------------------------------------------------------------
    def _build_right_trading_sidebar(self):
        right_v = tk.PanedWindow(
            self.right_col, orient="vertical", bg="#30363d", sashwidth=5, sashrelief="raised", bd=0
        )
        right_v.pack(fill="both", expand=True)

        # Top: Always-Visible Order Ticket
        ticket_frame = tk.Frame(right_v, bg=COLOR_SURFACE_CARD)
        right_v.add(ticket_frame, minsize=258, height=272)
        self._build_order_ticket(ticket_frame)

        # Bottom: Tabbed Order Book & Market Prints
        book_tabs = ttk.Notebook(right_v)
        right_v.add(book_tabs, minsize=150, stretch="always")

        self.ob_frame = tk.Frame(book_tabs, bg=COLOR_SURFACE_CARD)
        book_tabs.add(self.ob_frame, text=" Order Book (L2) ")
        self._build_order_book_view()

        self.trades_frame = tk.Frame(book_tabs, bg=COLOR_SURFACE_CARD)
        book_tabs.add(self.trades_frame, text=" Market Prints ")
        self._build_recent_trades_view()

    def _build_order_ticket(self, parent):
        hdr = tk.Frame(parent, bg=COLOR_SURFACE_CARD)
        hdr.pack(fill="x", padx=8, pady=(6, 4))
        tk.Label(hdr, text="⚡ PLACE ORDER TICKET", font=FONT_SUBHEADING, fg=COLOR_ACCENT_CYAN, bg=COLOR_SURFACE_CARD).pack(side="left")
        add_info_icon(hdr, "Buy or Sell the active asset with custom Qty, Take-Profit %, and Stop-Loss %. Orders appear in 'Orders Placed' below.")

        # BUY / SELL Tabs
        side_row = tk.Frame(parent, bg=COLOR_SURFACE_CARD)
        side_row.pack(fill="x", padx=8, pady=(0, 5))

        self.btn_side_buy = tk.Button(
            side_row, text="BUY / LONG", font=FONT_BODY_BOLD,
            bg=CANDLE_GREEN, fg="#ffffff", relief="flat", cursor="hand2", pady=4,
            command=lambda: self._set_order_side("BUY")
        )
        self.btn_side_buy.pack(side="left", fill="x", expand=True, padx=(0, 2))

        self.btn_side_sell = tk.Button(
            side_row, text="SELL / CLOSE", font=FONT_BODY_BOLD,
            bg=COLOR_SURFACE_ELEVATED, fg=COLOR_TEXT_SECONDARY, relief="flat", cursor="hand2", pady=4,
            command=lambda: self._set_order_side("SELL")
        )
        self.btn_side_sell.pack(side="left", fill="x", expand=True, padx=(2, 0))

        # Order Type
        type_row = tk.Frame(parent, bg=COLOR_SURFACE_CARD)
        type_row.pack(fill="x", padx=8, pady=2)
        tk.Label(type_row, text="Order Type:", font=FONT_CAPTION, fg=COLOR_TEXT_MUTED, bg=COLOR_SURFACE_CARD).pack(side="left")
        for o_type in ["MARKET", "LIMIT"]:
            tk.Radiobutton(
                type_row, text=o_type, variable=self.var_order_type, value=o_type,
                font=FONT_CAPTION_BOLD, bg=COLOR_SURFACE_CARD, fg=COLOR_TEXT_PRIMARY,
                selectcolor=COLOR_SURFACE_ELEVATED, activebackground=COLOR_SURFACE_CARD
            ).pack(side="left", padx=6)

        # Price & Qty inputs
        grid = tk.Frame(parent, bg=COLOR_SURFACE_CARD)
        grid.pack(fill="x", padx=8, pady=2)
        grid.columnconfigure(1, weight=1)

        tk.Label(grid, text="Price:", font=FONT_CAPTION_BOLD, fg=COLOR_TEXT_MUTED, bg=COLOR_SURFACE_CARD).grid(row=0, column=0, sticky="w", pady=2)
        e_p = tk.Entry(grid, textvariable=self.var_order_price, font=FONT_CODE_BOLD, bg=COLOR_SURFACE_ELEVATED, fg=COLOR_TEXT_PRIMARY, insertbackground="#ffffff", relief="flat")
        e_p.grid(row=0, column=1, sticky="ew", padx=(6, 0), pady=2, ipady=2)
        e_p.bind("<KeyRelease>", lambda e: self._update_order_preview())

        tk.Label(grid, text="Quantity:", font=FONT_CAPTION_BOLD, fg=COLOR_TEXT_MUTED, bg=COLOR_SURFACE_CARD).grid(row=1, column=0, sticky="w", pady=2)
        e_q = tk.Entry(grid, textvariable=self.var_order_qty, font=FONT_CODE_BOLD, bg=COLOR_SURFACE_ELEVATED, fg=COLOR_TEXT_PRIMARY, insertbackground="#ffffff", relief="flat")
        e_q.grid(row=1, column=1, sticky="ew", padx=(6, 0), pady=2, ipady=2)
        e_q.bind("<KeyRelease>", lambda e: self._update_order_preview())

        # Quick USD/Unit Size Buttons
        preset_row = tk.Frame(parent, bg=COLOR_SURFACE_CARD)
        preset_row.pack(fill="x", padx=8, pady=2)
        for lbl, usd_amt in [("$500", 500), ("$1,000", 1000), ("$5,000", 5000), ("25% Cash", -25)]:
            tk.Button(
                preset_row, text=lbl, font=FONT_CAPTION, bg=COLOR_SURFACE_ELEVATED, fg=COLOR_TEXT_SECONDARY,
                relief="flat", cursor="hand2", padx=4, pady=1,
                command=lambda a=usd_amt: self._quick_fill_qty(a)
            ).pack(side="left", fill="x", expand=True, padx=1)

        # TP% & SL%
        risk_row = tk.Frame(parent, bg=COLOR_SURFACE_CARD)
        risk_row.pack(fill="x", padx=8, pady=3)
        tk.Label(risk_row, text="Take Profit %:", font=FONT_CAPTION, fg=COLOR_ACCENT_GREEN, bg=COLOR_SURFACE_CARD).pack(side="left")
        tk.Entry(risk_row, textvariable=self.var_order_tp, font=FONT_CODE_BOLD, width=5, bg=COLOR_SURFACE_ELEVATED, fg=COLOR_TEXT_PRIMARY, relief="flat").pack(side="left", padx=(3, 10), ipady=2)
        tk.Label(risk_row, text="Stop Loss %:", font=FONT_CAPTION, fg=COLOR_ACCENT_RED, bg=COLOR_SURFACE_CARD).pack(side="left")
        e_sl = tk.Entry(risk_row, textvariable=self.var_order_sl, font=FONT_CODE_BOLD, width=5, bg=COLOR_SURFACE_ELEVATED, fg=COLOR_TEXT_PRIMARY, relief="flat")
        e_sl.pack(side="left", padx=3, ipady=2)
        e_sl.bind("<KeyRelease>", lambda e: self._update_order_preview())

        # Preview & Submit
        self.lbl_order_preview = tk.Label(
            parent, text="Est. Cost: -- | Max SL Risk: --",
            font=FONT_CAPTION, fg=COLOR_TEXT_SECONDARY, bg=COLOR_SURFACE_ELEVATED, pady=3
        )
        self.lbl_order_preview.pack(fill="x", padx=8, pady=(2, 4))

        self.btn_submit_order = tk.Button(
            parent, text="⚡ BUY BTC-USD (PAPER)", font=FONT_BODY_BOLD,
            bg=CANDLE_GREEN, fg="#ffffff", activebackground="#1f8e82",
            relief="flat", cursor="hand2", pady=6,
            command=self._execute_user_order
        )
        self.btn_submit_order.pack(fill="x", padx=8, pady=(0, 6))

    def _set_order_side(self, side: str):
        self.var_order_side.set(side)
        if side == "BUY":
            self.btn_side_buy.config(bg=CANDLE_GREEN, fg="#ffffff")
            self.btn_side_sell.config(bg=COLOR_SURFACE_ELEVATED, fg=COLOR_TEXT_SECONDARY)
        else:
            self.btn_side_sell.config(bg=CANDLE_RED, fg="#ffffff")
            self.btn_side_buy.config(bg=COLOR_SURFACE_ELEVATED, fg=COLOR_TEXT_SECONDARY)
        self._update_order_preview()

    def _quick_fill_qty(self, amount: int):
        try:
            p = float(self.var_order_price.get())
            if p <= 0:
                return
            usd = (self.engine.sim_cash * 0.25) if amount == -25 else float(amount)
            q = usd / p
            self.var_order_qty.set(f"{q:.4f}" if q < 1 else f"{q:.2f}")
            self._update_order_preview()
        except ValueError:
            pass

    def _build_order_book_view(self):
        cols_hdr = tk.Frame(self.ob_frame, bg=COLOR_SURFACE_ELEVATED)
        cols_hdr.pack(fill="x", padx=4, pady=(4, 1))
        tk.Label(cols_hdr, text="Price (Click)", font=FONT_CAPTION_BOLD, fg=COLOR_TEXT_MUTED, bg=COLOR_SURFACE_ELEVATED, width=12, anchor="w").pack(side="left", padx=2)
        tk.Label(cols_hdr, text="Size", font=FONT_CAPTION_BOLD, fg=COLOR_TEXT_MUTED, bg=COLOR_SURFACE_ELEVATED, width=8, anchor="e").pack(side="left", padx=2)
        tk.Label(cols_hdr, text="Total", font=FONT_CAPTION_BOLD, fg=COLOR_TEXT_MUTED, bg=COLOR_SURFACE_ELEVATED, width=9, anchor="e").pack(side="left", padx=2)

        self.asks_container = tk.Frame(self.ob_frame, bg=COLOR_SURFACE_CARD)
        self.asks_container.pack(fill="x", padx=4)

        self.spread_banner = tk.Frame(self.ob_frame, bg="#111827", highlightbackground=COLOR_BORDER, highlightthickness=1)
        self.spread_banner.pack(fill="x", padx=4, pady=2)
        self.lbl_spread_price = tk.Label(self.spread_banner, text="--", font=FONT_BODY_BOLD, fg=CANDLE_GREEN, bg="#111827")
        self.lbl_spread_price.pack(side="left", padx=6)
        self.lbl_spread_val = tk.Label(self.spread_banner, text="Spread: --", font=FONT_CAPTION, fg=COLOR_TEXT_MUTED, bg="#111827")
        self.lbl_spread_val.pack(side="right", padx=6)

        self.bids_container = tk.Frame(self.ob_frame, bg=COLOR_SURFACE_CARD)
        self.bids_container.pack(fill="x", padx=4)

        self.ask_rows = [self._create_book_row(self.asks_container, CANDLE_RED) for _ in range(5)]
        self.bid_rows = [self._create_book_row(self.bids_container, CANDLE_GREEN) for _ in range(5)]

    def _create_book_row(self, parent, color):
        f = tk.Frame(parent, bg=COLOR_SURFACE_CARD, height=17)
        f.pack(fill="x", pady=1)
        f.pack_propagate(False)

        lbl_p = tk.Label(f, text="--", font=FONT_CODE_BOLD, fg=color, bg=COLOR_SURFACE_CARD, width=12, anchor="w", cursor="hand2")
        lbl_p.pack(side="left", padx=2)
        lbl_p.bind("<Button-1>", lambda e, l=lbl_p: self._fill_price_from_orderbook(l.cget("text")))
        lbl_sz = tk.Label(f, text="--", font=FONT_CODE, fg=COLOR_TEXT_PRIMARY, bg=COLOR_SURFACE_CARD, width=8, anchor="e")
        lbl_sz.pack(side="left", padx=2)
        lbl_tot = tk.Label(f, text="--", font=FONT_CODE, fg=COLOR_TEXT_MUTED, bg=COLOR_SURFACE_CARD, width=9, anchor="e")
        lbl_tot.pack(side="left", padx=2)
        return (f, lbl_p, lbl_sz, lbl_tot)

    def _fill_price_from_orderbook(self, text):
        clean = text.replace("$", "").replace("₹", "").replace(",", "").strip()
        try:
            float(clean)
            self.var_order_type.set("LIMIT")
            self.var_order_price.set(clean)
            self._update_order_preview()
        except ValueError:
            pass

    def _update_order_book_ui(self, ob_data):
        curr = self._current_stats.get("currency", "$")
        asks = ob_data.get("asks", [])[-5:]
        bids = ob_data.get("bids", [])[:5]

        for i, (_, lp, ls, lt) in enumerate(self.ask_rows):
            if i < len(asks):
                p, sz, tot = asks[i]
                lp.config(text=f"{curr}{p:,.2f}" if p >= 1.0 else f"{curr}{p:.4f}")
                ls.config(text=f"{sz:.4f}")
                lt.config(text=f"{tot:.4f}")
            else:
                lp.config(text="--"); ls.config(text="--"); lt.config(text="--")

        for i, (_, lp, ls, lt) in enumerate(self.bid_rows):
            if i < len(bids):
                p, sz, tot = bids[i]
                lp.config(text=f"{curr}{p:,.2f}" if p >= 1.0 else f"{curr}{p:.4f}")
                ls.config(text=f"{sz:.4f}")
                lt.config(text=f"{tot:.4f}")
            else:
                lp.config(text="--"); ls.config(text="--"); lt.config(text="--")

        spread = ob_data.get("spread", 0.0)
        spread_pct = ob_data.get("spread_pct", 0.0)
        curr_p = float(self._current_stats.get("current_price") or 0.0)
        if curr_p > 0:
            self.lbl_spread_price.config(text=f"{curr}{curr_p:,.2f}" if curr_p >= 1.0 else f"{curr}{curr_p:.4f}")
            self.lbl_spread_val.config(text=f"Spread: {curr}{spread:,.2f} ({spread_pct:.3f}%)")

    def _build_recent_trades_view(self):
        cols = ("time", "side", "price", "size")
        self.tree_trades = ttk.Treeview(self.trades_frame, columns=cols, show="headings", height=8)
        for col, lbl, w, anc in [("time", "Time", 58, "center"), ("side", "Side", 42, "center"), ("price", "Price", 78, "e"), ("size", "Size", 60, "e")]:
            self.tree_trades.heading(col, text=lbl)
            self.tree_trades.column(col, width=w, anchor=anc)
        self.tree_trades.tag_configure("BUY", foreground=CANDLE_GREEN, font=FONT_CODE_BOLD)
        self.tree_trades.tag_configure("SELL", foreground=CANDLE_RED, font=FONT_CODE_BOLD)
        scroll = ttk.Scrollbar(self.trades_frame, orient="vertical", command=self.tree_trades.yview)
        self.tree_trades.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y", padx=(0, 2), pady=2)
        self.tree_trades.pack(side="left", fill="both", expand=True, padx=4, pady=2)

    def _add_trade_to_tape(self, trade):
        curr = self._current_stats.get("currency", "$")
        t_side = trade.get("side", "BUY")
        t_price = trade.get("price", 0.0)
        p_str = f"{curr}{t_price:,.2f}" if t_price >= 1.0 else f"{curr}{t_price:.4f}"
        self.tree_trades.insert("", 0, values=(trade.get("time", ""), t_side, p_str, f"{trade.get('size', 0.0):.4f}"), tags=(t_side,))
        children = self.tree_trades.get_children()
        if len(children) > 25:
            self.tree_trades.delete(children[-1])

    # -------------------------------------------------------------------------
    # 3. RESIZABLE BOTTOM DRAWER (OPEN POSITIONS & PLACED ORDERS HISTORY)
    # -------------------------------------------------------------------------
    def _build_bottom_drawer(self):
        hdr = tk.Frame(self.bottom_drawer, bg=COLOR_SURFACE_CARD)
        hdr.pack(fill="x", padx=8, pady=(3, 0))

        self.drawer_notebook = ttk.Notebook(self.bottom_drawer)
        self.drawer_notebook.pack(fill="both", expand=True, padx=4, pady=(0, 3))

        # Tab A: Open Positions
        self.tab_open_pos = tk.Frame(self.drawer_notebook, bg=COLOR_SURFACE_CARD)
        self.drawer_notebook.add(self.tab_open_pos, text=" 📂 Open Positions (0) ")

        pos_bar = tk.Frame(self.tab_open_pos, bg=COLOR_SURFACE_CARD)
        pos_bar.pack(fill="x", padx=6, pady=2)
        tk.Label(pos_bar, text="Drag the divider bar above to resize panels", font=FONT_CAPTION, fg=COLOR_TEXT_MUTED, bg=COLOR_SURFACE_CARD).pack(side="left")
        tk.Button(
            pos_bar, text="❌ Close Selected Position", font=FONT_CAPTION_BOLD,
            bg="#3b1f24", fg=COLOR_ACCENT_RED, relief="flat", cursor="hand2", padx=8, pady=1,
            command=self._close_selected_position
        ).pack(side="right")

        p_cols = ("sym", "qty", "entry", "price", "pnl", "sl", "tp")
        self.tree_pos = ttk.Treeview(self.tab_open_pos, columns=p_cols, show="headings", height=4)
        for col, lbl, w, anc in [
            ("sym", "Asset", 80, "center"), ("qty", "Size", 70, "center"),
            ("entry", "Entry Price", 90, "e"), ("price", "Mark Price", 90, "e"),
            ("pnl", "Unrealized P&L", 145, "center"), ("sl", "Stop-Loss", 85, "e"), ("tp", "Take-Profit", 85, "e")
        ]:
            self.tree_pos.heading(col, text=lbl)
            self.tree_pos.column(col, width=w, anchor=anc)
        self.tree_pos.tag_configure("PROFIT", foreground=CANDLE_GREEN, font=FONT_CODE_BOLD)
        self.tree_pos.tag_configure("LOSS", foreground=CANDLE_RED, font=FONT_CODE_BOLD)
        pos_scroll = ttk.Scrollbar(self.tab_open_pos, orient="vertical", command=self.tree_pos.yview)
        self.tree_pos.configure(yscrollcommand=pos_scroll.set)
        pos_scroll.pack(side="right", fill="y")
        self.tree_pos.pack(side="left", fill="both", expand=True)

        # Tab B: Orders Placed / History
        self.tab_placed_orders = tk.Frame(self.drawer_notebook, bg=COLOR_SURFACE_CARD)
        self.drawer_notebook.add(self.tab_placed_orders, text=" 🧾 Orders Placed (0) ")

        o_cols = ("time", "side", "symbol", "qty", "price", "status", "reason")
        self.tree_placed_orders = ttk.Treeview(self.tab_placed_orders, columns=o_cols, show="headings", height=4)
        for col, lbl, w, anc in [
            ("time", "Time", 80, "center"), ("side", "Side", 55, "center"),
            ("symbol", "Asset", 85, "center"), ("qty", "Qty", 65, "center"),
            ("price", "Fill Price", 90, "e"), ("status", "Status", 120, "w"), ("reason", "Order Reason", 240, "w")
        ]:
            self.tree_placed_orders.heading(col, text=lbl)
            self.tree_placed_orders.column(col, width=w, anchor=anc)
        self.tree_placed_orders.tag_configure("BUY", foreground=CANDLE_GREEN, font=FONT_CODE_BOLD)
        self.tree_placed_orders.tag_configure("SELL", foreground=CANDLE_RED, font=FONT_CODE_BOLD)
        o_scroll = ttk.Scrollbar(self.tab_placed_orders, orient="vertical", command=self.tree_placed_orders.yview)
        self.tree_placed_orders.configure(yscrollcommand=o_scroll.set)
        o_scroll.pack(side="right", fill="y")
        self.tree_placed_orders.pack(side="left", fill="both", expand=True)

        self._refresh_positions()
        self._refresh_orders()
        self._update_order_preview()

    def _update_order_preview(self):
        try:
            curr = self._current_stats.get("currency", "$")
            p = float(self.var_order_price.get())
            q = float(self.var_order_qty.get())
            sl = float(self.var_order_sl.get())
            cost = p * q
            max_loss = cost * (sl / 100.0)
            side = self.var_order_side.get()
            mode_lbl = "PAPER" if self.engine.is_paper_trading else "LIVE"
            self.lbl_order_preview.config(
                text=f"Est. Value: {curr}{cost:,.2f}  |  Max Risk: {curr}{max_loss:,.2f} (-{sl:.1f}%)"
            )
            self.btn_submit_order.config(
                text=f"⚡ {side} {self.var_symbol.get()} ({mode_lbl})",
                bg=CANDLE_GREEN if side == "BUY" else CANDLE_RED
            )
        except ValueError:
            self.lbl_order_preview.config(text="Enter valid numeric Price, Qty, and SL%")

    def _execute_user_order(self):
        sym = self.var_symbol.get().strip().upper()
        side = self.var_order_side.get()
        o_type = self.var_order_type.get()
        try:
            qty_val = float(self.var_order_qty.get())
            price_val = float(self.var_order_price.get())
            tp_val = float(self.var_order_tp.get())
            sl_val = float(self.var_order_sl.get())
        except ValueError:
            messagebox.showerror("Invalid Input", "Please enter valid numeric values for Price, Qty, TP%, and SL%.")
            return

        if not self.engine.is_paper_trading:
            if not messagebox.askyesno("LIVE ORDER CONFIRMATION", f"Place REAL MONEY {side} order for {qty_val:g} {sym} @ ~{price_val:,.2f}?"):
                return

        ok, msg = self.engine.place_manual_order(
            symbol=sym, side=side, qty=qty_val, price=price_val,
            order_type=o_type, tp_pct=tp_val, sl_pct=sl_val
        )
        if not ok:
            messagebox.showwarning("Order Not Executed", msg)
            return

        self._add_trade_to_tape({
            "time": datetime.now().strftime("%H:%M:%S"),
            "price": price_val, "size": qty_val, "side": side,
            "value": round(price_val * qty_val, 2),
        })
        self._refresh_positions()
        self._refresh_orders()
        self._render_chart()
        if self.gui and hasattr(self.gui, "toast_mgr"):
            self.gui.toast_mgr.show("Order Executed", msg, "SUCCESS")
        if self.gui and hasattr(self.gui, "_process_ui_update"):
            self.gui._process_ui_update()

    def _close_selected_position(self):
        sel = self.tree_pos.selection()
        sym = sel[0] if sel else self.var_symbol.get()
        if sym in ["--", "No active open positions"]:
            return
        if hasattr(self.engine, "close_position_manual"):
            self.engine.close_position_manual(sym)
        self._refresh_positions()
        self._refresh_orders()
        self._render_chart()
        if self.gui and hasattr(self.gui, "_process_ui_update"):
            self.gui._process_ui_update()

    def _refresh_positions(self):
        if not hasattr(self, "tree_pos") or not self.tree_pos.winfo_exists():
            return
        for r in self.tree_pos.get_children():
            self.tree_pos.delete(r)

        curr_p = float(self._current_stats.get("current_price") or 0.0)
        curr = self.engine.currency
        positions = {}
        if hasattr(self.engine, "exit_manager") and self.engine.exit_manager:
            try:
                positions = self.engine.exit_manager.get_all_positions()
            except Exception:
                pass
        if not positions and hasattr(self.engine, "sim_positions"):
            positions = getattr(self.engine, "sim_positions", {})

        self.drawer_notebook.tab(self.tab_open_pos, text=f" 📂 Open Positions ({len(positions)}) ")

        if not positions:
            self.tree_pos.insert("", "end", values=("--", "--", "--", "--", "No open positions — place a BUY order in the right Order Ticket", "--", "--"))
            return

        for sym, pos in positions.items():
            entry_p = getattr(pos, "entry_price", getattr(pos, "avg_cost", 0.0))
            qty = getattr(pos, "qty", 0.0)
            if sym == self.var_symbol.get() and curr_p > 0:
                mark_p = curr_p
            else:
                mark_p = self.engine.stock_stats.get(sym, {}).get("price", getattr(pos, "current_price", entry_p))
            side = getattr(pos, "side", "BUY")
            pnl_amt = ((mark_p - entry_p) * qty) if side == "BUY" else ((entry_p - mark_p) * qty)
            pnl_pct = (pnl_amt / max(entry_p * qty, 0.001)) * 100.0
            tag = "PROFIT" if pnl_amt >= 0 else "LOSS"
            sl_v = getattr(pos, "current_stop", getattr(pos, "stop_loss", 0.0))
            tp_v = getattr(pos, "take_profit", 0.0)

            self.tree_pos.insert("", "end", iid=sym, values=(
                sym, f"{qty:g}", f"{curr}{entry_p:,.2f}", f"{curr}{mark_p:,.2f}",
                f"{curr}{pnl_amt:+,.2f} ({pnl_pct:+.2f}%)",
                f"{curr}{sl_v:,.2f}" if sl_v > 0 else "--",
                f"{curr}{tp_v:,.2f}" if tp_v > 0 else "--",
            ), tags=(tag,))

    def _refresh_orders(self):
        if not hasattr(self, "tree_placed_orders") or not self.tree_placed_orders.winfo_exists():
            return
        for r in self.tree_placed_orders.get_children():
            self.tree_placed_orders.delete(r)

        trades = self.engine.trade_history or []
        self.drawer_notebook.tab(self.tab_placed_orders, text=f" 🧾 Orders Placed ({len(trades)}) ")

        if not trades:
            self.tree_placed_orders.insert("", "end", values=("--:--:--", "--", "--", "--", "--", "No orders placed yet", "Use the Order Ticket on the right"))
            return

        curr = self.engine.currency
        for tr in trades[:30]:
            t_str = tr["time"].split(" ")[1] if " " in tr["time"] else tr["time"]
            side = tr.get("side", "BUY")
            self.tree_placed_orders.insert("", "end", values=(
                t_str, side, tr.get("symbol", ""), f"{tr.get('qty', 0):g}",
                f"{curr}{tr.get('price', 0.0):,.2f}", tr.get("status", ""), tr.get("reason", "")
            ), tags=(side,))

    # -------------------------------------------------------------------------
    # EVENT HANDLING & SERVICE SUBSCRIPTION
    # -------------------------------------------------------------------------
    def _setup_event_listeners(self):
        self.live_service.register_listener(self._on_market_event)
        self._pulse_beacon()
        self._drain_event_queue()

    def _pulse_beacon(self):
        if not self.winfo_exists():
            return
        self._is_blinking = not self._is_blinking
        self.lbl_live_beacon.config(fg=COLOR_ACCENT_GREEN if self._is_blinking else COLOR_TEXT_MUTED)
        self.after(800, self._pulse_beacon)

    def _on_market_event(self, event_type: str, data: Any):
        self._event_queue.put((event_type, data))

    def _drain_event_queue(self):
        if not self.winfo_exists():
            return
        processed = 0
        while processed < 40:
            try:
                evt_type, payload = self._event_queue.get_nowait()
                self._process_event(evt_type, payload)
                processed += 1
            except queue.Empty:
                break
            except Exception:
                processed += 1
        self.after(80, self._drain_event_queue)

    def _process_event(self, event_type: str, data: Any):
        if event_type == "TICK":
            self._current_stats = data
            self._update_stats_header(data)
            self._refresh_positions()
        elif event_type == "ORDERBOOK":
            self._update_order_book_ui(data)
        elif event_type == "TRADE":
            self._add_trade_to_tape(data)
        elif event_type == "TRADES_INIT":
            self.tree_trades.delete(*self.tree_trades.get_children())
            for tr in reversed(data):
                self._add_trade_to_tape(tr)
        elif event_type == "OHLC":
            self._current_df = data
            self._render_chart()
        elif event_type == "TICKER_STRIP":
            for c in data:
                sym = c.get("symbol", "").upper()
                pr = float(c.get("current_price") or 0.0)
                chg = float(c.get("price_change_percentage_24h") or 0.0)
                self._render_ticker_chip(sym, pr, chg)
                pair = f"{sym}-USD"
                if pair in self._watchlist_rows:
                    self._watchlist_rows[pair]["price"] = pr
                    self._watchlist_rows[pair]["chg"] = chg
            self._refresh_watchlist_tree()

    def _update_stats_header(self, stats: Dict[str, Any]):
        curr = stats.get("currency", "$")
        src = stats.get("data_source", "Live Feed")
        self.lbl_source_pill.config(text=src, fg=COLOR_ACCENT_CYAN if "CoinGecko" in src else COLOR_ACCENT_GREEN)

        p = float(stats.get("current_price") or 0.0)
        chg = float(stats.get("price_change_percentage_24h") or 0.0)
        hi = float(stats.get("high_24h") or 0.0)
        lo = float(stats.get("low_24h") or 0.0)
        vol = float(stats.get("total_volume") or 0.0)
        if p <= 0:
            return

        p_str = f"{curr}{p:,.2f}" if p >= 1.0 else f"{curr}{p:.4f}"
        self.lbl_big_price.config(text=p_str, fg=CANDLE_GREEN if chg >= 0 else CANDLE_RED)
        self.lbl_24h_change.config(text=f"{chg:+.2f}% {'▲' if chg >= 0 else '▼'}", bg="#194d33" if chg >= 0 else "#4d1919")
        self.lbl_stat_high.config(text=f"{curr}{hi:,.2f}" if hi >= 1.0 else f"{curr}{hi:.4f}")
        self.lbl_stat_low.config(text=f"{curr}{lo:,.2f}" if lo >= 1.0 else f"{curr}{lo:.4f}")

        if vol >= 1e9:
            vol_str = f"{curr}{vol/1e9:.2f}B"
        elif vol >= 1e6:
            vol_str = f"{curr}{vol/1e6:.2f}M"
        elif vol > 0:
            vol_str = f"{curr}{vol:,.0f}"
        else:
            vol_str = "--"
        self.lbl_stat_vol.config(text=vol_str)

        if self.var_order_type.get() == "MARKET":
            self.var_order_price.set(f"{p:.2f}" if p >= 1.0 else f"{p:.4f}")
            self._update_order_preview()

    def _on_select_symbol(self, symbol: str):
        clean_sym = symbol.upper().strip()
        self.var_symbol.set(clean_sym)
        self.cb_active_symbol.set(clean_sym)
        self._view_end = None
        self._trend_anchor = None

        tf = self.var_timeframe.get()
        days = 90 if tf == "1d" else (30 if tf == "4h" else 7)
        self._render_empty_chart()
        self.tree_trades.delete(*self.tree_trades.get_children())
        self.live_service.set_active_symbol(clean_sym, days=days, timeframe=tf)
        self.engine.set_selected_symbol(clean_sym)
        self._update_order_preview()

    def _set_timeframe(self, tf: str, days: int):
        self.var_timeframe.set(tf)
        self._view_end = None
        for k, btn in self.tf_buttons.items():
            btn.config(
                bg=COLOR_ACCENT_BLUE if k == tf else COLOR_SURFACE_ELEVATED,
                fg="#ffffff" if k == tf else COLOR_TEXT_PRIMARY
            )
        self._render_empty_chart()
        self.live_service.set_active_symbol(self.var_symbol.get(), days=days, timeframe=tf)

    def _toggle_chart_style(self):
        nxt = "line" if self.var_chart_type.get() == "candles" else "candles"
        self.var_chart_type.set(nxt)
        self.btn_chart_style.config(text="📈 Line" if nxt == "line" else "🕯️ Candles")
        self._render_chart()

    def _toggle_streaming(self):
        if self.var_streaming.get():
            self.var_streaming.set(False)
            self.live_service.stop()
            self.btn_stream.config(text="⚡ Stream: PAUSED", bg="#3b1f24")
        else:
            self.var_streaming.set(True)
            self.live_service.start()
            self.btn_stream.config(text="⚡ Stream: ON", bg="#1f4a30")
