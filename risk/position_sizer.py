"""
Position Sizer Module (Phase 3)
Calculates position size using fixed-fractional risk per trade,
volatility-adjusted sizing (ATR multiple stop distance), and strict portfolio caps.
"""

from dataclasses import dataclass
from typing import Dict, Any, Optional, List
import math
import numpy as np
import pandas as pd

from strategies.indicators import calculate_atr


@dataclass
class SizingResult:
    qty: float
    entry_price: float
    stop_loss: float
    take_profit: float
    risk_amount: float
    stop_distance: float
    position_value: float
    approved: bool
    reason: str


class PositionSizer:
    """
    Fixed-fractional position sizer enforcing risk management boundaries:
    - Risk % of equity per trade (default 1%)
    - Stop distance based on ATR multiple (default 2x ATR14)
    - Target based on R-multiple (default 2R)
    - Max position % of equity
    - Max open positions count
    - Max total exposure % of equity
    - Max sector/correlation exposure %
    - Broker-specific lot size & fractional rules
    """

    def __init__(
        self,
        risk_per_trade_pct: float = 1.0,      # Risk 1.0% of equity per trade
        atr_multiplier: float = 2.0,          # Stop distance = 2.0 x ATR
        r_multiple: float = 2.0,              # Take profit = 2.0 x Stop distance (2R)
        max_position_size_pct: float = 10.0,  # Max 10% of equity in a single position
        max_open_positions: int = 10,         # Max 10 concurrent positions
        max_total_exposure_pct: float = 100.0,# Max 100% total portfolio exposure
        max_sector_exposure_pct: float = 30.0 # Max 30% exposure in single sector
    ):
        self.risk_per_trade_pct = float(risk_per_trade_pct)
        self.atr_multiplier = float(atr_multiplier)
        self.r_multiple = float(r_multiple)
        self.max_position_size_pct = float(max_position_size_pct)
        self.max_open_positions = int(max_open_positions)
        self.max_total_exposure_pct = float(max_total_exposure_pct)
        self.max_sector_exposure_pct = float(max_sector_exposure_pct)

    def calculate_size(
        self,
        symbol: str,
        current_price: float,
        df: pd.DataFrame,
        account_equity: float,
        current_positions: Dict[str, Dict[str, Any]],
        market_preset: str = "US_STOCKS",
        side: str = "BUY",
        sector: Optional[str] = None
    ) -> SizingResult:
        """
        Calculates exact quantity, stop loss, and take profit for a candidate entry.
        Returns SizingResult with approved=False and a clear explanation if caps are breached.
        """
        if account_equity <= 0:
            return SizingResult(0.0, current_price, 0.0, 0.0, 0.0, 0.0, 0.0, False, "Blocked: Account equity is <= 0")

        if current_price <= 0:
            return SizingResult(0.0, current_price, 0.0, 0.0, 0.0, 0.0, 0.0, False, "Blocked: Invalid price (<= 0)")

        # 1. Cap Check: Max Open Positions
        if len(current_positions) >= self.max_open_positions:
            return SizingResult(
                0.0, current_price, 0.0, 0.0, 0.0, 0.0, 0.0, False,
                f"Blocked: Max open positions cap reached ({len(current_positions)}/{self.max_open_positions})"
            )

        # 2. Existing position check
        if symbol in current_positions:
            return SizingResult(
                0.0, current_price, 0.0, 0.0, 0.0, 0.0, 0.0, False,
                f"Blocked: Asset {symbol} already held in portfolio"
            )

        # 3. Calculate Stop Distance via ATR
        atr_period = 14
        if df is not None and len(df) >= atr_period + 2:
            atr_val = float(calculate_atr(df, atr_period).iloc[-1])
        else:
            # Fallback: 1.5% of current price if insufficient candles
            atr_val = current_price * 0.015

        if atr_val <= 0 or math.isnan(atr_val):
            atr_val = current_price * 0.015

        stop_distance = max(atr_val * self.atr_multiplier, current_price * 0.005)  # Minimum 0.5% stop distance

        # 4. Initial Stop Loss & Take Profit Targets
        if side.upper() == "BUY":
            stop_loss = round(current_price - stop_distance, 4)
            take_profit = round(current_price + (stop_distance * self.r_multiple), 4)
        else:
            stop_loss = round(current_price + stop_distance, 4)
            take_profit = round(current_price - (stop_distance * self.r_multiple), 4)

        # 5. Fixed-fractional Risk Amount ($)
        risk_amount = account_equity * (self.risk_per_trade_pct / 100.0)

        # Raw quantity = Risk $ / Stop distance per unit
        raw_qty = risk_amount / stop_distance

        # 6. Apply Position Value Cap (e.g. max 10% of equity)
        max_allowed_pos_value = account_equity * (self.max_position_size_pct / 100.0)
        raw_pos_value = raw_qty * current_price
        if raw_pos_value > max_allowed_pos_value:
            raw_qty = max_allowed_pos_value / current_price

        # 7. Apply Total Exposure Cap (e.g. max 100% of equity)
        current_total_exposure = sum(
            pos.get("qty", 0.0) * pos.get("price", pos.get("avg_cost", 0.0))
            for pos in current_positions.values()
        )
        remaining_exposure = (account_equity * (self.max_total_exposure_pct / 100.0)) - current_total_exposure
        if remaining_exposure <= 0:
            return SizingResult(
                0.0, current_price, stop_loss, take_profit, risk_amount, stop_distance, 0.0, False,
                f"Blocked: Max total portfolio exposure ({self.max_total_exposure_pct:.0f}%) reached"
            )

        if (raw_qty * current_price) > remaining_exposure:
            raw_qty = remaining_exposure / current_price

        # 8. Apply Sector / Correlated Cap
        if sector:
            current_sector_val = sum(
                pos.get("qty", 0.0) * pos.get("price", pos.get("avg_cost", 0.0))
                for pos in current_positions.values()
                if pos.get("sector") == sector
            )
            max_sector_val = account_equity * (self.max_sector_exposure_pct / 100.0)
            remaining_sector_val = max_sector_val - current_sector_val
            if remaining_sector_val <= 0:
                return SizingResult(
                    0.0, current_price, stop_loss, take_profit, risk_amount, stop_distance, 0.0, False,
                    f"Blocked: Max sector exposure ({self.max_sector_exposure_pct:.0f}%) reached for {sector}"
                )
            if (raw_qty * current_price) > remaining_sector_val:
                raw_qty = remaining_sector_val / current_price

        # 9. Broker / Market Lot Size & Fractional Rules
        is_whole_share_market = (market_preset == "INDIA_NSE")
        min_notional = 1.0  # $1 default
        if market_preset == "INDIA_NSE":
            min_notional = 100.0  # ₹100
        elif market_preset == "CRYPTO_247":
            min_notional = 10.0   # $10

        if is_whole_share_market:
            final_qty = float(math.floor(raw_qty))
            if final_qty < 1.0:
                return SizingResult(
                    0.0, current_price, stop_loss, take_profit, risk_amount, stop_distance, 0.0, False,
                    f"Blocked: Sizing qty {raw_qty:.2f} is below 1 whole share required for {market_preset}"
                )
        elif market_preset == "CRYPTO_247":
            # Round crypto to appropriate step size based on price
            if current_price >= 1000.0:
                final_qty = round(raw_qty, 5)
            elif current_price >= 10.0:
                final_qty = round(raw_qty, 3)
            else:
                final_qty = round(raw_qty, 1)
        else:
            # US Stocks: 4 decimal places for fractional
            final_qty = round(raw_qty, 4)

        final_pos_value = final_qty * current_price
        if final_pos_value < min_notional:
            return SizingResult(
                0.0, current_price, stop_loss, take_profit, risk_amount, stop_distance, 0.0, False,
                f"Blocked: Order notional ${final_pos_value:.2f} is below minimum ${min_notional:.2f}"
            )

        actual_risk = final_qty * stop_distance
        reason = (
            f"Approved: {final_qty:g} units @ ${current_price:.2f} "
            f"(Risk: ${actual_risk:,.2f} [{self.risk_per_trade_pct}% eq], "
            f"SL: ${stop_loss:.2f}, TP: ${take_profit:.2f})"
        )

        return SizingResult(
            qty=final_qty,
            entry_price=current_price,
            stop_loss=stop_loss,
            take_profit=take_profit,
            risk_amount=actual_risk,
            stop_distance=stop_distance,
            position_value=final_pos_value,
            approved=True,
            reason=reason
        )
