import pandas as pd
import numpy as np
from strategies.base import BaseStrategy, StrategyParam
from strategies.indicators import calculate_donchian_channels

class DonchianTurtleStrategy(BaseStrategy):
    name = "Donchian / Turtle Breakout"
    description = "Legendary Richard Dennis Turtle Trading System: 20-day high breakouts and 10-day trailing stops"
    param_specs = [
        StrategyParam("entry_period", int, 20, min_val=5, max_val=100, description="Entry Breakout Window (Bars)"),
        StrategyParam("exit_period", int, 10, min_val=2, max_val=50, description="Exit Trail Window (Bars)"),
    ]

    @property
    def warmup_bars(self) -> int:
        return max(self.params["entry_period"], self.params["exit_period"]) + 2

    def generate(self, df: pd.DataFrame) -> pd.DataFrame:
        out = df.copy()
        entry_p = self.params["entry_period"]
        exit_p = self.params["exit_period"]

        h_entry, l_entry, h_exit, l_exit = calculate_donchian_channels(out, entry_p, exit_p)
        out["donchian_high_entry"] = h_entry
        out["donchian_low_entry"] = l_entry
        out["donchian_high_exit"] = h_exit
        out["donchian_low_exit"] = l_exit

        # Prior closed bar comparisons strictly avoid lookahead
        prev_close = out["Close"].shift(1)
        prev_h_entry = out["donchian_high_entry"].shift(1)
        prev_l_entry = out["donchian_low_entry"].shift(1)

        breakout_high = (prev_close <= prev_h_entry) & (out["Close"] > out["donchian_high_entry"])
        breakdown_low = (prev_close >= prev_l_entry) & (out["Close"] < out["donchian_low_entry"])

        signals = np.zeros(len(out), dtype=int)
        confidences = np.full(len(out), 50.0)
        reasons = np.full(len(out), "Hold (Inside Channel)", dtype=object)

        for i in range(len(out)):
            c_val = out["Close"].iloc[i]
            he_val = out["donchian_high_entry"].iloc[i]
            le_val = out["donchian_low_entry"].iloc[i]

            if pd.isna(he_val) or pd.isna(le_val):
                continue

            if breakout_high.iloc[i]:
                is_strong = c_val > (he_val * 1.015)
                signals[i] = 2 if is_strong else 1
                confidences[i] = 90.0 if is_strong else 82.0
                reasons[i] = f"{'Strong ' if is_strong else ''}Turtle Breakout ({entry_p}-bar High: {c_val:.2f} > {he_val:.2f})"
            elif breakdown_low.iloc[i]:
                is_strong = c_val < (le_val * 0.985)
                signals[i] = -2 if is_strong else -1
                confidences[i] = 90.0 if is_strong else 82.0
                reasons[i] = f"{'Strong ' if is_strong else ''}Turtle Breakdown ({entry_p}-bar Low: {c_val:.2f} < {le_val:.2f})"
            else:
                signals[i] = 0
                range_span = he_val - le_val
                if range_span > 0:
                    pos_in_range = (c_val - le_val) / range_span
                    confidences[i] = 50.0 + abs(pos_in_range - 0.5) * 40.0
                    reasons[i] = f"Hold (Turtle Range: {le_val:.2f} - {he_val:.2f})"
                else:
                    reasons[i] = "Hold (Channel Flat)"

        out["signal"] = signals
        out["confidence"] = confidences
        out["reason"] = reasons
        return out
