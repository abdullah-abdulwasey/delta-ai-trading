import json
import os
import threading
from pathlib import Path
from typing import Tuple, Optional, List, Dict, Any
from datetime import datetime, timedelta
from utils.paths import get_data_dir

DEFAULT_STATE_FILE = get_data_dir() / "broker_equity_state.json"

class RiskManager:
    """
    Production-grade Risk Management Engine.
    Tracks equity, peak watermarks, and drawdown circuit breakers PER BROKER ACCOUNT,
    persisted to disk so switching brokers never triggers false cross-account drawdowns.
    Enforces daily loss limits, consecutive loss cooldowns, and emergency kill switches.
    """
    def __init__(
        self,
        max_drawdown_pct: float = 5.0,
        max_position_size_pct: float = 10.0,
        take_profit_pct: float = 20.0,
        stop_loss_pct: float = 10.0,
        daily_loss_limit_pct: float = 3.0,
        consecutive_loss_limit: int = 3,
        cooldown_minutes: int = 30,
        max_trades_per_day: int = 25,
        active_broker_id: str = "default",
        state_file: Optional[Path] = None
    ):
        self.max_drawdown_pct = float(max_drawdown_pct)
        self.max_position_size_pct = float(max_position_size_pct)
        self.take_profit_pct = float(take_profit_pct)
        self.stop_loss_pct = float(stop_loss_pct)
        self.daily_loss_limit_pct = float(daily_loss_limit_pct)
        self.consecutive_loss_limit = int(consecutive_loss_limit)
        self.cooldown_minutes = int(cooldown_minutes)
        self.max_trades_per_day = int(max_trades_per_day)
        self.active_broker_id = active_broker_id
        self.state_file = Path(state_file) if state_file else DEFAULT_STATE_FILE
        self._broker_states: Dict[str, Dict[str, Any]] = {}
        self._save_lock = threading.Lock()
        self._load_state()

    def _default_state_dict(self) -> Dict[str, Any]:
        today_str = datetime.utcnow().strftime("%Y-%m-%d")
        return {
            "peak": 0.0,
            "last_equity": 0.0,
            "start_of_day_equity": 0.0,
            "start_of_day_date": today_str,
            "consecutive_losses": 0,
            "cooldown_until": "",
            "today_trades_count": 0,
            "trading_halted": False,
            "halt_reason": "",
            "last_updated": datetime.utcnow().isoformat()
        }

    def _load_state(self):
        """Loads persisted per-broker account equity states from disk."""
        if self.state_file.exists():
            try:
                with open(self.state_file, "r", encoding="utf-8") as f:
                    self._broker_states = json.load(f)
            except Exception as e:
                print(f"[RiskManager] Warning loading state file {self.state_file}: {e}")
                self._broker_states = {}

        if self.active_broker_id not in self._broker_states:
            self._broker_states[self.active_broker_id] = self._default_state_dict()

    def _save_state(self):
        """Atomically saves per-broker account equity states to disk."""
        with self._save_lock:
            try:
                self.state_file.parent.mkdir(parents=True, exist_ok=True)
                temp_file = self.state_file.with_name(f"{self.state_file.stem}.{threading.get_ident()}.tmp")
                with open(temp_file, "w", encoding="utf-8") as f:
                    json.dump(self._broker_states, f, indent=2)
                temp_file.replace(self.state_file)
            except Exception as e:
                print(f"[RiskManager] Error saving state file {self.state_file}: {e}")

    def set_active_broker(self, broker_id: str):
        """Switches the active broker account context without contaminating peak equity."""
        if not broker_id:
            broker_id = "default"
        self.active_broker_id = broker_id
        if self.active_broker_id not in self._broker_states:
            self._broker_states[self.active_broker_id] = self._default_state_dict()
            self._save_state()

    def get_broker_state(self, broker_id: Optional[str] = None) -> Dict[str, Any]:
        """Returns the state dictionary for a specific broker."""
        b_id = broker_id or self.active_broker_id
        if b_id not in self._broker_states:
            self._broker_states[b_id] = self._default_state_dict()
        return self._broker_states[b_id]

    @property
    def peak_portfolio_value(self) -> float:
        """Peak portfolio value for the active broker account."""
        return self.get_broker_state().get("peak", 0.0)

    @peak_portfolio_value.setter
    def peak_portfolio_value(self, val: float):
        state = self.get_broker_state()
        state["peak"] = float(val)
        state["last_updated"] = datetime.now().isoformat()
        self._save_state()

    @property
    def trading_halted(self) -> bool:
        """Halt status for the active broker account."""
        return self.get_broker_state().get("trading_halted", False)

    @trading_halted.setter
    def trading_halted(self, val: bool):
        state = self.get_broker_state()
        state["trading_halted"] = bool(val)
        state["last_updated"] = datetime.now().isoformat()
        self._save_state()

    @property
    def halt_reason(self) -> str:
        """Human-readable explanation of why trading was halted for this broker."""
        return self.get_broker_state().get("halt_reason", "")

    def get_halt_reason(self, broker_id: Optional[str] = None) -> str:
        """Returns human-readable explanation of why trading was halted for the specified broker."""
        return self.get_broker_state(broker_id).get("halt_reason", "")

    def update_peak(self, current_value: float, broker_id: Optional[str] = None):
        """
        Updates the highest portfolio value strictly for the specified broker account.
        If this is the first equity reading for this broker, sets peak = current_value.
        """
        state = self.get_broker_state(broker_id)
        current_value = float(current_value)
        state["last_equity"] = current_value
        
        # If peak not initialized or current equity exceeds peak
        if state["peak"] <= 0.0 or current_value > state["peak"]:
            state["peak"] = current_value

        state["last_updated"] = datetime.now().isoformat()
        self._save_state()

    def is_trading_halted(self, current_value: float, broker_id: Optional[str] = None) -> bool:
        """
        Checks if the account is halted due to:
        1. Max drawdown circuit breaker
        2. Daily loss limit (% from start-of-day equity)
        3. Consecutive loss cooldown
        4. Max trades per day limit
        Returns True if halted, and updates halt_reason with exact accounting details.
        """
        state = self.get_broker_state(broker_id)
        current_value = float(current_value)
        state["last_equity"] = current_value
        now_dt = datetime.utcnow()
        today_str = now_dt.strftime("%Y-%m-%d")

        # 1. Update / Reset Start of Day equity on new calendar day (00:00 UTC)
        if state.get("start_of_day_date") != today_str or state.get("start_of_day_equity", 0.0) <= 0.0:
            state["start_of_day_equity"] = current_value
            state["start_of_day_date"] = today_str
            state["today_trades_count"] = 0
            # If halted strictly for daily loss yesterday, clear daily loss halt
            if "Daily loss limit" in state.get("halt_reason", ""):
                state["trading_halted"] = False
                state["halt_reason"] = ""

        # 2. Check Cooldown Expiry
        cooldown_until_str = state.get("cooldown_until", "")
        if cooldown_until_str:
            try:
                cooldown_until = datetime.fromisoformat(cooldown_until_str)
                if now_dt >= cooldown_until:
                    # Cooldown has expired!
                    state["cooldown_until"] = ""
                    if "Consecutive loss cooldown" in state.get("halt_reason", ""):
                        state["trading_halted"] = False
                        state["halt_reason"] = ""
                        state["consecutive_losses"] = 0
                else:
                    remaining_mins = int((cooldown_until - now_dt).total_seconds() / 60)
                    state["trading_halted"] = True
                    state["halt_reason"] = (
                        f"Consecutive loss cooldown ({self.consecutive_loss_limit} losses in a row). "
                        f"Resumes: in {remaining_mins} min (at {cooldown_until.strftime('%H:%M')} UTC) or manual reset."
                    )
                    self._save_state()
                    return True
            except Exception:
                state["cooldown_until"] = ""

        # If already halted from manual halt or kill switch, remain halted
        if state.get("trading_halted", False):
            return True

        # 3. Max Drawdown Circuit Breaker
        peak = state.get("peak", 0.0)
        if peak > 0.0:
            drawdown = ((peak - current_value) / peak) * 100.0
            if drawdown >= self.max_drawdown_pct:
                b_name = broker_id or self.active_broker_id
                reason = (
                    f"Max drawdown {self.max_drawdown_pct:.1f}% exceeded ({drawdown:.2f}% DD). "
                    f"Account: {b_name} | Peak: ${peak:,.2f} | Current: ${current_value:,.2f}. "
                    f"Resumes: Manual 'Reset Peak' only."
                )
                state["trading_halted"] = True
                state["halt_reason"] = reason
                state["last_updated"] = now_dt.isoformat()
                self._save_state()
                print(f"CRITICAL: {reason}. Halting order routing.")
                return True

        # 4. Daily Loss Limit Circuit Breaker
        sod_equity = state.get("start_of_day_equity", 0.0)
        if sod_equity > 0.0:
            daily_loss_pct = ((sod_equity - current_value) / sod_equity) * 100.0
            if daily_loss_pct >= self.daily_loss_limit_pct:
                b_name = broker_id or self.active_broker_id
                loss_dollars = sod_equity - current_value
                reason = (
                    f"Daily loss limit {self.daily_loss_limit_pct:.1f}% hit ({daily_loss_pct:.2f}% loss, -${loss_dollars:,.2f}). "
                    f"Resumes: Automatically at 00:00 UTC or manual reset."
                )
                state["trading_halted"] = True
                state["halt_reason"] = reason
                state["last_updated"] = now_dt.isoformat()
                self._save_state()
                print(f"CRITICAL: {reason}. Halting order routing.")
                return True

        # 5. Max Trades Per Day
        if state.get("today_trades_count", 0) >= self.max_trades_per_day:
            reason = (
                f"Max daily trades limit reached ({state['today_trades_count']}/{self.max_trades_per_day}). "
                f"Resumes: Next calendar day at 00:00 UTC or manual reset."
            )
            state["trading_halted"] = True
            state["halt_reason"] = reason
            state["last_updated"] = now_dt.isoformat()
            self._save_state()
            return True

        return False

    def record_trade_result(self, pnl: float, broker_id: Optional[str] = None):
        """
        Records a completed trade PnL, increments trade counts,
        and triggers consecutive loss cooldown if limit reached.
        """
        state = self.get_broker_state(broker_id)
        state["today_trades_count"] = state.get("today_trades_count", 0) + 1

        if pnl < 0:
            losses = state.get("consecutive_losses", 0) + 1
            state["consecutive_losses"] = losses
            if losses >= self.consecutive_loss_limit:
                cd_time = datetime.utcnow() + timedelta(minutes=self.cooldown_minutes)
                state["cooldown_until"] = cd_time.isoformat()
                state["trading_halted"] = True
                state["halt_reason"] = (
                    f"Consecutive loss cooldown ({losses} losses in a row). "
                    f"Resumes: in {self.cooldown_minutes} min (at {cd_time.strftime('%H:%M')} UTC) or manual reset."
                )
        else:
            state["consecutive_losses"] = 0

        state["last_updated"] = datetime.utcnow().isoformat()
        self._save_state()

    def check_circuit_breakers(self, current_value: float, broker_id: Optional[str] = None) -> Tuple[bool, str]:
        """Checks all circuit breakers and returns (halted, reason)."""
        halted = self.is_trading_halted(current_value, broker_id)
        state = self.get_broker_state(broker_id)
        return halted, state.get("halt_reason", "")

    def initialize_start_of_day_equity(self, equity: float, broker_id: Optional[str] = None):
        """Initializes start-of-day equity for daily loss calculations."""
        state = self.get_broker_state(broker_id)
        state["start_of_day_equity"] = float(equity)
        self._save_state()

    def is_in_cooldown(self, broker_id: Optional[str] = None) -> bool:
        """Returns True if the broker account is currently under loss cooldown."""
        state = self.get_broker_state(broker_id)
        cd_str = state.get("cooldown_until")
        if not cd_str:
            return False
        try:
            return datetime.fromisoformat(cd_str) > datetime.utcnow()
        except Exception:
            return False

    def emergency_flatten_and_halt(
        self,
        broker_id: Optional[str] = None,
        reason: str = "Operator Kill Switch activated"
    ) -> str:
        """
        Activates emergency kill switch: halts order routing immediately.
        Requires manual reset to clear.
        """
        state = self.get_broker_state(broker_id)
        state["trading_halted"] = True
        state["halt_reason"] = f"EMERGENCY KILL SWITCH: {reason}. Resumes: Manual operator reset only."
        state["last_updated"] = datetime.utcnow().isoformat()
        self._save_state()
        return state["halt_reason"]

    def reset_peak(self, broker_id: Optional[str] = None, new_peak: Optional[float] = None) -> float:
        """
        Resets peak equity for the given broker account, clearing halted state, cooldown, and reason.
        If new_peak is None, uses last recorded equity or current balance.
        """
        state = self.get_broker_state(broker_id)
        target_peak = float(new_peak) if new_peak is not None else float(state.get("last_equity", 0.0))
        state["peak"] = target_peak
        state["start_of_day_equity"] = target_peak
        state["trading_halted"] = False
        state["halt_reason"] = ""
        state["consecutive_losses"] = 0
        state["cooldown_until"] = ""
        state["last_updated"] = datetime.utcnow().isoformat()
        self._save_state()
        return target_peak

    def calculate_position_size(self, current_value: float, asset_price: float) -> float:
        """Limits the capital allocated to a single trade."""
        if asset_price <= 0:
            return 0.0
        max_capital_per_trade = current_value * (self.max_position_size_pct / 100.0)
        raw_qty = max_capital_per_trade / asset_price
        if asset_price > 1000:
            return round(raw_qty, 4)
        elif raw_qty >= 1.0:
            return float(int(raw_qty))
        else:
            return round(raw_qty, 4)

    def check_exit_conditions(self, current_price: float, buy_price: float) -> Tuple[Optional[str], float]:
        """
        Evaluates Stop Loss and Take Profit levels:
        - Returns ('STOP_LOSS', current_pnl_pct) if current_price <= stop_loss_price
        - Returns ('TAKE_PROFIT', current_pnl_pct) if current_price >= take_profit_price
        - Returns (None, current_pnl_pct) if within thresholds
        """
        if buy_price <= 0:
            return None, 0.0

        current_pnl_pct = ((current_price - buy_price) / buy_price) * 100.0
        stop_loss_price = buy_price * (1.0 - (self.stop_loss_pct / 100.0))
        take_profit_price = buy_price * (1.0 + (self.take_profit_pct / 100.0))

        if current_price <= stop_loss_price:
            return "STOP_LOSS", current_pnl_pct
        elif current_price >= take_profit_price:
            return "TAKE_PROFIT", current_pnl_pct

        return None, current_pnl_pct

    @staticmethod
    def calculate_cost_basis(
        current_cost_basis: float,
        total_qty: float,
        new_order_qty: float,
        new_order_price: float
    ) -> float:
        """Calculates volume-weighted average entry price (cost basis)."""
        new_total_quantity = total_qty + new_order_qty
        if new_total_quantity <= 0:
            return 0.0
        return ((current_cost_basis * total_qty) + (new_order_price * new_order_qty)) / new_total_quantity

    @staticmethod
    def validate_crypto_pool_safety(safe_pools: List[Dict[str, Any]]) -> bool:
        """
        Verifies that at least one on-chain liquidity pool meets minimum reserve,
        volume, and buy count criteria to avoid honeypot traps.
        """
        return len(safe_pools) > 0
