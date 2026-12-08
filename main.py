import datetime
import json
import os
import time

import joblib
import pandas as pd

from order_executor import create_broker, execute_option_buy, live_trading_enabled
from sahi_broker import SahiBroker


CONFIG_FILE = "config.json"
MODEL_FILE = "option_signal_model.pkl"
TRADE_LOG_FILE = "trade_logs.csv"


def load_config():
    with open(CONFIG_FILE, encoding="utf-8") as config_file:
        return json.load(config_file)


def notify(title, message):
    print(f"{title}: {message}")


def candles_to_frame(candles):
    if not candles:
        return pd.DataFrame()
    frame = pd.DataFrame(candles, columns=["timestamp", "Open", "High", "Low", "Close", "Volume"])
    frame = frame.sort_values("timestamp")
    frame["Close"] = frame["Close"] / 100
    return frame.reset_index(drop=True)


def main():
    config = load_config()
    underlying = str(config.get("underlying", "NIFTY")).upper()
    if underlying not in ("NIFTY", "BANKNIFTY"):
        raise ValueError("config.json underlying must be NIFTY or BANKNIFTY.")

    model = joblib.load(MODEL_FILE)
    broker = create_broker()
    index = broker.get_index_instrument(underlying)
    now_ms = int(time.time() * 1000)
    candle_data = broker.get_candles(
        index["id"],
        SahiBroker.CANDLE_15M,
        now_ms - 24 * 60 * 60 * 1000,
        now_ms,
    )
    frame = candles_to_frame(candle_data.get("candles", []))
    if frame.empty:
        raise RuntimeError(f"Sahi returned no recent candles for {underlying}.")

    frame["return"] = frame["Close"].pct_change()
    frame["EMA5"] = frame["Close"].ewm(span=5).mean()
    frame["EMA20"] = frame["Close"].ewm(span=20).mean()
    gains = frame["Close"].diff().clip(lower=0).rolling(14).mean()
    losses = frame["Close"].diff().clip(upper=0).abs().rolling(14).mean()
    frame["RSI"] = 100 - (100 / (1 + gains / losses))
    frame.dropna(inplace=True)
    if frame.empty:
        raise RuntimeError(f"Not enough Sahi candles to calculate the {underlying} signal.")

    latest = frame.iloc[-1]
    features = pd.DataFrame(
        [[latest["return"], latest["EMA5"], latest["EMA20"], latest["RSI"]]],
        columns=["return", "EMA5", "EMA20", "RSI"],
    )
    signal = model.predict(features)[0]
    signal_text = "BUY CALL" if signal == 1 else "BUY PUT" if signal == -1 else "HOLD"
    print(f"AI Signal: {signal_text}")
    if signal == 0:
        notify("AI Strategy: HOLD", "No trade placed.")
        return

    underlying_price = broker.get_ltp(index["id"])
    option_type = "CE" if signal == 1 else "PE"
    option = broker.find_atm_option(underlying, option_type, underlying_price)
    quantity = int(option["lot_size"])
    result = execute_option_buy(broker, option, quantity, config)
    trade = {
        "timestamp": datetime.datetime.now().isoformat(timespec="seconds"),
        "symbol": option["symbol"],
        "strike": float(option["strike_price"]),
        "type": option_type,
        "security_id": str(option["id"]),
        "quantity": result.get("qty", quantity),
        "entry_price": result.get("avg_price"),
        "order_id": result.get("order_id"),
        "stop_order_id": result.get("stop_order_id"),
        "dry_run": result.get("dry_run", False),
    }
    pd.DataFrame([trade]).to_csv(
        TRADE_LOG_FILE,
        mode="a",
        index=False,
        header=not os.path.exists(TRADE_LOG_FILE),
    )
    if live_trading_enabled(config):
        notify("Sahi trade placed", f"BUY {option_type}: {option['symbol']}")
    else:
        notify("Dry Run", f"Would BUY {option_type}: {option['symbol']}")


if __name__ == "__main__":
    main()
