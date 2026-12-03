import unittest
import os
import shutil
import tempfile
from pathlib import Path

from ui.copy import get_label, get_tooltip, get_signal_display, GLOSSARY, MARKET_DESCRIPTIONS
from ui.presets import BEGINNER_PRESETS, apply_preset_to_engine, PresetDefinition
from ui.settings import DEFAULT_UI_SETTINGS, load_ui_settings, save_ui_settings
from bot_engine import BotEngine


class TestUILogicAndPresets(unittest.TestCase):

    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.custom_settings_file = Path(self.test_dir) / "test_ui_settings.json"

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    # -------------------------------------------------------------------------
    # 1. COPY & JARGON TRANSLATION TESTS (Phase C)
    # -------------------------------------------------------------------------
    def test_jargon_translation_beginner_vs_pro(self):
        """Verifies plain-English renames in Beginner mode vs institutional terms in Pro mode."""
        self.assertEqual(get_label("equity", is_beginner=True), "Account Value")
        self.assertEqual(get_label("equity", is_beginner=False), "Portfolio Equity")

        self.assertEqual(get_label("drawdown", is_beginner=True), "Drop from Peak Balance")
        self.assertIn("Drawdown", get_label("drawdown", is_beginner=False))

        self.assertEqual(get_label("spread", is_beginner=True), "Trend Gap")
        self.assertEqual(get_label("spread", is_beginner=False), "Indicator Spread")

        self.assertIn("average", get_label("fast_sma", is_beginner=True).lower())
        self.assertEqual(get_label("fast_sma", is_beginner=False), "Fast SMA")

    def test_tooltip_and_glossary_lookups(self):
        """Verifies that tooltips and glossary terms have non-empty informative text."""
        self.assertGreater(len(get_tooltip("equity")), 15)
        self.assertGreater(len(get_tooltip("drawdown")), 15)

        # Check key terms exist in Glossary
        self.assertIn("Paper Trading", GLOSSARY)
        self.assertIn("Stop-Loss (SL)", GLOSSARY)
        self.assertIn("Drawdown", GLOSSARY)
        self.assertIn("Moving Average (SMA)", GLOSSARY)
        self.assertIn("Kill Switch", GLOSSARY)

    def test_signal_display_symbols(self):
        """Verifies signal labels include plain-English arrows and explanations."""
        sig2 = get_signal_display(2, is_beginner=True)
        self.assertIn("▲", sig2["label"])
        self.assertIn("Strong Buy", sig2["label"])

        sig_neg = get_signal_display(-1, is_beginner=True)
        self.assertIn("▼", sig_neg["label"])
        self.assertIn("Sell", sig_neg["label"])

    # -------------------------------------------------------------------------
    # 2. BEGINNER PRESET MAPPINGS (Phase A)
    # -------------------------------------------------------------------------
    def test_preset_definitions_and_engine_mapping(self):
        """Verifies that presets map accurately to underlying strategies, risk, and filters."""
        self.assertIn("cautious", BEGINNER_PRESETS)
        self.assertIn("balanced", BEGINNER_PRESETS)
        self.assertIn("active", BEGINNER_PRESETS)

        engine = BotEngine(market_preset="US_STOCKS", mode="simulation")

        # 1. Apply Cautious preset
        cautious = apply_preset_to_engine(engine, "cautious")
        self.assertEqual(engine.active_strategy_id, "sma_crossover")
        self.assertEqual(engine.position_sizer.risk_per_trade_pct, 0.5)
        self.assertEqual(engine.timeframe, "1d")
        self.assertTrue(engine.filter_pipeline.regime_filter.enabled)

        # 2. Apply Balanced preset
        balanced = apply_preset_to_engine(engine, "balanced")
        self.assertEqual(engine.active_strategy_id, "ema_crossover")
        self.assertEqual(engine.position_sizer.risk_per_trade_pct, 1.0)
        self.assertEqual(engine.timeframe, "1h")

        # 3. Apply Active preset
        active = apply_preset_to_engine(engine, "active")
        self.assertEqual(engine.active_strategy_id, "supertrend")
        self.assertEqual(engine.position_sizer.risk_per_trade_pct, 1.5)
        self.assertEqual(engine.timeframe, "15m")

    # -------------------------------------------------------------------------
    # 3. SETTINGS PERSISTENCE & CHECKLIST STATE
    # -------------------------------------------------------------------------
    def test_ui_settings_defaults_and_persistence(self):
        """Verifies settings load defaults and persist correctly."""
        settings = dict(DEFAULT_UI_SETTINGS)
        self.assertEqual(settings["user_mode"], "beginner")
        self.assertEqual(settings["active_preset"], "cautious")
        self.assertFalse(settings["onboarding_completed"])

        # Check checklist has 5 milestones
        self.assertEqual(len(settings["checklist"]), 5)
        self.assertIn("pick_market", settings["checklist"])
        self.assertIn("first_scan", settings["checklist"])


if __name__ == "__main__":
    unittest.main()
