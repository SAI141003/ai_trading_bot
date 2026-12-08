from order_executor import create_broker


if __name__ == "__main__":
    underlying = input("Underlying (NIFTY or BANKNIFTY): ").strip().upper()
    option_type = input("Option type (CE or PE): ").strip().upper()
    broker = create_broker()
    index = broker.get_index_instrument(underlying)
    ltp = broker.get_ltp(index["id"])
    option = broker.find_atm_option(underlying, option_type, ltp)
    print(
        f"{option['symbol']} | strike {option['strike_price']} | "
        f"expiry {option['expiry_date']} | lot {option['lot_size']} | "
        f"instrument id {option['id']}"
    )
