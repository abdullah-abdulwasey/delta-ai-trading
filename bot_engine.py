import os
import time
import threading
from datetime import datetime
from typing import Dict, Any, Optional, List, Tuple
import pandas as pd
import yfinance as yf
from risk.risk_manager import RiskManager
from risk.position_sizer import PositionSizer, SizingResult
from risk.exit_manager import ExitManager, PositionExitState
from execution.order_manager import OrderManager, OrderRecord
from execution.markets import (
    MARKET_PRESETS,
    is_broker_compatible,
    suggest_broker_for_market,
    validate_market_broker_pair
)
from execution.broker_factory import get_broker, SimulationBroker
from strategies.registry import get_strategy, list_strategies, get_strategy_class
from strategies.base import SIGNAL_LABELS, SIGNAL_COLORS
from strategies.filters import FilterPipeline
from strategies.settings_manager import load_strategy_settings, save_strategy_settings

def get_recommended_interval(timeframe: str) -> int:
    """Returns recommended minimum scan interval in seconds for candle timeframe."""
    tf = (timeframe or "1d").lower()
    if tf == "1d":
        return 300  # 5 minutes for daily candles
    elif tf == "1h":
        return 60   # 1 minute for hourly candles
    elif tf == "15m":
        return 30   # 30 seconds for 15-minute candles
    elif tf == "5m":
        return 15   # 15 seconds for 5-minute candles
    return 60

class SimulatedPosition:
    def __init__(self, symbol, qty, avg_entry_price, current_price=None, currency="$"):
        self.symbol = symbol
        self.qty = str(qty)
        self.currency = currency
        self.avg_entry_price = str(avg_entry_price)
        self.current_price = str(current_price if current_price is not None else avg_entry_price)
        self.market_value = str(float(qty) * float(self.current_price))
        pl = (float(self.current_price) - float(avg_entry_price)) * float(qty)
        self.unrealized_pl = str(pl)
        cost_basis = float(avg_entry_price) * float(qty)
        self.unrealized_plpc = str((pl / cost_basis) if cost_basis > 0 else 0.0)

