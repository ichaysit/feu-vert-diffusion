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
    "optout": ["הסרה", "הוסר", "הסרות", "ביקש הסרה", "ביקשה הסרה", "בקשת הסרה", "ביקש להסיר", "unsubscribed", "opt-out", "refus", "desinscrit", "désinscrit"],
    "optout_date": ["תאריך הסרה", "optout_date", "date_refus"],
    "last_reply": ["תגובה אחרונה", "last_reply", "derniere_reponse", "dernière_réponse"],
    "product": ["מוצר שנרכש", "מוצר", "product", "produit_achete", "produit_acheté"],
    "told_ads": ["נמסר על דיוור", "told_ads", "informe_pub", "informé_pub"],
    "optout_offered": ["ניתנה אפשרות סירוב", "optout_offered", "refus_propose", "refus_proposé"],
    "subscription_end": ["סיום מנוי", "subscription_end", "fin_abonnement"],
    "channels": ["ערוצים מאושרים", "allowed_channels", "canaux_autorises", "canaux_autorisés"],
}
YES = {"כן", "yes", "y", "true", "1", "v", "✓", "oui", "vrai"}  # בלי "x": הרבה אנשים מסמנים בו ״לא״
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
    "shifted_row": (ORANGE, "בשורה יש יותר תאים מכותרות: כנראה פסיק הזיז את העמודות"),
    "reply_to_check": (ORANGE, "התגובה האחרונה לא מוכרת: לקרוא אותה ולוודא שזו לא בקשת הסרה"),
    "note_to_check": (ORANGE, "בעמודה לא מוכרת כתוב משהו שנראה כמו בקשת הסרה"),
    "other_channel": (ORANGE, "ההסכמה לא מכסה את ערוץ השליחה הזה"),
}

INVISIBLE = re.compile("[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")
OPTOUT_WORDS = re.compile(
    r"(?<![א-ת])(?:הסר|להסרה|הסרה|הסיר[וי]|תסיר[וי]?|להסיר|תפסיק[וי]?|הפסיק[וי]|הפסק|להפסיק|תוריד[וי]?|הוריד[וי]|"
    r"תמחק[וי]?|מחק[וי]|אל תשלח[וי]?|לא לשלוח|די לשלוח|לא רוצה|לא מעוני{1,2}[ןנ][א-ת]*)(?![א-ת])|"
    r"^\W*די+\W*$|\b(?:stop|unsubscribe|remove me|opt.?out|don.?t send|désinscri\w*|desinscri\w*|arr[êe]te[rz]?)\b", re.I)
# תגובות שבוודאות אינן בקשת הסרה. כל תגובה אחרת נשלחת לבדיקה ידנית.
HARMLESS_REPLIES = {"תודה", "תודה רבה", "כן", "כן תודה", "כן אשמח", "אשמח", "אוקיי", "אוקי", "בסדר", "מעולה", "נהדר",
                    "סבבה", "מעוניין", "מעוניינת", "ok", "yes", "thanks", "thank you", "oui", "merci"}
HARMLESS_EMOJI = set("👍❤🙏😊\ufe0f🏻🏼🏽🏾🏿")
# כותרת לא מוכרת שנראית כמו עמודת הסרות: עוצרים, כי התעלמות ממנה מסוכנת.
OPTOUT_HEADER = re.compile(r"הסר|הוסר|הסיר|חסום|חסומ|חסימ|סטטוס|לא לשלוח|הפסק|unsub|opt.?out|block|status|stop|refus|d[ée]sinscri", re.I)
NO_PROOF = re.compile(r"^(?:אין|לא|בלי|ללא|חסר|חסרה|none|no|not|n/a|unknown|missing|aucune?|sans|pas|non)(?!\w)", re.I)
RISKY_ORIGIN = re.compile(
    r"קבוצ|נאסף|נאספ|נלקח|(?:רשימ|מאגר)\S*\s+(?:ש?קני|ש?קנוי|ש?נקנ|ש?נרכש)|(?:קניתי|קנינו|רכשתי|רכשנו)\s+(?:רשימ|מאגר)|"
    r"דפי זהב|\bgroups?\b|\bgroupe?\b|scrap|bought|purchased list|liste achet", re.I)
