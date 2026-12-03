from typing import List, Optional
from datetime import datetime
from data_access.models.portfolio_item import PortfolioItem, PnLEntry
from .base_json_dal import Base_JSON_DAL

class PortfolioDAL:
    def __init__(self, file_path: str):
        self.file_path = file_path

    def get_all_portfolio_items(self) -> List[PortfolioItem]:
        raw_list = Base_JSON_DAL.get_all(self.file_path)
        return PortfolioItem.from_list(raw_list)

    def get_portfolio_item_by_symbol(self, symbol: str) -> Optional[PortfolioItem]:
        sym = symbol.upper()
        return next((item for item in self.get_all_portfolio_items() if item.symbol.upper() == sym), None)

    def insert_portfolio_item(self, symbol: str, cost_basis: float, total_quantity: float) -> PortfolioItem:
        items = self.get_all_portfolio_items()
        new_item = PortfolioItem(
            symbol=symbol.upper(),
            cost_basis=float(cost_basis),
            total_quantity=float(total_quantity)
        )
        items.append(new_item)
        Base_JSON_DAL.write_data(self.file_path, [i.to_dict() for i in items])
        return new_item

    def update_portfolio_item_by_symbol(
        self, symbol: str, cost_basis: float, additional_quantity: float
    ) -> Optional[PortfolioItem]:
        items = self.get_all_portfolio_items()
        sym = symbol.upper()
        target = None
        for item in items:
            if item.symbol.upper() == sym:
                item.cost_basis = float(cost_basis)
                item.total_quantity += float(additional_quantity)
                target = item
                break
        if target:
            Base_JSON_DAL.write_data(self.file_path, [i.to_dict() for i in items])
        return target

    def remove_portfolio_item(self, symbol: str) -> bool:
        sym = symbol.upper()
        items = self.get_all_portfolio_items()
        filtered = [i for i in items if i.symbol.upper() != sym]
        if len(filtered) != len(items):
            Base_JSON_DAL.write_data(self.file_path, [i.to_dict() for i in filtered])
            return True
        return False

    def add_pnl_entry_by_symbol(
        self, symbol: str, date: datetime, value: float
    ) -> Optional[PnLEntry]:
        items = self.get_all_portfolio_items()
        sym = symbol.upper()
        for item in items:
            if item.symbol.upper() == sym:
                pnl_entry = PnLEntry(date=date, value=float(value))
                item.pnl_entries.append(pnl_entry)
                Base_JSON_DAL.write_data(self.file_path, [i.to_dict() for i in items])
                return pnl_entry
        return None
