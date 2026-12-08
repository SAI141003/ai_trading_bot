from order_executor import create_broker
from sahi_broker import SahiBroker


def filter_options(instruments, underlying, strike, option_type):
    underlying = underlying.strip().upper()
    option_type = option_type.strip().upper()
    if underlying not in ("NIFTY", "BANKNIFTY") or option_type not in ("CE", "PE"):
        raise ValueError("Lookup supports NIFTY/BANKNIFTY CE or PE contracts.")
    return [
        row for row in instruments
        if row.get("segment") == SahiBroker.EXCHANGE_NFO
        and str(row.get("underlying_symbol", "")).upper() == underlying
        and str(row.get("option_type", "")).upper() == option_type
        and float(row.get("strike_price", -1)) == float(strike)
    ]


if __name__ == "__main__":
    underlying = input("Underlying (NIFTY or BANKNIFTY): ").strip().upper()
    strike = float(input("Strike price: ").strip())
    option_type = input("Option type (CE or PE): ").strip().upper()
    matches = filter_options(create_broker().get_instruments(), underlying, strike, option_type)
    if not matches:
        print("No matching option contracts found.")
    else:
        for item in matches:
            print(
                f"{item['symbol']} | expiry {item['expiry_date']} | "
                f"lot {item['lot_size']} | instrument id {item['id']}"
            )
