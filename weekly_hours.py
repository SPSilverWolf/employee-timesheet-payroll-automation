import os
import re
from pathlib import Path

import gspread
from google.oauth2.service_account import Credentials


BASE_DIR = Path(__file__).resolve().parent

JSON_KEY_FILE = BASE_DIR / "service_account.json"

WEEKLY_PRODUCTION_SHEET_URL = os.environ["WEEKLY_PRODUCTION_SHEET_URL"]

TIME_SHEET_URL = os.environ["TIME_SHEET_URL"]

TARGET_SHEET_PREFIXES = ["Team A", "Team B"]
DATE_TAB_PATTERN = re.compile(r"\d{2}/\d{2}-\d{2}/\d{2}/\d{4}")


WEEKLY_NAME_COL = 2

REGULAR_HOUR_COLS = [3, 4, 5, 6, 7]

WEEKLY_OT_COL = 13

DEFAULT_START_ROW = 5
TEAM_A_START_ROW = 24

def clean_name(name):
    if name is None:
        return ""

    name = str(name)
    name = name.replace("\xa0", " ")
    name = name.replace(".", " ")
    name = name.strip()

    name = re.sub(r"^\s*[\(（]\s*\d+\s*[\)）]\s*", "", name)

    name = re.sub(r"\s+", " ", name).strip().lower()
    return name


def name_keys(name):
    """
    Supports both:
    Example, Alex
    Alex Example
    """
    name = clean_name(name)
    keys = {name}

    if "," in name:
        parts = [p.strip() for p in name.split(",") if p.strip()]
        if len(parts) >= 2:
            last = parts[0]
            first = parts[1]
            keys.add(f"{first} {last}")
            keys.add(f"{last} {first}")
    else:
        parts = name.split()
        if len(parts) >= 2:
            keys.add(" ".join(parts))
            keys.add(f"{parts[-1]} {' '.join(parts[:-1])}")

    return keys


def ordered_name_words(name):
    name = clean_name(name)

    if "," in name:
        parts = [p.strip() for p in name.split(",") if p.strip()]
        if len(parts) >= 2:
            last_words = parts[0].split()
            first_words = " ".join(parts[1:]).split()
            return first_words + last_words

    return name.split()


def is_consecutive_subsequence(short_words, long_words):
    if not short_words or not long_words:
        return False

    if len(short_words) > len(long_words):
        return False

    for start_index in range(len(long_words) - len(short_words) + 1):
        if long_words[start_index:start_index + len(short_words)] == short_words:
            return True

    return False


def names_match(name_a, name_b):
    keys_a = name_keys(name_a)
    keys_b = name_keys(name_b)

    if keys_a & keys_b:
        return True

    words_a = ordered_name_words(name_a)
    words_b = ordered_name_words(name_b)

    return (
        is_consecutive_subsequence(words_a, words_b)
        or is_consecutive_subsequence(words_b, words_a)
    )


def col_to_letter(col_num):
    result = ""
    while col_num:
        col_num, remainder = divmod(col_num - 1, 26)
        result = chr(65 + remainder) + result
    return result


def parse_number(value):
    if value is None:
        return None

    text = str(value).strip()
    if not text:
        return None

    text = text.replace(",", "")

    try:
        return float(text)
    except ValueError:
        return None


def read_time_sheet_blocks(time_rows):
    time_map = {}
    current_employee_name = None

    for row_index, row in enumerate(time_rows):
        col_a = str(row[0] if len(row) > 0 else "").strip()
        col_a_lower = col_a.lower()

        if col_a_lower == "name":


            current_employee_name = None

            for look_ahead in range(1, 5):
                next_index = row_index + look_ahead
                if next_index >= len(time_rows):
                    break

                next_row = time_rows[next_index]
                possible_name = str(next_row[0] if len(next_row) > 0 else "").strip()
                possible_name_lower = possible_name.lower()

                if not possible_name:
                    continue

                if possible_name_lower in {"name", "pay period", "pay date", "total hrs"}:
                    continue

                current_employee_name = possible_name
                break

        elif col_a_lower.startswith("total hrs"):
            if not current_employee_name:
                continue


            total_value = None

            for look_ahead in range(0, 4):
                total_index = row_index + look_ahead
                if total_index >= len(time_rows):
                    break

                total_row = time_rows[total_index]
                total_row_texts = [str(value or "").strip().lower() for value in total_row]


                if "total" not in total_row_texts:
                    continue

                total_value = parse_number(total_row[6] if len(total_row) > 6 else None)

                if total_value is not None:
                    break

            if total_value is not None and total_value > 40:
                ot_value = total_value - 40

                for key in name_keys(current_employee_name):
                    time_map[key] = ot_value

            current_employee_name = None

    return time_map


