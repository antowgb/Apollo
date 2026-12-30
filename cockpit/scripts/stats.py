#!/usr/bin/env python3
"""Chiffres des applications, lus sur App Store Connect (lecture seule), une fois par jour.

La clé .p8 va dans ~/.config/apollo/ et les identifiants dans ~/.config/apollo/keys.json (hors du dépôt).
"""
import csv
import datetime
import glob
import gzip
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

from cache import CACHE, hourly

FOLDER = os.path.expanduser("~/.config/apollo")
KEYS = FOLDER + "/keys.json"
TEMPLATE = {"appstore": {"issuer_id": "", "vendor_number": "", "key_id": "", "key_file": ""}}
BASE = "https://api.appstoreconnect.apple.com/v1"
flaky = []  # lectures ratées pour une raison passagère


def call(url, token, raw=False):
    """L'erreur ne contient jamais la clé. 404 sur un rapport : pas de ventes ce jour-là."""
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + token, "User-Agent": "Apollo",
                                               "Accept": "application/a-gzip" if raw else "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.read() if raw else json.load(r)
    except urllib.error.HTTPError as exc:
        if raw and exc.code == 404:
            return None
        if exc.code == 429 or exc.code >= 500:
            flaky.append(exc.code)
        why = {401: "clé refusée", 403: "droits insuffisants", 429: "trop de demandes"}.get(exc.code, f"erreur {exc.code}")
        raise RuntimeError(why) from None
    except (OSError, ValueError):
        flaky.append(url)
        raise RuntimeError("injoignable") from None


STATES = {"READY_FOR_SALE": ("En ligne", "ok"), "READY_FOR_DISTRIBUTION": ("En ligne", "ok"),
          "WAITING_FOR_REVIEW": ("En attente de validation", "wait"), "IN_REVIEW": ("En validation", "wait"),
          "PENDING_DEVELOPER_RELEASE": ("Validée, à publier", "wait"), "PREPARE_FOR_SUBMISSION": ("En préparation", ""),
          "REJECTED": ("Refusée", "bad"), "METADATA_REJECTED": ("Fiche refusée", "bad"), "INVALID_BINARY": ("Binaire invalide", "bad"),
          "DEVELOPER_REJECTED": ("Retirée par toi", "")}


def key_of(conf):
    """Le fichier .p8 et son identifiant : Apple le met dans le nom, AuthKey_XXXXXXXXXX.p8."""
    path = os.path.expanduser(conf.get("key_file") or "")
    if not os.path.isfile(path):
        path = max(glob.glob(FOLDER + "/*.p8"), key=os.path.getmtime, default="")  # la dernière déposée
    named = re.search(r"AuthKey_([A-Z0-9]+)\.p8$", path)
    return path, conf.get("key_id") or (named[1] if named else "")


DAYS = 14  # la courbe ; les chiffres affichés portent sur les 7 derniers jours


def report(token, vendor, day):
    """Les lignes utiles d'un jour, gardées sur disque : un rapport publié ne change plus."""
    path = f"{CACHE}/sales/{day}.json"
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        pass
    data = call(f"{BASE}/salesReports?filter[frequency]=DAILY&filter[reportType]=SALES&filter[reportSubType]=SUMMARY"
                f"&filter[vendorNumber]={vendor}&filter[reportDate]={day}&filter[version]=1_0", token, raw=True)
    if not data:
        return None
    rows = []
    for row in csv.DictReader(io.StringIO(gzip.decompress(data).decode("utf-8")), delimiter="\t"):
        sku = (row.get("Parent Identifier") or "").strip() or (row.get("SKU") or "").strip()
        units = float(row.get("Units") or 0)
        first = bool(re.fullmatch(r"F?1[A-Z-]*", row.get("Product Type Identifier", "")))  # premier téléchargement
        rows.append([sku, units if first else 0, units * float(row.get("Developer Proceeds") or 0),
                     (row.get("Currency of Proceeds") or "").strip()])
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(rows, f)
    return rows


