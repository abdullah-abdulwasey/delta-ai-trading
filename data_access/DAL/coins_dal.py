from typing import List, Optional
from data_access.models.coin import Coin
from .base_json_dal import Base_JSON_DAL

class CoinsDAL:
    def __init__(self, file_path: str):
        self.file_path = file_path

    def get_all_coins(self) -> List[Coin]:
        raw_list = Base_JSON_DAL.get_all(self.file_path)
        return Coin.from_list(raw_list)

    def get_coin_by_symbol(self, symbol: str) -> Optional[Coin]:
        symbol_upper = symbol.upper()
        return next((c for c in self.get_all_coins() if c.symbol.upper() == symbol_upper or c.coin_id.upper() == symbol_upper), None)

    def update_coin_pnl(self, symbol: str, new_realized_pnl: float) -> Optional[Coin]:
        coins = self.get_all_coins()
        symbol_upper = symbol.upper()
        target_coin = None
        for coin in coins:
            if coin.symbol.upper() == symbol_upper:
                coin.realized_pnl = new_realized_pnl
                target_coin = coin
                break
        if target_coin:
            Base_JSON_DAL.write_data(self.file_path, [c.to_dict() for c in coins])
        return target_coin

    def add_prices_to_coin(self, symbol: str, prices: List[list]) -> Optional[List[list]]:
        coins = self.get_all_coins()
        symbol_upper = symbol.upper()
        found = False
        for coin in coins:
            if coin.symbol.upper() == symbol_upper:
                coin.prices.extend(prices)
                found = True
                break
        if found:
            Base_JSON_DAL.write_data(self.file_path, [c.to_dict() for c in coins])
            return prices
        return None

    def add_coin(self, symbol: str, coin_id: str, realized_pnl: float = 0.0, price_change: float = 0.0) -> Optional[Coin]:
        coins = self.get_all_coins()
        symbol_upper = symbol.upper()
        if any(c.symbol.upper() == symbol_upper for c in coins):
            return None
        new_coin = Coin(
            symbol=symbol.upper(),
            coin_id=coin_id.lower(),
            realized_pnl=realized_pnl,
            prices=[],
            price_change=price_change,
        )
        coins.append(new_coin)
        Base_JSON_DAL.write_data(self.file_path, [c.to_dict() for c in coins])
        return new_coin

    def update_coin_price_change(self, symbol: str, price_change: float) -> Optional[Coin]:
        coins = self.get_all_coins()
        symbol_upper = symbol.upper()
        target_coin = None
        for coin in coins:
            if coin.symbol.upper() == symbol_upper:
                coin.price_change = price_change
                target_coin = coin
                break
        if target_coin:
            Base_JSON_DAL.write_data(self.file_path, [c.to_dict() for c in coins])
        return target_coin
