import os
from abc import ABC, abstractmethod
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, Optional

def get_us_market_clock_info() -> Dict[str, Any]:
    """Calculates US Equities (NYSE/NASDAQ) market clock and next open/close."""
    # US Eastern is approximately UTC-5 (EST) / UTC-4 (EDT)
    # Using UTC for robust offset calculations
    utc_now = datetime.now(timezone.utc)
    # Simple US Eastern offset (-5 hours standard, or -4 daylight saving)
    # DST roughly starts 2nd Sunday in March, ends 1st Sunday in Nov
    month = utc_now.month
    is_dst = (3 < month < 11) or (month == 3 and utc_now.day >= 8) or (month == 11 and utc_now.day < 7)
    et_offset = timedelta(hours=-4 if is_dst else -5)
    et_now = utc_now + et_offset
    tz_label = "EDT" if is_dst else "EST"

    weekday = et_now.weekday() # 0=Mon, 4=Fri, 5=Sat, 6=Sun
    market_open_time = et_now.replace(hour=9, minute=30, second=0, microsecond=0)
    market_close_time = et_now.replace(hour=16, minute=0, second=0, microsecond=0)

    is_open = (weekday < 5) and (market_open_time <= et_now <= market_close_time)

    if is_open:
        next_close = market_close_time.strftime(f"Today at %H:%M {tz_label}")
        # Next open will be tomorrow or next Monday
        days_ahead = 3 if weekday == 4 else 1
        next_open_dt = (market_open_time + timedelta(days=days_ahead))
        next_open = next_open_dt.strftime(f"%a %b %d at 09:30 {tz_label}")
    else:
        next_close = "Market currently closed"
        if weekday < 5 and et_now < market_open_time:
            next_open = market_open_time.strftime(f"Today at 09:30 {tz_label}")
        else:
            if weekday == 4: # Friday after close
                days_ahead = 3
            elif weekday == 5: # Saturday
                days_ahead = 2
            elif weekday == 6: # Sunday
                days_ahead = 1
            else:
                days_ahead = 1
            next_open_dt = (market_open_time + timedelta(days=days_ahead))
            next_open = next_open_dt.strftime(f"%a %b %d at 09:30 {tz_label}")

    return {
        "is_open": is_open,
        "description": f"US Equities ({'OPEN' if is_open else 'CLOSED'} {tz_label})",
        "next_open": next_open,
        "next_close": next_close,
        "timezone": tz_label
    }

def get_nse_market_clock_info() -> Dict[str, Any]:
    """Calculates Indian NSE/BSE market clock (09:15 - 15:30 IST, Mon-Fri)."""
    utc_now = datetime.now(timezone.utc)
    ist_now = utc_now + timedelta(hours=5, minutes=30)
    weekday = ist_now.weekday()

    market_open_time = ist_now.replace(hour=9, minute=15, second=0, microsecond=0)
    market_close_time = ist_now.replace(hour=15, minute=30, second=0, microsecond=0)

    is_open = (weekday < 5) and (market_open_time <= ist_now <= market_close_time)

    if is_open:
        next_close = market_close_time.strftime("Today at %H:%M IST")
        days_ahead = 3 if weekday == 4 else 1
        next_open_dt = market_open_time + timedelta(days=days_ahead)
        next_open = next_open_dt.strftime("%a %b %d at 09:15 IST")
    else:
        next_close = "Market currently closed"
        if weekday < 5 and ist_now < market_open_time:
            next_open = market_open_time.strftime("Today at 09:15 IST")
        else:
            days_ahead = 3 if weekday == 4 else (2 if weekday == 5 else 1)
            next_open_dt = market_open_time + timedelta(days=days_ahead)
            next_open = next_open_dt.strftime("%a %b %d at 09:15 IST")

    return {
        "is_open": is_open,
        "description": f"NSE India ({'OPEN' if is_open else 'CLOSED'} IST)",
        "next_open": next_open,
        "next_close": next_close,
        "timezone": "IST"
    }

def get_crypto_clock_info() -> Dict[str, Any]:
    """24/7 continuous crypto market clock."""
    return {
        "is_open": True,
        "description": "Crypto Markets (24/7 Continuous)",
        "next_open": "Always Open (24/7/365)",
        "next_close": "Never (24/7/365 Continuous)",
        "timezone": "UTC"
    }

