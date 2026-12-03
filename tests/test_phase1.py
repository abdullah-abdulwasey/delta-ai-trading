import unittest
import tempfile
import json
import os
from pathlib import Path

from risk.risk_manager import RiskManager
from execution.markets import (
    is_broker_compatible,
    suggest_broker_for_market,
    validate_market_broker_pair
)
from execution.broker_factory import (
    get_broker,
    SimulationBroker,
    get_us_market_clock_info,
    get_nse_market_clock_info,
    get_crypto_clock_info
)
from bot_engine import BotEngine, get_recommended_interval

class TestPhase1RiskAndBrokerCorrectness(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.state_file = Path(self.temp_dir.name) / "test_broker_state.json"

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_per_broker_peak_isolation(self):
        """Test that switching brokers never compares equity across accounts."""
        rm = RiskManager(max_drawdown_pct=5.0, state_file=self.state_file)
        
        # 1. Simulate Alpaca with $100,000 peak
        rm.set_active_broker("alpaca_paper")
        rm.update_peak(100000.0)
        self.assertEqual(rm.peak_portfolio_value, 100000.0)
        self.assertFalse(rm.is_trading_halted(100000.0))

        # 2. Switch to Binance with $50,000 equity (the bug scenario described by user!)
        rm.set_active_broker("binance_account")
        # In the bug, Binance was compared against Alpaca's $100,000 peak, causing 50% DD!
        # With our fix, Binance starts fresh with its own peak
        rm.update_peak(50000.0)
        self.assertEqual(rm.peak_portfolio_value, 50000.0)
        self.assertFalse(rm.is_trading_halted(50000.0))
        self.assertFalse(rm.trading_halted)

        # 3. Verify Alpaca's peak was preserved intact
        rm.set_active_broker("alpaca_paper")
        self.assertEqual(rm.peak_portfolio_value, 100000.0)

    def test_drawdown_circuit_breaker_and_halt_reason(self):
        """Test that exceeding drawdown triggers halt with detailed reason."""
        rm = RiskManager(max_drawdown_pct=5.0, state_file=self.state_file)
        rm.set_active_broker("test_broker")
        rm.update_peak(100000.0)

        # 4% drawdown: should NOT halt
        halted = rm.is_trading_halted(96000.0)
        self.assertFalse(halted)

        # 6% drawdown: should halt and provide reason
        halted = rm.is_trading_halted(94000.0)
        self.assertTrue(halted)
        self.assertTrue(rm.trading_halted)
        self.assertIn("Max drawdown 5.0% exceeded (6.00% DD)", rm.halt_reason)
        self.assertIn("Peak: $100,000.00", rm.halt_reason)
        self.assertIn("Current: $94,000.00", rm.halt_reason)

    def test_reset_peak_functionality(self):
        """Test reset peak clears halted state, resets watermark, and updates disk."""
        rm = RiskManager(max_drawdown_pct=5.0, state_file=self.state_file)
        rm.set_active_broker("alpaca_paper")
        rm.update_peak(100000.0)
        rm.is_trading_halted(90000.0) # 10% DD -> Halted!
        self.assertTrue(rm.trading_halted)

        # Reset peak to current equity
        new_peak = rm.reset_peak(new_peak=90000.0)
        self.assertEqual(new_peak, 90000.0)
        self.assertEqual(rm.peak_portfolio_value, 90000.0)
        self.assertFalse(rm.trading_halted)
        self.assertEqual(rm.halt_reason, "")

        # Verify disk persistence
        rm2 = RiskManager(max_drawdown_pct=5.0, state_file=self.state_file)
        rm2.set_active_broker("alpaca_paper")
        self.assertEqual(rm2.peak_portfolio_value, 90000.0)
        self.assertFalse(rm2.trading_halted)

    def test_market_broker_compatibility(self):
        """Test validation and auto-suggestion for market/broker pairs."""
        # US Stocks
        self.assertTrue(is_broker_compatible("US_STOCKS", "alpaca"))
        self.assertTrue(is_broker_compatible("US_STOCKS", "simulation"))
        self.assertFalse(is_broker_compatible("US_STOCKS", "zerodha"))
        self.assertFalse(is_broker_compatible("US_STOCKS", "binance"))

        # India NSE
        self.assertTrue(is_broker_compatible("INDIA_NSE", "zerodha"))
        self.assertTrue(is_broker_compatible("INDIA_NSE", "simulation"))
        self.assertFalse(is_broker_compatible("INDIA_NSE", "alpaca"))

        # Crypto 24/7
        self.assertTrue(is_broker_compatible("CRYPTO_247", "binance"))
        self.assertTrue(is_broker_compatible("CRYPTO_247", "simulation"))
        self.assertFalse(is_broker_compatible("CRYPTO_247", "alpaca"))

        # Pair validation error messages
        ok, msg = validate_market_broker_pair("INDIA_NSE", "alpaca")
        self.assertFalse(ok)
        self.assertIn("not compatible", msg)
        self.assertIn("ZERODHA", msg)

        # Auto suggestion
        self.assertEqual(suggest_broker_for_market("US_STOCKS"), "simulation")
        self.assertEqual(suggest_broker_for_market("INDIA_NSE"), "simulation")

    def test_market_clocks(self):
        """Test that market clocks report open/close and next schedule."""
        us_clk = get_us_market_clock_info()
        self.assertIn("is_open", us_clk)
        self.assertIn("next_open", us_clk)
        self.assertIn("next_close", us_clk)
        self.assertIn("US Equities", us_clk["description"])

        nse_clk = get_nse_market_clock_info()
        self.assertIn("is_open", nse_clk)
        self.assertIn("next_open", nse_clk)
        self.assertIn("NSE India", nse_clk["description"])

        crypto_clk = get_crypto_clock_info()
        self.assertTrue(crypto_clk["is_open"])
        self.assertIn("Continuous", crypto_clk["next_close"])

    def test_log_deduplication(self):
        """Test that repeated log messages are aggregated with [xN] count."""
        engine = BotEngine(market_preset="US_STOCKS", mode="simulation")
        engine.logs.clear()
        engine._last_log = None

        engine.log("Waiting for scan trigger...", "INFO")
        engine.log("Waiting for scan trigger...", "INFO")
        engine.log("Waiting for scan trigger...", "INFO")

        self.assertEqual(len(engine.logs), 1)
        self.assertIn("[x3]", engine.logs[0]["message"])

        # Different message creates a new entry
        engine.log("New cycle started.", "INFO")
        self.assertEqual(len(engine.logs), 2)
        self.assertEqual(engine.logs[1]["message"], "New cycle started.")

    def test_adaptive_scan_interval(self):
        """Test interval adaptation according to timeframe."""
        self.assertEqual(get_recommended_interval("1d"), 300)
        self.assertEqual(get_recommended_interval("1h"), 60)
        self.assertEqual(get_recommended_interval("15m"), 30)
        self.assertEqual(get_recommended_interval("5m"), 15)

        engine = BotEngine(timeframe="1d", interval_seconds=15)
        # Should adapt away from 15s for daily candles
        self.assertGreaterEqual(engine.interval_seconds, 60)

    def test_bot_engine_switch_broker_resets_circuit_breaker(self):
        """Test BotEngine switching between brokers isolates peak equity."""
        engine = BotEngine(market_preset="US_STOCKS", mode="simulation")
        engine.sim_cash = 100000.0
        engine.current_equity = 100000.0
        engine.risk_manager.update_peak(100000.0, engine.active_broker_key)

        # Switch to Binance for Crypto
        engine.set_market("CRYPTO_247")
        self.assertEqual(engine.mode, "simulation")
        self.assertEqual(engine.active_broker_key, "simulation_CRYPTO_247")
        # Ensure peak does not trip
        self.assertFalse(engine.risk_halted)

if __name__ == "__main__":
    unittest.main()
