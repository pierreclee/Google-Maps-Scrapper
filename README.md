# 🗺️ Google Maps Business Scraper (Places API v1)

Un outil Python qui explore Google Maps (Places API **New** v1) pour trouver les établissements **avec ou sans site web**.  
Idéal pour détecter les **prospects sans site internet**, faire des études locales ou du market research.

---

## 🚀 Fonctionnalités principales

✅ Recherche par **type de commerce** (nearby search v1)  
✅ Recherche **textuelle** (text search v1)  
✅ **Carrelage de zone (grid search)** pour couvrir une ville entière  
✅ Détection intelligente :
- `site_propre` → vrai site de marque (ex: `monresto.fr`)
- `site_tiers` → lien externe (ex: `business.site`, `facebook.com`, `instagram.com`)
- `aucun` → aucun site détecté
✅ Exports : `.csv`, `.xlsx` (onglets : Tous / Site propre / Sans site propre / Aucun site / Site tiers), `.json`  
✅ Résistant aux quotas (backoff, pagination v1)  
✅ Taux de requêtes ajustable (`qps`)  
✅ **Coûts réduits** : récupération directe de `websiteUri` via **FieldMask**, sans appel “Place Details” par résultat

---

## 🧰 Installation

### 1️⃣ Cloner le projet
```bash
git clone https://github.com/ton-repo/google-maps-scraper.git
cd google-maps-scraper
````

### 2️⃣ Installer les dépendances

```bash
pip install -r requirements.txt
```

Ou manuellement :

```bash
pip install requests pandas openpyxl python-dotenv
```

> 💡 Le SDK `googlemaps` **n’est plus utilisé** (legacy).
> Le script utilise `requests` + **Places API v1**.

### 3️⃣ Configurer la clé API Google Maps

Crée une clé sur Google Cloud Console → *APIs & Services*.
Active **Places API (New)**.

Crée un fichier `.env` à la racine :

```bash
GOOGLE_MAPS_API_KEY=ta_cle_api_ici
```

⚠️ Recommandations :

* Restreins la clé (IP autorisées pour un script serveur) et surveille la facturation.
* La v1 utilise un **FieldMask** pour limiter les champs retournés ⇒ moins de coûts.

---

## 🧭 Utilisation

### Lancer le script

```bash
python gmaps_scraper.py [mode] [options]
```

### Modes disponibles

#### 🔹 1) `nearby` — Recherche autour d’un point (v1)

```bash
# macOS/Linux (bash/zsh)
python gmaps_scraper.py nearby \
  --lat 48.8566 \
  --lng 2.3522 \
  --type restaurant \
  --radius 5000 \
  --out-base paris_restos

# Windows PowerShell (en une seule ligne)
python gmaps_scraper.py nearby --lat 48.8566 --lng 2.3522 --type restaurant --radius 5000 --out-base paris_restos
```

**Options :**

| Option       | Description                                        | Exemple        |
| ------------ | -------------------------------------------------- | -------------- |
| `--lat`      | Latitude du centre                                 | `48.8566`      |
| `--lng`      | Longitude du centre                                | `2.3522`       |
| `--type`     | Type (`restaurant`, `bakery`, `gym`, `cafe`, etc.) | `restaurant`   |
| `--radius`   | Rayon en mètres                                    | `5000`         |
| `--out-base` | Préfixe des fichiers exportés                      | `paris_restos` |

---

#### 🔹 2) `text` — Recherche textuelle libre (v1)

```bash
python gmaps_scraper.py text --query "boulangerie Paris 75011" --out-base boulangeries_75011
```

**Options :**

| Option       | Description                                   |
| ------------ | --------------------------------------------- |
| `--query`    | Texte de recherche (ex: “plombier Marseille”) |
| `--radius`   | (Optionnel) rayon (si tu ajoutes un biais)    |
| `--out-base` | Préfixe pour les fichiers exportés            |

---

#### 🔹 3) `grid` — Recherche étendue par carrelage (v1)

Permet de couvrir une grande zone en divisant la recherche en cellules.

```bash
# macOS/Linux (bash/zsh)
python gmaps_scraper.py grid \
  --lat 48.8566 \
  --lng 2.3522 \
  --type bakery \
  --radius 6000 \
  --step 1500 \
  --out-base paris_bakeries_grid