class BotEngine:
    def __init__(self, market_preset="US_STOCKS", symbols=None, fast_period=10, slow_period=30,
                 max_drawdown_pct=5.0, max_position_size_pct=5.0,
                 interval_seconds=60, timeframe="1d", mode="simulation",
                 api_key=None, secret_key=None, on_update=None, on_timer=None):
        self.market_preset = market_preset if market_preset in MARKET_PRESETS else "US_STOCKS"
        preset_info = MARKET_PRESETS[self.market_preset]
        self.currency = preset_info.get("currency", "$")
        self.symbols = [s.upper() for s in (symbols or preset_info["symbols"])]
        self.selected_symbol = self.symbols[0]

        self.fast_period = fast_period
        self.slow_period = slow_period
        self.max_drawdown_pct = max_drawdown_pct
        self.max_position_size_pct = max_position_size_pct
        self.timeframe = timeframe  # "1d", "1h", "15m", "5m"
        self.mode = mode            # "simulation", "alpaca", "zerodha", "binance"
        self.api_key = api_key
        self.secret_key = secret_key
        self.on_update = on_update
        self.on_timer = on_timer

        # Validate market/broker compatibility on startup
        if not is_broker_compatible(self.market_preset, self.mode):
            self.mode = suggest_broker_for_market(self.market_preset)

        # Adaptive interval enforcement
        rec_min = get_recommended_interval(self.timeframe)
        self.interval_seconds = max(interval_seconds, rec_min if self.timeframe == "1d" else 10)

        # Threading lock
        self.is_running = False
        self._stop_event = threading.Event()
        self._thread = None
        self._lock = threading.RLock()
        self.data_version = 0

        # Dedicated broker account key
        self.active_broker_key = self._get_broker_key()

        # Risk Management (per-broker persisted state)
        self.risk_manager = RiskManager(
            max_drawdown_pct=self.max_drawdown_pct,
            max_position_size_pct=self.max_position_size_pct,
            active_broker_id=self.active_broker_key
        )

        # Strategy Engine & Composable Filters (Single Source of Truth)
        self.strategy_settings = load_strategy_settings()
        self.active_strategy_id = self.strategy_settings.get("active_strategy", "sma_crossover")
        strat_params = dict(self.strategy_settings.get("strategy_params", {}).get(self.active_strategy_id, {}))
        if self.active_strategy_id == "sma_crossover":
            if fast_period:
                strat_params["fast_period"] = int(fast_period)
            if slow_period:
                strat_params["slow_period"] = int(slow_period)
        self.active_strategy = get_strategy(self.active_strategy_id, **strat_params)

        self.filter_pipeline = FilterPipeline()
        self.filter_pipeline.configure(self.strategy_settings.get("filters", {}))
        self.regime_status = "Regime: unknown"

        # Broker Adapter
        self.broker = get_broker(
            market_type=self.market_preset,
            broker_type=self.mode,
            api_key=self.api_key,
            secret_key=self.secret_key
        )

        # Phase 3 Execution & Sizing Engines
        self.is_live_trading_enabled = False  # Off by default on every startup/restart
        self.is_first_live_session = True
        self.position_sizer = PositionSizer(
            risk_per_trade_pct=1.0,
            atr_multiplier=2.0,
            r_multiple=2.0,
            max_position_size_pct=self.max_position_size_pct,
            max_open_positions=10,
            max_total_exposure_pct=100.0,
            max_sector_exposure_pct=30.0
        )
        self.exit_manager = ExitManager(trailing_multiplier=2.0)
        self.order_manager = OrderManager(
            broker_adapter=self.broker,
            market_preset=self.market_preset,
            mode=self.mode
        )

        # Multi-stock local tracking
        self.sim_cash = 100000.0 if self.currency == "$" else 1000000.0  # ₹10 Lakh for INR
        self.sim_positions = {}
        # Restore open positions from persisted exit manager
        for sym, pos in self.exit_manager.positions.items():
            self.sim_positions[sym] = {
                "qty": pos.qty,
                "avg_cost": pos.entry_price,
                "stop_loss": pos.current_stop,
                "take_profit": pos.take_profit
            }

        self.stock_stats = {}
        self.historical_dfs = {}
        self.market_snapshots: Dict[str, Dict[str, Any]] = {}

        # UI state snapshot
        self.last_run_time = None
        self.next_run_in = 0
        self.market_open = True
        self.clock_info = {}
        self.current_step_index = 0
        self.step_descriptions = [
            ("1. Market Clock", "Ready"),
            ("2. Risk & Capital", "Ready"),
            ("3. Batch Ingestion", "Ready"),
            ("4. Multi-Scan", "Ready"),
            ("5. Order Routing", "Ready")
        ]
        self.current_equity = self.sim_cash
        self.peak_equity = self.risk_manager.peak_portfolio_value
        if self.peak_equity <= 0:
            self.peak_equity = self.sim_cash
            self.risk_manager.update_peak(self.sim_cash, self.active_broker_key)

        self.current_drawdown_pct = 0.0
        self.risk_halted = self.risk_manager.trading_halted
        self.halt_reason = self.risk_manager.halt_reason
        self.trade_history = []
        self.logs = []
        self._last_log = None
        self._alert_cooldowns: Dict[str, float] = {}
        self._last_alert_msg: Optional[str] = None
        self._last_alert_category: Optional[str] = None

    def _get_broker_key(self) -> str:
        """Constructs an isolated broker identifier to prevent cross-account peak contamination."""
        b = (self.mode or "simulation").lower()
        if b == "simulation":
            return f"simulation_{self.market_preset}"
        return f"{b}_account"

    def reset_peak(self, new_peak: Optional[float] = None) -> float:
        """Resets peak equity for the current broker account and unhalts trading."""
        with self._lock:
            old_peak = self.peak_equity
            target_equity = new_peak if new_peak is not None else self.current_equity
            self.risk_manager.reset_peak(self.active_broker_key, target_equity)
            self.peak_equity = target_equity
            self.current_drawdown_pct = 0.0
            self.risk_halted = False
            self.halt_reason = ""
            self.step_descriptions[1] = ("2. Risk & Capital", f"OK (Peak Reset: {self.currency}{target_equity:,.2f})")
            if self.step_descriptions[4][1] == "Blocked by Risk":
                self.step_descriptions[4] = ("5. Order Routing", "Ready")

        self.log(
            f"[AUDIT] Peak equity manually reset for account '{self.active_broker_key}' from {self.currency}{old_peak:,.2f} to {self.currency}{target_equity:,.2f}. Circuit breaker cleared.",
            "SUCCESS"
        )
        self._notify_ui()
        return target_equity

    def set_market(self, market_preset: str, trigger_scan: bool = True):
        if market_preset in MARKET_PRESETS:
            with self._lock:
                # Save snapshot of current market before switching
                if self.stock_stats or self.historical_dfs:
                    self.market_snapshots[self.market_preset] = {
                        "stock_stats": dict(self.stock_stats),
                        "historical_dfs": dict(self.historical_dfs),
                        "regime_status": self.regime_status,
                        "last_run_time": self.last_run_time,
                    }

                self.market_preset = market_preset
                preset_info = MARKET_PRESETS[market_preset]
                self.currency = preset_info.get("currency", "$")
                self.symbols = [s.upper() for s in preset_info["symbols"]]
                self.selected_symbol = self.symbols[0]

                # Restore snapshot if already cached, else clear
                snap = self.market_snapshots.get(market_preset)
                if snap:
                    self.stock_stats = dict(snap.get("stock_stats", {}))
                    self.historical_dfs = dict(snap.get("historical_dfs", {}))
                    self.regime_status = snap.get("regime_status", "Regime: Ready")
                else:
                    self.stock_stats.clear()
                    self.historical_dfs.clear()

                # Check compatibility with current mode
                if not is_broker_compatible(self.market_preset, self.mode):
                    new_mode = suggest_broker_for_market(self.market_preset)
                    self.log(
                        f"[MARKET AUTO-SUGGEST] '{self.mode.upper()}' does not support {preset_info['name']}. "
                        f"Auto-switched broker to '{new_mode.upper()}'.",
                        "WARNING"
                    )
                    self.mode = new_mode

                self.active_broker_key = self._get_broker_key()
                self.risk_manager.set_active_broker(self.active_broker_key)

                self.broker = get_broker(
                    market_type=self.market_preset,
                    broker_type=self.mode,
                    api_key=self.api_key,
                    secret_key=self.secret_key
                )

                # Reset cash base for different currencies in simulation
                if self.mode == "simulation":
                    self.sim_cash = 1000000.0 if self.currency == "₹" else 100000.0
                    self.sim_positions.clear()
                    for pos_sym in list(self.exit_manager.positions.keys()):
                        if pos_sym not in self.symbols:
                            self.exit_manager.remove_position(pos_sym)
                        else:
                            pos_obj = self.exit_manager.positions[pos_sym]
                            self.sim_positions[pos_sym] = {
                                "qty": pos_obj.qty,
                                "avg_cost": pos_obj.entry_price,
                                "stop_loss": pos_obj.current_stop,
                                "take_profit": pos_obj.take_profit
                            }
                    self._recalc_sim_equity()

                # Load broker-specific peak
                stored_peak = self.risk_manager.peak_portfolio_value
                if stored_peak <= 0:
                    self.risk_manager.update_peak(self.current_equity, self.active_broker_key)
                    self.peak_equity = self.current_equity
                else:
                    self.peak_equity = stored_peak

                self.risk_halted = self.risk_manager.trading_halted
                self.halt_reason = self.risk_manager.halt_reason

            self.log(f"Market switched to {preset_info['name']} ({len(self.symbols)} assets). Broker: {self.mode.upper()}", "SUCCESS")
            self.data_version += 1
            if trigger_scan:
                self.trigger_single_cycle()
            else:
                self._notify_ui()

    def set_selected_symbol(self, symbol: str):
        sym = symbol.upper()
        if sym in self.symbols or sym in self.stock_stats:
            self.selected_symbol = sym
            self.data_version += 1
            self._notify_ui()

    def set_strategy(self, strategy_id: str, params: Optional[Dict[str, Any]] = None):
        """Switches the active quantitative strategy and reloads parameters."""
        with self._lock:
            self.active_strategy_id = (strategy_id or "sma_crossover").lower()
            if params is None:
                params = self.strategy_settings.get("strategy_params", {}).get(self.active_strategy_id, {})
            self.active_strategy = get_strategy(self.active_strategy_id, **params)
            self.strategy_settings["active_strategy"] = self.active_strategy_id
            if "strategy_params" not in self.strategy_settings:
                self.strategy_settings["strategy_params"] = {}
            self.strategy_settings["strategy_params"][self.active_strategy_id] = self.active_strategy.params
            save_strategy_settings(self.strategy_settings)

            # Sync legacy parameters if SMA
            if self.active_strategy_id == "sma_crossover":
                self.fast_period = self.active_strategy.params.get("fast_period", self.fast_period)
                self.slow_period = self.active_strategy.params.get("slow_period", self.slow_period)

        self.log(f"Switched active strategy to '{self.active_strategy.name}'", "INFO")
        self.trigger_single_cycle()

    def update_strategy_params(self, strategy_id: str, params: Dict[str, Any]):
        """Validates and persists updated strategy parameters."""
        with self._lock:
            cls = get_strategy_class(strategy_id)
            validated = cls.validate_params(params)
            if "strategy_params" not in self.strategy_settings:
                self.strategy_settings["strategy_params"] = {}
            self.strategy_settings["strategy_params"][strategy_id] = validated
            save_strategy_settings(self.strategy_settings)

            if strategy_id == self.active_strategy_id:
                self.active_strategy = get_strategy(strategy_id, **validated)
                if strategy_id == "sma_crossover":
                    self.fast_period = validated.get("fast_period", self.fast_period)
                    self.slow_period = validated.get("slow_period", self.slow_period)

        self.log(f"Updated parameters for strategy '{cls.name}'", "INFO")
        self.trigger_single_cycle()

    def update_filters(self, filters_config: Dict[str, Any]):
        """Configures composable signal filters (ADX, Volume, ATR, Market Regime)."""
        with self._lock:
            self.filter_pipeline.configure(filters_config)
            self.strategy_settings["filters"] = filters_config
            save_strategy_settings(self.strategy_settings)

        self.log("Updated signal filter pipeline configuration.", "INFO")
        self.trigger_single_cycle()

    def preview_selected_asset(self, symbol: Optional[str] = None):
        """Immediately recomputes technical markers on selected asset without waiting for a full cycle."""
        target = (symbol or self.selected_symbol).upper()
        with self._lock:
            df = self.historical_dfs.get(target)
            if df is not None and len(df) >= self.active_strategy.warmup_bars:
                # Strip previous indicator columns to run clean
                base_cols = [c for c in ["Open", "High", "Low", "Close", "Volume"] if c in df.columns]
                clean_df = df[base_cols].copy()
                analyzed = self.active_strategy.generate(clean_df)
                self.historical_dfs[target] = analyzed
                
                latest = analyzed.iloc[-1]
                sig = int(latest.get("signal", 0))
                self.stock_stats[target] = {
                    "price": float(latest["Close"]),
                    "signal": sig,
                    "signal_label": SIGNAL_LABELS.get(sig, "HOLD"),
                    "confidence": float(latest.get("confidence", 50.0)),
                    "reason": str(latest.get("reason", "Hold")),
                    "fast": float(latest.get("fast_sma", latest.get("fast_ema", latest["Close"]))),
                    "slow": float(latest.get("slow_sma", latest.get("slow_ema", latest["Close"]))),
                    "spread": float(latest.get("spread", 0.0))
                }
                self.data_version += 1
        self.log(f"Preview recomputed for {target} with '{self.active_strategy.name}'", "SUCCESS")
        self._notify_ui()

    def set_mode(self, mode: str, api_key: Optional[str] = None, secret_key: Optional[str] = None) -> Tuple[bool, str]:
        # Validate market/broker pair
        is_ok, msg = validate_market_broker_pair(self.market_preset, mode)
        if not is_ok:
            self.log(f"[BROKER MISMATCH] {msg}", "DANGER")
            return False, msg

        with self._lock:
            self.mode = mode
            if api_key:
                self.api_key = api_key
            if secret_key:
                self.secret_key = secret_key

            self.active_broker_key = self._get_broker_key()
            self.risk_manager.set_active_broker(self.active_broker_key)

            self.broker = get_broker(
                market_type=self.market_preset,
                broker_type=self.mode,
                api_key=self.api_key,
                secret_key=self.secret_key
            )

            self.order_manager = OrderManager(
                broker_adapter=self.broker,
                market_preset=self.market_preset,
                mode=self.mode
            )
            # Safe default: live trading is always off when switching brokers
            self.is_live_trading_enabled = False

            # Sync broker equity
            try:
                acc = self.broker.get_account()
                self.current_equity = float(acc.get("equity", self.current_equity))
            except Exception:
                pass

            stored_peak = self.risk_manager.peak_portfolio_value
            if stored_peak <= 0:
                self.risk_manager.update_peak(self.current_equity, self.active_broker_key)
                self.peak_equity = self.current_equity
            else:
                self.peak_equity = stored_peak

            self.risk_halted = self.risk_manager.trading_halted
            self.halt_reason = self.risk_manager.halt_reason

        self.log(f"Switched broker engine to {self.mode.upper()} (Account Key: {self.active_broker_key})", "INFO")
        self._notify_ui()
        return True, "Broker connected successfully."

    def update_config(self, fast_period=None, slow_period=None,
                      max_drawdown=None, max_position=None, interval=None, timeframe=None):
        msg = None
        with self._lock:
            if fast_period is not None:
                self.fast_period = int(fast_period)
            if slow_period is not None:
                self.slow_period = int(slow_period)
            if max_drawdown is not None:
                self.max_drawdown_pct = float(max_drawdown)
                self.risk_manager.max_drawdown_pct = self.max_drawdown_pct
            if max_position is not None:
                self.max_position_size_pct = float(max_position)
                self.risk_manager.max_position_size_pct = self.max_position_size_pct

            if timeframe is not None and timeframe != self.timeframe:
                self.timeframe = timeframe
                rec_interval = get_recommended_interval(self.timeframe)
                if interval is None and self.interval_seconds < rec_interval and self.timeframe == "1d":
                    self.interval_seconds = rec_interval
                    msg = f"Timeframe set to {self.timeframe}. Adapted scan interval to {self.interval_seconds}s for daily candles."
                else:
                    msg = f"Timeframe updated to {self.timeframe}"

            if interval is not None:
                chosen_interval = int(interval)
                min_safe = 15 if self.timeframe == "1d" else 5
                self.interval_seconds = max(chosen_interval, min_safe)

        if msg:
            self.log(msg, "INFO")
        self._notify_ui()

    def log(self, message: str, category: str = "INFO"):
        """
        Thread-safe logger with deduplication, count badges ('x12'),
        and rate-limiting on repeated danger/warning alerts.
        DANGER alerts are always logged immediately on first occurrence or state change.
        """
        now = time.time()
        # Rate-limit identical alerts within 30 seconds only if state has NOT changed
        if category in ["DANGER", "WARNING"]:
            is_state_change = (message != self._last_alert_msg or category != self._last_alert_category)
            if not is_state_change:
                last_alert_time = self._alert_cooldowns.get(message, 0.0)
                if now - last_alert_time < 30.0:
                    # Dedupe in recent log line
                    if self._last_log and self._last_log.get("raw_message") == message:
                        self._last_log["count"] += 1
                        with self._lock:
                            if self.logs:
                                self.logs[-1]["count"] = self._last_log["count"]
                                self.logs[-1]["message"] = f"{message} [x{self._last_log['count']}]"
                        self._notify_ui()
                    return
            self._last_alert_msg = message
            self._last_alert_category = category
            self._alert_cooldowns[message] = now

        timestamp = datetime.now().strftime("%H:%M:%S")

        with self._lock:
            # Check for identical duplicate of previous message
            if self._last_log and self._last_log.get("raw_message") == message and self._last_log.get("category") == category:
                self._last_log["count"] += 1
                if self.logs:
                    self.logs[-1]["count"] = self._last_log["count"]
                    self.logs[-1]["message"] = f"{message} [x{self._last_log['count']}]"
                    self.logs[-1]["timestamp"] = timestamp
            else:
                entry = {
                    "timestamp": timestamp,
                    "category": category,
                    "message": message,
                    "raw_message": message,
                    "count": 1
                }
                self._last_log = entry
                self.logs.append(entry)
                if len(self.logs) > 500:
                    self.logs.pop(0)

        self._notify_ui()

    def export_logs(self, filepath: Optional[str] = None) -> str:
        """Exports all recorded activity logs to a text file."""
        if not filepath:
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            filepath = f"logs_export_{ts}.txt"
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(f"=== Universal Algo-Trader Logs Export ({datetime.now().isoformat()}) ===\n")
            f.write(f"Market: {self.market_preset} | Broker: {self.mode.upper()} | Timeframe: {self.timeframe}\n\n")
            with self._lock:
                for entry in self.logs:
                    f.write(f"[{entry['timestamp']}] [{entry['category']:7s}] {entry['message']}\n")
        return filepath

    def _notify_ui(self):
        if self.on_update:
            try:
                self.on_update()
            except Exception:
                pass

    def _notify_timer(self):
        if self.on_timer:
            try:
                self.on_timer()
            except Exception:
                pass

    def start(self):
        with self._lock:
            if self.is_running:
                return
            self.is_running = True
            self._stop_event.clear()
            self._thread = threading.Thread(target=self._run_loop, daemon=True)
            self._thread.start()

        self.log(f"Bot loop started. Scanning {len(self.symbols)} assets in {self.market_preset} (Interval: {self.interval_seconds}s).", "SUCCESS")
        self._notify_ui()

    def stop(self):
        with self._lock:
            if not self.is_running:
                return
            self.is_running = False
            self._stop_event.set()

        self.log("Bot loop stopped.", "WARNING")
        self._notify_ui()

    def trigger_single_cycle(self):
        threading.Thread(target=self.execute_cycle, daemon=True).start()

    def force_test_buy(self, symbol=None):
        target = (symbol or self.selected_symbol).upper()
        def _worker():
            self.log(f"[MANUAL] Force BUY requested for {target}...", "SIGNAL")
            stats = self.stock_stats.get(target)
            price = stats["price"] if (stats and stats["price"] > 0) else 100.0
            qty = self.risk_manager.calculate_position_size(self.current_equity, price)
            if qty <= 0:
                qty = 1
            self._execute_buy(target, qty, price)
            self._notify_ui()
        threading.Thread(target=_worker, daemon=True).start()

    def force_test_sell(self, symbol=None):
        target = (symbol or self.selected_symbol).upper()
        def _worker():
            self.log(f"[MANUAL] Force SELL requested for {target}...", "DANGER")
            self._liquidate_single(target)
            self._notify_ui()
        threading.Thread(target=_worker, daemon=True).start()

    def place_manual_order(
        self,
        symbol: str,
        side: str,
        qty: float,
        price: float,
        order_type: str = "MARKET",
        tp_pct: float = 5.0,
        sl_pct: float = 3.0
    ) -> Tuple[bool, str]:
        """Executes a user-specified manual order from the Live Terminal desk."""
        target = (symbol or self.selected_symbol).upper().strip()
        side_u = (side or "BUY").upper().strip()
        if qty <= 0 or price <= 0:
            return False, "Quantity and price must be positive numbers."

        with self._lock:
            if side_u == "BUY":
                cost = qty * price
                if self.mode == "simulation" and cost > self.sim_cash:
                    return False, f"Insufficient simulation cash ({self.currency}{self.sim_cash:,.2f}) for {self.currency}{cost:,.2f} order."

                sl_price = price * (1.0 - max(sl_pct, 0.1) / 100.0)
                tp_price = price * (1.0 + max(tp_pct, 0.1) / 100.0)

                ok, order_rec = self.order_manager.submit_order(
                    symbol=target,
                    side="BUY",
                    qty=qty,
                    price=price,
                    stop_loss=sl_price,
                    take_profit=tp_price,
                    reason=f"Live Terminal {order_type} Order",
                    clock_info=self.clock_info
                )
                if not ok:
                    return False, f"Order rejected: {order_rec.reason}"

                fill_p = order_rec.avg_fill_price if order_rec.avg_fill_price > 0 else price
                self.exit_manager.register_entry(
                    symbol=target,
                    side="BUY",
                    qty=qty,
                    entry_price=fill_p,
                    initial_stop=sl_price,
                    take_profit=tp_price,
                    atr_stop_distance=abs(fill_p - sl_price),
                    client_order_id=order_rec.client_order_id
                )

                self.sim_cash -= (qty * fill_p)
                if target in self.sim_positions:
                    old_q = self.sim_positions[target]["qty"]
                    old_c = self.sim_positions[target]["avg_cost"]
                    new_q = old_q + qty
                    new_c = ((old_q * old_c) + (qty * fill_p)) / new_q if new_q > 0 else fill_p
                    self.sim_positions[target]["qty"] = new_q
                    self.sim_positions[target]["avg_cost"] = new_c
                    self.sim_positions[target]["stop_loss"] = sl_price
                    self.sim_positions[target]["take_profit"] = tp_price
                else:
                    self.sim_positions[target] = {
                        "qty": qty,
                        "avg_cost": fill_p,
                        "stop_loss": sl_price,
                        "take_profit": tp_price
                    }

                self.stock_stats.setdefault(target, {})["price"] = fill_p
                self._recalc_sim_equity()
                self.trade_history.insert(0, {
                    "time": datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"),
                    "symbol": target,
                    "side": "BUY",
                    "qty": qty,
                    "price": fill_p,
                    "status": order_rec.status,
                    "id": order_rec.client_order_id[:12],
                    "reason": f"Manual {order_type}"
                })
                msg = f"BUY {qty:g} {target} @ {self.currency}{fill_p:,.2f} (SL: {self.currency}{sl_price:,.2f}, TP: {self.currency}{tp_price:,.2f})"
                self.log(msg, "SUCCESS")
                self._notify_ui()
                return True, msg
            else:
                if target not in self.sim_positions and target not in self.exit_manager.get_all_positions():
                    return False, f"No open holding found for {target} to sell."
                self.stock_stats.setdefault(target, {})["price"] = price
                self._liquidate_single(target, reason=f"Manual {order_type} Sell")
                self._notify_ui()
                return True, f"Closed {target} position @ {self.currency}{price:,.2f}"

    @property
    def is_paper_trading(self) -> bool:
        """Paper mode is active if simulation sandbox or live trading is not explicitly unlocked."""
        if self.mode.lower() in ["simulation", "sandbox"]:
            return True
        return not self.is_live_trading_enabled

    @property
    def total_open_risk(self) -> float:
        prices = {sym: stats.get("price", 0.0) for sym, stats in self.stock_stats.items()}
        return self.exit_manager.get_total_open_risk(prices)

    @property
    def today_pnl(self) -> float:
        state = self.risk_manager.get_broker_state(self.active_broker_key)
        sod = state.get("start_of_day_equity", self.current_equity)
        return self.current_equity - sod

    @property
    def win_rate_pct(self) -> float:
        closed = [t for t in self.trade_history if t.get("side") == "SELL" and "pnl" in t]
        if not closed:
            return 0.0
        wins = sum(1 for t in closed if float(t.get("pnl", 0.0)) > 0)
        return (wins / len(closed)) * 100.0

    def enable_live_trading(self, confirmation: str) -> Tuple[bool, str]:
        """Enables real money order routing upon explicit typed confirmation."""
        if confirmation.strip() != "ENABLE LIVE":
            return False, "Confirmation mismatch: You must type exact string 'ENABLE LIVE' to proceed."

        with self._lock:
            self.is_live_trading_enabled = True
            if self.is_first_live_session:
                # Conservative sizing for initial live session
                self.position_sizer.risk_per_trade_pct = min(self.position_sizer.risk_per_trade_pct, 0.5)
                self.position_sizer.max_position_size_pct = min(self.position_sizer.max_position_size_pct, 5.0)

        self.log("[AUDIT] ⚠️ LIVE TRADING ENABLED: Real money routing activated with operator confirmation.", "DANGER")
        self._notify_ui()
        return True, "Live trading enabled. Initial session risk caps active."

    def disable_live_trading(self) -> str:
        """Returns bot safely to paper/simulation sandbox."""
        with self._lock:
            self.is_live_trading_enabled = False
        self.log("[AUDIT] 🛡️ Switched to PAPER / SIMULATION mode.", "INFO")
        self._notify_ui()
        return "Switched to Paper mode"

    def emergency_kill_switch(self):
        """
        Kill Switch: Cancels open orders, flattens all open positions,
        halts order routing, and logs an [AUDIT] entry.
        """
        def _worker():
            self.log("[AUDIT] 🚨 EMERGENCY KILL SWITCH INITIATED: Flattening all positions and halting routing...", "DANGER")
            targets = list(self.sim_positions.keys())
            for sym in targets:
                self._liquidate_single(sym, reason="Emergency Kill Switch")
            
            halt_reason = self.risk_manager.emergency_flatten_and_halt(
                broker_id=self.active_broker_key,
                reason="Operator Kill Switch activated"
            )
            self.log(f"[AUDIT] 🚨 KILL SWITCH COMPLETE: All positions flattened. {halt_reason}", "DANGER")
            self._notify_ui()

        threading.Thread(target=_worker, daemon=True).start()

    def emergency_liquidate_all(self):
        """Alias for emergency kill switch."""
        self.emergency_kill_switch()

    def close_position_manual(self, symbol: str):
        """Immediately closes an individual open position manually via UI."""
        sym = symbol.upper()
        self.log(f"[MANUAL] Operator requested immediate close for {sym}.", "INFO")
        self._liquidate_single(sym, reason="Manual Close via UI")
        self._notify_ui()

    def _liquidate_single(self, symbol, reason="Strategy Exit"):
        price = self.stock_stats.get(symbol, {}).get("price", 0.0)
        if isinstance(self.broker, SimulationBroker) or self.is_paper_trading:
            if symbol in self.sim_positions and self.sim_positions[symbol]["qty"] > 0:
                item = self.sim_positions[symbol]
                qty = item["qty"]
                cost = item["avg_cost"]
                curr_price = price if price > 0 else cost
                proceeds = qty * curr_price
                pl = proceeds - (qty * cost)
                pl_pct = (pl / (qty * cost) * 100) if cost > 0 else 0.0

                self.sim_cash += proceeds
                del self.sim_positions[symbol]
                self.exit_manager.remove_position(symbol)
                self.risk_manager.record_trade_result(pl, self.active_broker_key)
                self._recalc_sim_equity()

                self.trade_history.insert(0, {
                    "time": datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"),
                    "symbol": symbol,
                    "side": "SELL",
                    "qty": qty,
                    "price": curr_price,
                    "pnl": pl,
                    "pnl_pct": pl_pct,
                    "status": f"FILLED ({self.currency}{pl:+,.1f})",
                    "id": f"SIM-{len(self.trade_history)+1:03d}",
                    "reason": reason
                })
                self.log(f"SELL filled: {qty:g} {symbol} @ {self.currency}{curr_price:.2f} ({reason}). P&L: {self.currency}{pl:+,.2f} ({pl_pct:+.2f}%)", "SUCCESS" if pl >= 0 else "DANGER")
        else:
            try:
                res = self.broker.close_position(symbol)
                self.exit_manager.remove_position(symbol)
                self.sim_positions.pop(symbol, None)
                self.trade_history.insert(0, {
                    "time": datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"),
                    "symbol": symbol,
                    "side": "SELL",
                    "qty": 0,
                    "price": price,
                    "status": res.get("status", "CLOSED"),
                    "id": str(res.get("id", "LIVE"))[:8],
                    "reason": reason
                })
                self.log(f"Broker closed position for {symbol} ({reason}).", "SUCCESS")
            except Exception as e:
                self.log(f"Broker sell error on {symbol}: {e}", "DANGER")

    def _recalc_sim_equity(self):
        holdings_val = 0.0
        for sym, item in self.sim_positions.items():
            p = self.stock_stats.get(sym, {}).get("price", item["avg_cost"])
            holdings_val += item["qty"] * p
        self.current_equity = self.sim_cash + holdings_val

    def _run_loop(self):
        while not self._stop_event.is_set():
            try:
                self.execute_cycle()
            except Exception as e:
                self.log(f"Loop error: {e}", "DANGER")

            remaining = self.interval_seconds
            while remaining > 0 and not self._stop_event.is_set():
                self.next_run_in = remaining
                self._notify_timer()
                time.sleep(1)
                remaining -= 1

            self.next_run_in = 0
            self._notify_timer()

    def execute_cycle(self):
        """
        Executes a complete 5-step analysis and routing cycle.
        CRITICAL ARCHITECTURE:
        Halted state allows Step 3 (Ingestion) and Step 4 (Multi-Scan & Charting) to continue
        in read-only mode so market awareness is never lost. Only Step 5 (Order Routing) is blocked.
        """
        now_str = datetime.now().strftime("%H:%M:%S")
        self.last_run_time = now_str
        self.log(f"--- Scan Cycle [{now_str}] for {self.market_preset} ({self.timeframe}) ---", "INFO")

        # STEP 1: Market Hours & Real Broker Clock Check
        self.current_step_index = 1
        self.step_descriptions[0] = ("1. Market Clock", "Checking...")
        self._notify_ui()

        self.clock_info = self.broker.get_clock()
        self.market_open = self.clock_info.get("is_open", True)
        desc = self.clock_info.get("description", "Open")
        next_event = self.clock_info.get("next_close") if self.market_open else self.clock_info.get("next_open", "")

        status_text = f"{'OPEN' if self.market_open else 'CLOSED'} ({next_event[:20]})"
        self.step_descriptions[0] = ("1. Market Clock", status_text)

        # STEP 2: Risk Limits & Capital State (strictly per active broker account)
        self.current_step_index = 2
        self.step_descriptions[1] = ("2. Risk & Capital", "Evaluating...")
        self._notify_ui()

        if self.mode != "simulation":
            try:
                acc = self.broker.get_account()
                self.current_equity = float(acc.get("equity", self.current_equity))
            except Exception:
                self._recalc_sim_equity()
        else:
            self._recalc_sim_equity()

        # Update per-broker peak and check halt condition
        self.risk_manager.update_peak(self.current_equity, self.active_broker_key)
        self.peak_equity = self.risk_manager.peak_portfolio_value
        if self.peak_equity > 0:
            self.current_drawdown_pct = ((self.peak_equity - self.current_equity) / self.peak_equity) * 100.0
        else:
            self.current_drawdown_pct = 0.0

        if self.risk_manager.is_trading_halted(self.current_equity, self.active_broker_key):
            self.risk_halted = True
            self.halt_reason = self.risk_manager.get_halt_reason(self.active_broker_key)
            self.step_descriptions[1] = ("2. Risk & Capital", f"HALTED ({self.current_drawdown_pct:.2f}% DD)")
            self.log(f"[2/5] Risk Circuit Breaker: Trading HALTED ({self.current_drawdown_pct:.2f}% DD). Read-only mode.", "DANGER")
        else:
            self.risk_halted = False
            self.halt_reason = ""
            self.step_descriptions[1] = ("2. Risk & Capital", f"OK (DD: {self.current_drawdown_pct:.2f}%)")

        # STEP 3: Batch Market Data Ingestion (Always runs even if halted, to support charts & scanner)
        self.current_step_index = 3
        self.step_descriptions[2] = ("3. Batch Ingestion", f"Fetching {len(self.symbols)} assets...")
        self._notify_ui()

        try:
            period = "5d" if self.timeframe in ["5m", "15m"] else ("1mo" if self.timeframe == "1h" else "1y")
            batch_df = yf.download(self.symbols, period=period, interval=self.timeframe, progress=False, group_by='ticker')

            if batch_df is None or batch_df.empty:
                raise ValueError("No data returned for batch request.")

            self.step_descriptions[2] = ("3. Batch Ingestion", f"Updated {len(self.symbols)} Assets")
            self.log(f"[3/5] Batch ingested candles for {len(self.symbols)} assets in {self.timeframe}.", "INFO")
        except Exception as e:
            self.step_descriptions[2] = ("3. Batch Ingestion", "Fetch Error")
            self.log(f"Batch download error: {e}", "DANGER")
            self.current_step_index = 0
            self._notify_ui()
            return

        # STEP 4: Technical Analysis & Signals across all assets (Read-only scanning & charting active)
        self.current_step_index = 4
        self.step_descriptions[3] = ("4. Multi-Scan", f"Analyzing with {self.active_strategy.name[:14]}...")
        self._notify_ui()

        buy_candidates = []
        sell_candidates = []
        parsed_count = 0

        def _extract_sym_df(sym_key: str):
            if len(self.symbols) == 1 and not isinstance(batch_df.columns, pd.MultiIndex):
                return batch_df.dropna()
            if isinstance(batch_df.columns, pd.MultiIndex):
                if sym_key in batch_df.columns.get_level_values(0):
                    return batch_df[sym_key].dropna()
            elif sym_key in batch_df:
                return batch_df[sym_key].dropna()
            return None

        # Benchmark context for Market Regime filter
        benchmark_sym = "SPY" if self.market_preset == "US_STOCKS" else ("^NSEI" if self.market_preset == "INDIA_NSE" else "BTC-USD")
        benchmark_df = _extract_sym_df(benchmark_sym)
        if benchmark_df is None and self.market_preset == "INDIA_NSE":
            try:
                bdf = yf.download("^NSEI", period=period, interval=self.timeframe, progress=False)
                if bdf is not None and not bdf.empty:
                    if isinstance(bdf.columns, pd.MultiIndex):
                        bdf.columns = bdf.columns.get_level_values(0)
                    benchmark_df = bdf.dropna()
            except Exception:
                benchmark_df = None
        is_stale = False

        # Regime status evaluation
        if self.filter_pipeline.regime_filter.enabled:
            if benchmark_df is None or len(benchmark_df) < 200:
                self.regime_status = "Regime: unknown"
                self.log(f"WARNING: Market regime benchmark {benchmark_sym} unavailable or has < 200 bars ({len(benchmark_df) if benchmark_df is not None else 0} bars). Regime filter will FAIL CLOSED on new entries.", "WARNING")
            else:
                from strategies.indicators import calculate_sma
                b_sma = float(calculate_sma(benchmark_df["Close"], 200).iloc[-1])
                b_close = float(benchmark_df["Close"].iloc[-1])
                if b_close >= b_sma:
                    self.regime_status = f"BULLISH ({benchmark_sym} > 200 SMA)"
                else:
                    self.regime_status = f"BEARISH ({benchmark_sym} < 200 SMA)"
        else:
            self.regime_status = "Regime: Filter Disabled"

        filter_context = {
            "benchmark_df": benchmark_df,
            "benchmark_symbol": benchmark_sym,
            "market_preset": self.market_preset,
            "timeframe": self.timeframe,
            "stale": is_stale
        }

        for sym in self.symbols:
            try:
                sub = _extract_sym_df(sym)
                if sub is None or len(sub) < self.active_strategy.warmup_bars:
                    continue

                # Run unified strategy on closed candle data
                analyzed_df = self.active_strategy.generate(sub)

                # Apply active composable filters (ADX, Volume, ATR, Market Regime)
                filtered_df = self.filter_pipeline.apply(analyzed_df, sym, filter_context)

                self.historical_dfs[sym] = filtered_df

                latest = filtered_df.iloc[-1]
                prev_close = float(filtered_df["Close"].iloc[-2]) if len(filtered_df) >= 2 else float(latest["Close"])
                p = float(latest['Close'])
                day_chg_pct = ((p - prev_close) / prev_close * 100.0) if prev_close > 0 else 0.0
                sig = int(latest.get('signal', 0))
                sig_label = SIGNAL_LABELS.get(sig, "HOLD")
                conf = float(latest.get('confidence', 50.0))
                reason = str(latest.get('reason', 'Hold'))

                if sig >= 1:
                    buy_candidates.append(sym)
                elif sig <= -1:
                    sell_candidates.append(sym)

                self.stock_stats[sym] = {
                    "price": p,
                    "change_pct": day_chg_pct,
                    "signal": sig,
                    "signal_label": sig_label,
                    "confidence": conf,
                    "reason": reason,
                    "fast": float(latest.get('fast_sma', latest.get('fast_ema', p))),
                    "slow": float(latest.get('slow_sma', latest.get('slow_ema', p))),
                    "spread": float(latest.get('spread', 0.0))
                }
                parsed_count += 1
            except Exception as ex:
                self.log(f"Analysis skipped for {sym}: {ex}", "WARNING")

        self.market_snapshots[self.market_preset] = {
            "stock_stats": dict(self.stock_stats),
            "historical_dfs": dict(self.historical_dfs),
            "regime_status": self.regime_status,
            "last_run_time": now_str,
        }

        self.data_version += 1
        self.step_descriptions[3] = ("4. Multi-Scan", f"Buys: {len(buy_candidates)} | Sells: {len(sell_candidates)} ({self.active_strategy.name[:12]})")
        self.log(f"[4/5] Scanned {parsed_count} assets using '{self.active_strategy.name}': {len(buy_candidates)} BUY, {len(sell_candidates)} SELL.", "INFO")

        # STEP 5: Order Execution Routing
        self.current_step_index = 5

        # Check if routing is blocked by Risk circuit breaker
        if self.risk_halted:
            self.step_descriptions[4] = ("5. Order Routing", "Blocked by Risk")
            self.log(f"[5/5] Orders BLOCKED: Trading is halted ({self.halt_reason}). Read-only scanner active.", "WARNING")
            self.current_step_index = 0
            self._notify_ui()
            return

        # Check if exchange is closed and not crypto
        if not self.market_open and self.market_preset != "CRYPTO_247":
            self.step_descriptions[4] = ("5. Order Routing", "Exchange Closed")
            self.log(f"[5/5] Exchange closed. Next open: {self.clock_info.get('next_open', 'N/A')}. Orders deferred.", "INFO")
            self.current_step_index = 0
            self._notify_ui()
            return

        self.step_descriptions[4] = ("5. Order Routing", "Routing orders...")
        self._notify_ui()

        # 1. Update Trailing Stops & Check Exits for all open positions
        closed_exits = 0
        for sym in list(self.sim_positions.keys()):
            pos = self.sim_positions[sym]
            price = self.stock_stats.get(sym, {}).get("price", pos.get("avg_cost", 0.0))
            strat_sig = self.stock_stats.get(sym, {}).get("signal", 0)
            df = self.historical_dfs.get(sym)

            # Ratchet trailing stop (guaranteed strictly non-loosening)
            self.exit_manager.update_price_and_trailing(sym, price, df)

            # Check stop loss, take profit, time stop, or strategy exit signal
            should_exit, exit_reason = self.exit_manager.evaluate_exit(sym, price, strat_sig)
            if should_exit:
                self.log(f"[5/5] EXIT: {sym} closing - {exit_reason}", "DANGER")
                self._liquidate_single(sym, reason=exit_reason)
                closed_exits += 1

        # 2. Handle BUY candidate entries using Position Sizer & Order Manager
        executed_buys = 0
        for sym in buy_candidates:
            if sym not in self.sim_positions or self.sim_positions[sym]["qty"] <= 0:
                price = self.stock_stats.get(sym, {}).get("price", 0.0)
                if price <= 0:
                    continue

                df = self.historical_dfs.get(sym)
                sizing = self.position_sizer.calculate_size(
                    symbol=sym,
                    current_price=price,
                    df=df,
                    account_equity=self.current_equity,
                    current_positions=self.sim_positions,
                    market_preset=self.market_preset,
                    side="BUY"
                )

                if not sizing.approved:
                    self.log(f"[5/5] SIZING BLOCKED for {sym}: {sizing.reason}", "WARNING")
                    continue

                # Pre-trade checks & idempotent order submission
                ok, order_rec = self.order_manager.submit_order(
                    symbol=sym,
                    side="BUY",
                    qty=sizing.qty,
                    price=price,
                    stop_loss=sizing.stop_loss,
                    take_profit=sizing.take_profit,
                    reason=sizing.reason,
                    clock_info=self.clock_info
                )

                if ok and order_rec.status in ["FILLED", "SUBMITTED"]:
                    fill_p = order_rec.avg_fill_price if order_rec.avg_fill_price > 0 else price
                    self.exit_manager.register_entry(
                        symbol=sym,
                        side="BUY",
                        qty=sizing.qty,
                        entry_price=fill_p,
                        initial_stop=sizing.stop_loss,
                        take_profit=sizing.take_profit,
                        atr_stop_distance=sizing.stop_distance,
                        client_order_id=order_rec.client_order_id
                    )

                    cost = sizing.qty * fill_p
                    self.sim_cash -= cost
                    self.sim_positions[sym] = {
                        "qty": sizing.qty,
                        "avg_cost": fill_p,
                        "stop_loss": sizing.stop_loss,
                        "take_profit": sizing.take_profit
                    }
                    self._recalc_sim_equity()

                    self.trade_history.insert(0, {
                        "time": datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"),
                        "symbol": sym,
                        "side": "BUY",
                        "qty": sizing.qty,
                        "price": fill_p,
                        "status": order_rec.status,
                        "id": order_rec.client_order_id[:12],
                        "reason": sizing.reason
                    })
                    executed_buys += 1
                    self.log(f"BUY FILLED: {sizing.qty:g} {sym} @ {self.currency}{fill_p:.2f} (SL: ${sizing.stop_loss:.2f}, TP: ${sizing.take_profit:.2f})", "SUCCESS")
                else:
                    self.log(f"BUY REJECTED for {sym}: {order_rec.reason}", "DANGER")

        if executed_buys == 0 and closed_exits == 0:
            open_count = len(self.sim_positions)
            self.step_descriptions[4] = ("5. Order Routing", f"Holding {open_count} positions")
            self.log(f"[5/5] Scan complete. Posture maintained on {open_count} holdings.", "INFO")
        else:
            self.step_descriptions[4] = ("5. Order Routing", f"Executed {executed_buys} Buys, {closed_exits} Exits")

        self._recalc_sim_equity()
        self.current_step_index = 0
        self._notify_ui()

    def _execute_buy(self, symbol, qty, price):
        """Helper for force/manual buy test."""
        sizing = self.position_sizer.calculate_size(
            symbol=symbol,
            current_price=price,
            df=self.historical_dfs.get(symbol),
            account_equity=self.current_equity,
            current_positions=self.sim_positions,
            market_preset=self.market_preset,
            side="BUY"
        )
        final_qty = sizing.qty if sizing.qty > 0 else qty
        sl = sizing.stop_loss if sizing.stop_loss > 0 else price * 0.98
        tp = sizing.take_profit if sizing.take_profit > 0 else price * 1.04

        ok, order_rec = self.order_manager.submit_order(
            symbol=symbol,
            side="BUY",
            qty=final_qty,
            price=price,
            stop_loss=sl,
            take_profit=tp,
            reason="Manual Test Buy",
            clock_info=self.clock_info
        )

        fill_p = order_rec.avg_fill_price if order_rec.avg_fill_price > 0 else price
        self.exit_manager.register_entry(
            symbol=symbol,
            side="BUY",
            qty=final_qty,
            entry_price=fill_p,
            initial_stop=sl,
            take_profit=tp,
            atr_stop_distance=sizing.stop_distance,
            client_order_id=order_rec.client_order_id
        )

        cost = final_qty * fill_p
        self.sim_cash -= cost
        self.sim_positions[symbol] = {
            "qty": final_qty,
            "avg_cost": fill_p,
            "stop_loss": sl,
            "take_profit": tp
        }
        self._recalc_sim_equity()

        self.trade_history.insert(0, {
            "time": datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"),
            "symbol": symbol,
            "side": "BUY",
            "qty": final_qty,
            "price": fill_p,
            "status": order_rec.status,
            "id": order_rec.client_order_id[:12],
            "reason": "Manual Buy"
        })
        self.log(f"BUY Filled: {final_qty:g} of {symbol} @ {self.currency}{fill_p:.2f} (SL: ${sl:.2f}, TP: ${tp:.2f})", "SUCCESS")
