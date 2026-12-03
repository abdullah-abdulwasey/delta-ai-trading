"""
Beginner Presets Module (Phase A)
Provides three beginner-friendly trading profiles: 'Cautious', 'Balanced', 'Active'.
Each preset maps transparently to existing strategy, risk sizing, and filter parameters.
"""

from typing import Dict, Any, NamedTuple


class PresetDefinition(NamedTuple):
    id: str
    name: str
    badge: str
    summary: str
    strategy_id: str
    strategy_params: Dict[str, Any]
    risk_per_trade_pct: float
    atr_multiplier: float
    r_multiple: float
    max_position_size_pct: float
    max_open_positions: int
    max_drawdown_pct: float
    daily_loss_limit_pct: float
    timeframe: str
    interval_seconds: int
    filters: Dict[str, bool]


BEGINNER_PRESETS: Dict[str, PresetDefinition] = {
    "cautious": PresetDefinition(
        id="cautious",
        name="Cautious (Recommended for Beginners)",
        badge="🛡️ Low Risk",
        summary="Minimal risk per trade (0.5%), daily candles, high-conviction trades with all market safety filters active.",
        strategy_id="sma_crossover",
        strategy_params={"fast_period": 20, "slow_period": 50},
        risk_per_trade_pct=0.5,
        atr_multiplier=2.5,
        r_multiple=2.0,
        max_position_size_pct=5.0,
        max_open_positions=4,
        max_drawdown_pct=3.0,
        daily_loss_limit_pct=2.0,
        timeframe="1d",
        interval_seconds=60,
        filters={"adx": {"enabled": True}, "volume": {"enabled": True}, "atr": {"enabled": True}, "regime": {"enabled": True}}
    ),
    "balanced": PresetDefinition(
        id="balanced",
        name="Balanced",
        badge="⚖️ Moderate",
        summary="Standard 1% risk per trade on 1-hour candles with steady trend-following rules.",
        strategy_id="ema_crossover",
        strategy_params={"fast_period": 12, "slow_period": 26},
        risk_per_trade_pct=1.0,
        atr_multiplier=2.0,
        r_multiple=2.0,
        max_position_size_pct=10.0,
        max_open_positions=6,
        max_drawdown_pct=5.0,
        daily_loss_limit_pct=3.0,
        timeframe="1h",
        interval_seconds=30,
        filters={"adx": {"enabled": True}, "volume": {"enabled": True}, "atr": {"enabled": True}, "regime": {"enabled": True}}
    ),
    "active": PresetDefinition(
        id="active",
        name="Active",
        badge="⚡ Dynamic",
        summary="More frequent signals on 15-minute candles with responsive momentum triggers.",
        strategy_id="supertrend",
        strategy_params={"period": 10, "multiplier": 3.0},
        risk_per_trade_pct=1.5,
        atr_multiplier=1.5,
        r_multiple=1.5,
        max_position_size_pct=15.0,
        max_open_positions=8,
        max_drawdown_pct=8.0,
        daily_loss_limit_pct=4.0,
        timeframe="15m",
        interval_seconds=15,
        filters={"adx": {"enabled": False}, "volume": {"enabled": True}, "atr": {"enabled": True}, "regime": {"enabled": True}}
    )
}


def apply_preset_to_engine(engine: Any, preset_id: str) -> PresetDefinition:
    """
    Applies a beginner preset to the underlying BotEngine without altering
    the execution safety architecture.
    """
    preset = BEGINNER_PRESETS.get(preset_id.lower(), BEGINNER_PRESETS["cautious"])

    # 1. Update Strategy
    engine.set_strategy(preset.strategy_id, preset.strategy_params)

    # 2. Update Filters
    engine.update_filters(preset.filters)

    # 3. Update Position Sizer & Risk Manager
    engine.position_sizer.risk_per_trade_pct = preset.risk_per_trade_pct
    engine.position_sizer.atr_multiplier = preset.atr_multiplier
    engine.position_sizer.r_multiple = preset.r_multiple
    engine.position_sizer.max_position_size_pct = preset.max_position_size_pct
    engine.position_sizer.max_open_positions = preset.max_open_positions

    engine.risk_manager.max_drawdown_pct = preset.max_drawdown_pct
    engine.risk_manager.daily_loss_limit_pct = preset.daily_loss_limit_pct

    # 4. Update Timeframe & Interval
    engine.update_config(
        timeframe=preset.timeframe,
        interval=preset.interval_seconds,
        max_drawdown=preset.max_drawdown_pct,
        max_position=preset.max_position_size_pct
    )

    return preset
