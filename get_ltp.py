from order_executor import create_broker


if __name__ == "__main__":
    instrument_id = int(input("Sahi instrument id: ").strip())
    print(f"LTP: ₹{create_broker().get_ltp(instrument_id):.2f}")
