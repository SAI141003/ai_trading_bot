import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from sklearn.ensemble import RandomForestClassifier

import dhan_api
from model_runtime import export_model, load_model, predict
from settings import live_trading_is_enabled


class OrderSafetyTests(unittest.TestCase):
    @patch.dict(os.environ, {}, clear=True)
    def test_live_trading_requires_all_explicit_gates(self):
        config = {"dry_run": False, "live_trading_enabled": True}
        self.assertFalse(live_trading_is_enabled(config))

        with patch.dict(os.environ, {"DHAN_ENABLE_LIVE_TRADING": "YES"}):
            self.assertTrue(live_trading_is_enabled(config))

        self.assertFalse(
            live_trading_is_enabled({"dry_run": True, "live_trading_enabled": True})
        )
        self.assertFalse(
            live_trading_is_enabled({"dry_run": False, "live_trading_enabled": False})
        )

    @patch("dhan_api.requests.post")
    @patch(
        "dhan_api.load_config",
        return_value={"dry_run": True, "live_trading_enabled": False},
    )
    def test_dry_run_never_sends_an_order_request(self, _load_config, post):
        result = dhan_api.place_market_order("123", "NFO", "OPTIDX", "BUY", 50)

        self.assertFalse(result)
        post.assert_not_called()

    @patch("dhan_api.requests.post")
    @patch(
        "dhan_api.load_config",
        return_value={"dry_run": False, "live_trading_enabled": False},
    )
    def test_live_order_is_blocked_without_all_gates(self, _load_config, post):
        with self.assertRaisesRegex(RuntimeError, "blocked"):
            dhan_api.place_market_order("123", "NFO", "OPTIDX", "BUY", 50)

        post.assert_not_called()

    @patch.dict(os.environ, {}, clear=True)
    @patch("dhan_api.requests.post")
    def test_missing_dhan_token_fails_before_network_request(self, post):
        with self.assertRaisesRegex(RuntimeError, "DHAN_ACCESS_TOKEN"):
            dhan_api.get_ltp("123")

        post.assert_not_called()


class SafeModelTests(unittest.TestCase):
    def test_onnx_export_and_inference_preserve_labels(self):
        features = np.asarray(
            [[0.0, 1.0, 2.0, 3.0], [1.0, 2.0, 3.0, 4.0]], dtype=np.float32
        )
        labels = np.asarray([-1, 1], dtype=np.int64)
        classifier = RandomForestClassifier(
            n_estimators=5,
            bootstrap=False,
            random_state=1,
        )
        classifier.fit(features, labels)

        with tempfile.TemporaryDirectory() as temp_dir:
            model_path = Path(temp_dir) / "model.onnx"
            export_model(classifier, model_path)
            session = load_model(model_path)
            actual = predict(session, features)

        np.testing.assert_array_equal(actual, labels)


if __name__ == "__main__":
    unittest.main()
