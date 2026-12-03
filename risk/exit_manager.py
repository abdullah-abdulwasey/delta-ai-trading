"""
Exit Manager Module (Phase 3)
Tracks open position stops, take-profit targets, strictly monotonic trailing stops,
and time-based stops. Persists state to disk across restarts.
"""

import json
from pathlib import Path
from dataclasses import dataclass, asdict
from typing import Dict, Any, Optional, List, Tuple
from datetime import datetime
import pandas as pd

from strategies.indicators import calculate_atr

POSITIONS_STATE_FILE = Path(__file__).resolve().parent.parent / "data_access" / "data" / "positions_state.json"


@dataclass
class PositionExitState:
    symbol: str
    side: str
    qty: float
    entry_price: float
    entry_time: str
    initial_stop: float
    current_stop: float
    take_profit: float
    atr_stop_distance: float
    trailing_multiplier: float
    highest_price_seen: float
    lowest_price_seen: float
    time_stop_bars: int
    bars_held: int
    client_order_id: str
    sector: Optional[str] = None

    @property
    def trailing_stop(self) -> float:
        return self.current_stop

    @trailing_stop.setter
    def trailing_stop(self, val: float):
        self.current_stop = float(val)

    @property
    def highest_price(self) -> float:
        return self.highest_price_seen

    @property
    def lowest_price(self) -> float:
        return self.lowest_price_seen


