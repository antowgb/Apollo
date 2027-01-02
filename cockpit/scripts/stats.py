#!/usr/bin/env python3
"""App figures, read from App Store Connect (read only), once a day.

The .p8 key goes in ~/.config/apollo/ and the identifiers in ~/.config/apollo/keys.json (outside the repository).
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
flaky = []  # reads that failed for a temporary reason


def call(url, token, raw=False):
    """The error never contains the key. 404 on a report: no sales that day."""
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
        why = {401: "key rejected", 403: "insufficient rights", 429: "too many requests"}.get(exc.code, f"error {exc.code}")
        raise RuntimeError(why) from None
    except (OSError, ValueError):
        flaky.append(url)
        raise RuntimeError("unreachable") from None


STATES = {"READY_FOR_SALE": ("Live", "ok"), "READY_FOR_DISTRIBUTION": ("Live", "ok"),
          "WAITING_FOR_REVIEW": ("Waiting for review", "wait"), "IN_REVIEW": ("In review", "wait"),
          "PENDING_DEVELOPER_RELEASE": ("Approved, to release", "wait"), "PREPARE_FOR_SUBMISSION": ("In preparation", ""),
          "REJECTED": ("Rejected", "bad"), "METADATA_REJECTED": ("Metadata rejected", "bad"), "INVALID_BINARY": ("Invalid binary", "bad"),
          "DEVELOPER_REJECTED": ("Withdrawn by you", "")}


def key_of(conf):
    """The .p8 file and its identifier: Apple puts it in the name, AuthKey_XXXXXXXXXX.p8."""
    path = os.path.expanduser(conf.get("key_file") or "")
    if not os.path.isfile(path):
        path = max(glob.glob(FOLDER + "/*.p8"), key=os.path.getmtime, default="")  # the latest one dropped there
    named = re.search(r"AuthKey_([A-Z0-9]+)\.p8$", path)
    return path, conf.get("key_id") or (named[1] if named else "")


DAYS = 14  # the curve; the figures shown cover the last 7 days


def report(token, vendor, day):
    """The useful rows of a day, kept on disk: a published report no longer changes."""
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
        first = bool(re.fullmatch(r"F?1[A-Z-]*", row.get("Product Type Identifier", "")))  # first download
        rows.append([sku, units if first else 0, units * float(row.get("Developer Proceeds") or 0),
                     (row.get("Currency of Proceeds") or "").strip()])
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(rows, f)
    return rows


def sales(token, vendor, store, ids):
    """Downloads per day and revenue for the week. Without access to sales: None, nothing to show."""
    today = datetime.date.today()
    latest, last_rows = None, None
    try:
        for back in range(1, DAYS + 1):
            day = today - datetime.timedelta(days=back)
            rows = report(token, vendor, day)
            if rows is not None:
                latest, last_rows = day, rows
                break
        if latest is None:
            return None
        published = []  # (date, rows), oldest first
        for offset in range(DAYS - 1, -1, -1):
            day = latest - datetime.timedelta(days=offset)
            rows = last_rows if offset == 0 else report(token, vendor, day)
            published.append((str(day), [r for r in rows or [] if ids.get(r[0])]))
    except (RuntimeError, OSError, ValueError):
        return None
    daily = [round(sum(r[1] for r in rows)) for _, rows in published]
    money, per_app = {}, {}
    for _, rows in published[-7:]:  # the same 7 days for the total and for each app
        for sku, units, gain, currency in rows:
            per_app[ids[sku]] = per_app.get(ids[sku], 0) + units
            if gain:
                money[currency] = money.get(currency, 0) + gain
    for name, row in store.items():
        row["downloads"] = round(per_app.get(name, 0))
    return {"daily": daily, "days": [d for d, _ in published], "from": published[-7:][0][0], "to": published[-1][0],
            "week": sum(daily[-7:]), "before": sum(daily[:-7]),
            "money": [{"currency": c, "amount": round(v, 2)} for c, v in sorted(money.items(), key=lambda x: -x[1])[:2]]}


def rating(token, app, row):
    """Average rating and number of written reviews (the last 200), and the most recent one."""
    reviews = call(f"{BASE}/apps/{app}/customerReviews?sort=-createdDate&limit=200", token)["data"]
    if not reviews:
        return
    stars = [r["attributes"].get("rating", 0) for r in reviews]
    a = reviews[0]["attributes"]
    row.update(rating=round(sum(stars) / len(stars), 1), reviews=len(stars),
               review=f"{'★' * a.get('rating', 0)} {a.get('title') or a.get('body') or ''}".strip())


# Impressions and conversion: Apple's "Analytics" reports. One request per app, made only once with
# an Admin key (--enable), then daily files with a 24 to 48 h delay.
REPORTS = (("APP_STORE_ENGAGEMENT", "Discovery and Engagement", "Event", "Impression", "impressions"),
           ("COMMERCE", "Downloads", "Download Type", "First-time download", "downloads"))


def pages(url, token):
    while url:
        page = call(url, token)
        yield from page["data"]
        url = (page.get("links") or {}).get("next")


def segment_rows(token, instance, column, wanted):
    """Total per date for an instance; kept on disk, a published instance no longer changes."""
    slug = re.sub(r"[^a-z0-9]+", "-", wanted.lower()).strip("-")
    path = f"{CACHE}/analytics/{instance}-{slug}.json"
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        pass
    days = {}
    target = wanted.lower()
    for segment in pages(f"{BASE}/analyticsReportInstances/{instance}/segments", token):
        # Signed download address: it does not receive the key.
        with urllib.request.urlopen(segment["attributes"]["url"], timeout=30) as r:
            text = gzip.decompress(r.read()).decode("utf-8")
        for row in csv.DictReader(io.StringIO(text), delimiter="\t"):
            if (row.get(column) or "").lower() == target:
                days[row["Date"]] = days.get(row["Date"], 0) + int(float(row.get("Counts") or 0))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(days, f)
    return days


def funnel(token, app):
    """Impressions and first downloads per day, over the last published week. {}: nothing yet."""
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
        print(f"App Store: {type(exc).__name__} {exc if isinstance(exc, RuntimeError) else ''}", file=sys.stderr)
        return None  # offline at startup, for instance: do not keep an empty result for an hour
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
            print(f"Analytics {name}: {exc}", file=sys.stderr)
    found = sales(token, conf["vendor_number"], store, ids) if conf.get("vendor_number") else None
    apps = sorted(store.values(), key=lambda r: (-r.get("downloads", 0), r["name"].lower()))
    return {"apps": apps, **({"sales": found} if found else {}), **({"partial": True} if flaky else {})}


def enable():
    """Run once, with an Admin key: asks Apple for the daily reports of each app."""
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
            print(f"{name}: enabled")
        except urllib.error.HTTPError as exc:
            why = {403: "an Admin key is required", 409: "already enabled"}.get(exc.code, f"error {exc.code}")
            print(f"{name}: {why}")
    print("The first figures arrive in 24 to 48 hours.")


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
    stamp = max(os.path.getmtime(KEYS), os.path.getmtime(path) if path else 0, os.path.getmtime(__file__))
    # Once a day: on the first read of the day (or if the keys change).
    data = hourly("stats", f"{stamp}:{datetime.date.today()}", lambda: build(conf), age=86400)
    print(json.dumps({"apps": [], **data}, ensure_ascii=False))


if __name__ == "__main__":
    enable() if {"--enable", "--activer"} & set(sys.argv) else main()  # --activer: former French name
