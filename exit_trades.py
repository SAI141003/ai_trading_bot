import datetime
import os

import pandas as pd

from order_executor import create_broker, live_trading_enabled
from sahi_broker import SahiBroker


EXIT_LOG_FILE = "exit_trades.csv"
OPEN_ORDER_STATES = {"Open", "OpenPartial"}


def exit_positions(broker):
    if not os.path.exists("trade_logs.csv"):
        print("No bot trade log is available; refusing to exit untracked positions.")
        return []
    trade_log = pd.read_csv("trade_logs.csv")
    if "dry_run" not in trade_log or "order_id" not in trade_log:
        print("Trade log has no confirmed Sahi live entries; refusing to exit untracked positions.")
        return []
    live_entries = trade_log[
        (trade_log["dry_run"].astype(str).str.lower() == "false")
        & trade_log["order_id"].notna()
    ]
    tracked_symbols = set(live_entries["symbol"].dropna().astype(str))
    if not tracked_symbols:
        print("No confirmed Sahi live entries to exit.")
        return []

    positions = broker.get_positions()
    orders = broker.get_orders()
    exits = []

    for position in positions:
        symbol = position.get("symbol")
        original_quantity = int(position.get("net_qty", 0))
        if (
            position.get("exchange_segment") != SahiBroker.EXCHANGE_NFO
            or symbol not in tracked_symbols
            or original_quantity <= 0
        ):
            continue

        sell_orders = [
            order for order in orders
            if order.get("exchange_segment") == SahiBroker.EXCHANGE_NFO
            and order.get("symbol") == symbol
            and order.get("txn_type") == SahiBroker.TXN_SELL
            and order.get("status") in OPEN_ORDER_STATES
        ]
        stop_filled_quantity = 0
        if any(order.get("order_type") != SahiBroker.ORDER_TYPE_STOP_MARKET for order in sell_orders):
            print(f"Skipping {symbol}: an active sell order already exists.")
            continue

        for stop_order in sell_orders:
            broker.cancel_order(stop_order["order_id"])
            status = broker.get_order_status(stop_order["order_id"])
            if status.get("status") in OPEN_ORDER_STATES:
                raise RuntimeError(f"Could not cancel protective stop-loss for {symbol}; refusing duplicate exit.")
            stop_filled_quantity += int(status.get("filled_qty", 0))

        refreshed_positions = broker.get_positions()
        refreshed = next(
            (
                item for item in refreshed_positions
                if item.get("exchange_segment") == SahiBroker.EXCHANGE_NFO
                and item.get("symbol") == symbol
            ),
            None,
        )
        refreshed_quantity = int((refreshed or {}).get("net_qty", 0))
        quantity = min(refreshed_quantity, max(original_quantity - stop_filled_quantity, 0))
        if quantity <= 0:
            continue

        current_orders = broker.get_orders()
        if any(
            order.get("exchange_segment") == SahiBroker.EXCHANGE_NFO
            and order.get("symbol") == symbol
            and order.get("txn_type") == SahiBroker.TXN_SELL
            and order.get("status") in OPEN_ORDER_STATES
            for order in current_orders
        ):
            print(f"Skipping {symbol}: an active sell order appeared during reconciliation.")
            continue

        order_payload = {
            "exchange_segment": SahiBroker.EXCHANGE_NFO,
            "symbol": symbol,
            "txn_type": SahiBroker.TXN_SELL,
            "qty": quantity,
            "order_type": SahiBroker.ORDER_TYPE_MARKET,
            "product": SahiBroker.PRODUCT_INTRADAY,
            "validity": SahiBroker.VALIDITY_DAY,
            "price": 0,
        }
        submitted_at_ms = int(datetime.datetime.now().timestamp() * 1000)
        try:
            response = broker.place_order(**order_payload)
            order_ids = response.get("order_ids", [])
            if len(order_ids) != 1:
                raise RuntimeError(f"Expected one Sahi exit order id for {symbol}; received {len(order_ids)}.")
            order_id = str(order_ids[0])
        except Exception:
            matching_order = broker.reconcile_order(
                symbol, quantity, SahiBroker.TXN_SELL, submitted_at_ms
            )
            if matching_order is None:
                raise
            order_id = str(matching_order["order_id"])

        status = broker.get_order_status(order_id)
        if status.get("status") == "Rejected":
            raise RuntimeError(f"Sahi rejected the exit for {symbol}: {status.get('rejection_reason')}")
        quote = broker.get_quote(position["instrument_id"])
        exits.append({
            "timestamp": datetime.datetime.now().isoformat(timespec="seconds"),
            "symbol": symbol,
            "security_id": str(position["instrument_id"]),
            "quantity": quantity,
            "exit_price": int(quote["last_trade_price"]) / 100,
            "order_id": order_id,
            "status": status.get("status"),
        })

    if exits:
        pd.DataFrame(exits).to_csv(
            EXIT_LOG_FILE,
            mode="a",
            index=False,
            header=not os.path.exists(EXIT_LOG_FILE),
        )
        print(f"Recorded {len(exits)} Sahi exit order(s) in {EXIT_LOG_FILE}.")
    else:
        print("No open long NFO positions to exit.")
    return exits


def main():
    from order_executor import load_config

    config = load_config()
    if not live_trading_enabled(config):
        print("Dry run: live position reads and exit orders are disabled.")
        return
    exit_positions(create_broker())


if __name__ == "__main__":
    main()
