from functools import lru_cache
from pathlib import Path

import torch
from PIL import Image
from torch import nn
from torchvision.models import MobileNet_V2_Weights, mobilenet_v2

LABELS = ("drought", "flood", "hail/lodging", "pest")
CHECKPOINT = Path(__file__).with_name("damage.pt")
PREPROCESS = MobileNet_V2_Weights.IMAGENET1K_V2.transforms()


def network() -> nn.Module:
    model = mobilenet_v2(weights=None)
    model.classifier = nn.Linear(model.last_channel, len(LABELS))
    return model


@lru_cache(maxsize=1)
def trained() -> nn.Module:
    model = network()
    weights = torch.load(CHECKPOINT, map_location="cpu", weights_only=True)
    if tuple(weights["labels"]) != LABELS:
        raise ValueError("Unexpected labels")
    model.load_state_dict(weights["state"])
    return model.eval()


@torch.inference_mode()
def predict(images: list[Image.Image]) -> list[tuple[str, float]]:
    batch = torch.stack([PREPROCESS(image) for image in images])
    probs = trained()(batch).softmax(dim=1)
    scores, indices = probs.max(dim=1)
    return [(LABELS[int(i)], float(p)) for i, p in zip(indices, scores, strict=True)]