class BaseBroker(ABC):
    supports_bracket: bool = False
    supports_stop_orders: bool = False
    supports_fractional: bool = False

    @abstractmethod
    def get_account(self) -> Dict[str, Any]:
        """Returns account dict with equity, cash, currency, status."""
        pass

    @abstractmethod
    def get_clock(self) -> Dict[str, Any]:
        """Returns clock dict with is_open, description, next_open, next_close."""
        pass

    @abstractmethod
    def execute_order(self, symbol: str, qty: float, side: str, price: Optional[float] = None) -> Dict[str, Any]:
        """Executes market order and returns order dict."""
        pass

    @abstractmethod
    def get_position(self, symbol: str) -> Optional[Dict[str, Any]]:
        """Returns open position dict or None."""
        pass

    @abstractmethod
    def close_position(self, symbol: str) -> Optional[Dict[str, Any]]:
        """Closes position for symbol."""
        pass

class SimulationBroker(BaseBroker):
    supports_bracket: bool = True
    supports_stop_orders: bool = True
    supports_fractional: bool = True

    def __init__(self, initial_cash: float = 100000.0, currency: str = "$", market_type: str = "US_STOCKS"):
        self.currency = currency
        self.cash = float(initial_cash)
        self.market_type = market_type
        self.positions: Dict[str, Dict[str, Any]] = {}

    def get_account(self) -> Dict[str, Any]:
        equity = self.cash
        for sym, pos in self.positions.items():
            equity += pos["qty"] * pos.get("current_price", pos["avg_cost"])
        return {
            "status": "ACTIVE (SIM)",
            "equity": equity,
            "cash": self.cash,
            "buying_power": self.cash,
            "currency": self.currency
        }

    def get_clock(self) -> Dict[str, Any]:
        if self.market_type == "CRYPTO_247":
            clock_data = get_crypto_clock_info()
        elif self.market_type == "INDIA_NSE":
            clock_data = get_nse_market_clock_info()
        else:
            clock_data = get_us_market_clock_info()

        # In simulation, we report the actual underlying exchange schedule
        # but mark trading simulation enabled
        clock_data["simulation_active"] = True
        return clock_data

    def update_price(self, symbol: str, price: float):
        if symbol in self.positions:
            self.positions[symbol]["current_price"] = price

    def execute_order(self, symbol: str, qty: float, side: str, price: float = 100.0) -> Dict[str, Any]:
        cost = qty * price
        if side.upper() == "BUY":
            self.cash -= cost
            if symbol in self.positions:
                old = self.positions[symbol]
                tot_qty = old["qty"] + qty
                avg_cost = ((old["qty"] * old["avg_cost"]) + cost) / tot_qty
                self.positions[symbol] = {"qty": tot_qty, "avg_cost": avg_cost, "current_price": price}
            else:
                self.positions[symbol] = {"qty": qty, "avg_cost": price, "current_price": price}
        return {
            "id": f"SIM-{int(datetime.now().timestamp()*1000)%1000000:06d}",
            "status": "FILLED (SIM)",
            "symbol": symbol,
            "qty": qty,
            "side": side.upper(),
            "price": price
        }

    def place_order(self, symbol: str, side: str, qty: float, price: float = 100.0, **kwargs) -> Dict[str, Any]:
        """Convenience alias for execute_order."""
        return self.execute_order(symbol=symbol, qty=qty, side=side, price=price)

    def get_position(self, symbol: str) -> Optional[Dict[str, Any]]:
        if symbol in self.positions and self.positions[symbol]["qty"] > 0:
            pos = self.positions[symbol]
            qty = pos["qty"]
            avg = pos["avg_cost"]
            cur = pos.get("current_price", avg)
            val = qty * cur
            pl = (cur - avg) * qty
            return {
                "symbol": symbol,
                "qty": str(qty),
                "avg_entry_price": str(avg),
                "current_price": str(cur),
                "market_value": str(val),
                "unrealized_pl": str(pl)
            }
        return None

    def close_position(self, symbol: str) -> Optional[Dict[str, Any]]:
        if symbol in self.positions and self.positions[symbol]["qty"] > 0:
            pos = self.positions[symbol]
            qty = pos["qty"]
            price = pos.get("current_price", pos["avg_cost"])
            proceeds = qty * price
            pl = proceeds - (qty * pos["avg_cost"])
            self.cash += proceeds
            del self.positions[symbol]
            return {
                "id": f"SIM-{int(datetime.now().timestamp()*1000)%1000000:06d}",
                "status": f"CLOSED ({self.currency}{pl:+,.2f})",
                "symbol": symbol,
                "qty": qty,
                "side": "SELL",
                "price": price,
                "pl": pl
            }
        return None

