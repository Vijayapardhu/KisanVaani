import argparse
import hashlib
from pathlib import Path

import torch
from app.model import CHECKPOINT, LABELS
from dataset import dataset
from torch import nn
from torch.utils.data import DataLoader
from torchvision.models import MobileNet_V2_Weights, mobilenet_v2


def train(base: Path | None) -> None:
    torch.manual_seed(84)
    torch.set_num_threads(2)
    if base is None:
        model = mobilenet_v2(weights=MobileNet_V2_Weights.IMAGENET1K_V2)
    else:
        if not hashlib.sha256(base.read_bytes()).hexdigest().startswith("7ebf99e0"):
            raise ValueError("Expected official MobileNetV2 V2 weights")
        model = mobilenet_v2(weights=None)
        model.load_state_dict(torch.load(base, map_location="cpu", weights_only=True))
    model.eval()
    model.classifier = nn.Identity()
    data = dataset("train")
    features, targets = [], []
    with torch.no_grad():
        for x, y in DataLoader(data, batch_size=8):
            features.extend([model(x), model(x.flip(-1))])
            targets.extend([y, y])
    inputs, labels = torch.cat(features), torch.cat(targets)
    head = nn.Linear(model.last_channel, len(LABELS))
    optimizer = torch.optim.AdamW(head.parameters(), lr=0.003)
    loss = nn.CrossEntropyLoss(weight=1 / labels.bincount().float())
    for _ in range(60):
        optimizer.zero_grad()
        error = loss(head(inputs), labels)
        error.backward()
        optimizer.step()
    model.classifier = head
    torch.save({"labels": LABELS, "state": model.state_dict()}, CHECKPOINT)
    print(f"Trained on {len(data)} images. Saved {CHECKPOINT}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", type=Path)
    train(parser.parse_args().base)