class ExitManager:
    """
    Manages stops, targets, trailing stops, and time stops for all active positions.
    Guarantees that trailing stops only ever ratchet favorably (never loosen).
    """

    def __init__(
        self,
        trailing_multiplier: float = 2.0,
        default_time_stop_bars: int = 0,
        state_file: Optional[Path] = None,
        trailing_type: str = "chandelier",
        chandelier_mult: Optional[float] = None
    ):
        if chandelier_mult is not None:
            trailing_multiplier = chandelier_mult
        self.trailing_multiplier = float(trailing_multiplier)
        self.default_time_stop_bars = int(default_time_stop_bars)
        self.trailing_type = trailing_type
        self.state_file = Path(state_file) if state_file else POSITIONS_STATE_FILE
        self.positions: Dict[str, PositionExitState] = {}
        self.load_state()

    def register_entry(
        self,
        symbol: str,
        side: str,
        qty: float,
        entry_price: float,
        initial_stop: float,
        take_profit: float,
        atr_stop_distance: float,
        client_order_id: str,
        time_stop_bars: Optional[int] = None,
        sector: Optional[str] = None
    ) -> PositionExitState:
        """Registers a new entered position and persists state."""
        state = PositionExitState(
            symbol=symbol,
            side=side.upper(),
            qty=qty,
            entry_price=entry_price,
            entry_time=datetime.utcnow().isoformat(),
            initial_stop=initial_stop,
            current_stop=initial_stop,
            take_profit=take_profit,
            atr_stop_distance=atr_stop_distance,
            trailing_multiplier=self.trailing_multiplier,
            highest_price_seen=entry_price,
            lowest_price_seen=entry_price,
            time_stop_bars=time_stop_bars if time_stop_bars is not None else self.default_time_stop_bars,
            bars_held=0,
            client_order_id=client_order_id,
            sector=sector
        )
        self.positions[symbol] = state
        self.save_state()
        return state

    def update_price_and_trailing(
        self,
        symbol: str,
        current_price: float,
        df: Optional[pd.DataFrame] = None
    ) -> Optional[PositionExitState]:
        """
        Updates watermark high/low, advances bars held, and ratchets trailing stop.
        Crucial Rule: Trailing stop only ever moves in favorable direction (NEVER loosens).
        """
        pos = self.positions.get(symbol)
        if not pos:
            return None

        pos.bars_held += 1

        if pos.side == "BUY":
            # For longs: Track highest price seen
            if current_price > pos.highest_price_seen:
                pos.highest_price_seen = current_price

            # ATR for trailing stop
            atr = pos.atr_stop_distance / pos.trailing_multiplier if pos.trailing_multiplier > 0 else (pos.entry_price * 0.015)
            if df is not None and len(df) >= 16:
                atr_s = calculate_atr(df, 14)
                atr = float(atr_s.iloc[-1])

            trail_candidate = pos.highest_price_seen - (atr * pos.trailing_multiplier)
            # Ratchet: current_stop = MAX(current_stop, trail_candidate)
            if trail_candidate > pos.current_stop:
                pos.current_stop = round(trail_candidate, 4)

        else:
            # For shorts: Track lowest price seen
            if current_price < pos.lowest_price_seen:
                pos.lowest_price_seen = current_price

            atr = pos.atr_stop_distance / pos.trailing_multiplier if pos.trailing_multiplier > 0 else (pos.entry_price * 0.015)
            if df is not None and len(df) >= 16:
                atr_s = calculate_atr(df, 14)
                atr = float(atr_s.iloc[-1])

            trail_candidate = pos.lowest_price_seen + (atr * pos.trailing_multiplier)
            # Ratchet: current_stop = MIN(current_stop, trail_candidate)
            if trail_candidate < pos.current_stop:
                pos.current_stop = round(trail_candidate, 4)

        self.save_state()
        return pos

    def evaluate_exit(
        self,
        symbol: str,
        current_price: float,
        strategy_signal: int = 0
    ) -> Tuple[bool, str]:
        """
        Evaluates whether a position has triggered any exit condition:
        1. Stop Loss (or ratcheted trailing stop)
        2. Take Profit target
        3. Time stop (bars held)
        4. Strategy exit signal (Sell / Strong Sell)
        Returns: (should_exit: bool, exit_reason: str)
        """
        pos = self.positions.get(symbol)
        if not pos:
            return False, ""

        if pos.side == "BUY":
            # 1. Stop loss breached
            if current_price <= pos.current_stop:
                stop_type = "Trailing Stop" if pos.current_stop > pos.initial_stop else "Initial Stop Loss"
                return True, f"{stop_type} Triggered: Price ${current_price:.2f} <= Stop ${pos.current_stop:.2f}"

            # 2. Take profit reached
            if current_price >= pos.take_profit:
                return True, f"Take Profit Target Hit: Price ${current_price:.2f} >= Target ${pos.take_profit:.2f}"

            # 3. Time stop reached
            if pos.time_stop_bars > 0 and pos.bars_held >= pos.time_stop_bars:
                return True, f"Time Stop Reached: Held for {pos.bars_held} bars >= limit {pos.time_stop_bars}"

            # 4. Strategy Exit Signal (Sell: -1 or Strong Sell: -2)
            if strategy_signal <= -1:
                return True, f"Strategy Signal Exit: Received signal {strategy_signal}"

        else:
            # Short side
            if current_price >= pos.current_stop:
                stop_type = "Trailing Stop" if pos.current_stop < pos.initial_stop else "Initial Stop Loss"
                return True, f"{stop_type} Triggered: Price ${current_price:.2f} >= Stop ${pos.current_stop:.2f}"

            if current_price <= pos.take_profit:
                return True, f"Take Profit Target Hit: Price ${current_price:.2f} <= Target ${pos.take_profit:.2f}"

            if pos.time_stop_bars > 0 and pos.bars_held >= pos.time_stop_bars:
                return True, f"Time Stop Reached: Held for {pos.bars_held} bars >= limit {pos.time_stop_bars}"

            if strategy_signal >= 1:
                return True, f"Strategy Signal Exit: Received signal {strategy_signal}"

        return False, ""

    def remove_position(self, symbol: str) -> Optional[PositionExitState]:
        """Removes a closed position from tracking and persists state."""
        pos = self.positions.pop(symbol, None)
        if pos:
            self.save_state()
        return pos

    def get_position(self, symbol: str) -> Optional[PositionExitState]:
        return self.positions.get(symbol.upper())

    def get_all_positions(self) -> Dict[str, PositionExitState]:
        return self.positions

    def get_total_open_risk(self, current_prices: Dict[str, float]) -> float:
        """Calculates total dollar capital at risk across all active stops."""
        total_risk = 0.0
        for sym, pos in self.positions.items():
            price = current_prices.get(sym, pos.entry_price)
            if pos.side == "BUY":
                risk_per_unit = max(price - pos.current_stop, 0.0)
            else:
                risk_per_unit = max(pos.current_stop - price, 0.0)
            total_risk += risk_per_unit * pos.qty
        return total_risk

    def save_state(self) -> bool:
        """Persists position exit state atomically to disk."""
        try:
            self.state_file.parent.mkdir(parents=True, exist_ok=True)
            temp_file = self.state_file.with_suffix(".tmp")
            data = {sym: asdict(pos) for sym, pos in self.positions.items()}
            with open(temp_file, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            temp_file.replace(self.state_file)
            return True
        except Exception as e:
            print(f"[ExitManager] Error saving state: {e}")
            return False

    def load_state(self) -> bool:
        """Loads persisted position exit states from disk."""
        if self.state_file.exists():
            try:
                with open(self.state_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                self.positions = {}
                for sym, item in data.items():
                    self.positions[sym] = PositionExitState(**item)
                return True
            except Exception as e:
                print(f"[ExitManager] Error loading state: {e}")
        return False
