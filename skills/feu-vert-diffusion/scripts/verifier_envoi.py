#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Feu vert diffusion : contrôle une campagne promotionnelle AVANT l'envoi (Israël).

Base : article 30א de la loi israélienne sur les communications (« loi anti-spam »).
Python 3.9 ou plus, aucune installation. Tout reste sur l'ordinateur : aucun accès internet.
Le script n'envoie JAMAIS de message. C'est une aide à la prévention, pas un avis juridique.

Exemple :
  python3 verifier_envoi.py --contacts contacts.csv --message message.txt \
    --canal whatsapp --categorie "קורס ספרות" --entreprise "סטודיו נועה" \
    --adresse "הרצל 10, חיפה" --contact "050-0000000" --sortie resultat

Codes de sortie : 0 = envoi possible pour les contacts verts
                  2 = contrôle fait, mais envoi bloqué
                  1 = fichier ou paramètre incorrect
"""
import argparse
import csv
import io
import re
import sys
from collections import Counter
from datetime import date, datetime
from pathlib import Path

PLAFOND = 1000  # maximum légal par message, sans preuve de dommage : art. 30א(י)(1)
VERT, ORANGE, ROUGE = "VERT", "ORANGE", "ROUGE"

COLONNES = {
    "nom": ["nom", "name", "שם", "שם מלא", "שם לקוח"],
    "telephone": ["telephone", "téléphone", "tel", "phone", "mobile", "טלפון", "נייד", "מספר טלפון"],
    "email": ["email", "e-mail", "mail", "אימייל", "מייל", 'דוא"ל', "דואל"],
    "consentement": ["consentement", "consent", "opt-in", "הסכמה", "אישור דיוור"],
    "date_consentement": ["date_consentement", "consent_date", "תאריך הסכמה"],
    "preuve": ["preuve", "source_consentement", "consent_source", "proof", "הוכחה", "מקור הסכמה"],
    "origine": ["origine", "source", "מקור"],
    "refus": ["refus", "desinscrit", "désinscrit", "unsubscribed", "opt-out", "הסרה", "הוסר"],
    "date_refus": ["date_refus", "optout_date", "תאריך הסרה"],
    "derniere_reponse": ["derniere_reponse", "dernière_réponse", "last_reply", "תגובה אחרונה"],
    "produit_achete": ["produit_achete", "produit_acheté", "product", "מוצר", "מוצר שנרכש"],
    "informe_pub": ["informe_pub", "informé_pub", "told_ads", "נמסר על דיוור"],
    "refus_propose": ["refus_propose", "refus_proposé", "optout_offered", "ניתנה אפשרות סירוב"],
    "fin_abonnement": ["fin_abonnement", "subscription_end", "סיום מנוי"],
}
OUI = {"oui", "o", "yes", "y", "true", "vrai", "1", "כן", "v", "✓", "x"}
NON = {"non", "n", "no", "false", "faux", "0", "לא"}

# code -> (couleur, français, hébreu)
MOTIFS = {
    "consentement_prouve": (VERT, "Accord explicite, daté et prouvé", "הסכמה מפורשת, מתוארכת ומתועדת"),
    "client_existant": (VERT, "Exception client existant : les 3 conditions sont remplies", "חריג לקוח קיים: שלושת התנאים מתקיימים"),
    "refus": (ROUGE, "A demandé l'arrêt des messages", "ביקש/ה הסרה"),
    "abonnement_fini": (ROUGE, "Abonnement terminé : la loi le traite comme un refus", "המנוי הסתיים: לפי החוק כמו הודעת סירוב"),
    "consentement_refuse": (ROUGE, "N'a pas donné son accord", "לא נתן/ה הסכמה"),
    "numero_collecte": (ROUGE, "Numéro collecté (groupe, liste achetée, scraping), sans accord", "מספר שנאסף מקבוצה או מרשימה, ללא הסכמה"),
    "rien": (ROUGE, "Aucun accord enregistré", "אין הסכמה רשומה"),
    "autre_produit": (ROUGE, "Client existant, mais la promo porte sur un autre type de produit", "לקוח קיים, אבל הפרסומת למוצר מסוג אחר"),
    "client_incomplet": (ORANGE, "A acheté, mais une des 3 conditions de l'exception manque", "רכש/ה, אך חסר תנאי בחריג לקוח קיים"),
    "preuve_absente": (ORANGE, "Accord noté, mais sans preuve", "רשומה הסכמה, אך אין הוכחה"),
    "date_absente": (ORANGE, "Accord noté, mais date absente ou illisible", "רשומה הסכמה, אך התאריך חסר או לא קריא"),
    "date_future": (ORANGE, "Date d'accord dans le futur", "תאריך ההסכמה בעתיד"),
    "groupe_avec_oui": (ORANGE, "Accord noté, mais le numéro vient d'un groupe ou d'une liste : à prouver", "רשומה הסכמה, אך המספר מקבוצה או מרשימה: יש לאמת"),
    "nouvel_accord": (ORANGE, "Nouvel accord après un refus : à vérifier à la main", "הסכמה חדשה אחרי הסרה: יש לבדוק ידנית"),
    "coordonnee_invalide": (ORANGE, "Coordonnée absente ou illisible", "פרטי קשר חסרים או לא תקינים"),
    "valeur_inconnue": (ORANGE, "Réponse de consentement incompréhensible", "ערך ההסכמה אינו ברור"),
}

INVISIBLES = re.compile("[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")
MOTS_REFUS = re.compile(
    r"(?<![א-ת])(?:הסר|הסירו|תסירו|תסיר|הסרה|להסיר|תפסיקו|הפסיקו)(?![א-ת])|לא מעוניי?נ|"
    r"\b(?:stop|unsubscribe|désinscri\w*|desinscri\w*)\b", re.I)
ORIGINE_RISQUE = re.compile(r"קבוצ|נאסף|רשימה קנויה|\bgroupe?\b|scrap|liste achet|bought list", re.I)
SORTIE_OK = re.compile(r"(?<![א-ת])(?:הסר|הסרה|להסרה|להסיר)(?![א-ת])|unsubscribe|désinscription", re.I)
A_REMPLIR = re.compile(r"\[[^\]\n]*\]|\{[^}\n]*\}|<[^>\n]*>|XXX|לינק כאן")


class ErreurUtilisateur(Exception):
    """Erreur expliquée en langage simple."""


def propre(v):
    return INVISIBLES.sub("", str(v or "")).replace("\xa0", " ").strip()


def simple(v):
    return re.sub(r"\s+", " ", propre(v)).lower()


def lire_texte(chemin):
    p = Path(chemin)
    if not p.is_file():
        raise ErreurUtilisateur(f"Fichier introuvable : {chemin}")
    brut = p.read_bytes()
    if brut[:2] == b"PK":
        raise ErreurUtilisateur(f"{p.name} est un fichier Excel. Dans Excel : Fichier > Enregistrer sous > CSV UTF-8.")
    if brut[:2] in (b"\xff\xfe", b"\xfe\xff"):
        essais = ["utf-16"]
    else:
        essais = ["utf-8-sig", "cp1255"]  # cp1255 : ancien format hébreu d'Excel
    for code in essais:
        try:
            texte = brut.decode(code)
            break
        except UnicodeError:
            continue
    else:
        raise ErreurUtilisateur(f"Texte illisible : {p.name}. Enregistre-le en UTF-8.")
    if not texte.strip():
        raise ErreurUtilisateur(f"Fichier vide : {p.name}")
    return texte


def lire_table(chemin):
    texte = lire_texte(chemin)
    premiere = texte.lstrip().splitlines()[0]
    sep = max([",", ";", "\t"], key=premiere.count)
    return [l for l in csv.reader(io.StringIO(texte), delimiter=sep) if any(propre(c) for c in l)]


def telephone(v):
    """Numéro au format international sans « + », ou None s'il est illisible."""
    v = propre(v)
    if not v or re.search(r"[A-Za-zא-ת]", v) or re.search(r"\d\.\d", v):
        return None  # comprend 9,72E+11 : Excel a déjà détruit les derniers chiffres
    inter = v.startswith("+")
    n = re.sub(r"\D", "", v)
    if n.startswith("00"):
        inter, n = True, n[2:]
    if n.startswith("972"):
        n = "0" + n[3:].lstrip("0")
    elif inter:
        return n if 8 <= len(n) <= 15 else None
    elif len(n) == 9 and n[0] == "5":
        n = "0" + n  # Excel supprime souvent le premier zéro
    if re.fullmatch(r"0(?:5\d{8}|7\d{8}|[23489]\d{7})", n):
        return "972" + n[1:]
    return None


