from typing import Dict, Type, Any, Optional, List
from strategies.base import BaseStrategy
from strategies.sma_crossover import SMACrossoverStrategy
from strategies.ema_crossover import EMACrossoverStrategy
from strategies.rsi_mean_reversion import RSIMeanReversionStrategy
from strategies.macd_strategy import MACDStrategy
from strategies.bollinger_breakout import BollingerBreakoutStrategy
from strategies.donchian_turtle import DonchianTurtleStrategy
from strategies.supertrend_strategy import SupertrendStrategy
from strategies.composite_strategy import CompositeStrategy

STRATEGY_REGISTRY: Dict[str, Type[BaseStrategy]] = {
    "sma_crossover": SMACrossoverStrategy,
    "ema_crossover": EMACrossoverStrategy,
    "rsi_mean_reversion": RSIMeanReversionStrategy,
    "macd": MACDStrategy,
    "bollinger_breakout": BollingerBreakoutStrategy,
    "donchian_turtle": DonchianTurtleStrategy,
    "supertrend": SupertrendStrategy,
    "composite": CompositeStrategy,
}

def list_strategies() -> List[Dict[str, str]]:
    """Returns list of registered strategies with id, name, and description."""
    return [
        {"id": key, "name": cls.name, "description": cls.description}
        for key, cls in STRATEGY_REGISTRY.items()
    ]

def get_strategy_class(strategy_id: str) -> Type[BaseStrategy]:
    """Retrieves strategy class by identifier, defaulting to SMA Crossover."""
    s_id = (strategy_id or "sma_crossover").lower()
    return STRATEGY_REGISTRY.get(s_id, SMACrossoverStrategy)

def get_strategy(strategy_id: str, **params) -> BaseStrategy:
    """Instantiates a strategy by identifier with parameters."""
    cls = get_strategy_class(strategy_id)
    return cls(**params)

def get_all_strategy_specs() -> Dict[str, Any]:
    """Returns full parameter schemas for all registered strategies."""
    return {
        key: {
            "name": cls.name,
            "description": cls.description,
            "specs": cls.get_specs()
        }
        for key, cls in STRATEGY_REGISTRY.items()
    }
