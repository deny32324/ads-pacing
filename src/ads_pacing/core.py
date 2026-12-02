"""Parsing of ad platform spend exports and pacing math."""
from __future__ import annotations

import calendar
import csv
import io
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta

DATE_HEADERS = ("day", "date", "reporting starts", "reporting start", "datum", "tag")
CAMPAIGN_HEADERS = ("campaign", "campaign name", "kampagne", "campaign_name")
COST_HEADERS = ("cost", "amount spent", "spend", "amount_spent", "kosten", "spent")
DATE_FORMATS = ("%Y-%m-%d", "%d.%m.%Y", "%m/%d/%Y", "%b %d, %Y", "%B %d, %Y",
                "%Y/%m/%d", "%d %b %Y", "%d %B %Y")
OVER, UNDER = 110.0, 90.0


def _norm(header: str) -> str:
    """'Amount spent (USD)' -> 'amount spent'."""
    return re.sub(r"\s*\(.*?\)\s*", " ", header.strip().lower().lstrip("﻿")).strip()


def _match(header: str, names: tuple[str, ...]) -> bool:
    return _norm(header) in names


def parse_date(text: str) -> date | None:
    text = text.strip().strip('"')
    if not text:
        return None
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    return None


def parse_number(text: str) -> float:
    """Parse '1,234.56', '1 234,56', '1.234,56', '$12', '--' and similar."""
    s = re.sub(r"[^\d,.\-]", "", text.replace(" ", "").replace(" ", ""))
    if s in ("", "-", "--", ".", ","):
        return 0.0
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        parts = s.split(",")
        if len(parts) == 2 and len(parts[1]) != 3:
            s = s.replace(",", ".")
        else:
            s = s.replace(",", "")
    elif s.count(".") > 1:
        s = s.replace(".", "")
    return float(s)


def _decode(raw: bytes) -> str:
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1")


def _rows(text: str) -> list[list[str]]:
    sample = "\n".join(text.splitlines()[:30])
    counts = {d: sample.count(d) for d in (",", ";", "\t")}
    delim = max(counts, key=counts.get)
    return list(csv.reader(io.StringIO(text), delimiter=delim))


def read_spend(source) -> list[tuple[date, str, float]]:
    """Return (day, campaign, cost) rows from a CSV export given as a path or raw bytes."""
    if not isinstance(source, bytes):
        with open(source, "rb") as fh:
            source = fh.read()
    rows = _rows(_decode(source))
    for i, row in enumerate(rows):
        di = next((j for j, h in enumerate(row) if _match(h, DATE_HEADERS)), None)
        ci = next((j for j, h in enumerate(row) if _match(h, COST_HEADERS)), None)
        if di is not None and ci is not None:
            ki = next((j for j, h in enumerate(row) if _match(h, CAMPAIGN_HEADERS)), None)
            break
    else:
        raise ValueError("could not find a header row with a Day/Date and a Cost column")
    out = []
    for row in rows[i + 1:]:
        if len(row) <= max(di, ci) or any(c.strip().lower().startswith("total") for c in row):
            continue
        day = parse_date(row[di])
        if day is None:
            continue
        name = row[ki].strip() if ki is not None and ki < len(row) else ""
        out.append((day, name or "(all)", parse_number(row[ci])))
    if not out:
        raise ValueError("no spend rows found")
    return out


def read_budgets(path: str) -> dict[str, float]:
    with open(path, "rb") as fh:
        rows = _rows(_decode(fh.read()))
    budgets = {}
    for row in rows:
        if len(row) < 2 or not re.search(r"\d", row[1]):
            continue  # header or blank line
        budgets[row[0].strip()] = parse_number(row[1])
    return budgets


@dataclass
class Pacing:
    name: str
    spent: float
    avg_daily_7d: float
    projected: float
    budget: float | None = None
    expected: float | None = None
    pace_pct: float | None = None
    recommended_daily: float | None = None
    status: str = "no budget"


def pace(name: str, costs: dict[date, float], month: tuple[int, int], today: date,
         budget: float | None) -> Pacing:
    year, mon = month
    days = calendar.monthrange(year, mon)[1]
    start = date(year, mon, 1)
    elapsed = min(max((today - start).days, 0), days)
    remaining = days - elapsed
    spent = sum(v for d, v in costs.items() if start <= d < today and d.month == mon and d.year == year)
    first = min(costs) if costs else today
    window = max(min(7, (today - first).days), 1)
    avg = sum(v for d, v in costs.items() if today - timedelta(days=window) <= d < today) / window
    p = Pacing(name, round(spent, 2), round(avg, 2), round(spent + avg * remaining, 2))
    if budget is None:
        return p
    p.budget = round(budget, 2)
    p.expected = round(budget * elapsed / days, 2)
    if p.expected > 0:
        p.pace_pct = round(spent / (budget * elapsed / days) * 100, 1)
    p.recommended_daily = round(max(budget - spent, 0) / remaining, 2) if remaining else 0.0
    if p.pace_pct is None:
        p.status = "not started"
    elif p.pace_pct > OVER:
        p.status = "OVER"
    elif p.pace_pct < UNDER:
        p.status = "UNDER"
    else:
        p.status = "on track"
    return p


@dataclass
class Report:
    month: str
    today: date
    days_in_month: int
    days_elapsed: int
    rows: list[Pacing]
    total: Pacing


def build_report(data: list[tuple[date, str, float]], budget: float | None = None,
                 budgets: dict[str, float] | None = None, month: str | None = None,
                 today: date | None = None) -> Report:
    if month:
        year, mon = (int(x) for x in month.split("-"))
    else:
        last = max(d for d, _, _ in data)
        year, mon = last.year, last.month
    days = calendar.monthrange(year, mon)[1]
    start, end = date(year, mon, 1), date(year, mon, days)
    if today is None:
        in_month = [d for d, _, _ in data if start <= d <= end]
        today = (max(in_month) if in_month else start - timedelta(days=1)) + timedelta(days=1)
        today = min(max(today, start), end + timedelta(days=1))
    per: dict[str, dict[date, float]] = {}
    totals: dict[date, float] = {}
    for d, name, cost in data:
        per.setdefault(name, {}).setdefault(d, 0.0)
        per[name][d] += cost
        totals[d] = totals.get(d, 0.0) + cost
    budgets = budgets or {}
    for name in budgets:
        per.setdefault(name, {})
    rows = [pace(n, per[n], (year, mon), today, budgets.get(n)) for n in sorted(per)]
    total_budget = budget if budget is not None else (sum(budgets.values()) if budgets else None)
    total = pace("TOTAL", totals, (year, mon), today, total_budget)
    if len(rows) == 1 and rows[0].name == "(all)":
        rows = []
    elapsed = min(max((today - start).days, 0), days)
    return Report(f"{year:04d}-{mon:02d}", today, days, elapsed, rows, total)
