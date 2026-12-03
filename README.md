# Algo Trading Bot — Universal Multi-Market & Multi-Broker Intelligence Station

An institutional-grade algorithmic trading dashboard and execution engine capable of scanning, analyzing, and trading across **US Equities**, **Indian NSE/BSE Markets**, **24/7 Cryptocurrencies**, and **Forex/Commodities**.

---

## 🚀 Quick Launch

### Double-Click Launcher
Double-click [`run_gui.bat`](file:///c:/Users/ADMIN/Desktop/algo-trading-bot/run_gui.bat) in the project folder.

### Command Line
```powershell
.\venv\Scripts\python.exe gui.py
```

---

## 🌐 Supported Markets & Asset Baskets

Switch between any market instantly via the top-header **Market Dropdown**:

| Market | Preset Basket | Native Currency | Supported Brokers |
| :--- | :--- | :--- | :--- |
| 🇺🇸 **US Equities** | Top 30 S&P 500 / NASDAQ (`SPY`, `AAPL`, `MSFT`, `NVDA`, `AMZN`, `TSLA`...) | **`$`** (USD) | Simulation, Alpaca Paper/Live, Interactive Brokers |
| 🇮🇳 **Indian Markets** | Top 30 NSE / Nifty 50 (`RELIANCE.NS`, `TCS.NS`, `HDFCBANK.NS`, `INFY.NS`...) | **`₹`** (INR) | Simulation, Zerodha Kite Connect, Upstox |
| 🪙 **Crypto 24/7** | Top 20 Digital Assets (`BTC-USD`, `ETH-USD`, `SOL-USD`, `DOGE-USD`...) | **`$`** (USDT) | Simulation, Binance, Coinbase, CCXT |
| 🌐 **Forex & Gold** | Global Currencies & Commodities (`GLD`, `SLV`, `EURUSD=X`, `GBPUSD=X`...) | **`$`** (USD) | Simulation, Interactive Brokers |

---

## 🔌 Supported Broker Adapters

Select your broker in the **⚙ BROKERS & SETTINGS** tab:
1. **Simulation Sandbox (Default):**
   - Works immediately out of the box with **zero accounts or API keys required**.
   - Pulls real-time market data and executes realistic simulated orders with a virtual ledger (\$100,000 or ₹10,00,000).
2. **Alpaca Paper / Live:**
   - Brokerage connectivity for US stocks and ETFs.
3. **Zerodha Kite Connect:**
   - Direct API connectivity for Indian equities on NSE and BSE.
4. **Binance / CCXT:**
   - Connects to 24/7 cryptocurrency exchanges.

---

## 🖥 Key Dashboard Features

* **Real-Time Scanner Table:** Live status of all assets in the selected market showing Price, Fast SMA(10), Slow SMA(30), Spread, and Signal.
* **Interactive Dual-Pane Chart:** Click any asset in the table to view its candlestick/SMA chart and crossover markers.
* **1-Click Test Buy & Sell:** Test order fills immediately on any selected asset (`🛒 TEST BUY`).
* **Emergency Close All:** Instantly liquidate all open positions across the entire portfolio (`🚨 CLOSE ALL`).
* **Backtest Laboratory:** Simulate strategies across 2 years of history for any stock, ETF, or cryptocurrency.
* **🤖 AI Crypto Agent & Honeypot Shield:**
  - **CoinGecko Integration:** Live market cap rankings, real-time prices, and 180-day hourly OHLC candlestick feeds.
  - **On-Chain Pool & Scam Protection:** Automatically queries on-chain pools to verify liquidity reserves (>\$1,000,000), 24h volume (>\$1,000,000), and buyer count (>1,000 txns) to block honeypots and rugpulls.
  - **AI Decision Core (LLM):** Ingests OHLC technical trends and generates formatted trade recommendations (Recommendation, Direction, Strength, Summary, and Pools verdict).
  - **Automated Take-Profit & Stop-Loss:** Hardcoded trailing risk checks (`TAKE_PROFIT`, `STOP_LOSS`) that override AI suggestions to lock in gains and limit downside.
  - **Data Access Layer (DAL):** Local atomic JSON persistence (`coins.json`, `orders.json`, `portfolio.json`) tracking volume-weighted cost basis and order journals.
  - **AI Backtesting Lab:** Point-in-time sequential simulation over historical candles.

---

## 🤖 CLI Commands for AI Crypto Bot

- **Launch Autonomous AI Crypto Trading Loop:**
  ```powershell
  .\venv\Scripts\python.exe main.py --ai-crypto
  ```
- **Run AI Historical Backtest (e.g., BTC, ETH, SOL):**
  ```powershell
  .\venv\Scripts\python.exe main.py --ai-backtest BTC
  ```
