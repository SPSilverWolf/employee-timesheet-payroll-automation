import os
import re
from pathlib import Path

import gspread
from google.oauth2.service_account import Credentials


BASE_DIR = Path(__file__).resolve().parent

JSON_KEY_FILE = BASE_DIR / "service_account.json"

PAYROLL_SHEET_URL = os.environ["PAYROLL_SHEET_URL"]
WEEKLY_PRODUCTION_SHEET_URL = os.environ["WEEKLY_PRODUCTION_SHEET_URL"]

PAYROLL_WORKSHEET_INDEX = 0


def clean_name(name):
    if name is None:
        return ""

    name = str(name)
    name = name.replace("\xa0", " ")
    name = name.replace("\n", " ")
    name = name.replace("\r", " ")

    name = re.sub(r"^\s*[\(（]\s*\d+\s*[\)）]\s*", "", name)

    name = re.sub(r"\s+", " ", name)

    if "," in name:
        parts = [p.strip() for p in name.split(",", 1)]
        if len(parts) == 2 and parts[0] and parts[1]:
            name = parts[1] + " " + parts[0]

    return name.strip().lower()


def normalize_number(value):
    if value is None:
        return None

    if isinstance(value, str):
        value = value.strip()
        if not value:
            return None
        value = value.replace(",", "")

    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def names_match(payroll_name, weekly_name):
    payroll_tokens = clean_name(payroll_name).split()
    weekly_tokens = clean_name(weekly_name).split()

    if not payroll_tokens or not weekly_tokens:
        return False


    if len(payroll_tokens) == 1 or len(weekly_tokens) == 1:
        return payroll_tokens == weekly_tokens

    shorter = payroll_tokens if len(payroll_tokens) <= len(weekly_tokens) else weekly_tokens
    longer = weekly_tokens if len(payroll_tokens) <= len(weekly_tokens) else payroll_tokens


    for start in range(len(longer) - len(shorter) + 1):
        if longer[start:start + len(shorter)] == shorter:
            return True

    return False


def col_to_letter(col_num):
    result = ""
    while col_num:
        col_num, remainder = divmod(col_num - 1, 26)
        result = chr(65 + remainder) + result
    return result


def get_cell(row, col):
    if row is None:
        return ""
    if len(row) < col:
        return ""
    return row[col - 1]


def add_update(updates, row, col, value):
    updates.append({
        "range": f"{col_to_letter(col)}{row}",
        "values": [[value]]
    })

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
creds = Credentials.from_service_account_file(JSON_KEY_FILE, scopes=SCOPES)
client = gspread.authorize(creds)

payroll_spreadsheet = client.open_by_url(PAYROLL_SHEET_URL)
weekly_spreadsheet = client.open_by_url(WEEKLY_PRODUCTION_SHEET_URL)

weekly_worksheets = weekly_spreadsheet.worksheets()

if len(weekly_worksheets) < 3:
    raise ValueError("Weekly Production Google Sheet must have at least 3 worksheets.")


ws_weekly_first = weekly_worksheets[0]
ws_team_b = weekly_worksheets[1]
ws_team_a = weekly_worksheets[2]

ws_payroll = payroll_spreadsheet.worksheets()[PAYROLL_WORKSHEET_INDEX]

payroll_rows = ws_payroll.get_all_values()
weekly_first_rows = ws_weekly_first.get_all_values()


pay_map = {}


def add_pay_to_map(weekly_name, full_pay, net_pay):
    if not weekly_name:
        return

    if full_pay == "" and net_pay == "":
        return

    if weekly_name not in pay_map:
        pay_map[weekly_name] = {
            "full_pay": full_pay,
            "net_pay": net_pay
        }


def load_pay_from_worksheet(ws, start_row):
    rows = ws.get_all_values()

    for row_num in range(start_row, len(rows) + 1):
        row = rows[row_num - 1]
        weekly_name = clean_name(get_cell(row, 2))
        full_pay = get_cell(row, 17)  # Q
        net_pay = get_cell(row, 18)   # R
        add_pay_to_map(weekly_name, full_pay, net_pay)


load_pay_from_worksheet(ws_weekly_first, 3)
load_pay_from_worksheet(ws_team_b, 5)
load_pay_from_worksheet(ws_team_a, 4)

hour_map = {}


def load_weekly_hours(ws, start_row):
    if ws is None:
        return

    rows = ws.get_all_values()

    for row_num in range(start_row, len(rows) + 1):
        row = rows[row_num - 1]
        weekly_name = clean_name(get_cell(row, 2))

        if not weekly_name:
            continue

        ot_value = normalize_number(get_cell(row, 13))  # M
        fallback_hours = normalize_number(get_cell(row, 9))  # I

        if ot_value is not None and ot_value > 0:
            weekly_hour = ot_value + 40
        elif fallback_hours is not None:
            weekly_hour = fallback_hours
        else:
            continue

        if weekly_name not in hour_map:
            hour_map[weekly_name] = weekly_hour


load_weekly_hours(ws_weekly_first, 3)
load_weekly_hours(ws_team_b, 5)
load_weekly_hours(ws_team_a, 4)

updates = []
matched = 0
unmatched = []

for row_num in range(6, len(payroll_rows) + 1):
    row = payroll_rows[row_num - 1]
    payroll_name_raw = get_cell(row, 1)
    payroll_name = clean_name(payroll_name_raw)

    if not payroll_name or payroll_name == "total":
        continue

    matched_pay_key = None
    for weekly_name in pay_map:
        if names_match(payroll_name, weekly_name):
            matched_pay_key = weekly_name
            break

    matched_hour_key = None
    for weekly_name in hour_map:
        if names_match(payroll_name, weekly_name):
            matched_hour_key = weekly_name
            break

    if matched_pay_key is not None or matched_hour_key is not None:

        add_update(updates, row_num, 4, "")
        add_update(updates, row_num, 5, "")
        add_update(updates, row_num, 7, "")

    if matched_pay_key is not None:
        full_pay = pay_map[matched_pay_key]["full_pay"]
        net_pay = pay_map[matched_pay_key]["net_pay"]

        if full_pay != "":
            add_update(updates, row_num, 4, full_pay)

        if net_pay != "":
            add_update(updates, row_num, 5, net_pay)

    if matched_hour_key is not None:
        add_update(updates, row_num, 7, hour_map[matched_hour_key])

    if matched_pay_key is not None or matched_hour_key is not None:
        matched += 1
    else:
        unmatched.append((row_num, payroll_name_raw))


if updates:
    ws_payroll.batch_update(updates, value_input_option="USER_ENTERED")

print("Done.")
print("Payroll worksheet:", ws_payroll.title)
print("Weekly first worksheet:", ws_weekly_first.title)
print("Pay records loaded:", len(pay_map))
print("Team B worksheet:", ws_team_b.title)
print("Team A worksheet:", ws_team_a.title)
print("Updated cells:", len(updates))
print("Matched:", matched)
print("Unmatched:")
for item in unmatched:
    print(item)