"""Synthetic image smoke test and repeatable timings; runs without the camera."""
import argparse
import json
import statistics
import time
from pathlib import Path

from PIL import Image, ImageDraw

import app as lab


def run():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", choices=lab.MODELS, default="live")
    parser.add_argument("--repeats", type=int, default=5)
    args = parser.parse_args()
    if not 1 <= args.repeats <= 30:
        parser.error("repeats must be between 1 and 30")
    image = Image.new("RGB", (960, 540), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((70, 160, 320, 410), fill="red")
    draw.ellipse((480, 160, 730, 410), fill="blue")
    draw.text((70, 50), "LOCAL VISION TEST 123", fill="black", font_size=36)
    print("Loading", lab.MODELS[args.model], flush=True)
    lab.begin("loading")
    lab.load_worker(args.model)
    if lab.state["error"]:
        raise SystemExit(lab.state["error"])
    rows = []
    body = lab.AnalyzeRequest(frame="", prompt="Describe the two shapes and their colors, then read the text.", max_tokens=96)
    for index in range(args.repeats + 1):
        lab.begin("running")
        lab.analyze_worker(body, image)
        if lab.state["error"]:
            raise SystemExit(lab.state["error"])
        result = lab.state["result"]
        row = result["metrics"]
        print("warm-up" if index == 0 else f"run {index}", json.dumps(row), flush=True)
        print(result["text"], flush=True)
        if index:
            rows.append(row)
    report = {
        "time": time.time(), "model": lab.MODEL_SPECS[args.model],
        "input": "synthetic red square, blue circle, LOCAL VISION TEST 123; 960x540",
        "warmup_excluded": True, "samples": rows,
        "median_ttft_ms": statistics.median(r["ttft_ms"] for r in rows if r["ttft_ms"] is not None),
        "median_total_ms": statistics.median(r["total_ms"] for r in rows),
        "median_generation_tps": statistics.median(r["generation_tps"] for r in rows),
    }
    output = Path(__file__).parent / "logs" / f"benchmark-{args.model}-{int(time.time())}.json"
    output.write_text(json.dumps(report, indent=2) + "\n")
    print("Saved", output)


if __name__ == "__main__":
    run()