RISKY_ALONE = {"פייסבוק", "גוגל", "אינסטגרם", "לינקדאין", "אינטרנט", "facebook", "google", "instagram", "linkedin", "internet"}
CHANNEL_WORDS = {"whatsapp": r"וו?א?טסאפ|whats?app", "sms": r"sms|סמס|מסרון", "email": r"מייל|דוא|דואל|e-?mail"}
ONLY = re.compile(r"(?<![א-ת])(?:בלבד|רק)(?![א-ת])|\b(?:only|seulement|uniquement)\b", re.I)
# משפט הסרה אמיתי, ולא ״להסיר שיער״: מילת הסרה יחד עם הוראה מה לעשות.
OPTOUT_LINE = re.compile(
    r"(?<![א-ת])(?:להסרה|הסרה|להסיר אותי)(?:\s+מ(?:רשימת\s+)?[א-ת]+(?:\s+התפוצה)?)?\s*[:,\-–]?\s*(?:נא |אנא |יש )?"
    r"(?:השיב[וי]|השב|להשיב|שלח[וי]?|לשלוח|לחצ[וי]|לחץ|ללחוץ|כתב[וי]|כתוב|https?://|\S+@)|"
    r"(?:השיב[וי]|השב|להשיב|שלח[וי]?|לשלוח|כתב[וי]|כתוב)[^\n]{0,12}?(?<![א-ת])הסר(?![א-ת])|"
    r"(?:לחצ[וי]|לחץ)\s+(?:כאן\s+)?להסרה(?![א-ת])|unsubscribe", re.I)
PLACEHOLDER = re.compile(
    r"\[[^\]\n]*\]|\{[^}\n]*\}|<[^>\n]*>|(?<![A-Za-z])X{2,}(?![A-Za-z])|_{3,}|%[A-Za-zא-ת_]+%|\((?:שם|קישור|לינק|name|link)\)|לינק כאן")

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
    # strict: גרש כפול שלא נסגר בולע את השורות הבאות, כולל בקשות הסרה.
    rows = [r for r in csv.reader(io.StringIO(text), delimiter=sep, strict=True) if any(clean(c) for c in r)]
    if any("\n" in c and sep in c for r in rows for c in r):
        raise UserError(f"בקובץ {Path(path).name} יש מירכאות (\") שלא נסגרו, ושורות נבלעו. מחקו את המירכאות והריצו שוב.")
    return rows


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


def has_proof(c):
    """תיאור אמיתי של הוכחה. ״אין״, ״לא״, ״?״ או ״כן״ אינם הוכחה."""
    v = simple(c["proof"])
    return len(re.findall(r"[^\W_]", v)) >= 2 and yes_no(v) is None and not NO_PROOF.search(v)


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
    index, unknown = {}, {}
    for i, title in enumerate(rows[0]):
        t = simple(title).strip(" ?:*!")
        field = alias.get(t) or alias.get(t.replace(" ", "_"))
        if not field and OPTOUT_HEADER.search(t):
            raise UserError(f"העמודה ״{clean(title)}״ נראית כמו רשימת הסרות, אבל שמה לא מוכר. "
                            "שנו את הכותרת ל-״הסרה״ (״כן״ = ביקש הסרה), או מחקו את העמודה אם אינה קשורה.")
        if field and field in index:
            raise UserError(f"שתי עמודות אומרות אותו דבר (״{title}״). השאירו רק אחת.")
        if field:
            index[field] = i
        elif t:
            unknown[i] = clean(title)
    if "phone" not in index and "email" not in index:
        raise UserError("לא נמצאה עמודת טלפון או אימייל. התחילו מהקובץ assets/contacts_template.csv.")
    if len(rows) < 2:
        raise UserError("בקובץ יש כותרות, אבל אין אף איש קשר.")
    contacts = []
    for num, r in enumerate(rows[1:], start=2):
        c = {k: clean(r[index[k]]) if k in index and index[k] < len(r) else "" for k in COLUMNS}
        c["row"], c["tel"], c["mail"] = num, phone(c["phone"]), email(c["email"])
        c["shifted"] = len(r) > len(rows[0])
        # בשורה שזזה, בקשת ההסרה יכולה להיות בכל תא.
        rest = r if c["shifted"] else [r[i] for i in range(len(r)) if i in unknown]
        c["note"] = any(OPTOUT_WORDS.search(clean(x)) for x in rest)
        contacts.append(c)
    return contacts, index, list(unknown.values())


