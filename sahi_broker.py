import os
from datetime import date, datetime
from math import floor

from dotenv import load_dotenv


class SahiBroker:
    EXCHANGE_NFO = "NFO"
    PRODUCT_INTRADAY = "I"
    ORDER_TYPE_MARKET = "MKT"
    ORDER_TYPE_STOP_MARKET = "SL-MKT"
    TXN_BUY = "B"
    TXN_SELL = "S"
    VALIDITY_DAY = "DAY"
    CANDLE_15M = "15m"

    def __init__(self, api):
        self.api = api

    @classmethod
    def from_env(cls):
        load_dotenv()
        key_id = os.getenv("SAHI_KEY_ID")
        secret = os.getenv("SAHI_SECRET")
        if not key_id or not secret:
            raise RuntimeError("Set SAHI_KEY_ID and SAHI_SECRET in the environment or .env file.")

        totp = os.getenv("SAHI_TOTP_CODE")
        totp_secret = os.getenv("SAHI_TOTP_SECRET")
        if not totp and totp_secret:
            import pyotp

            totp = pyotp.TOTP(totp_secret).now()

        from sahiapi import SahiAPI

        credentials = {"key_id": key_id, "secret": secret}
        if totp:
            credentials["totp"] = totp
        return cls(SahiAPI.from_credentials(**credentials))

    def get_instruments(self):
        return self.api.get_instruments()

    def get_instrument(self, instrument_id):
        return self.api.get_instrument_by_id(int(instrument_id))

    def get_index_instrument(self, underlying):
        names = {
            "NIFTY": ("nifty 50",),
            "BANKNIFTY": ("nifty bank", "bank nifty", "niftybank"),
        }
        aliases = names.get(underlying.upper())
        if aliases is None:
            raise ValueError(f"Unsupported index underlying: {underlying}")

        instruments = self.get_instruments()
        matches = [
            row for row in instruments
            if any(alias in str(row.get("company_name", "")).strip().lower() for alias in aliases)
            and row.get("segment") == "NSE"
        ]
        if not matches:
            raise LookupError(f"Could not find the {underlying} index in the Sahi scrip master.")
        return matches[0]

    @staticmethod
    def _expiry_date(value):
        text = str(value or "").strip()
        for date_format in ("%d-%m-%Y", "%Y-%m-%d"):
            try:
                return datetime.strptime(text, date_format).date()
            except ValueError:
                continue
        return None

    def find_atm_option(self, underlying, option_type, underlying_price):
        underlying = underlying.upper()
        option_type = option_type.upper()
        if underlying not in ("NIFTY", "BANKNIFTY") or option_type not in ("CE", "PE"):
            raise ValueError("ATM lookup supports NIFTY/BANKNIFTY CE or PE contracts.")

        today = date.today()
        candidates = []
        for row in self.get_instruments():
            expiry = self._expiry_date(row.get("expiry_date"))
            if (
                row.get("segment") == self.EXCHANGE_NFO
                and str(row.get("underlying_symbol", "")).upper() == underlying
                and str(row.get("option_type", "")).upper() == option_type
                and expiry is not None
                and expiry >= today
            ):
                try:
                    strike = float(row["strike_price"])
                except (KeyError, TypeError, ValueError):
                    continue
                candidates.append((expiry, abs(strike - underlying_price), strike, row))

        if not candidates:
            raise LookupError(f"No unexpired {underlying} {option_type} contracts found in Sahi scrip master.")

        nearest_expiry = min(item[0] for item in candidates)
        expiry_candidates = [item for item in candidates if item[0] == nearest_expiry]
        return min(expiry_candidates, key=lambda item: (item[1], item[2]))[3]

    def get_quote(self, instrument_id):
        result = self.api.get_quotes(int(instrument_id))
        quote = result.get("data", {}).get(str(instrument_id))
        if quote is None:
            raise LookupError(f"Sahi returned no quote for instrument {instrument_id}.")
        return quote

    def get_ltp(self, instrument_id):
        result = self.api.get_ltp(int(instrument_id))
        quote = result.get("data", {}).get(str(instrument_id))
        if quote is None or quote.get("last_trade_price") is None:
            raise LookupError(f"Sahi returned no LTP for instrument {instrument_id}.")
        return int(quote["last_trade_price"]) / 100

    def get_candles(self, instrument_id, size, from_ms, to_ms):
        return self.api.get_candles(int(instrument_id), size, from_ms, to_ms)

    def get_order_margin(self, **order):
        return self.api.get_order_margin(**order)

    def place_order(self, **order):
        return self.api.place_order(**order)

    def get_order_status(self, order_id):
        return self.api.get_order_detail(str(order_id))

    def cancel_order(self, order_id):
        return self.api.cancel_order(str(order_id))

    def get_orders(self):
        return self.api.get_order_list().get("orders", [])

    def get_positions(self):
        return self.api.get_positions().get("positions", [])

    def reconcile_order(self, symbol, quantity, transaction_type, submitted_after_ms):
        matches = [
            order for order in self.get_orders()
            if order.get("symbol") == symbol
            and int(order.get("qty", 0)) == int(quantity)
            and order.get("txn_type") == transaction_type
            and int(order.get("created_at") or 0) >= submitted_after_ms - 5000
        ]
        if len(matches) > 1:
            raise RuntimeError(f"Multiple Sahi orders match the timed-out {symbol} order; manual reconciliation required.")
        return matches[0] if matches else None


def stop_loss_trigger_price(entry_price_paise, tick_size_rupees, stop_loss_percent):
    tick_size_paise = round(float(tick_size_rupees) * 100)
    if tick_size_paise <= 0:
        raise ValueError("Instrument tick size must be positive.")
    if not 0 < float(stop_loss_percent) < 100:
        raise ValueError("Stop-loss percentage must be between 0 and 100.")
    raw_trigger = int(entry_price_paise * (1 - float(stop_loss_percent) / 100))
    return max(tick_size_paise, floor(raw_trigger / tick_size_paise) * tick_size_paise)
