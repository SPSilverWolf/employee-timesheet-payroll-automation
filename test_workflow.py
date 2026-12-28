"""Exercise the three scripts with synthetic inputs and mocked Sheets access."""
import os
import runpy
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from timesheet_week import week_start, week_title, WEEK


class WorkflowTest(unittest.TestCase):
    def test_rollover(self):
        self.assertEqual(week_title(week_start("01/04-01/08/2027") - WEEK),
                         "12/28-01/01/2027")

    @patch.dict(os.environ, TIME_SHEET_URL="time", WEEKLY_PRODUCTION_SHEET_URL="weekly",
                PAYROLL_SHEET_URL="pay")
    @patch("google.oauth2.service_account.Credentials.from_service_account_file")
    @patch("gspread.authorize")
    def test_pipeline(self, authorize, credentials):
        books = {key: Mock() for key in ("time", "weekly", "pay")}
        authorize.return_value.open_by_url.side_effect = books.get
        title = "01/04-01/08/2027"
        name = "Alex Example"
        time = Mock(title=title)
        books["time"].worksheets.return_value = [time]
        time.get_all_values.return_value = [
            ["Name"], [name], [], [], ["", "Jan04"], ["Clock In"], ["Lunch"],
            ["Return"], ["Clock Out"], ["TOTAL HRS"], [""] * 5 + ["Total", "43"]]
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp).resolve()
            script = folder / "import_punches.py"
            shutil.copyfile(Path(__file__).with_name(script.name), script)
            older = folder / "Punch_Report_2027-01-11_2027-01-16.csv"
            older.touch()
            os.utime(older, (1, 1))
            (folder / "Punch_Report_2027-01-04_2027-01-09.csv").write_text(
                "Sample report\nDemo\nEMP F NAME,EMP L NAME,DATE,IN,OUT\n"
                "Alex,Example,01/04/2027,8:00 AM,4:00 PM\n")
            result = runpy.run_path(str(script))
            self.assertEqual(result["punch_file"], folder / "Punch_Report_2027-01-04_2027-01-09.csv")
        self.assertEqual(time.batch_update.call_args.args[0][-1]["values"], [["4:00 PM"]])
        tabs = [Mock(title=f"Team {letter} {title}") for letter in "CBA"]
        books["weekly"].worksheets.return_value = tabs
        for tab in tabs:
            tab.get_all_values.return_value = []
        tabs[1].get_all_values.return_value = [[]] * 4 + [
            ["", name] + [""] * 10 + ["3", "", "", "", "900", "700"]]
        runpy.run_path("weekly_hours.py")
        self.assertEqual(tabs[1].batch_update.call_args.args[0][-1],
                         {"range": "M5", "values": [[3]]})
        pay = Mock(title="Payroll")
        books["pay"].worksheets.return_value = [pay]
        pay.get_all_values.return_value = [[]] * 5 + [[name]]
        runpy.run_path("payroll.py")
        self.assertTrue(pay.batch_update.called)
