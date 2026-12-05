import requests

from settings import (
    dhan_access_token,
    load_config,
    require_live_trading_enabled,
)


def _headers():
    return {
        "accept": "application/json",
        "access-token": dhan_access_token(),
        "Content-Type": "application/json",
    }


def get_ltp(security_id, exchange_segment="NSE", instrument_type="INDEX"):
    response = requests.post(
        "https://api.dhan.co/market/quotes/latest",
        json={
            "security_id": security_id,
            "exchange_segment": exchange_segment,
            "instrument_type": instrument_type,
        },
        headers=_headers(),
        timeout=(5, 15),
    )
    response.raise_for_status()
    data = response.json()
    if "last_traded_price" not in data:
        raise ValueError("Dhan quote response did not contain last_traded_price")
    return float(data["last_traded_price"]) / 100


def place_market_order(security_id, exchange_segment, instrument_type, transaction_type, quantity):
    config = load_config()
    if config["dry_run"]:
        print(f"[Dry Run] Would place {transaction_type} order for {security_id}")
        return False
    require_live_trading_enabled(config)

    response = requests.post(
        "https://api.dhan.co/orders",
        json={
            "security_id": security_id,
            "exchange_segment": exchange_segment,
            "instrument_type": instrument_type,
            "transaction_type": transaction_type,
            "quantity": quantity,
            "order_type": "MARKET",
            "product_type": "INTRADAY",
            "validity": "DAY",
            "price": 0.0,
        },
        headers=_headers(),
        timeout=(5, 15),
    )
    response.raise_for_status()
    print(f"Order accepted for {security_id}")
    return True
