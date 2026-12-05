import datetime

import pandas as pd

from dhan_api import get_ltp, place_market_order
from settings import PROJECT_ROOT, load_config, require_live_trading_enabled


def notify(title, message):
    print(f"{title}: {message}")


def main():
    config = load_config()
    require_live_trading_enabled(config)
    trade_log_path = PROJECT_ROOT / "trade_logs.csv"
    exit_log_path = PROJECT_ROOT / "exit_trades.csv"

    if not trade_log_path.exists():
        print("No trades to exit.")
        return

    print("Reading trade logs...")
    trades = pd.read_csv(trade_log_path)
    if exit_log_path.exists():
        exited_trades = pd.read_csv(exit_log_path)
        trades = trades[~trades["security_id"].isin(exited_trades["security_id"])]

    if trades.empty:
        print("No open trades to exit.")
        return

    exit_data = []
    for _, row in trades.iterrows():
        symbol = row["symbol"]
        security_id = str(row["security_id"])
        option_type = row["type"]
        strike = row["strike"]
        quantity = int(row["quantity"]) if "quantity" in row and pd.notna(row["quantity"]) else 50

        ltp = get_ltp(security_id)
        if ltp is None:
            print(f"Failed to fetch LTP for {symbol}")
            continue

        print(f"Exiting {symbol} @ {ltp}...")
        if config["dry_run"]:
            place_market_order(security_id, "NFO", "OPTIDX", "SELL", quantity)
            notify("Dry Exit", f"Would exit {symbol} at {ltp}")
            continue

        if not place_market_order(security_id, "NFO", "OPTIDX", "SELL", quantity):
            raise RuntimeError(f"Exit order was not accepted for {symbol}")
        notify("Position Exited", f"{symbol} @ {ltp}")
        exit_data.append(
            {
                "timestamp": datetime.datetime.now(),
                "symbol": symbol,
                "security_id": security_id,
                "exit_price": ltp,
                "option_type": option_type,
                "strike": strike,
            }
        )

    if exit_data:
        pd.DataFrame(exit_data).to_csv(
            exit_log_path,
            mode="a",
            index=False,
            header=not exit_log_path.exists(),
        )
        print(f"Exits logged to {exit_log_path.name}")
    else:
        print("No trades exited.")


if __name__ == "__main__":
    main()

