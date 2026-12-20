"""
Fetches the upcoming Singapore Pools TOTO draw date and estimated jackpot,
then writes ./data.json in the exact format huat-if.app expects.

If the page structure changes or the request fails, the script exits cleanly
without overwriting the existing data.json so the live site stays intact.
"""

import json
import re
from datetime import datetime, timezone, timedelta
from pathlib import Path

import requests
from bs4 import BeautifulSoup

# Singapore Pools public TOTO results / next draw page
TOTO_URLS = [
    "https://www.singaporepools.com.sg/en/product/Pages/toto_results.aspx",
    "https://www.singaporepools.com.sg/en/product/sr/Pages/toto_results.aspx",
]

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-SG,en;q=0.9",
}

DATA_PATH = Path("data.json")
SGT = timezone(timedelta(hours=8))


def format_short_millions(amount: int) -> str:
    """Formats e.g. 2500000 -> '$2.5M' and 10000000 -> '$10M'."""
    millions = amount / 1_000_000
    if millions.is_integer():
        return f"${int(millions)}M"
    return f"${millions:.1f}M"


def parse_jackpot_and_date(html: str):
    """
    Extracts the next draw date and estimated Group 1 jackpot from HTML text.
    Returns (jackpot_int, draw_date_short) or (None, None) if not found.
    """
    soup = BeautifulSoup(html, "html.parser")
    text = " ".join(soup.get_text(" ", strip=True).split())

    # Look for "Next Draw ... $<amount>" patterns
    jackpot = None
    jackpot_patterns = [
        r"Next Draw[^$]{0,160}\$\s?([\d,]+)",
        r"Group\s*1[^$]{0,80}est\.?\s*\$\s?([\d,]+)",
        r"estimated\s+jackpot[^$]{0,60}\$\s?([\d,]+)",
    ]
    for pattern in jackpot_patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            candidate = int(match.group(1).replace(",", ""))
            # Sanity check: TOTO Group 1 is at least $1,000,000
            if candidate >= 1_000_000:
                jackpot = candidate
                break

    # Look for a weekday + date near "Next Draw" (e.g. "Mon, 21 Dec 2026")
    draw_date = None
    date_match = re.search(
        r"Next Draw.{0,80}?\b((?:Mon|Tue|Wed|Thu|Fri|Sat|Sun),?\s+\d{1,2}\s+"
        r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec))",
        text,
        re.IGNORECASE,
    )
    if date_match:
        draw_date = date_match.group(1).replace(",", "")

    return jackpot, draw_date


def load_existing() -> dict:
    if DATA_PATH.exists():
        try:
            return json.loads(DATA_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def main():
    existing = load_existing()
    jackpot = None
    draw_date = None

    for url in TOTO_URLS:
        try:
            resp = requests.get(url, headers=HEADERS, timeout=20)
            resp.raise_for_status()
            jackpot, draw_date = parse_jackpot_and_date(resp.text)
            if jackpot:
                break
        except Exception as exc:
            print(f"Warning: failed to fetch {url}: {exc}")

    if not jackpot:
        print("Could not reliably parse next jackpot; keeping existing data.json.")
        return

    short_amt = format_short_millions(jackpot)
    label_prefix = draw_date if draw_date else "Next Draw"
    now_sgt = datetime.now(SGT)

    payload = {
        "liveJackpot": jackpot,
        "liveDrawLabel": f"{label_prefix} (Est. {short_amt})",
        "updatedAt": now_sgt.strftime("%d %b %Y"),
    }

    if existing.get("liveJackpot") == payload["liveJackpot"] and existing.get("liveDrawLabel") == payload["liveDrawLabel"]:
        print("No change in jackpot or draw label; skipping write.")
        return

    DATA_PATH.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"Updated data.json: {payload}")


if __name__ == "__main__":
    main()
