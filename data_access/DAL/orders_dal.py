from typing import List, Literal, Optional
from datetime import datetime
from data_access.models.paper_order import PaperOrder
from .base_json_dal import Base_JSON_DAL

class OrdersDAL:
    def __init__(self, file_path: str):
        self.file_path = file_path

    def get_all_orders(self, direction: Optional[Literal["BUY", "SELL"]] = None) -> List[PaperOrder]:
        raw_list = Base_JSON_DAL.get_all(self.file_path)
        orders = PaperOrder.from_list(raw_list)
        if direction:
            orders = [o for o in orders if o.direction.upper() == direction.upper()]
        return orders

    def insert_order(
        self,
        timestamp: datetime,
        buy_price: float,
        quantity: float,
        symbol: str,
        direction: str,
    ) -> PaperOrder:
        orders = self.get_all_orders()
        new_order = PaperOrder(
            timestamp=timestamp or datetime.now(),
            buy_price=float(buy_price),
            quantity=float(quantity),
            symbol=symbol.upper(),
            direction=direction.upper(),
        )
        orders.append(new_order)
        Base_JSON_DAL.write_data(self.file_path, [o.to_dict() for o in orders])
        return new_order
