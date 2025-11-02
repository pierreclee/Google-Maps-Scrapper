#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Google Maps Business Scraper — Places API (New) v1
- Recherche Text / Nearby / Grid (carrelage)
- Récupère websiteUri directement (pas de Place Details => coût réduit)
- Classe 'site_propre' / 'site_tiers' / 'aucun'
- Export CSV / Excel / JSON
- Throttle + backoff + pagination v1
"""

import os
import math
import time
import json
import random
import argparse
from datetime import datetime
from urllib.parse import urlparse

import requests
import pandas as pd
from dotenv import load_dotenv


# =========================
# Config classification sites
# =========================
EXTERNAL_SITE_BLACKLIST = {
    "business.site",
    "facebook.com",
    "instagram.com",
    "linktr.ee",
    "google.com",
    "g.page",            # shortlink Google
    "sites.google.com",
    "tripadvisor.com",
    "yelp.com",
    "booking.com",
    "airbnb.com",
    "justeat.fr",
    "ubereats.com",
    "deliveroo.fr",
    "doordash.com",
    "maps.app.goo.gl",   # shortlink GMaps
}

def classify_website(url: str):
    """
    Retourne (type_site, domaine)
    - "aucun" : pas d'URL
    - "site_tiers" : domaine dans la blacklist (business.site, réseaux, annuaires, etc.)
    - "site_propre" : domaine propre (vrai site de marque)
    """
    if not url:
        return "aucun", ""
    host = (urlparse(url).hostname or "").lower().lstrip("www.")
    if not host:
        return "aucun", ""
    if any(host == b or host.endswith("." + b) for b in EXTERNAL_SITE_BLACKLIST):
        return "site_tiers", host
    return "site_propre", host


# =========================
# Outils géo
# =========================
def m_to_deg_lat(m):        # 1° lat ~ 111 320 m
    return m / 111_320.0

def m_to_deg_lon(m, lat):   # 1° lon ~ 111 320 * cos(lat)
    return m / (111_320.0 * math.cos(math.radians(lat)))

def frange(start, stop, step):
    x = start
    guard = 0
    while x <= stop + 1e-12 and guard < 100000:
        yield x
        x += step
        guard += 1


# =========================
# Scraper v1
# =========================
class GoogleMapsScraperV1:
    def __init__(
        self,
        api_key: str,
        language: str = "fr",
        qps: float = 8.0,          # limiter ~8 req/s selon quota
        backoff_max_tries: int = 6
    ):
        self.api_key = api_key
        self.language = language
        self.qps = qps
        self.backoff_max_tries = backoff_max_tries

        self.results = []
        self._seen_place_ids = set()
        self._last_call_ts = 0.0

    # ----- Headers v1 (FieldMask = coût réduit) -----
    def _v1_headers(self):
        fields = ",".join([
            "places.id",
            "places.displayName",
            "places.formattedAddress",
            "places.websiteUri",
            "places.rating",
            "places.userRatingCount",
            "places.types",
            "places.businessStatus",
            "places.location",
            "places.priceLevel",
            "places.currentOpeningHours.openNow",
        ])
        return {
            "X-Goog-Api-Key": self.api_key,
            "X-Goog-FieldMask": fields,
            "Content-Type": "application/json; charset=utf-8",
        }

    # ----- Rate limit simple -----
    def _throttle(self):
        if self.qps <= 0:
            return
        min_interval = 1.0 / self.qps
        now = time.time()
        elapsed = now - self._last_call_ts
        if elapsed < min_interval:
            time.sleep(min_interval - elapsed)
        self._last_call_ts = time.time()

    # ----- Backoff requêtes HTTP -----
    def _post_with_backoff(self, url, json_body):
        delay = 1.0
        last_err = None
        for attempt in range(self.backoff_max_tries):
            try:
                self._throttle()
                r = requests.post(url, headers=self._v1_headers(), json=json_body, timeout=30)
                if r.status_code >= 500:  # erreurs serveur -> backoff
                    raise requests.HTTPError(f"{r.status_code} {r.text}")
                r.raise_for_status()
                return r.json()
            except Exception as e:
                s = str(e)
                transient = any(x in s for x in [
                    "429", "500", "502", "503", "504",
                    "timeout", "Timed out", "temporarily unavailable",
                ])
                last_err = e
                if transient and attempt < self.backoff_max_tries - 1:
                    time.sleep(delay)
                    delay *= 2 * (1 + random.random() * 0.1)
                    continue
                break
        if last_err:
            raise last_err

    # ----- API v1 : Nearby -----
    def _v1_search_nearby(self, latitude, longitude, radius_m, included_type, page_token=None):
        url = "https://places.googleapis.com/v1/places:searchNearby"
        body = {
            "locationRestriction": {          # <<-- was locationBias
                "circle": {
                    "center": {"latitude": latitude, "longitude": longitude},
                    "radius": radius_m
                }
            },
            "maxResultCount": 20,
            "includedTypes": [included_type],  # ex: "restaurant"
            "languageCode": self.language,
            # "rankPreference": "POPULARITY",  # optionnel (POPULARITY par défaut)
        }
        if page_token:
            body["pageToken"] = page_token
        return self._post_with_backoff(url, body)

    # ----- API v1 : Text -----
    def _v1_search_text(self, query, page_token=None, radius_m=None):
        url = "https://places.googleapis.com/v1/places:searchText"
        body = {
            "textQuery": query,
            "maxResultCount": 20,
            "languageCode": self.language
        }
        # Optionnel: locationBias autour d'un point si besoin
        # if radius_m and center: body["locationBias"] = { ... }
        if page_token:
            body["pageToken"] = page_token
        return self._post_with_backoff(url, body)

    # ----- Normalisation résultats v1 -----
    def _traiter_resultats_v1(self, places_list):
        count = 0
        for p in places_list:
            place_id = p.get("id")
            if not place_id or place_id in self._seen_place_ids:
                continue
            self._seen_place_ids.add(place_id)

            name = (p.get("displayName") or {}).get("text") or "N/A"
            addr = p.get("formattedAddress", "N/A")
            site_url = p.get("websiteUri", "") or ""
            type_site, host = classify_website(site_url)
            loc = p.get("location") or {}
            categories = ", ".join(p.get("types", []))
            rating = p.get("rating")
            n_ratings = p.get("userRatingCount")
            status = p.get("businessStatus")  # v1: OPERATIONAL / CLOSED_TEMPORARILY / CLOSED_PERMANENTLY

            # Exclure fermés définitivement
            if status == "CLOSED_PERMANENTLY":
                continue

            commerce = {
                "place_id": place_id,
                "nom": name,
                "adresse": addr,
                "site_web": site_url,
                "type_site": type_site,
                "domaine_site": host,
                "note": rating,
                "nombre_avis": n_ratings,
                "categorie": categories,
                "latitude": loc.get("latitude"),
                "longitude": loc.get("longitude"),
                "date_extraction": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
            self.results.append(commerce)
            count += 1
        return count

    # ----- Nearby (type + rayon) -----
    def rechercher_par_type(self, latitude, longitude, type_commerce, rayon=5000, verbose=True):
        if verbose:
            print(f"🔍 Nearby v1 '{type_commerce}' @ ({latitude},{longitude}) r={rayon}m")
        commerces = []
        res = self._v1_search_nearby(latitude, longitude, rayon, type_commerce)
        commerces.extend(res.get("places", []))
        while res.get("nextPageToken"):
            res = self._v1_search_nearby(latitude, longitude, rayon, type_commerce, page_token=res["nextPageToken"])
            commerces.extend(res.get("places", []))
            if verbose:
                print(f"  → {len(commerces)} résultats paginés...")

        added = self._traiter_resultats_v1(commerces)
        if verbose:
            print(f"✅ Ajoutés: {added} | Total cumulé: {len(self.results)}")
        return added

    # ----- Text Search -----
    def rechercher_par_texte(self, query, rayon=None, verbose=True):
        if verbose:
            print(f"🔍 Text v1: '{query}' r={rayon or '-'}")
        commerces = []
        res = self._v1_search_text(query, radius_m=rayon)
        commerces.extend(res.get("places", []))
        while res.get("nextPageToken"):
            res = self._v1_search_text(query, page_token=res["nextPageToken"], radius_m=rayon)
            commerces.extend(res.get("places", []))
            if verbose:
                print(f"  → {len(commerces)} résultats paginés...")

        added = self._traiter_resultats_v1(commerces)
        if verbose:
            print(f"✅ Ajoutés: {added} | Total cumulé: {len(self.results)}")
        return added

    # ----- Grid search (carrelage) -----
    def rechercher_par_grille(self, lat_center, lng_center, rayon_m=5000, pas_m=1500, type_commerce="restaurant", verbose=True):
        if verbose:
            print(f"🗺️  Grid v1 '{type_commerce}' around ({lat_center},{lng_center}) rayon={rayon_m}m pas={pas_m}m")

        lat_span = m_to_deg_lat(rayon_m)
        lon_span = m_to_deg_lon(rayon_m, lat_center)
        step_lat = m_to_deg_lat(pas_m)
        step_lon = m_to_deg_lon(pas_m, lat_center)

        lats = list(frange(lat_center - lat_span, lat_center + lat_span, step_lat))
        lons = list(frange(lng_center - lon_span, lng_center + lon_span, step_lon))

        raw_places = []
        cells = 0
        for la in lats:
            for lo in lons:
                cells += 1
                res = self._v1_search_nearby(la, lo, pas_m, type_commerce)
                raw_places.extend(res.get("places", []))
                while res.get("nextPageToken"):
                    res = self._v1_search_nearby(la, lo, pas_m, type_commerce, page_token=res["nextPageToken"])
                    raw_places.extend(res.get("places", []))
                if verbose and cells % 10 == 0:
                    print(f"  • Cellules traitées: {cells} | Places brutes: {len(raw_places)}")

        # dédup par id avant normalisation
        uniq = {p["id"]: p for p in raw_places if p.get("id")}
        added = self._traiter_resultats_v1(list(uniq.values()))
        if verbose:
            print(f"✅ Grid ajouté: {added} | Total cumulé: {len(self.results)} (cells={cells})")
        return added

    # ----- DataFrame + exports -----
    def _df(self):
        if not self.results:
            return pd.DataFrame(columns=[
                "place_id","nom","adresse","site_web","type_site","domaine_site",
                "note","nombre_avis","categorie","latitude","longitude","date_extraction"
            ])
        return pd.DataFrame(self.results)

    def exporter_csv(self, path="commerces.csv"):
        df = self._df()
        if df.empty:
            print("❌ Aucun résultat à exporter (CSV)")
            return
        df.to_csv(path, index=False, encoding="utf-8-sig")
        print(f"✅ CSV: {path} ({len(df)} lignes)")

    def exporter_json(self, path="commerces.json"):
        df = self._df()
        if df.empty:
            print("❌ Aucun résultat à exporter (JSON)")
            return
        with open(path, "w", encoding="utf-8") as f:
            json.dump(df.to_dict(orient="records"), f, ensure_ascii=False, indent=2)
        print(f"✅ JSON: {path}")

    def exporter_excel(self, path="commerces.xlsx"):
        df = self._df()
        if df.empty:
            print("❌ Aucun résultat à exporter (Excel)")
            return

        df["a_site_propre"] = df["type_site"].eq("site_propre")
        df["a_site_tiers"]  = df["type_site"].eq("site_tiers")
        df["a_aucun_site"]  = df["type_site"].eq("aucun")

        with pd.ExcelWriter(path, engine="openpyxl") as writer:
            df.to_excel(writer, sheet_name="Tous", index=False)
            df[df["a_site_propre"]].to_excel(writer, sheet_name="Site propre", index=False)
            # Prospects prioritaires : sans site propre
            df[~df["a_site_propre"]].to_excel(writer, sheet_name="Sans site propre", index=False)
            df[df["a_aucun_site"]].to_excel(writer, sheet_name="Aucun site", index=False)
            df[df["a_site_tiers"]].to_excel(writer, sheet_name="Site tiers", index=False)

        print(f"✅ Excel: {path} (onglets: Tous / Site propre / Sans site propre / Aucun site / Site tiers)")

    # ----- Stats console -----
    def stats_console(self):
        df = self._df()
        if df.empty:
            print("— Aucune donnée —")
            return
        n = len(df)
        n_prop = int(df["type_site"].eq("site_propre").sum())
        n_tier = int(df["type_site"].eq("site_tiers").sum())
        n_none = n - n_prop - n_tier
        p_prop = 100.0 * n_prop / n if n else 0.0
        p_none = 100.0 * n_none / n if n else 0.0
        print("\n📊 Statistiques")
        print(f"  • Total: {n}")
        print(f"  • Site propre: {n_prop} ({p_prop:.1f}%)")
        print(f"  • Aucun site:  {n_none} ({p_none:.1f}%)")
        print(f"  • Site tiers:  {n_tier} ({100 - p_prop - p_none:.1f}%)")


# =========================
# CLI
# =========================
def build_argparser():
    p = argparse.ArgumentParser(description="Google Maps Business Scraper (Places API v1)")
    p.add_argument("--api-key", help="Clé API Google Maps (sinon lue depuis $GOOGLE_MAPS_API_KEY)")
    p.add_argument("--language", default="fr")
    p.add_argument("--qps", type=float, default=8.0)

    sub = p.add_subparsers(dest="mode", required=True)

    # nearby
    s1 = sub.add_parser("nearby", help="Recherche par type + rayon (v1)")
    s1.add_argument("--lat", type=float, required=True)
    s1.add_argument("--lng", type=float, required=True)
    s1.add_argument("--type", required=True, help="Ex: restaurant, cafe, bakery ...")
    s1.add_argument("--radius", type=int, default=5000)

    # text
    s2 = sub.add_parser("text", help="Recherche textuelle (v1)")
    s2.add_argument("--query", required=True)
    s2.add_argument("--radius", type=int)

    # grid
    s3 = sub.add_parser("grid", help="Carrelage de zone (v1)")
    s3.add_argument("--lat", type=float, required=True)
    s3.add_argument("--lng", type=float, required=True)
    s3.add_argument("--type", required=True)
    s3.add_argument("--radius", type=int, default=5000, help="Rayon total couvert (m)")
    s3.add_argument("--step", type=int, default=1500, help="Pas/granularité de cellule (m)")

    # outputs
    for sp in (s1, s2, s3):
        sp.add_argument("--out-base", default="commerces", help="Préfixe fichier de sortie (sans extension)")
        sp.add_argument("--no-excel", action="store_true")
        sp.add_argument("--no-csv", action="store_true")
        sp.add_argument("--no-json", action="store_true")

    return p


def main():
    load_dotenv()
    args = build_argparser().parse_args()

    api_key = args.api_key or os.getenv("GOOGLE_MAPS_API_KEY")
    if not api_key:
        raise SystemExit("❌ Fournis --api-key ou la variable d'environnement GOOGLE_MAPS_API_KEY")

    scraper = GoogleMapsScraperV1(
        api_key=api_key,
        language=args.language,
        qps=args.qps,
    )

    if args.mode == "nearby":
        scraper.rechercher_par_type(args.lat, args.lng, args.type, rayon=args.radius)
    elif args.mode == "text":
        scraper.rechercher_par_texte(args.query, rayon=args.radius)
    elif args.mode == "grid":
        scraper.rechercher_par_grille(args.lat, args.lng, rayon_m=args.radius, pas_m=args.step, type_commerce=args.type)

    scraper.stats_console()

    base = args.out_base
    if not args.no_csv:
        scraper.exporter_csv(f"{base}.csv")
    if not args.no_excel:
        scraper.exporter_excel(f"{base}.xlsx")
    if not args.no_json:
        scraper.exporter_json(f"{base}.json")


if __name__ == "__main__":
    main()