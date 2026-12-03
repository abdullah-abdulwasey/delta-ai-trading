import os
import sys
import time
from pathlib import Path
from typing import Dict, Any, List, Tuple

# Ensure workspace root is in sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from services.coingecko_service import CoinGecko
from services.ai_crypto_service import AICryptoService
from utils.load_env import prompt_template, tp, sl

def run_ai_crypto_backtest(
    symbol_or_id: str = "bitcoin",
    days: int = 60,
    take_profit: float = tp,
    stop_loss: float = sl,
    sample_stride: int = 4
) -> Dict[str, Any]:
    """
    Backtests an AI crypto trading strategy over historical candlestick data.
    Evaluates historical candle slices against the AI decision engine,
    simulating trades with hard Stop-Loss and Take-Profit rules.
    """
    cg = CoinGecko()
    ai = AICryptoService()

    # 1. Fetch OHLC historical candles
    # Format: [[timestamp, open, high, low, close], ...]
    resolved_id = CoinGecko.resolve_coin_id(symbol_or_id)
    ohlc_data = cg.get_historic_ohlc_by_coin_id(resolved_id, vs_currency="usd", days=days)
    
    # If CoinGecko didn't return data (rate limit or offline), fallback to yfinance
    if not ohlc_data or len(ohlc_data) < 20:
        import yfinance as yf
        yf_ticker = f"{symbol_or_id.upper().replace('-USD', '')}-USD"
        try:
            df = yf.download(yf_ticker, period=f"{days}d", interval="1h", progress=False)
            if not df.empty:
                if hasattr(df.columns, "get_level_values"):
                    df.columns = df.columns.get_level_values(0)
                ohlc_data = []
                for idx, row in df.iterrows():
                    ts = int(idx.timestamp() * 1000)
                    ohlc_data.append([ts, float(row["Open"]), float(row["High"]), float(row["Low"]), float(row["Close"])])
        except Exception as e:
            print(f"[AI Backtest] Yahoo Finance fallback error: {e}")

    if not ohlc_data or len(ohlc_data) < 15:
        raise ValueError(f"Insufficient historical data available for {symbol_or_id} ({len(ohlc_data)} candles).")

    # 2. Iterate through candle history
    # To keep response fast, step by sample_stride
    trades = []
    signals = []
    active_position = None  # {"entry_price": float, "entry_time": int, "index": int}

    start_idx = max(15, sample_stride)
    final_price = ohlc_data[-1][4]

    for i in range(start_idx, len(ohlc_data), sample_stride):
        price_slice = ohlc_data[:i]
        current_candle = ohlc_data[i]
        timestamp = current_candle[0]
        close_price = current_candle[4]

        # Calculate 1h price change from previous candle
        prev_close = price_slice[-1][4]
        hourly_change = ((close_price - prev_close) / prev_close) * 100.0 if prev_close > 0 else 0.0

        # Context for AI
        data_payload = {
            "symbol": symbol_or_id.upper(),
            "coin_id": resolved_id,
            "price_change": hourly_change,
            "prices": price_slice[-30:] # Pass recent 30-candle window for speed and clarity
        }

        # Check existing position for Stop-Loss or Take-Profit
        if active_position is not None:
            entry_price = active_position["entry_price"]
            pnl_pct = ((close_price - entry_price) / entry_price) * 100.0
            
            # Stop loss hit
            if pnl_pct <= -abs(stop_loss):
                trades.append({
                    "entry_time": active_position["entry_time"],
                    "entry_price": entry_price,
                    "exit_time": timestamp,
                    "exit_price": close_price,
                    "pnl_pct": pnl_pct,
                    "exit_reason": "STOP_LOSS"
                })
                active_position = None
            # Take profit hit
            elif pnl_pct >= abs(take_profit):
                trades.append({
                    "entry_time": active_position["entry_time"],
                    "entry_price": entry_price,
                    "exit_time": timestamp,
                    "exit_price": close_price,
                    "pnl_pct": pnl_pct,
                    "exit_reason": "TAKE_PROFIT"
                })
                active_position = None

        # Query AI recommendation
        raw_response = ai.get_chat_completion(data_payload, prompt_template)
        parsed = ai.parse_recommendation(raw_response)
        
        signals.append({
            "timestamp": timestamp,
            "price": close_price,
            "signal": parsed["recommendation"],
            "direction": parsed["direction"],
            "strength": parsed["strength"],
            "summary": parsed["summary"]
        })

        # Handle trade signal
        if parsed["recommendation"] == "BUY" and active_position is None:
            active_position = {
                "entry_price": close_price,
                "entry_time": timestamp,
                "index": i
            }
        elif parsed["recommendation"] == "SELL" and active_position is not None:
            entry_price = active_position["entry_price"]
            pnl_pct = ((close_price - entry_price) / entry_price) * 100.0
            trades.append({
                "entry_time": active_position["entry_time"],
                "entry_price": entry_price,
                "exit_time": timestamp,
                "exit_price": close_price,
                "pnl_pct": pnl_pct,
                "exit_reason": "AI_SELL_SIGNAL"
            })
            active_position = None

    # Close remaining open position at final price
    if active_position is not None:
        entry_price = active_position["entry_price"]
        pnl_pct = ((final_price - entry_price) / entry_price) * 100.0
        trades.append({
            "entry_time": active_position["entry_time"],
            "entry_price": entry_price,
            "exit_time": ohlc_data[-1][0],
            "exit_price": final_price,
            "pnl_pct": pnl_pct,
            "exit_reason": "BACKTEST_END"
        })

    # Summary performance metrics
    total_trades = len(trades)
    winning_trades = [t for t in trades if t["pnl_pct"] > 0]
    losing_trades = [t for t in trades if t["pnl_pct"] <= 0]
    win_rate = (len(winning_trades) / total_trades * 100.0) if total_trades > 0 else 0.0
    avg_pnl = (sum(t["pnl_pct"] for t in trades) / total_trades) if total_trades > 0 else 0.0
    cumulative_pnl = sum(t["pnl_pct"] for t in trades)

    return {
        "symbol": symbol_or_id.upper(),
        "resolved_id": resolved_id,
        "total_candles": len(ohlc_data),
        "total_trades": total_trades,
        "winning_trades": len(winning_trades),
        "losing_trades": len(losing_trades),
        "win_rate_pct": round(win_rate, 2),
        "avg_pnl_pct": round(avg_pnl, 2),
        "cumulative_pnl_pct": round(cumulative_pnl, 2),
        "start_price": ohlc_data[0][4],
        "final_price": final_price,
        "trades": trades,
        "signals": signals[-20:] # Last 20 signals for inspection
    }

if __name__ == "__main__":
    import sys
    target = sys.argv[1] if len(sys.argv) > 1 else "BTC"
    print(f"Running AI Crypto Backtest for {target}...")
    res = run_ai_crypto_backtest(target, days=30)
    print(f"Backtest Finished:")
    print(f"Total Trades: {res['total_trades']} | Win Rate: {res['win_rate_pct']}% | Cumulative PnL: {res['cumulative_pnl_pct']}%")
