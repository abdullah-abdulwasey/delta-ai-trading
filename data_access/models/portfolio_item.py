from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import List, Dict, Any

@dataclass
class PnLEntry:
    date: datetime
    value: float

    def to_dict(self) -> Dict[str, Any]:
        return {
            "date": self.date.isoformat() if isinstance(self.date, datetime) else str(self.date),
            "value": float(self.value)
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PnLEntry":
        dt = data.get("date")
        if isinstance(dt, str):
            try:
                dt = datetime.fromisoformat(dt)
            except Exception:
                dt = datetime.now()
        elif not isinstance(dt, datetime):
            dt = datetime.now()
        return cls(date=dt, value=float(data.get("value", 0.0)))


@dataclass
class PortfolioItem:
    cost_basis: float
    total_quantity: float
    symbol: str
    pnl_entries: List[PnLEntry] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "cost_basis": float(self.cost_basis),
            "total_quantity": float(self.total_quantity),
            "symbol": str(self.symbol),
            "pnl_entries": [e.to_dict() for e in self.pnl_entries]
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PortfolioItem":
        raw_pnl = data.get("pnl_entries", [])
        pnl_entries = [PnLEntry.from_dict(e) for e in raw_pnl if isinstance(e, dict)]
        return cls(
            cost_basis=float(data.get("cost_basis", 0.0)),
            total_quantity=float(data.get("total_quantity", 0.0)),
            symbol=str(data.get("symbol", "")),
            pnl_entries=pnl_entries
        )

    @classmethod
    def from_list(cls, items: List[Dict[str, Any]]) -> List["PortfolioItem"]:
        return [cls.from_dict(item) for item in items if isinstance(item, dict)]
