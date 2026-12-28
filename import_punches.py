from timesheet_week import get_or_create_week, header_date, week_title
import csv
import os
from pathlib import Path
import re
from collections import defaultdict
from datetime import datetime, timedelta

import gspread
from google.oauth2.service_account import Credentials

SHEET_URL = os.environ["TIME_SHEET_URL"]


BASE_DIR = Path(__file__).resolve().parent
JSON_KEY_FILE = BASE_DIR / "service_account.json"
def latest_report(folder):
    files = (path for path in folder.glob("Punch_Report_*.csv") if path.is_file())
    report = max(files, key=lambda path: (path.stat().st_mtime_ns, path.name), default=None)
    if report is None:
        raise FileNotFoundError(f"No Punch_Report_*.csv found in {folder}")
    match = re.match(r"Punch_Report_(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})", report.name)
    if not match:
        raise ValueError(f"Missing report dates: {report.name}")
    start, end = (datetime.strptime(value, "%Y-%m-%d").date() for value in match.groups())
    if start.weekday() != 0 or end != start + timedelta(days=5):
        raise ValueError(f"Expected a Monday-Saturday report: {report.name}")
    return report, week_title(start)


punch_file, WORKSHEET_NAME = latest_report(Path.home() / "Downloads")
print("Punch file:", punch_file.name)
print("Worksheet name:", WORKSHEET_NAME)


def clean_name(name):
    name = str(name or "")
    name = name.replace("\xa0", " ")
    name = name.replace(".", " ")
    name = re.sub(r"\s+", " ", name)
    return name.strip().lower()


def names_match(sheet_name, punch_name):
    sheet_tokens = clean_name(sheet_name).split()
    punch_tokens = clean_name(punch_name).split()

    if not sheet_tokens or not punch_tokens:
        return False


    if len(sheet_tokens) == 1 or len(punch_tokens) == 1:
        return sheet_tokens == punch_tokens

    shorter = sheet_tokens if len(sheet_tokens) <= len(punch_tokens) else punch_tokens
    longer = punch_tokens if len(sheet_tokens) <= len(punch_tokens) else sheet_tokens


    for start in range(len(longer) - len(shorter) + 1):
        if longer[start:start + len(shorter)] == shorter:
            return True

    return False


def name_keys(first, last):
    first = clean_name(first)
    last = clean_name(last)

    full = clean_name(first + " " + last)
    reversed_full = clean_name(last + " " + first)

    return {full, reversed_full}


def parse_date(date_text):
    return datetime.strptime(date_text.strip(), "%m/%d/%Y").strftime("%m/%d/%Y")


def parse_time_safe(t):
    t = str(t or "").strip()

    try:
        return datetime.strptime(t, "%I:%M %p")
    except ValueError:
        return None


def format_time_for_sheet(t):
    parsed_time = parse_time_safe(t)

    if parsed_time is None:
        return str(t or "").strip()

    return parsed_time.strftime("%I:%M %p").lstrip("0")


SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]

creds = Credentials.from_service_account_file(JSON_KEY_FILE, scopes=SCOPES)
client = gspread.authorize(creds)
ws = get_or_create_week(client.open_by_url(SHEET_URL), WORKSHEET_NAME)


punch_map = defaultdict(list)

with open(punch_file, "r", encoding="utf-8-sig", newline="") as f:
    reader = csv.DictReader(f.readlines()[2:])  # Skip the two report metadata lines.

    for row in reader:
        first = row.get("EMP F NAME", "")
        last = row.get("EMP L NAME", "")
        date = row.get("DATE", "")
        clock_in = row.get("IN", "")
        clock_out = row.get("OUT", "")

        if not first or not last or not date:
            continue

        date_key = parse_date(date)

        for key in name_keys(first, last):
            punch_map[(key, date_key)].append((clock_in, clock_out))

rows = ws.get_all_values()

updates = []
filled_count = 0
matched_names = set()
unmatched_names = set()
ambiguous_matches = []

