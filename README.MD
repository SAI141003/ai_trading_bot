# AI Trading Bot

Python options-trading research and automation for NIFTY and BANKNIFTY. The bot is
fail-closed: it defaults to dry-run, requires separate explicit live-trading
settings before submitting orders, and never loads Python pickle models.

## Windows setup

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item config.example.json config.json
```

Keep `config.json`, `.env`, access tokens, and other credentials out of version
control. Dhan authentication uses the `DHAN_ACCESS_TOKEN` environment variable;
the token must not be stored in JSON or source files. A token that was previously
committed should be revoked/rotated through Dhan because deleting it from the
current checkout does not remove it from repository history.

The committed example configuration is dry-run by default:

```json
{
  "dry_run": true,
  "live_trading_enabled": false,
  "underlying": "BANKNIFTY"
}
```

Live orders require all three explicit gates: set `dry_run` to `false`,
`live_trading_enabled` to `true`, and `DHAN_ENABLE_LIVE_TRADING=YES` in the
environment. Without all three, order submission is blocked. Missing Dhan
credentials also fail closed. Dry-run orders are not added to the open-trades
ledger, and simulated exits are not recorded as completed exits.

After activating the virtual environment and preparing a valid ONNX model, run
`python main.py` for one run or `.\start_bot.ps1` to launch the daily scheduler.
The schedule times are configured in `auto_scheduler.py`. The scheduler invokes
the current Python interpreter, and status messages are written to its logs.

## Model safety and training

The old committed `.pkl` model has been removed. Joblib/pickle deserialization
can execute arbitrary Python code, so there is no pickle fallback. Training
scripts now export `option_signal_model.onnx`; inference and backtests consume
only that ONNX file. The bot and backtests stop with a clear error if it is
missing. Until a new ONNX model is trained/exported and reviewed, AI predictions
and model-driven trading are unavailable.

`train_model.py` trains from the local `training_data.csv` and exports the ONNX
model. `ai_model_train.py` separately downloads historical data through
`yfinance`. The ONNX model is generated locally and may be retained or shared
without using Python pickle serialization.

## Dependencies

Install the declared runtime, training, scheduler, and dashboard dependencies
with `python -m pip install -r requirements.txt`.
