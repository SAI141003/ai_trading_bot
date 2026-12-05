import yfinance as yf
import pandas as pd
from model_runtime import FEATURES, load_model, predict


def main():
    model = load_model()
    print("Downloading historical data for backtest...")
    df = yf.download("^NSEI", interval="15m", period="30d")
    df.dropna(inplace=True)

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
    df["signal"] = predict(model, df[FEATURES])

    capital = 100000
    quantity = 50
    entry_price = 0
    position = None
    pnl = []

    for i in range(1, len(df)):
        row = df.iloc[i]
        signal = df.iloc[i - 1]["signal"]
        price = row["Close"]

        if position is None:
            if signal == 1:
                position = ("CALL", price)
            elif signal == -1:
                position = ("PUT", price)
        elif signal != 0:
            direction, entry_price = position
            profit = (
                (price - entry_price) * quantity
                if direction == "CALL"
                else (entry_price - price) * quantity
            )
            capital += profit
            pnl.append(profit)
            position = None

    print(f"\nFinal Capital: {capital:.2f}")
    print(f"Net Profit: {capital - 100000:.2f}")
    print(
        f"Total Trades: {len(pnl)} | Wins: {sum(p > 0 for p in pnl)} "
        f"| Losses: {sum(p <= 0 for p in pnl)}"
    )


if __name__ == "__main__":
    main()