for i in range(len(rows)):
    if not rows[i]:
        continue

    name = clean_name(rows[i][0])

    if not name:
        continue

    if i + 7 >= len(rows):
        continue

    row_clock_in = i + 4
    row_lunch_out = i + 5
    row_work_in = i + 6
    row_clock_out = i + 7

    if not rows[row_clock_in]:
        continue

    if rows[row_clock_in][0].strip() != "Clock In":
        continue

    date_header_row = i + 3
    found_for_this_name = False

    for col in range(1, min(len(rows[date_header_row]), 7)):
        day_text = rows[date_header_row][col]

        try:
            date_key = header_date(day_text, WORKSHEET_NAME)
        except Exception:
            continue


        for target_row in [row_clock_in, row_lunch_out, row_work_in, row_clock_out]:
            updates.append({
                "range": gspread.utils.rowcol_to_a1(target_row + 1, col + 1),
                "values": [[""]]
            })

        matched_punch_names = []
        punches = []

        for (punch_name, punch_date), punch_values in punch_map.items():
            if punch_date != date_key:
                continue

            if names_match(name, punch_name):
                matched_punch_names.append(punch_name)
                punches.extend(punch_values)

        unique_matched_names = sorted(set(matched_punch_names))


        if len(unique_matched_names) > 1:
            ambiguous_matches.append((rows[i][0].strip(), date_key, unique_matched_names))
            continue

        if not punches:
            continue

        punches = list(dict.fromkeys(punches))

        punches = sorted(
            punches,
            key=lambda x: parse_time_safe(x[0]) or datetime.max
        )


        if len(punches) == 1:
            updates.append({
                "range": gspread.utils.rowcol_to_a1(row_clock_in + 1, col + 1),
                "values": [[format_time_for_sheet(punches[0][0])]]
            })
            updates.append({
                "range": gspread.utils.rowcol_to_a1(row_clock_out + 1, col + 1),
                "values": [[format_time_for_sheet(punches[0][1])]]
            })
            filled_count += 2
            found_for_this_name = True
            continue


        if len(punches) >= 2:
            updates.append({
                "range": gspread.utils.rowcol_to_a1(row_clock_in + 1, col + 1),
                "values": [[format_time_for_sheet(punches[0][0])]]
            })
            updates.append({
                "range": gspread.utils.rowcol_to_a1(row_lunch_out + 1, col + 1),
                "values": [[format_time_for_sheet(punches[0][1])]]
            })
            filled_count += 2

        if len(punches) >= 2:
            lunch_out = punches[0][1]
            work_in = punches[1][0]
            clock_out = punches[1][1]

            lunch_out_time = parse_time_safe(lunch_out)
            work_in_time = parse_time_safe(work_in)

            if lunch_out_time is not None and work_in_time is not None:
                lunch_minutes = (work_in_time - lunch_out_time).total_seconds() / 60

                if lunch_minutes < 30:
                    work_in_time = lunch_out_time + timedelta(minutes=30)
                    work_in = work_in_time.strftime("%I:%M %p").lstrip("0")

            updates.append({
                "range": gspread.utils.rowcol_to_a1(row_work_in + 1, col + 1),
                "values": [[format_time_for_sheet(work_in)]]
            })
            updates.append({
                "range": gspread.utils.rowcol_to_a1(row_clock_out + 1, col + 1),
                "values": [[format_time_for_sheet(clock_out)]]
            })
            filled_count += 2

        found_for_this_name = True

    if found_for_this_name:
        matched_names.add(rows[i][0].strip())
    else:
        unmatched_names.add(rows[i][0].strip())

if updates:
    ws.batch_update(updates, value_input_option="USER_ENTERED")

print("Done.")
print("Updated cells:", len(updates))
print("Filled cells:", filled_count)
print("Matched names:", len(matched_names))

print("Ambiguous matches:", len(ambiguous_matches))
for sheet_name, date_key, candidates in ambiguous_matches:
    print(f"- {sheet_name} on {date_key}: {candidates}")

print("\nUnmatched names:")
for name in sorted(unmatched_names):
    if name:
        print("-", name)