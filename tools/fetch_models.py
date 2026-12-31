"""Download the ONNX models that Auto-edit needs into src/splitservice/model_files/.

Run it from the repository root before running the app from source or building an installer:

    python tools/fetch_models.py

The files are large and are not kept in git. Each download is checked against a SHA-256 checksum, and
files that are already there and correct are left alone.

    yamnet.onnx     Google's YAMNet audio event classifier (Apache 2.0), converted to ONNX by zeropointnine.
    wespeaker.onnx  WeSpeaker ResNet34 speaker embeddings trained on VoxCeleb (Apache 2.0), from sherpa-onnx.
"""

import hashlib
import sys
import urllib.request
from pathlib import Path

MODELS_DIR = Path(__file__).resolve().parents[1] / "src" / "splitservice" / "model_files"

# name: (url, sha256)
MODELS = {
    "yamnet.onnx": (
        "https://huggingface.co/zeropointnine/yamnet-onnx/resolve/ac2ca3bd45d12ec1f19f1144205ea529b4e9dedf/yamnet.onnx",
        "1510041dce24a2e9e84ec546807ac408ae496da6d1ed41bc3ccba649623f8e19",
    ),
    "wespeaker.onnx": (
        "https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/"
        "wespeaker_en_voxceleb_resnet34.onnx",
        "6928c40c3b5c695352998c261cb6f2250c4e52a991e324c0f63c2e10fe7c31f8",
    ),
}


def checksum(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as file:
        while block := file.read(1 << 20):
            digest.update(block)
    return digest.hexdigest()


def fetch(name: str, folder: Path = MODELS_DIR) -> Path:
    """Make sure the model is in the folder with the right contents, downloading it when it is not."""
    url, expected = MODELS[name]
    target = folder / name
    if target.is_file() and checksum(target) == expected:
        return target
    folder.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(name + ".part")
    print(f"Downloading {name}...")
    urllib.request.urlretrieve(url, partial)
    if checksum(partial) != expected:
        partial.unlink()
        raise SystemExit(f"{name} does not have the expected checksum. Did {url} change?")
    partial.replace(target)
    return target


def main() -> int:
    for name in MODELS:
        fetch(name)
    print(f"The models are in {MODELS_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
