import pandas as pd
import numpy as np
from strategies.base import BaseStrategy, StrategyParam
from strategies.indicators import calculate_bollinger_bands

class BollingerBreakoutStrategy(BaseStrategy):
    name = "Bollinger Breakout"
    description = "Volatility envelope breakout system capturing explosive volatility expansions"
    param_specs = [
        StrategyParam("period", int, 20, min_val=5, max_val=100, description="Base SMA Window"),
        StrategyParam("std_dev", float, 2.0, min_val=0.5, max_val=4.0, description="Standard Deviation Multiplier"),
    ]

    @property
    def warmup_bars(self) -> int:
        return self.params["period"] + 5

    def generate(self, df: pd.DataFrame) -> pd.DataFrame:
        out = df.copy()
        period = self.params["period"]
        std_dev = self.params["std_dev"]

        mid, upper, lower, pct_b = calculate_bollinger_bands(out["Close"], period, std_dev)
        out["bb_middle"] = mid
        out["bb_upper"] = upper
        out["bb_lower"] = lower
        out["bb_pct_b"] = pct_b

        prev_close = out["Close"].shift(1)
        prev_upper = out["bb_upper"].shift(1)
        prev_lower = out["bb_lower"].shift(1)

        breakout_up = (prev_close <= prev_upper) & (out["Close"] > out["bb_upper"])
        breakout_down = (prev_close >= prev_lower) & (out["Close"] < out["bb_lower"])

        signals = np.zeros(len(out), dtype=int)
        confidences = np.full(len(out), 50.0)
        reasons = np.full(len(out), "Hold (Inside Bands)", dtype=object)

        for i in range(len(out)):
            c_val = out["Close"].iloc[i]
            u_val = out["bb_upper"].iloc[i]
            l_val = out["bb_lower"].iloc[i]
            b_val = out["bb_pct_b"].iloc[i]

            if pd.isna(u_val) or pd.isna(l_val):
                continue

            if breakout_up.iloc[i]:
                # Strong buy if closing substantially above upper band (%B > 1.05)
                is_strong = b_val > 1.05
                signals[i] = 2 if is_strong else 1
                confidences[i] = min(85.0 + (b_val - 1.0) * 100.0, 98.0)
                reasons[i] = f"{'Strong ' if is_strong else ''}Bollinger Breakout Above Upper ({c_val:.2f} > {u_val:.2f})"
            elif breakout_down.iloc[i]:
                is_strong = b_val < -0.05
                signals[i] = -2 if is_strong else -1
                confidences[i] = min(85.0 + abs(b_val) * 100.0, 98.0)
                reasons[i] = f"{'Strong ' if is_strong else ''}Bollinger Breakdown Below Lower ({c_val:.2f} < {l_val:.2f})"
            else:
                signals[i] = 0
                if b_val > 0.8:
                    confidences[i] = 65.0
                    reasons[i] = f"Hold (Near Upper Band, %B: {b_val:.2f})"
                elif b_val < 0.2:
                    confidences[i] = 65.0
                    reasons[i] = f"Hold (Near Lower Band, %B: {b_val:.2f})"
                else:
                    confidences[i] = 50.0
                    reasons[i] = f"Hold (Inside Neutral Envelope, %B: {b_val:.2f})"

        out["signal"] = signals
        out["confidence"] = confidences
        out["reason"] = reasons
        return out
