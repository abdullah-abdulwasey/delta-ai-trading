"""
Live Market Service
Provides real-time market data streaming for BOTH Crypto (CoinGecko API)
and Equities / NSE / Forex / Commodities (Yahoo Finance), plus simulated
Level-2 Order Book depth and Time & Sales tape anchored to the live spot price.
"""

import time
import random
import threading
from datetime import datetime
from typing import Dict, Any, List, Optional, Callable
import pandas as pd
import yfinance as yf

from services.coingecko_service import CoinGecko


class LiveMarketService:
    _instance = None

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = LiveMarketService()
        return cls._instance

    def __init__(self):
        self.cg = CoinGecko()
        self.active_symbol = "BTC-USD"
        self.active_coin_id = "bitcoin"
        self.active_is_crypto = True
        self.active_currency = "$"
        self.active_data_source = "CoinGecko Live"

        # State caches
        self.ticker_strip_data: List[Dict[str, Any]] = []
        self.active_stats: Dict[str, Any] = {
            "symbol": "BTC-USD",
            "current_price": 74750.0,
            "high_24h": 75400.0,
            "low_24h": 73800.0,
            "total_volume": 28000000000.0,
            "price_change_percentage_24h": 0.35,
            "price_change_24h": 260.0,
            "currency": "$",
            "data_source": "CoinGecko Live",
        }
        self.active_ohlc_df: Optional[pd.DataFrame] = None
        self.active_days: int = 1
        self.active_timeframe: str = "1h"

        # Order Book Level-2 State (simulated depth anchored to live spot)
        self.order_book: Dict[str, Any] = {
            "bids": [],
            "asks": [],
            "spread": 0.0,
            "spread_pct": 0.0,
        }

        # Recent Trades (Time & Sales)
        self.recent_trades: List[Dict[str, Any]] = []

        # Listeners
        self.listeners: List[Callable[[str, Any], None]] = []
        self._lock = threading.Lock()

        # Worker controls
        self.is_running = False
        self._thread: Optional[threading.Thread] = None
        self._last_api_poll_time = 0.0
        self._api_poll_interval = 10.0  # Safe for CoinGecko Demo plan limits

        self._init_mock_state()

    def reload_coingecko_key(self, api_key: str):
        """Re-initializes CoinGecko client when user updates API key in Settings."""
        self.cg = CoinGecko(api_key=api_key)
        self._last_api_poll_time = 0.0

    def _init_mock_state(self):
        """Bootstrap empty order book until first live API tick arrives."""
        self._generate_order_book(74750.0)
        self._generate_initial_trades(74750.0)

    def register_listener(self, callback: Callable[[str, Any], None]):
        """Registers a listener for live market events: ('TICK', 'ORDERBOOK', 'TRADE', 'OHLC', 'TICKER_STRIP')."""
        with self._lock:
            if callback not in self.listeners:
                self.listeners.append(callback)

    def unregister_listener(self, callback: Callable[[str, Any], None]):
        with self._lock:
            if callback in self.listeners:
                self.listeners.remove(callback)

    def _notify(self, event_type: str, data: Any):
        with self._lock:
            callbacks = list(self.listeners)
        for cb in callbacks:
            try:
                cb(event_type, data)
            except Exception:
                pass

    def start(self):
        """Starts background streaming thread."""
        if self.is_running:
            return
        self.is_running = True
        self._thread = threading.Thread(target=self._run_loop, daemon=True, name="LiveMarketWorker")
        self._thread.start()

    def stop(self):
        self.is_running = False

    def set_active_symbol(self, symbol: str, days: int = 1, timeframe: str = "1h"):
        """Switches the active trading pair (supports Crypto, US Stocks, NSE, Forex/Gold)."""
        clean_sym = (symbol or "BTC-USD").upper().strip()
        is_crypto = CoinGecko.is_crypto_symbol(clean_sym)
        coin_id = self.cg.resolve_coin_id(clean_sym) if is_crypto else clean_sym
        currency = "₹" if clean_sym.endswith(".NS") or clean_sym.endswith(".BO") else "$"
        data_source = "CoinGecko Live" if is_crypto else "Yahoo Finance"

        with self._lock:
            self.active_symbol = clean_sym
            self.active_coin_id = coin_id
            self.active_is_crypto = is_crypto
            self.active_currency = currency
            self.active_data_source = data_source
            self.active_days = days
            self.active_timeframe = timeframe
            self._last_api_poll_time = 0.0
            self.recent_trades = []

        threading.Thread(
            target=self._fetch_symbol_data_now,
            args=(clean_sym, coin_id, is_crypto, currency, data_source, days, timeframe),
            daemon=True,
        ).start()

    def _fetch_symbol_data_now(
        self,
        symbol: str,
        coin_id: str,
        is_crypto: bool,
        currency: str,
        data_source: str,
        days: int,
        timeframe: str,
    ):
        try:
            stats: Dict[str, Any] = {}
            df: Optional[pd.DataFrame] = None

            if is_crypto:
                stats = self.cg.get_coin_market_stats(coin_id) or {}
                df = self.cg.get_ohlc_dataframe(coin_id, days=days)
                if df is None or df.empty:
                    # Fallback to Yahoo Finance crypto ticker if CoinGecko OHLC rate-limited
                    yf_sym = symbol if "-" in symbol else f"{symbol}-USD"
                    df = self._fetch_yf_ohlc(yf_sym, timeframe, days)
                    if not stats and df is not None and not df.empty:
                        stats = self._stats_from_df(symbol, df)
                        data_source = "Yahoo Finance (Fallback)"
            else:
                df = self._fetch_yf_ohlc(symbol, timeframe, days)
                if df is not None and not df.empty:
                    stats = self._stats_from_df(symbol, df)

            # Check user hasn't switched symbol while request was in flight
            if symbol != self.active_symbol:
                return

            if stats and stats.get("current_price"):
                stats["symbol"] = symbol
                stats["currency"] = currency
                stats["data_source"] = data_source
                with self._lock:
                    self.active_stats = stats
                    self.active_data_source = data_source
                self._generate_order_book(stats["current_price"])
                self._generate_initial_trades(stats["current_price"])
                self._notify("TICK", stats)
                self._notify("ORDERBOOK", self.order_book)
                self._notify("TRADES_INIT", list(self.recent_trades))

            if df is not None and not df.empty:
                with self._lock:
                    self.active_ohlc_df = df
                self._notify("OHLC", df)
        except Exception as e:
            print(f"[LiveMarketService] Error fetching symbol data for {symbol}: {e}")

    def _fetch_yf_ohlc(self, ticker: str, timeframe: str, days: int) -> Optional[pd.DataFrame]:
        try:
            tf_map = {
                "1m": ("1d", "1m"),
                "5m": ("5d", "5m"),
                "15m": ("5d", "15m"),
                "1h": ("1mo", "1h"),
                "4h": ("3mo", "1h"),
                "1d": ("6mo" if days <= 30 else "1y", "1d"),
            }
            period, interval = tf_map.get(timeframe, ("1mo", "1h"))
            tkr = yf.Ticker(ticker)
            df = tkr.history(period=period, interval=interval)
            if df is None or df.empty:
                return None
            if isinstance(df.columns, pd.MultiIndex):
                df.columns = df.columns.get_level_values(0)
            cols = [c for c in ["Open", "High", "Low", "Close", "Volume"] if c in df.columns]
            df = df[cols].dropna()
            if "Volume" not in df.columns:
                df["Volume"] = 0.0
            df.index = pd.to_datetime(df.index)
            df.sort_index(inplace=True)
            return df
        except Exception as e:
            print(f"[LiveMarketService] Yahoo Finance error for {ticker}: {e}")
            return None

    def _stats_from_df(self, symbol: str, df: pd.DataFrame) -> Dict[str, Any]:
        last_close = float(df["Close"].iloc[-1])
        prev_close = float(df["Close"].iloc[-2]) if len(df) >= 2 else last_close
        recent = df.tail(24) if len(df) >= 24 else df
        hi = float(recent["High"].max())
        lo = float(recent["Low"].min())
        vol = float(recent["Volume"].sum()) if "Volume" in recent.columns else 0.0
        chg = last_close - prev_close
        chg_pct = (chg / prev_close * 100.0) if prev_close > 0 else 0.0
        return {
            "symbol": symbol,
            "current_price": last_close,
            "high_24h": hi,
            "low_24h": lo,
            "total_volume": vol,
            "price_change_24h": chg,
            "price_change_percentage_24h": chg_pct,
        }

    def _run_loop(self):
        self._poll_coingecko_markets()
        self._fetch_symbol_data_now(
            self.active_symbol,
            self.active_coin_id,
            self.active_is_crypto,
            self.active_currency,
            self.active_data_source,
            self.active_days,
            self.active_timeframe,
        )

        while self.is_running:
            try:
                now = time.time()
                if now - self._last_api_poll_time >= self._api_poll_interval:
                    self._last_api_poll_time = now
                    self._poll_coingecko_markets()
                    self._poll_active_symbol()

                self._execute_micro_tick()
                time.sleep(1.5)
            except Exception:
                time.sleep(2.0)

    def _poll_coingecko_markets(self):
        """Fetches top 15 coins from CoinGecko for the live crypto ticker strip."""
        try:
            top_coins = self.cg.get_top_markets(per_page=15)
            if top_coins:
                with self._lock:
                    self.ticker_strip_data = top_coins
                self._notify("TICKER_STRIP", top_coins)
        except Exception:
            pass

    def _poll_active_symbol(self):
        """Refreshes live stats & candles for the active symbol."""
        try:
            sym = self.active_symbol
            if self.active_is_crypto:
                stats = self.cg.get_coin_market_stats(self.active_coin_id)
                if stats and stats.get("current_price") and sym == self.active_symbol:
                    stats["symbol"] = sym
                    stats["currency"] = self.active_currency
                    stats["data_source"] = "CoinGecko Live"
                    with self._lock:
                        self.active_stats = stats
                    self._generate_order_book(stats["current_price"])
                    self._notify("TICK", stats)
                    self._notify("ORDERBOOK", self.order_book)

                if self.active_ohlc_df is None or len(self.active_ohlc_df) < 5:
                    df = self.cg.get_ohlc_dataframe(self.active_coin_id, days=self.active_days)
                    if df is not None and not df.empty and sym == self.active_symbol:
                        with self._lock:
                            self.active_ohlc_df = df
                        self._notify("OHLC", df)
            else:
                df = self._fetch_yf_ohlc(sym, self.active_timeframe, self.active_days)
                if df is not None and not df.empty and sym == self.active_symbol:
                    stats = self._stats_from_df(sym, df)
                    stats["currency"] = self.active_currency
                    stats["data_source"] = "Yahoo Finance"
                    with self._lock:
                        self.active_stats = stats
                        self.active_ohlc_df = df
                    self._generate_order_book(stats["current_price"])
                    self._notify("TICK", stats)
                    self._notify("ORDERBOOK", self.order_book)
                    self._notify("OHLC", df)
        except Exception:
            pass

    def _execute_micro_tick(self):
        """
        Generates simulated Level-2 Order Book depth & Time/Sales ticks anchored
        strictly to the real fetched spot price (never drifts the spot price artificially).
        """
        curr_price = float(self.active_stats.get("current_price") or 0.0)
        if curr_price <= 0:
            return

        # Keep simulated print within tight realistic spread around real spot
        spread_offset = random.uniform(-0.00015, 0.00015) * curr_price
        decimals = 2 if curr_price >= 1.0 else 4
        trade_price = round(curr_price + spread_offset, decimals)

        side = "BUY" if spread_offset >= 0 else "SELL"
        base_size = 500.0 / max(trade_price, 0.01)
        trade_size = round(base_size * random.uniform(0.15, 2.0), 4)

        trade_item = {
            "time": datetime.now().strftime("%H:%M:%S"),
            "price": trade_price,
            "size": trade_size,
            "side": side,
            "value": round(trade_price * trade_size, 2),
        }

        with self._lock:
            self.recent_trades.insert(0, trade_item)
            if len(self.recent_trades) > 40:
                self.recent_trades.pop()

        self._generate_order_book(curr_price)
        self._notify("TRADE", trade_item)
        self._notify("ORDERBOOK", self.order_book)
        self._notify("TICK", self.active_stats)

    def _generate_order_book(self, mid_price: float, levels: int = 8):
        """Generates simulated Level-2 Order Book bids and asks around live mid price."""
        if mid_price <= 0:
            return
        bids = []
        asks = []
        decimals = 2 if mid_price >= 1.0 else 4
        spread_amt = max(mid_price * 0.0002, 0.01 if mid_price >= 1.0 else 0.0001)
        base_vol = 800.0 / max(mid_price, 0.01)

        ask_cum = 0.0
        temp_asks = []
        for i in range(1, levels + 1):
            p = round(mid_price + (spread_amt * i) + random.uniform(0, spread_amt * 0.4), decimals)
            sz = round(base_vol * random.uniform(0.3, 3.0), 4)
            ask_cum += sz
            temp_asks.append([p, sz, round(ask_cum, 4)])
        asks = list(reversed(temp_asks))

        bid_cum = 0.0
        for i in range(1, levels + 1):
            p = round(mid_price - (spread_amt * i) - random.uniform(0, spread_amt * 0.4), decimals)
            sz = round(base_vol * random.uniform(0.3, 3.0), 4)
            bid_cum += sz
            bids.append([p, sz, round(bid_cum, 4)])

        spread = round(max(temp_asks[0][0] - bids[0][0], 0.0), decimals)
        spread_pct = round((spread / max(mid_price, 0.0001)) * 100, 3)

        self.order_book = {
            "bids": bids,
            "asks": asks,
            "spread": spread,
            "spread_pct": spread_pct,
        }

    def _generate_initial_trades(self, price: float):
        self.recent_trades = []
        if price <= 0:
            return
        decimals = 2 if price >= 1.0 else 4
        for _ in range(12):
            side = random.choice(["BUY", "SELL"])
            p_offset = random.uniform(-0.0003, 0.0003) * price
            p = round(price + p_offset, decimals)
            base_size = 500.0 / max(p, 0.01)
            sz = round(base_size * random.uniform(0.2, 2.0), 4)
            self.recent_trades.append({
                "time": datetime.now().strftime("%H:%M:%S"),
                "price": p,
                "size": sz,
                "side": side,
                "value": round(p * sz, 2),
            })
