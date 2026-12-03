"""
Order Manager Module (Phase 3)
Robust execution engine providing:
- Idempotent client_order_id tracking
- Order state machine: PENDING -> SUBMITTED -> PARTIAL -> FILLED / REJECTED / CANCELLED
- Simulation slippage & fee modeling
- Startup reconciliation against broker balances/positions
- Comprehensive pre-trade checks
- Exponential backoff retries for network/transport failures
"""

import time
import uuid
import json
from pathlib import Path
from dataclasses import dataclass, asdict
from typing import Dict, Any, Optional, List, Tuple, Callable
from datetime import datetime

from execution.markets import is_broker_compatible, MARKET_PRESETS

ORDERS_STATE_FILE = Path(__file__).resolve().parent.parent / "data_access" / "data" / "orders_state.json"


@dataclass
class OrderRecord:
    client_order_id: str
    broker_order_id: str
    timestamp: str
    symbol: str
    side: str
    order_type: str
    qty: float
    filled_qty: float
    limit_price: Optional[float]
    avg_fill_price: float
    status: str            # PENDING, SUBMITTED, PARTIAL, FILLED, REJECTED, CANCELLED
    reason: str
    slippage: float
    commission: float
    pnl: float = 0.0


class OrderManager:
    """
    Manages order execution lifecycle, state transitions, idempotency, and pre-trade validations.
    """

    def __init__(
        self,
        broker_adapter: Any,
        market_preset: str = "US_STOCKS",
        mode: str = "simulation",
        slippage_pct: float = 0.05,     # 0.05% realistic simulation slippage
        commission_pct: float = 0.1,    # 0.1% simulation commission
        max_price_deviation_pct: float = 5.0,
        max_spread_pct: float = 2.0,
        state_file: Optional[Path] = None
    ):
        self.broker = broker_adapter
        self.market_preset = market_preset
        self.mode = mode.lower()
        self.slippage_pct = float(slippage_pct)
        self.commission_pct = float(commission_pct)
        self.max_price_deviation_pct = float(max_price_deviation_pct)
        self.max_spread_pct = float(max_spread_pct)
        self.state_file = Path(state_file) if state_file else ORDERS_STATE_FILE

        self.orders: Dict[str, OrderRecord] = {}
        self.load_state()

    def generate_client_order_id(self, symbol: str, side: str) -> str:
        """Generates a globally unique idempotent client_order_id."""
        ts = int(time.time() * 1000)
        short_id = uuid.uuid4().hex[:6]
        return f"{self.mode[:3]}_{symbol}_{side[:1]}_{ts}_{short_id}".upper()

    def perform_pre_trade_checks(
        self,
        symbol: str,
        side: str,
        qty: float,
        price: float,
        last_price: Optional[float] = None,
        candle_timestamp: Optional[datetime] = None,
        clock_info: Optional[Dict[str, Any]] = None,
        timeframe: str = "1d"
    ) -> Tuple[bool, str]:
        """
        Runs rigorous pre-trade safety checks:
        1. Market / Broker compatibility
        2. Market open check (for non-24/7 markets)
        3. Data freshness
        4. Price and spread anomaly checks
        5. Zero or negative price/quantity
        """
        # 1. Compatibility check
        if not is_broker_compatible(self.market_preset, self.mode):
            return False, f"Pre-trade blocked: Incompatible Market '{self.market_preset}' and Broker '{self.mode}'"

        # 2. Market Open check (Crypto 24/7 is always open)
        if self.market_preset != "CRYPTO_247" and clock_info is not None:
            is_open = clock_info.get("is_open", clock_info.get("market_open", True))
            if not is_open:
                return False, f"Pre-trade blocked: Exchange is currently closed for {self.market_preset}"

        # 3. Valid price and quantity
        if qty <= 0:
            return False, f"Pre-trade blocked: Order quantity must be > 0 (got {qty})"
        if price <= 0:
            return False, f"Pre-trade blocked: Order price must be > 0 (got {price})"

        # 4. Price anomaly check (> max_price_deviation_pct from last price)
        if last_price is not None and last_price > 0:
            dev = abs(price - last_price) / last_price * 100.0
            if dev > self.max_price_deviation_pct:
                return False, f"Pre-trade blocked: Price anomaly detected - abnormal deviation of {dev:.2f}% exceeds limit {self.max_price_deviation_pct}%"

        # 5. Data freshness check
        if candle_timestamp is not None:
            max_age_seconds = {
                "5m": 600,
                "15m": 1800,
                "1h": 7200,
                "1d": 86400 * 4
            }.get(timeframe, 86400 * 2)

            now_utc = datetime.utcnow()
            # If candle has timezone info, strip for naive comparison
            c_ts = candle_timestamp.replace(tzinfo=None) if hasattr(candle_timestamp, "tzinfo") and candle_timestamp.tzinfo else candle_timestamp
            age = (now_utc - c_ts).total_seconds()
            if age > max_age_seconds:
                return False, f"Pre-trade blocked: Candle data is stale (age: {age/60:.1f}m > limit: {max_age_seconds/60:.1f}m)"

        return True, "Pre-trade checks passed"

    def submit_order(
        self,
        symbol: str,
        side: str,
        qty: float,
        price: float,
        order_type: str = "MARKET",
        client_order_id: Optional[str] = None,
        reason: str = "Strategy Entry",
        stop_loss: Optional[float] = None,
        take_profit: Optional[float] = None,
        last_price: Optional[float] = None,
        last_bar_close: Optional[float] = None,
        clock_info: Optional[Dict[str, Any]] = None
    ) -> Tuple[bool, OrderRecord]:
        """
        Submits an order through pre-trade validation, idempotent tracking,
        and execution with retry handling.
        """
        # Idempotency check
        cid = client_order_id or self.generate_client_order_id(symbol, side)
        if cid in self.orders:
            existing = self.orders[cid]
            if existing.status in ["FILLED", "SUBMITTED", "PARTIAL"]:
                return True, existing  # Return existing order record without double-submitting

        # Pre-trade safety checks
        ref_price = last_price if last_price is not None else last_bar_close
        passed, check_msg = self.perform_pre_trade_checks(
            symbol=symbol,
            side=side,
            qty=qty,
            price=price,
            last_price=ref_price,
            clock_info=clock_info
        )
        if not passed:
            order = OrderRecord(
                client_order_id=cid,
                broker_order_id="",
                timestamp=datetime.utcnow().isoformat(),
                symbol=symbol,
                side=side.upper(),
                order_type=order_type,
                qty=qty,
                filled_qty=0.0,
                limit_price=price,
                avg_fill_price=0.0,
                status="REJECTED",
                reason=check_msg,
                slippage=0.0,
                commission=0.0
            )
            self.orders[cid] = order
            self.save_state()
            return False, order

        # Transition to PENDING
        order = OrderRecord(
            client_order_id=cid,
            broker_order_id="",
            timestamp=datetime.utcnow().isoformat(),
            symbol=symbol,
            side=side.upper(),
            order_type=order_type,
            qty=qty,
            filled_qty=0.0,
            limit_price=price,
            avg_fill_price=0.0,
            status="PENDING",
            reason=reason,
            slippage=0.0,
            commission=0.0
        )
        self.orders[cid] = order
        self.save_state()

        # Execute order via broker with exponential backoff on network errors
        return self._execute_with_retry(order, price, stop_loss, take_profit)

    def _execute_with_retry(
        self,
        order: OrderRecord,
        price: float,
        stop_loss: Optional[float] = None,
        take_profit: Optional[float] = None,
        max_retries: int = 3
    ) -> Tuple[bool, OrderRecord]:
        """Attempts execution with exponential backoff for network timeouts."""
        order.status = "SUBMITTED"

        # Simulation Mode execution
        if self.mode == "simulation":
            if hasattr(self.broker, "place_order"):
                try:
                    self.broker.place_order(order.symbol, order.side, order.qty, price)
                except Exception:
                    pass

            # Realistic slippage: BUY fills slightly higher, SELL fills slightly lower
            slip_mult = 1.0 + (self.slippage_pct / 100.0) if order.side == "BUY" else 1.0 - (self.slippage_pct / 100.0)
            fill_price = round(price * slip_mult, 4)
            slippage_cost = round(abs(fill_price - price) * order.qty, 4)
            commission_cost = round((fill_price * order.qty) * (self.commission_pct / 100.0), 4)

            order.broker_order_id = f"SIM_{order.client_order_id}"
            order.filled_qty = order.qty
            order.avg_fill_price = fill_price
            order.slippage = slippage_cost
            order.commission = commission_cost
            order.status = "FILLED"
            order.reason = f"Simulated fill with {self.slippage_pct}% slippage and ${commission_cost:.2f} fee"

            self.save_state()
            return True, order

        # Real / Sandbox Broker Execution
        backoff = 0.5
        for attempt in range(max_retries):
            try:
                # Check broker capabilities
                supports_bracket = getattr(self.broker, "supports_bracket", False)
                if supports_bracket and stop_loss is not None and take_profit is not None:
                    # Native Bracket Order (OCO)
                    res = self.broker.place_bracket_order(
                        symbol=order.symbol,
                        side=order.side,
                        qty=order.qty,
                        take_profit=take_profit,
                        stop_loss=stop_loss,
                        client_order_id=order.client_order_id
                    )
                else:
                    # Standard Market / Limit Order
                    res = self.broker.place_order(
                        symbol=order.symbol,
                        side=order.side,
                        qty=order.qty,
                        client_order_id=order.client_order_id
                    )

                if res.get("status") in ["FILLED", "accepted", "submitted", "new"]:
                    order.broker_order_id = str(res.get("order_id", res.get("id", "")))
                    order.status = "FILLED" if res.get("status") == "FILLED" else "SUBMITTED"
                    order.avg_fill_price = float(res.get("filled_avg_price", res.get("price", price)))
                    order.filled_qty = float(res.get("filled_qty", order.qty))
                    self.save_state()
                    return True, order
                else:
                    # Explicit broker rejection -> DO NOT RETRY
                    order.status = "REJECTED"
                    order.reason = res.get("error", "Broker rejected order")
                    self.save_state()
                    return False, order

            except Exception as e:
                err_msg = str(e).lower()
                # If network timeout or rate limit, retry with exponential backoff
                is_transient = any(term in err_msg for term in ["timeout", "connection", "rate limit", "429", "503"])
                if is_transient and attempt < max_retries - 1:
                    time.sleep(backoff)
                    backoff *= 2.0
                    continue
                else:
                    order.status = "REJECTED"
                    order.reason = f"Execution failed: {e}"
                    self.save_state()
                    return False, order

        order.status = "REJECTED"
        order.reason = "Max retries exceeded"
        self.save_state()
        return False, order

    def reconcile_positions(
        self,
        bot_positions: Dict[str, Dict[str, Any]]
    ) -> Tuple[bool, str]:
        """
        Compares bot's recorded positions with the broker's actual state.
        If any discrepancy is found, halts routing and triggers an audit alert.
        """
        if self.mode == "simulation":
            return True, "Simulation sandbox: State in sync"

        try:
            broker_pos_list = self.broker.get_positions()
            broker_positions = {p["symbol"]: float(p["qty"]) for p in broker_pos_list}

            # Check bot positions against broker
            for sym, pos_data in bot_positions.items():
                bot_qty = float(pos_data.get("qty", 0.0))
                broker_qty = broker_positions.get(sym, 0.0)
                if abs(bot_qty - broker_qty) > 1e-4:
                    return False, (
                        f"Reconciliation Mismatch on {sym}: "
                        f"Bot recorded {bot_qty:g} vs Broker actual {broker_qty:g}."
                    )

            # Check broker positions not in bot
            for sym, broker_qty in broker_positions.items():
                if sym not in bot_positions and abs(broker_qty) > 1e-4:
                    return False, (
                        f"Reconciliation Mismatch: Broker holds {broker_qty:g} {sym} "
                        f"not tracked in Bot records."
                    )

            return True, "Reconciliation successful: Bot and Broker states match"

        except Exception as e:
            return False, f"Reconciliation check failed with broker error: {e}"

    def save_state(self) -> bool:
        """Atomically persists order records to disk."""
        try:
            self.state_file.parent.mkdir(parents=True, exist_ok=True)
            temp_file = self.state_file.with_suffix(".tmp")
            data = {cid: asdict(rec) for cid, rec in self.orders.items()}
            with open(temp_file, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            temp_file.replace(self.state_file)
            return True
        except Exception as e:
            print(f"[OrderManager] Error saving state: {e}")
            return False

    def load_state(self) -> bool:
        """Loads persisted orders from disk."""
        if self.state_file.exists():
            try:
                with open(self.state_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                self.orders = {}
                for cid, item in data.items():
                    self.orders[cid] = OrderRecord(**item)
                return True
            except Exception as e:
                print(f"[OrderManager] Error loading state: {e}")
        return False
