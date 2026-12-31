"""The bundled ONNX models. They are plain files next to this module (or inside the installed app)."""

from pathlib import Path

MODELS_DIR = Path(__file__).resolve().parent / "model_files"

YAMNET = "yamnet.onnx"  # Google's audio event classifier: speech, singing, music...
SPEAKER = "wespeaker.onnx"  # WeSpeaker ResNet34 speaker embeddings (VoxCeleb), 256 numbers per clip
SPEAKER_MODEL_ID = "wespeaker-resnet34-voxceleb-v1"  # stored with every voice stamp


class ModelMissing(Exception):
    """A model file is not there; the message is meant for the user."""


def model_path(name: str) -> Path:
    path = MODELS_DIR / name
    if not path.is_file():
        raise ModelMissing(f"The model file {name} is missing. Run tools/fetch_models.py to download it.")
    return path


def load_session(name: str):
    """An onnxruntime session on the CPU for a bundled model."""
    import onnxruntime

    options = onnxruntime.SessionOptions()
    options.log_severity_level = 3
    return onnxruntime.InferenceSession(str(model_path(name)), options, providers=["CPUExecutionProvider"])
