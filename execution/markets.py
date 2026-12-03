# Market definitions and preset baskets
from typing import List, Tuple, Optional

MARKET_PRESETS = {
    "US_STOCKS": {
        "name": "🇺🇸 US Equities (S&P 500 / NASDAQ Top 30)",
        "currency": "$",
        "supported_brokers": ["simulation", "alpaca", "ibkr", "tradier"],
        "default_broker": "simulation",
        "market_hours": "09:30 - 16:00 EST (Mon-Fri)",
        "symbols": [
            "SPY", "QQQ", "AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META",
            "TSLA", "AVGO", "JPM", "LLY", "V", "UNH", "XOM", "WMT",
            "MA", "JNJ", "PG", "HD", "COST", "ORCL", "BAC", "ABBV",
            "CRM", "NFLX", "CVX", "AMD", "KO", "PEP"
        ]
    },
    "INDIA_NSE": {
        "name": "🇮🇳 Indian Equities (NSE Top 30 / Nifty)",
        "currency": "₹",
        "supported_brokers": ["simulation", "zerodha", "upstox", "angelone"],
        "default_broker": "simulation",
        "market_hours": "09:15 - 15:30 IST (Mon-Fri)",
        "symbols": [
            "RELIANCE.NS", "TCS.NS", "HDFCBANK.NS", "BHARTIARTL.NS", "ICICIBANK.NS",
            "INFY.NS", "SBIN.NS", "ITC.NS", "HINDUNILVR.NS", "LT.NS",
            "BAJFINANCE.NS", "HCLTECH.NS", "MARUTI.NS", "SUNPHARMA.NS", "KOTAKBANK.NS",
            "ONGC.NS", "NTPC.NS", "AXISBANK.NS", "TITAN.NS", "ADANIENT.NS",
            "WIPRO.NS", "POWERGRID.NS", "ULTRACEMCO.NS", "COALINDIA.NS", "BAJAJFINSV.NS",
            "TATASTEEL.NS", "M&M.NS", "ASIANPAINT.NS", "NESTLEIND.NS", "TECHM.NS"
        ]
    },
    "CRYPTO_247": {
        "name": "🪙 Crypto 24/7 (Top 20 Digital Assets)",
        "currency": "$",
        "supported_brokers": ["simulation", "binance", "coinbase", "ccxt"],
        "default_broker": "simulation",
        "market_hours": "24/7/365 Continuous",
        "symbols": [
            "BTC-USD", "ETH-USD", "SOL-USD", "BNB-USD", "XRP-USD",
            "DOGE-USD", "ADA-USD", "AVAX-USD", "LINK-USD", "NEAR-USD",
            "LTC-USD", "DOT-USD", "BCH-USD", "SHIB-USD", "TRX-USD",
            "XLM-USD", "ETC-USD", "FIL-USD", "ATOM-USD", "ALGO-USD"
        ]
    },
    "COMMODITIES_FOREX": {
        "name": "🌐 Forex & Commodities (Gold, Silver, FX)",
        "currency": "$",
        "supported_brokers": ["simulation", "ibkr"],
        "default_broker": "simulation",
        "market_hours": "Sun 17:00 - Fri 17:00 EST",
        "symbols": [
            "GLD", "SLV", "USO", "EURUSD=X", "GBPUSD=X", "USDJPY=X", "AUDUSD=X", "USDINR=X"
        ]
    }
}

def is_broker_compatible(market_preset: str, broker_type: str) -> bool:
    """Checks whether the chosen broker can trade the requested market."""
    if market_preset not in MARKET_PRESETS:
        return False
    supported = MARKET_PRESETS[market_preset].get("supported_brokers", [])
    return (broker_type or "").lower() in [b.lower() for b in supported]

def suggest_broker_for_market(market_preset: str) -> str:
    """Returns the recommended default broker for a given market."""
    preset = MARKET_PRESETS.get(market_preset, {})
    return preset.get("default_broker", "simulation")

def get_compatible_brokers(market_preset: str) -> List[str]:
    """Returns list of all brokers that support this market preset."""
    preset = MARKET_PRESETS.get(market_preset, {})
    return list(preset.get("supported_brokers", []))

def get_compatible_markets(broker_type: str) -> List[str]:
    """Returns list of all market presets supported by a given broker."""
    b = (broker_type or "").lower()
    return [
        m for m, config in MARKET_PRESETS.items()
        if b in [sb.lower() for sb in config.get("supported_brokers", [])]
    ]

def validate_market_broker_pair(market_preset: str, broker_type: str) -> Tuple[bool, str]:
    """Validates market and broker combination, returning ok and reason/suggestion message."""
    b = (broker_type or "").lower()
    if market_preset not in MARKET_PRESETS:
        return False, f"Unknown market preset: '{market_preset}'"

    preset_name = MARKET_PRESETS[market_preset]["name"]
    supported = MARKET_PRESETS[market_preset]["supported_brokers"]
    if b not in [sb.lower() for sb in supported]:
        suggested = suggest_broker_for_market(market_preset)
        return False, (
            f"Broker '{broker_type.upper()}' is not compatible with {preset_name}. "
            f"Supported brokers: {', '.join(s.upper() for s in supported)}. "
            f"Suggested broker: '{suggested.upper()}'."
        )
    return True, f"Compatible: {broker_type.upper()} supports {preset_name}."
