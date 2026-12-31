"""Adds calendar links to site/data.json and writes one .ics file per sailing."""
import json, os, re
from datetime import datetime, timezone
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

ISRAEL = ZoneInfo("Asia/Jerusalem")
ADDRESS = {"יפו": "רציף העליה השניה 10, נמל יפו", "הרצליה": "הצדף 1, מרינה הרצליה"}


def utc(day, hour):
    local = datetime.fromisoformat(f"{day}T{hour}").replace(tzinfo=ISRAEL)
    return local.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def fold(line):
    """Calendar files allow at most 75 bytes per line."""
    out, size = "", 0
    for ch in line:
        n = len(ch.encode())
        if size + n > 73:
            out, size = out + "\r\n ", 1
        out, size = out + ch, size + n
    return out


def esc(value):
    return re.sub(r"([\\;,])", r"\\\1", value).replace("\n", "\\n")


def add_links(s, stamp):
    name = "הפלגה: " + (s["topic"] or s["title"])
    where = ADDRESS.get(s["place"], s["place"]) + (f", רציף {s['pier']}" if s["pier"] else "")
    notes = f"{s['title']}\nכלי שיט: {s['boat']}\nההוספה ליומן אינה הזמנה. להזמנה ולפרטים:\n{s['link']}"
    start, end = utc(s["date"], s["start"]), utc(s["date"], s["end"])
    uid = re.sub(r"\W", "", s["id"])
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//sailing-schedule//HE", "METHOD:PUBLISH",
             "BEGIN:VEVENT", f"UID:sailing-{uid}@sailing-schedule", f"DTSTAMP:{stamp}",
             f"DTSTART:{start}", f"DTEND:{end}", "SUMMARY:" + esc(name), "LOCATION:" + esc(where),
             "DESCRIPTION:" + esc(notes), "URL:" + s["link"], "END:VEVENT", "END:VCALENDAR"]
    s["ics"] = f"cal/{uid}.ics"
    s["gcal"] = "https://calendar.google.com/calendar/render?" + urlencode({
        "action": "TEMPLATE", "text": name, "dates": f"{start}/{end}", "location": where, "details": notes})
    with open("site/" + s["ics"], "w", encoding="utf-8", newline="") as f:
        f.write("\r\n".join(map(fold, lines)) + "\r\n")


os.makedirs("site/cal", exist_ok=True)
with open("site/data.json", encoding="utf-8") as f:
    data = json.load(f)
stamp = re.sub(r"[-:]", "", data["checkedAt"])
for sailing in data["sailings"]:
    add_links(sailing, stamp)
with open("site/data.json", "w", encoding="utf-8") as f:
    json.dump(data, f, ensure_ascii=False)
