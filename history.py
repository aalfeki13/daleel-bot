"""بوت أخبار الحضارة المصرية: يقرا المواقع وينشر العنوان والرابط على صفحة الفيسبوك."""
import json
import os
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

PAGE_ID = os.environ.get("HIST_PAGE_ID", "").strip()
TOKEN = os.environ.get("HIST_TOKEN", "").strip()

FEEDS = [
    "https://www.shorouknews.com/Culture/rss",
    "https://www.shorouknews.com/egypt/rss",
    "https://www.shorouknews.com/local/rss",
    "https://www.elbalad.news/rss.aspx",
    # مواقع أجنبية متخصصة في الآثار (عناوينها إنجليزي)
    "https://archaeologymag.com/news/feed/",
    "https://sciencedaily.com/rss/fossils_ruins/ancient_civilizations.xml",
    "https://phys.org/rss-feed/science-news/archaeology-fossils/",
]
SEEN_FILE = "seen_history.json"
MAX_PER_RUN = 2
WORDS = ("فرعوني", "الفرعونية", "الحضارة المصرية", "مصر القديمة", "المصرية القديمة",
         "المصريين القدماء", "المصري القديم", "توت عنخ", "رمسيس الثاني", "حتشبسوت",
         "نفرتيتي", "أخناتون", "مومياء", "مومياوات", "سقارة", "المتحف المصري",
         "كشف أثري", "اكتشاف أثري", "مقبرة أثرية", "المجلس الأعلى للآثار",
         "معبد الكرنك", "معبد الأقصر", "أبو سمبل", "هرم خوفو", "أهرامات الجيزة",
         "هيروغليف")
SKIP = ("مباراة", "منتخب", "الزمالك", "الأهلي", "صلاح", "بيراميدز", "أسعار")


ENGLISH = re.compile(r"\b(egypt|egyptian|egyptians|pharaoh|pharaohs|pharaonic|tutankhamun|luxor|saqqara)\b", re.I)


def wanted(title):
    if ENGLISH.search(title):
        return True
    return any(w in title for w in WORDS) and not any(w in title for w in SKIP)


def words(title):
    for mark in "..،:؛|()\"'«»!؟-":
        title = title.replace(mark, " ")
    return {w for w in title.split() if len(w) > 2}


def same_news(a, b):
    x, y = words(a), words(b)
    return bool(x and y) and len(x & y) / len(x | y) >= 0.6


def read_feed(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (history-bot)"})
    with urllib.request.urlopen(req, timeout=60) as res:
        root = ET.fromstring(res.read())
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        if title and link:
            yield title, link


def publish(title, link):
    head = "من موقع أجنبي متخصص:\n" if ENGLISH.search(title) else ""
    post = f"🏛️ {head}{title}\n\n#الحضارة_المصرية #مصر_القديمة"
    data = urllib.parse.urlencode(
        {"message": post, "link": link, "access_token": TOKEN}).encode()
    urllib.request.urlopen(
        f"https://graph.facebook.com/v27.0/{PAGE_ID}/feed", data, timeout=60).close()


def main():
    if not PAGE_ID or not TOKEN:
        print("لسه أسرار صفحة التاريخ ماتضافتش")
        return
    try:
        with open(SEEN_FILE, encoding="utf-8") as f:
            seen = json.load(f)
        first_run = False
    except FileNotFoundError:
        seen, first_run = [], True

    posted = 0
    for url in FEEDS:
        try:
            items = list(read_feed(url))
        except Exception as err:
            print("تعذر قراءة المصدر:", url, type(err).__name__)
            continue
        for title, link in items:
            if not wanted(title) or any(
                    link == old[1] or same_news(title, old[0]) for old in seen):
                continue
            # أول تشغيل: ننشر خبر واحد للتجربة ونحفظ الباقي
            if not first_run or posted == 0:
                if posted >= MAX_PER_RUN:
                    break
                try:
                    publish(title, link)
                    posted += 1
                except Exception as err:
                    print("فشل النشر:", type(err).__name__)
                    continue
            seen.append([title, link])

    if seen:
        with open(SEEN_FILE, "w", encoding="utf-8") as f:
            json.dump(seen[-1000:], f, ensure_ascii=False)
    print("اتنشر:", posted)


if __name__ == "__main__":
    main()
