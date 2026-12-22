# -*- coding: utf-8 -*-
"""Lancer depuis le dossier du skill : python3 -m unittest discover tests"""
import contextlib, csv, io, sys, tempfile, unittest
from pathlib import Path
ICI = Path(__file__).parent
sys.path.insert(0, str(ICI.parent / "scripts"))
import verifier_envoi as v

BON = "פרסומת\nמבצע\nסטודיו נועה | הרצל 10, חיפה | 050-0000000\nלהסרה השיבו: הסר"

class Tests(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(); self.d = Path(self.t.name)
    def tearDown(self):
        self.t.cleanup()
    def lancer(self, contacts, message=BON, canal="whatsapp", desinscrits=None, code="utf-8", extra=()):
        def f(nom, x):
            if isinstance(x, Path): return str(x)
            (self.d / nom).write_bytes(x.encode(code)); return str(self.d / nom)
        a = ["--contacts", f("c.csv", contacts), "--message", f("m.txt", message), "--canal", canal,
             "--categorie", "קורס ספרות", "--entreprise", "סטודיו נועה", "--adresse", "הרצל 10, חיפה",
             "--contact", "050-0000000", "--date", "2026-12-21", "--sortie", str(self.d / "r"), *extra]
        if desinscrits is not None: a += ["--desinscrits", f("x.csv", desinscrits)]
        self.o, self.e = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(self.o), contextlib.redirect_stderr(self.e):
            return v.main(a)
    def verts(self):
        p = self.d / "r/a_envoyer.csv"
        return [l[-1] for l in list(csv.reader(p.read_text(encoding="utf-8-sig").splitlines()))[1:]] if p.exists() else None

    def test_cas1_normal(self):
        self.assertEqual(self.lancer(ICI/"cas1_contacts.csv", ICI/"cas1_message.txt"), 0)
        self.assertEqual(len(self.verts()), 4)
    def test_cas2_difficile(self):
        self.assertEqual(self.lancer(ICI/"cas2_contacts.csv", ICI/"cas2_message.txt", desinscrits=ICI/"cas2_desinscrits.csv"), 0)
        self.assertEqual(self.verts(), ["972500000011", "972500000021"])
        self.assertIn("8 000 ₪", self.o.getvalue())
        self.assertNotIn("0500000012", self.o.getvalue())
    def test_cas3_donnees_incorrectes(self):
        self.assertEqual(self.lancer(ICI/"cas3_contacts.csv", ICI/"cas3_message.txt"), 2)
        self.assertIsNone(self.verts())
        self.assertEqual(self.lancer(ICI/"cas3_sans_contact.csv"), 1)
        self.assertIn("Aucune colonne", self.e.getvalue())
    def test_ancienne_liste_effacee(self):
        self.lancer(ICI/"cas1_contacts.csv"); self.assertTrue(self.verts())
        self.lancer(ICI/"cas3_sans_contact.csv"); self.assertIsNone(self.verts())
    def test_desinscrit_illisible_bloque(self):
        self.assertEqual(self.lancer(ICI/"cas1_contacts.csv", desinscrits="טלפון\n9.72E+11\n"), 2)
    def test_nouvel_accord_apres_refus_a_verifier(self):
        self.lancer("telephone,consentement,date_consentement,preuve,date_refus\n0500000001,oui,01/06/2026,form,01/02/2026\n")
        self.assertIsNone(self.verts()); self.assertIn("Nouvel accord", self.o.getvalue())
    def test_refus_sur_un_autre_canal(self):
        self.lancer("telephone,email,consentement,date_consentement,preuve\n0500000001,a@b.co,oui,01/06/2026,form\n", desinscrits="email\nA@B.CO\n")
        self.assertIsNone(self.verts())
    def test_sms_sans_mot_pub(self):
        self.assertEqual(self.lancer(ICI/"cas1_contacts.csv", BON.replace("פרסומת\n", ""), "sms"), 0)
        self.assertIn("recommandé", self.o.getvalue())
    def test_email(self):
        c = "email,consentement,date_consentement,preuve\na@b.co,oui,01/06/2026,form\n"
        self.assertEqual(self.lancer(c, canal="email", extra=("--objet", "מבצע")), 0)
        self.assertIn("נושא: פרסומת: מבצע", (self.d/"r/message_a_envoyer.txt").read_text(encoding="utf-8"))
        self.assertEqual(self.lancer(c, canal="email"), 1)
    def test_vieux_excel_hebreu(self):
        self.assertEqual(self.lancer("טלפון;הסכמה;תאריך הסכמה;הוכחה\n500000001;כן;01/06/2026;טופס\n", code="cp1255"), 0)
    def test_xlsx_et_formule(self):
        (self.d/"z.csv").write_bytes(b"PK\x03\x04")
        self.assertEqual(self.lancer(self.d/"z.csv"), 1)
        self.lancer("nom,telephone,consentement,date_consentement,preuve\n=1+1,0500000001,oui,01/06/2026,form\n")
        self.assertIn("'=1+1", (self.d/"r/a_envoyer.csv").read_text(encoding="utf-8-sig"))
    def test_rapport_hebreu(self):
        self.lancer(ICI/"cas1_contacts.csv", extra=("--langue", "he"))
        self.assertIn("אפשר לשלוח", self.o.getvalue())
    def test_telephones(self):
        for x in ("050-000-0001", "500000001", "+972 (0)50 0000001", "00972500000001", "972500000001"):
            self.assertEqual(v.telephone(x), "972500000001", x)
        for x in ("12345", "9.72E+11", "", "abc"): self.assertIsNone(v.telephone(x), x)

if __name__ == "__main__":
    unittest.main()
