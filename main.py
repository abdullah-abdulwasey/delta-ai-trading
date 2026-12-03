import sys
import time
from datetime import datetime
import pandas as pd
import yfinance as yf
from dotenv import load_dotenv
load_dotenv()
from execution.alpaca_client import AlpacaExecutor
from risk.risk_manager import RiskManager

def get_latest_data(symbol="SPY"):
    df = yf.download(symbol, period="3mo", interval="1d", progress=False)
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    return df.dropna()

def calculate_signals(df, fast_period=10, slow_period=30):
    df['fast_sma'] = df['Close'].rolling(window=fast_period).mean()
    df['slow_sma'] = df['Close'].rolling(window=slow_period).mean()
    latest = df.iloc[-1]
    prev = df.iloc[-2]
    
    if prev['fast_sma'] <= prev['slow_sma'] and latest['fast_sma'] > latest['slow_sma']:
        return 1 
    elif prev['fast_sma'] >= prev['slow_sma'] and latest['fast_sma'] < latest['slow_sma']:
        return -1 
    return 0

def run_continuous_bot():
    print("--- Starting Continuous Algo Trading Bot (CLI Mode) ---")
    executor = AlpacaExecutor()
    risk_engine = RiskManager(max_drawdown_pct=5.0, max_position_size_pct=10.0)
    symbol = "SPY"
    
    while True:
        try:
            # 1. Verify Market Hours
            clock = executor.client.get_clock()
            if not clock.is_open:
                print(f"[{datetime.now().strftime('%H:%M:%S')}] Market Closed. Sleeping for 15 minutes...")
                time.sleep(900)
                continue

            print(f"\n[{datetime.now().strftime('%H:%M:%S')}] Market Open. Executing cycle...")
            
            # 2. Sync Portfolio State
            account = executor.client.get_account()
            current_portfolio_value = float(account.equity)
            risk_engine.update_peak(current_portfolio_value)
            
            # 3. Check Risk Limits
            if risk_engine.is_trading_halted(current_portfolio_value):
                print("Trading permanently halted by Risk Manager. Exiting bot.")
                break
                
            # 4. Ingest Data & Evaluate
            df = get_latest_data(symbol)
            latest_price = float(df['Close'].iloc[-1])
            signal = calculate_signals(df)
            current_position = executor.get_position(symbol)
            
            # 5. Execute Routing
            if signal == 1:
                if current_position:
                    print(f"Signal: BUY. Holding {current_position.qty} shares. Ignoring.")
                else:
                    qty = risk_engine.calculate_position_size(current_portfolio_value, latest_price)
                    if qty > 0:
                        executor.execute_test_trade(symbol=symbol, qty=qty)
            elif signal == -1:
                if current_position:
                    executor.close_position(symbol)
                else:
                    print("Signal: SELL. No open position to close.")
            else:
                print(f"Signal: HOLD. Latest Price: ${latest_price:.2f}")

            # Sleep for 1 hour to prevent API rate limiting on a daily strategy
            print("Cycle complete. Sleeping for 1 hour...")
            time.sleep(3600)

        except Exception as e:
            print(f"Loop Error: {e}")
            time.sleep(60)

if __name__ == "__main__":
    if "--ai-crypto" in sys.argv:
        from ai_crypto_bot import run_cli_ai_bot
        run_cli_ai_bot()
    elif "--ai-backtest" in sys.argv:
        from backtest.ai_crypto_backtest import run_ai_crypto_backtest
        symbol = sys.argv[2] if len(sys.argv) > 2 and not sys.argv[2].startswith("--") else "BTC"
        print(f"Running AI Crypto Backtest for {symbol}...")
        res = run_ai_crypto_backtest(symbol, days=30)
        print(f"Results: Win Rate: {res['win_rate_pct']}% | Total Trades: {res['total_trades']} | Cumulative PnL: {res['cumulative_pnl_pct']}%")
    elif "--cli" in sys.argv:
        run_continuous_bot()
    else:
        # Default to the GUI Dashboard
        from gui import main as gui_main
        gui_main()
