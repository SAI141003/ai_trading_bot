from pathlib import Path

import numpy as np
import onnxruntime as ort
from skl2onnx import convert_sklearn
from skl2onnx.common.data_types import FloatTensorType


FEATURES = ["return", "EMA5", "EMA20", "RSI"]
MODEL_PATH = Path(__file__).resolve().with_name("option_signal_model.onnx")


def load_model(model_path=MODEL_PATH):
    model_path = Path(model_path)
    if not model_path.is_file():
        raise FileNotFoundError(
            f"Safe ONNX model not found: {model_path}. Train and export a model before running."
        )
    return ort.InferenceSession(str(model_path), providers=["CPUExecutionProvider"])


def predict(model, features):
    values = np.asarray(features, dtype=np.float32)
    if values.ndim != 2 or values.shape[1] != len(FEATURES):
        raise ValueError(f"Expected a 2D feature array with {len(FEATURES)} columns")

    input_name = model.get_inputs()[0].name
    labels = model.run(None, {input_name: values})[0]
    return np.asarray(labels).reshape(-1)


def export_model(model, output_path=MODEL_PATH):
    initial_types = [("float_input", FloatTensorType([None, len(FEATURES)]))]
    onnx_model = convert_sklearn(
        model,
        initial_types=initial_types,
        options={id(model): {"zipmap": False}},
    )
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(onnx_model.SerializeToString())
