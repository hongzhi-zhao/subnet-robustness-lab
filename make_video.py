"""Build a captioned demo video from the generated charts.

Slides: title card, four charts, findings card. Each slide gets a slow
zoom and a burned-in caption bar. Output: examples/demo.mp4 (1080p30).
Run after `python run_demo.py`.
"""

from __future__ import annotations

import os
import subprocess
import textwrap

from PIL import Image, ImageDraw, ImageFont

W, H = 1920, 1080
BG = (13, 17, 23)
FG = (230, 237, 243)
ACCENT = (88, 166, 255)
CAPTION_H = 150

SLIDES = [
    ("title", None,
     "Subnet Robustness Lab — stress-test your subnet's incentive "
     "mechanism before attackers do.", 12),
    ("chart", "examples/chart_collusion_sweep.png",
     "Collusion: median clipping holds leakage near 1% at 30% cartel "
     "stake — but the defense is a cliff past 40%.", 28),
    ("chart", "examples/chart_reward_shares.png",
     "Reward leakage by scenario: spam floods and Sybil splits capture "
     "the most emission; minority collusion is contained by clipping.", 26),
    ("chart", "examples/chart_stability.png",
     "Weight copying fakes stability: split-half agreement rises while "
     "8% of emission leaks. Stability alone cannot detect free-riding.", 26),
    ("chart", "examples/chart_cost_sensitivity.png",
     "Cost sensitivity: the Sybil split breaks even at ~1.01x modeled "
     "registration burn. Burn is the binding defense.", 26),
    ("findings", None,
     "Adversarial simulation + split-half validation + shrinkage + "
     "cost stress. One command: python run_demo.py", 16),
]


def font(size: int):
    for path in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                 "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def caption_bar(img: Image.Image, text: str) -> Image.Image:
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, H - CAPTION_H, W, H], fill=(0, 0, 0))
    f = font(34)
    lines = textwrap.wrap(text, width=72)[:3]
    y = H - CAPTION_H + 18
    for line in lines:
        draw.text((60, y), line, fill=FG, font=f)
        y += 42
    return img


def title_card() -> Image.Image:
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.text((120, 300), "Subnet Robustness Lab", fill=FG, font=font(92))
    d.text((120, 430), "Incentive-mechanism stress tests for Bittensor subnets",
           fill=ACCENT, font=font(44))
    d.text((120, 520), "Weight copying · Collusion · Sybil splits · Spam floods",
           fill=FG, font=font(36))
    d.text((120, 600), "2026 Bittensor Global Hackathon — Track 2 (Tools)",
           fill=FG, font=font(32))
    return img


def findings_card() -> Image.Image:
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.text((120, 140), "What the lab tells a subnet designer", fill=FG, font=font(56))
    bullets = [
        "Where the collusion cliff is (stake share where clipping fails)",
        "Whether rankings survive split-half validation",
        "How much leakage survives shrinkage by disagreement",
        "The attack-cost multiplier where each attack stops paying",
        "Whether naive-model conclusions reverse under real consensus",
    ]
    y = 280
    for b in bullets:
        d.text((160, y), "•  " + b, fill=FG, font=font(36))
        y += 80
    d.text((120, y + 40), "python run_demo.py  →  report.md + metrics.json + charts",
           fill=ACCENT, font=font(36))
    return img


def chart_slide(path: str) -> Image.Image:
    img = Image.new("RGB", (W, H), (255, 255, 255))
    chart = Image.open(path).convert("RGB")
    chart.thumbnail((W - 160, H - CAPTION_H - 80))
    x = (W - chart.width) // 2
    y = (H - CAPTION_H - chart.height) // 2
    img.paste(chart, (x, y))
    return img


def main() -> None:
    os.makedirs("examples/video_slides", exist_ok=True)
    inputs = []
    for i, (kind, path, caption, dur) in enumerate(SLIDES):
        if kind == "title":
            img = title_card()
        elif kind == "findings":
            img = findings_card()
        else:
            img = chart_slide(path)
        img = caption_bar(img, caption)
        slide = f"examples/video_slides/slide_{i:02d}.png"
        img.save(slide)
        inputs.append((slide, dur))
    concat = "examples/video_slides/concat.txt"
    with open(concat, "w") as f:
        for slide, dur in inputs:
            f.write(f"file '{os.path.abspath(slide)}'\nduration {dur}\n")
        f.write(f"file '{os.path.abspath(inputs[-1][0])}'\n")
    out = "examples/demo.mp4"
    subprocess.run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", concat,
        "-vf", "fps=30,format=yuv420p", "-c:v", "libx264", "-crf", "20",
        "-movflags", "+faststart", out,
    ], check=True, capture_output=True)
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
