import requests
from datetime import datetime
from typing import List, Dict, Any, Optional
from data_access.models.coin import Coin
from utils.load_env import cg_api_key, min_reserves_usd, min_volume_24h, min_buys_24h

# Common ticker to CoinGecko coin_id mapping
SYMBOL_TO_COINGECKO_ID = {
    "BTC": "bitcoin",
    "BTC-USD": "bitcoin",
    "ETH": "ethereum",
    "ETH-USD": "ethereum",
    "SOL": "solana",
    "SOL-USD": "solana",
    "BNB": "binancecoin",
    "BNB-USD": "binancecoin",
    "XRP": "ripple",
    "XRP-USD": "ripple",
    "DOGE": "dogecoin",
    "DOGE-USD": "dogecoin",
    "ADA": "cardano",
    "ADA-USD": "cardano",
    "AVAX": "avalanche-2",
    "AVAX-USD": "avalanche-2",
    "LINK": "chainlink",
    "LINK-USD": "chainlink",
    "NEAR": "near",
    "NEAR-USD": "near",
    "LTC": "litecoin",
    "LTC-USD": "litecoin",
    "DOT": "polkadot",
    "DOT-USD": "polkadot",
    "BCH": "bitcoin-cash",
    "BCH-USD": "bitcoin-cash",
    "SHIB": "shiba-inu",
    "SHIB-USD": "shiba-inu",
    "TRX": "tron",
    "TRX-USD": "tron",
    "XLM": "stellar",
    "XLM-USD": "stellar",
    "ETC": "ethereum-classic",
    "ETC-USD": "ethereum-classic",
    "FIL": "filecoin",
    "FIL-USD": "filecoin",
    "ATOM": "cosmos",
    "ATOM-USD": "cosmos",
    "ALGO": "algorand",
    "ALGO-USD": "algorand",
}

