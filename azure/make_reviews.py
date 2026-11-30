"""Generate a small synthetic product-review CSV that joins to AdventureWorksLT.

AdventureWorksLT ProductIDs are 680, 706 and 707..999 (295 products).
Usage: python3 make_reviews.py <output.csv>
"""
import csv
import random
import sys
from datetime import date, timedelta

random.seed(42)
PRODUCT_IDS = [680, 706] + list(range(707, 1000))

POSITIVE = [
    "Excellent quality, exactly what I needed for weekend rides.",
    "Fast delivery and the fit is perfect. Would buy again.",
    "Great value for the price, feels very durable.",
    "Love it! Comfortable and looks fantastic.",
    "Solid build, my whole team ordered one after trying mine.",
]
NEUTRAL = [
    "It's okay. Does the job but nothing special.",
    "Average product, packaging could be better.",
    "Works as described, took a while to arrive.",
]
NEGATIVE = [
    "Broke after two weeks, very disappointed.",
    "Sizing is completely off and the return process was painful.",
    "Arrived damaged and support never answered my emails.",
    "Too expensive for this quality, would not recommend.",
]
CHANNELS = ["web", "mobile_app", "marketplace", "store_kiosk"]


def main(out_path: str) -> None:
    start = date(2026, 1, 1)
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["review_id", "product_id", "rating", "review_text", "review_date", "channel"])
        for i in range(1, 601):
            pid = random.choice(PRODUCT_IDS)
            bucket = random.choices(["pos", "neu", "neg"], weights=[55, 20, 25])[0]
            if bucket == "pos":
                rating, text = random.choice([4, 5]), random.choice(POSITIVE)
            elif bucket == "neu":
                rating, text = 3, random.choice(NEUTRAL)
            else:
                rating, text = random.choice([1, 2]), random.choice(NEGATIVE)
            d = start + timedelta(days=random.randint(0, 300))
            w.writerow([i, pid, rating, text, d.isoformat(), random.choice(CHANNELS)])
    print(f"    wrote 600 reviews -> {out_path}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "product_reviews.csv")
