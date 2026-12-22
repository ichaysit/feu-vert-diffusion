---
name: feu-vert-diffusion
description: Contrôle une campagne promotionnelle WhatsApp, SMS ou e-mail AVANT l'envoi pour une entreprise en Israël (loi anti-spam, article 30א). Trie les contacts en vert, orange et rouge, corrige le message et crée la liste à utiliser. À utiliser quand l'utilisateur veut envoyer une promo, une diffusion ou une newsletter à des clients en Israël, demande s'il a le droit d'écrire à une liste, veut nettoyer sa liste, ou parle de דיוור, תפוצה, חוק הספאם, הסרה, הסכמה לדיוור. Ne pas utiliser pour un simple rappel de rendez-vous, une facture, ou pour répondre à une plainte en justice.
---

# Feu vert diffusion

Aide un petit commerce en Israël à ne pas envoyer de promo aux mauvaises personnes. Ne jamais envoyer de message. Parler simplement, dans la langue de l'utilisateur. Le message aux clients reste en hébreu, sauf demande contraire.

## Protéger les données des clients
- Ne pas afficher ni lire toute la liste de contacts. Lire seulement la ligne des titres, puis laisser le script traiter le fichier.
- Conseiller de retirer les colonnes inutiles (carte d'identité, santé, notes privées) avant tout partage.
- Dans claude.ai, le fichier est téléversé chez Anthropic. Si l'utilisateur ne le veut pas, lui proposer de lancer le script seul sur son ordinateur : il marche sans Claude et sans internet.

## Étapes
1. **Vérifier que c'est une promo.** Un message qui pousse à acheter en est une. Un rappel de rendez-vous n'en est en principe pas une, mais il peut le devenir si on y ajoute une offre. En cas de doute, traiter comme une promo.
2. **Réunir les informations**, en une seule question groupée : canal, produit promu, nom, adresse et contact de l'entreprise, fichier des contacts, message, liste des personnes qui ont demandé l'arrêt.
3. **Préparer le CSV** avec les titres de `assets/modele_contacts.csv` (titres en français, hébreu ou anglais). Un fichier Excel doit être enregistré en « CSV UTF-8 ». Ne jamais inventer un accord, une date ou une preuve. Une case inconnue reste vide.
4. **Comparer les produits.** L'exception « client existant » exige un produit du même type. Lire les valeurs distinctes de `produit_achete`, proposer celles qui sont vraiment du même type, et demander confirmation. Les séparer par `|` dans `--categorie`.
5. **Lancer le script** (`--langue he` pour un rapport en hébreu) :

```bash
python3 scripts/verifier_envoi.py --contacts contacts.csv --desinscrits desinscrits.csv --message message.txt --canal whatsapp --categorie "קורס ספרות|סדנת צבע" --entreprise "סטודיו נועה" --adresse "הרצל 10, חיפה" --contact "050-0000000" --sortie resultat
```

Pour un e-mail, ajouter `--objet "..."`.

6. **Expliquer le résultat** : la décision, le nombre de verts, d'oranges et de rouges, les 3 raisons principales, le message corrigé. Si le code est 1, expliquer l'erreur et la réparer. Si le code est 2, ne pas donner de liste d'envoi.
7. **Donner la suite** : utiliser seulement `a_envoyer.csv` et `message_a_envoyer.txt`. Refaire le contrôle avant chaque campagne et noter chaque « הסר » aussitôt.

## Règles à ne pas contourner
- Un refus gagne toujours, même si une autre ligne dit « oui ».
- Un orange ne devient vert que si l'utilisateur montre la date et la preuve qui manquaient.
- Ne pas conseiller d'écrire à des particuliers pour leur demander l'accord : la loi ne prévoit cette demande unique que pour un commerce, un don ou une propagande. Proposer un formulaire, une case non cochée à l'achat, ou un accord signé en boutique.
- WhatsApp n'est pas nommé dans la loi. Le skill applique la version stricte. Le dire si on demande.
- 1 000 ₪ par message est un plafond, jamais une prévision.
- Plainte ou lettre d'avocat : ne pas rédiger de défense, conseiller un avocat.

Règles détaillées et sources : `references/regles-loi-30a.md`.

## Exemple
**Demande :** « Je veux envoyer 20 % sur mon atelier couleur à ma liste WhatsApp. »
**Résultat :** « N'envoie pas à toute la liste. 2 contacts sur 11 sont verts. Les raisons principales : 2 personnes ont demandé l'arrêt, 1 numéro vient d'un groupe et 1 abonnement est terminé. Il manquait פרסומת, ton nom, ton adresse, ton contact et la phrase de désinscription. Je les ai ajoutés. »

## Cas limites
| Situation | Réaction |
|---|---|
| Numéro venu d'un groupe WhatsApp | Rouge ; orange si un accord est noté |
| Abonnement terminé | Rouge, sauf nouvel accord prouvé après la fin |
| Client d'un autre type de produit | Rouge sans accord explicite |
| Doublons contradictoires | La ligne la plus prudente gagne |
| `9.72E+11` | Orange : Excel a détruit le numéro, repartir du fichier d'origine |
| Ligne illisible chez les désinscrits | Tout l'envoi est bloqué |
| `[nom]` ou `{lien}` resté dans le message | Tout l'envoi est bloqué |
| Aucun contact vert | Pas de liste ; proposer de collecter des accords |
