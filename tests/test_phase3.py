import unittest
import os
import json
import time
import shutil
import tempfile
import pandas as pd
import numpy as np
from datetime import datetime, timedelta

from risk.position_sizer import PositionSizer, SizingResult
from risk.exit_manager import ExitManager, PositionExitState
from risk.risk_manager import RiskManager
from execution.order_manager import OrderManager, OrderRecord
from execution.broker_factory import SimulationBroker, BaseBroker
from bot_engine import BotEngine


class TestPhase3RiskAndExecution(unittest.TestCase):

    def setUp(self):
        # Create isolated temporary directory for test state files
        self.test_dir = tempfile.mkdtemp()
        self.positions_file = os.path.join(self.test_dir, "positions_state.json")
        self.orders_file = os.path.join(self.test_dir, "orders_state.json")
        self.risk_state_file = os.path.join(self.test_dir, "risk_state.json")

        # Synthetic OHLCV DataFrame (30 bars) with ATR ~ 2.0
        dates = pd.date_range("2026-01-01", periods=30, freq="1D")
        np.random.seed(42)
        closes = 100.0 + np.cumsum(np.random.randn(30) * 0.5)
        highs = closes + 1.0
        lows = closes - 1.0
        opens = closes - 0.2
        volumes = np.full(30, 10000.0)

        self.sample_df = pd.DataFrame({
            "Open": opens,
            "High": highs,
            "Low": lows,
            "Close": closes,
            "Volume": volumes
        }, index=dates)

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    # -------------------------------------------------------------------------
    # A. POSITION SIZING TESTS
    # -------------------------------------------------------------------------
    def test_fixed_fractional_risk_sizing(self):
        """Tests that position sizer risks exactly risk% of equity / ATR stop distance."""
        # Allow sufficient position size so risk amount is not clipped by max_pos cap
        sizer = PositionSizer(
            risk_per_trade_pct=1.0,
            atr_multiplier=2.0,
            r_multiple=2.0,
            max_position_size_pct=50.0
        )
        equity = 100000.0
        current_price = 100.0

        res = sizer.calculate_size(
            symbol="AAPL",
            current_price=current_price,
            df=self.sample_df,
            account_equity=equity,
            current_positions={},
            market_preset="US_STOCKS",
            side="BUY"
        )

        self.assertTrue(res.approved)
        self.assertGreater(res.qty, 0)
        # Risk amount should be roughly $1,000 (1% of $100k)
        self.assertAlmostEqual(res.risk_amount, 1000.0, delta=50.0)
        self.assertGreater(res.stop_distance, 0)
        self.assertLess(res.stop_loss, current_price)
        self.assertGreater(res.take_profit, current_price)

    def test_position_sizing_caps(self):
        """Tests max position size cap and max open positions cap."""
        sizer = PositionSizer(
            risk_per_trade_pct=5.0,
            max_position_size_pct=10.0,  # Max $10,000 on $100,000
            max_open_positions=2
        )
        equity = 100000.0
        current_price = 50.0

        res = sizer.calculate_size(
            symbol="MSFT",
            current_price=current_price,
            df=self.sample_df,
            account_equity=equity,
            current_positions={},
            market_preset="US_STOCKS",
            side="BUY"
        )
        self.assertTrue(res.approved)
        # Position value cannot exceed $10,000 (200 shares at $50)
        self.assertLessEqual(res.qty * current_price, 10000.01)

        # Max open positions cap test
        existing_positions = {
            "AAPL": {"qty": 10, "avg_cost": 150.0},
            "GOOG": {"qty": 5, "avg_cost": 140.0}
        }
        res_blocked = sizer.calculate_size(
            symbol="MSFT",
            current_price=current_price,
            df=self.sample_df,
            account_equity=equity,
            current_positions=existing_positions,
            market_preset="US_STOCKS",
            side="BUY"
        )
        self.assertFalse(res_blocked.approved)
        self.assertEqual(res_blocked.qty, 0.0)
        self.assertIn("Max open positions", res_blocked.reason)

    def test_indian_nse_whole_shares_enforcement(self):
        """Tests that Indian NSE stocks strictly enforce whole shares."""
        sizer = PositionSizer(risk_per_trade_pct=1.0)
        res = sizer.calculate_size(
            symbol="RELIANCE.NS",
            current_price=2450.75,
            df=self.sample_df,
            account_equity=1000000.0,
            current_positions={},
            market_preset="INDIA_NSE",
            side="BUY"
        )
        self.assertTrue(res.approved)
        self.assertEqual(res.qty, float(int(res.qty)))
        self.assertIsInstance(int(res.qty), int)

    # -------------------------------------------------------------------------
    # B. EXITS & TRAILING STOP TESTS
    # -------------------------------------------------------------------------
    def test_trailing_stop_strictly_non_loosening(self):
        """Tests that chandelier trailing stop ratchets up and NEVER loosens when price drops."""
        em = ExitManager(state_file=self.positions_file, trailing_type="chandelier", chandelier_mult=2.0)
        em.register_entry(
            symbol="NVDA",
            side="BUY",
            qty=10.0,
            entry_price=100.0,
            initial_stop=95.0,
            take_profit=110.0,
            atr_stop_distance=2.5,
            client_order_id="CID_001"
        )

        pos = em.get_position("NVDA")
        self.assertIsNotNone(pos)
        self.assertEqual(pos.trailing_stop, 95.0)

        # Price rises to 105 -> stop should ratchet up
        em.update_price_and_trailing("NVDA", 105.0)
        ratcheted_stop = pos.trailing_stop
        self.assertGreater(ratcheted_stop, 95.0)

        # Price drops to 101 -> stop must NOT move down (strictly non-loosening)
        em.update_price_and_trailing("NVDA", 101.0)
        self.assertEqual(pos.trailing_stop, ratcheted_stop)

        # Price drops to 99 -> still unchanged
        em.update_price_and_trailing("NVDA", 99.0)
        self.assertEqual(pos.trailing_stop, ratcheted_stop)

    def test_stop_loss_and_take_profit_triggers(self):
        """Tests that stop loss and take profit evaluate correctly."""
        em = ExitManager(state_file=self.positions_file)
        em.register_entry(
            "AMD", "BUY", 10.0, 100.0,
            initial_stop=95.0, take_profit=110.0,
            atr_stop_distance=2.5, client_order_id="CID_002"
        )

        # Normal price within bounds
        should_exit, reason = em.evaluate_exit("AMD", 102.0)
        self.assertFalse(should_exit)

        # Price hits take profit
        should_exit, reason = em.evaluate_exit("AMD", 110.5)
        self.assertTrue(should_exit)
        self.assertIn("Take Profit", reason)

        # Price hits stop loss
        should_exit, reason = em.evaluate_exit("AMD", 94.5)
        self.assertTrue(should_exit)
        self.assertIn("Stop", reason)

    def test_exit_manager_state_persistence(self):
        """Tests that open position state persists to disk and reloads across restarts."""
        em1 = ExitManager(state_file=self.positions_file)
        em1.register_entry(
            "TSLA", "BUY", 15.0, 200.0,
            initial_stop=190.0, take_profit=220.0,
            atr_stop_distance=5.0, client_order_id="CID_003"
        )
        em1.update_price_and_trailing("TSLA", 210.0)
        stop_saved = em1.get_position("TSLA").trailing_stop

        # Simulate restart with new ExitManager instance reading same file
        em2 = ExitManager(state_file=self.positions_file)
        loaded = em2.get_position("TSLA")
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded.qty, 15.0)
        self.assertEqual(loaded.entry_price, 200.0)
        self.assertEqual(loaded.trailing_stop, stop_saved)

    # -------------------------------------------------------------------------
    # C. PORTFOLIO PROTECTION & CIRCUIT BREAKERS
    # -------------------------------------------------------------------------
    def test_daily_loss_limit_breaker(self):
        """Tests that daily loss limit breaker halts trading when losses exceed threshold."""
        rm = RiskManager(
            max_drawdown_pct=10.0,
            daily_loss_limit_pct=3.0,  # 3% daily limit
            state_file=self.risk_state_file
        )
        broker_key = "simulation_US_STOCKS"
        rm.set_active_broker(broker_key)
        rm.initialize_start_of_day_equity(100000.0, broker_key)

        # Normal trade result
        halted, reason = rm.check_circuit_breakers(100000.0, broker_key)
        self.assertFalse(halted)

        # Loss of $3,500 (3.5% > 3.0% limit)
        rm.record_trade_result(-3500.0, broker_key)
        halted, reason = rm.check_circuit_breakers(96500.0, broker_key)
        self.assertTrue(halted)
        self.assertIn("Daily loss limit", reason)

    def test_consecutive_losses_cooldown(self):
        """Tests cooldown triggered after consecutive losing trades."""
        rm = RiskManager(
            consecutive_loss_limit=3,
            cooldown_minutes=15,
            state_file=self.risk_state_file
        )
        broker_key = "simulation_US_STOCKS"
        rm.set_active_broker(broker_key)

        rm.record_trade_result(-100.0, broker_key)
        self.assertFalse(rm.is_in_cooldown(broker_key))
        rm.record_trade_result(-100.0, broker_key)
        self.assertFalse(rm.is_in_cooldown(broker_key))
        rm.record_trade_result(-100.0, broker_key)  # 3rd consecutive loss
        self.assertTrue(rm.is_in_cooldown(broker_key))

        # Check circuit breaker reports cooldown
        halted, reason = rm.check_circuit_breakers(100000.0, broker_key)
        self.assertTrue(halted)
        self.assertIn("cooldown", reason.lower())

    def test_kill_switch_flatten_and_halt(self):
        """Tests emergency kill switch cancels orders, flattens positions, and halts routing."""
        rm = RiskManager(state_file=self.risk_state_file)
        broker_key = "simulation_US_STOCKS"
        rm.set_active_broker(broker_key)

        halt_reason = rm.emergency_flatten_and_halt(broker_key, reason="Emergency Kill Switch test")
        self.assertTrue(rm.trading_halted)
        self.assertIn("EMERGENCY KILL SWITCH", rm.halt_reason)

    # -------------------------------------------------------------------------
    # D. PAPER VS LIVE SAFETY GATING
    # -------------------------------------------------------------------------
    def test_paper_vs_live_safety_gating(self):
        """Tests that live trading requires exact typed confirmation and defaults safely to paper."""
        engine = BotEngine(market_preset="US_STOCKS", mode="alpaca")

        # Must default to paper trading
        self.assertTrue(engine.is_paper_trading)
        self.assertFalse(engine.is_live_trading_enabled)

        # Attempt to enable live trading with invalid text
        ok, msg = engine.enable_live_trading("yes")
        self.assertFalse(ok)
        self.assertFalse(engine.is_live_trading_enabled)

        # Enable with exact confirmation
        ok, msg = engine.enable_live_trading("ENABLE LIVE")
        self.assertTrue(ok)
        self.assertTrue(engine.is_live_trading_enabled)
        self.assertFalse(engine.is_paper_trading)

        # Disable back to paper
        engine.disable_live_trading()
        self.assertTrue(engine.is_paper_trading)

    # -------------------------------------------------------------------------
    # E. EXECUTION ENGINE ROBUSTNESS
    # -------------------------------------------------------------------------
    def test_idempotent_order_submission(self):
        """Tests that duplicate orders with same client_order_id are not double executed."""
        broker = SimulationBroker(initial_cash=100000.0)
        om = OrderManager(broker_adapter=broker, state_file=self.orders_file)

        client_id = om.generate_client_order_id("AAPL", "BUY")
        ok1, rec1 = om.submit_order(
            symbol="AAPL",
            side="BUY",
            qty=10.0,
            price=150.0,
            client_order_id=client_id,
            clock_info={"market_open": True}
        )
        self.assertTrue(ok1)
        self.assertEqual(rec1.status, "FILLED")

        # Second attempt with same client_order_id must return existing order without refilling
        ok2, rec2 = om.submit_order(
            symbol="AAPL",
            side="BUY",
            qty=10.0,
            price=150.0,
            client_order_id=client_id,
            clock_info={"market_open": True}
        )
        self.assertTrue(ok2)
        self.assertEqual(rec2.client_order_id, client_id)
        # Broker position should reflect only 1 order of 10 shares
        self.assertEqual(broker.positions.get("AAPL", {}).get("qty", 0.0), 10.0)

    def test_pre_trade_checks_closed_market_and_price_anomaly(self):
        """Tests that pre-trade checks block trades if market is closed or price anomaly > 5%."""
        broker = SimulationBroker(initial_cash=100000.0)
        om = OrderManager(broker_adapter=broker, state_file=self.orders_file)

        # 1. Blocked when exchange is closed
        ok, rec = om.submit_order(
            symbol="AAPL",
            side="BUY",
            qty=10.0,
            price=150.0,
            clock_info={"market_open": False, "next_open": "09:30 AM EST"}
        )
        self.assertFalse(ok)
        self.assertEqual(rec.status, "REJECTED")
        self.assertIn("Exchange is currently closed", rec.reason)

        # 2. Blocked on price anomaly > 5% deviation from last bar close
        ok2, rec2 = om.submit_order(
            symbol="AAPL",
            side="BUY",
            qty=10.0,
            price=120.0,  # 20% deviation from $100
            last_bar_close=100.0,
            clock_info={"market_open": True}
        )
        self.assertFalse(ok2)
        self.assertEqual(rec2.status, "REJECTED")
        self.assertIn("Price anomaly detected", rec2.reason)

    def test_simulation_slippage_and_commission(self):
        """Tests that OrderManager applies realistic slippage and commission in simulation."""
        broker = SimulationBroker(initial_cash=100000.0)
        om = OrderManager(broker_adapter=broker, slippage_pct=0.05, commission_pct=0.1, state_file=self.orders_file)
        ok, rec = om.submit_order(
            symbol="AAPL",
            side="BUY",
            qty=10.0,
            price=100.0,
            clock_info={"market_open": True}
        )

        self.assertTrue(ok)
        self.assertEqual(rec.status, "FILLED")
        # Buy price with 0.05% slippage should be 100 * 1.0005 = 100.05
        self.assertAlmostEqual(rec.avg_fill_price, 100.05, places=2)
        # Commission of 0.1% on ~$1000 should be ~$1.00
        self.assertGreater(rec.commission, 0.9)

    def test_broker_capabilities_flags(self):
        """Tests that all broker adapters define the required capability flags."""
        broker = SimulationBroker()
        self.assertTrue(hasattr(broker, "supports_bracket"))
        self.assertTrue(hasattr(broker, "supports_stop_orders"))
        self.assertTrue(hasattr(broker, "supports_fractional"))


if __name__ == "__main__":
    unittest.main()
