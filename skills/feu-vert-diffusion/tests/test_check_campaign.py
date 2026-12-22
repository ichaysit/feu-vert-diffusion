# -*- coding: utf-8 -*-
"""בדיקות אוטומטיות. להרצה מתיקיית הסקיל: python3 -m unittest discover tests
כל אנשי הקשר בבדיקות מומצאים."""
import contextlib, csv, io, sys, tempfile, unittest
from pathlib import Path
HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "scripts"))
import check_campaign as v

GOOD = "פרסומת\nמבצע\nסטודיו נועה | הרצל 10, חיפה | 050-0000000\nלהסרה השיבו: הסר"


class Tests(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(); self.d = Path(self.t.name)

    def tearDown(self):
        self.t.cleanup()

    def run_check(self, contacts, message=GOOD, channel="whatsapp", optouts=None, enc="utf-8", extra=()):
        def f(name, x):
            if isinstance(x, Path): return str(x)
            (self.d / name).write_bytes(x.encode(enc)); return str(self.d / name)
        a = ["--contacts", f("c.csv", contacts), "--message", f("m.txt", message), "--channel", channel,
             "--category", "קורס ספרות", "--business", "סטודיו נועה", "--address", "הרצל 10, חיפה",
             "--contact", "050-0000000", "--date", "2026-12-21", "--out", str(self.d / "r"), *extra]
        if optouts is not None: a += ["--optouts", f("x.csv", optouts)]
        self.o, self.e = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(self.o), contextlib.redirect_stderr(self.e):
            return v.main(a)

    def greens(self):
        p = self.d / "r/send_list.csv"
        return [r[-1] for r in list(csv.reader(p.read_text(encoding="utf-8-sig").splitlines()))[1:]] if p.exists() else None

    # מקרה 1, רגיל: 4 ירוקים מתוך 5
    def test_case1_normal(self):
        self.assertEqual(self.run_check(HERE/"case1_contacts.csv", HERE/"case1_message.txt"), 0)
        self.assertEqual(len(self.greens()), 4)
        self.assertIn("אפשר לשלוח", self.o.getvalue())

    # מקרה 2, קשה: 2 ירוקים מתוך 11, ההודעה מתוקנת
    def test_case2_hard(self):
        self.assertEqual(self.run_check(HERE/"case2_contacts.csv", HERE/"case2_message.txt", optouts=HERE/"case2_optouts.csv"), 0)
        self.assertEqual(self.greens(), ["972500000011", "972500000021"])
        self.assertIn("8,000 ₪", self.o.getvalue())
        self.assertNotIn("0500000012", self.o.getvalue())
        msg = (self.d/"r/message_to_send.txt").read_text(encoding="utf-8")
        self.assertTrue(msg.startswith("פרסומת\n")); self.assertIn("להסרה השיבו: הסר", msg)

    # מקרה 3, נתונים שגויים: השליחה חסומה
    def test_case3_bad_data(self):
        self.assertEqual(self.run_check(HERE/"case3_contacts.csv", HERE/"case3_message.txt"), 2)
        self.assertIsNone(self.greens())
        self.assertIn("לא לשלוח", self.o.getvalue())
        self.assertEqual(self.run_check(HERE/"case3_no_contact.csv"), 1)
        self.assertIn("לא נמצאה עמודת טלפון", self.e.getvalue())

    def test_old_list_deleted(self):
        self.run_check(HERE/"case1_contacts.csv"); self.assertTrue(self.greens())
        self.run_check(HERE/"case3_no_contact.csv"); self.assertIsNone(self.greens())

    def test_unreadable_optout_blocks(self):
        self.assertEqual(self.run_check(HERE/"case1_contacts.csv", optouts="טלפון\n9.72E+11\n"), 2)

    def test_new_consent_after_optout(self):
        self.run_check("טלפון,הסכמה,תאריך הסכמה,הוכחה,תאריך הסרה\n0500000001,כן,01/06/2026,טופס,01/02/2026\n")
        self.assertIsNone(self.greens()); self.assertIn("הסכמה חדשה", self.o.getvalue())

    def test_optout_on_other_channel(self):
        self.run_check("טלפון,אימייל,הסכמה,תאריך הסכמה,הוכחה\n0500000001,a@b.co,כן,01/06/2026,טופס\n", optouts="אימייל\nA@B.CO\n")
        self.assertIsNone(self.greens())

    def test_sms_without_ad_word(self):
        self.assertEqual(self.run_check(HERE/"case1_contacts.csv", GOOD.replace("פרסומת\n", ""), "sms"), 0)
        self.assertIn("מומלץ", self.o.getvalue())

    def test_email(self):
        c = "אימייל,הסכמה,תאריך הסכמה,הוכחה\na@b.co,כן,01/06/2026,טופס\n"
        self.assertEqual(self.run_check(c, channel="email", extra=("--subject", "מבצע")), 0)
        self.assertIn("נושא: פרסומת: מבצע", (self.d/"r/message_to_send.txt").read_text(encoding="utf-8"))
        self.assertEqual(self.run_check(c, channel="email"), 1)

    def test_old_hebrew_excel(self):
        self.assertEqual(self.run_check("טלפון;הסכמה;תאריך הסכמה;הוכחה\n500000001;כן;01/06/2026;טופס\n", enc="cp1255"), 0)

    def test_english_and_french_headers(self):
        self.assertEqual(self.run_check("phone,consent,consent_date,proof\n0500000001,yes,01/06/2026,form\n"), 0)
        self.assertEqual(self.run_check("telephone,consentement,date_consentement,preuve\n0500000001,oui,01/06/2026,form\n"), 0)

    def test_xlsx_and_formula(self):
        (self.d/"z.csv").write_bytes(b"PK\x03\x04")
        self.assertEqual(self.run_check(self.d/"z.csv"), 1)
        self.run_check("שם,טלפון,הסכמה,תאריך הסכמה,הוכחה\n=1+1,0500000001,כן,01/06/2026,טופס\n")
        self.assertIn("'=1+1", (self.d/"r/send_list.csv").read_text(encoding="utf-8-sig"))

    def test_example_file(self):
        self.assertEqual(self.run_check(HERE.parent/"assets/contacts_example.csv"), 0)
        self.assertEqual(self.greens(), ["972500000001", "972500000002"])

    def test_phones(self):
        for x in ("050-000-0001", "500000001", "+972 (0)50 0000001", "00972500000001", "972500000001"):
            self.assertEqual(v.phone(x), "972500000001", x)
        for x in ("12345", "9.72E+11", "", "abc"): self.assertIsNone(v.phone(x), x)


if __name__ == "__main__":
    unittest.main()
