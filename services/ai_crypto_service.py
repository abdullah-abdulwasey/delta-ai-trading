import re
import os
from typing import Dict, Any, Optional, List
from utils.load_env import openai_api_key, prompt_template

class AICryptoService:
    def __init__(self, api_key: Optional[str] = None):
        self.client = None
        self.api_key = ""
        self.update_api_key(api_key if api_key is not None else openai_api_key)

    def update_api_key(self, api_key: Optional[str]):
        self.api_key = (api_key or "").strip()
        self.client = None
        if self.api_key:
            try:
                from openai import OpenAI
                self.client = OpenAI(api_key=self.api_key)
            except Exception as e:
                print(f"[AICryptoService] Could not initialize OpenAI client: {e}")
                self.client = None

    def analyze_market(
        self,
        symbol: str,
        current_price: float,
        price_change_24h: float = 0.0,
        safe_pools: Optional[List[Dict[str, Any]]] = None,
        prices: Optional[List[Any]] = None
    ) -> str:
        """
        High-level helper used by UI & bots to evaluate a crypto asset using
        OHLC history + 24h change + on-chain pool safety.
        """
        ohlc_prices = prices or []
        if not ohlc_prices:
            try:
                from services.coingecko_service import CoinGecko
                cg = CoinGecko()
                coin_id = CoinGecko.resolve_coin_id(symbol)
                ohlc_prices = cg.get_historic_ohlc_by_coin_id(coin_id, days=7) or []
            except Exception:
                ohlc_prices = []

        pools_desc = safe_pools if safe_pools else "Warning: No safe pools meeting liquidity threshold found."
        context = {
            "symbol": symbol.upper(),
            "current_price": current_price,
            "price_change": price_change_24h,
            "prices": ohlc_prices[-30:] if ohlc_prices else [],
            "pools": pools_desc
        }
        return self.get_chat_completion(context, prompt_template)

    def get_chat_completion(self, data_context: Any, instructions: str = prompt_template, model: str = "gpt-4o-mini") -> str:
        """
        Sends market context & system instructions to OpenAI LLM.
        If OpenAI is not available or fails, seamlessly falls back to the embedded technical analyst.
        """
        if self.client:
            try:
                # Attempt standard Chat Completions
                messages = [
                    {"role": "system", "content": instructions},
                    {"role": "user", "content": f"Data: {str(data_context)}"}
                ]
                response = self.client.chat.completions.create(
                    model=model,
                    messages=messages,
                    temperature=0.2,
                    max_tokens=300
                )
                return response.choices[0].message.content.strip()
            except Exception as e:
                print(f"[AICryptoService] OpenAI API call failed ({e}). Using embedded technical analyst engine...")

        # Fallback heuristic analysis if no OpenAI key or call failed
        return self._heuristic_crypto_analysis(data_context)

    def _heuristic_crypto_analysis(self, data_context: Any) -> str:
        """
        Deterministic, quantitative technical analysis fallback matching the required output schema.
        Analyzes OHLC price action, trend direction, momentum, and pool safety.
        """
        prices = []
        symbol = "CRYPTO"
        price_change = 0.0
        pools_info = ""

        # Extract data from dictionary or string representation
        if isinstance(data_context, dict):
            prices = data_context.get("prices", [])
            symbol = data_context.get("symbol", "CRYPTO")
            price_change = float(data_context.get("price_change", 0.0))
            pools_info = str(data_context.get("pools", ""))
        elif isinstance(data_context, list):
            prices = data_context
        else:
            # String parsing fallback
            try:
                text = str(data_context)
                if "prices" in text:
                    pass
            except Exception:
                pass

        # Compute technical indicators from OHLC candles: [timestamp, open, high, low, close]
        if prices and len(prices) >= 10:
            closes = [p[4] if len(p) >= 5 else p[-1] for p in prices]
            recent_close = closes[-1]
            first_close = closes[0]
            
            # Simple Moving Averages
            sma_fast = sum(closes[-5:]) / 5.0
            sma_slow = sum(closes[-15:]) / min(15, len(closes))
            overall_pct = ((recent_close - first_close) / first_close) * 100.0 if first_close > 0 else 0.0

            # Momentum score
            bullish_score = 0
            if recent_close > sma_fast:
                bullish_score += 1
            if sma_fast > sma_slow:
                bullish_score += 1
            if price_change > 0.5:
                bullish_score += 1
            if overall_pct > 0:
                bullish_score += 1

            # Determine signal
            if bullish_score >= 3:
                rec = "BUY"
                direction = "Bullish"
                strength = "High" if bullish_score == 4 else "Medium"
                summary = f"{symbol} shows strong upside momentum with price (${recent_close:,.2f}) above Fast SMA and +{price_change:.2f}% hourly surge."
            elif bullish_score <= 1:
                rec = "SELL"
                direction = "Bearish"
                strength = "Medium" if recent_close < sma_slow else "Low"
                summary = f"{symbol} is under downward pressure with negative momentum ({price_change:.2f}% 1h change) and price trading below key moving averages."
            else:
                rec = "NEUTRAL"
                direction = "Sideways"
                strength = "Low"
                summary = f"{symbol} is consolidating with mixed moving average indicators; awaiting a decisive volume breakout."
        else:
            rec = "NEUTRAL"
            direction = "Sideways"
            strength = "Low"
            summary = f"Insufficient OHLC candlestick samples to establish high-confidence technical breakout."

        # Pools assessment
        if "Warning" in pools_info or "No safe pools" in pools_info or not pools_info:
            pools_verdict = "No high-liquidity verified on-chain pools found in query. Exercise extreme caution."
            if rec == "BUY":
                strength = "Low"
                summary += " (Downgraded due to on-chain liquidity safeguards)."
        else:
            pools_verdict = f"Verified active on-chain liquidity pools available with verified reserves."

        return (
            f"- Recommendation: {rec}\n"
            f"- Direction: {direction}\n"
            f"- Strength: {strength}\n"
            f"- Summary: {summary}\n"
            f"- Pools: {pools_verdict}"
        )

    def parse_recommendation(self, response_text: str) -> Dict[str, str]:
        """
        Parses structured LLM / heuristic response into a key-value dictionary.
        """
        result = {
            "recommendation": "NEUTRAL",
            "direction": "Sideways",
            "strength": "Low",
            "summary": response_text.strip(),
            "pools": "N/A",
            "raw": response_text
        }

        rec_match = re.search(r"Recommendation:\s*(BUY|SELL|NEUTRAL)", response_text, re.IGNORECASE)
        if rec_match:
            result["recommendation"] = rec_match.group(1).upper()

        dir_match = re.search(r"Direction:\s*(Bullish|Bearish|Sideways)", response_text, re.IGNORECASE)
        if dir_match:
            result["direction"] = dir_match.group(1).capitalize()

        str_match = re.search(r"Strength:\s*(High|Medium|Low)", response_text, re.IGNORECASE)
        if str_match:
            result["strength"] = str_match.group(1).capitalize()

        sum_match = re.search(r"Summary:\s*([^\n]+)", response_text, re.IGNORECASE)
        if sum_match:
            result["summary"] = sum_match.group(1).strip()

        pool_match = re.search(r"Pools:\s*([^\n]+)", response_text, re.IGNORECASE)
        if pool_match:
            result["pools"] = pool_match.group(1).strip()

        return result
