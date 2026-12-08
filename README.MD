# AI Trading Bot

An experimental NIFTY/BANKNIFTY options strategy. The existing model-driven
signal and ATM call/put selection now use the official Sahi `sahiapi` Python
SDK for scrip-master lookup, quotes, candles, order margin, order status and
positions.

## Setup

Use Python 3.9 or newer, then install the project dependencies:

```shell
python -m pip install -r requirements.txt
```

Copy `.env.example` to `.env` and set `SAHI_KEY_ID` and `SAHI_SECRET`. For
TOTP-enabled keys, set `SAHI_TOTP_SECRET` for scheduled runs, or provide a
current `SAHI_TOTP_CODE` for a manual run. Keep `.env` private and out of
version control. Sahi API keys must be approved for the trading day; order
writes also require the machine's static IP to be registered and a key with
the relevant read/write scopes.

The official SDK obtains the daily instrument master and caches it in-process.
It uses Sahi instrument IDs for quotes and candles, and the scrip-master symbol
and segment fields for orders. Prices from Sahi are in paise; the adapter
converts them where the strategy and trade logs use rupees.

## Safety defaults

`config.json` keeps `"dry_run": true` and `"live_trading_enabled": false`.
The bot cannot place orders unless **both** dry-run is explicitly disabled and
live trading is explicitly enabled. Do not change these settings until the
Sahi integration, order behavior, permissions, and stop-loss behavior have
been tested in a controlled environment.

Before any live entry, the executor checks Sahi positions and today's orders,
uses a local SQLite reservation to prevent concurrent duplicate entries,
checks order margin, and reconciles ambiguous placement responses against
the Sahi order book. After a fill it places a protective `SL-MKT` sell order
at the configured premium-loss percentage (`stop_loss_percent`, default 25).
If order status or stop-loss placement cannot be confirmed, the executor
surfaces the error and marks the reservation for manual reconciliation.

`exit_trades.py` is also disabled in dry-run mode. When enabled, it reconciles
long NFO positions, cancels the bot's protective stop before placing a closing
market order, and skips positions with another active sell order.

## Entry points

- `main.py` calculates the existing model features from Sahi 15-minute index
  candles and selects the nearest strike in the nearest unexpired option series.
- `exit_trades.py` closes open long NFO positions after live trading has been
  explicitly enabled.
- `option_strike_picker.py`, `symbol_lookup.py`, and `get_ltp.py` are Sahi
  scrip-master and market-data utilities.
- `auto_scheduler.py` schedules the entry and exit scripts.

Broker credentials and access tokens do not belong in `config.json`. If a
credential was previously committed, revoke or rotate it in the Sahi account:
removing it from the current file does not erase it from Git history.
