import os
from typing import Dict, Any, Optional
import pandas as pd
import yfinance as yf
import backtrader as bt
from strategies.registry import get_strategy
from models.sma_strategy import UniversalBacktestStrategy

class SignalPandasData(bt.feeds.PandasData):
    """Custom PandasData feed exposing pre-computed strategy signals."""
    lines = ('signal', 'confidence',)
    params = (
        ('signal', -1),
        ('confidence', -1),
    )

class PortfolioTracker(bt.Analyzer):
    def __init__(self):
        self.dates = []
        self.values = []
        self.trades = []

    def next(self):
        self.dates.append(self.data.datetime.date(0))
        self.values.append(self.strategy.broker.getvalue())

    def notify_trade(self, trade):
        if trade.isclosed:
            self.trades.append({
                "bar": len(self.dates),
                "pnl": trade.pnl,
                "pnlcomm": trade.pnlcomm,
                "size": trade.size,
                "price": trade.price,
                "value": trade.value
            })

def run_backtest_simulation(
    ticker: str = "SPY",
    period: str = "2y",
    strategy_id: str = "sma_crossover",
    strategy_params: Optional[Dict[str, Any]] = None,
    initial_cash: float = 10000.0,
    commission: float = 0.001,
    df: Optional[pd.DataFrame] = None,
    **kwargs
) -> Dict[str, Any]:
    """
    Executes backtest simulation using the EXACT SAME strategy classes as the live scanner.
    Calculates strategy metrics and Buy & Hold benchmark.
    """
    # Backward compatibility with legacy positional/keyword fast_period/slow_period
    params = dict(strategy_params or {})
    if "fast_period" in kwargs:
        params["fast_period"] = kwargs["fast_period"]
    if "slow_period" in kwargs:
        params["slow_period"] = kwargs["slow_period"]

    # 1. Fetch historical candle data if not directly provided
    if df is None:
        df = yf.download(ticker, period=period, interval="1d", progress=False)
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)

        df = df[["Open", "High", "Low", "Close", "Volume"]].dropna()
        df.index = pd.to_datetime(df.index)
        df = df.sort_index()
    else:
        df = df.copy()

    if len(df) < 35:
        raise ValueError(f"Insufficient historical data for {ticker} (only {len(df)} candles returned).")

    # 2. Execute Unified Strategy (Single Source of Truth)
    strategy_instance = get_strategy(strategy_id, **params)
    signals_df = strategy_instance.generate(df)

    # 3. Calculate Buy-and-Hold benchmark
    start_close = float(df['Close'].iloc[0])
    end_close = float(df['Close'].iloc[-1])
    buy_hold_pct = ((end_close - start_close) / start_close) * 100.0 if start_close > 0 else 0.0
    buy_hold_final = initial_cash * (1.0 + (buy_hold_pct / 100.0))

    # 4. Feed into Backtrader
    data = SignalPandasData(dataname=signals_df)

    cerebro = bt.Cerebro()
    cerebro.broker.set_coc(False)  # Enforce Cheat-On-Close False: Signals computed on bar t fill at bar t+1 open!
    cerebro.addstrategy(UniversalBacktestStrategy)
    cerebro.adddata(data)
    cerebro.broker.setcash(initial_cash)
    cerebro.broker.setcommission(commission=commission)

    # Analyzers
    cerebro.addanalyzer(bt.analyzers.DrawDown, _name='drawdown')
    cerebro.addanalyzer(bt.analyzers.TradeAnalyzer, _name='trades')
    cerebro.addanalyzer(PortfolioTracker, _name='tracker')

    results = cerebro.run()
    first_strat = results[0]

    final_val = cerebro.broker.getvalue()
    net_pnl = final_val - initial_cash
    pct_return = (net_pnl / initial_cash) * 100.0

    dd_analyzer = first_strat.analyzers.drawdown.get_analysis()
    max_dd = dd_analyzer.get('max', {}).get('drawdown', 0.0)

    trade_analyzer = first_strat.analyzers.trades.get_analysis()
    total_trades = trade_analyzer.get('total', {}).get('closed', 0)
    won_trades = trade_analyzer.get('won', {}).get('total', 0)
    win_rate = (won_trades / total_trades * 100.0) if total_trades > 0 else 0.0

    tracker = first_strat.analyzers.tracker

    return {
        "ticker": ticker,
        "strategy_id": strategy_id,
        "strategy_name": strategy_instance.name,
        "initial_cash": initial_cash,
        "final_value": final_val,
        "net_pnl": net_pnl,
        "pct_return": pct_return,
        "buy_hold_pct": buy_hold_pct,
        "buy_hold_final": buy_hold_final,
        "max_drawdown": max_dd,
        "total_trades": total_trades,
        "win_rate": win_rate,
        "dates": tracker.dates,
        "equity_curve": tracker.values,
        "df": signals_df
    }
