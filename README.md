# ads-pacing

[![tests](https://github.com/deny32324/ads-pacing/actions/workflows/tests.yml/badge.svg)](https://github.com/deny32324/ads-pacing/actions/workflows/tests.yml)

Monthly ad budget pacing from a daily spend export. Point it at a Google Ads or
Meta Ads CSV and a budget. It tells you, per campaign and in total, whether you
are on pace and what daily budget will land you exactly on the monthly budget.

Pure Python 3.10+, standard library only, no API keys, no account access.

## Install

```bash
pip install git+https://github.com/deny32324/ads-pacing
```

## Usage

1. Export a report with one row per day (and optionally per campaign) and a cost column.
   - **Google Ads**: Campaigns report, segment by *Day*, download as CSV.
   - **Meta Ads Manager**: Reports, breakdown by *Day*, export as CSV.
   - Anything else with a `Day`/`Date` column and a `Cost`/`Spend` column works too.
2. Run:

```bash
# one total monthly budget
ads-pacing spend.csv --budget 9000

# per-campaign budgets (CSV: campaign,budget)
ads-pacing spend.csv --budgets budgets.csv

# a specific month, as of a specific day, as JSON
ads-pacing spend.csv --budget 9000 --month 2026-12 --today 2026-12-15 --json
```

| Option | Meaning |
| --- | --- |
| `--budget N` | Total monthly budget for the whole account. |
| `--budgets FILE` | CSV with `campaign,budget` rows; the total budget is their sum. |
| `--month YYYY-MM` | Month to analyse. Default: the latest month in the data. |
| `--today YYYY-MM-DD` | First day *without* data (spend before this day counts). Default: the day after the last data day. |
| `--json` | Machine-readable output. |

### What it reads

- Title rows above the header (Google Ads puts the report name and date range there).
- `Total: ...` / `Total` rows are skipped.
- Comma, semicolon or tab delimited; UTF-8, UTF-8 with BOM or UTF-16 (Google Ads "CSV for Excel").
- Numbers: `1,234.56`, `1 234,56`, `1.234,56`, `€12.50`, `--`.
- Dates: `2026-12-01`, `01.12.2026`, `12/01/2026`, `Dec 1, 2026`, `December 1, 2026`.
- Headers: `Day`, `Date`, `Reporting starts`; `Campaign`, `Campaign name`;
  `Cost`, `Spend`, `Amount spent (EUR)`.

### What it calculates

| Column | Formula |
| --- | --- |
| Spent | Spend in the month before `--today`. |
| Expected | `budget × days elapsed / days in month` (linear). |
| Pace | `spent / expected`. Over 110% is flagged **OVER**, under 90% **UNDER**. |
| Avg/day 7d | Average daily spend over the last 7 days (reaches into the previous month early in the month). |
| Projected | `spent + avg/day 7d × remaining days`. |
| Rec. daily | `(budget − spent) / remaining days`, never below 0: the daily budget that lands exactly on the monthly budget. |

## Example output

```text
$ ads-pacing spend.csv --budgets budgets.csv
Month 2026-12: day 12 of 31 complete (data through 2026-12-12)

Campaign            Budget     Spent  Expected    Pace  Avg/day 7d  Projected  Rec. daily    Status
----------------  --------  --------  --------  ------  ----------  ---------  ----------  --------
Brand - Search    2,000.00    704.30    774.19   91.0%       59.48   1,834.34       68.19  on track
Generic - Search  4,000.00  1,779.67  1,548.39  114.9%      144.08   4,517.19      116.86      OVER
PMax - Shop       3,000.00  1,091.61  1,161.29   94.0%       89.37   2,789.64      100.44  on track
----------------  --------  --------  --------  ------  ----------  ---------  ----------  --------
TOTAL             9,000.00  3,575.58  3,483.87  102.6%      292.93   9,141.17      285.50  on track

! Generic - Search: over-pacing at 114.9%, set daily budget to 116.86 to land on 4,000.00
```

With `--json` you get the same numbers as `{"month", "today", "days_in_month",
"days_elapsed", "campaigns": [...], "total": {...}}`, handy for scripts and
scheduled alerts.

## A note on Google Ads daily budgets

Google Ads may spend **up to 2× your average daily budget** on a single day,
but it will not charge more than **30.4× the daily budget** in a calendar month.
So a single expensive day is normal and not a reason to panic; the pace over
several days matters more. It also means the recommended daily budget is a
target for the *average*: daily spend will swing around it, and the monthly cap
protects you from overshooting by more than the 30.4× limit.

Meta Ads daily budgets can also overspend on individual days (up to about 75% above
the daily budget) while keeping the weekly average in line.

## Contributing

Issues and pull requests are welcome, especially sample exports from other ad
platforms or locales that do not parse yet (please remove account names and real
numbers first).

```bash
git clone https://github.com/deny32324/ads-pacing
cd ads-pacing
python -m venv .venv && . .venv/bin/activate
pip install -e . pytest
pytest -q
```

Keep the tool dependency-free (standard library only) and add a test for every
new format you support.

## License

MIT, see [LICENSE](LICENSE).
