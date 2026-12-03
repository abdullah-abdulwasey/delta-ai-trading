import os
import sys
import time
from pathlib import Path
from datetime import datetime
from typing import Dict, Any, List, Optional

# Ensure workspace root is in sys.path
BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from data_access.DAL.orders_dal import OrdersDAL
from data_access.DAL.portfolio_dal import PortfolioDAL
from data_access.DAL.coins_dal import CoinsDAL
from data_access.models.coin import Coin
from services.coingecko_service import CoinGecko
from services.ai_crypto_service import AICryptoService
from services.trading_service import TradingService
from risk.risk_manager import RiskManager
from utils.load_env import (
    prompt_template, tp, sl, qty, price_change,
    min_volume_24h, min_reserves_usd, min_buys_24h
)
from utils.paths import get_data_dir

DATA_DIR = get_data_dir()
COINS_FILE = str(DATA_DIR / "coins.json")
ORDERS_FILE = str(DATA_DIR / "orders.json")
PORTFOLIO_FILE = str(DATA_DIR / "portfolio.json")

class AICryptoBot:
    def __init__(
        self,
        coins_file: str = COINS_FILE,
        orders_file: str = ORDERS_FILE,
        portfolio_file: str = PORTFOLIO_FILE,
        take_profit_pct: float = tp,
        stop_loss_pct: float = sl,
        order_amount: float = qty,
        on_log_callback = None
    ):
        self.coins_dal = CoinsDAL(coins_file)
        self.orders_dal = OrdersDAL(orders_file)
        self.portfolio_dal = PortfolioDAL(portfolio_file)

        self.cg = CoinGecko()
        self.ai = AICryptoService()
        self.risk_manager = RiskManager(
            take_profit_pct=take_profit_pct,
            stop_loss_pct=stop_loss_pct
        )
        self.order_amount = order_amount
        self.on_log = on_log_callback

    def log(self, message: str):
        print(f"[{datetime.now().strftime('%H:%M:%S')}] {message}")
        if self.on_log:
            try:
                self.on_log(message)
            except Exception:
                pass

    def initialize_coin_data(self, default_symbols: Optional[List[str]] = None):
        """Populates local database with initial tracked crypto coins and OHLC data."""
        self.log(f"Initializing local coin database...")
        existing_coins = self.coins_dal.get_all_coins()
        if existing_coins:
            self.log(f"Loaded {len(existing_coins)} existing tracked coins.")
            return

        symbols_to_track = default_symbols or ["BTC", "ETH", "SOL", "DOGE", "AVAX"]
        for sym in symbols_to_track:
            coin_id = CoinGecko.resolve_coin_id(sym)
            new_coin = self.coins_dal.add_coin(symbol=sym, coin_id=coin_id)
            if new_coin:
                # Seed historical candles
                ohlc = self.cg.get_historic_ohlc_by_coin_id(coin_id, days=30)
                if ohlc:
                    self.coins_dal.add_prices_to_coin(sym, ohlc)
                self.log(f"Added {sym} ({coin_id}) with {len(ohlc)} candles to ledger.")

    def check_pools(self, coin: Coin) -> List[Dict[str, Any]]:
        """
        Scam & Honeypot Protection:
        Verifies on-chain pool reserves, volume, and buys.
        """
        safety = self.cg.check_pools_safety(
            symbol=coin.symbol,
            min_reserves=min_reserves_usd,
            min_volume=min_volume_24h,
            min_buys=min_buys_24h
        )
        return safety.get("safe_pools", [])

    def audit_coin_safety(
        self,
        symbol: str,
        min_reserves: float = min_reserves_usd,
        min_volume: float = min_volume_24h,
        min_buys: float = min_buys_24h
    ) -> Dict[str, Any]:
        """Full on-chain pool safety audit returning verdict, safe pools, inspected pools, and fail reasons."""
        return self.cg.check_pools_safety(
            symbol=symbol,
            min_reserves=min_reserves,
            min_volume=min_volume,
            min_buys=min_buys
        )

    def analyze_coin(self, coin: Coin, current_price: Optional[float] = None) -> Dict[str, Any]:
        """
        Performs AI technical evaluation on a coin incorporating on-chain liquidity checks.
        """
        if current_price is None:
            current_price = self.cg.get_price_by_coin_id(coin.coin_id) or 0.0

        safe_pools = self.check_pools(coin)
        context = {
            "symbol": coin.symbol,
            "coin_id": coin.coin_id,
            "price_change": coin.price_change,
            "current_price": current_price,
            "prices": coin.prices[-30:] if coin.prices else [],
            "pools": safe_pools if safe_pools else "Warning: No safe pools meeting liquidity threshold found."
        }

        raw_analysis = self.ai.get_chat_completion(context, prompt_template)
        parsed = self.ai.parse_recommendation(raw_analysis)
        parsed["safe_pools"] = safe_pools
        parsed["current_price"] = current_price
        return parsed

    def handle_buy(self, coin: Coin, current_price: float) -> Optional[Dict[str, Any]]:
        """
        Evaluates AI recommendation and on-chain honeypot checks before opening a position.
        """
        analysis = self.analyze_coin(coin, current_price)
        rec = analysis.get("recommendation", "NEUTRAL")
        safe_pools = analysis.get("safe_pools", [])

        if "BUY" not in rec:
            self.log(f"HOLD {coin.symbol}: AI says {rec} ({analysis.get('direction')} - {analysis.get('summary')})")
            return None

        # Hard safety override: don't buy if no verified pool exists unless it's a top large-cap
        top_caps = ["BTC", "ETH", "SOL", "BNB"]
        if not safe_pools and coin.symbol.upper() not in top_caps:
            self.log(f"BLOCKED BUY {coin.symbol}: Failed on-chain liquidity/honeypot safety check!")
            return None

        self.log(f"AI BUY SIGNAL for {coin.symbol} @ ${current_price:,.2f} (Strength: {analysis.get('strength')})")
        
        # Calculate quantity based on order_amount
        quantity = self.order_amount / current_price if current_price > 0 else 0.0
        order = TradingService.buy(coin.symbol, current_price, quantity)

        # Update Portfolio DAL & Cost Basis
        existing = self.portfolio_dal.get_portfolio_item_by_symbol(order.symbol)
        if existing is None:
            self.portfolio_dal.insert_portfolio_item(order.symbol, order.buy_price, order.quantity)
            self.log(f"Opened new position: {order.quantity:.4f} {order.symbol} @ ${order.buy_price:.2f}")
        else:
            cost_basis = TradingService.calculate_cost_basis(
                existing.cost_basis,
                existing.total_quantity,
                order.quantity,
                order.buy_price
            )
            self.portfolio_dal.update_portfolio_item_by_symbol(order.symbol, cost_basis, order.quantity)
            self.log(f"Scaled into {order.symbol}. New Cost Basis: ${cost_basis:.2f}")

        # Record in Orders DAL
        self.orders_dal.insert_order(order.timestamp, order.buy_price, order.quantity, order.symbol, order.direction)
        return analysis

    def handle_sell(self, coin: Coin, current_price: float) -> List[Dict[str, Any]]:
        """
        Enforces Stop-Loss (SL) and Take-Profit (TP) rules on active orders and positions.
        """
        portfolio_item = self.portfolio_dal.get_portfolio_item_by_symbol(coin.symbol)
        if not portfolio_item or portfolio_item.total_quantity <= 0:
            return []

        executed_sells = []
        cost_basis = portfolio_item.cost_basis
        exit_trigger, pnl_pct = self.risk_manager.check_exit_conditions(current_price, cost_basis)

        if exit_trigger in ["STOP_LOSS", "TAKE_PROFIT"]:
            action_desc = "Take Profit Triggered 🎯" if exit_trigger == "TAKE_PROFIT" else "Stop Loss Triggered 🛑"
            self.log(f"{action_desc}: Selling {portfolio_item.total_quantity:.4f} {coin.symbol} at ${current_price:,.2f} (PnL: {pnl_pct:+.2f}%)")

            sell_order = TradingService.sell(coin.symbol, current_price, portfolio_item.total_quantity)
            self.orders_dal.insert_order(
                sell_order.timestamp,
                sell_order.buy_price,
                sell_order.quantity,
                sell_order.symbol,
                sell_order.direction
            )
            self.portfolio_dal.remove_portfolio_item(coin.symbol)
            self.coins_dal.update_coin_pnl(coin.symbol, pnl_pct)

            executed_sells.append({
                "symbol": coin.symbol,
                "reason": exit_trigger,
                "price": current_price,
                "pnl_pct": pnl_pct
            })

        return executed_sells

    def run_cycle(self):
        """Runs a complete monitoring cycle across all tracked coins."""
        coins = self.coins_dal.get_all_coins()
        if not coins:
            self.initialize_coin_data()
            coins = self.coins_dal.get_all_coins()

        self.log(f"--- Running AI Crypto Bot Cycle ({len(coins)} Coins Tracked) ---")
        for coin in coins:
            current_price = self.cg.get_price_by_coin_id(coin.coin_id)
            if current_price is None:
                continue

            self.coins_dal.update_coin_price_change(coin.symbol, coin.price_change)
            
            # Check risk triggers on existing positions
            self.handle_sell(coin, current_price)
            
            # Evaluate new AI buy recommendations
            self.handle_buy(coin, current_price)

            # Record periodic PnL tracking entry
            self.portfolio_dal.add_pnl_entry_by_symbol(coin.symbol, datetime.now(), current_price)

def run_cli_ai_bot():
    print("=== Starting Autonomous AI Crypto Trading Bot (CoinGecko + LLM Engine) ===")
    bot = AICryptoBot()
    bot.initialize_coin_data()
    
    while True:
        try:
            bot.run_cycle()
            print("Cycle finished. Next run in 60 seconds (Press Ctrl+C to stop)...")
            time.sleep(60)
        except KeyboardInterrupt:
            print("\nAI Crypto Bot stopped by user.")
            break
        except Exception as e:
            print(f"Error during AI bot execution: {e}")
            time.sleep(30)

if __name__ == "__main__":
    run_cli_ai_bot()
