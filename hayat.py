"""ينقل بوستات قناة حياة (تليجرام) لصفحة الفيسبوك من غير روابط."""
import json
import os
import re
import urllib.parse
import urllib.request
from html.parser import HTMLParser

CHANNEL = "thelifedream"
PAGE_ID = os.environ.get("HAYAT_PAGE_ID", "").strip()
TOKEN = os.environ.get("HAYAT_TOKEN", "").strip()
STATE_FILE = "seen_hayat.json"
MAX_PER_RUN = 5


class Channel(HTMLParser):
    """يطلّع البوستات من صفحة المعاينة العامة للقناة."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.posts = {}
        self.current = None
        self.depth = 0  # أكبر من صفر = إحنا جوه نص البوست

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        classes = (a.get("class") or "").split()
        if a.get("data-post", "").startswith(CHANNEL + "/"):
            number = int(a["data-post"].split("/")[1])
            self.current = self.posts.setdefault(number, {"text": "", "photos": []})
            self.depth = 0
        if self.current is None:
            return
        if tag == "br":
            if self.depth:
                self.current["text"] += "\n"
        elif self.depth:
            if tag == "div":
                self.depth += 1
        elif tag == "div" and "js-message_text" in classes:
            self.depth = 1
        if "tgme_widget_message_photo_wrap" in classes:
            found = re.search(r"background-image:url\('([^']+)'\)", a.get("style") or "")
            if found:
                self.current["photos"].append(found.group(1))

    def handle_endtag(self, tag):
        if self.depth and tag == "div":
            self.depth -= 1

    def handle_data(self, data):
        if self.depth:
            self.current["text"] += data


def clean(text):
    """يشيل الروابط ويوزرات تليجرام."""
    text = re.sub(r"(https?://|www\.)\S+", "", text)
    text = re.sub(r"\b(t\.me|telegram\.me|bit\.ly|youtu\.be|wa\.me)/\S+", "", text, flags=re.I)
    text = re.sub(r"(?<![\w.])@[A-Za-z]\w{3,}", "", text)
    lines = [line.rstrip() for line in text.split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def graph(path, **params):
    params["access_token"] = TOKEN
    data = urllib.parse.urlencode(params).encode()
    with urllib.request.urlopen(
        f"https://graph.facebook.com/v27.0/{PAGE_ID}/{path}", data, timeout=90
    ) as res:
        return json.load(res)


def publish(text, photos):
    if not photos:
        graph("feed", message=text)
    elif len(photos) == 1:
        graph("photos", url=photos[0], caption=text)
    else:
        media = {}
        for i, url in enumerate(photos[:10]):
            photo_id = graph("photos", url=url, published="false")["id"]
            media[f"attached_media[{i}]"] = json.dumps({"media_fbid": photo_id})
        graph("feed", message=text, **media)


def fetch():
    req = urllib.request.Request(f"https://t.me/s/{CHANNEL}",
                                 headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as res:
        parser = Channel()
        parser.feed(res.read().decode("utf-8", "replace"))
    return parser.posts


def main():
    if not PAGE_ID or not TOKEN:
        print("لسه أسرار صفحة حياة ماتضافتش")
        return
    posts = fetch()
    if not posts:
        raise SystemExit("ملقيتش بوستات في صفحة القناة")
    try:
        with open(STATE_FILE) as f:
            last = json.load(f)["last"]
    except FileNotFoundError:
        # أول تشغيل: ننشر آخر بوست بس للتجربة
        ready = [n for n, p in posts.items() if clean(p["text"]) or p["photos"]]
        last = max(ready or posts) - 1

    posted = 0
    for number in sorted(n for n in posts if n > last):
        if posted >= MAX_PER_RUN:
            break
        text, photos = clean(posts[number]["text"]), posts[number]["photos"]
        if text or photos:
            try:
                publish(text, photos)
                posted += 1
            except Exception as err:
                print("فشل نشر البوست", number, type(err).__name__)
                break
        last = number

    with open(STATE_FILE, "w") as f:
        json.dump({"last": last}, f)
    print("اتنشر:", posted)


if __name__ == "__main__":
    main()
