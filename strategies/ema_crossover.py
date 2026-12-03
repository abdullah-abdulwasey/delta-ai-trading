import pandas as pd
import numpy as np
from strategies.base import BaseStrategy, StrategyParam
from strategies.indicators import calculate_ema

class EMACrossoverStrategy(BaseStrategy):
    name = "EMA Crossover"
    description = "Fast-reacting Exponential Moving Average crossover system"
    param_specs = [
        StrategyParam("fast_period", int, 9, min_val=2, max_val=100, description="Fast EMA Window"),
        StrategyParam("slow_period", int, 21, min_val=5, max_val=300, description="Slow EMA Window"),
    ]

    @property
    def warmup_bars(self) -> int:
        return max(self.params["fast_period"], self.params["slow_period"]) + 2

    def generate(self, df: pd.DataFrame) -> pd.DataFrame:
        out = df.copy()
        fast_p = self.params["fast_period"]
        slow_p = self.params["slow_period"]

        out["fast_ema"] = calculate_ema(out["Close"], fast_p)
        out["slow_ema"] = calculate_ema(out["Close"], slow_p)
        out["spread"] = out["fast_ema"] - out["slow_ema"]

        prev_fast = out["fast_ema"].shift(1)
        prev_slow = out["slow_ema"].shift(1)

        bullish_cross = (prev_fast <= prev_slow) & (out["fast_ema"] > out["slow_ema"])
        bearish_cross = (prev_fast >= prev_slow) & (out["fast_ema"] < out["slow_ema"])

        signals = np.zeros(len(out), dtype=int)
        confidences = np.full(len(out), 50.0)
        reasons = np.full(len(out), "Hold (Neutral)", dtype=object)

        spread_pct = ((out["spread"].abs() / out["Close"]) * 100.0).fillna(0.0)

        for i in range(len(out)):
            if bullish_cross.iloc[i]:
                is_strong = spread_pct.iloc[i] > 1.0 or out["Close"].iloc[i] > out["fast_ema"].iloc[i]
                signals[i] = 2 if is_strong else 1
                confidences[i] = min(82.0 + float(spread_pct.iloc[i]) * 8, 97.0)
                reasons[i] = f"{'Strong ' if is_strong else ''}EMA Bullish Cross ({fast_p} > {slow_p})"
            elif bearish_cross.iloc[i]:
                is_strong = spread_pct.iloc[i] > 1.0 or out["Close"].iloc[i] < out["fast_ema"].iloc[i]
                signals[i] = -2 if is_strong else -1
                confidences[i] = min(82.0 + float(spread_pct.iloc[i]) * 8, 97.0)
                reasons[i] = f"{'Strong ' if is_strong else ''}EMA Bearish Cross ({fast_p} < {slow_p})"
            else:
                spread_val = out["spread"].iloc[i]
                if pd.notna(spread_val) and spread_val > 0:
                    signals[i] = 0
                    confidences[i] = min(50.0 + float(spread_pct.iloc[i]) * 12, 78.0)
                    reasons[i] = f"Hold (EMA Bullish Trend, spread +{spread_val:.2f})"
                elif pd.notna(spread_val) and spread_val < 0:
                    signals[i] = 0
                    confidences[i] = min(50.0 + float(spread_pct.iloc[i]) * 12, 78.0)
                    reasons[i] = f"Hold (EMA Bearish Trend, spread {spread_val:.2f})"

        out["signal"] = signals
        out["confidence"] = confidences
        out["reason"] = reasons
        return out
