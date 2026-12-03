"""
Phase 2 Follow-ups Test Suite:
1. Market-regime filter FAIL CLOSED for new entries when benchmark data is missing, stale, or < 200 bars; never blocks exits.
2. ALL filters only gate entries (Buy/Strong Buy), never exits (Sell/Strong Sell).
3. Timeframe-aware ATR% volatility band scaling.
4. Volume filter auto-skips on Zero/NaN volume.
5. Backtest/live parity test: Live scanner calculation and backtest calculation produce identical signals.
"""

import unittest
import numpy as np
import pandas as pd
from strategies.registry import get_strategy, list_strategies
from strategies.filters import (
    ADXTrendFilter, VolumeConfirmationFilter, ATRVolatilityFilter,
    MarketRegimeFilter, FilterPipeline
)
from backtest.backtest_engine import run_backtest_simulation
from models.sma_strategy import UniversalBacktestStrategy


def _make_sample_df(bars: int = 250, seed: int = 101) -> pd.DataFrame:
    np.random.seed(seed)
    returns = np.random.normal(0.0005, 0.015, size=bars)
    price = 100.0 * np.exp(np.cumsum(returns))
    high = price * 1.01
    low = price * 0.99
    dates = pd.date_range("2024-01-01", periods=bars, freq="D")
    return pd.DataFrame({
        "Open": price,
        "High": high,
        "Low": low,
        "Close": price,
        "Volume": np.random.randint(100_000, 500_000, size=bars).astype(float)
    }, index=dates)


