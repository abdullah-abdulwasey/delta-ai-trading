from abc import ABC, abstractmethod
from typing import Dict, Any, Optional, Tuple
import pandas as pd
import numpy as np
from strategies.indicators import calculate_adx, calculate_sma, calculate_atr

class BaseFilter(ABC):
    name: str = "Base Filter"
    description: str = ""

    def __init__(self, enabled: bool = True, **params):
        self.enabled = enabled
        self.params = params

    @abstractmethod
    def evaluate(
        self,
        df: pd.DataFrame,
        symbol: str,
        current_signal: int,
        context: Optional[Dict[str, Any]] = None
    ) -> Tuple[bool, str]:
        """
        Evaluates whether a candidate trade signal passes this filter.
        Returns:
        - passes: bool (True to allow, False to block)
        - reason: str (explanation if blocked)
        """
        pass

    def apply(
        self,
        df: pd.DataFrame,
        symbol: str = "TEST",
        context: Optional[Dict[str, Any]] = None
    ) -> pd.DataFrame:
        """Convenience method to apply this individual filter to a DataFrame."""
        pipeline = FilterPipeline([self])
        return pipeline.apply(df, symbol=symbol, context=context)

class ADXTrendFilter(BaseFilter):
    name = "ADX Trend Strength"
    description = "Blocks trend-following entries if ADX trend strength is below threshold (avoids sideways chop)"

    def __init__(self, enabled: bool = True, min_adx: float = 20.0, period: int = 14):
        super().__init__(enabled=enabled, min_adx=min_adx, period=period)
        self.min_adx = float(min_adx)
        self.period = int(period)

    def evaluate(
        self,
        df: pd.DataFrame,
        symbol: str,
        current_signal: int,
        context: Optional[Dict[str, Any]] = None
    ) -> Tuple[bool, str]:
        # Enforce entry-gating only: exits (Sell / Strong Sell) are never blocked
        if not self.enabled or current_signal <= 0:
            return True, ""

        if len(df) < self.period + 5:
            return True, ""

        adx, _, _ = calculate_adx(df, self.period)
        latest_adx = float(adx.iloc[-1])

        if latest_adx < self.min_adx:
            return False, f"ADX Trend Strength ({latest_adx:.1f} < {self.min_adx:.1f})"

        return True, ""

class VolumeConfirmationFilter(BaseFilter):
    name = "Volume Confirmation"
    description = "Requires current volume to be above a minimum multiplier of its 20-bar average"

    def __init__(self, enabled: bool = True, min_volume_ratio: float = 1.0, period: int = 20):
        super().__init__(enabled=enabled, min_volume_ratio=min_volume_ratio, period=period)
        self.min_volume_ratio = float(min_volume_ratio)
        self.period = int(period)

    def evaluate(
        self,
        df: pd.DataFrame,
        symbol: str,
        current_signal: int,
        context: Optional[Dict[str, Any]] = None
    ) -> Tuple[bool, str]:
        # Enforce entry-gating only: exits (Sell / Strong Sell) are never blocked
        if not self.enabled or current_signal <= 0:
            return True, ""

        # Auto-skip when volume is missing, zero, or NaN (e.g. forex / spot commodities)
        if (
            "Volume" not in df.columns or 
            df["Volume"] is None or
            df["Volume"].isna().all() or 
            (df["Volume"] == 0).all() or 
            float(df["Volume"].sum()) == 0.0
        ):
            return True, "Volume filter auto-skipped (Zero/NaN volume - Forex/Commodity)"

        if len(df) < self.period + 2:
            return True, ""

        vol_sma = calculate_sma(df["Volume"], self.period)
        avg_vol = float(vol_sma.iloc[-1])
        cur_vol = float(df["Volume"].iloc[-1])

        if avg_vol > 0:
            ratio = cur_vol / avg_vol
            if ratio < self.min_volume_ratio:
                return False, f"Volume Confirmation ({ratio:.2f}x < {self.min_volume_ratio:.2f}x avg)"

        return True, ""

class ATRVolatilityFilter(BaseFilter):
    name = "ATR Volatility Band"
    description = "Blocks trading when volatility is dangerously low (illiquid/flat) or abnormally high (erratic)"

    def __init__(self, enabled: bool = True, min_atr_pct: float = 0.3, max_atr_pct: float = 10.0, period: int = 14):
        super().__init__(enabled=enabled, min_atr_pct=min_atr_pct, max_atr_pct=max_atr_pct, period=period)
        self.min_atr_pct = float(min_atr_pct)
        self.max_atr_pct = float(max_atr_pct)
        self.period = int(period)

    def evaluate(
        self,
        df: pd.DataFrame,
        symbol: str,
        current_signal: int,
        context: Optional[Dict[str, Any]] = None
    ) -> Tuple[bool, str]:
        # Enforce entry-gating only: exits (Sell / Strong Sell) are never blocked
        if not self.enabled or current_signal <= 0:
            return True, ""

        if len(df) < self.period + 2:
            return True, ""

        # Timeframe-aware volatility band scaling (square-root of time relative to 1D)
        timeframe = (context or {}).get("timeframe", "1d").lower()
        tf_minutes = {"1d": 1440, "1h": 60, "15m": 15, "5m": 5}.get(timeframe, 1440)
        scale = np.sqrt(tf_minutes / 1440.0)
        eff_min_atr_pct = self.min_atr_pct * scale
        eff_max_atr_pct = self.max_atr_pct * scale

        atr_series = calculate_atr(df, self.period)
        cur_atr = float(atr_series.iloc[-1])
        cur_close = float(df["Close"].iloc[-1])

        if cur_close > 0:
            atr_pct = (cur_atr / cur_close) * 100.0
            if atr_pct < eff_min_atr_pct:
                return False, f"ATR Volatility Too Low ({atr_pct:.2f}% < {eff_min_atr_pct:.2f}% for {timeframe})"
            if atr_pct > eff_max_atr_pct:
                return False, f"ATR Volatility Too High ({atr_pct:.2f}% > {eff_max_atr_pct:.2f}% for {timeframe})"

        return True, ""

