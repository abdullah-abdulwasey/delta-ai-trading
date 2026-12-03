import sys
import os

# Guarantee stdout and stderr exist even in windowed (noconsole) mode
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
import threading
from datetime import datetime
import re

import matplotlib
matplotlib.use("TkAgg")
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from bot_engine import BotEngine
from execution.markets import MARKET_PRESETS
from backtest.backtest_engine import run_backtest_simulation
from strategies.registry import list_strategies
from services.coingecko_service import CoinGecko
from services.ai_crypto_service import AICryptoService
from services.live_market_service import LiveMarketService
from backtest.ai_crypto_backtest import run_ai_crypto_backtest
from ai_crypto_bot import AICryptoBot
from data_access.models.coin import Coin
from utils.load_env import (
    cg_api_key, openai_api_key, tp, sl, qty, price_change,
    min_reserves_usd, min_volume_24h, min_buys_24h
)

from ui.theme import (
    COLOR_BG_MAIN, COLOR_SURFACE_CARD, COLOR_SURFACE_ELEVATED, COLOR_BORDER,
    COLOR_TEXT_PRIMARY, COLOR_TEXT_SECONDARY, COLOR_TEXT_MUTED,
    COLOR_ACCENT_BLUE, COLOR_ACCENT_GREEN, COLOR_ACCENT_RED, COLOR_ACCENT_AMBER,
    COLOR_ACCENT_CYAN, COLOR_ACCENT_PURPLE,
    FONT_TITLE_HERO, FONT_HEADING, FONT_SUBHEADING, FONT_BODY,
    FONT_BODY_BOLD, FONT_CAPTION, FONT_CAPTION_BOLD, FONT_CODE, FONT_CODE_BOLD,
    FONT_NUMBER_CARD,
    configure_app_styles, ACTIVE_THEME
)
from ui.copy import get_signal_display
from ui.presets import apply_preset_to_engine
from ui.settings import load_ui_settings, save_ui_settings
from ui.widgets import (
    Tooltip, add_info_icon, ToastManager, GlossaryWindow, PreTradeConfirmDialog
)
from ui.onboarding import WelcomeWizard, GettingStartedChecklistCard, GuidedTourModal
from ui.live_platform_view import LivePlatformView
from ui.market_tab import MarketTab


def _sanitize_geometry(geom: str) -> str:
    """Ensures saved window geometry stays visible on primary display."""
    default_geom = "1440x900"
    if not isinstance(geom, str):
        return default_geom
    m = re.match(r"^(\d+)x(\d+)(?:([+-]-?\d+)([+-]-?\d+))?$", geom.strip())
    if not m:
        return default_geom
    w, h = max(1120, int(m.group(1))), max(720, int(m.group(2)))
    if m.group(3) and m.group(4):
        try:
            x = int(m.group(3).lstrip("+"))
            y = int(m.group(4).lstrip("+"))
        except ValueError:
            return f"{w}x{h}"
        if x < 0 or y < 0 or x > 2400 or y > 1400:
            return f"{w}x{h}"
        return f"{w}x{h}+{x}+{y}"
    return f"{w}x{h}"


