#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
אור ירוק לדיוור: בדיקת קמפיין פרסומי לפני השליחה (ישראל).

הבסיס: סעיף 30א לחוק התקשורת (בזק ושידורים), ״חוק הספאם״.
דרוש Python 3.9 ומעלה, בלי שום התקנה. הכול נשאר במחשב: אין גישה לאינטרנט.
הסקריפט אף פעם לא שולח הודעות. זה כלי עזר למניעה, לא ייעוץ משפטי.

דוגמה:
  python3 check_campaign.py --contacts contacts.csv --message message.txt \
    --channel whatsapp --category "קורס ספרות" --business "סטודיו נועה" \
    --address "הרצל 10, חיפה" --contact "050-0000000" --out result

קודי יציאה: 0 = אפשר לשלוח לאנשי הקשר הירוקים
            2 = הבדיקה בוצעה, אבל השליחה חסומה
            1 = קובץ או פרמטר שגוי
"""
import argparse
import csv
import io
import re
import sys
from collections import Counter
from datetime import date, datetime
from pathlib import Path

CAP = 1000  # הפיצוי המרבי להודעה בלי הוכחת נזק: סעיף 30א(י)(1)
GREEN, ORANGE, RED = "ירוק", "כתום", "אדום"

# שמות העמודות המוכרים: עברית, אנגלית וצרפתית
COLUMNS = {
    "name": ["שם", "שם מלא", "שם לקוח", "name", "nom"],
    "phone": ["טלפון", "נייד", "מספר טלפון", "phone", "mobile", "tel", "telephone", "téléphone"],
    "email": ["אימייל", "מייל", 'דוא"ל', "דואל", "email", "e-mail", "mail"],
    "consent": ["הסכמה", "אישור דיוור", "consent", "opt-in", "consentement"],
    "consent_date": ["תאריך הסכמה", "consent_date", "date_consentement"],
    "proof": ["הוכחה", "מקור הסכמה", "proof", "consent_source", "preuve", "source_consentement"],
    "origin": ["מקור", "origin", "source", "origine"],
    "optout": ["הסרה", "הוסר", "unsubscribed", "opt-out", "refus", "desinscrit", "désinscrit"],
    "optout_date": ["תאריך הסרה", "optout_date", "date_refus"],
    "last_reply": ["תגובה אחרונה", "last_reply", "derniere_reponse", "dernière_réponse"],
    "product": ["מוצר שנרכש", "מוצר", "product", "produit_achete", "produit_acheté"],
    "told_ads": ["נמסר על דיוור", "told_ads", "informe_pub", "informé_pub"],
    "optout_offered": ["ניתנה אפשרות סירוב", "optout_offered", "refus_propose", "refus_proposé"],
    "subscription_end": ["סיום מנוי", "subscription_end", "fin_abonnement"],
}
YES = {"כן", "yes", "y", "true", "1", "v", "✓", "x", "oui", "o", "vrai"}
NO = {"לא", "no", "n", "false", "0", "non", "faux"}

# קוד -> (צבע, הסבר)
REASONS = {
    "consent_proven": (GREEN, "הסכמה מפורשת, עם תאריך ועם הוכחה"),
    "existing_customer": (GREEN, "חריג לקוח קיים: שלושת התנאים מתקיימים"),
    "opted_out": (RED, "ביקש/ה להפסיק לקבל הודעות"),
    "subscription_ended": (RED, "המנוי הסתיים: לפי החוק זה כמו בקשת הסרה"),
    "consent_refused": (RED, "לא נתן/ה הסכמה"),
    "collected_number": (RED, "מספר שנאסף מקבוצה, מרשימה קנויה או מאתר, בלי הסכמה"),
    "nothing": (RED, "אין הסכמה רשומה"),
    "other_product": (RED, "לקוח קיים, אבל המבצע על מוצר מסוג אחר"),
    "customer_incomplete": (ORANGE, "קנה/תה, אבל חסר אחד משלושת התנאים של חריג לקוח קיים"),
    "no_proof": (ORANGE, "רשומה הסכמה, אבל אין הוכחה"),
    "no_date": (ORANGE, "רשומה הסכמה, אבל התאריך חסר או לא קריא"),
    "future_date": (ORANGE, "תאריך ההסכמה הוא בעתיד"),
    "group_with_yes": (ORANGE, "רשומה הסכמה, אבל המספר הגיע מקבוצה או מרשימה: צריך הוכחה"),
    "new_consent": (ORANGE, "הסכמה חדשה אחרי בקשת הסרה: לבדוק ידנית"),
    "invalid_contact": (ORANGE, "פרטי הקשר חסרים או לא קריאים"),
    "unclear_value": (ORANGE, "התשובה בעמודת ההסכמה לא ברורה"),
}

INVISIBLE = re.compile("[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")
OPTOUT_WORDS = re.compile(
    r"(?<![א-ת])(?:הסר|הסירו|תסירו|תסיר|הסרה|להסיר|תפסיקו|הפסיקו)(?![א-ת])|לא מעוניי?נ|"
    r"\b(?:stop|unsubscribe|désinscri\w*|desinscri\w*)\b", re.I)
RISKY_ORIGIN = re.compile(r"קבוצ|נאסף|רשימה קנויה|\bgroups?\b|\bgroupe?\b|scrap|bought list|liste achet", re.I)
OPTOUT_LINE = re.compile(r"(?<![א-ת])(?:הסר|הסרה|להסרה|להסיר)(?![א-ת])|unsubscribe", re.I)
PLACEHOLDER = re.compile(r"\[[^\]\n]*\]|\{[^}\n]*\}|<[^>\n]*>|XXX|לינק כאן")

OUT_FILES = ("send_list.csv", "blocked_contacts.csv", "message_to_send.txt", "report.md")


class UserError(Exception):
    """שגיאה שמוסברת למשתמש בשפה פשוטה."""


def clean(v):
    return INVISIBLE.sub("", str(v or "")).replace("\xa0", " ").strip()


def simple(v):
    return re.sub(r"\s+", " ", clean(v)).lower()


def read_text(path):
    p = Path(path)
    if not p.is_file():
        raise UserError(f"הקובץ לא נמצא: {path}")
    raw = p.read_bytes()
    if raw[:2] == b"PK":
        raise UserError(f"{p.name} הוא קובץ Excel. ב-Excel: קובץ > שמירה בשם > CSV UTF-8.")
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        tries = ["utf-16"]
    else:
        tries = ["utf-8-sig", "cp1255"]  # cp1255: הקידוד העברי הישן של Excel
    for enc in tries:
        try:
            text = raw.decode(enc)
            break
        except UnicodeError:
            continue
    else:
        raise UserError(f"לא ניתן לקרוא את הטקסט בקובץ {p.name}. שמרו אותו בקידוד UTF-8.")
    if not text.strip():
        raise UserError(f"הקובץ ריק: {p.name}")
    return text


def read_table(path):
    text = read_text(path)
    first = text.lstrip().splitlines()[0]
    sep = max([",", ";", "\t"], key=first.count)
    return [r for r in csv.reader(io.StringIO(text), delimiter=sep) if any(clean(c) for c in r)]


def phone(v):
    """מספר בפורמט בינלאומי בלי ״+״, או None אם אינו קריא."""
    v = clean(v)
    if not v or re.search(r"[A-Za-zא-ת]", v) or re.search(r"\d\.\d", v):
        return None  # כולל 9.72E+11: Excel כבר מחק את הספרות האחרונות
    intl = v.startswith("+")
    n = re.sub(r"\D", "", v)
    if n.startswith("00"):
        intl, n = True, n[2:]
    if n.startswith("972"):
        n = "0" + n[3:].lstrip("0")
    elif intl:
        return n if 8 <= len(n) <= 15 else None
    elif len(n) == 9 and n[0] == "5":
        n = "0" + n  # Excel מוחק לעיתים קרובות את האפס הראשון
    if re.fullmatch(r"0(?:5\d{8}|7\d{8}|[23489]\d{7})", n):
        return "972" + n[1:]
    return None


def email(v):
    v = simple(v)
    return v if re.fullmatch(r"[^@\s,;]+@[^@\s,;]+\.[^@\s,;.]{2,}", v) else None


def read_date(v):
    """(תאריך, קריא). פורמט ישראלי: יום לפני חודש."""
    v = clean(v).split(" ")[0].split("T")[0]
    if not v:
        return None, True
    for f in ("%d/%m/%Y", "%Y-%m-%d", "%d.%m.%Y", "%d-%m-%Y", "%d/%m/%y", "%d.%m.%y"):
        try:
            return datetime.strptime(v, f).date(), True
        except ValueError:
            pass
    return None, False


def yes_no(v):
    v = simple(v)
    if v in YES:
        return True
    if v in NO:
        return False
    return None


def read_contacts(path):
    rows = read_table(path)
    alias = {a.lower(): c for c, names in COLUMNS.items() for a in names}
    index = {}
    for i, title in enumerate(rows[0]):
        field = alias.get(simple(title)) or alias.get(simple(title).replace(" ", "_"))
        if field and field in index:
            raise UserError(f"שתי עמודות אומרות אותו דבר (״{title}״). השאירו רק אחת.")
        if field:
            index[field] = i
    if "phone" not in index and "email" not in index:
        raise UserError("לא נמצאה עמודת טלפון או אימייל. התחילו מהקובץ assets/contacts_template.csv.")
    if len(rows) < 2:
        raise UserError("בקובץ יש כותרות, אבל אין אף איש קשר.")
    contacts = []
    for num, r in enumerate(rows[1:], start=2):
        c = {k: clean(r[index[k]]) if k in index and index[k] < len(r) else "" for k in COLUMNS}
        c["row"], c["tel"], c["mail"] = num, phone(c["phone"]), email(c["email"])
        contacts.append(c)
    return contacts, index


def read_optouts(path):
    ids, unreadable = set(), 0
    known = {a.lower() for names in COLUMNS.values() for a in names}
    for i, r in enumerate(read_table(path)):
        if i == 0 and any(simple(c) in known for c in r):
            continue  # שורת כותרות
        found = {x for c in r for x in (phone(c), email(c)) if x}
        ids |= found
        unreadable += not found
    return ids, unreadable


def contact_optout(c):
    """(ביקש הסרה, תאריך ההסרה או None)."""
    mark = simple(c["optout"])
    d, _ = read_date(c["optout_date"])
    d2, _ = read_date(c["optout"])
    # מטעמי זהירות: כל ערך בעמודת ההסרה שאינו ״לא״ נחשב בקשת הסרה.
    out = bool(mark and mark not in NO) or bool(c["optout_date"]) or bool(OPTOUT_WORDS.search(c["last_reply"]))
    return out, d or d2


def classify(c, optouts, today, categories):
    ids = [x for x in (c["tel"], c["mail"]) if x]
    d_ok, readable = read_date(c["consent_date"])
    consent = yes_no(c["consent"])
    out_dates = [optouts[i] for i in ids if i in optouts]
    out, d_out = contact_optout(c)
    if out:
        out_dates.append(d_out)
    if out_dates:
        # הסכמה חדשה נחשבת רק אם היא מאוחרת מכל בקשות ההסרה, ואז עדיין לבדיקה ידנית.
        new = consent and c["proof"] and d_ok and d_ok <= today and all(d and d_ok > d for d in out_dates)
        return "new_consent" if new else "opted_out"
    if c["subscription_end"]:
        end, end_ok = read_date(c["subscription_end"])
        if not end_ok:
            return "no_date"
        if end <= today and not (consent and c["proof"] and d_ok and end < d_ok <= today):
            return "subscription_ended"
    if consent is False:
        return "consent_refused"
    if consent is None and c["consent"]:
        return "unclear_value"
    risky = bool(RISKY_ORIGIN.search(c["origin"] + " " + c["proof"]))
    if consent:
        if risky:
            return "group_with_yes"
        if not readable or not d_ok:
            return "no_date"
        if d_ok > today:
            return "future_date"
        return "consent_proven" if c["proof"] else "no_proof"
    if risky:
        return "collected_number"
    if c["product"]:
        # חריג לקוח קיים, סעיף 30א(ג): מוצר דומה + נמסר על הדיוור + ניתנה אפשרות לסרב
        if simple(c["product"]) not in categories:
            return "other_product"
        if yes_no(c["told_ads"]) and yes_no(c["optout_offered"]):
            return "existing_customer"
        return "customer_incomplete"
    return "nothing"


def useful_start(t):
    return re.sub(r"^[^\wא-ת]+", "", clean(t))


def check_message(text, subject, a):
    """רשימה של (קוד, חוסם, הסבר)."""
    issues = []
    body = clean(text)
    strict = a.channel != "sms"
    zone = subject if a.channel == "email" else body
    if not re.match(r"פרסומת(?![א-ת])", useful_start(zone)):
        where = "שורת הנושא" if a.channel == "email" else "ההודעה"
        issues.append(("ad", strict, f"המילה ״פרסומת״ חסרה בתחילת {where}" + ("" if strict else " (מומלץ ב-SMS, לא חובה)")))
    if simple(a.business) not in simple(body):
        issues.append(("name", True, "שם העסק חסר"))
    if strict and simple(a.address) not in simple(body):
        issues.append(("address", True, "כתובת העסק חסרה"))
    if simple(a.contact) not in simple(body):
        issues.append(("contact", True, "פרטי ההתקשרות עם העסק חסרים"))
    if not OPTOUT_LINE.search(body):
        issues.append(("optout", True, "חסרה דרך פשוטה להסרה"))
    if PLACEHOLDER.search(body + " " + subject):
        issues.append(("placeholder", True, "נשאר טקסט זמני שצריך להחליף, כמו [שם] או {קישור}"))
    return issues


def fix(text, subject, issues, a):
    codes = {i[0] for i in issues}
    text = clean(text)
    if "ad" in codes:
        if a.channel == "email":
            subject = "פרסומת: " + subject
        else:
            text = "פרסומת\n" + text
    footer = [v for k, v in (("name", a.business), ("address", a.address), ("contact", a.contact)) if k in codes]
    if footer:
        text += "\n\n" + " | ".join(footer)
    if "optout" in codes:
        text += "\nלהסרה השיבו: הסר"
    return text, subject


def mask(c):
    v = c["tel"] or c["mail"] or c["phone"] or c["email"]
    return "…" + v[-4:] if v else "(ריק)"


def safe(v):
    """מונע מ-Excel להריץ תא כנוסחה."""
    return "'" + v if v[:1] in ("=", "+", "-", "@") else v


def write_csv(path, titles, rows):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(titles)
        w.writerows([[safe(str(x)) for x in r] for r in rows])


def report(results, issues, remaining, warnings, go):
    n = Counter(REASONS[m][0] for _, m in results)
    reasons = Counter(m for _, m in results)
    # פרטי קשר לא קריאים לא יכולים לקבל הודעה, ולכן לא נספרים בסיכון.
    risk = n[ORANGE] + n[RED] - reasons["invalid_contact"]
    lines = ["# דוח בדיקה לפני דיוור", "",
             "**החלטה: " + ("אפשר לשלוח, רק לרשימה הירוקה" if go else "לא לשלוח") + "**", "",
             f"- ירוק (אפשר לשלוח): {n[GREEN]}",
             f"- כתום (לבדוק קודם): {n[ORANGE]}",
             f"- אדום (לא לשלוח): {n[RED]}",
             f"- התקרה החוקית התאורטית אם שולחים גם לכתומים ולאדומים: {risk * CAP:,} ₪",
             "  (עד 1,000 ₪ להודעה. זו תקרה, לא תחזית: בתי המשפט פוסקים לרוב פחות.)", "", "## סיבות", ""]
    lines += [f"- {REASONS[m][0]} · {REASONS[m][1]}: {q}" for m, q in reasons.most_common()]
    lines += ["", "## ההודעה", ""]
    done = "- תוקן: " if go else "- תיקון אוטומטי אפשרי: "
    lines += [done + i[2] for i in issues if i not in remaining] if issues else ["- תקינה בכל מה שנבדק"]
    lines += ["- לתקן: " + i[2] for i in remaining]
    if warnings:
        lines += ["", "## אזהרות", ""] + [f"- {w}" for w in warnings]
    lines += ["", "## אנשי קשר שאינם ירוקים", ""]
    others = [(c, m) for c, m in results if REASONS[m][0] != GREEN]
    lines += [f"- שורה {c['row']} ({mask(c)}): {REASONS[m][1]}" for c, m in others[:50]] or ["- אין"]
    if len(others) > 50:
        lines.append(f"- ועוד {len(others) - 50}: ראו blocked_contacts.csv")
    lines += ["", "כלי עזר למניעה, לא ייעוץ משפטי. במקרה של ספק או תביעה, פנו לעורך/ת דין.", ""]
    return "\n".join(lines)


def arguments(argv):
    p = argparse.ArgumentParser(description="בדיקת קמפיין פרסומי לפני השליחה (ישראל, סעיף 30א). לא שולח הודעות.")
    p.add_argument("--contacts", required=True, help="קובץ CSV של אנשי הקשר")
    p.add_argument("--message", required=True, help="קובץ טקסט עם ההודעה")
    p.add_argument("--channel", required=True, choices=["whatsapp", "sms", "email"], help="ערוץ השליחה")
    p.add_argument("--category", required=True, help="סוג המוצר במבצע; מוצרים דומים מפרידים ב-|")
    p.add_argument("--business", required=True, help="שם העסק")
    p.add_argument("--address", default="", help="כתובת העסק; חובה ב-WhatsApp ובאימייל")
    p.add_argument("--contact", required=True, help="טלפון או אימייל של העסק שיופיע בהודעה")
    p.add_argument("--subject", default="", help="שורת הנושא של האימייל")
    p.add_argument("--optouts", help="קובץ CSV של מי שביקש הסרה")
    p.add_argument("--date", default="", help="יום השליחה, YYYY-MM-DD (ברירת מחדל: היום)")
    p.add_argument("--out", default="result", help="תיקיית התוצאות")
    return p.parse_args(argv)


def run(a):
    for field in ("category", "business", "contact"):
        if not clean(getattr(a, field)):
            raise UserError(f"--{field} ריק.")
    if a.channel != "sms" and not clean(a.address):
        raise UserError("--address חובה ב-WhatsApp ובאימייל.")
    if a.channel == "email" and not clean(a.subject):
        raise UserError("--subject חובה באימייל.")
    today = date.today()
    if a.date:
        try:
            today = datetime.strptime(a.date, "%Y-%m-%d").date()
        except ValueError:
            raise UserError("--date צריך להיות בפורמט YYYY-MM-DD.")

    # קודם כול מוחקים תוצאות של בדיקה קודמת: רשימה ירוקה ישנה מסוכנת.
    folder = Path(a.out)
    folder.mkdir(parents=True, exist_ok=True)
    files = {k: folder / k for k in OUT_FILES}
    for f in files.values():
        if f.exists():
            f.unlink()

    contacts, index = read_contacts(a.contacts)
    text = read_text(a.message)
    key = "mail" if a.channel == "email" else "tel"
    if ("email" if key == "mail" else "phone") not in index:
        raise UserError(f"ערוץ {a.channel} דורש עמודת {'אימייל' if key == 'mail' else 'טלפון'}.")
    warnings = []
    optouts = {}
    unreadable = 0
    if a.optouts:
        ids, unreadable = read_optouts(a.optouts)
        optouts = {i: None for i in ids}
        if unreadable:
            warnings.append(f"{unreadable} שורות לא קריאות ברשימת ההסרות: תקנו אותן. עד אז השליחה חסומה.")
    else:
        warnings.append("לא צורפה רשימת הסרות: בדקו גם בקשות ״הסר״ שהגיעו בשיחות.")
    # בקשת הסרה בשורה אחת חלה על כל השורות של אותו אדם, גם בערוץ אחר.
    for c in contacts:
        out, d = contact_optout(c)
        if out:
            for i in (c["tel"], c["mail"]):
                if i:
                    optouts[i] = max(optouts[i], d) if optouts.get(i) and d else (None if i in optouts else d)

    categories = {simple(x) for x in a.category.split("|") if simple(x)}
    unique, order, duplicates = {}, [], 0
    rank = {RED: 0, ORANGE: 1, GREEN: 2}
    for c in contacts:
        reason = classify(c, optouts, today, categories)
        if not c[key] and REASONS[reason][0] != RED:
            reason = "invalid_contact"
        if not c[key]:
            order.append([c, reason])
        elif c[key] in unique:
            duplicates += 1
            kept = unique[c[key]]
            # שורות סותרות: השורה הזהירה יותר מנצחת.
            if rank[REASONS[reason][0]] < rank[REASONS[kept[1]][0]]:
                kept[0], kept[1] = c, reason
        else:
            unique[c[key]] = [c, reason]
            order.append(unique[c[key]])
    if duplicates:
        warnings.append(f"{duplicates} כפילויות אוחדו: נשמרה השורה הזהירה יותר.")

    issues = check_message(text, a.subject, a)
    fixed, subject = fix(text, a.subject, issues, a)
    remaining = [i for i in check_message(fixed, subject, a) if i[1]]
    greens = [c for c, m in order if REASONS[m][0] == GREEN]
    go = bool(greens) and not remaining and not unreadable

    write_csv(files["blocked_contacts.csv"], ["שורה", "שם", "פרטי קשר", "צבע", "סיבה"],
              [[c["row"], c["name"], c[key] or c["phone"] or c["email"], *REASONS[m]] for c, m in order if REASONS[m][0] != GREEN])
    if go:
        write_csv(files["send_list.csv"], ["שם", "אימייל" if key == "mail" else "טלפון"], [[c["name"], c[key]] for c in greens])
        head = f"נושא: {subject}\n\n" if a.channel == "email" else ""
        files["message_to_send.txt"].write_text(head + fixed + "\n", encoding="utf-8")
    text_report = report(order, issues, remaining, warnings, go)
    files["report.md"].write_text(text_report, encoding="utf-8")
    print(text_report)
    return 0 if go else 2


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")  # כדי שהעברית תוצג נכון גם ב-Windows
    a = arguments(argv)
    try:
        return run(a)
    except UserError as e:
        print(f"שגיאה: {e}", file=sys.stderr)
    except csv.Error as e:
        print(f"שגיאה: קובץ CSV פגום ({e}).", file=sys.stderr)
    except OSError as e:
        print(f"שגיאה: לא ניתן לקרוא או לכתוב קובץ ({e}).", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
