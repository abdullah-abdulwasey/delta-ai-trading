import pandas as pd
import numpy as np
from strategies.base import BaseStrategy, StrategyParam
from strategies.indicators import calculate_macd

class MACDStrategy(BaseStrategy):
    name = "MACD Trend Momentum"
    description = "Moving Average Convergence Divergence trend momentum system with zero-line and signal line triggers"
    param_specs = [
        StrategyParam("fast_period", int, 12, min_val=3, max_val=50, description="Fast EMA Window"),
        StrategyParam("slow_period", int, 26, min_val=10, max_val=100, description="Slow EMA Window"),
        StrategyParam("signal_period", int, 9, min_val=2, max_val=30, description="Signal Line Window"),
    ]

    @property
    def warmup_bars(self) -> int:
        return self.params["slow_period"] + self.params["signal_period"] + 5

    def generate(self, df: pd.DataFrame) -> pd.DataFrame:
        out = df.copy()
        fast_p = self.params["fast_period"]
        slow_p = self.params["slow_period"]
        sig_p = self.params["signal_period"]

        macd_line, sig_line, hist = calculate_macd(out["Close"], fast_p, slow_p, sig_p)
        out["macd"] = macd_line
        out["macd_signal"] = sig_line
        out["macd_hist"] = hist

        prev_macd = out["macd"].shift(1)
        prev_sig = out["macd_signal"].shift(1)
        prev_hist = out["macd_hist"].shift(1)

        bullish_cross = (prev_macd <= prev_sig) & (out["macd"] > out["macd_signal"])
        bearish_cross = (prev_macd >= prev_sig) & (out["macd"] < out["macd_signal"])

        signals = np.zeros(len(out), dtype=int)
        confidences = np.full(len(out), 50.0)
        reasons = np.full(len(out), "Hold (Neutral MACD)", dtype=object)

        for i in range(len(out)):
            m_val = out["macd"].iloc[i]
            s_val = out["macd_signal"].iloc[i]
            h_val = out["macd_hist"].iloc[i]

            if pd.isna(m_val) or pd.isna(s_val):
                continue

            if bullish_cross.iloc[i]:
                # If crossover occurs below zero line with expanding histogram, strong reversal
                is_strong = m_val < 0 and (prev_hist.iloc[i] is not None and h_val > prev_hist.iloc[i])
                signals[i] = 2 if is_strong else 1
                confidences[i] = 88.0 if is_strong else 80.0
                reasons[i] = f"{'Strong ' if is_strong else ''}MACD Bullish Cross ({m_val:.2f} > {s_val:.2f})"
            elif bearish_cross.iloc[i]:
                is_strong = m_val > 0 and (prev_hist.iloc[i] is not None and h_val < prev_hist.iloc[i])
                signals[i] = -2 if is_strong else -1
                confidences[i] = 88.0 if is_strong else 80.0
                reasons[i] = f"{'Strong ' if is_strong else ''}MACD Bearish Cross ({m_val:.2f} < {s_val:.2f})"
            else:
                signals[i] = 0
                if h_val > 0:
                    confidences[i] = 60.0
                    reasons[i] = f"Hold (MACD Bullish Momentum: Hist +{h_val:.2f})"
                elif h_val < 0:
                    confidences[i] = 60.0
                    reasons[i] = f"Hold (MACD Bearish Momentum: Hist {h_val:.2f})"

        out["signal"] = signals
        out["confidence"] = confidences
        out["reason"] = reasons
        return out
