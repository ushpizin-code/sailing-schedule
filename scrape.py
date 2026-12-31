"""Reads the club-sailings list from sailor.co.il and writes it as JSON.

data/sailings.json  - remembered between runs (committed only when it changes)
site/data.json      - what the web page loads (rebuilt on every run)
"""
import html, http.cookiejar, json, os, re, sys, time
import urllib.parse, urllib.request
from datetime import datetime, timezone

BASE = "https://sailor.co.il/"
PAGE = BASE + urllib.parse.quote("הפלגותמועדוןפתוחותומודרכות")
STATE, OUT = "data/sailings.json", "site/data.json"

opener = urllib.request.build_opener(
    urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
opener.addheaders = [("User-Agent", "Mozilla/5.0 (compatible; sailing-schedule; hourly personal checker)"),
                     ("Accept-Language", "he")]


def get(url, data=None, tries=3):
    body = urllib.parse.urlencode(data).encode() if data else None
    req = urllib.request.Request(url, data=body)
    if data:
        req.add_header("X-Requested-With", "XMLHttpRequest")
        req.add_header("Referer", PAGE)
    for n in range(tries):
        try:
            with opener.open(req, timeout=40) as r:
                return r.read().decode("utf-8", "replace")
        except OSError as e:
            if n == tries - 1:
                raise
            print("retrying after:", e)
            time.sleep(10 * (n + 1))


def text(fragment):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment)).split())


def field(block, label):
    """Value that follows a label such as 'סניף :' in a list item."""
    for li in re.findall(r"<li\b.*?</li>", block, re.S):
        t = text(li)
        if t.startswith(label):
            return t.split(":", 1)[-1].strip()
    return ""


def parse_cards(markup):
    items = []
    for block in re.split(r"<!--Start Single Yachts Box-->", markup)[1:]:
        head = re.search(r'<h2[^>]*>\s*<a href="([^"]+)"[^>]*>(.*?)</a>', block, re.S)
        when = re.search(r"(\d\d?)/(\d\d?)/(\d{4})\s+(\d\d?):(\d\d)\s*-\s*(\d\d?):(\d\d)", text(block))
        if not head or not when:
            raise ValueError("A sailing card has an unexpected layout")
        link = urllib.parse.quote(html.unescape(head[1]), safe=":/%?=&")
        if not link.startswith(BASE):
            raise ValueError("Unexpected link: " + link)
        d, m, y, h1, m1, h2, m2 = when.groups()
        title = text(head[2])
        topic = re.search(r'</div>\s*<span class="text-truncate">(.*?)</span>\s*<div class="meta-box', block, re.S)
        sid = re.search(r"/S(\d+)", link)
        items.append({
            "id": sid[1] if sid else link,
            "title": title,
            "topic": text(topic[1]) if topic else "",
            "type": "מודרכת" if "מודרכת" in title else "פתוחה" if "פתוחה" in title else "אחר",
            "date": f"{y}-{int(m):02}-{int(d):02}",
            "start": f"{int(h1):02}:{m1}",
            "end": f"{int(h2):02}:{m2}",
            "place": field(block, "סניף"),
            "pier": field(block, "רציף"),
            "boat": field(block, "כלי הש"),
            "soldOut": bool(re.search(r"SOLD\s*OUT", block, re.I)),
            "link": link,
        })
    return items


def fetch_list():
    page = get(PAGE)
    token = re.search(r'_token:\s*"([^"]+)"', page)
    if not token:
        raise ValueError("Security token not found; the site has probably changed")
    items = []
    for tag in re.findall(r"<input[^>]*section_id\[\][^>]*>", page):
        value = re.search(r'\bvalue="?([^\s">]+)', tag)
        kind = re.search(r'data-type="([^"]*)"', tag)
        if not value or not kind:
            continue
        sec, flt, lim = (kind[1].split("_") + ["", ""])[:3]
        if sec != "11":
            continue
        reply = json.loads(get(BASE + "category_data", {
            "_token": token[1], "section_type": sec, "section_id": value[1],
            "section_filter_type": flt, "section_cat_limit": lim}))
        items += parse_cards(reply["html"])
    if not items:
        # Keep the last good list rather than publishing an empty page.
        raise ValueError("No sailings found; the site is empty or has changed")
    return list({i["id"]: i for i in items}.values())


def add_details(item):
    page = get(item["link"])
    if "מאפיינים" not in page:
        raise ValueError("unexpected details page")   # keep what we already know
    item["price"] = field(page, "מחיר")
    item["maxPeople"] = field(page, "מקסימום משתתפים")
    item["instructor"] = field(page, "מדריך")


def details_due(item, hour):
    """Every sailing is re-read each 4 hours, as instructors are often added late."""
    return "instructor" not in item or int(re.sub(r"\D", "", item["id"]) or 0) % 4 == hour % 4


def merge(items, old, now):
    """Carry over remembered facts; stamp new and reopened sailings."""
    known = {i["id"]: i for i in old}
    for i in items:
        prev = known.get(i["id"])
        if prev:
            for k in ("price", "maxPeople", "instructor", "newAt", "reopenedAt"):
                if k in prev:
                    i[k] = prev[k]
            if prev["soldOut"] and not i["soldOut"]:
                i["reopenedAt"] = now
        elif known:            # nothing is "new" on the very first run
            i["newAt"] = now
        if i["soldOut"]:
            i.pop("reopenedAt", None)
    return sorted(items, key=lambda i: (i["date"], i["start"], i["id"]))


def save(path, value):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(value, f, ensure_ascii=False, indent=1)
        f.write("\n")


def main():
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    old = []
    if os.path.exists(STATE):
        with open(STATE, encoding="utf-8") as f:
            old = json.load(f)
    items = merge(fetch_list(), old, now)
    for i in items:
        if details_due(i, int(time.time()) // 3600):
            time.sleep(1)      # be gentle with the site
            try:
                add_details(i)
            except Exception as e:
                print("details skipped for", i["id"], e)
    if items != old:
        save(STATE, items)
    save(OUT, {"checkedAt": now, "source": PAGE, "sailings": items})
    print(len(items), "sailings,", sum(i["soldOut"] for i in items), "sold out")


if __name__ == "__main__":
    sys.exit(main())