def email(v):
    v = simple(v)
    return v if re.fullmatch(r"[^@\s,;]+@[^@\s,;]+\.[^@\s,;.]{2,}", v) else None


def lire_date(v):
    """(date, lisible). Format israélien : jour avant mois."""
    v = propre(v).split(" ")[0].split("T")[0]
    if not v:
        return None, True
    for f in ("%d/%m/%Y", "%Y-%m-%d", "%d.%m.%Y", "%d-%m-%Y", "%d/%m/%y", "%d.%m.%y"):
        try:
            return datetime.strptime(v, f).date(), True
        except ValueError:
            pass
    return None, False


def oui_non(v):
    v = simple(v)
    if v in OUI:
        return True
    if v in NON:
        return False
    return None


def lire_contacts(chemin):
    lignes = lire_table(chemin)
    alias = {a.lower(): c for c, noms in COLONNES.items() for a in noms}
    index = {}
    for i, titre in enumerate(lignes[0]):
        champ = alias.get(simple(titre)) or alias.get(simple(titre).replace(" ", "_"))
        if champ and champ in index:
            raise ErreurUtilisateur(f"Deux colonnes veulent dire « {champ} ». Gardes-en une seule.")
        if champ:
            index[champ] = i
    if "telephone" not in index and "email" not in index:
        raise ErreurUtilisateur("Aucune colonne telephone ou email trouvée. Pars du fichier modele_contacts.csv.")
    if len(lignes) < 2:
        raise ErreurUtilisateur("Le fichier contient les titres, mais aucun contact.")
    contacts = []
    for num, l in enumerate(lignes[1:], start=2):
        c = {k: propre(l[index[k]]) if k in index and index[k] < len(l) else "" for k in COLONNES}
        c["ligne"], c["tel"], c["mel"] = num, telephone(c["telephone"]), email(c["email"])
        contacts.append(c)
    return contacts, index


