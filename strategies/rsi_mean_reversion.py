import pandas as pd
import numpy as np
from strategies.base import BaseStrategy, StrategyParam
from strategies.indicators import calculate_rsi

class RSIMeanReversionStrategy(BaseStrategy):
    name = "RSI Mean Reversion"
    description = "Oscillator momentum exhaustion strategy for identifying oversold bounces and overbought pullbacks"
    param_specs = [
        StrategyParam("rsi_period", int, 14, min_val=2, max_val=50, description="RSI Lookback Period"),
        StrategyParam("oversold", float, 30.0, min_val=10.0, max_val=45.0, description="Oversold Level (Buy)"),
        StrategyParam("overbought", float, 70.0, min_val=55.0, max_val=90.0, description="Overbought Level (Sell)"),
    ]

    @property
    def warmup_bars(self) -> int:
        return self.params["rsi_period"] + 5

    def generate(self, df: pd.DataFrame) -> pd.DataFrame:
        out = df.copy()
        period = self.params["rsi_period"]
        os_level = self.params["oversold"]
        ob_level = self.params["overbought"]

        out["rsi"] = calculate_rsi(out["Close"], period)
        prev_rsi = out["rsi"].shift(1)

        # Crossover / bounce signals
        cross_above_os = (prev_rsi <= os_level) & (out["rsi"] > os_level)
        deep_oversold = out["rsi"] < (os_level - 5.0)

        cross_below_ob = (prev_rsi >= ob_level) & (out["rsi"] < ob_level)
        deep_overbought = out["rsi"] > (ob_level + 5.0)

        signals = np.zeros(len(out), dtype=int)
        confidences = np.full(len(out), 50.0)
        reasons = np.full(len(out), "Hold (Neutral RSI)", dtype=object)

        for i in range(len(out)):
            rsi_val = out["rsi"].iloc[i]
            if pd.isna(rsi_val):
                continue

            if deep_oversold.iloc[i]:
                signals[i] = 2
                confidences[i] = min(88.0 + (os_level - rsi_val) * 0.8, 98.0)
                reasons[i] = f"Strong Buy (Extreme Oversold RSI: {rsi_val:.1f} < {os_level - 5:.1f})"
            elif cross_above_os.iloc[i]:
                signals[i] = 1
                confidences[i] = 80.0
                reasons[i] = f"Buy (RSI Bounced Above {os_level:.0f}: {rsi_val:.1f})"
            elif deep_overbought.iloc[i]:
                signals[i] = -2
                confidences[i] = min(88.0 + (rsi_val - ob_level) * 0.8, 98.0)
                reasons[i] = f"Strong Sell (Extreme Overbought RSI: {rsi_val:.1f} > {ob_level + 5:.1f})"
            elif cross_below_ob.iloc[i]:
                signals[i] = -1
                confidences[i] = 80.0
                reasons[i] = f"Sell (RSI Dipped Below {ob_level:.0f}: {rsi_val:.1f})"
            else:
                signals[i] = 0
                dist_mid = abs(rsi_val - 50.0)
                confidences[i] = 50.0 + dist_mid * 0.5
                bias = "Bullish" if rsi_val > 50 else "Bearish"
                reasons[i] = f"Hold (RSI {rsi_val:.1f} - {bias})"

        out["signal"] = signals
        out["confidence"] = confidences
        out["reason"] = reasons
        return out