class TradingBotGUI(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Universal Algo-Trader — Multi-Asset Trading & Safety Cockpit")

        self.ui_settings = load_ui_settings()
        self.geometry(_sanitize_geometry(self.ui_settings.get("window_geometry", "1440x900")))
        self.minsize(1160, 740)
        self.configure(bg=COLOR_BG_MAIN)

        self.toast_mgr = ToastManager(self)

        self.env_api_key = os.environ.get("APCA_API_KEY_ID", "")
        self.env_secret_key = os.environ.get("APCA_API_SECRET_KEY", "")

        # Mode & Preset State
        self.var_user_mode = tk.StringVar(value=self.ui_settings.get("user_mode", "beginner"))
        self.var_preset = tk.StringVar(value=self.ui_settings.get("active_preset", "cautious"))
        self.var_cb_mode = tk.BooleanVar(value=self.ui_settings.get("colorblind_mode", False))
        ACTIVE_THEME.colorblind_mode = self.var_cb_mode.get()

        init_market = self.ui_settings.get("selected_market", "US_STOCKS")
        if init_market not in MARKET_PRESETS:
            init_market = "US_STOCKS"
        self.var_market = tk.StringVar(value=init_market)
        self.var_timeframe = tk.StringVar(value="1d")
        self.var_fast_sma = tk.IntVar(value=20)
        self.var_slow_sma = tk.IntVar(value=50)
        self.var_max_dd = tk.DoubleVar(value=5.0)
        self.var_max_pos = tk.DoubleVar(value=5.0)
        self.var_interval = tk.IntVar(value=30)
        self.var_mode = tk.StringVar(value="simulation")
        self.var_strategy = tk.StringVar(value="sma_crossover")
        self.var_log_level = tk.StringVar(value="ALL")
        self.var_log_search = tk.StringVar(value="")
        self.var_show_pipeline_details = tk.BooleanVar(value=False)
        self.var_show_overview = tk.BooleanVar(value=True)

        # AI Crypto & CoinGecko parameters
        self.cg_client = CoinGecko()
        self.ai_service = AICryptoService()
        self.ai_bot = AICryptoBot()

        self.var_cg_api_key = tk.StringVar(value=cg_api_key)
        self.var_openai_api_key = tk.StringVar(value=openai_api_key)
        self.var_tp = tk.DoubleVar(value=tp)
        self.var_sl = tk.DoubleVar(value=sl)
        self.var_order_amt = tk.DoubleVar(value=qty)
        self.var_min_reserves = tk.DoubleVar(value=min_reserves_usd)
        self.var_min_vol = tk.DoubleVar(value=min_volume_24h)
        self.var_min_buys = tk.DoubleVar(value=min_buys_24h)

        self.var_ai_crypto_sym = tk.StringVar(value="BTC")
        self.var_ai_bt_days = tk.IntVar(value=30)
        self.var_ai_bt_stride = tk.IntVar(value=4)

        self._pending_update = False
        self._suppress_tab_switch = False
        self.market_tabs: Dict[str, MarketTab] = {}

        # Initialize Bot Engine
        self.engine = BotEngine(
            market_preset=self.var_market.get(),
            fast_period=self.var_fast_sma.get(),
            slow_period=self.var_slow_sma.get(),
            max_drawdown_pct=self.var_max_dd.get(),
            max_position_size_pct=self.var_max_pos.get(),
            interval_seconds=self.var_interval.get(),
            timeframe=self.var_timeframe.get(),
            mode=self.var_mode.get(),
            api_key=self.env_api_key,
            secret_key=self.env_secret_key,
            on_update=self._schedule_ui_update,
            on_timer=self._schedule_timer_update
        )

        if self.is_beginner_mode:
            apply_preset_to_engine(self.engine, self.var_preset.get())

        # Dynamic strategy form & filter vars
        filters_cfg = self.engine.strategy_settings.get("filters", {})
        self.var_filter_adx = tk.BooleanVar(value=filters_cfg.get("adx", {}).get("enabled", False))
        self.var_filter_volume = tk.BooleanVar(value=filters_cfg.get("volume", {}).get("enabled", False))
        self.var_filter_atr = tk.BooleanVar(value=filters_cfg.get("atr", {}).get("enabled", False))
        self.var_filter_regime = tk.BooleanVar(value=filters_cfg.get("regime", {}).get("enabled", False))
        self.strategy_param_vars = {}

        # Risk & Execution variables
        self.var_risk_per_trade = tk.DoubleVar(value=self.engine.position_sizer.risk_per_trade_pct)
        self.var_atr_multiplier = tk.DoubleVar(value=self.engine.position_sizer.atr_multiplier)
        self.var_r_multiple = tk.DoubleVar(value=self.engine.position_sizer.r_multiple)
        self.var_max_pos = tk.DoubleVar(value=self.engine.position_sizer.max_position_size_pct)
        self.var_max_open_pos = tk.IntVar(value=self.engine.position_sizer.max_open_positions)
        self.var_max_total_exposure = tk.DoubleVar(value=self.engine.position_sizer.max_total_exposure_pct)
        self.var_daily_loss = tk.DoubleVar(value=self.engine.risk_manager.daily_loss_limit_pct)

        # Build UI
        self._setup_styles()
        self._build_menu_bar()
        self._build_mode_banner()
        self._build_header()
        self._build_pipeline_bar()
        self._build_kpi_cards()
        self._build_notebook()

        # Keyboard Shortcuts
        self.bind_all("<F1>", lambda e: self._open_glossary())
        self.bind_all("<Control-s>", lambda e: self.engine.trigger_single_cycle())
        self.bind_all("<Control-S>", lambda e: self.engine.trigger_single_cycle())
        self.bind_all("<Control-b>", lambda e: self._switch_to_backtest_tab())
        self.bind_all("<Control-B>", lambda e: self._switch_to_backtest_tab())
        self.bind_all("<Control-Shift-K>", lambda e: self._confirm_emergency_liquidate())
        self.bind_all("<Control-Shift-k>", lambda e: self._confirm_emergency_liquidate())

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        if "--smoke-test" not in sys.argv:
            self.after(300, self.engine.trigger_single_cycle)

        if not self.ui_settings.get("onboarding_completed", False) and "--smoke-test" not in sys.argv:
            self.after(600, self._open_welcome_wizard)

    @property
    def is_beginner_mode(self) -> bool:
        return self.var_user_mode.get() == "beginner"

    def _setup_styles(self):
        configure_app_styles(self, ACTIVE_THEME)

    # -------------------------------------------------------------------------
    # MENU BAR
    # -------------------------------------------------------------------------
    def _build_menu_bar(self):
        menubar = tk.Menu(self, bg=COLOR_SURFACE_CARD, fg=COLOR_TEXT_PRIMARY, activebackground="#26354a", activeforeground="#ffffff")
        self.config(menu=menubar)

        file_menu = tk.Menu(menubar, tearoff=0, bg=COLOR_SURFACE_CARD, fg=COLOR_TEXT_PRIMARY)
        menubar.add_cascade(label="File", menu=file_menu)
        file_menu.add_command(label="Export Activity Log...", command=self._on_export_logs)
        file_menu.add_separator()
        file_menu.add_command(label="Exit", command=self._on_close)

        view_menu = tk.Menu(menubar, tearoff=0, bg=COLOR_SURFACE_CARD, fg=COLOR_TEXT_PRIMARY)
        menubar.add_cascade(label="View", menu=view_menu)
        view_menu.add_command(label="🎓 Switch to Beginner Mode", command=lambda: self._set_user_mode("beginner"))
        view_menu.add_command(label="⚡ Switch to Pro Mode", command=lambda: self._set_user_mode("pro"))
        view_menu.add_separator()
        view_menu.add_checkbutton(label="🎨 Colorblind-Safe Palette", variable=self.var_cb_mode, command=self._toggle_colorblind_mode)

        help_menu = tk.Menu(menubar, tearoff=0, bg=COLOR_SURFACE_CARD, fg=COLOR_TEXT_PRIMARY)
        menubar.add_cascade(label="Help", menu=help_menu)
        help_menu.add_command(label="🚀 Quick Start Walkthrough...", command=self._open_welcome_wizard)
        help_menu.add_command(label="🧭 Take Guided Tour...", command=self._open_tour)
        help_menu.add_command(label="📖 Trading Glossary (Plain English)...", command=self._open_glossary, accelerator="F1")
        help_menu.add_command(label="⌨️ Keyboard Shortcuts...", command=self._open_shortcuts_modal)
        help_menu.add_command(label="ℹ️ What Do These Signals Mean?...", command=self._open_signals_guide)
        help_menu.add_separator()
        help_menu.add_command(label="💬 Copy Diagnostics Report...", command=self._report_problem)
        help_menu.add_command(label="🛡️ Safety & Educational Disclaimer...", command=self._open_disclaimer)

    # -------------------------------------------------------------------------
    # SAFETY & MODE TOP BANNER
    # -------------------------------------------------------------------------
    def _build_mode_banner(self):
        self.banner_frame = tk.Frame(self, bg="#1a3826", height=30)
        self.banner_frame.pack(fill="x", side="top")

        left_box = tk.Frame(self.banner_frame, bg="#1a3826")
        left_box.pack(side="left", padx=12, pady=3)

        self.lbl_banner_mode = tk.Label(
            left_box,
            text="🛡️ PRACTICE SANDBOX (Paper Trading — Simulated Money)",
            font=FONT_BODY_BOLD, fg=COLOR_ACCENT_GREEN, bg="#1a3826"
        )
        self.lbl_banner_mode.pack(side="left")

        self.lbl_banner_sub = tk.Label(
            left_box,
            text="• $0 real money at risk. Test strategies & signals safely.",
            font=FONT_CAPTION, fg=COLOR_TEXT_SECONDARY, bg="#1a3826"
        )
        self.lbl_banner_sub.pack(side="left", padx=(8, 0))

        right_box = tk.Frame(self.banner_frame, bg="#1a3826")
        right_box.pack(side="right", padx=12, pady=2)

        self.btn_banner_toggle = tk.Button(
            right_box, text="🔓 SWITCH TO LIVE", font=FONT_CAPTION_BOLD,
            bg="#234e35", fg="#ffffff", activebackground="#2ea043",
            relief="flat", cursor="hand2", padx=8, pady=1,
            command=self._toggle_live_trading_mode
        )
        self.btn_banner_toggle.pack(side="right", padx=(4, 0))

        btn_glossary = tk.Button(
            right_box, text="📖 Glossary (F1)", font=FONT_CAPTION_BOLD,
            bg=COLOR_SURFACE_ELEVATED, fg=COLOR_ACCENT_CYAN,
            relief="flat", cursor="hand2", padx=8, pady=1,
            command=self._open_glossary
        )
        btn_glossary.pack(side="right", padx=4)

        mode_btn_text = "🎓 Beginner Mode" if self.is_beginner_mode else "⚡ Pro Mode"
        mode_btn_bg = "#1f4a30" if self.is_beginner_mode else "#2d3748"
        self.btn_mode_toggle = tk.Button(
            right_box, text=mode_btn_text, font=FONT_CAPTION_BOLD,
            bg=mode_btn_bg, fg="#ffffff", relief="flat", cursor="hand2", padx=8, pady=1,
            command=self._toggle_user_mode
        )
        self.btn_mode_toggle.pack(side="right", padx=4)
        Tooltip(self.btn_mode_toggle, "Toggle between plain-English Beginner Mode and full institutional Pro Mode.")

        self.btn_toggle_overview = tk.Button(
            right_box, text="▾ Hide Overview", font=FONT_CAPTION_BOLD,
            bg=COLOR_SURFACE_ELEVATED, fg=COLOR_TEXT_SECONDARY,
            relief="flat", cursor="hand2", padx=8, pady=1,
            command=self._toggle_overview_strip
        )
        self.btn_toggle_overview.pack(side="right", padx=4)
        Tooltip(self.btn_toggle_overview, "Collapse or expand the top summary cards to maximize chart & order workspace.")

    def _toggle_live_trading_mode(self):
        if self.engine.is_paper_trading:
            msg = (
                "⚠️ CAUTION: You are about to enable LIVE TRADING with REAL CAPITAL.\n\n"
                "• All orders will route to the selected broker account.\n"
                "• Maximum loss per trade is actively capped by safety stops.\n\n"
                "To confirm and enable live routing, type 'ENABLE LIVE' below:"
            )
            val = simpledialog.askstring("Enable Live Trading", msg, parent=self)
            if val and val.strip() == "ENABLE LIVE":
                _, res_msg = self.engine.enable_live_trading(val)
                messagebox.showinfo("Live Trading Active", res_msg)
                self.toast_mgr.show("Live Trading Enabled", "Real money order routing is now active.", "DANGER")
            else:
                messagebox.showwarning("Cancelled", "Typed confirmation mismatch. Live trading was NOT enabled.")
        else:
            self.engine.disable_live_trading()
            messagebox.showinfo("Paper Mode", "Switched back to safe Paper / Simulation sandbox.")
            self.toast_mgr.show("Paper Mode Active", "Switched back to safe practice sandbox.", "SUCCESS")
        self._process_ui_update()

    # -------------------------------------------------------------------------
    # HEADER COMMAND BAR
    # -------------------------------------------------------------------------
    def _build_header(self):
        self.header_frame = tk.Frame(
            self, bg=COLOR_SURFACE_CARD, height=48, highlightbackground=COLOR_BORDER, highlightthickness=1
        )
        self.header_frame.pack(fill="x", side="top", padx=10, pady=(3, 2))
        self.header_frame.pack_propagate(False)

        title_box = tk.Frame(self.header_frame, bg=COLOR_SURFACE_CARD)
        title_box.pack(side="left", padx=6, pady=4)

        tk.Label(
            title_box, text="◈ ALGO-TRADER",
            font=FONT_HEADING, fg=COLOR_ACCENT_BLUE, bg=COLOR_SURFACE_CARD
        ).pack(side="left")

        # Active Market Pill
        self.lbl_active_market_pill = tk.Label(
            title_box, text=f"{self.var_market.get()}",
            font=FONT_CAPTION_BOLD, fg=COLOR_ACCENT_CYAN, bg=COLOR_SURFACE_ELEVATED, padx=6, pady=2
        )
        self.lbl_active_market_pill.pack(side="left", padx=(6, 2))

        # Beginner Preset Dropdown
        self.preset_box = tk.Frame(self.header_frame, bg=COLOR_SURFACE_CARD)
        if self.is_beginner_mode:
            self.preset_box.pack(side="left", padx=4)

        tk.Label(self.preset_box, text="Style:", font=FONT_CAPTION_BOLD, fg=COLOR_ACCENT_CYAN, bg=COLOR_SURFACE_CARD).pack(side="left")
        preset_names = {
            "🛡️ Cautious": "cautious",
            "⚖️ Balanced": "balanced",
            "⚡ Active": "active"
        }
        self.preset_map_inv = {v: k for k, v in preset_names.items()}
        self.cb_preset = ttk.Combobox(self.preset_box, values=list(preset_names.keys()), state="readonly", width=13, font=FONT_CAPTION_BOLD)
        self.cb_preset.set(self.preset_map_inv.get(self.var_preset.get(), "🛡️ Cautious"))
        self.cb_preset.pack(side="left", padx=2)
        self.cb_preset.bind("<<ComboboxSelected>>", lambda e: self._on_preset_selected(preset_names[self.cb_preset.get()]))
        Tooltip(self.cb_preset, "Cautious (0.5% risk), Balanced (1.0% risk), or Active (1.5% risk).")

        # Pro Strategy Selector Dropdown
        self.strat_box = tk.Frame(self.header_frame, bg=COLOR_SURFACE_CARD)
        if not self.is_beginner_mode:
            self.strat_box.pack(side="left", padx=4)

        tk.Label(self.strat_box, text="Strategy:", font=FONT_CAPTION_BOLD, fg=COLOR_TEXT_MUTED, bg=COLOR_SURFACE_CARD).pack(side="left")
        self.strat_choices = {s["name"]: s["id"] for s in list_strategies()}
        self.strat_map_inv = {v: k for k, v in self.strat_choices.items()}
        self.var_strategy.set(self.engine.active_strategy_id)
        self.cb_strategy = ttk.Combobox(self.strat_box, values=list(self.strat_choices.keys()), state="readonly", width=18, font=FONT_CAPTION_BOLD)
        self.cb_strategy.set(self.strat_map_inv.get(self.engine.active_strategy_id, "SMA Crossover"))
        self.cb_strategy.pack(side="left", padx=2)
        self.cb_strategy.bind("<<ComboboxSelected>>", lambda e: self._on_strategy_selected(self.strat_choices[self.cb_strategy.get()]))

        # Status Pills
        pill_box = tk.Frame(self.header_frame, bg=COLOR_SURFACE_CARD)
        pill_box.pack(side="left", padx=8)

        self.lbl_bot_status = tk.Label(pill_box, text="■ STOPPED", font=FONT_CAPTION_BOLD, fg="#ffffff", bg="#484f58", padx=8, pady=3)
        self.lbl_bot_status.pack(side="left", padx=2)

        self.lbl_market_status = tk.Label(pill_box, text="CLOCK: OPEN", font=FONT_CAPTION_BOLD, fg=COLOR_TEXT_PRIMARY, bg=COLOR_SURFACE_ELEVATED, padx=8, pady=3)
        self.lbl_market_status.pack(side="left", padx=2)

        self.lbl_mode_status = tk.Label(pill_box, text=f"BROKER: {self.var_mode.get().upper()}", font=FONT_CAPTION_BOLD, fg=COLOR_ACCENT_CYAN, bg=COLOR_SURFACE_ELEVATED, padx=8, pady=3)
        self.lbl_mode_status.pack(side="left", padx=2)

        self.lbl_countdown = tk.Label(pill_box, text="Ready", font=FONT_CAPTION, fg=COLOR_TEXT_MUTED, bg=COLOR_SURFACE_CARD)
        self.lbl_countdown.pack(side="left", padx=4)

        # Action Buttons
        btn_box = tk.Frame(self.header_frame, bg=COLOR_SURFACE_CARD)
        btn_box.pack(side="right", padx=6, pady=4)

        self.btn_start = tk.Button(
            btn_box, text="▶ START BOT", font=FONT_CAPTION_BOLD,
            bg=COLOR_ACCENT_GREEN, fg="#ffffff", activebackground="#2ea043",
            relief="flat", cursor="hand2", padx=7, pady=3, command=self._toggle_bot_loop
        )
        self.btn_start.pack(side="left", padx=2)
        Tooltip(self.btn_start, "Start or pause automated market scanning & signal execution.")

        self.btn_cycle = tk.Button(
            btn_box, text="⚡ SCAN", font=FONT_CAPTION_BOLD,
            bg=COLOR_ACCENT_BLUE, fg="#ffffff", activebackground="#1f6feb",
            relief="flat", cursor="hand2", padx=7, pady=3, command=self.engine.trigger_single_cycle
        )
        self.btn_cycle.pack(side="left", padx=2)
        Tooltip(self.btn_cycle, "Scan the active market immediately (Ctrl+S).")

        self.btn_test_buy = tk.Button(
            btn_box, text=f"🛒 BUY ({self.engine.selected_symbol})", font=FONT_CAPTION_BOLD,
            bg="#1f6feb", fg="#ffffff", activebackground="#388bfd",
            relief="flat", cursor="hand2", padx=7, pady=3, command=self._on_force_test_buy
        )
        self.btn_test_buy.pack(side="left", padx=2)
        Tooltip(self.btn_test_buy, "Place a safe simulated practice buy with automatic stop-loss.")

        self.btn_emergency = tk.Button(
            btn_box, text="🚨 KILL", font=FONT_CAPTION_BOLD,
            bg="#482329", fg=COLOR_ACCENT_RED, activebackground=COLOR_ACCENT_RED, activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=7, pady=3, command=self._confirm_emergency_liquidate
        )
        self.btn_emergency.pack(side="left", padx=2)
        Tooltip(self.btn_emergency, "Emergency: close all open positions and halt trading (Ctrl+Shift+K).")

    # -------------------------------------------------------------------------
    # DECISION PIPELINE & KPI CARDS
    # -------------------------------------------------------------------------
    def _ensure_overview_frame(self):
        if not hasattr(self, "overview_frame") or self.overview_frame is None:
            self.overview_frame = tk.Frame(self, bg=COLOR_BG_MAIN)
            self.overview_frame.pack(fill="x", side="top")

    def _toggle_overview_strip(self):
        show = not self.var_show_overview.get()
        self.var_show_overview.set(show)
        if show:
            self.overview_frame.pack(fill="x", side="top", after=self.header_frame)
            self.btn_toggle_overview.config(text="▾ Hide Overview")
        else:
            self.overview_frame.pack_forget()
            self.btn_toggle_overview.config(text="▴ Show Overview")

    def _build_pipeline_bar(self):
        self._ensure_overview_frame()
        self.pipe_container = tk.Frame(self.overview_frame, bg=COLOR_BG_MAIN)
        self.pipe_container.pack(fill="x", side="top", padx=10, pady=(0, 2))
        self._rebuild_pipeline_bar()

    def _rebuild_pipeline_bar(self):
        for child in self.pipe_container.winfo_children():
            child.destroy()
        self.lbl_beginner_pipeline_status = None
        self.pipeline_labels = []

        if self.is_beginner_mode:
            frame = tk.Frame(self.pipe_container, bg=COLOR_SURFACE_CARD, highlightbackground=COLOR_BORDER, highlightthickness=1)
            frame.pack(fill="x")

            self.lbl_beginner_pipeline_status = tk.Label(
                frame,
                text=f"👀 Watching {len(self.engine.symbols)} assets in {self.engine.market_preset}",
                font=FONT_CAPTION_BOLD, fg=COLOR_TEXT_PRIMARY, bg=COLOR_SURFACE_CARD
            )
            self.lbl_beginner_pipeline_status.pack(side="left", padx=12, pady=4)

            tk.Button(
                frame,
                text="[+ Show 5-Step Pipeline]" if not self.var_show_pipeline_details.get() else "[- Hide Pipeline]",
                font=FONT_CAPTION_BOLD, bg=COLOR_SURFACE_CARD, fg=COLOR_ACCENT_BLUE,
                relief="flat", cursor="hand2", command=self._toggle_pipeline_details
            ).pack(side="right", padx=10, pady=2)

            if self.var_show_pipeline_details.get():
                self._render_detailed_pipeline_stages(self.pipe_container)
        else:
            self._render_detailed_pipeline_stages(self.pipe_container)

    def _toggle_pipeline_details(self):
        self.var_show_pipeline_details.set(not self.var_show_pipeline_details.get())
        self._rebuild_pipeline_bar()

    def _render_detailed_pipeline_stages(self, parent):
        pipe_card = tk.Frame(parent, bg=COLOR_SURFACE_CARD, highlightbackground=COLOR_BORDER, highlightthickness=1)
        pipe_card.pack(fill="x", side="top", pady=(2, 0))
        steps = [
            ("1. Market Clock", "Ready"),
            ("2. Risk & Capital", "Ready"),
            ("3. Batch Ingestion", "Ready"),
            ("4. Multi-Scan", "Ready"),
            ("5. Order Routing", "Ready")
        ]
        self.pipeline_labels = []
        for name, val in steps:
            stage = tk.Frame(pipe_card, bg=COLOR_SURFACE_ELEVATED, highlightbackground=COLOR_BORDER, highlightthickness=1)
            stage.pack(side="left", fill="both", expand=True, padx=2, pady=2)
            lbl_n = tk.Label(stage, text=name, font=FONT_CAPTION_BOLD, fg=COLOR_TEXT_MUTED, bg=COLOR_SURFACE_ELEVATED)
            lbl_n.pack(anchor="w", padx=6, pady=(2, 0))
            lbl_v = tk.Label(stage, text=val, font=FONT_CAPTION, fg=COLOR_TEXT_PRIMARY, bg=COLOR_SURFACE_ELEVATED)
            lbl_v.pack(anchor="w", padx=6, pady=(0, 2))
            self.pipeline_labels.append((stage, lbl_n, lbl_v))

    def _build_kpi_cards(self):
        self._ensure_overview_frame()
        self.kpi_container = tk.Frame(self.overview_frame, bg=COLOR_BG_MAIN)
        self.kpi_container.pack(fill="x", side="top", padx=10, pady=(0, 2))
        self._rebuild_kpi_cards()

    def _rebuild_kpi_cards(self):
        for child in self.kpi_container.winfo_children():
            child.destroy()
        self.card_equity = self.card_today_pnl = self.card_open_pos = self.card_safety = None
        self.card_total_pnl = self.card_win_rate = self.card_open_risk = None
        curr = self.engine.currency

        if self.is_beginner_mode:
            self.card_equity = self._create_card(self.kpi_container, "Account Value", f"{curr}100,000.00", f"Cash: {curr}100,000.00", COLOR_ACCENT_BLUE, "Total estimated value of your practice account.")
            self.card_today_pnl = self._create_card(self.kpi_container, "Today's Profit / Loss", f"{curr}+0.00", "+0.00% since 00:00 UTC", COLOR_ACCENT_GREEN, "Profit or loss today since midnight UTC.")
            self.card_open_pos = self._create_card(self.kpi_container, "Investments Owned", "0 Holdings", "Protected with automatic safety stops", COLOR_ACCENT_CYAN, "Active holdings with automated stop-loss protection.")
            self.card_safety = self._create_card(self.kpi_container, "Safety Status", "● Safe & Active", "All circuit breakers normal", COLOR_ACCENT_GREEN, "Drawdown guardrails & circuit breaker status.")
            self._attach_reset_peak_button(self.card_safety["card"])
        else:
            self.card_equity = self._create_card(self.kpi_container, "PORTFOLIO EQUITY", f"{curr}100,000.00", f"Peak: {curr}100,000.00", COLOR_ACCENT_BLUE, "Total equity and high watermark.")
            self.card_today_pnl = self._create_card(self.kpi_container, "TODAY'S P&L", f"{curr}+0.00", "+0.00% (Since 00:00 UTC)", COLOR_ACCENT_GREEN, "Net P&L since 00:00 UTC.")
            self.card_total_pnl = self._create_card(self.kpi_container, "TOTAL P&L", f"{curr}+0.00", "+0.00% Net Return", COLOR_ACCENT_GREEN, "Total net return across session.")
            self.card_win_rate = self._create_card(self.kpi_container, "WIN RATE & TRADES", "0.0%", "0 Closed Trades", COLOR_ACCENT_CYAN, "Closed trade win percentage.")
            self.card_open_risk = self._create_card(self.kpi_container, "OPEN RISK & DRAWDOWN", f"{curr}0.00", "DD: 0.00% (Limit: 5.0%)", COLOR_ACCENT_GREEN, "Capital at risk across stops vs max drawdown.")
            self._attach_reset_peak_button(self.card_open_risk["card"])

    def _attach_reset_peak_button(self, parent_card):
        btn = tk.Button(
            parent_card, text="↺ Reset Peak", font=FONT_CAPTION_BOLD,
            bg=COLOR_SURFACE_ELEVATED, fg=COLOR_ACCENT_CYAN, activebackground="#30363d",
            relief="flat", cursor="hand2", padx=5, pady=1, command=self._confirm_reset_peak
        )
        btn.place(relx=0.96, rely=0.14, anchor="ne")
        Tooltip(btn, "Reset peak equity watermark and clear drawdown circuit breaker.")

    def _create_card(self, parent, title, main_val, sub_val, accent_color, tooltip_text: str = ""):
        card = tk.Frame(parent, bg=COLOR_SURFACE_CARD, highlightbackground=COLOR_BORDER, highlightthickness=1)
        card.pack(side="left", fill="both", expand=True, padx=3, pady=2)

        header_box = tk.Frame(card, bg=COLOR_SURFACE_CARD)
        header_box.pack(fill="x", padx=8, pady=(3, 0))
        lbl_title = tk.Label(header_box, text=title, font=FONT_CAPTION_BOLD, fg=COLOR_TEXT_MUTED, bg=COLOR_SURFACE_CARD)
        lbl_title.pack(side="left")
        if tooltip_text:
            add_info_icon(header_box, tooltip_text, side="right")

        lbl_val = tk.Label(card, text=main_val, font=FONT_NUMBER_CARD, fg=accent_color, bg=COLOR_SURFACE_CARD)
        lbl_val.pack(anchor="w", padx=8, pady=0)
        lbl_sub = tk.Label(card, text=sub_val, font=FONT_CAPTION, fg=COLOR_TEXT_SECONDARY, bg=COLOR_SURFACE_CARD)
        lbl_sub.pack(anchor="w", padx=8, pady=(0, 3))
        return {"card": card, "title": lbl_title, "val": lbl_val, "sub": lbl_sub, "color": accent_color}

    # -------------------------------------------------------------------------
    # NOTEBOOK TABS (SEPARATE TABS FOR LIVE TERMINAL, STOCKS, CRYPTO, NSE, FOREX, ETC.)
    # -------------------------------------------------------------------------
    def _build_notebook(self):
        # Optional Beginner Getting Started Checklist strip above notebook
        checklist_state = self.ui_settings.get("checklist", {})
        self.checklist_holder = tk.Frame(self, bg=COLOR_BG_MAIN)
        self.checklist_holder.pack(fill="x", padx=10)
        self.checklist_card = GettingStartedChecklistCard(self.checklist_holder, checklist_state, self._on_checklist_updated)
        if self.is_beginner_mode and not all(checklist_state.values()):
            self.checklist_card.pack(fill="x", pady=(0, 4))

        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=10, pady=(0, 6))

        # 1. Live Exchange Terminal
        self.tab_platform = tk.Frame(self.notebook, bg=COLOR_BG_MAIN)
        self.notebook.add(self.tab_platform, text=" 📈 LIVE TERMINAL ")
        self.live_platform_view = LivePlatformView(self.tab_platform, self, self.engine)
        self.live_platform_view.pack(fill="both", expand=True)

        # 2. Dedicated Market Tabs (US Stocks, Crypto 24/7, India NSE, Forex & Gold)
        market_tab_defs = [
            ("US_STOCKS", " 🏛 US STOCKS "),
            ("CRYPTO_247", " 🪙 CRYPTO 24/7 "),
            ("INDIA_NSE", " 🏦 INDIA NSE "),
            ("COMMODITIES_FOREX", " 🌐 FOREX & GOLD "),
        ]
        self._tab_to_market_key = {}
        for m_key, m_label in market_tab_defs:
            m_tab = MarketTab(self.notebook, self, self.engine, m_key)
            self.notebook.add(m_tab, text=m_label)
            self.market_tabs[m_key] = m_tab
            self._tab_to_market_key[str(m_tab)] = m_key

        # 3. Backtest Lab
        self.tab_backtest = tk.Frame(self.notebook, bg=COLOR_BG_MAIN)
        self.notebook.add(self.tab_backtest, text=" 🧪 BACKTEST LAB ")
        self._build_backtest_tab()

        # 4. AI & On-Chain Scanner
        self.tab_ai_crypto = tk.Frame(self.notebook, bg=COLOR_BG_MAIN)
        self.notebook.add(self.tab_ai_crypto, text=" 🤖 AI & ON-CHAIN ")
        self._build_ai_crypto_tab()

        # 5. Positions & Reasoning Logs
        self.tab_positions = tk.Frame(self.notebook, bg=COLOR_BG_MAIN)
        self.notebook.add(self.tab_positions, text=" 📋 POSITIONS & LOGS ")
        self._build_positions_logs_tab()

        # 6. Settings & Broker
        self.tab_config = tk.Frame(self.notebook, bg=COLOR_BG_MAIN)
        self.notebook.add(self.tab_config, text=" ⚙ SETTINGS & BROKER ")
        self._build_config_tab()

        self.notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)

    def _on_tab_changed(self, event=None):
        if self._suppress_tab_switch:
            return
        sel_id = self.notebook.select()
        m_key = self._tab_to_market_key.get(sel_id)
        if m_key and m_key != self.engine.market_preset:
            has_cache = m_key in self.engine.market_snapshots
            self.switch_active_market(m_key, trigger_scan=not has_cache)

    def switch_active_market(self, market_key: str, trigger_scan: bool = True):
        if market_key not in MARKET_PRESETS:
            return
        self.var_market.set(market_key)
        self.lbl_active_market_pill.config(text=f"{market_key}")
        self.engine.set_market(market_key, trigger_scan=trigger_scan)
        self.var_mode.set(self.engine.mode)
        self.lbl_mode_status.config(text=f"BROKER: {self.engine.mode.upper()}")
        self.btn_test_buy.config(text=f"🛒 BUY ({self.engine.selected_symbol})")
        if hasattr(self, "checklist_card"):
            self.checklist_card.mark_completed("pick_market")
        self._process_ui_update()

    def open_asset_in_live_terminal(self, symbol: str):
        self._suppress_tab_switch = True
        self.notebook.select(self.tab_platform)
        self._suppress_tab_switch = False
        self.live_platform_view._on_select_symbol(symbol)

    def _on_checklist_updated(self):
        self.ui_settings["checklist"] = self.checklist_card.state
        save_ui_settings(self.ui_settings)
        if all(self.checklist_card.state.values()):
            self.checklist_card.pack_forget()

    # -------------------------------------------------------------------------
    # BACKTEST LAB TAB
    # -------------------------------------------------------------------------
    def _build_backtest_tab(self):
        container = tk.Frame(self.tab_backtest, bg=COLOR_BG_MAIN)
        container.pack(fill="both", expand=True, padx=6, pady=6)

        ctrl_card = tk.Frame(container, bg=COLOR_SURFACE_CARD, width=310, highlightbackground=COLOR_BORDER, highlightthickness=1)
        ctrl_card.pack(side="left", fill="y", padx=(0, 6), pady=2)
        ctrl_card.pack_propagate(False)

        tk.Label(ctrl_card, text="HISTORICAL BACKTEST LAB", font=FONT_HEADING, fg=COLOR_TEXT_PRIMARY, bg=COLOR_SURFACE_CARD).pack(anchor="w", padx=14, pady=(14, 2))
        tk.Label(ctrl_card, text="Test any strategy on past market prices vs Buy & Hold.", font=FONT_CAPTION, fg=COLOR_TEXT_MUTED, bg=COLOR_SURFACE_CARD).pack(anchor="w", padx=14, pady=(0, 10))

        self.bt_symbol = tk.StringVar(value=self.engine.selected_symbol)
        self.bt_period = tk.StringVar(value="2y")
        self.bt_cash = tk.DoubleVar(value=10000.0)

        self.bt_strat_dict = {s["name"]: s["id"] for s in list_strategies()}
        self.bt_strat_inv = {v: k for k, v in self.bt_strat_dict.items()}
        self.bt_strategy_name = tk.StringVar(value=self.bt_strat_inv.get(self.engine.active_strategy_id, "SMA Crossover"))

        self._create_input_row(ctrl_card, "Asset Symbol (e.g. AAPL, BTC-USD, RELIANCE.NS):", self.bt_symbol)
        self._create_combobox_row(ctrl_card, "History Period:", self.bt_period, ["6mo", "1y", "2y", "5y"])
        self._create_combobox_row(ctrl_card, "Strategy System:", self.bt_strategy_name, list(self.bt_strat_dict.keys()))
        self._create_input_row(ctrl_card, "Starting Cash:", self.bt_cash)

        self.btn_run_bt = tk.Button(
            ctrl_card, text="🚀 RUN BACKTEST", font=FONT_BODY_BOLD,
            bg=COLOR_ACCENT_BLUE, fg="#ffffff", activebackground="#1f6feb",
            relief="flat", cursor="hand2", pady=8, command=self._start_backtest_thread
        )
        self.btn_run_bt.pack(fill="x", padx=14, pady=(14, 10))

        tk.Label(ctrl_card, text="PERFORMANCE RESULTS", font=FONT_BODY_BOLD, fg=COLOR_TEXT_MUTED, bg=COLOR_SURFACE_CARD).pack(anchor="w", padx=14, pady=(6, 4))
        self.lbl_bt_final = tk.Label(ctrl_card, text="Final Value: --", font=FONT_BODY, fg=COLOR_TEXT_PRIMARY, bg=COLOR_SURFACE_CARD)
        self.lbl_bt_final.pack(anchor="w", padx=14, pady=2)
        self.lbl_bt_pnl = tk.Label(ctrl_card, text="Net P&L: --", font=FONT_BODY_BOLD, fg=COLOR_TEXT_PRIMARY, bg=COLOR_SURFACE_CARD)
        self.lbl_bt_pnl.pack(anchor="w", padx=14, pady=2)
        self.lbl_bt_dd = tk.Label(ctrl_card, text="Max Drawdown: --", font=FONT_BODY, fg=COLOR_TEXT_MUTED, bg=COLOR_SURFACE_CARD)
        self.lbl_bt_dd.pack(anchor="w", padx=14, pady=2)
        self.lbl_bt_trades = tk.Label(ctrl_card, text="Total Trades: --", font=FONT_BODY, fg=COLOR_TEXT_MUTED, bg=COLOR_SURFACE_CARD)
        self.lbl_bt_trades.pack(anchor="w", padx=14, pady=2)
        self.lbl_bt_win = tk.Label(ctrl_card, text="Win Rate: --", font=FONT_BODY, fg=COLOR_TEXT_MUTED, bg=COLOR_SURFACE_CARD)
        self.lbl_bt_win.pack(anchor="w", padx=14, pady=2)

        self.lbl_bt_plain_summary = tk.Label(
            ctrl_card,
            text="Run a backtest to see a plain-English comparison vs simply buying and holding.",
            font=FONT_CAPTION, fg=COLOR_TEXT_SECONDARY, bg=COLOR_SURFACE_ELEVATED,
            wraplength=270, justify="left", padx=10, pady=8
        )
        self.lbl_bt_plain_summary.pack(fill="x", padx=14, pady=(10, 10))

        bt_chart_frame = tk.Frame(container, bg=COLOR_SURFACE_CARD, highlightbackground=COLOR_BORDER, highlightthickness=1)
        bt_chart_frame.pack(side="left", fill="both", expand=True, pady=2)

        self.bt_fig = Figure(figsize=(7, 5), dpi=100, facecolor=COLOR_SURFACE_CARD)
        self.bt_fig.subplots_adjust(top=0.92, bottom=0.12, left=0.08, right=0.96)
        self.bt_ax = self.bt_fig.add_subplot(1, 1, 1, facecolor=COLOR_SURFACE_CARD)
        self.bt_ax.text(0.5, 0.5, "Click 'RUN BACKTEST' on the left to simulate historical performance", color=COLOR_TEXT_MUTED, ha="center", va="center", transform=self.bt_ax.transAxes)
        for sp in self.bt_ax.spines.values():
            sp.set_color(COLOR_BORDER)
        self.bt_ax.tick_params(colors=COLOR_TEXT_MUTED, labelsize=8)

        self.bt_canvas = FigureCanvasTkAgg(self.bt_fig, master=bt_chart_frame)
        self.bt_canvas.get_tk_widget().pack(fill="both", expand=True, padx=8, pady=8)

    def _switch_to_backtest_tab(self):
        self.notebook.select(self.tab_backtest)

    def _start_backtest_thread(self):
        self.btn_run_bt.config(state="disabled", text="Simulating...")
        threading.Thread(target=self._run_backtest_worker, daemon=True).start()

    def _run_backtest_worker(self):
        try:
            ticker = self.bt_symbol.get().strip().upper()
            period = self.bt_period.get()
            cash = float(self.bt_cash.get())
            s_name = self.bt_strategy_name.get()
            s_id = self.bt_strat_dict.get(s_name, "sma_crossover")
            s_params = dict(self.engine.strategy_settings.get("strategy_params", {}).get(s_id, {}))

            res = run_backtest_simulation(
                ticker=ticker, period=period, strategy_id=s_id,
                strategy_params=s_params, initial_cash=cash
            )
            res["period"] = period
            self.after(0, lambda: self._display_backtest_results(res))
        except Exception as e:
            self.after(0, lambda err=e: messagebox.showerror("Backtest Error", f"Simulation failed: {err}"))
        finally:
            self.after(0, lambda: self.btn_run_bt.config(state="normal", text="🚀 RUN BACKTEST"))

    def _display_backtest_results(self, res):
        color = COLOR_ACCENT_GREEN if res["net_pnl"] >= 0 else COLOR_ACCENT_RED
        curr = "₹" if str(res["ticker"]).endswith(".NS") else "$"
        self.lbl_bt_final.config(text=f"Final Value: {curr}{res['final_value']:,.2f}")
        self.lbl_bt_pnl.config(
            text=f"Strategy: {curr}{res['net_pnl']:+,.2f} ({res['pct_return']:+.2f}%) | B&H: {res['buy_hold_pct']:+.2f}%",
            fg=color
        )
        self.lbl_bt_dd.config(text=f"Max Drawdown: {res['max_drawdown']:.2f}%")
        self.lbl_bt_trades.config(text=f"Total Trades: {res['total_trades']}")
        self.lbl_bt_win.config(text=f"Win Rate: {res['win_rate']:.1f}%")

        self.lbl_bt_plain_summary.config(
            text=(
                f"Plain-English Summary:\n"
                f"Using '{res['strategy_name']}' on {res['ticker']} over {res.get('period', 'backtest')}, "
                f"{curr}{res['initial_cash']:,.0f} grew to {curr}{res['final_value']:,.0f} ({res['pct_return']:+.1f}%).\n"
                f"Buy & Hold over the same period returned {res['buy_hold_pct']:+.1f}%.\n\n"
                f"ℹ️ Past simulations do not guarantee future returns."
            )
        )

        if hasattr(self, "checklist_card"):
            self.checklist_card.mark_completed("run_backtest")

        self.bt_ax.clear()
        self.bt_ax.set_facecolor(COLOR_SURFACE_CARD)
        self.bt_ax.set_title(
            f"Equity Curve: {res['ticker']} — {res['strategy_name']}",
            color=COLOR_TEXT_PRIMARY, fontsize=10, pad=10
        )

        dates = res["dates"]
        equity = res["equity_curve"]
        if dates and equity:
            self.bt_ax.plot(dates, equity, color=COLOR_ACCENT_CYAN, linewidth=1.8, label=f"Strategy ({res['pct_return']:+.1f}%)")
            df_slice = res["df"]
            if len(df_slice) >= len(dates):
                bh_sub = df_slice["Close"].iloc[-len(dates):]
                bh_base = bh_sub.iloc[0]
                if bh_base > 0:
                    bh_curve = (bh_sub / bh_base) * res["initial_cash"]
                    self.bt_ax.plot(dates, bh_curve, color=COLOR_TEXT_MUTED, linestyle="--", linewidth=1.2, alpha=0.7, label=f"Buy & Hold ({res['buy_hold_pct']:+.1f}%)")

            self.bt_ax.axhline(res["initial_cash"], color=COLOR_TEXT_MUTED, linestyle=":", alpha=0.4, label="Initial Cash")
            self.bt_ax.fill_between(dates, res["initial_cash"], equity, where=[v >= res["initial_cash"] for v in equity], color=COLOR_ACCENT_GREEN, alpha=0.12)
            self.bt_ax.fill_between(dates, res["initial_cash"], equity, where=[v < res["initial_cash"] for v in equity], color=COLOR_ACCENT_RED, alpha=0.12)
            self.bt_ax.grid(True, color="#21262d", linestyle=":", alpha=0.6)
            self.bt_ax.tick_params(colors=COLOR_TEXT_MUTED, labelsize=8)
            for spine in self.bt_ax.spines.values():
                spine.set_color(COLOR_BORDER)
            self.bt_ax.legend(facecolor=COLOR_SURFACE_ELEVATED, edgecolor=COLOR_BORDER, labelcolor=COLOR_TEXT_PRIMARY, fontsize=8)

        self.bt_canvas.draw()
        self.toast_mgr.show("Backtest Finished", f"{res['ticker']}: {res['pct_return']:+.1f}% vs B&H {res['buy_hold_pct']:+.1f}%", "SUCCESS")

    # -------------------------------------------------------------------------
    # AI & ON-CHAIN SAFETY TAB
    # -------------------------------------------------------------------------
    def _build_ai_crypto_tab(self):
        container = tk.Frame(self.tab_ai_crypto, bg=COLOR_BG_MAIN)
        container.pack(fill="both", expand=True, padx=6, pady=6)

        left_col = tk.Frame(container, bg=COLOR_SURFACE_CARD, highlightbackground=COLOR_BORDER, highlightthickness=1)
        left_col.pack(side="left", fill="both", expand=True, padx=(0, 4))

        hdr_l = tk.Frame(left_col, bg=COLOR_SURFACE_CARD)
        hdr_l.pack(fill="x", padx=12, pady=(10, 2))
        tk.Label(hdr_l, text="COINGECKO ON-CHAIN SAFETY & AI VERDICT", font=FONT_HEADING, fg=COLOR_ACCENT_CYAN, bg=COLOR_SURFACE_CARD).pack(side="left")
        add_info_icon(hdr_l, "Checks real DEX liquidity pools on-chain to flag illiquid or honeypot tokens, and runs technical/LLM analysis.")

        tk.Label(
            left_col,
            text="Verifies DEX pool reserves, 24h trading volume, and buy activity before risking capital.",
            font=FONT_CAPTION, fg=COLOR_TEXT_MUTED, bg=COLOR_SURFACE_CARD
        ).pack(anchor="w", padx=12, pady=(0, 6))

        ctrl_row = tk.Frame(left_col, bg=COLOR_SURFACE_CARD)
        ctrl_row.pack(fill="x", padx=12, pady=4)

        tk.Label(ctrl_row, text="Crypto:", font=FONT_CAPTION_BOLD, fg=COLOR_TEXT_MUTED, bg=COLOR_SURFACE_CARD).pack(side="left")
        ttk.Combobox(
            ctrl_row, textvariable=self.var_ai_crypto_sym,
            values=["BTC", "ETH", "SOL", "BNB", "DOGE", "XRP", "AVAX", "LINK", "PEPE", "SHIB"],
            width=10, font=FONT_CAPTION_BOLD
        ).pack(side="left", padx=4)

        self.btn_scan_pools = tk.Button(
            ctrl_row, text="🔍 SCAN DEX POOLS", font=FONT_CAPTION_BOLD,
            bg=COLOR_ACCENT_BLUE, fg="#ffffff", relief="flat", cursor="hand2", padx=8, pady=3,
            command=self._on_scan_pools
        )
        self.btn_scan_pools.pack(side="left", padx=4)

        self.btn_ai_eval = tk.Button(
            ctrl_row, text="🤖 RUN AI VERDICT", font=FONT_CAPTION_BOLD,
            bg=COLOR_ACCENT_PURPLE, fg="#ffffff", relief="flat", cursor="hand2", padx=8, pady=3,
            command=self._on_run_ai_analysis
        )
        self.btn_ai_eval.pack(side="left", padx=2)

        self.lbl_pool_safety_summary = tk.Label(
            left_col, text="Safety Status: Select a coin and click 'Scan DEX Pools'",
            font=FONT_BODY_BOLD, fg=COLOR_TEXT_PRIMARY, bg=COLOR_SURFACE_CARD
        )
        self.lbl_pool_safety_summary.pack(anchor="w", padx=12, pady=4)

        p_cols = ("net", "name", "reserves", "vol", "buys", "status")
        self.tree_pools = ttk.Treeview(left_col, columns=p_cols, show="headings", height=6)
        self.tree_pools.heading("net", text="Network")
        self.tree_pools.heading("name", text="Pool Pair")
        self.tree_pools.heading("reserves", text="Reserves ($)")
        self.tree_pools.heading("vol", text="24h Vol ($)")
        self.tree_pools.heading("buys", text="Buys/24h")
        self.tree_pools.heading("status", text="Safety Check")

        self.tree_pools.column("net", width=75, anchor="center")
        self.tree_pools.column("name", width=130, anchor="w")
        self.tree_pools.column("reserves", width=95, anchor="e")
        self.tree_pools.column("vol", width=95, anchor="e")
        self.tree_pools.column("buys", width=65, anchor="center")
        self.tree_pools.column("status", width=110, anchor="center")
        self.tree_pools.tag_configure("PASS", foreground=COLOR_ACCENT_GREEN, font=FONT_CAPTION_BOLD)
        self.tree_pools.tag_configure("WARN", foreground=COLOR_ACCENT_AMBER)
        self.tree_pools.pack(fill="x", padx=12, pady=4)

        tk.Label(left_col, text="AI REASONING & EXPLANATION", font=FONT_CAPTION_BOLD, fg=COLOR_ACCENT_PURPLE, bg=COLOR_SURFACE_CARD).pack(anchor="w", padx=12, pady=(8, 2))
        self.txt_ai_summary = tk.Text(left_col, bg="#0d1117", fg=COLOR_TEXT_PRIMARY, font=FONT_BODY, wrap="word", height=7, relief="flat")
        self.txt_ai_summary.insert("1.0", "Click '🤖 RUN AI VERDICT' to evaluate trend, momentum, and on-chain safety.")
        self.txt_ai_summary.config(state="disabled")
        self.txt_ai_summary.pack(fill="both", expand=True, padx=12, pady=(0, 10))

        # Right Column: AI Crypto Portfolio & Backtester
        right_col = tk.Frame(container, bg=COLOR_SURFACE_CARD, highlightbackground=COLOR_BORDER, highlightthickness=1)
        right_col.pack(side="left", fill="both", expand=True, padx=(4, 0))

        tk.Label(right_col, text="AI CRYPTO PORTFOLIO & EXECUTION", font=FONT_HEADING, fg=COLOR_ACCENT_GREEN, bg=COLOR_SURFACE_CARD).pack(anchor="w", padx=12, pady=(10, 4))

        act_box = tk.Frame(right_col, bg=COLOR_SURFACE_CARD)
        act_box.pack(fill="x", padx=12, pady=4)

        tk.Button(
            act_box, text="🛒 AI EXECUTE BUY", font=FONT_CAPTION_BOLD,
            bg=COLOR_ACCENT_GREEN, fg="#ffffff", relief="flat", cursor="hand2", padx=10, pady=3,
            command=self._on_ai_crypto_buy
        ).pack(side="left", padx=2)

        tk.Button(
            act_box, text="🔍 CHECK TP/SL TRIGGERS", font=FONT_CAPTION_BOLD,
            bg=COLOR_ACCENT_AMBER, fg="#ffffff", relief="flat", cursor="hand2", padx=10, pady=3,
            command=self._on_ai_crypto_sell_check
        ).pack(side="left", padx=4)

        self.lbl_ai_price_status = tk.Label(act_box, text="Live Price: --", font=FONT_CAPTION_BOLD, fg=COLOR_TEXT_PRIMARY, bg=COLOR_SURFACE_CARD)
        self.lbl_ai_price_status.pack(side="left", padx=6)

        d_cols = ("sym", "qty", "cost", "curr", "pnl")
        self.tree_dal_pos = ttk.Treeview(right_col, columns=d_cols, show="headings", height=4)
        self.tree_dal_pos.heading("sym", text="Coin")
        self.tree_dal_pos.heading("qty", text="Quantity")
        self.tree_dal_pos.heading("cost", text="Cost Basis")
        self.tree_dal_pos.heading("curr", text="Live Price")
        self.tree_dal_pos.heading("pnl", text="Unrealized P&L")
        for col, w, anc in [("sym", 65, "center"), ("qty", 90, "center"), ("cost", 90, "e"), ("curr", 90, "e"), ("pnl", 120, "center")]:
            self.tree_dal_pos.column(col, width=w, anchor=anc)
        self.tree_dal_pos.pack(fill="x", padx=12, pady=4)

        tk.Label(right_col, text="AI CRYPTO HISTORICAL BACKTESTER", font=FONT_CAPTION_BOLD, fg=COLOR_TEXT_MUTED, bg=COLOR_SURFACE_CARD).pack(anchor="w", padx=12, pady=(8, 2))
        bt_ctrls = tk.Frame(right_col, bg=COLOR_SURFACE_CARD)
        bt_ctrls.pack(fill="x", padx=12, pady=2)

        tk.Label(bt_ctrls, text="Days:", font=FONT_CAPTION, fg=COLOR_TEXT_MUTED, bg=COLOR_SURFACE_CARD).pack(side="left")
        ttk.Combobox(bt_ctrls, textvariable=self.var_ai_bt_days, values=[7, 14, 30, 60, 90], width=5, state="readonly", font=FONT_CAPTION).pack(side="left", padx=2)

        self.btn_run_ai_bt = tk.Button(
            bt_ctrls, text="🚀 RUN AI BACKTEST", font=FONT_CAPTION_BOLD,
            bg=COLOR_ACCENT_PURPLE, fg="#ffffff", relief="flat", cursor="hand2", padx=8, pady=2,
            command=self._on_run_ai_crypto_backtest
        )
        self.btn_run_ai_bt.pack(side="left", padx=8)

        self.lbl_ai_bt_res = tk.Label(bt_ctrls, text="Win Rate: -- | Trades: -- | PnL: --", font=FONT_CAPTION_BOLD, fg=COLOR_TEXT_PRIMARY, bg=COLOR_SURFACE_CARD)
        self.lbl_ai_bt_res.pack(side="left", padx=4)

        bt_cols = ("dt", "price", "sig", "str", "why")
        self.tree_ai_bt_signals = ttk.Treeview(right_col, columns=bt_cols, show="headings", height=6)
        self.tree_ai_bt_signals.heading("dt", text="Time")
        self.tree_ai_bt_signals.heading("price", text="Price")
        self.tree_ai_bt_signals.heading("sig", text="Signal")
        self.tree_ai_bt_signals.heading("str", text="Strength")
        self.tree_ai_bt_signals.heading("why", text="Reasoning")
        for col, w, anc in [("dt", 80, "center"), ("price", 75, "e"), ("sig", 65, "center"), ("str", 65, "center"), ("why", 220, "w")]:
            self.tree_ai_bt_signals.column(col, width=w, anchor=anc)
        self.tree_ai_bt_signals.pack(fill="both", expand=True, padx=12, pady=(4, 10))
        self.after(400, self._refresh_dal_tables_async)

    def _on_scan_pools(self):
        sym = self.var_ai_crypto_sym.get().strip().upper()
        self.lbl_pool_safety_summary.config(text=f"Scanning live CoinGecko DEX liquidity pools for {sym}...", fg=COLOR_TEXT_PRIMARY)

        def _worker():
            try:
                coin_id = CoinGecko.resolve_coin_id(sym)
                stats = self.cg_client.get_coin_market_stats(coin_id) or {}
                price = float(stats.get("current_price") or self.cg_client.get_price_by_coin_id(coin_id) or 0.0)
                safety = self.ai_bot.audit_coin_safety(
                    sym,
                    min_reserves=float(self.var_min_reserves.get()),
                    min_volume=float(self.var_min_vol.get()),
                    min_buys=float(self.var_min_buys.get())
                )
                self.after(0, lambda: self._display_pool_results(sym, safety, price))
            except Exception as e:
                self.after(0, lambda err=e: messagebox.showerror("Pool Scan Error", f"Failed scanning pools: {err}"))

        threading.Thread(target=_worker, daemon=True).start()

    def _display_pool_results(self, sym, safety, price):
        for row in self.tree_pools.get_children():
            self.tree_pools.delete(row)

        safe_pools = safety.get("safe_pools", [])
        inspected_pools = safety.get("inspected_pools", [])
        reasons = safety.get("fail_reasons", [])
        is_safe = safety.get("is_safe", False)

        summary_color = COLOR_ACCENT_GREEN if is_safe else COLOR_ACCENT_AMBER
        status_txt = f"SAFE ({len(safe_pools)} verified pools)" if is_safe else f"BELOW THRESHOLD: {', '.join(reasons)}"
        self.lbl_pool_safety_summary.config(text=f"{sym}: {status_txt}", fg=summary_color)
        if price > 0:
            self.lbl_ai_price_status.config(text=f"{sym} Price: ${price:,.2f}")

        rows_to_show = safe_pools if safe_pools else inspected_pools
        for p in rows_to_show:
            st = p.get("status", "VERIFIED")
            tag = "PASS" if st == "VERIFIED" else "WARN"
            self.tree_pools.insert("", "end", values=(
                str(p.get("network", "dex")).upper(),
                p.get("pool_name", p.get("name", "Pool")),
                f"${p.get('reserves_usd', p.get('reserve_usd', 0)):,.0f}",
                f"${p.get('volume_24h_usd', p.get('volume_24h', 0)):,.0f}",
                p.get("buys_24h", 0),
                st
            ), tags=(tag,))

    def _on_run_ai_analysis(self):
        sym = self.var_ai_crypto_sym.get().strip().upper()
        self.txt_ai_summary.config(state="normal")
        self.txt_ai_summary.delete("1.0", "end")
        self.txt_ai_summary.insert("1.0", f"Fetching CoinGecko candles & running AI analysis for {sym}...")
        self.txt_ai_summary.config(state="disabled")

        def _worker():
            try:
                coin_id = CoinGecko.resolve_coin_id(sym)
                stats = self.cg_client.get_coin_market_stats(coin_id) or {}
                price = float(stats.get("current_price") or self.cg_client.get_price_by_coin_id(coin_id) or 0.0)
                chg = float(stats.get("price_change_percentage_24h") or price_change or 0.0)
                ohlc = self.cg_client.get_historic_ohlc_by_coin_id(coin_id, days=7)
                safety = self.ai_bot.audit_coin_safety(sym)
                safe_pools = safety.get("safe_pools", [])

                raw_rec = self.ai_service.analyze_market(
                    symbol=sym,
                    current_price=price,
                    price_change_24h=chg,
                    safe_pools=safe_pools,
                    prices=ohlc
                )
                parsed = self.ai_service.parse_recommendation(raw_rec)
                self.after(0, lambda: self._display_ai_verdict(sym, price, chg, parsed, safety))
            except Exception as e:
                self.after(0, lambda err=e: messagebox.showerror("AI Analyst Error", f"Analysis failed: {err}"))

        threading.Thread(target=_worker, daemon=True).start()

    def _display_ai_verdict(self, sym, price, price_chg, parsed, safety):
        rec = parsed.get("recommendation", "NEUTRAL")
        engine_used = "OpenAI LLM" if self.ai_service.client else "Quantitative Heuristic Engine (no OpenAI key set)"
        text = (
            f"Asset: {sym} (${price:,.2f} | 24h: {price_chg:+.2f}%)\n"
            f"Engine: {engine_used}\n"
            f"Recommendation: {rec} | Direction: {parsed.get('direction')} | Strength: {parsed.get('strength')}\n\n"
            f"Summary:\n{parsed.get('summary')}\n\n"
            f"On-Chain Liquidity:\n{parsed.get('pools')} "
            f"(Found {safety.get('total_pools_found', 0)} pools, {safety.get('safe_pools_count', 0)} verified)"
        )
        self.txt_ai_summary.config(state="normal")
        self.txt_ai_summary.delete("1.0", "end")
        self.txt_ai_summary.insert("1.0", text)
        self.txt_ai_summary.config(state="disabled")
        self.lbl_ai_price_status.config(text=f"{sym}: ${price:,.2f} ({price_chg:+.2f}%) | AI: {rec}")

    def _on_ai_crypto_buy(self):
        sym = self.var_ai_crypto_sym.get().strip().upper()
        coin_id = CoinGecko.resolve_coin_id(sym)
        price = self.cg_client.get_price_by_coin_id(coin_id)
        if not price or price <= 0:
            messagebox.showwarning("Price Unavailable", f"Unable to fetch live price for {sym}.")
            return
        ohlc = self.cg_client.get_historic_ohlc_by_coin_id(coin_id, days=7) or [[int(datetime.now().timestamp() * 1000), price, price, price, price]]
        coin = Coin(coin_id=coin_id, symbol=sym, prices=ohlc)
        res = self.ai_bot.handle_buy(coin, price)
        self._refresh_dal_tables_async()
        if res:
            messagebox.showinfo("AI Order Executed", f"Successfully bought {sym} @ ${price:,.2f}")
        else:
            messagebox.showinfo("Order Filtered", f"AI recommendation or safety checks held off buying {sym} right now.")

    def _on_ai_crypto_sell_check(self):
        items = self.ai_bot.portfolio_dal.get_all_portfolio_items()
        if not items:
            messagebox.showinfo("Check Complete", "No active crypto holdings in portfolio.json to evaluate.")
            return
        sells_executed = []
        for item in items:
            coin_id = CoinGecko.resolve_coin_id(item.symbol)
            price = self.cg_client.get_price_by_coin_id(coin_id)
            if price:
                coin = Coin(coin_id=coin_id, symbol=item.symbol)
                sells_executed.extend(self.ai_bot.handle_sell(coin, price))
        self._refresh_dal_tables_async()
        if sells_executed:
            msg = "\n".join([f"• Sold {s['symbol']} @ ${s['price']:,.2f} ({s['reason']} | PnL: {s['pnl_pct']:+.2f}%)" for s in sells_executed])
            messagebox.showinfo("Trigger Executed", f"Take Profit / Stop Loss triggered:\n\n{msg}")
        else:
            messagebox.showinfo("Check Complete", f"Checked {len(items)} holdings against TP ({self.var_tp.get()}%) and SL ({self.var_sl.get()}%). All within thresholds.")

    def _on_run_ai_crypto_backtest(self):
        sym = self.var_ai_crypto_sym.get().strip().upper()
        days = int(self.var_ai_bt_days.get())
        self.btn_run_ai_bt.config(state="disabled", text="Simulating...")

        def _worker():
            try:
                res = run_ai_crypto_backtest(
                    symbol_or_id=sym, days=days,
                    take_profit=self.var_tp.get(), stop_loss=self.var_sl.get(),
                    sample_stride=self.var_ai_bt_stride.get()
                )
                self.after(0, lambda: self._display_ai_bt_results(res))
            except Exception as e:
                self.after(0, lambda err=e: messagebox.showerror("Backtest Error", f"AI Backtest failed: {err}"))
            finally:
                self.after(0, lambda: self.btn_run_ai_bt.config(state="normal", text="🚀 RUN AI BACKTEST"))

        threading.Thread(target=_worker, daemon=True).start()

    def _display_ai_bt_results(self, res):
        pnl = res.get("cumulative_pnl_pct", 0.0)
        pnl_color = COLOR_ACCENT_GREEN if pnl >= 0 else COLOR_ACCENT_RED
        self.lbl_ai_bt_res.config(
            text=f"Win Rate: {res['win_rate_pct']:.1f}% | Trades: {res['total_trades']} | PnL: {pnl:+.1f}%",
            fg=pnl_color
        )
        for row in self.tree_ai_bt_signals.get_children():
            self.tree_ai_bt_signals.delete(row)
        for sig in res.get("signals", []):
            dt_str = datetime.fromtimestamp(sig["timestamp"] / 1000.0).strftime("%m/%d %H:%M")
            self.tree_ai_bt_signals.insert("", "end", values=(
                dt_str, f"${sig['price']:,.2f}", sig["signal"], sig["strength"], sig["summary"]
            ))

    def _refresh_dal_tables_async(self):
        def _worker():
            items = self.ai_bot.portfolio_dal.get_all_portfolio_items()
            rows = []
            for item in items:
                coin_id = CoinGecko.resolve_coin_id(item.symbol)
                price = self.cg_client.get_price_by_coin_id(coin_id) or item.cost_basis
                cost_basis = item.cost_basis
                qty_v = item.total_quantity
                unrealized_pnl = (price - cost_basis) * qty_v
                pnl_pct = ((price - cost_basis) / cost_basis * 100.0) if cost_basis > 0 else 0.0
                rows.append((item.symbol, f"{qty_v:.4f}", f"${cost_basis:,.2f}", f"${price:,.2f}", f"${unrealized_pnl:+,.2f} ({pnl_pct:+.2f}%)"))
            try:
                if self.winfo_exists():
                    self.after(0, lambda: self._populate_dal_tree(rows))
            except RuntimeError:
                pass

        threading.Thread(target=_worker, daemon=True).start()

    def _populate_dal_tree(self, rows):
        if not hasattr(self, "tree_dal_pos") or not self.tree_dal_pos.winfo_exists():
            return
        for row in self.tree_dal_pos.get_children():
            self.tree_dal_pos.delete(row)
        if not rows:
            self.tree_dal_pos.insert("", "end", values=("--", "--", "--", "--", "No AI crypto holdings yet"))
            return
        for r in rows:
            self.tree_dal_pos.insert("", "end", values=r)

    # -------------------------------------------------------------------------
    # POSITIONS, ORDERS & REASONING LOGS TAB
    # -------------------------------------------------------------------------
    def _build_positions_logs_tab(self):
        paned = tk.PanedWindow(self.tab_positions, orient="horizontal", bg=COLOR_BG_MAIN, sashwidth=5, sashrelief="flat")
        paned.pack(fill="both", expand=True, padx=6, pady=6)

        # Left: Open Positions + Order Execution Log
        left = tk.Frame(paned, bg=COLOR_BG_MAIN)
        paned.add(left, minsize=520, stretch="always")

        pos_frame = tk.Frame(left, bg=COLOR_SURFACE_CARD, highlightbackground=COLOR_BORDER, highlightthickness=1)
        pos_frame.pack(fill="both", expand=True, pady=(0, 6))

        pos_hdr = tk.Frame(pos_frame, bg=COLOR_SURFACE_CARD)
        pos_hdr.pack(fill="x", padx=10, pady=6)
        tk.Label(pos_hdr, text="OPEN POSITIONS (Active Trailing Stops & Targets)", font=FONT_SUBHEADING, fg=COLOR_ACCENT_CYAN, bg=COLOR_SURFACE_CARD).pack(side="left")

        tk.Button(
            pos_hdr, text="❌ Close Selected Position", font=FONT_CAPTION_BOLD,
            bg="#3b1f24", fg=COLOR_ACCENT_RED, relief="flat", cursor="hand2", padx=8, pady=2,
            command=self._on_close_selected_position
        ).pack(side="right")

        p_cols = ("sym", "qty", "entry", "price", "pnl", "stop", "target")
        self.tree_positions = ttk.Treeview(pos_frame, columns=p_cols, show="headings", height=7)
        for col, lbl, w, anc in [
            ("sym", "Asset", 80, "center"), ("qty", "Qty", 65, "center"),
            ("entry", "Entry", 85, "e"), ("price", "Current", 85, "e"),
            ("pnl", "P&L (%)", 130, "center"), ("stop", "Trailing Stop", 90, "e"),
            ("target", "Target (TP)", 90, "e")
        ]:
            self.tree_positions.heading(col, text=lbl)
            self.tree_positions.column(col, width=w, anchor=anc)

        pos_scroll = ttk.Scrollbar(pos_frame, orient="vertical", command=self.tree_positions.yview)
        self.tree_positions.configure(yscrollcommand=pos_scroll.set)
        pos_scroll.pack(side="right", fill="y", padx=(0, 4), pady=4)
        self.tree_positions.pack(side="left", fill="both", expand=True, padx=8, pady=4)
        self.tree_positions.bind("<Double-1>", lambda e: self._on_close_selected_position())

        # Order History
        ord_frame = tk.Frame(left, bg=COLOR_SURFACE_CARD, highlightbackground=COLOR_BORDER, highlightthickness=1)
        ord_frame.pack(fill="both", expand=True)

        tk.Label(ord_frame, text="ORDER EXECUTION HISTORY", font=FONT_SUBHEADING, fg=COLOR_TEXT_PRIMARY, bg=COLOR_SURFACE_CARD).pack(anchor="w", padx=10, pady=6)
        cols = ("time", "side", "symbol", "qty", "price", "status")
        self.tree_orders = ttk.Treeview(ord_frame, columns=cols, show="headings", height=7)
        for col, lbl, w, anc in [
            ("time", "Time", 75, "center"), ("side", "Side", 55, "center"),
            ("symbol", "Asset", 85, "center"), ("qty", "Qty", 60, "center"),
            ("price", "Price", 85, "e"), ("status", "Status", 130, "w")
        ]:
            self.tree_orders.heading(col, text=lbl)
            self.tree_orders.column(col, width=w, anchor=anc)
        ord_scroll = ttk.Scrollbar(ord_frame, orient="vertical", command=self.tree_orders.yview)
        self.tree_orders.configure(yscrollcommand=ord_scroll.set)
        ord_scroll.pack(side="right", fill="y", padx=(0, 4), pady=4)
        self.tree_orders.pack(side="left", fill="both", expand=True, padx=8, pady=4)

        # Right: Activity & Reasoning Logs
        log_frame = tk.Frame(paned, bg=COLOR_SURFACE_CARD, highlightbackground=COLOR_BORDER, highlightthickness=1)
        paned.add(log_frame, minsize=440, width=520)

        log_hdr = tk.Frame(log_frame, bg=COLOR_SURFACE_CARD)
        log_hdr.pack(fill="x", padx=10, pady=6)
        tk.Label(log_hdr, text="BOT REASONING & ACTIVITY LOG", font=FONT_SUBHEADING, fg=COLOR_TEXT_PRIMARY, bg=COLOR_SURFACE_CARD).pack(side="left")

        tk.Button(log_hdr, text="💾 Export", font=FONT_CAPTION_BOLD, bg=COLOR_SURFACE_ELEVATED, fg=COLOR_TEXT_PRIMARY, relief="flat", cursor="hand2", padx=6, command=self._on_export_logs).pack(side="right", padx=2)
        tk.Button(log_hdr, text="Clear", font=FONT_CAPTION, bg=COLOR_SURFACE_ELEVATED, fg=COLOR_TEXT_MUTED, relief="flat", cursor="hand2", padx=6, command=self._clear_logs).pack(side="right", padx=2)

        log_toolbar = tk.Frame(log_frame, bg=COLOR_SURFACE_CARD)
        log_toolbar.pack(fill="x", padx=10, pady=(0, 4))
        tk.Label(log_toolbar, text="Level:", font=FONT_CAPTION_BOLD, fg=COLOR_TEXT_MUTED, bg=COLOR_SURFACE_CARD).pack(side="left", padx=(0, 2))
        for lvl in ["ALL", "INFO", "SUCCESS", "SIGNAL", "WARNING", "DANGER"]:
            tk.Radiobutton(
                log_toolbar, text=lvl, variable=self.var_log_level, value=lvl,
                font=FONT_CAPTION, bg=COLOR_SURFACE_CARD, fg=COLOR_TEXT_PRIMARY,
                selectcolor=COLOR_SURFACE_ELEVATED, activebackground=COLOR_SURFACE_CARD,
                command=self._refresh_logs
            ).pack(side="left", padx=1)

        tk.Label(log_toolbar, text="Search:", font=FONT_CAPTION_BOLD, fg=COLOR_TEXT_MUTED, bg=COLOR_SURFACE_CARD).pack(side="left", padx=(6, 2))
        e_log = tk.Entry(log_toolbar, textvariable=self.var_log_search, font=FONT_CAPTION, bg=COLOR_SURFACE_ELEVATED, fg=COLOR_TEXT_PRIMARY, insertbackground=COLOR_TEXT_PRIMARY, relief="flat", width=12)
        e_log.pack(side="left", fill="x", expand=True, padx=2)
        e_log.bind("<KeyRelease>", lambda e: self._refresh_logs())

        self.txt_logs = tk.Text(log_frame, bg="#0d1117", fg=COLOR_TEXT_PRIMARY, font=FONT_CODE, relief="flat", wrap="word")
        log_scroll = ttk.Scrollbar(log_frame, orient="vertical", command=self.txt_logs.yview)
        self.txt_logs.configure(yscrollcommand=log_scroll.set)
        log_scroll.pack(side="right", fill="y", padx=(0, 4), pady=4)
        self.txt_logs.pack(side="left", fill="both", expand=True, padx=8, pady=4)

        self.txt_logs.tag_config("INFO", foreground="#c9d1d9")
        self.txt_logs.tag_config("SUCCESS", foreground="#56d364", font=FONT_CODE_BOLD)
        self.txt_logs.tag_config("SIGNAL", foreground="#79c0ff", font=FONT_CODE_BOLD)
        self.txt_logs.tag_config("WARNING", foreground="#e3b341")
        self.txt_logs.tag_config("DANGER", foreground="#ff7b72", font=FONT_CODE_BOLD)
        self.txt_logs.tag_config("TIME", foreground="#8b949e")

    # -------------------------------------------------------------------------
    # SETTINGS & BROKER TAB
    # -------------------------------------------------------------------------
    def _build_config_tab(self):
        container = tk.Frame(self.tab_config, bg=COLOR_BG_MAIN)
        container.pack(fill="both", expand=True, padx=10, pady=8)

        # Col 1: Strategy Engine
        left_col = tk.Frame(container, bg=COLOR_SURFACE_CARD, highlightbackground=COLOR_BORDER, highlightthickness=1)
        left_col.pack(side="left", fill="both", expand=True, padx=(0, 5))

        tk.Label(left_col, text="STRATEGY ENGINE & PARAMETERS", font=FONT_HEADING, fg=COLOR_ACCENT_CYAN, bg=COLOR_SURFACE_CARD).pack(anchor="w", padx=14, pady=(10, 4))

        strat_select_box = tk.Frame(left_col, bg=COLOR_SURFACE_CARD)
        strat_select_box.pack(fill="x", padx=14, pady=4)
        tk.Label(strat_select_box, text="Active Strategy Model:", font=FONT_CAPTION_BOLD, fg=COLOR_TEXT_MUTED, bg=COLOR_SURFACE_CARD).pack(anchor="w")
        self.cb_cfg_strategy = ttk.Combobox(strat_select_box, values=list(self.strat_choices.keys()), state="readonly", font=FONT_BODY_BOLD)
        self.cb_cfg_strategy.set(self.strat_map_inv.get(self.engine.active_strategy_id, "SMA Crossover"))
        self.cb_cfg_strategy.pack(fill="x", pady=(2, 6))
        self.cb_cfg_strategy.bind("<<ComboboxSelected>>", lambda e: self._on_config_strategy_changed())

        self.frame_strategy_params = tk.Frame(left_col, bg=COLOR_SURFACE_CARD)
        self.frame_strategy_params.pack(fill="both", expand=True, padx=4, pady=2)
        self._render_dynamic_strategy_form()

        btn_box = tk.Frame(left_col, bg=COLOR_SURFACE_CARD)
        btn_box.pack(fill="x", padx=14, pady=(6, 10))
        tk.Button(
            btn_box, text="👁 PREVIEW ON SELECTED ASSET", font=FONT_BODY_BOLD,
            bg=COLOR_SURFACE_ELEVATED, fg=COLOR_ACCENT_CYAN, relief="flat", cursor="hand2", padx=8, pady=5,
            command=self._on_preview_strategy
        ).pack(fill="x", pady=2)
        tk.Button(
            btn_box, text="✔ APPLY STRATEGY & FILTERS", font=FONT_BODY_BOLD,
            bg=COLOR_ACCENT_BLUE, fg="#ffffff", relief="flat", cursor="hand2", padx=8, pady=5,
            command=self._on_apply_strategy_and_filters
        ).pack(fill="x", pady=2)

        # Col 2: Safety Filters & Risk Rules
        mid_col = tk.Frame(container, bg=COLOR_SURFACE_CARD, highlightbackground=COLOR_BORDER, highlightthickness=1)
        mid_col.pack(side="left", fill="both", expand=True, padx=5)

        tk.Label(mid_col, text="SAFETY FILTERS", font=FONT_HEADING, fg=COLOR_ACCENT_GREEN, bg=COLOR_SURFACE_CARD).pack(anchor="w", padx=14, pady=(10, 4))
        filters_box = tk.Frame(mid_col, bg=COLOR_SURFACE_CARD)
        filters_box.pack(fill="x", padx=14, pady=2)
        for f_lbl, f_var in [
            ("ADX Trend Strength (Avoid sideways chop)", self.var_filter_adx),
            ("Volume Confirmation (Require above-avg volume)", self.var_filter_volume),
            ("ATR Volatility Band (Block extreme spikes)", self.var_filter_atr),
            ("Market Regime (Only buy in broader uptrend)", self.var_filter_regime),
        ]:
            tk.Checkbutton(
                filters_box, text=f_lbl, variable=f_var,
                bg=COLOR_SURFACE_CARD, fg=COLOR_TEXT_PRIMARY, selectcolor=COLOR_SURFACE_ELEVATED,
                activebackground=COLOR_SURFACE_CARD, activeforeground=COLOR_TEXT_PRIMARY, font=FONT_CAPTION
            ).pack(anchor="w", pady=2)

        tk.Label(mid_col, text="RISK & POSITION SIZING", font=FONT_HEADING, fg=COLOR_TEXT_PRIMARY, bg=COLOR_SURFACE_CARD).pack(anchor="w", padx=14, pady=(8, 2))
        self._create_combobox_row(mid_col, "Candle Timeframe:", self.var_timeframe, ["1d", "1h", "15m", "5m"])
        self._create_combobox_row(mid_col, "Scan Interval (Seconds):", self.var_interval, [5, 10, 30, 60, 300, 3600])
        self._create_input_row(mid_col, "Risk Per Trade (% Equity):", self.var_risk_per_trade)
        self._create_input_row(mid_col, "Stop Loss ATR Multiple:", self.var_atr_multiplier)
        self._create_input_row(mid_col, "Take Profit R-Multiple:", self.var_r_multiple)
        self._create_input_row(mid_col, "Max Position Size (%):", self.var_max_pos)
        self._create_input_row(mid_col, "Daily Loss Limit (%):", self.var_daily_loss)
        self._create_input_row(mid_col, "Max Drawdown Breaker (%):", self.var_max_dd)

        act_mid = tk.Frame(mid_col, bg=COLOR_SURFACE_CARD)
        act_mid.pack(fill="x", padx=14, pady=(6, 10))
        tk.Button(
            act_mid, text="✔ APPLY RISK RULES", font=FONT_BODY_BOLD,
            bg=COLOR_ACCENT_BLUE, fg="#ffffff", relief="flat", cursor="hand2", padx=8, pady=4,
            command=self._apply_bot_config
        ).pack(side="left", padx=(0, 6))
        tk.Button(
            act_mid, text="↺ RESET PEAK EQUITY", font=FONT_BODY_BOLD,
            bg=COLOR_SURFACE_ELEVATED, fg=COLOR_ACCENT_CYAN, relief="flat", cursor="hand2", padx=8, pady=4,
            command=self._confirm_reset_peak
        ).pack(side="left")

        # Col 3: Brokers & API Keys
        right_col = tk.Frame(container, bg=COLOR_SURFACE_CARD, highlightbackground=COLOR_BORDER, highlightthickness=1)
        right_col.pack(side="left", fill="both", expand=True, padx=(5, 0))

        tk.Label(right_col, text="BROKER & API INTEGRATIONS", font=FONT_HEADING, fg=COLOR_TEXT_PRIMARY, bg=COLOR_SURFACE_CARD).pack(anchor="w", padx=14, pady=(10, 4))
        broker_box = tk.Frame(right_col, bg=COLOR_SURFACE_CARD)
        broker_box.pack(fill="x", padx=14, pady=2)
        for val, txt in [
            ("simulation", "Simulation Sandbox (Safe Virtual $ & ₹)"),
            ("alpaca", "Alpaca Paper / Live (US Equities)"),
            ("zerodha", "Zerodha Kite Connect (India NSE)"),
            ("binance", "Binance / CCXT (Crypto 24/7)"),
        ]:
            tk.Radiobutton(
                broker_box, text=txt, variable=self.var_mode, value=val,
                bg=COLOR_SURFACE_CARD, fg=COLOR_TEXT_PRIMARY, selectcolor=COLOR_SURFACE_ELEVATED,
                activebackground=COLOR_SURFACE_CARD, activeforeground=COLOR_TEXT_PRIMARY, font=FONT_CAPTION
            ).pack(anchor="w", pady=1)

        self.var_api_key = tk.StringVar(value=self.env_api_key)
        self.var_secret_key = tk.StringVar(value=self.env_secret_key)
        self._create_input_row(right_col, "Broker API Key / ID:", self.var_api_key)
        self._create_input_row(right_col, "Broker API Secret:", self.var_secret_key, show="*")
        tk.Button(
            right_col, text="💾 SAVE BROKER SETTINGS", font=FONT_BODY_BOLD,
            bg=COLOR_ACCENT_GREEN, fg="#ffffff", relief="flat", cursor="hand2", padx=10, pady=4,
            command=self._apply_broker_settings
        ).pack(anchor="w", padx=16, pady=(6, 10))

        tk.Label(right_col, text="COINGECKO & AI KEYS", font=FONT_BODY_BOLD, fg=COLOR_ACCENT_PURPLE, bg=COLOR_SURFACE_CARD).pack(anchor="w", padx=14, pady=(4, 2))
        self._create_input_row(right_col, "CoinGecko API Key:", self.var_cg_api_key)
        self._create_input_row(right_col, "OpenAI API Key (Optional):", self.var_openai_api_key, show="*")
        self._create_input_row(right_col, "AI Take Profit (%):", self.var_tp)
        self._create_input_row(right_col, "AI Stop Loss (%):", self.var_sl)

        ai_btn_row = tk.Frame(right_col, bg=COLOR_SURFACE_CARD)
        ai_btn_row.pack(fill="x", padx=16, pady=(6, 10))
        tk.Button(
            ai_btn_row, text="💾 APPLY API KEYS", font=FONT_BODY_BOLD,
            bg=COLOR_ACCENT_PURPLE, fg="#ffffff", relief="flat", cursor="hand2", padx=8, pady=4,
            command=self._apply_ai_settings
        ).pack(side="left", padx=(0, 6))
        tk.Button(
            ai_btn_row, text="🔌 TEST COINGECKO", font=FONT_CAPTION_BOLD,
            bg=COLOR_SURFACE_ELEVATED, fg=COLOR_ACCENT_CYAN, relief="flat", cursor="hand2", padx=8, pady=4,
            command=self._test_api_connections
        ).pack(side="left")

    def _test_api_connections(self):
        self._apply_ai_settings(silent=True)
        res = self.cg_client.ping()
        if res.get("ok"):
            messagebox.showinfo(
                "Connection OK",
                f"CoinGecko API connected!\nPlan: {res.get('plan')}\nResponse: {res.get('message')}"
            )
        else:
            messagebox.showerror("Connection Failed", f"CoinGecko API error ({res.get('status_code')}): {res.get('message')}")

    # -------------------------------------------------------------------------
    # SHARED HELPERS & CONFIG LOGIC
    # -------------------------------------------------------------------------
    def _create_input_row(self, parent, label_text, text_var, show=None):
        row = tk.Frame(parent, bg=COLOR_SURFACE_CARD)
        row.pack(fill="x", padx=16, pady=3)
        tk.Label(row, text=label_text, font=FONT_CAPTION, fg=COLOR_TEXT_MUTED, bg=COLOR_SURFACE_CARD).pack(anchor="w")
        entry = tk.Entry(
            row, textvariable=text_var, font=FONT_BODY,
            bg=COLOR_SURFACE_ELEVATED, fg=COLOR_TEXT_PRIMARY, insertbackground=COLOR_TEXT_PRIMARY,
            relief="flat", highlightbackground=COLOR_BORDER, highlightthickness=1
        )
        if show:
            entry.config(show=show)
        entry.pack(fill="x", pady=(1, 0), ipady=2)
        return entry

    def _create_combobox_row(self, parent, label_text, text_var, values):
        row = tk.Frame(parent, bg=COLOR_SURFACE_CARD)
        row.pack(fill="x", padx=16, pady=3)
        tk.Label(row, text=label_text, font=FONT_CAPTION, fg=COLOR_TEXT_MUTED, bg=COLOR_SURFACE_CARD).pack(anchor="w")
        cb = ttk.Combobox(row, textvariable=text_var, values=values, font=FONT_BODY, state="readonly")
        cb.pack(fill="x", pady=(1, 0), ipady=2)
        return cb

    def _on_config_strategy_changed(self):
        choice = self.cb_cfg_strategy.get()
        strat_id = self.strat_choices.get(choice, "sma_crossover")
        self.engine.set_strategy(strat_id)
        self.var_strategy.set(strat_id)
        if hasattr(self, "cb_strategy"):
            self.cb_strategy.set(choice)
        self._render_dynamic_strategy_form()

    def _render_dynamic_strategy_form(self):
        if not hasattr(self, "frame_strategy_params") or not self.frame_strategy_params:
            return
        for child in self.frame_strategy_params.winfo_children():
            child.destroy()
        self.strategy_param_vars.clear()
        strat = self.engine.active_strategy

        tk.Label(
            self.frame_strategy_params, text=f"Parameters: {strat.name}",
            font=FONT_BODY_BOLD, fg=COLOR_ACCENT_CYAN, bg=COLOR_SURFACE_CARD
        ).pack(anchor="w", padx=10, pady=(4, 4))

        for spec in strat.param_specs:
            val = strat.params.get(spec.name, spec.default)
            row = tk.Frame(self.frame_strategy_params, bg=COLOR_SURFACE_CARD)
            row.pack(fill="x", padx=10, pady=2)
            bounds = f" [{spec.min_val}..{spec.max_val}]" if (spec.min_val is not None and spec.max_val is not None) else ""
            tk.Label(row, text=f"{spec.name.replace('_', ' ').title()}{bounds}:", font=FONT_CAPTION, fg=COLOR_TEXT_MUTED, bg=COLOR_SURFACE_CARD).pack(anchor="w")
            svar = tk.StringVar(value=str(val))
            self.strategy_param_vars[spec.name] = svar
            tk.Entry(
                row, textvariable=svar, font=FONT_BODY,
                bg=COLOR_SURFACE_ELEVATED, fg=COLOR_TEXT_PRIMARY, insertbackground=COLOR_TEXT_PRIMARY,
                relief="flat", highlightbackground=COLOR_BORDER, highlightthickness=1
            ).pack(fill="x", pady=(1, 0), ipady=2)
            if spec.description:
                tk.Label(row, text=f"ℹ {spec.description}", font=FONT_CAPTION, fg=COLOR_TEXT_MUTED, bg=COLOR_SURFACE_CARD).pack(anchor="w")

    def _gather_dynamic_params(self):
        strat = self.engine.active_strategy
        params = {}
        for spec in strat.param_specs:
            svar = self.strategy_param_vars.get(spec.name)
            if svar is None:
                continue
            val_str = svar.get().strip()
            try:
                if spec.param_type is int:
                    val = int(val_str)
                elif spec.param_type is float:
                    val = float(val_str)
                elif spec.param_type is bool:
                    val = val_str.lower() in ("true", "1", "yes")
                else:
                    val = val_str
            except ValueError:
                messagebox.showerror("Validation Error", f"Parameter '{spec.name}' must be {spec.param_type.__name__}.")
                return None
            if spec.min_val is not None and val < spec.min_val:
                messagebox.showwarning("Out of Bounds", f"'{spec.name}' cannot be < {spec.min_val}.")
                return None
            if spec.max_val is not None and val > spec.max_val:
                messagebox.showwarning("Out of Bounds", f"'{spec.name}' cannot be > {spec.max_val}.")
                return None
            params[spec.name] = val
        return params

    def _on_preview_strategy(self):
        try:
            params = self._gather_dynamic_params()
            if params is not None:
                self.engine.update_strategy_params(self.engine.active_strategy_id, params)
            self.engine.preview_selected_asset()
            self._process_ui_update()
            self.toast_mgr.show("Preview Updated", f"Signals recalculated for {self.engine.selected_symbol}.", "SUCCESS")
        except Exception as e:
            messagebox.showerror("Preview Error", f"Failed to preview strategy: {e}")

    def _on_apply_strategy_and_filters(self):
        try:
            params = self._gather_dynamic_params()
            if params is None:
                return
            self.engine.update_strategy_params(self.engine.active_strategy_id, params)
            filters_enabled = {
                "adx": {"enabled": self.var_filter_adx.get()},
                "volume": {"enabled": self.var_filter_volume.get()},
                "atr": {"enabled": self.var_filter_atr.get()},
                "regime": {"enabled": self.var_filter_regime.get()},
            }
            self.engine.update_filters(filters_enabled)
            self.toast_mgr.show("Rules Saved", "Strategy parameters and filters applied.", "SUCCESS")
            self._process_ui_update()
        except Exception as e:
            messagebox.showerror("Error", f"Failed applying strategy: {e}")

    def _apply_ai_settings(self, silent: bool = False):
        try:
            cg_key = self.var_cg_api_key.get().strip()
            ai_key = self.var_openai_api_key.get().strip()
            tp_val = float(self.var_tp.get())
            sl_val = float(self.var_sl.get())
            if tp_val <= 0 or sl_val <= 0:
                if not silent:
                    messagebox.showwarning("Invalid Input", "Take Profit and Stop Loss must be > 0%.")
                return
            self.cg_client = CoinGecko(api_key=cg_key)
            self.ai_bot.cg = self.cg_client
            LiveMarketService.get_instance().reload_coingecko_key(cg_key)
            self.ai_service.update_api_key(ai_key)
            self.ai_bot.ai = self.ai_service
            self.ai_bot.take_profit_pct = tp_val
            self.ai_bot.stop_loss_pct = sl_val
            if not silent:
                self.toast_mgr.show("API & AI Rules Updated", "CoinGecko, OpenAI, and TP/SL thresholds refreshed.", "SUCCESS")
        except Exception as e:
            if not silent:
                messagebox.showerror("Error", f"Failed saving AI settings: {e}")

    def _apply_bot_config(self):
        try:
            tf = self.var_timeframe.get()
            max_dd = float(self.var_max_dd.get())
            max_pos = float(self.var_max_pos.get())
            interval = int(self.var_interval.get())
            if not (0 < max_dd <= 100) or not (0 < max_pos <= 100):
                messagebox.showwarning("Invalid Input", "Drawdown and Max Position % must be between 0.1 and 100.")
                return
            self.engine.position_sizer.risk_per_trade_pct = float(self.var_risk_per_trade.get())
            self.engine.position_sizer.atr_multiplier = float(self.var_atr_multiplier.get())
            self.engine.position_sizer.r_multiple = float(self.var_r_multiple.get())
            self.engine.position_sizer.max_open_positions = int(self.var_max_open_pos.get())
            self.engine.position_sizer.max_total_exposure_pct = float(self.var_max_total_exposure.get())
            self.engine.risk_manager.daily_loss_limit_pct = float(self.var_daily_loss.get())
            self.engine.update_config(max_drawdown=max_dd, max_position=max_pos, interval=interval, timeframe=tf)
            self.var_interval.set(self.engine.interval_seconds)
            self.toast_mgr.show("Settings Applied", "Risk and scanner rules updated.", "SUCCESS")
            self.engine.trigger_single_cycle()
        except ValueError as e:
            messagebox.showerror("Error", f"Invalid input values: {e}")

    def _apply_broker_settings(self):
        mode = self.var_mode.get()
        ok, msg = self.engine.set_mode(mode, api_key=self.var_api_key.get().strip(), secret_key=self.var_secret_key.get().strip())
        if not ok:
            messagebox.showerror("Broker Incompatible", msg)
            self.var_mode.set(self.engine.mode)
            return
        messagebox.showinfo("Broker Updated", f"Broker set to {mode.upper()}.")
        self.lbl_mode_status.config(text=f"BROKER: {mode.upper()}")
        self._process_ui_update()
        self.engine.trigger_single_cycle()

    # -------------------------------------------------------------------------
    # UI REFRESH CYCLE
    # -------------------------------------------------------------------------
    def _schedule_ui_update(self):
        if not self._pending_update:
            self._pending_update = True
            self.after(30, self._process_ui_update)

    def _schedule_timer_update(self):
        self.after(0, self._refresh_timer_tick)

    def _refresh_timer_tick(self):
        lbl_pipe = getattr(self, "lbl_beginner_pipeline_status", None)
        has_pipe = lbl_pipe is not None and lbl_pipe.winfo_exists()
        if self.engine.is_running and self.engine.next_run_in > 0:
            self.lbl_countdown.config(text=f"Next in: {self.engine.next_run_in}s")
            if has_pipe:
                lbl_pipe.config(text=f"👀 Watching {len(self.engine.symbols)} assets in {self.engine.market_preset} — next scan in {self.engine.next_run_in}s")
        elif self.engine.is_running:
            self.lbl_countdown.config(text="Scanning...")
            if has_pipe:
                lbl_pipe.config(text=f"🔍 Scanning {len(self.engine.symbols)} assets in {self.engine.market_preset}...")
        else:
            self.lbl_countdown.config(text="Ready")
            if has_pipe:
                lbl_pipe.config(text=f"⏸️ Bot paused — Watching {self.engine.market_preset}. Click 'START BOT' or 'SCAN NOW'.")

    def _process_ui_update(self):
        self._pending_update = False
        self._refresh_status_indicators()
        self._refresh_kpis()
        self._refresh_pipeline()
        for m_tab in self.market_tabs.values():
            m_tab.refresh()
        self._refresh_positions_table()
        self._refresh_logs()
        self._refresh_orders()
        if hasattr(self, "live_platform_view"):
            self.live_platform_view._refresh_positions()
            self.live_platform_view._refresh_orders()
            self.live_platform_view._refresh_watchlist_tree()
            self.live_platform_view._update_order_preview()
            self.live_platform_view._render_chart()

    def _refresh_status_indicators(self):
        if hasattr(self, "banner_frame") and self.banner_frame:
            if self.engine.is_paper_trading:
                self.banner_frame.config(bg="#1a3826")
                self.lbl_banner_mode.config(text="🛡️ PRACTICE SANDBOX (Paper Trading — Simulated Money)", fg=COLOR_ACCENT_GREEN, bg="#1a3826")
                self.lbl_banner_sub.config(text="• $0 real money at risk. Test strategies & signals safely.", bg="#1a3826")
                self.btn_banner_toggle.config(text="🔓 SWITCH TO LIVE", bg="#234e35")
            else:
                self.banner_frame.config(bg="#5c1d24")
                self.lbl_banner_mode.config(text="⚠️ LIVE TRADING ACTIVE — REAL MONEY AT RISK", fg=COLOR_ACCENT_RED, bg="#5c1d24")
                self.lbl_banner_sub.config(text="• Orders route directly to broker.", bg="#5c1d24")
                self.btn_banner_toggle.config(text="🔒 SWITCH TO PAPER", bg="#7d242e")

        if self.engine.is_running:
            self.lbl_bot_status.config(text="● RUNNING", bg=COLOR_ACCENT_GREEN)
            self.btn_start.config(text="⏹ STOP BOT", bg=COLOR_ACCENT_RED)
        else:
            self.lbl_bot_status.config(text="■ STOPPED", bg="#484f58")
            self.btn_start.config(text="▶ START BOT", bg=COLOR_ACCENT_GREEN)

        clk = self.engine.clock_info
        if self.engine.market_open:
            self.lbl_market_status.config(text=f"CLOCK: OPEN ({clk.get('next_close', '24/7')[:16]})", fg=COLOR_ACCENT_GREEN)
        else:
            self.lbl_market_status.config(text=f"CLOCK: CLOSED ({clk.get('next_open', 'N/A')[:16]})", fg=COLOR_ACCENT_RED)

        mode_desc = f"{self.engine.mode.upper()} ({'PAPER' if self.engine.is_paper_trading else 'LIVE'})"
        self.lbl_mode_status.config(text=f"BROKER: {mode_desc}")
        self.lbl_active_market_pill.config(text=f"{self.engine.market_preset}")
        self.btn_test_buy.config(text=f"🛒 BUY ({self.engine.selected_symbol})")
        self._refresh_timer_tick()

    def _refresh_kpis(self):
        if not getattr(self, "card_equity", None) or not self.card_equity["val"].winfo_exists():
            return
        curr = self.engine.currency
        equity = self.engine.current_equity
        peak = self.engine.peak_equity

        self.card_equity["val"].config(text=f"{curr}{equity:,.2f}")
        self.card_equity["sub"].config(text=f"Peak: {curr}{peak:,.2f} | Cash: {curr}{self.engine.sim_cash:,.2f}")

        today_pnl = self.engine.today_pnl
        sod = self.engine.risk_manager.get_broker_state(self.engine.active_broker_key).get("start_of_day_equity", equity)
        today_pct = (today_pnl / sod * 100.0) if sod > 0 else 0.0
        today_color = ACTIVE_THEME.color_bullish if today_pnl >= 0 else ACTIVE_THEME.color_bearish
        self.card_today_pnl["val"].config(text=f"{curr}{today_pnl:+,.2f}", fg=today_color)
        self.card_today_pnl["sub"].config(text=f"{today_pct:+.2f}% since 00:00 UTC")

        if self.is_beginner_mode:
            open_count = len(self.engine.exit_manager.get_all_positions())
            self.card_open_pos["val"].config(text=f"{open_count} Holdings")
            self.card_open_pos["sub"].config(text="Protected with automatic stop-loss")

            if self.engine.risk_halted:
                self.card_safety["val"].config(text="⚠️ PAUSED FOR SAFETY", fg=COLOR_ACCENT_RED)
                short_r = (self.engine.halt_reason[:30] + "...") if len(self.engine.halt_reason) > 30 else self.engine.halt_reason
                self.card_safety["sub"].config(text=short_r, fg=COLOR_ACCENT_RED)
            else:
                self.card_safety["val"].config(text="● SAFE & ACTIVE", fg=COLOR_ACCENT_GREEN)
                self.card_safety["sub"].config(
                    text=f"Drop from peak: {self.engine.current_drawdown_pct:.1f}% (Limit: {self.engine.max_drawdown_pct:.1f}%)",
                    fg=COLOR_TEXT_SECONDARY
                )
        else:
            start_cash = 100000.0 if curr == "$" else 1000000.0
            total_pnl = equity - start_cash
            total_pct = (total_pnl / start_cash * 100.0) if start_cash > 0 else 0.0
            self.card_total_pnl["val"].config(text=f"{curr}{total_pnl:+,.2f}", fg=ACTIVE_THEME.color_bullish if total_pnl >= 0 else ACTIVE_THEME.color_bearish)
            self.card_total_pnl["sub"].config(text=f"{total_pct:+.2f}% Net Return")

            win_rate = self.engine.win_rate_pct
            closed = [t for t in self.engine.trade_history if t.get("side") == "SELL" and "pnl" in t]
            win_color = ACTIVE_THEME.color_bullish if win_rate >= 50.0 else (COLOR_ACCENT_AMBER if win_rate >= 40.0 else ACTIVE_THEME.color_bearish)
            self.card_win_rate["val"].config(text=f"{win_rate:.1f}%", fg=win_color)
            self.card_win_rate["sub"].config(text=f"{len(closed)} Closed Trades")

            dd = self.engine.current_drawdown_pct
            max_dd = self.engine.max_drawdown_pct
            dd_color = COLOR_ACCENT_RED if dd >= max_dd else (COLOR_ACCENT_AMBER if dd > max_dd * 0.7 else COLOR_ACCENT_GREEN)
            self.card_open_risk["val"].config(text=f"{curr}{self.engine.total_open_risk:,.2f}", fg=COLOR_ACCENT_CYAN)
            if self.engine.risk_halted:
                short_r = (self.engine.halt_reason[:32] + "...") if len(self.engine.halt_reason) > 32 else self.engine.halt_reason
                self.card_open_risk["sub"].config(text=f"HALTED: {short_r}", fg=COLOR_ACCENT_RED)
            else:
                self.card_open_risk["sub"].config(text=f"DD: {dd:.2f}% (Limit: {max_dd:.1f}%)", fg=dd_color)

    def _refresh_pipeline(self):
        if not getattr(self, "pipeline_labels", None):
            return
        for i, (frame, lbl_name, lbl_val) in enumerate(self.pipeline_labels):
            if not (frame.winfo_exists() and lbl_name.winfo_exists() and lbl_val.winfo_exists()):
                continue
            name, desc = self.engine.step_descriptions[i]
            lbl_name.config(text=name)
            lbl_val.config(text=desc)
            if self.engine.current_step_index == i + 1:
                frame.config(bg="#2d333b", highlightbackground=COLOR_ACCENT_BLUE)
                lbl_name.config(bg="#2d333b", fg=COLOR_ACCENT_CYAN)
                lbl_val.config(bg="#2d333b", fg=COLOR_TEXT_PRIMARY)
            else:
                frame.config(bg=COLOR_SURFACE_ELEVATED, highlightbackground=COLOR_BORDER)
                lbl_name.config(bg=COLOR_SURFACE_ELEVATED, fg=COLOR_TEXT_MUTED)
                lbl_val.config(bg=COLOR_SURFACE_ELEVATED, fg=COLOR_TEXT_PRIMARY)

    def _refresh_positions_table(self):
        curr = self.engine.currency
        for row in self.tree_positions.get_children():
            self.tree_positions.delete(row)

        positions = self.engine.exit_manager.get_all_positions()
        if not positions:
            self.tree_positions.insert("", "end", values=(
                "--", "--", "--", "--", "No open holdings right now.", "--", "--"
            ))
            return

        for sym, pos in positions.items():
            fallback_price = getattr(pos, "current_price", pos.entry_price)
            price = self.engine.stock_stats.get(sym, {}).get("price", fallback_price)
            if price <= 0:
                price = pos.entry_price
            setattr(pos, "current_price", price)
            pnl = (price - pos.entry_price) * pos.qty if pos.side == "BUY" else (pos.entry_price - price) * pos.qty
            pnl_pct = ((price - pos.entry_price) / pos.entry_price * 100.0) if pos.entry_price > 0 else 0.0
            trailing_stop = getattr(pos, "current_stop", getattr(pos, "trailing_stop", 0.0))
            tp_val = getattr(pos, "take_profit", 0.0)
            self.tree_positions.insert("", "end", values=(
                sym, f"{pos.qty:g}", f"{curr}{pos.entry_price:,.2f}", f"{curr}{price:,.2f}",
                f"{curr}{pnl:+,.2f} ({pnl_pct:+.2f}%)",
                f"{curr}{trailing_stop:,.2f}" if trailing_stop > 0 else "--",
                f"{curr}{tp_val:,.2f}" if tp_val > 0 else "--"
            ))

    def _on_close_selected_position(self):
        sel = self.tree_positions.selection()
        if not sel:
            messagebox.showinfo("No Selection", "Click an open position row first.")
            return
        sym = self.tree_positions.item(sel[0])["values"][0]
        if sym in ["--", "No open holdings right now."]:
            return
        if messagebox.askyesno("Close Position", f"Immediately close position for {sym} at market price?"):
            self.engine.close_position_manual(sym)
            self._process_ui_update()
            self.toast_mgr.show("Position Closed", f"Liquidated holding for {sym}.", "SUCCESS")

    def _refresh_logs(self):
        filter_lvl = self.var_log_level.get()
        search_term = self.var_log_search.get().strip().lower()
        self.txt_logs.delete("1.0", "end")
        for item in self.engine.logs[-100:]:
            cat = item.get("category", "INFO")
            msg = item.get("message", "")
            if filter_lvl != "ALL" and filter_lvl != cat:
                continue
            if search_term and (search_term not in msg.lower() and search_term not in cat.lower()):
                continue
            self.txt_logs.insert("end", f"[{item.get('timestamp', '')}] ", "TIME")
            self.txt_logs.insert("end", f"[{cat}] ", cat)
            self.txt_logs.insert("end", f"{msg}\n", "INFO")
        self.txt_logs.see("end")

    def _on_export_logs(self):
        try:
            exported_file = self.engine.export_logs()
            messagebox.showinfo("Logs Exported", f"Saved to:\n{os.path.abspath(exported_file)}")
        except Exception as e:
            messagebox.showerror("Export Failed", str(e))

    def _clear_logs(self):
        self.engine.logs.clear()
        self.engine._last_log = None
        self.txt_logs.delete("1.0", "end")

    def _refresh_orders(self):
        curr = self.engine.currency
        for row in self.tree_orders.get_children():
            self.tree_orders.delete(row)
        if not self.engine.trade_history:
            self.tree_orders.insert("", "end", values=("--:--:--", "--", "No trades yet", "--", "--", "Awaiting signals"))
            return
        for trade in self.engine.trade_history[:30]:
            t_str = trade["time"].split(" ")[1] if " " in trade["time"] else trade["time"]
            self.tree_orders.insert("", "end", values=(
                t_str, trade["side"], trade["symbol"], f"{trade['qty']:g}",
                f"{curr}{trade['price']:,.2f}", trade["status"]
            ))

    # -------------------------------------------------------------------------
    # CONTROLS, MODES & PRESETS
    # -------------------------------------------------------------------------
    def _toggle_user_mode(self):
        self._set_user_mode("pro" if self.is_beginner_mode else "beginner")

    def _set_user_mode(self, mode: str):
        self.var_user_mode.set(mode)
        self.ui_settings["user_mode"] = mode
        save_ui_settings(self.ui_settings)
        self.btn_mode_toggle.config(
            text="🎓 Beginner Mode" if self.is_beginner_mode else "⚡ Pro Mode",
            bg="#1f4a30" if self.is_beginner_mode else "#2d3748"
        )
        if self.is_beginner_mode:
            self.strat_box.pack_forget()
            self.preset_box.pack(side="left", padx=4, after=self.lbl_active_market_pill.master)
            if hasattr(self, "checklist_card") and not all(self.checklist_card.state.values()):
                self.checklist_card.pack(fill="x", pady=(0, 4))
            apply_preset_to_engine(self.engine, self.var_preset.get())
        else:
            self.preset_box.pack_forget()
            self.strat_box.pack(side="left", padx=4, after=self.lbl_active_market_pill.master)
            if hasattr(self, "checklist_card"):
                self.checklist_card.pack_forget()
        self._rebuild_pipeline_bar()
        self._rebuild_kpi_cards()
        for m_tab in self.market_tabs.values():
            m_tab.rebuild_mode_copy()
        self._process_ui_update()
        self.toast_mgr.show("Mode Switched", f"Switched to {mode.capitalize()} Mode.", "INFO")

    def _on_preset_selected(self, preset_id: str):
        self.var_preset.set(preset_id)
        self.ui_settings["active_preset"] = preset_id
        save_ui_settings(self.ui_settings)
        preset = apply_preset_to_engine(self.engine, preset_id)
        self.toast_mgr.show(f"Preset: {preset.name}", f"{preset.summary}", "SUCCESS")
        self._process_ui_update()

    def _on_strategy_selected(self, strategy_id):
        self.var_strategy.set(strategy_id)
        self.engine.set_strategy(strategy_id)
        if hasattr(self, "cb_cfg_strategy"):
            self.cb_cfg_strategy.set(self.strat_map_inv.get(strategy_id, strategy_id))
            self._render_dynamic_strategy_form()
        self._process_ui_update()

    def _toggle_bot_loop(self):
        if self.engine.is_running:
            self.engine.stop()
            self.toast_mgr.show("Bot Stopped", "Automated scanner loop paused.", "WARNING")
        else:
            self.engine.start()
            self.toast_mgr.show("Bot Started", "Automated scanner loop is running.", "SUCCESS")
            if hasattr(self, "checklist_card"):
                self.checklist_card.mark_completed("first_scan")

    def _on_force_test_buy(self):
        sym = self.engine.selected_symbol
        price = self.engine.stock_stats.get(sym, {}).get("price", 100.0)
        curr = self.engine.currency
        sizing = self.engine.position_sizer.calculate_size(
            symbol=sym, current_price=price, df=self.engine.historical_dfs.get(sym),
            account_equity=self.engine.current_equity, current_positions=self.engine.sim_positions,
            market_preset=self.engine.market_preset, side="BUY"
        )
        qty_v = sizing.qty if sizing.qty > 0 else 1.0
        stop_loss = sizing.stop_loss if sizing.stop_loss > 0 else price * 0.95

        if self.is_beginner_mode:
            dlg = PreTradeConfirmDialog(self, symbol=sym, qty=qty_v, price=price, stop_loss=stop_loss, currency=curr)
            self.wait_window(dlg)
            if not dlg.confirmed:
                self.toast_mgr.show("Trade Cancelled", f"Practice trade for {sym} cancelled.", "INFO")
                return

        self.engine.force_test_buy(sym)
        if hasattr(self, "checklist_card"):
            self.checklist_card.mark_completed("practice_trade")
        self.toast_mgr.show("Practice Trade Placed", f"Bought {qty_v:g} {sym} @ {curr}{price:,.2f} (SL: {curr}{stop_loss:,.2f}).", "SUCCESS")

    def _confirm_reset_peak(self):
        curr = self.engine.currency
        eq = self.engine.current_equity
        broker = self.engine.active_broker_key
        is_live = self.engine.mode.lower() not in ["simulation", "sandbox"]
        if is_live:
            typed = simpledialog.askstring("LIVE AUDIT: Reset Peak", f"Type 'RESET' to clear drawdown halt for {broker}:")
            if typed != "RESET":
                return
        elif not messagebox.askyesno("Reset Peak Equity", f"Reset peak equity for '{broker}' to {curr}{eq:,.2f} and clear any safety halt?"):
            return
        self.engine.reset_peak()
        self._process_ui_update()

    def _confirm_emergency_liquidate(self):
        if not self.engine.is_paper_trading:
            val = simpledialog.askstring("Emergency Kill Switch (LIVE)", "Type 'FLATTEN' to close ALL live positions:")
            if val and val.strip() == "FLATTEN":
                self.engine.emergency_kill_switch()
                self.toast_mgr.show("Kill Switch Complete", "All positions flattened.", "DANGER")
        else:
            if messagebox.askyesno("Emergency Kill Switch", f"Flatten all {self.engine.market_preset} practice holdings?"):
                self.engine.emergency_kill_switch()
                self.toast_mgr.show("Kill Switch Complete", "All practice holdings flattened.", "DANGER")

    # -------------------------------------------------------------------------
    # MODALS & LIFECYCLE
    # -------------------------------------------------------------------------
    def _open_welcome_wizard(self):
        WelcomeWizard(self, on_finish=self._on_wizard_finish)

    def _on_wizard_finish(self, market_preset: str, preset_id: str):
        self.ui_settings["onboarding_completed"] = True
        self.ui_settings["selected_market"] = market_preset
        self.ui_settings["active_preset"] = preset_id
        save_ui_settings(self.ui_settings)
        self.switch_active_market(market_preset, trigger_scan=True)
        if market_preset in self.market_tabs:
            self._suppress_tab_switch = True
            self.notebook.select(self.market_tabs[market_preset])
            self._suppress_tab_switch = False
        self._on_preset_selected(preset_id)
        if hasattr(self, "cb_preset"):
            self.cb_preset.set(self.preset_map_inv.get(preset_id, "🛡️ Cautious"))

    def _open_tour(self):
        GuidedTourModal(self)

    def _open_glossary(self):
        GlossaryWindow(self)

    def _open_shortcuts_modal(self):
        messagebox.showinfo(
            "Keyboard & Mouse Shortcuts",
            "• F1: Open Plain-English Trading Glossary\n"
            "• Ctrl + S: Run immediate scan on active market\n"
            "• Ctrl + B: Jump to Backtest Lab\n"
            "• Ctrl + Shift + K: Emergency Kill Switch\n"
            "• Click any asset row: View plain-English explanation & chart\n"
            "• Double-click open position: Close holding"
        )

    def _open_signals_guide(self):
        messagebox.showinfo(
            "What Do Bot Signals Mean?",
            "▲▲ Strong Buy: Strong upward trend with safety filters confirmed.\n\n"
            "▲ Buy: Positive upward momentum detected.\n\n"
            "● Wait / Hold: No clear trend; standing aside protects your money.\n\n"
            "▼ Sell / ▼▼ Strong Sell: Upward trend weakening; exit or avoid buying."
        )

    def _report_problem(self):
        diag = (
            f"=== Universal Algo-Trader Diagnostics ===\n"
            f"Platform: {sys.platform} | Python: {sys.version.split(' ')[0]}\n"
            f"Market: {self.engine.market_preset} | Broker: {self.engine.mode}\n"
            f"Strategy: {self.engine.active_strategy.name} | Equity: {self.engine.currency}{self.engine.current_equity:,.2f}\n"
            f"Halted: {self.engine.risk_halted} ({self.engine.halt_reason})\n"
        )
        self.clipboard_clear()
        self.clipboard_append(diag)
        messagebox.showinfo("Copied", "Non-sensitive diagnostic report copied to clipboard.")

    def _open_disclaimer(self):
        messagebox.showinfo(
            "Educational & Safety Disclaimer",
            "1. Universal Algo-Trader is built for educational and simulation use.\n"
            "2. Past backtested results do not guarantee future performance.\n"
            "3. The app always launches in Paper Trading Mode with virtual money."
        )

    def _toggle_colorblind_mode(self, new_val: bool = None):
        if new_val is not None:
            self.var_cb_mode.set(new_val)
        ACTIVE_THEME.colorblind_mode = self.var_cb_mode.get()
        self.ui_settings["colorblind_mode"] = ACTIVE_THEME.colorblind_mode
        save_ui_settings(self.ui_settings)
        self._process_ui_update()
        self.toast_mgr.show("Palette Updated", f"Colorblind-safe mode {'ON' if ACTIVE_THEME.colorblind_mode else 'OFF'}.", "INFO")

    def _on_close(self):
        self.ui_settings["window_geometry"] = _sanitize_geometry(self.geometry())
        self.ui_settings["user_mode"] = self.var_user_mode.get()
        self.ui_settings["active_preset"] = self.var_preset.get()
        self.ui_settings["selected_market"] = self.var_market.get()
        self.ui_settings["colorblind_mode"] = self.var_cb_mode.get()
        if hasattr(self, "checklist_card"):
            self.ui_settings["checklist"] = self.checklist_card.state
        save_ui_settings(self.ui_settings)
        LiveMarketService.get_instance().stop()
        self.engine.stop()
        self.destroy()


def main():
    if "--smoke-test" in sys.argv:
        app = TradingBotGUI()
        app.update()
        LiveMarketService.get_instance().stop()
        app.engine.stop()
        app.destroy()
        sys.exit(0)
    app = TradingBotGUI()
    app.mainloop()


if __name__ == "__main__":
    main()
