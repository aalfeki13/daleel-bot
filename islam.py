"""ينشر مقتطفات دينية وأسرية من خلاصات RSS على قناة وصفحة حياة، من غير لينكات."""
import html
import json
import os
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

CHANNEL = "@thelifedream"
STATE = "seen_islam.json"
ALUKAH = "https://api.alukah.net/RSS/Rss-Feeds.aspx?t="
AWKAF = "https://awkafonline.gov.eg/friday-sermon"
BALAD = "https://www.elbalad.news"
# المصادر بالدور: (النوع، اسم المصدر، العنوان اللي فوق البوست)
SOURCES = [
    ("social", "شبكة الألوكة", "👨‍👩‍👧 الأسرة والمجتمع"),
    ("balad", "صدى البلد", "🕌 من الأزهر ودار الإفتاء"),
    ("sharia", "شبكة الألوكة", "📖 علم وشريعة"),
    ("awkaf", "وزارة الأوقاف المصرية", "🎙️ من المنبر"),
]
AZHAR = re.compile(r"الأزهر للفتوى|الإفتاء|أمين الفتوى|شيخ الأزهر|مفتي|هيئة كبار العلماء|دعاء|فضل ")
NEWS = re.compile(r"محكمة|المتهم|السجن|النيابة|جنايات|يستقبل|يفتتح|وفد|اجتماع|وزير|مسابقة|وظائف")
# مواضيع حساسة أو خلافية أو مايصحش تتقطع
BLOCKED = re.compile(
    r"جنس|عجز|عادة السرية|زنا|اغتصاب|شذوذ|انتحار|الكفار|كريسماس|الميلاد|النصارى|اليهود|"
    r"الشيعة|الرافضة|الصوفية|البدع|الجهاد|حكم|هل يجوز|حقوق الملكية|PDF|WORD|مسابقة|إصدار")
ASK = [
    "💬 إيه رأيك؟ اكتبلنا في كومنت.",
    "💬 حصل معاك موقف زي ده؟ شاركنا.",
    "💬 لو هتنصح حد بسطر واحد في الموضوع ده، تقوله إيه؟",
    "🤍 ابعتها لحد محتاج يقراها.",
]


def fetch(url, data=None):
    req = urllib.request.Request(url, data=data, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=40) as res:
        return res.read()


def clean(text):
    text = re.sub(r"<[^>]+>", " ", html.unescape(text or ""))
    text = re.sub(r"https?://\S+|www\.\S+", "", text)
    return " ".join(text.split())


def trim(text):
    """يقف عند آخر جملة كاملة لو النص مقطوع."""
    if not text.endswith(("...", "…")):
        return text
    body = text.rstrip(".… ")
    end = max(body.rfind(mark) for mark in ".!؟")
    if end > 100:
        return body[:end + 1]
    return body.rsplit(" ", 1)[0] + "…"


def read_feed(url):
    for item in ET.fromstring(fetch(url)).iter("item"):
        title = clean(item.findtext("title"))
        body = clean(item.findtext("description"))
        if len(body) >= 100 and not BLOCKED.search(title + " " + body):
            yield title, trim(body)


def meta(page, name):
    match = (re.search(rf'property=["\']{name}["\'][^>]*content="([^"]*)"', page)
             or re.search(rf'content="([^"]*)"[^>]*property=["\']{name}["\']', page))
    return clean(match.group(1)) if match else ""


def article(url):
    """العنوان وأول فقرات المقال (لحد حوالي 700 حرف)."""
    page = fetch(url).decode("utf-8", "replace")
    page = re.sub(r"(?s)<(script|style)\b.*?</\1>", " ", page)
    title = meta(page, "og:title")
    body = ""
    for raw in re.findall(r"(?s)<p\b[^>]*>(.*?)</p>", page):
        para = clean(raw)
        if len(para) < 60:
            continue
        if body and len(body) + len(para) > 700:
            break
        body = f"{body}\n\n{para}" if body else para
    body = body or meta(page, "og:description")
    if len(body) > 900:
        body = trim(body[:900] + "...")
    return title, body


def candidates(kind):
    """مقالات المصدر: (مفتاح، دالة بترجع العنوان والنص)."""
    if kind in ("social", "sharia"):
        for title, body in read_feed(ALUKAH + kind.title()):
            yield title, lambda t=title, b=body: (t, b)
        return
    page = fetch(AWKAF if kind == "awkaf" else BALAD + "/category/14").decode("utf-8", "replace")
    if kind == "awkaf":
        found = re.findall(r'href="((?:https://awkafonline\.gov\.eg)?/friday-sermon/post/[^"#?]+)"', page)
        urls = [urllib.parse.urljoin(AWKAF, urllib.parse.quote(u, safe=":/%")) for u in found]
    else:
        ids = re.findall(r'href=["\'](?:https?://(?:www\.)?elbalad\.news)?/(\d{6,9})["\'/]', page)
        urls = [f"{BALAD}/{i}" for i in sorted(set(ids), key=int, reverse=True)]
    for url in list(dict.fromkeys(urls))[:25]:
        yield url, lambda u=url: article(u)


def pick(kind, seen):
    opened = 0
    for key, load in candidates(kind):
        if key in seen:
            continue
        title, body = load()
        opened += 1
        bad = BLOCKED.search(title) if kind == "awkaf" else NEWS.search(title)
        if kind == "balad":
            bad = bad or not AZHAR.search(title)
        if title and len(body) >= 100 and not bad:
            return key, title, body
        seen.append(key)
        if opened >= 15:
            break
    return None


def main():
    token = os.environ.get("BOT_TOKEN", "").strip()
    page = os.environ.get("HAYAT_PAGE_ID", "").strip()
    page_token = os.environ.get("HAYAT_TOKEN", "").strip()
    try:
        with open(STATE) as f:
            state = json.load(f)
    except FileNotFoundError:
        state = {"seen": [], "turn": 0}

    turn, seen = state["turn"], state["seen"]
    start = turn % len(SOURCES)
    for kind, source, header in SOURCES[start:] + SOURCES[:start]:
        try:
            found = pick(kind, seen)
        except (OSError, ValueError, ET.ParseError) as err:
            print("تعذر قراءة", source, getattr(err, "code", type(err).__name__))
            continue
        if found:
            break
        print(source, ": مفيش جديد")
    else:
        print("مفيش جديد دلوقتي")
        return

    key, title, body = found
    ask = ASK[turn % len(ASK)]
    text = [
        f"{header}\n\n🔹 {title}\n\n{body}\n\n📚 المصدر: {source}\n\n{ask}",
        f"✨ {title} ✨\n\n{body}\n\n— {source}\n\n{ask}",
        f"{header}\n━━━━━━━━━━\n{title}\n━━━━━━━━━━\n\n{body}\n\n({source})\n{ask}",
    ][turn % 3]
    try:
        fetch(f"https://api.telegram.org/bot{token}/sendMessage",
              urllib.parse.urlencode({"chat_id": CHANNEL, "text": text}).encode())
    except OSError as err:
        raise SystemExit(f"فشل النشر على تليجرام: {getattr(err, 'code', '')}")
    print("تليجرام ✅", source, "|", title)
    with open(STATE, "w") as f:
        json.dump({"seen": (seen + [key])[-3000:], "turn": turn + 1}, f)
    try:
        fetch(f"https://graph.facebook.com/v27.0/{page}/feed",
              urllib.parse.urlencode({"message": text, "access_token": page_token}).encode())
        print("فيسبوك ✅")
    except OSError as err:
        print("فشل الفيس", getattr(err, "code", ""))


if __name__ == "__main__":
    main()
