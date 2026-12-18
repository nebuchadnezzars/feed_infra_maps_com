"""Poll the Infra Maps RSS feed and send new CVEs to Zoom Team Chat."""
import argparse
import json
import re
import sqlite3
import time
from datetime import timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from urllib.request import Request, urlopen, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError
from lxml import etree

# Private credentials: do not share or commit this file.
ZOOM_WEBHOOK_URL = "https://integrations.zoom.us/chat/webhooks/incomingwebhook/<>"
ZOOM_WEBHOOK_TOKEN = "<>"

FEED_URL = "https://feed.infra-maps.com/feed.xml"
DB_PATH = Path(__file__).resolve().with_name("sent_cves_live.sqlite3")
DEFAULT_INTERVAL = 30
SEND_DELAY = 1
TR_TZ = timezone(timedelta(hours=3))
SEVERITY_STYLES = {
    "critical": "🔴",
    "high": "🟠",
    "medium": "🟡",
    "low": "🟢",
}


def parse_feed(raw):
    def parse(data):
        parser = etree.XMLParser(
            resolve_entities=False, no_network=True, load_dtd=False
        )
        root = etree.fromstring(data, parser)
        if root.getroottree().docinfo.doctype:
            raise ValueError("Unexpected DTD in RSS feed")
        return root

    try:
        root = parse(raw)
    except etree.XMLSyntaxError:
        # Handle unescaped comparison signs and ampersands, as found
        # in the supplied RSS sample. Fail if it is still invalid.
        fixed = raw.decode("utf-8-sig")
        fixed = re.sub(r"<(?=[=\s\d])", "&lt;", fixed)
        fixed = re.sub(
            r"&(?!amp;|lt;|gt;|quot;|apos;|#\d+;|#x[0-9a-fA-F]+;)",
            "&amp;", fixed,
        )
        root = parse(fixed.encode("utf-8"))
        print("Warning: repaired invalid XML characters.")

    if root.tag != "rss" or root.find("channel") is None:
        raise ValueError("Unexpected RSS structure")

    items = []
    for item in root.findall("./channel/item"):
        def get(tag):
            return " ".join(item.findtext(tag, "").split())

        link = get("link")
        title = get("title")
        guid = get("guid") or link
        severity = get("category").lower() or "unknown"
        published = get("pubDate")

        url = urlsplit(link)
        if not link or url.scheme != "https" or url.netloc != "feed.infra-maps.com":
            continue

        match = re.search(r"\bCVE-\d{4}-\d{4,}\b", link + " " + title, re.I)
        cve = match.group().upper() if match else ""
        if not title:
            description = get("description")
            summary = description[:180].rstrip() + ("…" if len(description) > 180 else "")
            title = f"{cve or guid}: {summary or 'Title unavailable in feed'}"

        try:
            dt = parsedate_to_datetime(published)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            date = dt.astimezone(TR_TZ).strftime("%d.%m.%Y %H:%M (TR)")
            order = dt.timestamp()
        except (ValueError, TypeError, OverflowError):
            date = published or "Unknown"
            order = 0

        items.append({
            "id": cve or guid,
            "title": title,
            "severity": severity,
            "link": link,
            "date": date,
            "order": order,
        })

    return sorted(items, key=lambda x: x["order"], reverse=True)


def make_payload(item):
    severity = item["severity"]
    emoji = SEVERITY_STYLES.get(severity, "⚪")
    return {
        "🚨 Vulnerability": item["title"],
        "Severity": f"{emoji} {severity.upper()}",
        "Published (TR)": item["date"],
        "Details": item["link"],
    }