class MarketRegimeFilter(BaseFilter):
    name = "Market Regime (Benchmark 200 SMA)"
    description = "Blocks long buys if macro benchmark (SPY/NIFTY/BTC) trades below its long-term moving average"

    def __init__(self, enabled: bool = False, sma_period: int = 200):
        super().__init__(enabled=enabled, sma_period=sma_period)
        self.sma_period = int(sma_period)

    def evaluate(
        self,
        df: pd.DataFrame,
        symbol: str,
        current_signal: int,
        context: Optional[Dict[str, Any]] = None
    ) -> Tuple[bool, str]:
        # Enforce entry-gating only: exits (Sell / Strong Sell) are never blocked
        if not self.enabled or current_signal <= 0:
            return True, ""

        context = context or {}
        benchmark_df = context.get("benchmark_df")
        benchmark_symbol = context.get("benchmark_symbol", "SPY")
        is_stale = bool(context.get("stale", False))

        # FAIL CLOSED: If benchmark is missing, stale, or has fewer than required bars, block new entries
        if benchmark_df is None:
            return False, f"Market Regime ({benchmark_symbol} missing/unavailable - FAIL CLOSED)"

        if is_stale:
            return False, f"Market Regime ({benchmark_symbol} data stale - FAIL CLOSED)"

        if len(benchmark_df) < self.sma_period:
            return False, f"Market Regime ({benchmark_symbol} insufficient history: {len(benchmark_df)} < {self.sma_period} bars - FAIL CLOSED)"

        sma = calculate_sma(benchmark_df["Close"], self.sma_period)
        b_close = float(benchmark_df["Close"].iloc[-1])
        b_sma = float(sma.iloc[-1])

        if b_close < b_sma:
            return False, f"Market Regime ({benchmark_symbol} {b_close:.1f} < SMA{self.sma_period} {b_sma:.1f})"

        return True, ""

class FilterPipeline:
    """Composable filter pipeline that evaluates and applies all enabled filters to signals."""
    def __init__(self, filters: Optional[List[BaseFilter]] = None):
        self.custom_filters = filters
        if filters is not None:
            self.adx_filter = next((f for f in filters if isinstance(f, ADXTrendFilter)), ADXTrendFilter(enabled=False))
            self.volume_filter = next((f for f in filters if isinstance(f, VolumeConfirmationFilter)), VolumeConfirmationFilter(enabled=False))
            self.atr_filter = next((f for f in filters if isinstance(f, ATRVolatilityFilter)), ATRVolatilityFilter(enabled=False))
            self.regime_filter = next((f for f in filters if isinstance(f, MarketRegimeFilter)), MarketRegimeFilter(enabled=False))
        else:
            self.adx_filter = ADXTrendFilter(enabled=False)
            self.volume_filter = VolumeConfirmationFilter(enabled=False)
            self.atr_filter = ATRVolatilityFilter(enabled=False)
            self.regime_filter = MarketRegimeFilter(enabled=False)

    def get_filters(self) -> Dict[str, BaseFilter]:
        return {
            "adx": self.adx_filter,
            "volume": self.volume_filter,
            "atr": self.atr_filter,
            "regime": self.regime_filter
        }

    def configure(self, settings: Dict[str, Any]):
        for key, config in settings.items():
            if key in self.get_filters():
                filt = self.get_filters()[key]
                if isinstance(config, bool):
                    filt.enabled = config
                elif isinstance(config, dict):
                    filt.enabled = bool(config.get("enabled", filt.enabled))
                    for p_name, p_val in config.get("params", {}).items():
                        if hasattr(filt, p_name):
                            setattr(filt, p_name, p_val)

    def apply(
        self,
        df: pd.DataFrame,
        symbol: str = "TEST",
        context: Optional[Dict[str, Any]] = None
    ) -> pd.DataFrame:
        """
        Applies active filters to the generated signals.
        If any filter blocks a signal, sets signal = 0 and updates reason text.
        """
        if "signal" not in df.columns:
            return df

        out = df.copy()
        signals = out["signal"].values.copy()
        reasons = out["reason"].values.copy()
        confidences = out["confidence"].values.copy()

        # Evaluate on the latest bar
        latest_sig = signals[-1]
        active_list = self.custom_filters if self.custom_filters is not None else list(self.get_filters().values())
        if latest_sig != 0:
            for filt in active_list:
                if filt.enabled:
                    passes, block_reason = filt.evaluate(out, symbol, latest_sig, context)
                    if not passes:
                        signals[-1] = 0
                        confidences[-1] = 40.0
                        reasons[-1] = f"[Blocked by {block_reason}] {reasons[-1]}"
                        break
                    elif block_reason and "auto-skipped" in block_reason:
                        reasons[-1] = f"[{block_reason}] {reasons[-1]}"

        out["signal"] = signals
        out["reason"] = reasons
        out["confidence"] = confidences
        return out

    def filter(self, df: pd.DataFrame, symbol: str = "TEST", context: Optional[Dict[str, Any]] = None) -> pd.DataFrame:
        """Alias for apply()."""
        return self.apply(df, symbol=symbol, context=context)
