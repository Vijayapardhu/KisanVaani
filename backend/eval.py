import hashlib
import json
from pathlib import Path

import torch
from app.model import CHECKPOINT, LABELS, trained
from dataset import dataset
from torch.utils.data import DataLoader


def hashes(split: str) -> list[str]:
    return [
        hashlib.sha256(Path(p).read_bytes()).hexdigest()
        for p, _ in dataset(split).samples
    ]


@torch.inference_mode()
def evaluate() -> float:
    torch.set_num_threads(2)
    fingerprints = hashes("train") + hashes("test")
    if len(set(fingerprints)) != len(fingerprints):
        raise ValueError("Duplicate image in benchmark")
    matrix = torch.zeros(len(LABELS), len(LABELS), dtype=torch.long)
    test = dataset("test")
    for x, y in DataLoader(test, batch_size=8):
        for actual, pred in zip(y, trained()(x).argmax(1), strict=True):
            matrix[actual, pred] += 1
    accuracy = matrix.diag().sum().item() / len(test)
    result = {
        "labels": LABELS,
        "train": len(dataset("train")),
        "test": len(test),
        "accuracy": accuracy,
        "confusion_matrix": matrix.tolist(),
        "checkpoint_sha256": hashlib.sha256(CHECKPOINT.read_bytes()).hexdigest(),
    }
    Path(__file__).with_name("metrics.json").write_text(
        json.dumps(result, indent=2) + "\n"
    )
    print(f"Test accuracy {accuracy:.2%} on {len(test)} images")
    return accuracy


if __name__ == "__main__":
    raise SystemExit(int(evaluate() < 0.8))
