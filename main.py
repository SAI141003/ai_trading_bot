import datetime

import pandas as pd
import yfinance as yf
from dhan_api import place_market_order
from model_runtime import FEATURES, load_model, predict
from settings import PROJECT_ROOT, load_config, require_live_trading_enabled


def notify(title, message):
    print(f"{title}: {message}")


def main():
    config = load_config()
    require_live_trading_enabled(config)
    underlying = config["underlying"]
    model = load_model()

    print(f"Fetching {underlying} market data...")
    symbol_map = {"NIFTY": "^NSEI", "BANKNIFTY": "^NSEBANK"}
    yf_symbol = symbol_map.get(underlying)
    if yf_symbol is None:
        raise ValueError(f"Unsupported underlying: {underlying}")
    df = yf.download(yf_symbol, interval="15m", period="1d")
    if df.empty:
        raise RuntimeError("Failed to fetch market data")

    df["return"] = df["Close"].pct_change()
    df["EMA5"] = df["Close"].ewm(span=5).mean()
    df["EMA20"] = df["Close"].ewm(span=20).mean()
    df["RSI"] = 100 - (
        100
        / (
            1
            + df["Close"].diff().clip(lower=0).rolling(14).mean()
            / df["Close"].diff().clip(upper=0).abs().rolling(14).mean()
        )
    )
    df.dropna(inplace=True)

    latest = df.iloc[-1]
    live_features = pd.DataFrame(
        [[latest[feature] for feature in FEATURES]],
        columns=FEATURES,
    )
    signal = predict(model, live_features)[0]
    print(f"AI Signal: {'BUY CALL' if signal == 1 else 'BUY PUT' if signal == -1 else 'HOLD'}")
    if signal == 0:
        notify("AI Strategy: HOLD", "No trade placed.")
        return

    instruments = pd.read_csv(PROJECT_ROOT / "api-scrip-master-detailed.csv", low_memory=False)
    instruments = instruments[
        (instruments["UNDERLYING_SYMBOL"] == underlying)
        & (instruments["INSTRUMENT"] == "OPTIDX")
        & (instruments["OPTION_TYPE"].isin(["CE", "PE"]))
    ].copy()
    instruments["SM_EXPIRY_DATE"] = pd.to_datetime(
        instruments["SM_EXPIRY_DATE"], errors="coerce"
    )
    instruments = instruments[instruments["SM_EXPIRY_DATE"] >= pd.Timestamp.now()]
    latest_expiry = instruments["SM_EXPIRY_DATE"].min()
    instruments = instruments[instruments["SM_EXPIRY_DATE"] == latest_expiry]

    ltp = float(df["Close"].iloc[-1])
    print(f"{underlying} LTP (approx): {ltp}")
    call_rows = instruments[instruments["OPTION_TYPE"] == "CE"].dropna(
        subset=["STRIKE_PRICE"]
    )
    put_rows = instruments[instruments["OPTION_TYPE"] == "PE"].dropna(
        subset=["STRIKE_PRICE"]
    )
    if call_rows.empty or put_rows.empty:
        raise RuntimeError(f"No option instruments found for {underlying}")
    ce_row = call_rows.loc[(call_rows["STRIKE_PRICE"] - ltp).abs().idxmin()]
    pe_row = put_rows.loc[(put_rows["STRIKE_PRICE"] - ltp).abs().idxmin()]

    order_row = ce_row if signal == 1 else pe_row
    symbol = order_row["SYMBOL_NAME"]
    security_id = str(order_row["SECURITY_ID"])
    strike = float(order_row["STRIKE_PRICE"])
    option_type = order_row["OPTION_TYPE"]
    instrument_type = order_row["INSTRUMENT_TYPE"]
    exchange_segment = order_row["EXCH_ID"]
    quantity = int(order_row["LOT_SIZE"]) if not pd.isna(order_row["LOT_SIZE"]) else 50

    if config["dry_run"]:
        place_market_order(
            security_id, exchange_segment, instrument_type, "BUY", quantity
        )
        notify("Dry Run", f"Would buy {option_type}: {symbol}")
        return

    if not place_market_order(
        security_id, exchange_segment, instrument_type, "BUY", quantity
    ):
        raise RuntimeError("Order was not accepted; no open trade was logged")
    notify("Trade Placed", f"BUY {option_type}: {symbol}")

    trade_log = pd.DataFrame(
        [
            {
                "timestamp": datetime.datetime.now(),
                "symbol": symbol,
                "strike": strike,
                "type": option_type,
                "security_id": security_id,
                "quantity": quantity,
            }
        ]
    )
    log_path = PROJECT_ROOT / "trade_logs.csv"
    trade_log.to_csv(
        log_path,
        mode="a",
        index=False,
        header=not log_path.exists(),
    )
    print(f"Trade logged to {log_path.name}")


if __name__ == "__main__":
    main()