class CoinGecko:
    def __init__(self, api_key: Optional[str] = None):
        self.api_key = (api_key or cg_api_key or "").strip()
        
        # Decide endpoint and header based on API key prefix
        if self.api_key:
            # CoinGecko Demo keys usually start with CG- or are used on api.coingecko.com
            # Paid Pro keys work on pro-api.coingecko.com
            if self.api_key.startswith("CG-PRO-") or "pro" in self.api_key.lower():
                self.root = "https://pro-api.coingecko.com/api/v3"
                self.headers = {
                    "accept": "application/json",
                    "x-cg-pro-api-key": self.api_key,
                }
            else:
                self.root = "https://api.coingecko.com/api/v3"
                self.headers = {
                    "accept": "application/json",
                    "x-cg-demo-api-key": self.api_key,
                }
        else:
            # Public demo fallback
            self.root = "https://api.coingecko.com/api/v3"
            self.headers = {
                "accept": "application/json"
            }

    @staticmethod
    def resolve_coin_id(symbol_or_id: str) -> str:
        clean = symbol_or_id.upper().strip()
        if clean in SYMBOL_TO_COINGECKO_ID:
            return SYMBOL_TO_COINGECKO_ID[clean]
        return symbol_or_id.lower().strip()

    @staticmethod
    def is_crypto_symbol(symbol: str) -> bool:
        clean = (symbol or "").upper().strip()
        if clean.endswith("-USD"):
            return True
        if clean in SYMBOL_TO_COINGECKO_ID:
            return True
        return False

    def ping(self) -> Dict[str, Any]:
        """Tests CoinGecko API key & connectivity."""
        try:
            r = requests.get(f"{self.root}/ping", headers=self.headers, timeout=8)
            return {
                "ok": r.status_code == 200,
                "status_code": r.status_code,
                "message": r.json().get("gecko_says", r.text) if r.status_code == 200 else r.text[:200],
                "plan": "Pro" if "pro-api" in self.root else ("Demo" if self.api_key else "Keyless")
            }
        except Exception as e:
            return {"ok": False, "status_code": 0, "message": str(e), "plan": "Unknown"}

    def get_historic_ohlc_by_coin_id(
        self,
        coin_id: str,
        vs_currency: str = "usd",
        days: int = 1,
        interval: Optional[str] = None,
    ) -> List[list]:
        """
        Fetches OHLC candlestick chart for coin.
        Returns: [[timestamp, open, high, low, close], ...]
        """
        resolved_id = self.resolve_coin_id(coin_id)
        # Note: CoinGecko Demo API rejects 'interval' param; Pro API supports it.
        request_url = f"{self.root}/coins/{resolved_id}/ohlc?vs_currency={vs_currency}&days={days}"
        if interval and "pro-api" in self.root:
            request_url += f"&interval={interval}"
        try:
            response = requests.get(request_url, headers=self.headers, timeout=12)
            if response.status_code == 200:
                data = response.json()
                if isinstance(data, list):
                    return data
            return []
        except Exception as e:
            print(f"[CoinGecko] Error fetching OHLC for {resolved_id}: {e}")
            return []

    def get_coin_market_stats(self, coin_id: str) -> Dict[str, Any]:
        """Fetches 24h detailed statistics for a coin (price, high, low, volume, change)."""
        resolved_id = self.resolve_coin_id(coin_id)
        request_url = f"{self.root}/coins/markets?vs_currency=usd&ids={resolved_id}&sparkline=false&price_change_percentage=24h"
        try:
            response = requests.get(request_url, headers=self.headers, timeout=10)
            if response.status_code == 200 and response.json():
                c = response.json()[0]
                return {
                    "id": c.get("id"),
                    "symbol": c.get("symbol", "").upper(),
                    "name": c.get("name"),
                    "current_price": float(c.get("current_price") or 0.0),
                    "high_24h": float(c.get("high_24h") or 0.0),
                    "low_24h": float(c.get("low_24h") or 0.0),
                    "total_volume": float(c.get("total_volume") or 0.0),
                    "price_change_24h": float(c.get("price_change_24h") or 0.0),
                    "price_change_percentage_24h": float(c.get("price_change_percentage_24h") or 0.0),
                    "market_cap": float(c.get("market_cap") or 0.0),
                    "market_cap_rank": c.get("market_cap_rank", 0),
                    "last_updated": c.get("last_updated", "")
                }
        except Exception as e:
            print(f"[CoinGecko] Error fetching market stats for {resolved_id}: {e}")
        return {}

    def get_top_markets(self, per_page: int = 25) -> List[Dict[str, Any]]:
        """Fetches top crypto assets with 24h market stats."""
        request_url = f"{self.root}/coins/markets?vs_currency=usd&order=market_cap_desc&per_page={per_page}&page=1&sparkline=false&price_change_percentage=24h"
        try:
            response = requests.get(request_url, headers=self.headers, timeout=12)
            if response.status_code == 200:
                results = []
                for c in response.json():
                    results.append({
                        "id": c.get("id"),
                        "symbol": c.get("symbol", "").upper(),
                        "name": c.get("name"),
                        "current_price": float(c.get("current_price") or 0.0),
                        "high_24h": float(c.get("high_24h") or 0.0),
                        "low_24h": float(c.get("low_24h") or 0.0),
                        "total_volume": float(c.get("total_volume") or 0.0),
                        "price_change_percentage_24h": float(c.get("price_change_percentage_24h") or 0.0),
                        "market_cap_rank": c.get("market_cap_rank", 0)
                    })
                return results
        except Exception as e:
            print(f"[CoinGecko] Error fetching top markets: {e}")
        return []

    def get_trending(self) -> List[Dict[str, Any]]:
        """Fetches trending coins from CoinGecko."""
        request_url = f"{self.root}/search/trending"
        try:
            response = requests.get(request_url, headers=self.headers, timeout=10)
            if response.status_code == 200:
                raw_coins = response.json().get("coins", [])
                out = []
                for item in raw_coins:
                    c = item.get("item", {})
                    price_btc = float(c.get("price_btc") or 0.0)
                    data = c.get("data", {})
                    out.append({
                        "id": c.get("id"),
                        "symbol": c.get("symbol", "").upper(),
                        "name": c.get("name"),
                        "market_cap_rank": c.get("market_cap_rank", 0),
                        "price": data.get("price", "N/A"),
                        "price_change_percentage_24h": float(data.get("price_change_percentage_24h", {}).get("usd") or 0.0)
                    })
                return out
        except Exception as e:
            print(f"[CoinGecko] Error fetching trending: {e}")
        return []

    def get_ohlc_dataframe(self, coin_id: str, days: int = 1) -> Optional[Any]:
        """Returns pandas DataFrame of OHLC candles with datetime index."""
        try:
            import pandas as pd
            raw = self.get_historic_ohlc_by_coin_id(coin_id, days=days)
            if not raw:
                return None
            df = pd.DataFrame(raw, columns=["timestamp", "Open", "High", "Low", "Close"])
            df["time"] = pd.to_datetime(df["timestamp"], unit="ms")
            df.set_index("time", inplace=True)
            df.sort_index(inplace=True)
            # Add synthetic volume estimate based on price movement & amplitude
            df["Volume"] = (df["High"] - df["Low"]) * 1000 + (df["Close"] * 10)
            return df
        except Exception as e:
            print(f"[CoinGecko] Error building OHLC dataframe: {e}")
            return None

    def get_price_by_coin_id(self, coin_id: str) -> Optional[float]:
        """Fetches the latest simple spot price in USD."""
        resolved_id = self.resolve_coin_id(coin_id)
        request_url = f"{self.root}/simple/price?ids={resolved_id}&vs_currencies=usd"
        try:
            response = requests.get(request_url, headers=self.headers, timeout=8)
            if response.status_code == 200:
                data = response.json()
                return data.get(resolved_id, {}).get("usd")
        except Exception as e:
            print(f"[CoinGecko] Error fetching price for {resolved_id}: {e}")
        return None

    def get_coins(self, per_page: int = 50) -> List[Coin]:
        """Fetches top crypto assets ordered by market cap with 1h price change."""
        request_url = (
            f"{self.root}/coins/markets?order=market_cap_desc&per_page={per_page}&vs_currency=usd&price_change_percentage=1h,24h"
        )
        try:
            response = requests.get(request_url, headers=self.headers, timeout=12)
            if response.status_code != 200:
                return []
            data = response.json()
            coins = []
            now = datetime.now().timestamp() * 1000  # ms timestamp
            for coin_data in data:
                c = Coin(
                    coin_id=coin_data.get("id", ""),
                    symbol=coin_data.get("symbol", "").upper(),
                    realized_pnl=0.0,
                    price_change=float(coin_data.get("price_change_percentage_1h_in_currency") or coin_data.get("price_change_percentage_24h") or 0.0),
                )
                curr_price = float(coin_data.get("current_price") or 0.0)
                c.prices = [[now, curr_price]]
                coins.append(c)
            return coins
        except Exception as e:
            print(f"[CoinGecko] Error fetching coins list: {e}")
            return []

    def search_pools(self, query: str) -> Dict[str, Any]:
        """Queries on-chain liquidity pools to check token liquidity."""
        clean_query = query.replace("-USD", "").replace(".NS", "").lower().strip()
        request_url = f"{self.root}/onchain/search/pools?query={clean_query}"
        try:
            response = requests.get(request_url, headers=self.headers, timeout=10)
            if response.status_code == 200:
                return response.json()
        except Exception as e:
            print(f"[CoinGecko] Error searching on-chain pools for {clean_query}: {e}")
        return {"data": []}

    def check_pools_safety(
        self,
        symbol: str,
        min_reserves: float = min_reserves_usd,
        min_volume: float = min_volume_24h,
        min_buys: float = min_buys_24h
    ) -> Dict[str, Any]:
        """
        Honeypot & Scam Detection Check:
        Filters on-chain pools by reserve USD, 24h volume, and 24h buys.
        Returns safety verdict, verified safe pools, and inspected pool diagnostics.
        """
        raw = self.search_pools(symbol)
        pool_list = raw.get("data", [])
        filtered_pools = []
        inspected_pools = []

        for item in pool_list:
            attrs = item.get("attributes", item)
            pool_id = item.get("id", "N/A")
            network = pool_id.split("_")[0] if "_" in str(pool_id) else "onchain"
            pool_name = attrs.get("name", "Pool")

            # Reserve
            reserve_raw = attrs.get("reserve_in_usd", 0)
            try:
                reserve = float(reserve_raw) if reserve_raw is not None else 0.0
            except (ValueError, TypeError):
                reserve = 0.0

            # 24h Volume
            vol_dict = attrs.get("volume_usd", {})
            if isinstance(vol_dict, dict):
                vol_24h_raw = vol_dict.get("h24", 0)
            else:
                vol_24h_raw = attrs.get("volume_in_usd", {}).get("h24", 0) if isinstance(attrs.get("volume_in_usd"), dict) else 0

            try:
                volume = float(vol_24h_raw) if vol_24h_raw is not None else 0.0
            except (ValueError, TypeError):
                volume = 0.0

            # 24h Buys
            txns = attrs.get("transactions", {}).get("h24", {})
            if isinstance(txns, dict):
                buys_raw = txns.get("buys", 0)
            else:
                buys_raw = attrs.get("buys_24h", 0)

            try:
                buys = float(buys_raw) if buys_raw is not None else 0.0
            except (ValueError, TypeError):
                buys = 0.0

            passes = (reserve >= min_reserves and volume >= min_volume and buys >= min_buys)
            pool_record = {
                "pool_id": pool_id,
                "network": network,
                "name": pool_name,
                "pool_name": pool_name,
                "reserve_usd": reserve,
                "reserves_usd": reserve,
                "volume_24h": volume,
                "volume_24h_usd": volume,
                "buys_24h": int(buys),
                "status": "VERIFIED" if passes else "BELOW THRESHOLD"
            }
            inspected_pools.append(pool_record)
            if passes:
                filtered_pools.append(pool_record)

        fail_reasons = []
        if not pool_list:
            fail_reasons.append("No DEX pools returned by CoinGecko On-Chain search")
        elif not filtered_pools:
            max_res = max((p["reserves_usd"] for p in inspected_pools), default=0.0)
            max_vol = max((p["volume_24h_usd"] for p in inspected_pools), default=0.0)
            max_buys = max((p["buys_24h"] for p in inspected_pools), default=0)
            if max_res < min_reserves:
                fail_reasons.append(f"Max reserves ${max_res:,.0f} < ${min_reserves:,.0f}")
            if max_vol < min_volume:
                fail_reasons.append(f"Max 24h vol ${max_vol:,.0f} < ${min_volume:,.0f}")
            if max_buys < min_buys:
                fail_reasons.append(f"Max 24h buys {max_buys} < {int(min_buys)}")

        is_safe = len(filtered_pools) > 0
        return {
            "symbol": symbol.upper(),
            "is_safe": is_safe,
            "total_pools_found": len(pool_list),
            "safe_pools_count": len(filtered_pools),
            "safe_pools": filtered_pools,
            "inspected_pools": inspected_pools[:10],
            "fail_reasons": fail_reasons,
            "warning": None if is_safe else "Warning: No on-chain pools met minimum liquidity/volume/buys thresholds. Risk of honeypot or illiquidity!"
        }
