"""CSV export and import of readings (pure functions, no database).

File format (same for export and import):

    date,time,appliance,kWh,source
    2026-11-29,18:30,Air conditioner,1.250,manual

On import the `source` column is optional and ignored: imported rows are
always saved with source "import".
"""
import csv
import io
import re
from datetime import datetime, time
from decimal import Decimal, InvalidOperation

COLUMNS = ["date", "time", "appliance", "kWh", "source"]
REQUIRED = ["date", "kwh"]
MAX_BYTES = 1024 * 1024          # 1 MB
MAX_ROWS = 20000
MAX_KWH = Decimal("100000")      # same sanity cap as the add-reading form
DATE_FORMATS = ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y")   # ISO, and how Excel (India) saves it
TIME_FORMATS = ("%H:%M", "%H:%M:%S")
FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def _safe_cell(value):
    """Stop spreadsheet apps from running a cell as a formula (CSV injection)."""
    value = value or ""
    return "'" + value if value.startswith(FORMULA_START) else value


def to_csv(rows):
    """rows: dicts with timestamp, appliance, kwh, source -> CSV text."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(COLUMNS)
    for r in rows:
        ts = r["timestamp"]
        writer.writerow([ts.strftime("%Y-%m-%d"), ts.strftime("%H:%M"),
                         _safe_cell(r.get("appliance")), f"{Decimal(r['kwh']):.3f}",
                         r["source"]])
    return out.getvalue()


DATE_SHAPES = (r"\d{4}-\d{1,2}-\d{1,2}", r"\d{1,2}-\d{1,2}-\d{4}", r"\d{1,2}/\d{1,2}/\d{4}")


def _parse_date(raw):
    """Returns (date, problem). problem tells a wrong format apart from a
    well-formed date that doesn't exist on the calendar (e.g. 2026-11-31)."""
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(raw, fmt).date(), None
        except ValueError:
            pass
    if any(re.fullmatch(shape, raw) for shape in DATE_SHAPES):
        return None, f"date '{raw}' is not a real date"
    return None, f"date '{raw}' is not YYYY-MM-DD (or DD-MM-YYYY)"


def _parse_time(raw):
    if not raw:
        return time(0, 0)
    for fmt in TIME_FORMATS:
        try:
            return datetime.strptime(raw, fmt).time()
        except ValueError:
            pass
    return None


def parse_csv(data, today):
    """Validate a whole CSV upload.

    data: bytes of the file; today: local date (no future readings).
    Returns (readings, errors). readings is only usable when errors is empty;
    each error names the CSV line it is about.
    """
    if len(data) > MAX_BYTES:
        return [], ["The file is larger than 1 MB. Split it into smaller files."]
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return [], ["The file isn't UTF-8 text. Save it from Excel as \"CSV UTF-8\"."]
    if not text.strip():
        return [], ["The file is empty."]

    reader = csv.reader(io.StringIO(text, newline=""))
    try:
        header = next(reader)
    except csv.Error as exc:
        return [], [f"Line 1: can't read the file as CSV ({exc})."]
    names = [h.strip().lower() for h in header]
    missing = [c for c in REQUIRED if c not in names]
    if missing:
        return [], ["Line 1: the header must contain the columns date, time, appliance, kWh "
                    f"(source is optional). Missing: {', '.join(missing)}."]
    col = {name: names.index(name) for name in ("date", "time", "appliance", "kwh")
           if name in names}

    readings, errors = [], []
    try:
        for line_no, row in enumerate(reader, start=2):
            if not any(cell.strip() for cell in row):
                continue                       # skip blank lines
            if len(readings) + len(errors) >= MAX_ROWS:
                errors.append(f"Too many rows: the limit is {MAX_ROWS:,} per file.")
                break
            cell = lambda name: row[col[name]].strip() if name in col and col[name] < len(row) else ""
            problems = []

            day, date_problem = _parse_date(cell("date"))
            if date_problem:
                problems.append(date_problem)
            at = _parse_time(cell("time"))
            if at is None:
                problems.append(f"time '{cell('time')}' is not HH:MM")
            if day and at is not None and day > today:
                problems.append("date is in the future")

            kwh = None
            try:
                kwh = Decimal(cell("kwh"))
                if not kwh.is_finite() or kwh <= 0:
                    problems.append("kWh must be greater than 0")
                elif kwh > MAX_KWH:
                    problems.append(f"kWh {kwh} looks too large (max {MAX_KWH})")
                elif kwh.quantize(Decimal("0.001")) == 0:
                    problems.append("kWh is too small (min 0.001)")
            except InvalidOperation:
                problems.append(f"kWh '{cell('kwh')}' is not a number")

            appliance = cell("appliance")
            if len(appliance) > 1 and appliance[0] == "'" and appliance[1] in "=+-@":
                appliance = appliance[1:]      # undo the export's formula guard
            if len(appliance) > 100:
                problems.append("appliance name is longer than 100 characters")

            if problems:
                errors.append(f"Line {line_no}: " + "; ".join(problems) + ".")
            else:
                readings.append({"timestamp": datetime.combine(day, at),
                                 "kwh": kwh.quantize(Decimal("0.001")),
                                 "appliance": appliance or None})
    except csv.Error as exc:
        errors.append(f"Line {reader.line_num}: can't read the file as CSV ({exc}).")

    if not readings and not errors:
        errors.append("The file has a header but no readings.")
    return readings, errors