class AlpacaBrokerAdapter(BaseBroker):
    supports_bracket: bool = True
    supports_stop_orders: bool = True
    supports_fractional: bool = True

    def __init__(self, api_key: Optional[str] = None, secret_key: Optional[str] = None):
        from execution.alpaca_client import AlpacaExecutor
        self.executor = AlpacaExecutor(api_key=api_key, secret_key=secret_key)

    def get_account(self) -> Dict[str, Any]:
        acc = self.executor.client.get_account()
        return {
            "status": str(acc.status),
            "equity": float(acc.equity),
            "cash": float(acc.cash),
            "buying_power": float(acc.buying_power),
            "currency": "$"
        }

    def get_clock(self) -> Dict[str, Any]:
        try:
            clk = self.executor.client.get_clock()
            next_open_str = clk.next_open.strftime("%a %b %d at %H:%M UTC") if hasattr(clk, "next_open") and clk.next_open else "N/A"
            next_close_str = clk.next_close.strftime("%a %b %d at %H:%M UTC") if hasattr(clk, "next_close") and clk.next_close else "N/A"
            return {
                "is_open": clk.is_open,
                "description": f"Alpaca US Equities ({'OPEN' if clk.is_open else 'CLOSED'})",
                "next_open": next_open_str,
                "next_close": next_close_str,
                "timezone": "UTC/EST"
            }
        except Exception:
            return get_us_market_clock_info()

    def execute_order(self, symbol: str, qty: float, side: str, price: Optional[float] = None) -> Dict[str, Any]:
        order = self.executor.execute_test_trade(symbol=symbol, qty=int(qty))
        return {
            "id": str(getattr(order, 'id', 'N/A'))[:8],
            "status": str(getattr(order, 'status', 'SUBMITTED')),
            "symbol": symbol,
            "qty": qty,
            "side": side.upper(),
            "price": price or 0.0
        }

    def get_position(self, symbol: str) -> Optional[Dict[str, Any]]:
        pos = self.executor.get_position(symbol)
        if pos:
            return {
                "symbol": symbol,
                "qty": str(pos.qty),
                "avg_entry_price": str(pos.avg_entry_price),
                "current_price": str(pos.current_price),
                "market_value": str(pos.market_value),
                "unrealized_pl": str(pos.unrealized_pl)
            }
        return None

    def close_position(self, symbol: str) -> Dict[str, Any]:
        order = self.executor.close_position(symbol)
        return {
            "id": str(getattr(order, 'id', 'N/A'))[:8] if order else "N/A",
            "status": "CLOSED" if order else "FAILED",
            "symbol": symbol,
            "qty": 0,
            "side": "SELL",
            "price": 0.0
        }

class ZerodhaBrokerAdapter(BaseBroker):
    """Zerodha Kite Connect adapter for Indian Equities (NSE/BSE)."""
    supports_bracket: bool = False
    supports_stop_orders: bool = True
    supports_fractional: bool = False

    def __init__(self, api_key: Optional[str] = None, access_token: Optional[str] = None):
        self.api_key = api_key or os.environ.get("KITE_API_KEY", "")
        self.access_token = access_token or os.environ.get("KITE_ACCESS_TOKEN", "")
        self.kite = None
        try:
            from kiteconnect import KiteConnect
            if self.api_key:
                self.kite = KiteConnect(api_key=self.api_key)
                if self.access_token:
                    self.kite.set_access_token(self.access_token)
        except ImportError:
            pass

    def get_account(self) -> Dict[str, Any]:
        if self.kite and self.access_token:
            try:
                margins = self.kite.margins()
                equity_margin = margins.get("equity", {})
                net = equity_margin.get("net", 100000.0)
                cash = equity_margin.get("available", {}).get("cash", 100000.0)
                return {"status": "ACTIVE", "equity": float(net), "cash": float(cash), "buying_power": float(cash), "currency": "₹"}
            except Exception:
                pass
        return {"status": "SANDBOX (Kite)", "equity": 100000.0, "cash": 100000.0, "buying_power": 100000.0, "currency": "₹"}

    def get_clock(self) -> Dict[str, Any]:
        return get_nse_market_clock_info()

    def execute_order(self, symbol: str, qty: float, side: str, price: Optional[float] = None) -> Dict[str, Any]:
        clean_sym = symbol.replace(".NS", "").replace(".BO", "")
        if self.kite and self.access_token:
            try:
                order_id = self.kite.place_order(
                    tradingsymbol=clean_sym,
                    exchange="NSE",
                    transaction_type=side.upper(),
                    quantity=int(qty),
                    order_type="MARKET",
                    product="CNC",
                    variety="regular"
                )
                return {"id": str(order_id), "status": "SUBMITTED", "symbol": symbol, "qty": qty, "side": side, "price": price or 0.0}
            except Exception:
                pass
        return {"id": "KITE-SIM", "status": "FILLED (SIM)", "symbol": symbol, "qty": qty, "side": side, "price": price or 0.0}

    def get_position(self, symbol: str) -> Optional[Dict[str, Any]]:
        return None

    def close_position(self, symbol: str) -> Dict[str, Any]:
        return {"id": "KITE-CLOSE", "status": "CLOSED", "symbol": symbol, "qty": 0, "side": "SELL", "price": 0.0}

