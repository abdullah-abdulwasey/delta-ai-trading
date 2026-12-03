from dataclasses import dataclass, asdict
from datetime import datetime
from typing import Literal, Dict, Any, List

@dataclass
class PaperOrder:
    timestamp: datetime
    buy_price: float
    quantity: float
    symbol: str
    direction: Literal["BUY", "SELL"]

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        if isinstance(self.timestamp, datetime):
            data["timestamp"] = self.timestamp.isoformat()
        return data

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PaperOrder":
        ts = data.get("timestamp")
        if isinstance(ts, str):
            try:
                ts = datetime.fromisoformat(ts)
            except Exception:
                ts = datetime.now()
        elif not isinstance(ts, datetime):
            ts = datetime.now()

        return cls(
            timestamp=ts,
            buy_price=float(data.get("buy_price", 0.0)),
            quantity=float(data.get("quantity", 0.0)),
            symbol=str(data.get("symbol", "")),
            direction=data.get("direction", "BUY")
        )

    @classmethod
    def from_list(cls, items: List[Dict[str, Any]]) -> List["PaperOrder"]:
        return [cls.from_dict(item) for item in items if isinstance(item, dict)]