def post_to_zoom(payload):
    endpoint = ZOOM_WEBHOOK_URL
    token = ZOOM_WEBHOOK_TOKEN
    if not endpoint or not token:
        raise ValueError("Check ZOOM_WEBHOOK_URL and ZOOM_WEBHOOK_TOKEN in the script.")

    parts = urlsplit(endpoint)
    if parts.scheme != "https" or parts.netloc != "integrations.zoom.us":
        raise ValueError("Use the official HTTPS Zoom Incoming Webhook endpoint.")
    params = [(k, v) for k, v in parse_qsl(parts.query) if k != "format"]
    params.append(("format", "fields"))
    endpoint = urlunsplit(parts._replace(query=urlencode(params)))

    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None

    request = Request(
        endpoint,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Authorization": token, "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with build_opener(NoRedirect()).open(request, timeout=20) as response:
            if not 200 <= response.status < 300:
                raise RuntimeError(f"Zoom webhook returned HTTP {response.status}.")
    except HTTPError as exc:
        raise RuntimeError(f"Zoom webhook returned HTTP {exc.code}.") from None
    except (URLError, TimeoutError):
        # Avoid logging the endpoint or credentials.
        raise RuntimeError("Zoom webhook request failed.") from None


def send_to_zoom(item):
    post_to_zoom(make_payload(item))


def load_items(feed_file=None):
    if feed_file:
        raw = feed_file.read_bytes()
    else:
        limit = 5 * 1024 * 1024
        with urlopen(Request(FEED_URL, headers={"User-Agent": "SecurityRSSBot/2.0"}),
                     timeout=20) as response:
            raw = response.read(limit + 1)
        if len(raw) > limit:
            raise RuntimeError("RSS feed exceeded the size limit.")

    items = parse_feed(raw)
    if not items:
        raise RuntimeError("No valid RSS items found; no notifications sent.")
    return items


def deliver_new(items):
    # On the very first run the table is empty, so every current item is sent.
    # Each successful delivery is recorded before the next item is attempted.
    # Restarts therefore send only previously unseen CVEs.
    count = 0
    with sqlite3.connect(DB_PATH) as db:
        db.execute("CREATE TABLE IF NOT EXISTS sent (id TEXT PRIMARY KEY)")
        for item in reversed(items):
            if db.execute("SELECT 1 FROM sent WHERE id = ?", (item["id"],)).fetchone():
                continue
            send_to_zoom(item)
            db.execute("INSERT INTO sent VALUES (?)", (item["id"],))
            db.commit()
            count += 1
            print(f"Sent: {item['id']} | {item['severity'].upper()}", flush=True)
            time.sleep(SEND_DELAY)
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--ping", action="store_true", help="Test the Zoom webhook only")
    mode.add_argument("--preview", action="store_true", help="Print latest notification JSON")
    mode.add_argument("--test", action="store_true", help="Post only the latest CVE (not recorded)")
    mode.add_argument("--watch", action="store_true", help="Continuously poll (default)")
    parser.add_argument("--feed-file", type=Path, help="Offline RSS sample")
    parser.add_argument("--interval", type=int, default=DEFAULT_INTERVAL,
                        help="Polling interval in seconds (default: 30)")
    args = parser.parse_args()
    if args.interval < 10:
        parser.error("--interval must be at least 10 seconds")

    if args.ping:
        post_to_zoom({"Status": "✅ Security RSS Bot connected."})
        print("Zoom connection test sent.")
        return
    if args.preview or args.test:
        items = load_items(args.feed_file)
        if args.preview:
            print(json.dumps(make_payload(items[0]), ensure_ascii=False, indent=2))
            print(f"Parsed {len(items)} RSS items.")
        else:
            send_to_zoom(items[0])
            print(f"Test notification sent: {items[0]['id']}")
        return

    print("Security RSS Bot started.", flush=True)
    print(f"Database: {DB_PATH.name}", flush=True)
    print(f"First run: send all current CVEs; later: only unseen CVEs.", flush=True)
    print(f"Checking RSS every {args.interval} seconds. Ctrl+C to stop.", flush=True)

    try:
        while True:
            checked_at = time.strftime("%H:%M:%S")
            try:
                items = load_items(args.feed_file)
                count = deliver_new(items)
                print(f"[{checked_at}] Feed: {len(items)} | New notifications: {count}", flush=True)
            except RuntimeError as exc:
                # post_to_zoom raises sanitized messages, including HTTP status.
                print(f"[{checked_at}] {exc} Retrying on the next poll.", flush=True)
            except HTTPError as exc:
                print(f"[{checked_at}] RSS HTTP {exc.code}; retrying.", flush=True)
            except (ValueError, OSError, etree.XMLSyntaxError, sqlite3.Error) as exc:
                print(f"[{checked_at}] Poll failed ({type(exc).__name__}); retrying.", flush=True)
            time.sleep(args.interval)
    except KeyboardInterrupt:
        print("\nBot stopped.")


if __name__ == "__main__":
    main()
