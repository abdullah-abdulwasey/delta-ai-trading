import pandas as pd
import numpy as np
from strategies.base import BaseStrategy, StrategyParam
from strategies.indicators import calculate_supertrend

class SupertrendStrategy(BaseStrategy):
    name = "Supertrend"
    description = "Adaptive ATR volatility trailing-stop trend-following strategy"
    param_specs = [
        StrategyParam("atr_period", int, 10, min_val=3, max_val=50, description="ATR Lookback Period"),
        StrategyParam("multiplier", float, 3.0, min_val=1.0, max_val=10.0, description="ATR Multiplier"),
    ]

    @property
    def warmup_bars(self) -> int:
        return self.params["atr_period"] + 5

    def generate(self, df: pd.DataFrame) -> pd.DataFrame:
        out = df.copy()
        period = self.params["atr_period"]
        mult = self.params["multiplier"]

        supertrend_line, trend_dir = calculate_supertrend(out, period, mult)
        out["supertrend"] = supertrend_line
        out["supertrend_dir"] = trend_dir

        prev_dir = out["supertrend_dir"].shift(1)
        flipped_bullish = (prev_dir == -1) & (out["supertrend_dir"] == 1)
        flipped_bearish = (prev_dir == 1) & (out["supertrend_dir"] == -1)

        signals = np.zeros(len(out), dtype=int)
        confidences = np.full(len(out), 50.0)
        reasons = np.full(len(out), "Hold (Supertrend Neutral)", dtype=object)

        dist_pct = ((out["Close"] - out["supertrend"]).abs() / out["Close"] * 100.0).fillna(0.0)

        for i in range(len(out)):
            c_val = out["Close"].iloc[i]
            st_val = out["supertrend"].iloc[i]
            cur_dir = out["supertrend_dir"].iloc[i]

            if flipped_bullish.iloc[i]:
                is_strong = dist_pct.iloc[i] > 1.5
                signals[i] = 2 if is_strong else 1
                confidences[i] = 88.0 if is_strong else 82.0
                reasons[i] = f"{'Strong ' if is_strong else ''}Supertrend Flipped Bullish (Close {c_val:.2f} > ST {st_val:.2f})"
            elif flipped_bearish.iloc[i]:
                is_strong = dist_pct.iloc[i] > 1.5
                signals[i] = -2 if is_strong else -1
                confidences[i] = 88.0 if is_strong else 82.0
                reasons[i] = f"{'Strong ' if is_strong else ''}Supertrend Flipped Bearish (Close {c_val:.2f} < ST {st_val:.2f})"
            else:
                signals[i] = 0
                if cur_dir == 1:
                    confidences[i] = min(60.0 + float(dist_pct.iloc[i]) * 4, 80.0)
                    reasons[i] = f"Hold (Supertrend Bullish: Stop @ {st_val:.2f})"
                elif cur_dir == -1:
                    confidences[i] = min(60.0 + float(dist_pct.iloc[i]) * 4, 80.0)
                    reasons[i] = f"Hold (Supertrend Bearish: Stop @ {st_val:.2f})"

        out["signal"] = signals
        out["confidence"] = confidences
        out["reason"] = reasons
        return out
