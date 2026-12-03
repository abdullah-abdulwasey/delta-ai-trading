import pandas as pd
import numpy as np
from strategies.base import BaseStrategy, StrategyParam
from strategies.indicators import (
    calculate_ema,
    calculate_sma,
    calculate_rsi,
    calculate_macd,
    calculate_bollinger_bands,
    calculate_atr
)

class CompositeStrategy(BaseStrategy):
    name = "Multi-Factor Composite Score"
    description = "Institutional quantitative multi-factor model (0-100) fusing Trend, Momentum, Volume, and Volatility"
    param_specs = [
        StrategyParam("trend_weight", float, 30.0, min_val=0.0, max_val=100.0, description="Trend Factor Weight"),
        StrategyParam("momentum_weight", float, 30.0, min_val=0.0, max_val=100.0, description="Momentum Factor Weight"),
        StrategyParam("volume_weight", float, 20.0, min_val=0.0, max_val=100.0, description="Volume Factor Weight"),
        StrategyParam("volatility_weight", float, 20.0, min_val=0.0, max_val=100.0, description="Volatility Factor Weight"),
        StrategyParam("buy_threshold", float, 65.0, min_val=50.0, max_val=95.0, description="Buy Trigger Threshold (0-100)"),
        StrategyParam("sell_threshold", float, 35.0, min_val=5.0, max_val=50.0, description="Sell Trigger Threshold (0-100)"),
    ]

    @property
    def warmup_bars(self) -> int:
        return 35

    def generate(self, df: pd.DataFrame) -> pd.DataFrame:
        out = df.copy()
        w_trend = self.params["trend_weight"]
        w_mom = self.params["momentum_weight"]
        w_vol = self.params["volume_weight"]
        w_volat = self.params["volatility_weight"]
        buy_th = self.params["buy_threshold"]
        sell_th = self.params["sell_threshold"]
        total_w = max(w_trend + w_mom + w_vol + w_volat, 1.0)

        # 1. Trend Factor (0-100)
        ema12 = calculate_ema(out["Close"], 12)
        ema26 = calculate_ema(out["Close"], 26)
        trend_spread = (ema12 - ema26) / out["Close"].replace(0, np.nan) * 100.0
        # Clip spread to [-3%, +3%] and map to [0, 100]
        score_trend = np.clip((trend_spread + 3.0) / 6.0 * 100.0, 0.0, 100.0).fillna(50.0)

        # 2. Momentum Factor (0-100)
        rsi14 = calculate_rsi(out["Close"], 14)
        _, _, macd_hist = calculate_macd(out["Close"], 12, 26, 9)
        hist_norm = np.clip((macd_hist / out["Close"].replace(0, np.nan) * 100.0 + 1.0) / 2.0 * 100.0, 0.0, 100.0).fillna(50.0)
        score_mom = (0.6 * rsi14 + 0.4 * hist_norm).fillna(50.0)

        # 3. Volume Factor (0-100)
        if "Volume" in out.columns and out["Volume"].sum() > 0:
            vol_sma20 = calculate_sma(out["Volume"], 20).replace(0, np.nan)
            vol_ratio = (out["Volume"] / vol_sma20).fillna(1.0)
            price_change = out["Close"].pct_change().fillna(0.0)
            # Up-day with high volume is bullish; down-day with high volume is bearish
            vol_direction = np.where(price_change >= 0, np.clip(vol_ratio * 30.0 + 50.0, 50.0, 100.0), np.clip(50.0 - vol_ratio * 30.0, 0.0, 50.0))
            score_vol = pd.Series(vol_direction, index=out.index)
        else:
            score_vol = pd.Series(50.0, index=out.index)

        # 4. Volatility Factor (0-100)
        _, _, _, pct_b = calculate_bollinger_bands(out["Close"], 20, 2.0)
        score_volat = np.clip(pct_b * 100.0, 0.0, 100.0).fillna(50.0)

        # Composite Weighted Total
        composite_score = (
            w_trend * score_trend +
            w_mom * score_mom +
            w_vol * score_vol +
            w_volat * score_volat
        ) / total_w

        out["composite_score"] = composite_score
        out["score_trend"] = score_trend
        out["score_momentum"] = score_mom
        out["score_volume"] = score_vol
        out["score_volatility"] = score_volat

        signals = np.zeros(len(out), dtype=int)
        confidences = np.full(len(out), 50.0)
        reasons = np.full(len(out), "Hold (Neutral Composite)", dtype=object)

        for i in range(len(out)):
            s_val = composite_score.iloc[i]
            if pd.isna(s_val):
                continue

            t_sub = score_trend.iloc[i]
            m_sub = score_mom.iloc[i]
            v_sub = score_vol.iloc[i]
            vol_sub = score_volat.iloc[i]

            if s_val >= buy_th:
                is_strong = s_val >= 80.0
                signals[i] = 2 if is_strong else 1
                confidences[i] = min(75.0 + (s_val - buy_th) * 1.5, 99.0)
                reasons[i] = f"{'Strong ' if is_strong else ''}Composite Score {s_val:.1f}/100 [T:{t_sub:.0f} M:{m_sub:.0f} V:{v_sub:.0f} Vol:{vol_sub:.0f}]"
            elif s_val <= sell_th:
                is_strong = s_val <= 20.0
                signals[i] = -2 if is_strong else -1
                confidences[i] = min(75.0 + (sell_th - s_val) * 1.5, 99.0)
                reasons[i] = f"{'Strong ' if is_strong else ''}Composite Bearish {s_val:.1f}/100 [T:{t_sub:.0f} M:{m_sub:.0f} V:{v_sub:.0f} Vol:{vol_sub:.0f}]"
            else:
                signals[i] = 0
                dist_mid = abs(s_val - 50.0)
                confidences[i] = 50.0 + dist_mid * 0.8
                posture = "Bullish Posture" if s_val > 50 else "Bearish Posture"
                reasons[i] = f"Hold (Composite {s_val:.1f}/100 - {posture})"

        out["signal"] = signals
        out["confidence"] = confidences
        out["reason"] = reasons
        return out