def read_optouts(path):
    """(מזהים, מספר השורות שיש בהן פרט קשר לא קריא)."""
    ids, unreadable, checks = set(), 0, {}
    known = {a.lower() for names in COLUMNS.values() for a in names}
    for i, r in enumerate(read_table(path)):
        titles = [simple(c).strip(" ?:*!") for c in r]
        if i == 0 and any(t in known for t in titles):
            checks = {n: f for n, t in enumerate(titles) for k, f in (("phone", phone), ("email", email)) if t in COLUMNS[k]}
            continue  # שורת כותרות
        found = {x for c in r for x in (phone(c), email(c)) if x}
        ids |= found
        # טלפון פגום ליד אימייל תקין עדיין חוסם: האדם הזה עלול לקבל הודעה.
        if checks:
            bad = any(clean(r[n]) and not f(r[n]) for n, f in checks.items() if n < len(r))
        else:
            bad = any((re.search(r"@|\de\+|\d{7}", re.sub(r"[\s\-().]", "", simple(c))))
                      and not (phone(c) or email(c) or read_date(c)[0]) for c in r)
        unreadable += bool(bad or not found)
    return ids, unreadable


def contact_optout(c):
    """(ביקש הסרה, תאריך ההסרה או None)."""
    mark = simple(c["optout"])
    d, _ = read_date(c["optout_date"])
    d2, _ = read_date(c["optout"])
    # מטעמי זהירות: כל ערך בעמודת ההסרה שאינו ״לא״ נחשב בקשת הסרה.
    out = bool(mark and mark not in NO) or bool(c["optout_date"]) or bool(OPTOUT_WORDS.search(c["last_reply"]))
    return out, d or d2


def base_reason(c, optouts, today, categories):
    ids = [x for x in (c["tel"], c["mail"]) if x]
    d_ok, readable = read_date(c["consent_date"])
    consent = yes_no(c["consent"])
    out_dates = [optouts[i] for i in ids if i in optouts]
    out, d_out = contact_optout(c)
    if out:
        out_dates.append(d_out)
    if out_dates:
        # הסכמה חדשה נחשבת רק אם היא מאוחרת מכל בקשות ההסרה, ואז עדיין לבדיקה ידנית.
        new = consent and has_proof(c) and d_ok and d_ok <= today and all(d and d_ok > d for d in out_dates)
        return "new_consent" if new else "opted_out"
    if c["subscription_end"]:
        end, end_ok = read_date(c["subscription_end"])
        if not end_ok:
            return "no_date"
        if end <= today and not (consent and has_proof(c) and d_ok and end < d_ok <= today):
            return "subscription_ended"
    if consent is False:
        return "consent_refused"
    if consent is None and c["consent"]:
        return "unclear_value"
    risky = bool(RISKY_ORIGIN.search(c["origin"] + " " + c["proof"])) or simple(c["origin"]) in RISKY_ALONE
    if consent:
        if risky:
            return "group_with_yes"
        if not readable or not d_ok or d_ok.year < 2000:
            return "no_date"  # לפני שנת 2000: כמעט תמיד טעות הקלדה או תאריך פגום של Excel
        if d_ok > today:
            return "future_date"
        return "consent_proven" if has_proof(c) else "no_proof"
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


def channel_allowed(c, channel):
    listed = c["channels"]
    if listed:
        return bool(re.search(CHANNEL_WORDS[channel] + r"|^(?:הכול|הכל|כולם|all|tous)$", listed, re.I))
    text = c["proof"] + " " + c["origin"]
    named = {k for k, words in CHANNEL_WORDS.items() if re.search(words, text, re.I)}
    return not (ONLY.search(text) and named and channel not in named)


def harmless(reply):
    words = simple(re.sub(r"[^\w\s]", " ", reply))
    if words:
        return words in HARMLESS_REPLIES
    return set(clean(reply)) <= HARMLESS_EMOJI | set(" .!")


