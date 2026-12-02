import json
from datetime import date

import pytest

from ads_pacing.cli import main
from ads_pacing.core import build_report, parse_date, parse_number, read_budgets, read_spend

GOOGLE = """Campaign report
"December 1, 2026 - December 31, 2026"
Day,Campaign,Currency code,Cost
2026-12-01,Brand,EUR,"1,000.00"
2026-12-01,Generic,EUR,500.00
2026-12-02,Brand,EUR,"1,000.00"
2026-12-02,Generic,EUR,500.00
Total: Account,,EUR,"3,000.00"
Total: Campaigns,,EUR,"3,000.00"
"""

META = """Reporting starts;Reporting ends;Campaign name;Amount spent (EUR)
01.12.2026;01.12.2026;Prospecting;1 234,56
02.12.2026;02.12.2026;Prospecting;765,44
"""


def write(tmp_path, text, name="spend.csv", encoding="utf-8"):
    p = tmp_path / name
    p.write_bytes(text.encode(encoding))
    return str(p)


@pytest.mark.parametrize("text,value", [
    ("1,234.56", 1234.56), ("1 234,56", 1234.56), ("1.234,56", 1234.56),
    ("1 234,56", 1234.56), ("$12.50", 12.5), ("1,234", 1234.0),
    ("0,5", 0.5), ("--", 0.0), ("1.234.567", 1234567.0),
])
def test_parse_number(text, value):
    assert parse_number(text) == pytest.approx(value)


@pytest.mark.parametrize("text", ["2026-12-01", "01.12.2026", "12/01/2026",
                                  "Dec 1, 2026", "December 1, 2026"])
def test_parse_date_formats(text):
    assert parse_date(text) == date(2026, 12, 1)


def test_parse_date_rejects_junk():
    assert parse_date("Total: Account") is None


def test_google_export_skips_title_and_total_rows(tmp_path):
    rows = read_spend(write(tmp_path, GOOGLE))
    assert len(rows) == 4
    assert sum(c for _, _, c in rows) == pytest.approx(3000)
    assert {n for _, n, _ in rows} == {"Brand", "Generic"}


def test_meta_export_semicolon_and_comma_decimals(tmp_path):
    rows = read_spend(write(tmp_path, META))
    assert rows[0] == (date(2026, 12, 1), "Prospecting", pytest.approx(1234.56))
    assert sum(c for _, _, c in rows) == pytest.approx(2000)


def test_utf16_tab_separated_export(tmp_path):
    text = "Day\tCost\n2026-12-01\t10.00\n2026-12-02\t20.00\n"
    rows = read_spend(write(tmp_path, "﻿" + text, encoding="utf-16-le"))
    assert [c for _, _, c in rows] == [10.0, 20.0]
    assert rows[0][1] == "(all)"


def test_missing_header_raises(tmp_path):
    with pytest.raises(ValueError):
        read_spend(write(tmp_path, "foo,bar\n1,2\n"))


def test_linear_pacing_math():
    # 31-day month, 10 days of 100/day spend, budget 3100 -> exactly on pace
    data = [(date(2026, 12, d), "A", 100.0) for d in range(1, 11)]
    r = build_report(data, budget=3100).total
    assert r.spent == 1000
    assert r.expected == 1000
    assert r.pace_pct == 100.0
    assert r.avg_daily_7d == 100
    assert r.projected == 3100
    assert r.recommended_daily == 100
    assert r.status == "on track"


def test_over_and_under_flags_and_recommendation():
    data = [(date(2026, 12, d), "Hot", 200.0) for d in range(1, 11)]
    data += [(date(2026, 12, d), "Cold", 50.0) for d in range(1, 11)]
    rep = build_report(data, budgets={"Hot": 3100, "Cold": 3100})
    hot, cold = rep.rows[1], rep.rows[0]
    assert (hot.name, hot.status, hot.pace_pct) == ("Hot", "OVER", 200.0)
    assert (cold.name, cold.status, cold.pace_pct) == ("Cold", "UNDER", 50.0)
    # 21 days left: (3100 - 2000) / 21 and (3100 - 500) / 21
    assert hot.recommended_daily == pytest.approx(52.38)
    assert cold.recommended_daily == pytest.approx(123.81)
    assert rep.total.budget == 6200


def test_overspent_budget_recommends_zero():
    data = [(date(2026, 12, d), "A", 500.0) for d in range(1, 11)]
    assert build_report(data, budget=3000).total.recommended_daily == 0


def test_month_and_today_options():
    data = [(date(2026, 11, d), "A", 10.0) for d in range(1, 31)]
    data += [(date(2026, 12, 1), "A", 99.0)]
    rep = build_report(data, budget=300, month="2026-11")
    assert rep.today == date(2026, 12, 1)  # month finished
    assert rep.total.spent == 300 and rep.total.recommended_daily == 0
    rep = build_report(data, budget=300, month="2026-11", today=date(2026, 11, 16))
    assert rep.days_elapsed == 15 and rep.total.spent == 150


def test_avg_uses_previous_month_for_early_days():
    data = [(date(2026, 11, d), "A", 70.0) for d in range(24, 31)]
    data += [(date(2026, 12, 1), "A", 0.0)]
    r = build_report(data, budget=3100).total
    assert r.avg_daily_7d == 60.0  # (6 * 70 + 0) / 7


def test_budgets_file_adds_campaign_without_spend(tmp_path):
    p = write(tmp_path, "campaign,budget\nBrand,\"1,000\"\nNew,500\n", "budgets.csv")
    assert read_budgets(p) == {"Brand": 1000, "New": 500}
    rep = build_report([(date(2026, 12, 1), "Brand", 10.0)], budgets=read_budgets(p))
    assert [r.name for r in rep.rows] == ["Brand", "New"]
    assert rep.rows[1].spent == 0 and rep.rows[1].status == "UNDER"


def test_cli_json(tmp_path, capsys):
    assert main([write(tmp_path, GOOGLE), "--budget", "31000", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["month"] == "2026-12" and out["days_elapsed"] == 2
    assert out["total"]["spent"] == 3000 and out["total"]["pace_pct"] == 150.0
    assert out["total"]["status"] == "OVER"
    assert [c["name"] for c in out["campaigns"]] == ["Brand", "Generic"]


def test_cli_table_flags(tmp_path, capsys):
    assert main([write(tmp_path, GOOGLE), "--budget", "31000"]) == 0
    out = capsys.readouterr().out
    assert "TOTAL" in out and "over-pacing" in out and "Month 2026-12" in out


def test_cli_error_exit_code(tmp_path, capsys):
    assert main([str(tmp_path / "missing.csv")]) == 2
    assert "error" in capsys.readouterr().err