def extract_date_tab_name(title):
    match = DATE_TAB_PATTERN.search(title.strip())
    if match:
        return match.group(0)
    return None


def parse_date_tab_end_date(date_tab_name):

    match = re.match(r"\d{2}/\d{2}-(\d{2}/\d{2}/\d{4})", date_tab_name)
    if not match:
        return None

    from datetime import datetime
    return datetime.strptime(match.group(1), "%m/%d/%Y")


def get_latest_time_worksheet(spreadsheet):
    latest_ws = None
    latest_end_date = None

    for worksheet in spreadsheet.worksheets():
        title = worksheet.title.strip()
        date_tab_name = extract_date_tab_name(title)
        if not date_tab_name:
            continue

        end_date = parse_date_tab_end_date(date_tab_name)
        if end_date is None:
            continue

        if latest_end_date is None or end_date > latest_end_date:
            latest_ws = worksheet
            latest_end_date = end_date

    if latest_ws is None:
        raise ValueError("Cannot find latest date worksheet in Time Sheet.")

    return latest_ws


def get_target_worksheets(spreadsheet, date_tab_name):
    worksheets = []

    for worksheet in spreadsheet.worksheets():
        title = worksheet.title.strip()
        title_lower = title.lower()

        for prefix in TARGET_SHEET_PREFIXES:
            expected_title = f"{prefix} {date_tab_name}".lower()
            if title_lower == expected_title:
                worksheets.append(worksheet)
                break

    return worksheets

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
creds = Credentials.from_service_account_file(JSON_KEY_FILE, scopes=SCOPES)
client = gspread.authorize(creds)

weekly_spreadsheet = client.open_by_url(WEEKLY_PRODUCTION_SHEET_URL)
time_spreadsheet = client.open_by_url(TIME_SHEET_URL)

time_ws = get_latest_time_worksheet(time_spreadsheet)
time_date_tab_name = extract_date_tab_name(time_ws.title)
print("Latest Time Sheet worksheet:", time_ws.title)
time_rows = time_ws.get_all_values()

time_map = read_time_sheet_blocks(time_rows)
print("Matched OT employees from Time Sheet:", len(time_map))
all_time_names = []
for key in time_map:
    if key not in all_time_names:
        all_time_names.append(key)
if not time_map:
    print("Warning: No OT employees were found from Time Sheet. Please check whether Name is in column A and Total is in column G.")

target_worksheets = get_target_worksheets(weekly_spreadsheet, time_date_tab_name)

if not target_worksheets:
    raise ValueError(f"Cannot find Team A/Team B worksheets for {time_date_tab_name} in Weekly Production Google Sheet.")

print("Target Weekly Production worksheets:", ", ".join(ws.title for ws in target_worksheets))

total_updated = 0
unmatched_names = []

for ws in target_worksheets:
    rows = ws.get_all_values()
    updates = []

    if ws.title.strip().lower().startswith("team a"):
        start_row = TEAM_A_START_ROW
    else:
        start_row = DEFAULT_START_ROW

    for row_num in range(start_row, len(rows) + 1):
        row = rows[row_num - 1]

        if len(row) < WEEKLY_NAME_COL:
            continue

        employee_name = row[WEEKLY_NAME_COL - 1]
        if not employee_name:
            continue

        matched_value = None

        for key in name_keys(employee_name):
            if key in time_map:
                matched_value = time_map[key]
                break

        if matched_value is None:
            for time_name in all_time_names:
                if names_match(employee_name, time_name):
                    matched_value = time_map[time_name]
                    break

        if matched_value is None:
            unmatched_names.append(f"{ws.title}: {employee_name}")
            continue

        for col in REGULAR_HOUR_COLS:
            cell = f"{col_to_letter(col)}{row_num}"
            updates.append({
                "range": cell,
                "values": [[8]]
            })

        ot_cell = f"{col_to_letter(WEEKLY_OT_COL)}{row_num}"
        updates.append({
            "range": ot_cell,
            "values": [[matched_value]]
        })

    if updates:
        ws.batch_update(updates, value_input_option="USER_ENTERED")
        total_updated += len(updates)

    print(f"Updated {ws.title}: {len(updates)} cells")

print("Done.")
print("Total updated cells:", total_updated)

print("\nUnmatched names:")
for name in unmatched_names:
    print("-", name)