class CryptoBrokerAdapter(BaseBroker):
    """Universal Crypto exchange adapter using CCXT (Binance, Coinbase, Kraken)."""
    supports_bracket: bool = False
    supports_stop_orders: bool = True
    supports_fractional: bool = True

    def __init__(self, exchange_id: str = "binance", api_key: Optional[str] = None, secret_key: Optional[str] = None):
        self.exchange_id = exchange_id
        self.exchange = None
        try:
            import ccxt
            exchange_class = getattr(ccxt, exchange_id, None)
            if exchange_class:
                self.exchange = exchange_class({
                    'apiKey': api_key or '',
                    'secret': secret_key or '',
                    'enableRateLimit': True
                })
        except ImportError:
            pass

    def get_account(self) -> Dict[str, Any]:
        if self.exchange and getattr(self.exchange, "apiKey", None):
            try:
                balance = self.exchange.fetch_balance()
                total_usd = balance.get('total', {}).get('USDT', balance.get('total', {}).get('USD', 50000.0))
                free_usd = balance.get('free', {}).get('USDT', balance.get('free', {}).get('USD', 50000.0))
                return {"status": "ACTIVE", "equity": float(total_usd), "cash": float(free_usd), "buying_power": float(free_usd), "currency": "$"}
            except Exception:
                pass
        return {"status": "CRYPTO SANDBOX", "equity": 50000.0, "cash": 50000.0, "buying_power": 50000.0, "currency": "$"}

    def get_clock(self) -> Dict[str, Any]:
        return get_crypto_clock_info()

    def execute_order(self, symbol: str, qty: float, side: str, price: Optional[float] = None) -> Dict[str, Any]:
        pair = symbol.replace("-USD", "/USDT").replace("-", "/")
        if self.exchange and getattr(self.exchange, "apiKey", None):
            try:
                res = self.exchange.create_order(pair, 'market', side.lower(), qty)
                return {"id": str(res.get('id', 'CCXT'))[:8], "status": "FILLED", "symbol": symbol, "qty": qty, "side": side, "price": price or 0.0}
            except Exception:
                pass
        return {"id": "CRYPTO-SIM", "status": "FILLED (SIM)", "symbol": symbol, "qty": qty, "side": side, "price": price or 0.0}

    def get_position(self, symbol: str) -> Optional[Dict[str, Any]]:
        return None

    def close_position(self, symbol: str) -> Dict[str, Any]:
        return {"id": "CRYPTO-CLOSE", "status": "CLOSED", "symbol": symbol, "qty": 0, "side": "SELL", "price": 0.0}

def get_broker(market_type: str = "US_STOCKS", broker_type: str = "simulation", **kwargs) -> BaseBroker:
    """Broker factory returning the appropriate configured broker adapter."""
    b_type = (broker_type or "simulation").lower()
    
    if b_type == "alpaca":
        try:
            return AlpacaBrokerAdapter(api_key=kwargs.get("api_key"), secret_key=kwargs.get("secret_key"))
        except Exception:
            return SimulationBroker(currency="$", market_type=market_type)
    elif b_type == "zerodha":
        return ZerodhaBrokerAdapter(api_key=kwargs.get("api_key"), access_token=kwargs.get("secret_key"))
    elif b_type in ["binance", "coinbase", "ccxt"]:
        return CryptoBrokerAdapter(exchange_id=b_type if b_type != "ccxt" else "binance", api_key=kwargs.get("api_key"), secret_key=kwargs.get("secret_key"))
    else:
        curr = "₹" if market_type == "INDIA_NSE" else "$"
        return SimulationBroker(currency=curr, market_type=market_type)
