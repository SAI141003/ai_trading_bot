import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from order_executor import (
    assert_no_duplicate_entry,
    execute_option_buy,
    live_trading_enabled,
    reserve_entry,
)
from sahi_broker import SahiBroker, stop_loss_trigger_price


class FakeBroker:
    def __init__(self, positions=None, orders=None):
        self.positions = positions or []
        self.orders = orders or []

    def get_positions(self):
        return self.positions

    def get_orders(self):
        return self.orders


class FilledEntryBroker(FakeBroker):
    def __init__(self):
        super().__init__()
        self.placed_orders = []

    def get_order_margin(self, **order):
        return {"required_margin": 100000, "available_margin": 200000}

    def place_order(self, **order):
        self.placed_orders.append(order)
        return {"order_ids": [str(len(self.placed_orders))]}

    def get_order_status(self, order_id):
        if order_id == "1":
            return {"status": "Completed", "filled_qty": 65, "avg_price": 10000}
        return {"status": "Open"}

    def get_instrument(self, instrument_id):
        return {"tick_size": "0.05"}

    def reconcile_order(self, symbol, quantity, transaction_type, submitted_after_ms):
        return None


class SahiBrokerTests(unittest.TestCase):
    def test_atm_lookup_uses_nearest_expiry_then_nearest_strike(self):
        near_expiry = (date.today() + timedelta(days=7)).strftime("%d-%m-%Y")
        later_expiry = (date.today() + timedelta(days=14)).strftime("%Y-%m-%d")
        instruments = [
            {
                "id": 1,
                "segment": "NFO",
                "instrument_type": "OPTIDX",
                "underlying_symbol": "NIFTY",
                "option_type": "CE",
                "expiry_date": near_expiry,
                "strike_price": "22500",
            },
            {
                "id": 2,
                "segment": "NFO",
                "instrument_type": "OPTIDX",
                "underlying_symbol": "NIFTY",
                "option_type": "CE",
                "expiry_date": near_expiry,
                "strike_price": "22600",
            },
            {
                "id": 3,
                "segment": "NFO",
                "instrument_type": "OPTIDX",
                "underlying_symbol": "NIFTY",
                "option_type": "CE",
                "expiry_date": later_expiry,
                "strike_price": "22550",
            },
        ]
        broker = SahiBroker(api=None)
        broker.get_instruments = lambda: instruments

        selected = broker.find_atm_option("NIFTY", "CE", 22580)

        self.assertEqual(selected["id"], 2)

    def test_stop_loss_rounds_down_to_a_valid_tick(self):
        self.assertEqual(stop_loss_trigger_price(10000, "0.05", 25), 7500)
        self.assertEqual(stop_loss_trigger_price(10000, "0.05", 33), 6695)

    def test_stop_loss_rejects_invalid_percentage(self):
        with self.assertRaises(ValueError):
            stop_loss_trigger_price(10000, "0.05", 100)

    def test_duplicate_guard_rejects_open_long_position(self):
        broker = FakeBroker(positions=[{
            "exchange_segment": "NFO",
            "symbol": "NIFTY26DEC26000CE",
            "net_qty": 65,
        }])
        option = {"segment": "NFO", "symbol": "NIFTY26DEC26000CE"}

        with self.assertRaisesRegex(RuntimeError, "open long position"):
            assert_no_duplicate_entry(broker, option)

    def test_duplicate_guard_rejects_pending_buy(self):
        broker = FakeBroker(orders=[{
            "exchange_segment": "NFO",
            "symbol": "NIFTY26DEC26000CE",
            "txn_type": "B",
            "status": "Open",
            "filled_qty": 0,
        }])
        option = {"segment": "NFO", "symbol": "NIFTY26DEC26000CE"}

        with self.assertRaisesRegex(RuntimeError, "pending or filled"):
            assert_no_duplicate_entry(broker, option)

    def test_live_trading_requires_both_explicit_flags(self):
        self.assertFalse(live_trading_enabled({"dry_run": False, "live_trading_enabled": False}))
        self.assertFalse(live_trading_enabled({"dry_run": True, "live_trading_enabled": True}))
        self.assertTrue(live_trading_enabled({"dry_run": False, "live_trading_enabled": True}))

    def test_dry_run_does_not_make_broker_calls(self):
        class NoCallBroker:
            def __getattr__(self, name):
                raise AssertionError(f"Unexpected broker call: {name}")

        result = execute_option_buy(
            NoCallBroker(),
            {"symbol": "NIFTY26DEC26000CE"},
            65,
            {"dry_run": True, "live_trading_enabled": True},
        )

        self.assertTrue(result["dry_run"])

    def test_live_entry_checks_margin_and_places_protective_stop(self):
        broker = FilledEntryBroker()
        option = {
            "id": 123,
            "segment": "NFO",
            "symbol": "NIFTY26DEC26000CE",
            "lot_size": 65,
        }
        with tempfile.TemporaryDirectory() as directory, patch("order_executor.time.sleep"):
            result = execute_option_buy(
                broker,
                option,
                65,
                {
                    "dry_run": False,
                    "live_trading_enabled": True,
                    "order_state_db": str(Path(directory) / "state.sqlite3"),
                    "stop_loss_percent": 25,
                },
            )

        self.assertEqual(len(broker.placed_orders), 2)
        self.assertEqual(broker.placed_orders[1]["order_type"], "SL-MKT")
        self.assertEqual(broker.placed_orders[1]["trigger_price"], 7500)
        self.assertEqual(result["stop_order_id"], "2")

    def test_live_entry_refuses_insufficient_margin_before_placing(self):
        class InsufficientMarginBroker(FilledEntryBroker):
            def get_order_margin(self, **order):
                return {"required_margin": 200000, "available_margin": 100000}

        broker = InsufficientMarginBroker()
        option = {"id": 123, "segment": "NFO", "symbol": "NIFTY26DEC26000CE", "lot_size": 65}
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(RuntimeError, "Insufficient Sahi margin"):
                execute_option_buy(
                    broker,
                    option,
                    65,
                    {
                        "dry_run": False,
                        "live_trading_enabled": True,
                        "order_state_db": str(Path(directory) / "state.sqlite3"),
                    },
                )
        self.assertEqual(broker.placed_orders, [])

    def test_local_reservation_rejects_second_entry_for_same_day(self):
        with tempfile.TemporaryDirectory() as directory:
            state_path = str(Path(directory) / "state.sqlite3")
            reserve_entry(state_path, "NIFTY26DEC26000CE", "2026-12-09")
            with self.assertRaisesRegex(RuntimeError, "already reserved today"):
                reserve_entry(state_path, "NIFTY26DEC26000CE", "2026-12-09")


if __name__ == "__main__":
    unittest.main()