def lire_desinscrits(chemin):
    ids, illisibles = set(), 0
    connus = {a.lower() for noms in COLONNES.values() for a in noms}
    for i, l in enumerate(lire_table(chemin)):
        if i == 0 and any(simple(c) in connus for c in l):
            continue
        trouves = {x for c in l for x in (telephone(c), email(c)) if x}
        ids |= trouves
        illisibles += not trouves
    return ids, illisibles


def refus_du_contact(c):
    """(a refusé, date du refus ou None)."""
    marque = simple(c["refus"])
    d, _ = lire_date(c["date_refus"])
    d2, _ = lire_date(c["refus"])
    # Toute valeur autre que « non » dans la colonne refus compte comme un refus, par prudence.
    refuse = bool(marque and marque not in NON) or bool(c["date_refus"]) or bool(MOTS_REFUS.search(c["derniere_reponse"]))
    return refuse, d or d2


def classer(c, refus, jour, categories):
    ids = [x for x in (c["tel"], c["mel"]) if x]
    d_ok, lisible = lire_date(c["date_consentement"])
    accord = oui_non(c["consentement"])
    dates_refus = [refus[i] for i in ids if i in refus]
    r, d_r = refus_du_contact(c)
    if r:
        dates_refus.append(d_r)
    if dates_refus:
        nouveau = accord and c["preuve"] and d_ok and d_ok <= jour and all(d and d_ok > d for d in dates_refus)
        return "nouvel_accord" if nouveau else "refus"
    if c["fin_abonnement"]:
        fin, fin_ok = lire_date(c["fin_abonnement"])
        if not fin_ok:
            return "date_absente"
        if fin <= jour and not (accord and c["preuve"] and d_ok and fin < d_ok <= jour):
            return "abonnement_fini"
    if accord is False:
        return "consentement_refuse"
    if accord is None and c["consentement"]:
        return "valeur_inconnue"
    risque = bool(ORIGINE_RISQUE.search(c["origine"] + " " + c["preuve"]))
    if accord:
        if risque:
            return "groupe_avec_oui"
        if not lisible or not d_ok:
            return "date_absente"
        if d_ok > jour:
            return "date_future"
        return "consentement_prouve" if c["preuve"] else "preuve_absente"
    if risque:
        return "numero_collecte"
    if c["produit_achete"]:
        if simple(c["produit_achete"]) not in categories:
            return "autre_produit"
        if oui_non(c["informe_pub"]) and oui_non(c["refus_propose"]):
            return "client_existant"
        return "client_incomplet"
    return "rien"


