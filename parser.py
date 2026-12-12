#!/usr/bin/env python3
"""Read public Avito.ma listings and count recent ads in the observed sample."""

import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import sys
import time
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent
BASE = "https://www.avito.ma/fr/maroc"
MOROCCO = ZoneInfo("Africa/Casablanca")
AD_ID = re.compile(r"_(\d+)\.htm$", re.I)
AGE = re.compile(r"il y a\s+(\d+)\s+(seconde|minute|heure|jour|semaine)s?", re.I)


def clean(text):
    return " ".join(text.split())


def local_url(href):
    parsed = urlsplit(urljoin(BASE, href))
    if parsed.scheme != "https" or parsed.netloc not in {"www.avito.ma", "avito.ma"}:
        return None
    return parsed


def age_range(label, captured):
    if not label:
        return None
    match = AGE.fullmatch(label)
    if match:
        number, unit = match.groups()
        seconds = {"seconde": 1, "minute": 60, "heure": 3600, "jour": 86400,
                   "semaine": 604800}[unit.lower()]
        return (captured - timedelta(seconds=(int(number) + 1) * seconds),
                captured - timedelta(seconds=int(number) * seconds))
    local = captured.astimezone(MOROCCO)
    day = local.replace(hour=0, minute=0, second=0, microsecond=0)
    if label.casefold() == "hier":
        return day - timedelta(days=1), day
    if label.casefold() in {"aujourd'hui", "aujourd’hui"}:
        return day, captured
    return None


def parse_page(markup, captured, seller_scope):
    soup = BeautifulSoup(markup, "html.parser")
    if soup.title and re.search(r"just a moment|attention required", soup.title.get_text(), re.I):
        raise ValueError("Avito вернул страницу проверки доступа")
    meta = soup.select_one('meta[name="avito-capture"]')
    if meta:
        snapshot = json.loads(meta["content"])
        origin = local_url(snapshot["url"])
        if not origin:
            raise ValueError("Источник снимка должен быть Avito.ma")
        saved_scope = "private" if parse_qs(origin.query).get("seller_type") == ["0"] else "all"
        if seller_scope == "private" and saved_scope != "private":
            raise ValueError("Для --seller private нужен снимок с фильтром Particuliers")
        seller_scope = saved_scope
        captured = datetime.fromisoformat(snapshot["at"].replace("Z", "+00:00"))
        if captured.tzinfo is None:
            raise ValueError("Время снимка должно содержать часовой пояс")
    result = []
    for card in soup.select("a[href]"):
        target = local_url(card["href"])
        match = AD_ID.search(target.path) if target else None
        title = card.select_one("h3, h2")
        if not match or not title:
            continue
        icons = {clean(tag.get_text()) for tag in card.select("svg title")}
        icons.update(tag.get("alt", "") for tag in card.select("img[alt]"))
        icons.update(tag.get("aria-label", "") for tag in card.select("[aria-label]"))
        if "CrownFill Icon" in icons:
            continue
        seller_type = ("professional" if {"ShopBadge Icon", "VerifiedShopBadge Icon"} & icons
                       else "private" if seller_scope == "private" else "unknown")
        spans = [clean(span.get_text()) for span in card.select("span") if not span.find()]
        label = next((s for s in spans if AGE.fullmatch(s) or s.casefold() in
                      {"hier", "aujourd'hui", "aujourd’hui"}), None)
        bounds = age_range(label, captured)
        location = card.select_one('span[class*="sc-j5d10c-23"]:not([class*="sc-j5d10c-24"])')
        seller = card.select_one('span[class*="sc-j5d10c-30"]')
        price = next((int(spans[i - 1].replace(" ", "")) for i, s in enumerate(spans)
                      if s == "DH" and i and re.fullmatch(r"[0-9 ]+", spans[i - 1])), None)
        result.append({
            "id": match[1], "url": urlunsplit(target._replace(query="", fragment="")),
            "title": clean(title.get_text()), "seller_name": clean(seller.get_text()) if seller else None,
            "seller_type": seller_type, "location": clean(location.get_text()) if location else None,
            "category": target.path.split("/")[-2], "price_mad": price, "age_label": label,
            "observed_at": captured.isoformat(),
            "displayed_time_from": bounds[0].isoformat() if bounds else None,
            "displayed_time_to": bounds[1].isoformat() if bounds else None,
        })
    if not result:
        raise ValueError("В HTML не найдено обычных карточек Avito. Проверьте источник.")
    return result


