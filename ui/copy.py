"""
Central Plain-English Copy & Glossary Repository (Phase C)
Provides consistent terminology, jargon translation between Beginner and Pro modes,
detailed tooltips, and searchable glossary definitions.
"""

from typing import Dict, Any, Optional

# -----------------------------------------------------------------------------
# 1. JARGON DICTIONARY (Beginner Plain-English vs Pro Institutional Terms)
# -----------------------------------------------------------------------------
TERMS = {
    "equity": {
        "beginner": "Account Value",
        "pro": "Portfolio Equity",
        "tooltip": "The total estimated value of your trading account right now, including cash and current holdings."
    },
    "today_pnl": {
        "beginner": "Today's Profit / Loss",
        "pro": "Today's P&L",
        "tooltip": "How much money your account has gained or lost since midnight UTC today."
    },
    "total_pnl": {
        "beginner": "Total Growth",
        "pro": "Total Net P&L",
        "tooltip": "Your overall profit or loss percentage since you started this practice account."
    },
    "open_positions": {
        "beginner": "Investments Owned",
        "pro": "Open Positions",
        "tooltip": "The stocks or cryptocurrencies the bot currently holds for you with active automatic safety stops."
    },
    "drawdown": {
        "beginner": "Drop from Peak Balance",
        "pro": "Drawdown (% from High Watermark)",
        "tooltip": "How much your account has dropped from its all-time highest value. If this drops too far, the bot automatically pauses for safety."
    },
    "spread": {
        "beginner": "Trend Gap",
        "pro": "Indicator Spread",
        "tooltip": "The difference between the short-term and long-term averages. A positive gap suggests an upward momentum."
    },
    "fast_sma": {
        "beginner": "Short-term average",
        "pro": "Fast SMA",
        "tooltip": "The average price over recent days (e.g., 20 days). Reacts quickly to new price changes."
    },
    "slow_sma": {
        "beginner": "Long-term average",
        "pro": "Slow SMA",
        "tooltip": "The average price over a longer period (e.g., 50 days). Shows the overall big-picture direction."
    },
    "crossover_bull": {
        "beginner": "Uptrend Starting (Golden Cross)",
        "pro": "Bullish Crossover",
        "tooltip": "Occurs when the short-term average climbs above the long-term average, signaling potential rising prices."
    },
    "crossover_bear": {
        "beginner": "Downtrend Starting (Death Cross)",
        "pro": "Bearish Crossover",
        "tooltip": "Occurs when the short-term average falls below the long-term average, signaling potential falling prices."
    },
    "halted": {
        "beginner": "Paused for Safety",
        "pro": "Risk Circuit Breaker Active",
        "tooltip": "Trading is temporarily paused to protect your money because a safety rule was triggered. You can reset this in Settings."
    },
    "skipped": {
        "beginner": "Not needed this round",
        "pro": "Skipped / Deferred",
        "tooltip": "This step was not needed in the current check cycle."
    },
    "paper_mode": {
        "beginner": "Practice Sandbox (Fake Money)",
        "pro": "Simulation / Paper Sandbox",
        "tooltip": "All trades use virtual simulation money. You can never lose real funds in this mode."
    },
    "live_mode": {
        "beginner": "REAL MONEY AT RISK",
        "pro": "Live Broker Execution",
        "tooltip": "Orders are routed to a real broker with real money. Losses are real. Use extreme caution."
    }
}


def get_label(term_key: str, is_beginner: bool = True) -> str:
    """Retrieves user-friendly label depending on active mode."""
    item = TERMS.get(term_key)
    if not item:
        return term_key.replace("_", " ").title()
    return item["beginner"] if is_beginner else item["pro"]


def get_tooltip(term_key: str) -> str:
    """Retrieves plain-English explanation for a given term."""
    item = TERMS.get(term_key)
    return item["tooltip"] if item else "No description available."


# -----------------------------------------------------------------------------
# 2. MARKET DESCRIPTIONS (Beginner One-Liners)
# -----------------------------------------------------------------------------
MARKET_DESCRIPTIONS = {
    "US_STOCKS": {
        "title": "🇺🇸 US Stocks",
        "badge": "Top 30 American Companies",
        "desc": "Apple, Microsoft, Tesla, NVIDIA traded on NASDAQ/NYSE in USD ($). Open 9:30 AM – 4:00 PM EST Mon–Fri."
    },
    "INDIA_NSE": {
        "title": "🇮🇳 Indian Stocks (NSE)",
        "badge": "Top 30 Indian Bluechips",
        "desc": "Reliance, TCS, HDFC Bank traded on the National Stock Exchange in Rupees (₹). Open 9:15 AM – 3:30 PM IST Mon–Fri."
    },
    "CRYPTO_247": {
        "title": "🪙 Crypto 24/7",
        "badge": "Top 20 Digital Assets",
        "desc": "Bitcoin, Ethereum, Solana traded continuous 24/7/365 across global markets in USD ($). Never closes."
    },
    "COMMODITIES_FOREX": {
        "title": "🌐 Forex & Gold",
        "badge": "Currencies & Metals",
        "desc": "Major currency exchange pairs (EUR/USD, GBP/USD) and Gold (XAU/USD). Open 24 hours weekdays."
    }
}


