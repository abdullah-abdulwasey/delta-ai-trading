"""
UI Settings & State Persistence
Saves and restores user interface preferences across sessions, including:
Beginner vs Pro mode, completed onboarding, checklist progress, and colorblind mode.
"""

import json
from pathlib import Path
from typing import Dict, Any
from utils.paths import get_data_dir

UI_SETTINGS_FILE = get_data_dir() / "ui_settings.json"

DEFAULT_UI_SETTINGS: Dict[str, Any] = {
    "user_mode": "beginner",        # Default to 'beginner' on first launch
    "active_preset": "cautious",     # Default to 'cautious' preset
    "onboarding_completed": False,   # Shows welcome wizard on first launch
    "tour_completed": False,
    "checklist": {
        "pick_market": False,
        "first_scan": False,
        "inspect_chart": False,
        "practice_trade": False,
        "run_backtest": False
    },
    "colorblind_mode": False,
    "window_geometry": "1360x860",
    "selected_market": "US_STOCKS",
    "selected_symbol": "AAPL"
}


def load_ui_settings() -> Dict[str, Any]:
    """Loads persisted UI settings from disk or returns sensible defaults."""
    if UI_SETTINGS_FILE.exists():
        try:
            with open(UI_SETTINGS_FILE, "r", encoding="utf-8") as f:
                saved = json.load(f)
            # Merge with defaults for forward compatibility
            merged = dict(DEFAULT_UI_SETTINGS)
            merged.update(saved)
            if "checklist" in saved:
                merged["checklist"] = {**DEFAULT_UI_SETTINGS["checklist"], **saved["checklist"]}
            return merged
        except Exception as e:
            print(f"[UI Settings] Could not load settings, using defaults: {e}")
    return dict(DEFAULT_UI_SETTINGS)


def save_ui_settings(settings: Dict[str, Any]) -> bool:
    """Atomically persists UI settings to disk."""
    try:
        UI_SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = UI_SETTINGS_FILE.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(settings, f, indent=2)
        tmp.replace(UI_SETTINGS_FILE)
        return True
    except Exception as e:
        print(f"[UI Settings] Error saving settings: {e}")
        return False
