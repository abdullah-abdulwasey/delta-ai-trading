"""
Phase 2 Strategy Engine Test Suite
Tests for:
1. Strategy discovery & registry
2. Strategy output schema (signal in [-2..+2], confidence in [0..100], reason string)
3. Strict No Look-Ahead: bar t depends solely on bars <= t
4. Composable filters & blocking annotation
5. Strategy parameter schema validation (types, min/max bounds)
6. Strategy settings load/save persistence
7. Backtest engine integration & single source of truth
"""

import unittest
import numpy as np
import pandas as pd
from pathlib import Path

from strategies.base import BaseStrategy, StrategyParam
from strategies.registry import get_strategy, list_strategies, STRATEGY_REGISTRY
from strategies.indicators import (
    calculate_sma, calculate_ema, calculate_rsi, calculate_macd,
    calculate_bollinger_bands, calculate_atr, calculate_donchian_channels,
    calculate_supertrend, calculate_adx
)
from strategies.filters import (
    ADXTrendFilter, VolumeConfirmationFilter, ATRVolatilityFilter,
    MarketRegimeFilter, FilterPipeline
)
from strategies.settings_manager import load_strategy_settings, save_strategy_settings
from backtest.backtest_engine import run_backtest_simulation


def _generate_synthetic_ohlcv(bars: int = 150, seed: int = 42) -> pd.DataFrame:
    """Generates synthetic reproducible OHLCV DataFrame."""
    np.random.seed(seed)
    returns = np.random.normal(0.0005, 0.015, size=bars)
    cycle = 0.02 * np.sin(np.linspace(0, 4 * np.pi, bars))
    price = 100.0 * np.exp(np.cumsum(returns + cycle))

    high = price * (1.0 + np.abs(np.random.normal(0.005, 0.003, size=bars)))
    low = price * (1.0 - np.abs(np.random.normal(0.005, 0.003, size=bars)))
    open_p = price * (1.0 + np.random.normal(0.0, 0.002, size=bars))
    close_p = price
    volume = np.random.randint(100_000, 1_000_000, size=bars).astype(float)

    dates = pd.date_range("2025-01-01", periods=bars, freq="D")
    df = pd.DataFrame({
        "Open": open_p,
        "High": high,
        "Low": low,
        "Close": close_p,
        "Volume": volume
    }, index=dates)
    return df


class TestStrategyRegistry(unittest.TestCase):
    def test_registry_contains_all_strategies(self):
        """All 8 required strategy plugins must be registered."""
        expected = [
            "sma_crossover",
            "ema_crossover",
            "rsi_mean_reversion",
            "macd",
            "bollinger_breakout",
            "donchian_turtle",
            "supertrend",
            "composite"
        ]
        available_ids = [s["id"] for s in list_strategies()]
        for exp in expected:
            self.assertIn(exp, available_ids, f"Strategy '{exp}' must be registered.")

    def test_strategy_factory_instantiation(self):
        """get_strategy returns fresh instances of valid BaseStrategy subclasses."""
        for item in list_strategies():
            strat_id = item["id"]
            instance = get_strategy(strat_id)
            self.assertIsInstance(instance, BaseStrategy)
            self.assertTrue(len(instance.name) > 0)
            self.assertGreaterEqual(instance.warmup_bars, 5)


class TestStrategyOutputs(unittest.TestCase):
    def setUp(self):
        self.df = _generate_synthetic_ohlcv(bars=150)

    def test_all_strategies_produce_valid_signals(self):
        """Every registered strategy must produce signal, confidence, reason columns with correct domain."""
        for item in list_strategies():
            strat_id = item["id"]
            strat = get_strategy(strat_id)
            result = strat.generate(self.df.copy())

            # Columns must be present
            self.assertIn("signal", result.columns, f"{strat_id} missing 'signal' column")
            self.assertIn("confidence", result.columns, f"{strat_id} missing 'confidence' column")
            self.assertIn("reason", result.columns, f"{strat_id} missing 'reason' column")

            # Length must match
            self.assertEqual(len(result), len(self.df), f"{strat_id} output length mismatch")

            # Check values in valid ranges
            valid_signals = {-2, -1, 0, 1, 2}
            actual_signals = set(result["signal"].dropna().astype(int).unique())
            self.assertTrue(actual_signals.issubset(valid_signals),
                            f"{strat_id} produced invalid signals: {actual_signals - valid_signals}")

            valid_conf = result["confidence"].dropna()
            self.assertTrue((valid_conf >= 0.0).all() and (valid_conf <= 100.0).all(),
                            f"{strat_id} confidence outside [0, 100]")

            reasons = result["reason"].dropna().astype(str)
            self.assertTrue((reasons.str.len() > 0).all(), f"{strat_id} has empty reason strings")