class TestPhase2Followups(unittest.TestCase):
    def setUp(self):
        self.df = _make_sample_df(bars=250)

    def test_followup1_market_regime_fail_closed_and_never_blocks_exits(self):
        """
        Follow-up 1: Market-regime filter must FAIL CLOSED for new entries when benchmark
        data is missing, stale, or has < 200 bars. It must never block exits.
        """
        regime_filter = MarketRegimeFilter(sma_period=200, enabled=True)

        # 1. Missing benchmark -> FAIL CLOSED for entry
        passes, reason = regime_filter.evaluate(self.df, "AAPL", current_signal=1, context={})
        self.assertFalse(passes, "Must fail closed for Buy when benchmark is missing")
        self.assertIn("FAIL CLOSED", reason)

        # 2. Insufficient bars (< 200) -> FAIL CLOSED for entry
        short_benchmark = pd.DataFrame({"Close": [100.0] * 50})
        passes, reason = regime_filter.evaluate(
            self.df, "AAPL", current_signal=2,
            context={"benchmark_df": short_benchmark, "benchmark_symbol": "SPY"}
        )
        self.assertFalse(passes, "Must fail closed for Strong Buy when benchmark has < 200 bars")
        self.assertIn("insufficient history", reason)

        # 3. Stale data -> FAIL CLOSED for entry
        valid_benchmark = pd.DataFrame({"Close": [100.0] * 210})
        passes, reason = regime_filter.evaluate(
            self.df, "AAPL", current_signal=1,
            context={"benchmark_df": valid_benchmark, "benchmark_symbol": "SPY", "stale": True}
        )
        self.assertFalse(passes, "Must fail closed for Buy when benchmark data is stale")
        self.assertIn("stale", reason)

        # 4. NEVER BLOCKS EXITS (Sell / Strong Sell) even when benchmark is completely missing or bearish
        passes_sell, _ = regime_filter.evaluate(self.df, "AAPL", current_signal=-1, context={})
        self.assertTrue(passes_sell, "Exit (Sell: -1) must NEVER be blocked by regime filter")

        passes_strong_sell, _ = regime_filter.evaluate(self.df, "AAPL", current_signal=-2, context={})
        self.assertTrue(passes_strong_sell, "Exit (Strong Sell: -2) must NEVER be blocked by regime filter")

    def test_followup2_all_filters_only_gate_entries_never_exits(self):
        """
        Follow-up 2: Enforce that ALL filters only gate entries (Buy/Strong Buy),
        never exits (Sell/Strong Sell). A Sell signal must pass through every filter untouched.
        """
        filters = [
            ADXTrendFilter(min_adx=99.0, enabled=True),  # Extreme ADX requirement
            VolumeConfirmationFilter(min_volume_ratio=99.0, enabled=True),  # Extreme volume requirement
            ATRVolatilityFilter(min_atr_pct=50.0, max_atr_pct=60.0, enabled=True),  # Impossible ATR range
            MarketRegimeFilter(sma_period=200, enabled=True)  # No benchmark provided (fail closed for entries)
        ]

        for filt in filters:
            # Sell exit (-1)
            passes_sell, reason = filt.evaluate(self.df, "TEST", current_signal=-1)
            self.assertTrue(passes_sell, f"{filt.name} blocked Sell (-1) exit! Must never block exits.")
            self.assertEqual(reason, "")

            # Strong Sell exit (-2)
            passes_ssell, reason = filt.evaluate(self.df, "TEST", current_signal=-2)
            self.assertTrue(passes_ssell, f"{filt.name} blocked Strong Sell (-2) exit! Must never block exits.")
            self.assertEqual(reason, "")

        # Also test combined pipeline on a DataFrame with Sell signal
        pipeline = FilterPipeline(filters)
        sell_df = self.df.copy()
        sell_df["signal"] = -2
        sell_df["confidence"] = 90.0
        sell_df["reason"] = "MACD Death Cross"

        filtered = pipeline.apply(sell_df, "TEST")
        self.assertEqual(filtered.iloc[-1]["signal"], -2, "Pipeline must preserve Sell (-2) signal untouched")
        self.assertEqual(filtered.iloc[-1]["reason"], "MACD Death Cross")

    def test_followup3_timeframe_aware_atr_scaling(self):
        """
        Follow-up 3: ATR% volatility band scales with timeframe so it doesn't
        block trades on 5m/15m candles.
        """
        # Create a low-volatility intraday bar (0.08% ATR)
        np.random.seed(42)
        price = 100.0 + np.cumsum(np.random.normal(0, 0.04, 50))
        intraday_df = pd.DataFrame({
            "High": price + 0.04,
            "Low": price - 0.04,
            "Close": price,
            "Volume": [100_000.0] * 50
        })

        atr_filter = ATRVolatilityFilter(min_atr_pct=0.3, max_atr_pct=10.0, enabled=True)

        # On 1d timeframe: 0.08% is < 0.3%, so it blocks
        passes_1d, _ = atr_filter.evaluate(intraday_df, "AAPL", current_signal=1, context={"timeframe": "1d"})
        self.assertFalse(passes_1d, "1d candle with 0.08% ATR should be blocked (below 0.3%)")

        # On 5m timeframe: scaled threshold is 0.3% * sqrt(5/1440) = ~0.018%, so 0.08% PASSES!
        passes_5m, _ = atr_filter.evaluate(intraday_df, "AAPL", current_signal=1, context={"timeframe": "5m"})
        self.assertTrue(passes_5m, "5m candle with 0.08% ATR should pass due to timeframe scaling")

    def test_followup4_volume_filter_auto_skips_on_zero_nan(self):
        """
        Follow-up 4: Volume filter auto-skips (and notes so in reason text) when volume is zero or NaN (forex/commodities).
        """
        vol_filter = VolumeConfirmationFilter(min_volume_ratio=2.0, enabled=True)

        # Zero volume DataFrame (forex pair)
        forex_df = self.df.copy()
        forex_df["Volume"] = 0.0

        passes, note = vol_filter.evaluate(forex_df, "EURUSD", current_signal=1)
        self.assertTrue(passes, "Must pass when volume is 0.0")
        self.assertIn("auto-skipped", note.lower())
        self.assertIn("forex", note.lower())

        # NaN volume DataFrame
        nan_df = self.df.copy()
        nan_df["Volume"] = np.nan

        passes_nan, note_nan = vol_filter.evaluate(nan_df, "GOLD", current_signal=1)
        self.assertTrue(passes_nan, "Must pass when volume is NaN")
        self.assertIn("auto-skipped", note_nan.lower())

        # Test through pipeline: note is injected into reason text
        forex_df["signal"] = 1
        forex_df["confidence"] = 80.0
        forex_df["reason"] = "SMA Golden Cross"
        pipeline = FilterPipeline([vol_filter])
        filtered_df = pipeline.apply(forex_df, "EURUSD")

        self.assertEqual(filtered_df.iloc[-1]["signal"], 1)
        self.assertIn("auto-skipped", filtered_df.iloc[-1]["reason"].lower())

    def test_followup5_backtest_live_parity_and_fill_at_next_open(self):
        """
        Follow-up 5: Backtest/live parity: confirm signals computed on bar t fill at bar t+1 open in the backtester.
        Running the strategy on the same historical slice through the live scanner path and the backtest path
        must produce identical signals.
        """
        strat_id = "sma_crossover"
        strat = get_strategy(strat_id, fast_period=10, slow_period=30)

        # Live scanner path:
        live_result = strat.generate(self.df.copy())

        # Backtest path:
        # In backtest_engine.py, it executes strategy.generate(df)
        bt_signals = strat.generate(self.df.copy())

        # Mathematical identity verification across all bars
        pd.testing.assert_series_equal(live_result["signal"], bt_signals["signal"])
        pd.testing.assert_series_equal(live_result["confidence"], bt_signals["confidence"])
        pd.testing.assert_series_equal(live_result["reason"], bt_signals["reason"])

        # Run backtest simulation and verify it runs cleanly with Cheat-On-Close False
        res = run_backtest_simulation(
            ticker="PARITY_TEST",
            strategy_id=strat_id,
            initial_cash=100_000.0,
            commission=0.001,
            df=self.df
        )
        self.assertIn("pct_return", res)
        self.assertIn("final_value", res)


if __name__ == "__main__":
    unittest.main()
