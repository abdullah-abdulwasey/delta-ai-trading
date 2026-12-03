from abc import ABC, abstractmethod
from typing import Dict, Any, List, Optional
import pandas as pd
import numpy as np

SIGNAL_LABELS = {
    -2: "STRONG SELL",
    -1: "SELL",
    0: "HOLD",
    1: "BUY",
    2: "STRONG BUY"
}

SIGNAL_COLORS = {
    -2: "#f85149",  # Intense Red
    -1: "#ff7b72",  # Light Red
    0: "#d29922",   # Orange / Neutral Yellow
    1: "#7ee787",   # Light Green
    2: "#3fb950"    # Intense Green
}

class StrategyParam:
    """Specification and validator for a configurable strategy parameter."""
    def __init__(
        self,
        name: str,
        param_type: type,
        default: Any,
        min_val: Optional[Any] = None,
        max_val: Optional[Any] = None,
        description: str = ""
    ):
        self.name = name
        self.param_type = param_type
        self.default = default
        self.min_val = min_val
        self.max_val = max_val
        self.description = description

    def validate(self, val: Any) -> Any:
        try:
            casted = self.param_type(val)
        except (ValueError, TypeError):
            raise ValueError(f"Parameter '{self.name}' must be of type {self.param_type.__name__}, got {val}")

        if self.min_val is not None and casted < self.min_val:
            raise ValueError(f"Parameter '{self.name}' value {casted} is below minimum {self.min_val}")
        if self.max_val is not None and casted > self.max_val:
            raise ValueError(f"Parameter '{self.name}' value {casted} is above maximum {self.max_val}")
        return casted

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "type": self.param_type.__name__,
            "default": self.default,
            "min": self.min_val,
            "max": self.max_val,
            "description": self.description
        }

class BaseStrategy(ABC):
    """
    Abstract Base Class for all Quant Trading Strategies.
    Acts as the single source of truth for both live scanning and backtesting.
    """
    name: str = "Base Strategy"
    description: str = "Abstract strategy template"
    param_specs: List[StrategyParam] = []

    def __init__(self, **params):
        self.params: Dict[str, Any] = {}
        for spec in self.param_specs:
            val = params.get(spec.name, spec.default)
            self.params[spec.name] = spec.validate(val)

    @property
    def warmup_bars(self) -> int:
        """Minimum number of closed bars required to compute indicators without NaNs."""
        return 30

    @abstractmethod
    def generate(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Takes an OHLCV DataFrame and computes indicators and signals.
        Returns a copy of DataFrame with columns:
        - 'signal': int in [-2, -1, 0, 1, 2]
        - 'confidence': float (0.0 to 100.0)
        - 'reason': str (concise rationale for UI / audit)
        
        STRICT RULES:
        1. Closed candles only: Calculations must strictly avoid future look-ahead.
        2. Causal consistency: A signal at bar t must depend only on bars <= t.
        """
        pass

    @classmethod
    def get_specs(cls) -> List[Dict[str, Any]]:
        return [spec.to_dict() for spec in cls.param_specs]

    @classmethod
    def validate_params(cls, params: Dict[str, Any]) -> Dict[str, Any]:
        cleaned = {}
        for spec in cls.param_specs:
            val = params.get(spec.name, spec.default)
            cleaned[spec.name] = spec.validate(val)
        return cleaned

    def update_params(self, params: Dict[str, Any]) -> None:
        """Validates incoming dictionary and updates strategy parameters."""
        validated = self.validate_params(params)
        self.params.update(validated)