def page_url(number, seller):
    params = {} if number == 1 else {"o": number}
    if seller == "private":
        params["seller_type"] = 0
    return f"{BASE}?{urlencode(params)}" if params else BASE


def live_pages(limit, seller):
    try:
        from playwright.sync_api import Error as BrowserError, sync_playwright
    except ImportError as exc:
        raise ValueError("Для живого сбора установите зависимости из requirements.txt") from exc

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="chrome", headless=False)
            try:
                page = browser.new_page()
                for number in range(1, limit + 1):
                    response = page.goto(page_url(number, seller), wait_until="domcontentloaded",
                                         timeout=25000)
                    if response is None or not response.ok:
                        status = response.status if response else "нет ответа"
                        raise ValueError(f"Страница {number}: Avito вернул HTTP {status}")
                    if re.search(r"just a moment|attention required|browser check", page.title(), re.I):
                        raise ValueError(f"Страница {number}: Avito показал проверку доступа")
                    page.locator('a[href$=".htm"]:has(h3), a[href$=".htm"]:has(h2)').first.wait_for(
                        state="visible", timeout=7000
                    )
                    yield page.content(), datetime.now(timezone.utc)
                    if number < limit:
                        time.sleep(1)
            finally:
                browser.close()
    except BrowserError as exc:
        raise ValueError(f"Chrome не смог прочитать выдачу: {str(exc).splitlines()[0]}") from exc


def saved_pages(paths):
    for path in paths:
        yield (path.read_text(encoding="utf-8"),
               datetime.fromtimestamp(path.stat().st_mtime, timezone.utc))


def classify(row, cutoff):
    if row["displayed_time_from"] is None:
        return "unknown"
    oldest = datetime.fromisoformat(row["displayed_time_from"])
    newest = datetime.fromisoformat(row["displayed_time_to"])
    if oldest >= cutoff:
        return "within"
    return "outside" if newest <= cutoff else "boundary"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pages", type=int, default=3)
    parser.add_argument("--seller", choices=("all", "private"), default="all")
    parser.add_argument("--hours", type=int, default=24)
    parser.add_argument("--html", nargs="+", type=Path, help="Сохранённые страницы выдачи")
    parser.add_argument("--output", type=Path, default=ROOT / "data")
    args = parser.parse_args()
    if args.pages < 1 or args.hours < 1:
        parser.error("--pages и --hours должны быть больше нуля")
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=args.hours)
    rows = {}
    pages_read = 0
    error = None
    planned = len(args.html) if args.html else args.pages
    source = saved_pages(args.html) if args.html else live_pages(args.pages, args.seller)
    try:
        for markup, captured in source:
            for row in parse_page(markup, captured, args.seller):
                rows.setdefault(row["id"], row)
            pages_read += 1
    except (OSError, ValueError, KeyError) as exc:
        error = str(exc)
        print(error, file=sys.stderr)
    finally:
        source.close()
    output = args.output
    output.mkdir(parents=True, exist_ok=True)
    stats = {
        "observed_at_utc": now.isoformat(),
        "window_start_utc": cutoff.isoformat(),
        "seller_scope": args.seller, "pages_read": pages_read, "pages_requested": planned,
        "error": error, "sitewide_total": None, "scope": "observed_sample",
        "unique_ads": len(rows) if pages_read else None,
        "seller_types": None, "age_counts": None,
    }
    if pages_read:
        counts = Counter(classify(row, cutoff) for row in rows.values())
        stats["age_counts"] = {key: counts[key] for key in ("within", "outside", "boundary", "unknown")}
        stats["seller_types"] = dict(Counter(row["seller_type"] for row in rows.values()))
        with (output / "ads.jsonl").open("w", encoding="utf-8") as file:
            for row in rows.values():
                file.write(json.dumps(row, ensure_ascii=False) + "\n")
    (output / "stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2) + "\n",
                                       encoding="utf-8")
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    return 2 if error else 0


if __name__ == "__main__":
    raise SystemExit(main())