def debut_utile(t):
    return re.sub(r"^[^\wא-ת]+", "", propre(t))


def controler_message(texte, objet, a):
    """Liste de (code, bloquant, français, hébreu)."""
    pb = []
    corps = propre(texte)
    strict = a.canal != "sms"
    zone = objet if a.canal == "email" else corps
    if not re.match(r"פרסומת(?![א-ת])", debut_utile(zone)):
        lieu = "de l'objet" if a.canal == "email" else "du message"
        pb.append(("pub", strict, f"Le mot « פרסומת » manque au début {lieu}" + ("" if strict else " (recommandé pour un SMS)"),
                   "המילה ״פרסומת״ חסרה בהתחלה" + ("" if strict else " (מומלץ ב-SMS)")))
    if simple(a.entreprise) not in simple(corps):
        pb.append(("nom", True, "Le nom de l'entreprise manque", "שם העסק חסר"))
    if strict and simple(a.adresse) not in simple(corps):
        pb.append(("adresse", True, "L'adresse de l'entreprise manque", "כתובת העסק חסרה"))
    if simple(a.contact) not in simple(corps):
        pb.append(("contact", True, "Le moyen de contact manque", "דרך יצירת הקשר חסרה"))
    if not SORTIE_OK.search(corps):
        pb.append(("sortie", True, "Aucune phrase simple pour se désinscrire", "חסרה דרך פשוטה להסרה"))
    if A_REMPLIR.search(corps + " " + objet):
        pb.append(("trou", True, "Il reste un texte à remplacer, comme [nom] ou {lien}", "נשאר טקסט זמני שלא הוחלף"))
    return pb


def corriger(texte, objet, pb, a):
    codes = {p[0] for p in pb}
    texte = propre(texte)
    if "pub" in codes:
        if a.canal == "email":
            objet = "פרסומת: " + objet
        else:
            texte = "פרסומת\n" + texte
    pied = [v for k, v in (("nom", a.entreprise), ("adresse", a.adresse), ("contact", a.contact)) if k in codes]
    if pied:
        texte += "\n\n" + " | ".join(pied)
    if "sortie" in codes:
        texte += "\nלהסרה השיבו: הסר"
    return texte, objet


def masque(c):
    v = c["tel"] or c["mel"] or c["telephone"] or c["email"]
    return "…" + v[-4:] if v else "(vide)"


def sur(v):
    """Évite qu'Excel exécute une cellule comme une formule."""
    return "'" + v if v[:1] in ("=", "+", "-", "@") else v


