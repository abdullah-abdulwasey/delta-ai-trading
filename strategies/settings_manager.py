import json
from pathlib import Path
from typing import Dict, Any, Optional
from utils.paths import get_data_dir

SETTINGS_FILE = get_data_dir() / "strategy_settings.json"

DEFAULT_SETTINGS: Dict[str, Any] = {
    "active_strategy": "sma_crossover",
    "strategy_params": {
        "sma_crossover": {"fast_period": 10, "slow_period": 30},
        "ema_crossover": {"fast_period": 9, "slow_period": 21},
        "rsi_mean_reversion": {"rsi_period": 14, "oversold": 30.0, "overbought": 70.0},
        "macd": {"fast_period": 12, "slow_period": 26, "signal_period": 9},
        "bollinger_breakout": {"period": 20, "std_dev": 2.0},
        "donchian_turtle": {"entry_period": 20, "exit_period": 10},
        "supertrend": {"atr_period": 10, "multiplier": 3.0},
        "composite": {
            "trend_weight": 30.0,
            "momentum_weight": 30.0,
            "volume_weight": 20.0,
            "volatility_weight": 20.0,
            "buy_threshold": 65.0,
            "sell_threshold": 35.0
        }
    },
    "filters": {
        "adx": {"enabled": False, "min_adx": 20.0, "period": 14},
        "volume": {"enabled": False, "min_volume_ratio": 1.0, "period": 20},
        "atr": {"enabled": False, "min_atr_pct": 0.3, "max_atr_pct": 10.0, "period": 14},
        "regime": {"enabled": False, "sma_period": 200}
    }
}

def load_strategy_settings() -> Dict[str, Any]:
    """Loads persisted strategy configuration from disk, with fallback defaults."""
    if SETTINGS_FILE.exists():
        try:
            with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                # Merge with default structure to prevent missing keys
                merged = dict(DEFAULT_SETTINGS)
                merged.update(data)
                return merged
        except Exception as e:
            print(f"[SettingsManager] Error loading {SETTINGS_FILE}: {e}")
    return dict(DEFAULT_SETTINGS)

def save_strategy_settings(settings: Dict[str, Any]) -> bool:
    """Atomically persists strategy configuration to disk."""
    try:
        SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
        temp_file = SETTINGS_FILE.with_suffix(".tmp")
        with open(temp_file, "w", encoding="utf-8") as f:
            json.dump(settings, f, indent=2)
        temp_file.replace(SETTINGS_FILE)
        return True
    except Exception as e:
        print(f"[SettingsManager] Error saving {SETTINGS_FILE}: {e}")
        return False