# -----------------------------------------------------------------------------
# 3. SIGNAL LABELS & FRIENDLY REASONS
# -----------------------------------------------------------------------------
SIGNAL_COPY = {
    2: {
        "beginner": "▲▲ Strong Buy",
        "pro": "Strong Buy",
        "desc": "High confidence upward trend with strong momentum and volume confirmation."
    },
    1: {
        "beginner": "▲ Buy",
        "pro": "Buy",
        "desc": "Positive trend signal detected; passed all active safety filters."
    },
    0: {
        "beginner": "● Wait",
        "pro": "Hold",
        "desc": "No clear trend right now. Standing aside to protect capital."
    },
    -1: {
        "beginner": "▼ Sell",
        "pro": "Sell",
        "desc": "Downward momentum starting. Take profits or close position."
    },
    -2: {
        "beginner": "▼▼ Strong Sell",
        "pro": "Strong Sell",
        "desc": "Strong downward trend. Exit immediately or avoid buying."
    }
}


def get_signal_display(signal_code: int, is_beginner: bool = True) -> Dict[str, str]:
    sig_info = SIGNAL_COPY.get(signal_code, SIGNAL_COPY[0])
    lbl = sig_info["beginner"] if is_beginner else sig_info["pro"]
    return {
        "label": lbl,
        "description": sig_info["desc"]
    }


# -----------------------------------------------------------------------------
# 4. SEARCHABLE GLOSSARY (For In-App Help & Tooltips)
# -----------------------------------------------------------------------------
GLOSSARY = {
    "Paper Trading": {
        "category": "Basics",
        "summary": "Practicing with fake simulated money.",
        "details": "A practice mode where you trade with simulated capital in real market conditions. You can see how strategies perform without risking actual money."
    },
    "Moving Average (SMA)": {
        "category": "Indicators",
        "summary": "The average closing price over a set period.",
        "details": "Smooths out day-to-day noise to show the true direction of price. A 20-day SMA averages the last 20 days. When price is above its average, it is usually in an uptrend."
    },
    "Golden Cross": {
        "category": "Signals",
        "summary": "Short-term average crosses above long-term average.",
        "details": "A classic bullish signal where a fast moving average (like 20-day) crosses above a slower moving average (like 50-day), indicating buyer momentum is building."
    },
    "Death Cross": {
        "category": "Signals",
        "summary": "Short-term average crosses below long-term average.",
        "details": "A classic bearish signal where a fast moving average drops below a slow moving average, warning that selling pressure is taking over."
    },
    "Stop-Loss (SL)": {
        "category": "Risk Protection",
        "summary": "An automatic exit price that limits your loss.",
        "details": "An order that automatically sells an investment if the price drops to a specific level, preventing a small loss from turning into a big disaster."
    },
    "Take-Profit (TP)": {
        "category": "Risk Protection",
        "summary": "An automatic exit price that locks in your gains.",
        "details": "A target price where the bot automatically closes your trade to lock in profits before the market has a chance to pull back."
    },
    "Trailing Stop": {
        "category": "Risk Protection",
        "summary": "A safety stop that follows price up but never drops back down.",
        "details": "As the investment rises, your safety stop ratchets higher behind it. If the price turns and drops, the trade closes with profits protected."
    },
    "Position Sizing": {
        "category": "Risk Protection",
        "summary": "Calculating how many shares/units to buy.",
        "details": "Rather than guessing, the bot calculates quantity based on your account size and the stop distance, risking only 1% of your account per trade."
    },
    "Drawdown": {
        "category": "Risk Protection",
        "summary": "The decline from your highest ever account balance.",
        "details": "Calculated as: (Peak Equity - Current Equity) / Peak Equity. If drawdown exceeds your limit (e.g. 5%), the bot automatically pauses trading to protect capital."
    },
    "Timeframe": {
        "category": "Market Data",
        "summary": "The time duration represented by each price bar.",
        "details": "Common timeframes are 5m, 15m, 1h, and 1d. A 1d timeframe means each candle shows one full day of trading, ideal for swing traders."
    },
    "Kill Switch": {
        "category": "Safety Emergency",
        "summary": "Emergency stop button (Ctrl+Shift+K).",
        "details": "Immediately cancels all open orders, sells all active holdings at market price, and stops the bot from placing any new trades until you reset it."
    },
    "RSI (Relative Strength Index)": {
        "category": "Indicators",
        "summary": "Measures whether an asset is overbought or oversold (0-100).",
        "details": "Values below 30 suggest an asset has been sold too aggressively and may bounce. Values above 70 suggest it may be overheating."
    },
    "ATR (Average True Range)": {
        "category": "Indicators",
        "summary": "Measures market volatility in dollar or point terms.",
        "details": "Tells you how much an asset typically moves in a day. The bot uses ATR to place realistic stop losses that won't get hit by normal market noise."
    },
    "Market Regime": {
        "category": "Filters",
        "summary": "Overall health of the broader market index.",
        "details": "Checks if the broad market (like SPY for US stocks or NIFTY for India) is above its 200-day average. New buys are blocked when the overall market is in a bear market."
    }
}
