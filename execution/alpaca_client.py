import os
from dotenv import load_dotenv
load_dotenv()
from alpaca.trading.client import TradingClient
from alpaca.trading.requests import MarketOrderRequest, ClosePositionRequest
from alpaca.trading.enums import OrderSide, TimeInForce
from alpaca.common.exceptions import APIError

class AlpacaExecutor:
    def __init__(self, api_key=None, secret_key=None):
        # Initialize the TradingClient for paper trading
        api_key = api_key or os.environ.get("APCA_API_KEY_ID")
        secret_key = secret_key or os.environ.get("APCA_API_SECRET_KEY")
        
        if not api_key or not secret_key:
            raise ValueError("Missing credentials. Set APCA_API_KEY_ID and APCA_API_SECRET_KEY in environment or pass them.")
        
        self.client = TradingClient(api_key, secret_key, paper=True)

    def check_account_status(self):
        account = self.client.get_account()
        print("--- Alpaca Paper Account ---")
        print(f"Status:       {account.status}")
        print(f"Equity:       ${float(account.equity):,.2f}")
        print(f"Buying Power: ${float(account.buying_power):,.2f}")
        return account

    def execute_test_trade(self, symbol="SPY", qty=1):
        print(f"\nSubmitting market order for {qty} share(s) of {symbol}...")
        order_data = MarketOrderRequest(
            symbol=symbol,
            qty=qty,
            side=OrderSide.BUY,
            time_in_force=TimeInForce.DAY
        )
        order = self.client.submit_order(order_data)
        print(f"Order Status: {order.status} | Order ID: {order.id}")
        return order

    def get_position(self, symbol):
        """Returns the position if it exists, otherwise None."""
        try:
            return self.client.get_open_position(symbol)
        except APIError:
            # Alpaca throws an APIError if the position does not exist
            return None
            
    def close_position(self, symbol):
        """Liquidates the position for a given symbol."""
        print(f"Liquidating position for {symbol}...")
        try:
            order = self.client.close_position(symbol_or_asset_id=symbol)
            print(f"Close Order Status: {order.status} | Order ID: {order.id}")
            return order
        except APIError as e:
            print(f"Error closing position: {e}")
            return None