def sales(token, vendor, store, ids):
    """Téléchargements par jour et revenus de la semaine. Sans droit sur les ventes : None, rien à afficher."""
    published = []  # (date, lignes), du plus ancien au plus récent
    try:
        for back in range(DAYS, 0, -1):
            day = datetime.date.today() - datetime.timedelta(days=back)
            rows = report(token, vendor, day)
            if rows is None and back == 1:
                continue  # le rapport d'hier n'est pas encore publié : pas de faux zéro
            published.append((str(day), [r for r in rows or [] if ids.get(r[0])]))
    except (RuntimeError, OSError, ValueError):
        return None
    daily = [round(sum(r[1] for r in rows)) for _, rows in published]
    money, per_app = {}, {}
    for _, rows in published[-7:]:  # les mêmes 7 jours pour le total et pour chaque app
        for sku, units, gain, currency in rows:
            per_app[ids[sku]] = per_app.get(ids[sku], 0) + units
            if gain:
                money[currency] = money.get(currency, 0) + gain
    for name, row in store.items():
        row["downloads"] = round(per_app.get(name, 0))
    return {"daily": daily, "from": published[-7:][0][0], "to": published[-1][0], "week": sum(daily[-7:]), "before": sum(daily[:7]),
            "money": [{"currency": c, "amount": round(v, 2)} for c, v in sorted(money.items(), key=lambda x: -x[1])[:2]]}


def rating(token, app, row):
    """Note moyenne et nombre d'avis écrits (les 200 derniers), et le plus récent."""
    reviews = call(f"{BASE}/apps/{app}/customerReviews?sort=-createdDate&limit=200", token)["data"]
    if not reviews:
        return
    stars = [r["attributes"].get("rating", 0) for r in reviews]
    a = reviews[0]["attributes"]
    row.update(rating=round(sum(stars) / len(stars), 1), reviews=len(stars),
               review=f"{'★' * a.get('rating', 0)} {a.get('title') or a.get('body') or ''}".strip())


# Impressions et conversion : les rapports « Analytics » d'Apple. Une demande par application, faite une
# seule fois avec une clé Admin (--activer), puis des fichiers quotidiens avec 24 à 48 h de retard.
REPORTS = (("APP_STORE_ENGAGEMENT", "Discovery and Engagement", "Event", "Impression", "impressions"),
           ("COMMERCE", "Downloads", "Download Type", "First-time Download", "downloads"))


def pages(url, token):
    while url:
        page = call(url, token)
        yield from page["data"]
        url = (page.get("links") or {}).get("next")


def segment_rows(token, instance, column, wanted):
    """Total par date d'une instance ; gardé sur disque, une instance publiée ne change plus."""
    path = f"{CACHE}/analytics/{instance}.json"
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        pass
    days = {}
    for segment in pages(f"{BASE}/analyticsReportInstances/{instance}/segments", token):
        # Adresse de téléchargement signée : elle ne reçoit pas la clé.
        with urllib.request.urlopen(segment["attributes"]["url"], timeout=30) as r:
            text = gzip.decompress(r.read()).decode("utf-8")
        for row in csv.DictReader(io.StringIO(text), delimiter="\t"):
            if row.get(column) == wanted:
                days[row["Date"]] = days.get(row["Date"], 0) + int(float(row.get("Counts") or 0))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(days, f)
    return days


def funnel(token, app):
    """Impressions et premiers téléchargements par jour, sur la dernière semaine publiée. {} : rien encore."""
    asked = [r for r in pages(f"{BASE}/apps/{app}/analyticsReportRequests?filter[accessType]=ONGOING", token)
             if not r["attributes"].get("stoppedDueToInactivity")]
    if not asked:
        return {}
    found = {}
    for category, title, column, wanted, key in REPORTS:
        for report in pages(f"{BASE}/analyticsReportRequests/{asked[0]['id']}/reports?filter[category]={category}", token):
            name = report["attributes"]["name"]
            if title not in name or "Detailed" in name:
                continue
            days = {}
            recent = sorted(pages(f"{BASE}/analyticsReports/{report['id']}/instances?filter[granularity]=DAILY", token),
                            key=lambda i: i["attributes"]["processingDate"])[-10:]
            for instance in recent:
                for day, count in segment_rows(token, instance["id"], column, wanted).items():
                    days[day] = days.get(day, 0) + count
            if recent:
                found[key] = days
            break
    if "impressions" not in found:
        return {}
    week = sorted(found["impressions"])[-7:]
    seen = [found["impressions"][d] for d in week]
    got = [found.get("downloads", {}).get(d, 0) for d in week]
    return {"impressions": sum(seen), "installs": sum(got), "trend": seen,
            "conversion": round(sum(got) * 100 / sum(seen), 1) if sum(seen) else 0}


