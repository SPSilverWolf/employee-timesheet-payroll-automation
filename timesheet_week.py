"""Weekly Google Sheets template handling."""
import secrets
from datetime import datetime, timedelta, date

WEEK = timedelta(days=7)


def week_start(title):
    first, last = title.split("-")
    end = datetime.strptime(last, "%m/%d/%Y").date()
    start = end - timedelta(days=4)
    if start.strftime("%m/%d") != first or start.weekday() != 0:
        raise ValueError(f"Expected Monday-Friday worksheet title: {title}")
    return start


def week_title(start):
    return start.strftime("%m/%d-") + (start + timedelta(days=4)).strftime("%m/%d/%Y")


def header_date(text, title):
    start = week_start(title)
    for offset in range(6):
        day = start + timedelta(days=offset)
        if day.strftime("%b%d").lower() == str(text).strip().lower():
            return day.strftime("%m/%d/%Y")
    raise ValueError(f"Unexpected header {text} for {title}")


def template_requests(rows, sheet_id, title):
    start = week_start(title)
    requests = []

    def write(row, col, values):
        cells = []
        for value in values:
            cell = {}
            if isinstance(value, date):
                cell = {"userEnteredValue": {"numberValue": (value - date(1899, 12, 30)).days},
                        "userEnteredFormat": {"numberFormat": {"type": "DATE", "pattern": "M/d/yyyy"}}}
            elif value is not None:
                cell = {"userEnteredValue": {"stringValue": value}}
            cells.append(cell)
        fields = "userEnteredValue"
        if isinstance(values[0], date):
            fields += ",userEnteredFormat.numberFormat"
        requests.append({"updateCells": {
            "start": {"sheetId": sheet_id, "rowIndex": row, "columnIndex": col},
            "rows": [{"values": cells}], "fields": fields}})

    for i, row in enumerate(rows):
        if not row or row[0].strip() != "Clock In":
            continue
        if i < 4 or len(rows[i-4]) < 6 or i + 3 >= len(rows):
            raise ValueError(f"Incomplete time sheet block at row {i+1}")
        pay_text = rows[i-4][5].strip()
        pay_date = datetime.strptime(pay_text, "%m/%d/%Y").date()
        write(i-4, 2, [title])
        write(i-4, 5, [pay_date + WEEK])
        write(i-1, 1, [(start + timedelta(days=n)).strftime("%b%d") for n in range(6)])
        # Never carry last week's punches into the new sheet.
        for r in range(i, i+4):
            write(r, 1, [None] * 6)
    if not requests:
        raise ValueError("No Clock In blocks found in previous worksheet")
    return requests


def get_or_create_week(book, title):
    sheets = {ws.title: ws for ws in book.worksheets()}
    if title in sheets:
        return sheets[title]
    previous = week_title(week_start(title) - WEEK)
    if previous not in sheets:
        raise ValueError(f"Missing previous worksheet: {previous}")
    source = sheets[previous]
    new_id = secrets.randbelow(2**31 - 1) + 1
    while new_id in {ws.id for ws in sheets.values()}:
        new_id = secrets.randbelow(2**31 - 1) + 1
    requests = [{"duplicateSheet": {"sourceSheetId": source.id, "newSheetId": new_id,
                                     "newSheetName": title, "insertSheetIndex": source.index}}]
    requests.extend(template_requests(source.get_all_values(), new_id, title))
    book.batch_update({"requests": requests})
    return book.worksheet(title)