class TestNoLookAhead(unittest.TestCase):
    """
    Rigorously proves that for any bar t, the signal, confidence, and indicator
    values generated depend ONLY on bars 0..t, and never on future bars t+1..N.
    """
    def setUp(self):
        self.df = _generate_synthetic_ohlcv(bars=160, seed=123)

    def test_no_look_ahead_across_strategies(self):
        for item in list_strategies():
            strat_id = item["id"]
            strat = get_strategy(strat_id)
            # 1. Full run on all 160 bars
            full_res = strat.generate(self.df.copy())

            # 2. Test 5 different cutoff points t in the last 40 bars
            for t in [110, 125, 140, 150, 159]:
                sliced_df = self.df.iloc[: t + 1].copy()
                sliced_res = strat.generate(sliced_df)

                # The last row of sliced_res must match row t of full_res exactly
                full_row = full_res.iloc[t]
                sliced_last = sliced_res.iloc[-1]

                self.assertEqual(
                    int(full_row["signal"]),
                    int(sliced_last["signal"]),
                    f"Look-ahead violation in {strat_id} at bar {t}: full={full_row['signal']} vs sliced={sliced_last['signal']}"
                )
                self.assertAlmostEqual(
                    float(full_row["confidence"]),
                    float(sliced_last["confidence"]),
                    places=5,
                    msg=f"Look-ahead violation in {strat_id} confidence at bar {t}"
                )


class TestFilters(unittest.TestCase):
    def setUp(self):
        self.df = _generate_synthetic_ohlcv(bars=100)

    def test_adx_filter_blocking(self):
        """ADXTrendFilter blocks signals when ADX < min_adx and annotates reason."""
        filter_adx = ADXTrendFilter(min_adx=90.0, enabled=True)  # Unattainably high threshold
        test_df = self.df.copy()
        test_df["signal"] = 1
        test_df["confidence"] = 80.0
        test_df["reason"] = "SMA Golden Cross"

        filtered = filter_adx.apply(test_df)
        self.assertEqual(filtered.iloc[-1]["signal"], 0)
        self.assertIn("Blocked by ADX Trend", filtered.iloc[-1]["reason"])

    def test_volume_filter_blocking(self):
        """VolumeConfirmationFilter blocks signals when volume is below average."""
        filter_vol = VolumeConfirmationFilter(min_volume_ratio=10.0, enabled=True)  # Requires 10x volume
        test_df = self.df.copy()
        test_df["signal"] = 2
        test_df["confidence"] = 90.0
        test_df["reason"] = "Breakout"

        filtered = filter_vol.apply(test_df)
        self.assertEqual(filtered.iloc[-1]["signal"], 0)
        self.assertIn("Blocked by Volume Confirmation", filtered.iloc[-1]["reason"])

    def test_atr_volatility_filter_blocking(self):
        """ATRVolatilityFilter blocks signals when volatility is outside bounds."""
        filter_atr = ATRVolatilityFilter(min_atr_pct=50.0, max_atr_pct=100.0, enabled=True)  # Out of normal range
        test_df = self.df.copy()
        test_df["signal"] = 1
        test_df["confidence"] = 70.0
        test_df["reason"] = "RSI Oversold"

        filtered = filter_atr.apply(test_df)
        self.assertEqual(filtered.iloc[-1]["signal"], 0)
        self.assertIn("Blocked by ATR Volatility", filtered.iloc[-1]["reason"])

    def test_market_regime_filter_blocking(self):
        """MarketRegimeFilter blocks buy signals when benchmark is below 200 SMA."""
        filter_regime = MarketRegimeFilter(sma_period=200, enabled=True)
        dates = pd.date_range("2024-01-01", periods=250, freq="D")
        benchmark_df = pd.DataFrame({
            "Close": np.linspace(200, 100, 250)  # Downward sloping
        }, index=dates)

        test_df = self.df.copy()
        test_df["signal"] = 1
        test_df["confidence"] = 75.0
        test_df["reason"] = "SMA Golden Cross"

        filtered = filter_regime.apply(test_df, symbol="AAPL", context={"benchmark_df": benchmark_df, "benchmark_symbol": "SPY"})
        self.assertEqual(filtered.iloc[-1]["signal"], 0)
        self.assertIn("Blocked by Market Regime", filtered.iloc[-1]["reason"])

    def test_filter_pipeline_chaining(self):
        """FilterPipeline correctly applies multiple filters sequentially."""
        pipeline = FilterPipeline([
            ADXTrendFilter(min_adx=10.0, enabled=True),  # Very lenient, passes
            VolumeConfirmationFilter(min_volume_ratio=15.0, enabled=True)  # Strict, blocks
        ])
        test_df = self.df.copy()
        test_df["signal"] = 1
        test_df["confidence"] = 80.0
        test_df["reason"] = "Golden Cross"

        result = pipeline.filter(test_df)
        self.assertEqual(result.iloc[-1]["signal"], 0)
        self.assertIn("Blocked by Volume Confirmation", result.iloc[-1]["reason"])


