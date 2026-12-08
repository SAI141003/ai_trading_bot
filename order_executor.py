import json
import os
import sqlite3
import time
from datetime import datetime

from sahi_broker import SahiBroker, stop_loss_trigger_price


TERMINAL_ORDER_STATES = {"Completed", "PartialFilled", "Cancelled", "Rejected"}
OPEN_ORDER_STATES = {"Open", "OpenPartial"}


def load_config(path="config.json"):
    with open(path, encoding="utf-8") as config_file:
        return json.load(config_file)


def live_trading_enabled(config):
    return config.get("dry_run", True) is False and config.get("live_trading_enabled") is True


def assert_no_duplicate_entry(broker, option):
    symbol = option["symbol"]
    positions = broker.get_positions()
    if any(
        position.get("exchange_segment") == option["segment"]
        and position.get("symbol") == symbol
        and int(position.get("net_qty", 0)) > 0
        for position in positions
    ):
        raise RuntimeError(f"An open long position already exists for {symbol}.")

    for order in broker.get_orders():
        if (
            order.get("exchange_segment") == option["segment"]
            and order.get("symbol") == symbol
            and order.get("txn_type") == SahiBroker.TXN_BUY
            and (order.get("status") in OPEN_ORDER_STATES or int(order.get("filled_qty", 0)) > 0)
        ):
            raise RuntimeError(f"A pending or filled buy order already exists for {symbol}.")


def reserve_entry(state_path, symbol, trade_date=None):
    trade_date = trade_date or datetime.now().date().isoformat()
    os.makedirs(os.path.dirname(os.path.abspath(state_path)), exist_ok=True)
    connection = sqlite3.connect(state_path, timeout=10, isolation_level=None)
    try:
        connection.execute(
            "CREATE TABLE IF NOT EXISTS entry_reservations ("
            "trade_date TEXT NOT NULL, symbol TEXT NOT NULL, status TEXT NOT NULL, "
            "PRIMARY KEY (trade_date, symbol))"
        )
        connection.execute("BEGIN IMMEDIATE")
        existing = connection.execute(
            "SELECT status FROM entry_reservations WHERE trade_date = ? AND symbol = ?",
            (trade_date, symbol),
        ).fetchone()
        if existing:
            connection.execute("ROLLBACK")
            raise RuntimeError(f"An entry for {symbol} is already reserved today ({existing[0]}).")
        connection.execute(
            "INSERT INTO entry_reservations (trade_date, symbol, status) VALUES (?, ?, 'pending')",
            (trade_date, symbol),
        )
        connection.execute("COMMIT")
    finally:
        connection.close()


def update_reservation(state_path, symbol, status, trade_date=None):
    trade_date = trade_date or datetime.now().date().isoformat()
    connection = sqlite3.connect(state_path, timeout=10)
    try:
        connection.execute(
            "UPDATE entry_reservations SET status = ? WHERE trade_date = ? AND symbol = ?",
            (status, trade_date, symbol),
        )
        connection.commit()
    finally:
        connection.close()


def _order_id(result):
    order_ids = result.get("order_ids", [])
    if len(order_ids) != 1:
        raise RuntimeError(f"Expected one Sahi order id; received {len(order_ids)}.")
    return str(order_ids[0])


def _place_order_with_reconciliation(broker, order, submitted_at_ms):
    try:
        return _order_id(broker.place_order(**order))
    except Exception:
        try:
            matching_order = broker.reconcile_order(
                order["symbol"], order["qty"], order["txn_type"], submitted_at_ms
            )
        except Exception as reconciliation_error:
            raise RuntimeError(
                f"Could not reconcile the Sahi {order['txn_type']} order for "
                f"{order['symbol']}; inspect today's Sahi order book before retrying."
            ) from reconciliation_error
        if matching_order is None:
            raise
        return str(matching_order["order_id"])


def _wait_for_order(broker, order_id, attempts=5, interval=1, cancel_open=False):
    order = None
    for attempt in range(attempts):
        order = broker.get_order_status(order_id)
        if order.get("status") in TERMINAL_ORDER_STATES:
            return order
        if attempt + 1 < attempts:
            time.sleep(interval)
    if cancel_open and order and order.get("status") in OPEN_ORDER_STATES:
        try:
            broker.cancel_order(order_id)
        except Exception as cancel_error:
            try:
                order = broker.get_order_status(order_id)
            except Exception as status_error:
                raise RuntimeError(
                    f"Could not confirm cancellation of entry order {order_id}; "
                    "manual reconciliation required."
                ) from status_error
            if order.get("status") in OPEN_ORDER_STATES:
                raise RuntimeError(
                    f"Entry order {order_id} remains open after cancellation failed; "
                    "manual reconciliation required."
                ) from cancel_error
            return order
        order = broker.get_order_status(order_id)
        if order.get("status") in OPEN_ORDER_STATES:
            raise RuntimeError(f"Sahi order {order_id} remains open after cancellation; manual reconciliation required.")
    return order


