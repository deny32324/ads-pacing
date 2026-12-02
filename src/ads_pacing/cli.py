"""Command line interface for ads-pacing."""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from datetime import date, timedelta

from . import __version__
from .core import Report, build_report, parse_number, read_budgets, read_spend


def _fmt(v: float | None, pct: bool = False) -> str:
    if v is None:
        return "-"
    return f"{v:.1f}%" if pct else f"{v:,.2f}"


def render(report: Report) -> str:
    head = ("Campaign", "Budget", "Spent", "Expected", "Pace", "Avg/day 7d",
            "Projected", "Rec. daily", "Status")
    lines = [[r.name, _fmt(r.budget), _fmt(r.spent), _fmt(r.expected), _fmt(r.pace_pct, True),
              _fmt(r.avg_daily_7d), _fmt(r.projected), _fmt(r.recommended_daily), r.status]
             for r in [*report.rows, report.total]]
    widths = [max(len(str(x)) for x in col) for col in zip(head, *lines)]

    def row(cells):
        return "  ".join(str(c).ljust(w) if i == 0 else str(c).rjust(w)
                         for i, (c, w) in enumerate(zip(cells, widths)))

    out = [f"Month {report.month}: day {report.days_elapsed} of {report.days_in_month} complete "
           f"(data through {report.today - timedelta(days=1)})", "",
           row(head), row(["-" * w for w in widths])]
    for i, cells in enumerate(lines):
        if i == len(lines) - 1 and report.rows:
            out.append(row(["-" * w for w in widths]))
        out.append(row(cells))
    flagged = [r for r in [*report.rows, report.total] if r.status in ("OVER", "UNDER")]
    if flagged:
        out.append("")
        for r in flagged:
            word = "over-pacing" if r.status == "OVER" else "under-pacing"
            out.append(f"! {r.name}: {word} at {r.pace_pct:.1f}%, set daily budget to "
                       f"{r.recommended_daily:,.2f} to land on {r.budget:,.2f}")
    return "\n".join(out)


def to_json(report: Report) -> str:
    return json.dumps({"month": report.month, "today": report.today.isoformat(),
                       "days_in_month": report.days_in_month,
                       "days_elapsed": report.days_elapsed,
                       "campaigns": [asdict(r) for r in report.rows],
                       "total": asdict(report.total)}, indent=2)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="ads-pacing",
                                 description="Monthly ad budget pacing from a daily spend CSV export.")
    ap.add_argument("csv", help="daily spend export (Google Ads, Meta Ads or any Day/Cost CSV)")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--budget", help="total monthly budget")
    g.add_argument("--budgets", metavar="FILE", help="CSV with campaign,budget rows")
    ap.add_argument("--month", help="month to analyse, YYYY-MM (default: latest month in data)")
    ap.add_argument("--today", help="YYYY-MM-DD, first day without data (default: day after last data day)")
    ap.add_argument("--json", action="store_true", help="print JSON instead of a table")
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    a = ap.parse_args(argv)
    try:
        data = read_spend(a.csv)
        report = build_report(
            data,
            budget=parse_number(a.budget) if a.budget else None,
            budgets=read_budgets(a.budgets) if a.budgets else None,
            month=a.month,
            today=date.fromisoformat(a.today) if a.today else None)
    except (OSError, ValueError) as exc:
        print(f"ads-pacing: error: {exc}", file=sys.stderr)
        return 2
    print(to_json(report) if a.json else render(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
