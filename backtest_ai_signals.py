# 📁 backtest_ai_signals.py — Evaluate model accuracy on past NIFTY/BANKNIFTY index data

import pandas as pd
import yfinance as yf

from model_runtime import FEATURES, load_model, predict


INDEX = "^NSEBANK"  # or "^NSEI" for NIFTY
PERIOD = "30d"
INTERVAL = "15m"

def main():
    print(f"Downloading historical data for {INDEX}...")
    df = yf.download(INDEX, period=PERIOD, interval=INTERVAL)
    if df.empty:
        raise RuntimeError("Failed to fetch index data")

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

    model = load_model()
    df["signal"] = predict(model, df[FEATURES])
    print(f"\nSignal distribution over {len(df)} bars:")
    print(f"BUY CALLs: {sum(df['signal'] == 1)}")
    print(f"BUY PUTs: {sum(df['signal'] == -1)}")
    print(f"HOLDS: {sum(df['signal'] == 0)}")
    df[["Close", *FEATURES, "signal"]].to_csv("backtest_signals.csv")
    print("Signals saved to backtest_signals.csv")


if __name__ == "__main__":
    main()