def execute_option_buy(broker, option, quantity, config):
    if not live_trading_enabled(config):
        print(f"[Dry Run] Would BUY {quantity} {option['symbol']} via Sahi.")
        return {"dry_run": True, "symbol": option["symbol"], "qty": quantity}

    if int(quantity) <= 0 or int(quantity) % int(option.get("lot_size") or 1) != 0:
        raise ValueError("Option quantity must be a positive multiple of the contract lot size.")

    assert_no_duplicate_entry(broker, option)
    state_path = config.get("order_state_db", "trade_state.sqlite3")
    reserve_entry(state_path, option["symbol"])
    order = {
        "exchange_segment": option["segment"],
        "symbol": option["symbol"],
        "txn_type": SahiBroker.TXN_BUY,
        "qty": int(quantity),
        "order_type": SahiBroker.ORDER_TYPE_MARKET,
        "product": SahiBroker.PRODUCT_INTRADAY,
        "validity": SahiBroker.VALIDITY_DAY,
        "price": 0,
    }

    try:
        margin = broker.get_order_margin(**order)
        if int(margin["required_margin"]) > int(margin["available_margin"]):
            raise RuntimeError(
                f"Insufficient Sahi margin for {option['symbol']}: "
                f"requires {margin['required_margin']} paise, "
                f"available {margin['available_margin']} paise."
            )

        submitted_at_ms = int(time.time() * 1000)
        order_id = _place_order_with_reconciliation(broker, order, submitted_at_ms)

        entry = _wait_for_order(broker, order_id, cancel_open=True)
        filled_quantity = int((entry or {}).get("filled_qty", 0))
        if filled_quantity <= 0:
            raise RuntimeError(
                f"Sahi entry order {order_id} did not fill; status: "
                f"{(entry or {}).get('status', 'unknown')}."
            )

        instrument = option if option.get("tick_size") else broker.get_instrument(option["id"])
        if not instrument or not instrument.get("tick_size"):
            raise RuntimeError(f"Missing tick size for {option['symbol']}; cannot place protective stop-loss.")
        average_entry = int(entry.get("avg_price") or 0)
        if average_entry <= 0:
            raise RuntimeError(f"Sahi returned no valid average fill price for order {order_id}.")
        trigger_price = stop_loss_trigger_price(
            average_entry,
            instrument["tick_size"],
            config.get("stop_loss_percent", 25),
        )
        stop_order = {
            "exchange_segment": option["segment"],
            "symbol": option["symbol"],
            "txn_type": SahiBroker.TXN_SELL,
            "qty": filled_quantity,
            "order_type": SahiBroker.ORDER_TYPE_STOP_MARKET,
            "product": SahiBroker.PRODUCT_INTRADAY,
            "validity": SahiBroker.VALIDITY_DAY,
            "price": 0,
            "trigger_price": trigger_price,
        }
        stop_submitted_at_ms = int(time.time() * 1000)
        stop_id = _place_order_with_reconciliation(broker, stop_order, stop_submitted_at_ms)
        stop_status = _wait_for_order(broker, stop_id, attempts=2, interval=1)
        if not stop_status or stop_status.get("status") not in OPEN_ORDER_STATES:
            raise RuntimeError(
                f"Protective stop-loss {stop_id} for {option['symbol']} is not open: "
                f"{(stop_status or {}).get('status', 'unknown')}."
            )

        update_reservation(state_path, option["symbol"], "protected")
        return {
            "order_id": order_id,
            "stop_order_id": stop_id,
            "symbol": option["symbol"],
            "qty": filled_quantity,
            "avg_price": average_entry,
            "stop_trigger_price": trigger_price,
        }
    except Exception:
        update_reservation(state_path, option["symbol"], "needs_reconciliation")
        raise


def create_broker():
    return SahiBroker.from_env()


if __name__ == "__main__":
    print("Use main.py to generate a strategy signal and execute a guarded Sahi order.")
