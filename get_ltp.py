from dhan_api import get_ltp


def main():
    security_id = "95123"
    exchange_segment = "NFO"
    instrument_type = "OPTIDX"

    ltp = get_ltp(security_id, exchange_segment, instrument_type)
    if ltp:
        print(f"LTP: {ltp}")
    else:
        print("LTP fetch failed.")


if __name__ == "__main__":
    main()
