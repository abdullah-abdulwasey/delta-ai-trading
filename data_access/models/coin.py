from dataclasses import dataclass, field, asdict
from typing import List, Dict, Any

@dataclass
class Coin:
    coin_id: str
    symbol: str
    realized_pnl: float = 0.0
    price_change: float = 0.0
    prices: List[list] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Coin":
        return cls(
            coin_id=str(data.get("coin_id", "")),
            symbol=str(data.get("symbol", "")),
            realized_pnl=float(data.get("realized_pnl", 0.0)),
            price_change=float(data.get("price_change", 0.0)),
            prices=data.get("prices", [])
        )

    @classmethod
    def from_list(cls, items: List[Dict[str, Any]]) -> List["Coin"]:
        return [cls.from_dict(item) for item in items if isinstance(item, dict)]