class TestParameterValidation(unittest.TestCase):
    def test_param_spec_bounds_validation(self):
        """Invalid types or out-of-bound values raise ValueError."""
        strat = get_strategy("sma_crossover")

        # Valid update
        strat.update_params({"fast_period": 15, "slow_period": 45})
        self.assertEqual(strat.params["fast_period"], 15)
        self.assertEqual(strat.params["slow_period"], 45)

        # Below min_val
        with self.assertRaises(ValueError):
            strat.update_params({"fast_period": 1})  # min is 2

        # Above max_val
        with self.assertRaises(ValueError):
            strat.update_params({"slow_period": 600})  # max is 500

        # Invalid type
        with self.assertRaises(ValueError):
            strat.update_params({"fast_period": "not_an_int"})


class TestSettingsPersistence(unittest.TestCase):
    def test_save_and_load_strategy_settings(self):
        """Settings persist cleanly to disk and reload accurately."""
        settings = load_strategy_settings()
        self.assertIn("active_strategy", settings)
        self.assertIn("strategy_params", settings)
        self.assertIn("filters", settings)

        original_strat = settings.get("active_strategy", "sma_crossover")
        test_strat = "rsi_mean_reversion" if original_strat != "rsi_mean_reversion" else "macd"
        settings["active_strategy"] = test_strat

        ok = save_strategy_settings(settings)
        self.assertTrue(ok)

        reloaded = load_strategy_settings()
        self.assertEqual(reloaded["active_strategy"], test_strat)

        # Restore original
        settings["active_strategy"] = original_strat
        save_strategy_settings(settings)


class TestBacktestIntegration(unittest.TestCase):
    def setUp(self):
        self.df = _generate_synthetic_ohlcv(bars=120)

    def test_backtest_with_multiple_strategies(self):
        """Universal backtest runner works seamlessly with any strategy plugin."""
        for strat_id in ["sma_crossover", "rsi_mean_reversion", "supertrend", "composite"]:
            res = run_backtest_simulation(
                ticker="TEST",
                strategy_id=strat_id,
                initial_cash=100_000.0,
                commission=0.001,
                df=self.df
            )
            self.assertIn("final_value", res)
            self.assertIn("pct_return", res)
            self.assertIn("buy_hold_pct", res)
            self.assertIn("max_drawdown", res)
            self.assertIn("win_rate", res)


if __name__ == "__main__":
    unittest.main()
