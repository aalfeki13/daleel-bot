"""ينشر مقتطفات دينية وأسرية من مواقع مصرية على قناة وصفحة حياة، من غير لينكات."""
import html
import json
import os
import re
import urllib.parse
import urllib.request

CHANNEL = "@thelifedream"
STATE = "seen_islam.json"
BALAD = "https://www.elbalad.news"
MASRAWY = "https://www.masrawy.com/islameyat/others-islamic_ppl_news/section/63/إسلاميات"
YOUM7 = "https://www.youm7.com/Tags/Index?id=169973&tag=فتاوى-دار-الإفتاء"
# صفحة كل مصدر، وشكل لينكات المقالات فيها
PAGES = {
    "balad": (BALAD + "/category/14",
              r'href=["\'](?:https?://(?:www\.)?elbalad\.news)?(/\d{6,9})["\'/]'),
    "masrawy": (MASRAWY, r'href=["\']((?:https?://(?:www\.)?masrawy\.com)?/[Ii]slameyat/[^"\']*?/details/[^"\'#?]+)'),
    "youm7": (YOUM7, r'href=["\']((?:https?://(?:www\.)?youm7\.com)?/story/[^"\'#?]+)'),
}
# المصادر بالدور: (النوع، اسم المصدر، العنوان اللي فوق البوست)
SOURCES = [
    ("balad", "صدى البلد", "🕌 من الأزهر ودار الإفتاء"),
    ("masrawy", "مصراوي", "🌿 إسلاميات"),
    ("youm7", "اليوم السابع", "📖 سؤال وجواب"),
]
AZHAR = re.compile(r"الأزهر|الإفتاء|أمين الفتوى|مفتي|كبار العلماء|دعاء|فضل |خطبة|هل يجوز|ما حكم|"
                   r"الصلاة|الصيام|الزكاة|الوالدين|الأسرة|الأبناء|الزوج")
NEWS = re.compile(r"محكمة|المتهم|السجن|النيابة|جنايات|يستقبل|يفتتح|وفد|اجتماع|وزير|مسابقة|وظائف|مباراة")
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


def strip_site(text):
    """يشيل أي جملة فيها اسم الموقع."""
    names = r"صدى البلد|مصراوي|اليوم السابع"
    text = re.sub(rf"\s*[-|]\s*(?:{names})\s*$", "", text)
    lines = []
    for line in text.split("\n"):
        kept = [s for s in re.split(r"(?<=[.!؟:])\s+", line) if not re.search(names, s)]
        lines.append(" ".join(kept))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def candidates(kind):
    """مقالات المصدر: (مفتاح، دالة بترجع العنوان والنص)."""
    listing, pattern = PAGES[kind]
    page = fetch(urllib.parse.quote(listing, safe=":/?=&%")).decode("utf-8", "replace")
    urls = [urllib.parse.urljoin(listing, urllib.parse.quote(html.unescape(u), safe=":/%"))
            for u in re.findall(pattern, page)]
    for url in list(dict.fromkeys(urls))[:30]:
        yield url, lambda u=url: article(u)


def pick(kind, seen):
    opened = 0
    for key, load in candidates(kind):
        if key in seen:
            continue
        title, body = load()
        opened += 1
        bad = NEWS.search(title) or not AZHAR.search(title)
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
        except (OSError, ValueError) as err:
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
    title, body = strip_site(title), strip_site(body)
    # العنوان اللي فوق حسب الكلام نفسه
    if re.search(r"الأزهر|الإفتاء|أمين الفتوى|مفتي", title + body):
        header = "🕌 من الأزهر ودار الإفتاء"
    else:
        header = ["🌿 من هدي الإسلام", "📖 فقه وأحكام", "🤍 ديننا وحياتنا"][turn % 3]
    text = [
        f"{header}\n\n🔹 {title}\n\n{body}\n\n{ask}",
        f"{header}\n\n✨ {title} ✨\n\n{body}\n\n{ask}",
        f"{header}\n━━━━━━━━━━\n{title}\n━━━━━━━━━━\n\n{body}\n\n{ask}",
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
