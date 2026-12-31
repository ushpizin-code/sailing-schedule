"""Sends one phone notification (through ntfy) when sailings are added or reopen.

The channel name comes from the repository secret NTFY_TOPIC, so it stays private.
"""
import json, os, time, urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

SERVER = os.environ.get("NTFY_SERVER", "https://ntfy.sh")
SITE = "https://ushpizin-code.github.io/sailing-schedule/"
DAYS = ["ב׳", "ג׳", "ד׳", "ה׳", "ו׳", "שבת", "א׳"]
SHOWN = 8


def line(s):
    d = datetime.fromisoformat(s["date"])
    label = "התפנה מקום: " if s["reopened"] else ""
    return (f"{label}{s['topic'] or s['title']} · {DAYS[d.weekday()]} {d.day}.{d.month} "
            f"{s['start']}, {s['place']}")


def find_news(data, now):
    """Bookable sailings that this very check found to be new or reopened."""
    news = []
    for s in data["sailings"]:
        reopened = s.get("reopenedAt") == data["checkedAt"]
        fresh = s.get("newAt") == data["checkedAt"]
        if (fresh or reopened) and not s["soldOut"] and f"{s['date']}T{s['start']}" > now:
            news.append({**s, "reopened": reopened})
    return news


def message(news):
    if len(news) == 1:
        s = news[0]
        return ("התפנה מקום בהפלגה" if s["reopened"] else "הפלגה חדשה",
                line({**s, "reopened": False}), s["link"])
    text = "\n".join(line(s) for s in news[:SHOWN])
    if len(news) > SHOWN:
        text += f"\nועוד {len(news) - SHOWN}"
    return f"{len(news)} הפלגות חדשות או שהתפנו", text, SITE


def send(topic, title, text, link, quiet):
    body = json.dumps({"topic": topic, "title": title, "message": text, "click": link,
                       "tags": ["sailboat"], "priority": 2 if quiet else 4}).encode()
    for wait in (15, 60, 0):
        try:
            req = urllib.request.Request(SERVER, data=body, headers={"Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=30).close()
            return print("Notification sent")
        except OSError as e:
            print("Notification failed:", e)
            if not wait:
                raise
            time.sleep(wait)


def main():
    topic = os.environ.get("NTFY_TOPIC", "").strip()
    if not topic:
        return print("NTFY_TOPIC is not set, so notifications are off")
    clock = datetime.now(ZoneInfo("Asia/Jerusalem"))
    quiet = clock.hour >= 23 or clock.hour < 7      # arrives silently at night
    if os.environ.get("SEND_TEST") == "true":
        send(topic, "בדיקה: ההתראות פועלות", "כאן יופיעו הפלגות חדשות והפלגות שהתפנה בהן מקום.", SITE, False)
    with open("site/data.json", encoding="utf-8") as f:
        news = find_news(json.load(f), clock.strftime("%Y-%m-%dT%H:%M"))
    if not news:
        return print("Nothing new")
    send(topic, *message(news), quiet)


if __name__ == "__main__":
    main()
