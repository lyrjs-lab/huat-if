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

# MAS public pages for T-Bills and Singapore Savings Bonds
MAS_TBILL_URL = "https://www.mas.gov.sg/bonds-and-bills/singapore-government-t-bills"
MAS_SSB_URL = "https://www.mas.gov.sg/bonds-and-bills/singapore-savings-bonds"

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


def calc_monthly_per_50k(yield_pct: float) -> float:
    """Returns approximate monthly payout on a $50,000 lot."""
    return round((50_000 * (yield_pct / 100.0)) / 12.0, 2)


def parse_mas_tbills(existing_tbills: dict) -> dict:
    """
    Attempts to fetch the latest 6-Month and 1-Year T-Bill cut-off yields from MAS.
    Safely falls back to existing_tbills for any tenor that cannot be parsed.
    """
    tbills = {
        "6m": dict(existing_tbills.get("6m", {})),
        "1y": dict(existing_tbills.get("1y", {})),
    }
    try:
        resp = requests.get(MAS_TBILL_URL, headers=HEADERS, timeout=20)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")
        text = " ".join(soup.get_text(" ", strip=True).split())

        # Match 6-Month T-Bill issue code & cut-off yield (e.g. BS26125F ... 2.18%)
        m6_code = re.search(r"\b(BS\d{5}[A-Z])\b", text)
        m6_yield = re.search(r"6-month[^%]{0,120}?(\d\.\d{1,2})\s*%", text, re.IGNORECASE)
        if m6_yield:
            y = float(m6_yield.group(1))
            if 0.1 <= y <= 10.0:
                code = m6_code.group(1) if m6_code else tbills["6m"].get("label", "6-Month")
                tbills["6m"] = {
                    "label": f"6-Month ({code})" if m6_code else tbills["6m"].get("label", "6-Month"),
                    "yieldPct": y,
                    "monthly": calc_monthly_per_50k(y),
                    "note": f"Updated {datetime.now(SGT).strftime('%d %b %Y')} · Bi-weekly",
                }

        # Match 1-Year T-Bill issue code & cut-off yield (e.g. BY26103X ... 1.92%)
        m1_code = re.search(r"\b(BY\d{5}[A-Z])\b", text)
        m1_yield = re.search(r"1-year[^%]{0,120}?(\d\.\d{1,2})\s*%", text, re.IGNORECASE)
        if m1_yield:
            y = float(m1_yield.group(1))
            if 0.1 <= y <= 10.0:
                code = m1_code.group(1) if m1_code else tbills["1y"].get("label", "1-Year")
                tbills["1y"] = {
                    "label": f"1-Year ({code})" if m1_code else tbills["1y"].get("label", "1-Year"),
                    "yieldPct": y,
                    "monthly": calc_monthly_per_50k(y),
                    "note": f"Updated {datetime.now(SGT).strftime('%d %b %Y')} · Quarterly",
                }
    except Exception as exc:
        print(f"Warning: failed to fetch MAS T-Bills: {exc}")

    return tbills


def parse_mas_ssb(existing_ssb: dict) -> dict:
    """
    Attempts to fetch the latest Singapore Savings Bond (SSB) 10-year average yield.
    Safely falls back to existing_ssb if parsing fails.
    """
    ssb = dict(existing_ssb)
    try:
        resp = requests.get(MAS_SSB_URL, headers=HEADERS, timeout=20)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")
        text = " ".join(soup.get_text(" ", strip=True).split())

        # Match issue code like SBJAN27 (GX27010V) and 10-year average return
        code_match = re.search(r"\b(SB[A-Z]{3}\d{2})\b(?:\s*\((GX\d{5}[A-Z])\))?", text)
        avg_match = re.search(r"10-year\s+average[^%]{0,80}?(\d\.\d{1,2})\s*%", text, re.IGNORECASE)
        yr1_match = re.search(r"(?:Year\s*1|First\s+year)[^%]{0,60}?(\d\.\d{1,2})\s*%", text, re.IGNORECASE)
        yr10_match = re.search(r"Year\s*10[^%]{0,60}?(\d\.\d{1,2})\s*%", text, re.IGNORECASE)

        if avg_match:
            avg_y = float(avg_match.group(1))
            if 0.1 <= avg_y <= 10.0:
                if code_match:
                    issue = code_match.group(1)
                    isin = f" ({code_match.group(2)})" if code_match.group(2) else ""
                    issue_code = f"{issue}{isin}"
                else:
                    issue_code = ssb.get("issueCode", "Current SSB")

                yr1 = float(yr1_match.group(1)) if yr1_match else ssb.get("yr1Pct", avg_y)
                yr10 = float(yr10_match.group(1)) if yr10_match else ssb.get("yr10Pct", avg_y)

                ssb = {
                    "issueCode": issue_code,
                    "yieldPct": avg_y,
                    "yr1Pct": yr1,
                    "yr10Pct": yr10,
                    "monthly": calc_monthly_per_50k(avg_y),
                    "note": f"{issue_code}: {avg_y:.2f}% p.a. 10-yr avg (Yr 1: {yr1:.2f}% → Yr 10: {yr10:.2f}%). Renewed monthly · $200k cap.",
                }
    except Exception as exc:
        print(f"Warning: failed to fetch MAS SSB: {exc}")

    return ssb


def main():
    existing = load_existing()
    now_sgt = datetime.now(SGT)
    payload = dict(existing)
    changed = False

    # 1. Fetch Singapore Pools TOTO next draw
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

    if jackpot:
        short_amt = format_short_millions(jackpot)
        label_prefix = draw_date if draw_date else "Next Draw"
        new_label = f"{label_prefix} (Est. {short_amt})"
        if existing.get("liveJackpot") != jackpot or existing.get("liveDrawLabel") != new_label:
            payload["liveJackpot"] = jackpot
            payload["liveDrawLabel"] = new_label
            changed = True
    else:
        print("Could not reliably parse next jackpot; keeping existing TOTO values.")

    # 2. Fetch MAS T-Bills (6-Month & 1-Year)
    new_tbills = parse_mas_tbills(existing.get("tbills", {}))
    if new_tbills and new_tbills != existing.get("tbills"):
        payload["tbills"] = new_tbills
        changed = True

    # 3. Fetch MAS Singapore Savings Bonds (SSB)
    new_ssb = parse_mas_ssb(existing.get("ssb", {}))
    if new_ssb and new_ssb != existing.get("ssb"):
        payload["ssb"] = new_ssb
        changed = True

    if not changed:
        print("No changes in TOTO jackpot or MAS rates; skipping write.")
        return

    payload["updatedAt"] = now_sgt.strftime("%d %b %Y")
    DATA_PATH.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"Updated data.json: {payload}")


if __name__ == "__main__":
    main()