def token_for(conf, path, key_id):
    import jwt

    with open(path, encoding="utf-8") as f:
        return jwt.encode({"iss": conf["issuer_id"], "iat": int(time.time()), "exp": int(time.time()) + 900,
                           "aud": "appstoreconnect-v1"}, f.read(), algorithm="ES256", headers={"kid": key_id, "typ": "JWT"})


def build(conf):
    store, ids = {}, {}
    path, key_id = key_of(conf)
    if not (conf.get("issuer_id") and key_id and path):
        return {"apps": []}
    try:
        token = token_for(conf, path, key_id)
        listed = call(BASE + "/apps?limit=50", token).get("data", [])
    except (RuntimeError, OSError, ValueError, ImportError) as exc:
        print(f"App Store : {type(exc).__name__} {exc if isinstance(exc, RuntimeError) else ''}", file=sys.stderr)
        return None  # hors ligne au démarrage, par exemple : ne pas garder un résultat vide une heure
    for app in listed:
        name = app["attributes"]["name"]
        ids[app["attributes"].get("sku", "")] = name
        row = store[name] = {"name": name, "url": f"https://appstoreconnect.apple.com/apps/{app['id']}/distribution"}
        try:
            version = call(f"{BASE}/apps/{app['id']}/appStoreVersions?limit=1", token)["data"]
            if version:
                a = version[0]["attributes"]
                state = a.get("appVersionState") or a.get("appStoreState") or ""
                row["state"], row["kind"] = STATES.get(state, (state.replace("_", " ").capitalize(), ""))
        except (RuntimeError, KeyError):
            pass
        try:
            rating(token, app["id"], row)
        except (RuntimeError, KeyError):
            pass
        try:
            row.update(funnel(token, app["id"]))
        except (RuntimeError, KeyError, OSError, ValueError) as exc:
            print(f"Analytics {name} : {exc}", file=sys.stderr)
    found = sales(token, conf["vendor_number"], store, ids) if conf.get("vendor_number") else None
    apps = sorted(store.values(), key=lambda r: (-r.get("downloads", 0), r["name"].lower()))
    return {"apps": apps, **({"sales": found} if found else {}), **({"partial": True} if flaky else {})}


def enable():
    """À lancer une fois, avec une clé Admin : demande à Apple les rapports quotidiens de chaque app."""
    with open(KEYS, encoding="utf-8") as f:
        conf = json.load(f)["appstore"]
    path, key_id = key_of(conf)
    token = token_for(conf, path, key_id)
    for app in call(BASE + "/apps?limit=50", token)["data"]:
        name = app["attributes"]["name"]
        body = {"data": {"type": "analyticsReportRequests", "attributes": {"accessType": "ONGOING"},
                         "relationships": {"app": {"data": {"type": "apps", "id": app["id"]}}}}}
        req = urllib.request.Request(BASE + "/analyticsReportRequests", data=json.dumps(body).encode(), method="POST",
                                     headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
        try:
            urllib.request.urlopen(req, timeout=20).close()
            print(f"{name} : activé")
        except urllib.error.HTTPError as exc:
            why = {403: "il faut une clé Admin", 409: "déjà activé"}.get(exc.code, f"erreur {exc.code}")
            print(f"{name} : {why}")
    print("Les premiers chiffres arrivent dans 24 à 48 h.")


def main():
    if not os.path.exists(KEYS):
        os.makedirs(FOLDER, mode=0o700, exist_ok=True)
        with os.fdopen(os.open(KEYS, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
            json.dump(TEMPLATE, f, indent=2)
    try:
        with open(KEYS, encoding="utf-8") as f:
            conf = json.load(f)
    except (OSError, ValueError):
        print(json.dumps({"apps": []}))
        return
    conf = conf.get("appstore") or {}
    path = key_of(conf)[0]
    stamp = max(os.path.getmtime(KEYS), os.path.getmtime(path) if path else 0)
    # Une fois par jour : à la première lecture de la journée (ou si les clés changent).
    data = hourly("stats", f"{stamp}:{datetime.date.today()}", lambda: build(conf), age=86400)
    print(json.dumps({"apps": [], **data}, ensure_ascii=False))


if __name__ == "__main__":
    enable() if "--activer" in sys.argv else main()
