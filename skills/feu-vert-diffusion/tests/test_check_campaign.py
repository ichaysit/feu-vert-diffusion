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

    # --- מקרים שבגרסה 1.1.0 קיבלו ירוק בטעות ---
    COLS = ["טלפון", "הסכמה", "תאריך הסכמה", "הוכחה", "מקור", "הסרה", "תגובה אחרונה"]

    def one(self, extra_cols=(), message=GOOD, optouts=None, **k):
        """בודק איש קשר אחד ומחזיר True אם הוא ירוק."""
        row = {"טלפון": "0500000001", "הסכמה": "כן", "תאריך הסכמה": "01/06/2026", "הוכחה": "טופס", **k}
        cols = self.COLS + list(extra_cols)
        b = io.StringIO(); w = csv.writer(b); w.writerow(cols); w.writerow([row.get(c, "") for c in cols])
        self.run_check(b.getvalue(), message, optouts=optouts)
        return bool(self.greens())

    def check_all(self, column, values, green):
        for x in values:
            with self.subTest(column=column, value=x):
                self.assertEqual(self.one(**{column: x}), green)

    def test_optout_replies(self):
        for x in ("לא מעוניין", "לא מעוניינת", "לא מעונין", "לא רוצה", "תורידו אותי", "תמחקו אותי", "די", "תפסיק",
                  "תפסיקי", "הסירי אותי", "אל תשלחו לי", "להסרה", "STOP", "remove me"):
            with self.subTest(x):
                self.assertFalse(self.one(**{"תגובה אחרונה": x}))
                self.assertIn(v.REASONS["opted_out"][1], self.o.getvalue())

    def test_unknown_reply_is_orange(self):
        self.check_all("תגובה אחרונה", ("מי זה?", "עזבו אותי", "מספיק", "👎", "כן אבל לא עכשיו"), False)
        self.assertIn("כתום · " + v.REASONS["reply_to_check"][1], self.o.getvalue())
        self.check_all("תגובה אחרונה", ("תודה!", "👍", "כן, תודה"), True)

    def test_proof_must_be_real(self):
        self.check_all("הוכחה", ("אין", "לא", "-", "?", "אין הוכחה", "לא יודע", "כן"), False)
        self.check_all("הוכחה", ("טופס באתר", "IMG_2034.jpg", "לינק לטופס", "אישור במייל"), True)

    def test_x_is_not_yes(self):
        self.check_all("הסכמה", ("x", "X", "o", "✗"), False)

    def test_bought_or_scraped(self):
        self.check_all("מקור", ("רשימה שקניתי", "קניתי רשימה", "דפי זהב", "גוגל", "פייסבוק", "נלקח מאתר"), False)
        self.check_all("מקור", ("אתר", "קנייה בחנות", "רשימת לקוחות", "טופס לידים בפייסבוק"), True)

    def test_optout_headers(self):
        for h in ("ביקש הסרה", "הסרות", "הסרה?"):
            with self.subTest(h):
                self.assertEqual(self.run_check(f"טלפון,הסכמה,תאריך הסכמה,הוכחה,{h}\n0500000001,כן,01/06/2026,טופס,כן\n"), 2)
        for h in ("להסיר", "חסום", "סטטוס"):
            with self.subTest(h):
                self.assertEqual(self.run_check(f"טלפון,הסכמה,תאריך הסכמה,הוכחה,{h}\n0500000001,כן,01/06/2026,טופס,כן\n"), 1)
                self.assertIn(h, self.e.getvalue())

    def test_unknown_column(self):
        self.assertTrue(self.one(["עיר"], **{"עיר": "חיפה"})); self.assertIn("עיר", self.o.getvalue())
        self.assertFalse(self.one(["הערות"], **{"הערות": "ביקשה: תסירו אותי"}))

    def test_shifted_row(self):
        h = "טלפון,הסכמה,תאריך הסכמה,הוכחה,תגובה אחרונה,מוצר שנרכש\n"
        bad = "0500000001,כן,01/06/2026,טופס, באתר,,הסר\n"
        self.assertEqual(self.run_check(h + bad), 2)
        self.assertEqual(self.run_check(h + bad + "0500000001,כן,01/06/2026,טופס,,\n"), 2)

    def test_unclosed_quote(self):
        h = "טלפון,הסכמה,תאריך הסכמה,הוכחה,הסרה\n"
        self.assertEqual(self.run_check(h + '0500000001,כן,01/06/2026,"טופס,\n0500000001,,,,כן\n'), 1)
        self.assertEqual(self.run_check(h + '0500000001,כן,01/06/2026,"טופס,\n0500000001,,,"x",כן\n'), 1)

    def test_partly_unreadable_optout(self):
        for x in ("טלפון,אימייל\n9.72E+11,a@b.co\n", "9.72E+11,a@b.co\n", "מספר\n9.72E+11\n"):
            with self.subTest(x): self.assertFalse(self.one(optouts=x))
        for x in ("שם,טלפון,תאריך הסרה\nדן,0500000009,03/05/2026\n", "דן,0500000009,03/05/2026\n", "טלפון,אימייל\n"):
            with self.subTest(x): self.assertTrue(self.one(optouts=x))

    def test_channel_limits(self):
        self.assertFalse(self.one(**{"הוכחה": "אישר לקבל מייל בלבד"}))
        for x, green in (("מייל", False), ("וואטסאפ, SMS", True), ("הכול", True)):
            with self.subTest(x): self.assertEqual(self.one(["ערוצים מאושרים"], **{"ערוצים מאושרים": x}), green)

    def test_dates(self):
        self.check_all("תאריך הסכמה", ("01/01/1990", "00/01/1900"), False)
        self.assertTrue(self.one(**{"תאריך הסכמה": "01/06/2015"})); self.assertIn("5 שנים", self.o.getvalue())

    def test_hair_removal_is_not_optout_line(self):
        base = "פרסומת\n{}\nסטודיו נועה | הרצל 10, חיפה | 050-0000000"
        for x, added in (("להסיר שיער? לחצו כאן", True), ("הסרה בלייזר, שלחו הודעה", True), ("הסר דאגה מליבך", True),
                         ("להסרה מרשימת התפוצה לחצו כאן", False), ("להסרה: https://a.co/u", False), ("השב הסר", False)):
            with self.subTest(x):
                self.one(message=base.format(x))
                msg = (self.d/"r/message_to_send.txt").read_text(encoding="utf-8")
                self.assertEqual(msg.rstrip().endswith("\nלהסרה השיבו: הסר"), added)

    def test_more_placeholders(self):
        for x in ("היי ____", "היי %שם%", "היי (שם)", "קישור: XX"):
            with self.subTest(x): self.assertFalse(self.one(message=GOOD + "\n" + x))
        self.assertTrue(self.one(message=GOOD + "\nמידות XXL, 20%-30% הנחה (כולל משלוח)"))

    def test_user_file_in_results_folder_is_kept(self):
        self.assertTrue(self.one()); m = self.d/"r/message_to_send.txt"
        self.assertEqual(self.run_check(HERE/"case1_contacts.csv", m), 1)
        self.assertTrue(m.exists()); self.assertIsNone(self.greens())

    def test_bad_parameter_deletes_old_list(self):
        self.assertTrue(self.one())
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(v.main(["--channel", "fax", "--out", str(self.d/"r")]), 1)
        self.assertIsNone(self.greens())

    def test_phones(self):
        for x in ("050-000-0001", "500000001", "+972 (0)50 0000001", "00972500000001", "972500000001"):
            self.assertEqual(v.phone(x), "972500000001", x)
        for x in ("12345", "9.72E+11", "", "abc"): self.assertIsNone(v.phone(x), x)


if __name__ == "__main__":
    unittest.main()