def classify(c, optouts, today, categories, channel):
    reason = base_reason(c, optouts, today, categories)
    if REASONS[reason][0] != GREEN:
        return reason
    # ירוק נשאר ירוק רק אם אין בשורה שום סימן שמעורר ספק.
    if c["shifted"]:
        return "shifted_row"
    if c["last_reply"] and not harmless(c["last_reply"]):
        return "reply_to_check"
    if c["note"]:
        return "note_to_check"
    if not channel_allowed(c, channel):
        return "other_channel"
    return reason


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


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise UserError(f"פרמטר חסר או שגוי: {message}")  # קוד 1, ולא 2 ששמור ל״השליחה חסומה״


def clear_results(argv):
    """מוחק תוצאות של בדיקה קודמת לפני כל דבר אחר: רשימה ירוקה ישנה מסוכנת."""
    p = Parser(add_help=False, allow_abbrev=False)
    p.add_argument("--out", default="result")
    for name in ("--contacts", "--message", "--optouts"):
        p.add_argument(name)
    a, _ = p.parse_known_args(argv)
    inputs = {Path(x).resolve() for x in (a.contacts, a.message, a.optouts) if x}
    clash = ""
    for name in OUT_FILES:
        f = Path(a.out) / name
        if f.resolve() in inputs:
            clash = name  # קובץ של המשתמש: לא נוגעים בו
        elif f.is_file():
            f.unlink()
    if clash:
        raise UserError(f"הקובץ {clash} נמצא בתיקיית התוצאות. העתיקו אותו לתיקייה אחרת והריצו שוב.")


def arguments(argv):
    p = Parser(allow_abbrev=False, description="בדיקת קמפיין פרסומי לפני השליחה (ישראל, סעיף 30א). לא שולח הודעות.")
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

    folder = Path(a.out)
    folder.mkdir(parents=True, exist_ok=True)
    files = {k: folder / k for k in OUT_FILES}

    contacts, index, unknown = read_contacts(a.contacts)
    text = read_text(a.message)
    key = "mail" if a.channel == "email" else "tel"
    if ("email" if key == "mail" else "phone") not in index:
        raise UserError(f"ערוץ {a.channel} דורש עמודת {'אימייל' if key == 'mail' else 'טלפון'}.")
    warnings = []
    if unknown:
        warnings.append("עמודות שלא נבדקו כי שמן לא מוכר: " + ", ".join(unknown) + ". ודאו שאין בהן בקשות הסרה.")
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
        out = out or (c["shifted"] and c["note"])
        if out:
            if not (c["tel"] or c["mail"]):
                warnings.append(f"שורה {c['row']}: ביקש/ה הסרה, אבל פרטי הקשר לא קריאים. ודאו שהאדם לא מופיע בשורה אחרת.")
            for i in (c["tel"], c["mail"]):
                if i:
                    optouts[i] = max(optouts[i], d) if optouts.get(i) and d else (None if i in optouts else d)

    categories = {simple(x) for x in a.category.split("|") if simple(x)}
    unique, order, duplicates = {}, [], 0
    rank = {RED: 0, ORANGE: 1, GREEN: 2}
    for c in contacts:
        reason = classify(c, optouts, today, categories, a.channel)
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
    customers = sum(m == "existing_customer" for _, m in order)
    if customers:
        warnings.append(f"{customers} ירוקים לפי חריג לקוח קיים, על סמך מה שנרשם בקובץ בלבד. שמרו תיעוד לשלושת התנאים.")
    old = sum(m == "consent_proven" and (today - read_date(c["consent_date"])[0]).days > 5 * 365 for c, m in order)
    if old:
        warnings.append(f"{old} ירוקים עם הסכמה בת יותר מ-5 שנים: כדאי לוודא שהיא עדיין רלוונטית.")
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
    argv = sys.argv[1:] if argv is None else argv
    try:
        if not {"-h", "--help"} & set(argv):
            clear_results(argv)
        return run(arguments(argv))
    except UserError as e:
        print(f"שגיאה: {e}", file=sys.stderr)
    except csv.Error as e:
        print(f"שגיאה: קובץ CSV פגום ({e}).", file=sys.stderr)
    except OSError as e:
        print(f"שגיאה: לא ניתן לקרוא או לכתוב קובץ ({e}).", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
