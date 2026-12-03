import pandas as pd
import numpy as np
from strategies.base import BaseStrategy, StrategyParam
from strategies.indicators import calculate_sma

class SMACrossoverStrategy(BaseStrategy):
    name = "SMA Crossover"
    description = "Classic dual Simple Moving Average trend crossover (Golden/Death Cross)"
    param_specs = [
        StrategyParam("fast_period", int, 10, min_val=2, max_val=200, description="Fast SMA Window"),
        StrategyParam("slow_period", int, 30, min_val=5, max_val=500, description="Slow SMA Window"),
    ]

    @property
    def warmup_bars(self) -> int:
        return max(self.params["fast_period"], self.params["slow_period"]) + 2

    def generate(self, df: pd.DataFrame) -> pd.DataFrame:
        out = df.copy()
        fast_p = self.params["fast_period"]
        slow_p = self.params["slow_period"]

        out["fast_sma"] = calculate_sma(out["Close"], fast_p)
        out["slow_sma"] = calculate_sma(out["Close"], slow_p)
        out["spread"] = out["fast_sma"] - out["slow_sma"]

        prev_fast = out["fast_sma"].shift(1)
        prev_slow = out["slow_sma"].shift(1)

        golden_cross = (prev_fast <= prev_slow) & (out["fast_sma"] > out["slow_sma"])
        death_cross = (prev_fast >= prev_slow) & (out["fast_sma"] < out["slow_sma"])

        # Default postures
        signals = np.zeros(len(out), dtype=int)
        confidences = np.full(len(out), 50.0)
        reasons = np.full(len(out), "Hold (Neutral)", dtype=object)

        # Spread percentage of price for confidence calibration
        spread_pct = ((out["spread"].abs() / out["Close"]) * 100.0).fillna(0.0)

        for i in range(len(out)):
            if golden_cross.iloc[i]:
                # Strong buy if fast SMA is significantly above slow SMA or price strongly above fast
                is_strong = spread_pct.iloc[i] > 1.5 or out["Close"].iloc[i] > out["fast_sma"].iloc[i] * 1.02
                signals[i] = 2 if is_strong else 1
                confidences[i] = min(85.0 + float(spread_pct.iloc[i]) * 5, 98.0)
                reasons[i] = f"{'Strong ' if is_strong else ''}Golden Cross (SMA {fast_p} > SMA {slow_p})"
            elif death_cross.iloc[i]:
                is_strong = spread_pct.iloc[i] > 1.5 or out["Close"].iloc[i] < out["fast_sma"].iloc[i] * 0.98
                signals[i] = -2 if is_strong else -1
                confidences[i] = min(85.0 + float(spread_pct.iloc[i]) * 5, 98.0)
                reasons[i] = f"{'Strong ' if is_strong else ''}Death Cross (SMA {fast_p} < SMA {slow_p})"
            else:
                spread_val = out["spread"].iloc[i]
                if pd.notna(spread_val) and spread_val > 0:
                    signals[i] = 0
                    confidences[i] = min(50.0 + float(spread_pct.iloc[i]) * 10, 75.0)
                    reasons[i] = f"Hold (Bullish Alignment, spread +{spread_val:.2f})"
                elif pd.notna(spread_val) and spread_val < 0:
                    signals[i] = 0
                    confidences[i] = min(50.0 + float(spread_pct.iloc[i]) * 10, 75.0)
                    reasons[i] = f"Hold (Bearish Alignment, spread {spread_val:.2f})"

        out["signal"] = signals
        out["confidence"] = confidences
        out["reason"] = reasons
        return out
