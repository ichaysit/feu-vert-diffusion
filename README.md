# Feu vert diffusion

Un skill Claude qui vérifie une promo WhatsApp, SMS ou e-mail **avant** l'envoi, pour les commerces en Israël.

Tu donnes ta liste de contacts et ton message. Claude te dit à qui tu peux écrire, complète le message selon la loi anti-spam (article 30א), et crée la liste à utiliser. **Il n'envoie aucun message.**

> Aide à la prévention, pas un avis juridique. Aucun avocat n'a relu cet outil.

## Installer

### Dans l'app Claude ou sur claude.ai

1. Télécharge le skill : **[feu-vert-diffusion.zip](https://github.com/ichaysit/feu-vert-diffusion/releases/latest/download/feu-vert-diffusion.zip)**
2. Dans Claude, ouvre **Plugins** dans la barre de gauche (ou va sur claude.ai/plugins), clique sur **Add**, puis **Upload plugin**, et choisis le fichier ZIP. Sur une version plus ancienne : **Customize › Skills › + › Upload a skill**.
3. L'exécution de code doit être activée dans les réglages.

Ne décompresse pas le fichier : Claude veut le ZIP tel quel.

### Dans Claude Code

Colle ces deux lignes dans Claude Code :

```
/plugin marketplace add ichaysit/feu-vert-diffusion
/plugin install feu-vert-diffusion@feu-vert-diffusion
```

Ou avec l'outil `skills` :

```bash
npx skills add ichaysit/feu-vert-diffusion
```

## Utiliser

Écris à Claude : « Contrôle ma promo WhatsApp avant l'envoi », puis joins :

- ta liste de contacts (modèle : [`assets/modele_contacts.csv`](skills/feu-vert-diffusion/assets/modele_contacts.csv)) ;
- ta liste de désinscrits, si tu en as une ;
- ton message ;
- le nom, l'adresse et le contact de ton commerce.

Tu reçois :

| Fichier | Contenu |
|---|---|
| `a_envoyer.csv` | Les seules personnes à qui écrire |
| `contacts_bloques.csv` | Les autres, avec la raison en français et en hébreu |
| `message_a_envoyer.txt` | Le message complété (« פרסומת », coordonnées, désinscription) |
| `rapport.md` | La décision et le détail |

**Vert** : accord explicite, daté et prouvé, ou client existant qui remplit les 3 conditions de la loi.
**Orange** : il manque une preuve, une date ou un numéro lisible. Vérifie avant d'écrire.
**Rouge** : a demandé l'arrêt, abonnement terminé, numéro pris dans un groupe, ou aucun accord.

Retire de ta liste les colonnes dont Claude n'a pas besoin avant de la joindre.

## Sans Claude

Le script marche seul, avec Python 3.9 ou plus, sans internet et sans rien installer :

```bash
python3 skills/feu-vert-diffusion/scripts/verifier_envoi.py \
  --contacts contacts.csv --desinscrits desinscrits.csv --message message.txt \
  --canal whatsapp --entreprise "Mon commerce" --adresse "Rue, Ville" \
  --contact "050-0000000" --sortie resultat
```

Tests (13, données inventées) :

```bash
cd skills/feu-vert-diffusion && python3 -m unittest discover tests
```

## Limites

- L'outil croit ce qui est écrit dans ton fichier. Il ne vérifie pas que la preuve d'accord existe vraiment.
- WhatsApp n'est pas nommé dans la loi : l'outil applique la règle la plus stricte.
- Pas testé sur Windows ni sur de vraies listes de commerces.

Les règles utilisées sont expliquées dans [`references/regles-loi-30a.md`](skills/feu-vert-diffusion/references/regles-loi-30a.md).

## Licence

MIT
