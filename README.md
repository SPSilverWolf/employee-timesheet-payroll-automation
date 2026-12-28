# Employee Timesheet & Payroll Automation

Three Python scripts move weekly punch records from CSV into Google Sheets, calculate overtime, and copy pay figures into a payroll worksheet. Each stage runs separately so you can review its output before continuing.

| Script | Reads | Writes |
| --- | --- | --- |
| `import_punches.py` | Most recently modified punch report beside the script | Daily punch cells in a dated timesheet |
| `weekly_hours.py` | Latest timesheet by week-ending date | Regular hours and overtime for Team A and Team B |
| `payroll.py` | First three weekly tabs, in order | Gross pay, net pay and hours in the first payroll tab |

## Try it offline

Use Python 3.11 or newer. Run these commands from the repository root in a macOS or Linux shell.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest -v
```

The tests use a temporary CSV, synthetic employee data and simulated Google Sheets responses. No credentials are needed. The fixtures demonstrate a year boundary and a 43-hour week with 3 overtime hours.

## Connect test spreadsheets

**The scripts write immediately. Start with disposable copies.** Enable the Google Sheets API, share only the three test spreadsheets with your service account as an editor, and place its key in `service_account.json` beside the scripts. Keep keys, reports and console logs private. Logs can include employee names.

Set these environment variables in the same shell, replacing the placeholders with your spreadsheet URLs.

```bash
export TIME_SHEET_URL='<timesheet URL>'
export WEEKLY_PRODUCTION_SHEET_URL='<weekly hours URL>'
export PAYROLL_SHEET_URL='<payroll URL>'
```

### 1. Import punches

Save a Monday–Saturday file such as `Punch_Report_2027-01-04_2027-01-09.csv` in the same folder as `import_punches.py`. The importer checks only that folder, even when launched from another directory. It selects the most recently modified `Punch_Report_*.csv` file. Editing an older report can therefore target a past week. The first two lines are metadata. The remaining lines follow this format.

```csv
EMP F NAME,EMP L NAME,DATE,IN,OUT
Alex,Example,01/04/2027,8:00 AM,12:00 PM
Alex,Example,01/04/2027,12:30 PM,4:30 PM
```

Run `python import_punches.py`. The example targets `01/04-01/08/2027`. If missing, the script duplicates the preceding week's tab, advances pay dates by seven days and updates the pay period and daily headers. Supply an existing template with employee blocks and working total formulas.

- Put **Name** in column A above each employee. On the employee row, use A for the name, C for the period and F for the pay date (MM/DD/YYYY).
- Three rows below the employee, put Monday–Saturday labels such as Jan04 through Jan09 in B:G. The next four rows hold Clock In, lunch out, return and final clock out. Label the first row **Clock In** in A.
- Below these rows put **TOTAL HRS** in A, then **Total** in F and the numeric weekly hours in G on the next row.

**Review punch changes.** The importer clears previous entries, including manual corrections and unmatched days. It uses at most two punch pairs per day. A break under 30 minutes shifts the recorded return time forward, which can understate hours worked. Reconcile the results with original punches before using them for payroll.

### 2. Update weekly hours

Run `python weekly_hours.py`. Create matching tabs such as `Team A 01/04-01/08/2027` and `Team B 01/04-01/08/2027` in advance. Names go in B starting at rows 24 and 5 respectively. For totals above 40, the script writes 8 into each cell in C:G and the excess into M. Other rows retain existing values. Check for stale overtime and similar names, since partial matches can select the wrong employee.

### 3. Transfer payroll figures

Run `python payroll.py` after verifying the first three weekly tabs are in Team C, Team B, Team A order for the intended week. Reading starts at rows 3, 5 and 4 respectively. Column B holds names, Q and R hold calculated gross and net pay. Hours come from 40 plus positive overtime in M, otherwise from I.

The first payroll tab uses names in A starting at row 6. Review columns D, E and G for gross pay, net pay and hours. The script can clear existing values. It relies on your spreadsheet formulas for pay amounts and does not issue payments.
