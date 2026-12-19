import json, os, sys, secrets
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "backend"))


def isolated(path):
    os.environ.update(
        JWT_SECRET=secrets.token_hex(32),
        REFRESH_TOKEN_SECRET=secrets.token_hex(32),
        DATABASE_PATH=str(path),
        WEB_ORIGIN="http://localhost:5173",
        DEMO_MODE="1",
    )


def save(name, results, chart, title):
    import matplotlib

    matplotlib.use("Agg")
    from matplotlib import pyplot as plt

    for folder in ["results", "figures"]:
        (root / "docs" / folder).mkdir(exist_ok=True)
    print(json.dumps(results, indent=2))
    (root / "docs/results" / (name + ".json")).write_text(
        json.dumps(results, indent=2), encoding="utf8"
    )
    fig, ax = plt.subplots(figsize=(8, 4), layout="constrained")
    if chart:
        bars = ax.barh(list(chart), list(chart.values()), color="#187465")
        ax.bar_label(bars, padding=4)
        ax.margins(x=0.18)
    else:
        ax.text(0.5, 0.5, "No valid responses", ha="center")
    ax.set_title("DEMO · " + title, loc="left")
    fig.savefig(root / "docs/figures" / (name + ".png"), dpi=160)