# Windows PowerShell (en une seule ligne)
python gmaps_scraper.py grid --lat 49.4426 --lng 1.0983 --type restaurant --radius 5000 --step 1500 --out-base rouen_restaurants
```

**Options :**

| Option           | Description                                                                 |
| ---------------- | --------------------------------------------------------------------------- |
| `--lat`, `--lng` | Centre de la zone                                                           |
| `--type`         | Type de commerce                                                            |
| `--radius`       | Rayon total à couvrir (mètres)                                              |
| `--step`         | Taille d’une cellule (mètres — plus petit = plus précis mais plus d’appels) |
| `--out-base`     | Préfixe des fichiers exportés                                               |

> ℹ️ Sous **Windows PowerShell**, les retours à la ligne avec `\` ne fonctionnent pas.
> Utilise **une seule ligne** (ou les backticks `` ` ``).

---

## 💾 Sorties générées

| Format  | Nom              | Contenu                                                                    |
| ------- | ---------------- | -------------------------------------------------------------------------- |
| `.csv`  | `commerces.csv`  | Tous les commerces                                                         |
| `.xlsx` | `commerces.xlsx` | Feuilles : Tous / Site propre / Sans site propre / Aucun site / Site tiers |
| `.json` | `commerces.json` | Version JSON complète                                                      |

---

## 📊 Exemple de statistiques console

```
📊 Statistiques
  • Total: 234
  • Site propre: 96 (41.0%)
  • Aucun site: 102 (43.6%)
  • Site tiers: 36 (15.4%)
✅ Excel: paris_restos.xlsx (onglets: Tous / Site propre / Sans site propre / Aucun site / Site tiers)
```

---

## ⚙️ Options globales

| Option       | Description                       | Défaut |
| ------------ | --------------------------------- | ------ |
| `--api-key`  | Clé API (sinon lue depuis `.env`) | `.env` |
| `--language` | Langue des résultats              | `fr`   |
| `--qps`      | Requêtes par seconde (limiteur)   | `8.0`  |
| `--no-excel` | Désactive l’export Excel          |        |
| `--no-csv`   | Désactive l’export CSV            |        |
| `--no-json`  | Désactive l’export JSON           |        |

> Note : l’option `--region` n’existe plus ici (ciblage géré par v1 + FieldMask).

---

## 💡 Astuces avancées

* 🔁 **Grid** = meilleure couverture à l’échelle d’une ville/agglo.
* ⚙️ Ajuste `qps` à 5–10 pour limiter les 429 (rate limit).
* 💸 La v1 renvoie `websiteUri` **sans** appel supplémentaire “Place Details” → **coût réduit**.
* 🧩 Personnalise `EXTERNAL_SITE_BLACKLIST` pour adapter la notion de “site tiers”.

---

## 🆘 Dépannage

* **REQUEST_DENIED (Legacy API)** : tu utilises le bon script v1 ; assure-toi d’avoir activé **Places API (New)** et que la clé est correcte.
* **PERMISSION_DENIED / API key invalid** : vérifie restrictions IP/référents et la variable `.env`.
* **429 Too Many Requests** : baisse `--qps`, relance plus tard, ou ajoute du quota.
* **Aucun résultat** : essaye un `--radius` ou `--step` plus grand, ou un autre `type`.

---

## ⚠️ Mentions légales

Ce projet utilise **Google Places API (New) v1**.
Respecte :

* les [Conditions d'utilisation de Google Maps Platform](https://cloud.google.com/maps-platform/terms)
* les règles de [Google Places Data Licensing](https://developers.google.com/maps/terms)

Vérifie ta conformité **RGPD** si tu stockes des infos de contact.

---

## 👨‍💻 Auteur

Projet Python inspiré et optimisé par **Pierre Clée**.
Contributions bienvenues (intégrations Sheets/Notion/Airtable, filtres avancés, etc.).

---

## 🧾 Licence

Code sous licence **MIT** — usage libre pour projets personnels et éducatifs.
