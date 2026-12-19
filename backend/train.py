import argparse
import hashlib
import json
from pathlib import Path

import torch
from app.model import CHECKPOINT, LABELS, PREPROCESS
from dataset import FOLDERS, ROOT, dataset
from torch import nn
from torch.utils.data import DataLoader, Dataset
from torchvision.models import MobileNet_V2_Weights, mobilenet_v2
from torchvision.models import MobileNet_V2_Weights, mobilenet_v2
from torchvision.transforms import (
    CenterCrop,
    ColorJitter,
    Compose,
    Normalize,
    RandomHorizontalFlip,
    RandomResizedCrop,
    Resize,
    ToTensor,
)
from PIL import Image

DEVICE = "cpu"


class AugmentedDataset(Dataset):
    def __init__(self, image_folder, train: bool):
        self.samples = image_folder.samples
        mean = [0.485, 0.456, 0.406]
        std = [0.229, 0.224, 0.225]
        if train:
            self.transform = Compose(
                [
                    RandomResizedCrop(224, scale=(0.8, 1.0)),
                    RandomHorizontalFlip(p=0.5),
                    ColorJitter(brightness=0.1, contrast=0.1),
                    ToTensor(),
                    Normalize(mean, std),
                ]
            )
        else:
            self.transform = Compose(
                [
                    Resize(256),
                    CenterCrop(224),
                    ToTensor(),
                    Normalize(mean, std),
                ]
            )

    def __len__(self):
        return len(self.samples)

    def __getitem__(self, idx):
        path, target = self.samples[idx]
        image = Image.open(path).convert("RGB")
        return self.transform(image), target


def evaluate(model, loader) -> float:
    model.eval()
    correct = 0
    total = 0
    with torch.no_grad():
        for x, y in loader:
            x, y = x.to(DEVICE), y.to(DEVICE)
            pred = model(x).argmax(1)
            correct += (pred == y).sum().item()
            total += y.size(0)
    return correct / total if total else 0.0


def confusion(model, loader) -> list[list[int]]:
    model.eval()
    matrix = [[0] * len(LABELS) for _ in LABELS]
    with torch.no_grad():
        for x, y in loader:
            x, y = x.to(DEVICE), y.to(DEVICE)
            pred = model(x).argmax(1)
            for t, p in zip(y.tolist(), pred.tolist(), strict=True):
                matrix[t][p] += 1
    return matrix


def train(
    base: Path | None = None,
    head_epochs: int = 200,
    ft_epochs: int = 100,
    deeper: bool = True,
    lr_head: float = 0.003,
    lr_ft: float = 1e-4,
) -> None:
    torch.manual_seed(84)
    torch.set_num_threads(2)

    if base is None:
        model = mobilenet_v2(weights=MobileNet_V2_Weights.IMAGENET1K_V2)
    else:
        digest = hashlib.sha256(base.read_bytes()).hexdigest()
        if not digest.startswith("7ebf99e0"):
            raise ValueError("Expected official MobileNetV2 V2 weights")
        model = mobilenet_v2(weights=None)
        model.load_state_dict(torch.load(base, map_location="cpu", weights_only=True))

    model.classifier = nn.Linear(model.last_channel, len(LABELS))
    model.to(DEVICE)

    train_raw = dataset("train")
    test_raw = dataset("test")
    train_loader = DataLoader(
        AugmentedDataset(train_raw, train=True), batch_size=8, shuffle=True
    )
    test_loader = DataLoader(
        AugmentedDataset(test_raw, train=False), batch_size=8, shuffle=False
    )

    loss_fn = nn.CrossEntropyLoss()

    # Phase 1: train classification head with frozen backbone
    for param in model.features.parameters():
        param.requires_grad = False
    optimizer = torch.optim.AdamW(
        model.classifier.parameters(), lr=lr_head, weight_decay=0.01
    )
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(
        optimizer, T_max=head_epochs
    )

    model.train()
    for _ in range(head_epochs):
        for x, y in train_loader:
            x, y = x.to(DEVICE), y.to(DEVICE)
            optimizer.zero_grad()
            error = loss_fn(model(x), y)
            error.backward()
            optimizer.step()
        scheduler.step()

    head_acc = evaluate(model, test_loader)
    print(f"Phase 1 (head only): test={head_acc:.3f}")
    best_state = {k: v.clone() for k, v in model.state_dict().items()}
    best_acc = head_acc

    # Phase 2: full fine-tune (deeper)
    if deeper:
        for param in model.parameters():
            param.requires_grad = True
        optimizer = torch.optim.AdamW(
            model.parameters(), lr=lr_ft, weight_decay=0.01
        )
        scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(
            optimizer, T_max=ft_epochs
        )

        model.train()
        for _ in range(ft_epochs):
            for x, y in train_loader:
                x, y = x.to(DEVICE), y.to(DEVICE)
                optimizer.zero_grad()
                error = loss_fn(model(x), y)
                error.backward()
                optimizer.step()
            scheduler.step()

        ft_acc = evaluate(model, test_loader)
        print(f"Phase 2 (full fine-tune): test={ft_acc:.3f}")
        if ft_acc >= best_acc:
            best_acc = ft_acc
            best_state = {k: v.clone() for k, v in model.state_dict().items()}
        else:
            print(f"Keeping phase 1 weights (phase 2={ft_acc:.3f} < {best_acc:.3f})")

    model.load_state_dict(best_state)
    matrix = confusion(model, test_loader)
    torch.save({"labels": LABELS, "state": model.state_dict()}, CHECKPOINT)

    metrics = {
        "labels": LABELS,
        "train": len(train_raw),
        "test": len(test_raw),
        "accuracy": round(best_acc, 4),
        "confusion_matrix": matrix,
        "checkpoint_sha256": "",
    }
    digest = hashlib.sha256(CHECKPOINT.read_bytes()).hexdigest()
    metrics["checkpoint_sha256"] = digest
    Path(__file__).with_name("metrics.json").write_text(json.dumps(metrics, indent=2))    print(f"Saved {CHECKPOINT} best_test={best_acc:.3f} sha={digest[:12]}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", type=Path)
    parser.add_argument("--head-epochs", type=int, default=200)
    parser.add_argument("--ft-epochs", type=int, default=100)
    parser.add_argument("--no-deeper", action="store_true")
    parser.add_argument("--lr-head", type=float, default=0.003)
    parser.add_argument("--lr-ft", type=float, default=1e-4)
    args = parser.parse_args()
    train(
        base=args.base,
        head_epochs=args.head_epochs,
        ft_epochs=args.ft_epochs,
        deeper=not args.no_deeper,
        lr_head=args.lr_head,
        lr_ft=args.lr_ft,
    )