def ecrire_csv(chemin, titres, lignes):
    with open(chemin, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(titres)
        w.writerows([[sur(str(x)) for x in l] for l in lignes])


def rapport(a, res, pb, reste, avert, feu, he):
    n = Counter(MOTIFS[m][0] for _, m in res)
    motifs = Counter(m for _, m in res)
    k = 2 if he else 1
    # Une coordonnée illisible ne peut pas recevoir de message : elle ne compte pas dans le risque.
    risque = n[ORANGE] + n[ROUGE] - motifs["coordonnee_invalide"]
    if he:
        l = ["# דוח בדיקה לפני דיוור", "", "**החלטה: " + ("אפשר לשלוח לרשימה הירוקה בלבד" if feu else "לא לשלוח") + "**", "",
             f"- ירוק (אפשר לשלוח): {n[VERT]}", f"- כתום (לבדוק קודם): {n[ORANGE]}", f"- אדום (לא לשלוח): {n[ROUGE]}",
             f"- תקרה חוקית תאורטית אם שולחים גם לכתום ולאדום: {risque * PLAFOND:,} ₪",
             "  (עד 1,000 ₪ להודעה. זו תקרה, לא תחזית: בתי המשפט פוסקים לרוב פחות.)", "", "## סיבות", ""]
    else:
        l = ["# Rapport avant envoi", "", "**Décision : " + ("ENVOI POSSIBLE, à la liste verte seulement" if feu else "NE PAS ENVOYER") + "**", "",
             f"- Vert (envoi possible) : {n[VERT]}", f"- Orange (à vérifier avant) : {n[ORANGE]}", f"- Rouge (ne pas envoyer) : {n[ROUGE]}",
             f"- Plafond légal théorique si tu envoyais aussi aux oranges et aux rouges : {risque * PLAFOND:,} ₪".replace(",", " "),
             "  (1 000 ₪ maximum par message. C'est un plafond, pas une prévision : les tribunaux accordent souvent moins.)", "", "## Raisons", ""]
    l += [f"- {MOTIFS[m][0]} · {MOTIFS[m][k]} : {q}" for m, q in motifs.most_common()]
    l += ["", "## ההודעה" if he else "## Message", ""]
    fait = ("- תוקן: " if he else "- Corrigé : ") if feu else ("- תיקון אוטומטי אפשרי: " if he else "- Correction automatique possible : ")
    l += [fait + p[k + 1] for p in pb if p not in reste] if pb else ["- תקין" if he else "- Conforme aux points contrôlés"]
    l += [("- לתקן: " if he else "- À corriger : ") + p[k + 1] for p in reste]
    if avert:
        l += ["", "## אזהרות" if he else "## Avertissements", ""] + [f"- {x[1 if he else 0]}" for x in avert]
    l += ["", "## לא ירוקים" if he else "## Contacts non verts", ""]
    autres = [(c, m) for c, m in res if MOTIFS[m][0] != VERT]
    l += [f"- {'שורה' if he else 'Ligne'} {c['ligne']} ({masque(c)}) : {MOTIFS[m][k]}" for c, m in autres[:50]] or ["- אין" if he else "- Aucun"]
    if len(autres) > 50:
        l.append(f"- +{len(autres) - 50} : contacts_bloques.csv")
    l += ["", "כלי עזר למניעה, לא ייעוץ משפטי." if he else "Aide à la prévention, pas un avis juridique. En cas de doute ou de plainte, consulte un avocat.", ""]
    return "\n".join(l)


def arguments(argv):
    p = argparse.ArgumentParser(description="Contrôle une campagne promo avant l'envoi (Israël, art. 30א).")
    p.add_argument("--contacts", required=True, help="CSV des contacts")
    p.add_argument("--message", required=True, help="fichier texte du message")
    p.add_argument("--canal", required=True, choices=["whatsapp", "sms", "email"])
    p.add_argument("--categorie", required=True, help="type de produit de la promo ; séparer les équivalents par |")
    p.add_argument("--entreprise", required=True)
    p.add_argument("--adresse", default="", help="obligatoire pour whatsapp et email")
    p.add_argument("--contact", required=True, help="téléphone ou e-mail affiché aux clients")
    p.add_argument("--objet", default="", help="objet de l'e-mail")
    p.add_argument("--desinscrits", help="CSV des personnes qui ont demandé l'arrêt")
    p.add_argument("--date", default="", help="jour d'envoi, AAAA-MM-JJ (défaut : aujourd'hui)")
    p.add_argument("--langue", choices=["fr", "he"], default="fr")
    p.add_argument("--sortie", default="resultat")
    return p.parse_args(argv)


def executer(a):
    for champ in ("categorie", "entreprise", "contact"):
        if not propre(getattr(a, champ)):
            raise ErreurUtilisateur(f"--{champ} est vide.")
    if a.canal != "sms" and not propre(a.adresse):
        raise ErreurUtilisateur("--adresse est obligatoire pour WhatsApp et e-mail.")
    if a.canal == "email" and not propre(a.objet):
        raise ErreurUtilisateur("--objet est obligatoire pour un e-mail.")
    jour = date.today()
    if a.date:
        try:
            jour = datetime.strptime(a.date, "%Y-%m-%d").date()
        except ValueError:
            raise ErreurUtilisateur("--date doit être au format AAAA-MM-JJ.")

    # Efface d'abord les résultats d'un ancien contrôle : une vieille liste verte serait dangereuse.
    dossier = Path(a.sortie)
    dossier.mkdir(parents=True, exist_ok=True)
    fichiers = {k: dossier / k for k in ("a_envoyer.csv", "contacts_bloques.csv", "message_a_envoyer.txt", "rapport.md")}
    for f in fichiers.values():
        if f.exists():
            f.unlink()

    contacts, index = lire_contacts(a.contacts)
    texte = lire_texte(a.message)
    cle = "mel" if a.canal == "email" else "tel"
    if ("email" if cle == "mel" else "telephone") not in index:
        raise ErreurUtilisateur(f"Le canal {a.canal} demande une colonne {'email' if cle == 'mel' else 'telephone'}.")
    avert = []
    refus = {}
    if a.desinscrits:
        ids, illisibles = lire_desinscrits(a.desinscrits)
        refus = {i: None for i in ids}
        if illisibles:
            avert.append((f"{illisibles} ligne(s) illisible(s) dans la liste des désinscrits : corrige-les, l'envoi reste bloqué.",
                          f"{illisibles} שורות לא קריאות ברשימת ההסרות: יש לתקן, השליחה חסומה."))
    else:
        illisibles = 0
        avert.append(("Aucune liste de désinscrits fournie : vérifie aussi les « הסר » reçus dans tes conversations.",
                      "לא צורפה רשימת הסרות: בדקו גם בקשות הסרה בשיחות."))
    # Un refus sur une ligne vaut pour toutes les lignes de la même personne.
    for c in contacts:
        r, d = refus_du_contact(c)
        if r:
            for i in (c["tel"], c["mel"]):
                if i:
                    refus[i] = max(refus[i], d) if refus.get(i) and d else (None if i in refus else d)

    categories = {simple(x) for x in a.categorie.split("|") if simple(x)}
    uniques, ordre, doublons = {}, [], 0
    rang = {ROUGE: 0, ORANGE: 1, VERT: 2}
    for c in contacts:
        motif = classer(c, refus, jour, categories)
        if not c[cle] and MOTIFS[motif][0] != ROUGE:
            motif = "coordonnee_invalide"
        if not c[cle]:
            ordre.append([c, motif])
        elif c[cle] in uniques:
            doublons += 1
            garde = uniques[c[cle]]
            # Lignes contradictoires : la plus prudente l'emporte.
            if rang[MOTIFS[motif][0]] < rang[MOTIFS[garde[1]][0]]:
                garde[0], garde[1] = c, motif
        else:
            uniques[c[cle]] = [c, motif]
            ordre.append(uniques[c[cle]])
    if doublons:
        avert.append((f"{doublons} doublon(s) fusionné(s) : la ligne la plus prudente est gardée.", f"{doublons} כפילויות אוחדו לפי השורה הזהירה יותר."))

    pb = controler_message(texte, a.objet, a)
    corrige, objet = corriger(texte, a.objet, pb, a)
    reste = [p for p in controler_message(corrige, objet, a) if p[1]]
    verts = [c for c, m in ordre if MOTIFS[m][0] == VERT]
    feu = bool(verts) and not reste and not illisibles

    ecrire_csv(fichiers["contacts_bloques.csv"], ["ligne", "nom", "coordonnee", "couleur", "raison", "סיבה"],
               [[c["ligne"], c["nom"], c[cle] or c["telephone"] or c["email"], *MOTIFS[m]] for c, m in ordre if MOTIFS[m][0] != VERT])
    if feu:
        ecrire_csv(fichiers["a_envoyer.csv"], ["nom", "email" if cle == "mel" else "telephone"], [[c["nom"], c[cle]] for c in verts])
        entete = f"נושא: {objet}\n\n" if a.canal == "email" else ""
        fichiers["message_a_envoyer.txt"].write_text(entete + corrige + "\n", encoding="utf-8")
    texte_rapport = rapport(a, ordre, pb, reste, avert, feu, a.langue == "he")
    fichiers["rapport.md"].write_text(texte_rapport, encoding="utf-8")
    print(texte_rapport)
    return 0 if feu else 2


def main(argv=None):
    for flux in (sys.stdout, sys.stderr):
        if hasattr(flux, "reconfigure"):
            flux.reconfigure(encoding="utf-8")  # hébreu lisible aussi sous Windows
    a = arguments(argv)
    try:
        return executer(a)
    except ErreurUtilisateur as e:
        print(f"ERREUR : {e}", file=sys.stderr)
    except csv.Error as e:
        print(f"ERREUR : CSV mal formé ({e}).", file=sys.stderr)
    except OSError as e:
        print(f"ERREUR : lecture ou écriture impossible ({e}).", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
