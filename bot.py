"""بوت دليلك للوظائف: ابعت له الإعلان على تليجرام، ينشره على القناة وصفحة الفيسبوك."""
import json
import os
import re
import xml.etree.ElementTree as ET
import urllib.error
import urllib.parse
import urllib.request
import uuid

BOT_TOKEN = os.environ["BOT_TOKEN"].strip()
CHANNEL_ID = os.environ["CHANNEL_ID"].strip()      # مثال: @daleelwazaif
ADMIN_ID = os.environ.get("ADMIN_ID", "").strip()  # رقم حسابك على تليجرام
FB_PAGE_ID = os.environ["FB_PAGE_ID"].strip()
FB_TOKEN = os.environ["FB_TOKEN"].strip()

TG = f"https://api.telegram.org/bot{BOT_TOKEN}"
FB = f"https://graph.facebook.com/v27.0/{FB_PAGE_ID}"


def request(url, data=None, headers=None):
    req = urllib.request.Request(url, data=data, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=60) as res:
            return json.load(res)
    except urllib.error.HTTPError as err:
        body = err.read().decode("utf-8", "replace")
        raise RuntimeError(body[:300]) from None


def tg(method, **params):
    return request(f"{TG}/{method}", urllib.parse.urlencode(params).encode())["result"]


HAYAT_CHANNEL = "thelifedream"
HAYAT_PAGE_ID = os.environ.get("HAYAT_PAGE_ID", "").strip()
HAYAT_TOKEN = os.environ.get("HAYAT_TOKEN", "").strip()


def fb_text(text, page=FB, token=FB_TOKEN):
    data = urllib.parse.urlencode({"message": text, "access_token": token}).encode()
    request(f"{page}/feed", data)


def clean(text):
    """يشيل الروابط واليوزرات وعلامة <br> الغلط."""
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"(https?://|www\.)\S+", "", text)
    text = re.sub(r"\b(t\.me|telegram\.me|bit\.ly|youtu\.be|wa\.me)/\S+", "", text, flags=re.I)
    text = re.sub(r"(?<![\w.])@[A-Za-z]\w{3,}", "", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def mirror_hayat(post):
    """بوست جديد في قناة حياة ينزل على صفحة حياة."""
    if (post["chat"].get("username") or "").lower() != HAYAT_CHANNEL:
        return
    if not HAYAT_PAGE_ID or not HAYAT_TOKEN:
        return
    page = f"https://graph.facebook.com/v27.0/{HAYAT_PAGE_ID}"
    text = clean(post.get("text") or post.get("caption") or "")
    if post.get("photo"):
        fb_photo(post["photo"][-1]["file_id"], text, page, HAYAT_TOKEN)
    elif text:
        fb_text(text, page, HAYAT_TOKEN)
    else:
        return
    print("اتنقل بوست من حياة")


def fb_photo(file_id, caption, page=FB, token=FB_TOKEN):
    path = tg("getFile", file_id=file_id)["file_path"]
    with urllib.request.urlopen(
        f"https://api.telegram.org/file/bot{BOT_TOKEN}/{path}", timeout=60
    ) as res:
        image = res.read()

    boundary = uuid.uuid4().hex
    body = b""
    for name, value in (("caption", caption), ("access_token", token)):
        body += (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{name}"\r\n\r\n'
            f"{value}\r\n"
        ).encode()
    body += (
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="source"; filename="job.jpg"\r\n'
        "Content-Type: image/jpeg\r\n\r\n"
    ).encode() + image + f"\r\n--{boundary}--\r\n".encode()

    request(f"{page}/photos", body,
            {"Content-Type": f"multipart/form-data; boundary={boundary}"})


def handle(msg):
    chat_id = msg["chat"]["id"]
    if msg["chat"]["type"] != "private":
        return
    if not ADMIN_ID:
        tg("sendMessage", chat_id=chat_id, text=f"رقمك (ADMIN_ID): {msg['from']['id']}")
        return
    if str(msg["from"]["id"]) != ADMIN_ID:
        return  # أي حد غيرك يتم تجاهله

    text = msg.get("text")
    photo = msg.get("photo")
    if text and text.startswith("/"):
        tg("sendMessage", chat_id=chat_id, text="ابعت الإعلان (كلام أو صورة) وأنا أنشره.")
        return
    if not text and not photo:
        tg("sendMessage", chat_id=chat_id, text="بانشر الكلام والصور بس.")
        return

    report = []
    try:
        tg("copyMessage", chat_id=CHANNEL_ID, from_chat_id=chat_id,
           message_id=msg["message_id"])
        report.append("✅ تليجرام")
    except Exception as err:
        report.append(f"❌ تليجرام: {err}")
    try:
        if photo:
            fb_photo(photo[-1]["file_id"], msg.get("caption", ""))
        else:
            fb_text(text)
        report.append("✅ فيسبوك")
    except Exception as err:
        report.append(f"❌ فيسبوك: {err}")

    tg("sendMessage", chat_id=chat_id, text="\n".join(report))


# مرتبة حسب الأفضلية: لو الخبر في أكتر من موقع ننشر من الأول
FEEDS = [
    "https://www.shorouknews.com/egypt/rss",
    "https://www.shorouknews.com/local/rss",
    "https://www.shorouknews.com/universities/rss",
    "https://www.shorouknews.com/variety/Youth-Edu/rss",
    "https://www.elbalad.news/rss.aspx",
]
SEEN_FILE = "seen.json"
MAX_PER_RUN = 3
JOB_WORDS = ("وظائف", "وظيفة", "وظيفه", "مسابقة توظيف", "مسابقة تعيين", "مسابقة معلم")
GOV_WORDS = ("حكوم", "وزارة", "هيئة", "الهيئة", "جامعة", "مصلحة", "محافظة",
             "التنظيم والإدارة", "البريد المصري", "معلم")
SKIP_WORDS = ("السعودية", "الإمارات", "الكويت", "قطر", "سلطنة")


def is_job(title):
    return (any(w in title for w in JOB_WORDS)
            and any(w in title for w in GOV_WORDS)
            and not any(w in title for w in SKIP_WORDS))


def words(title):
    for mark in "..،:؛|()\"'«»!؟-":
        title = title.replace(mark, " ")
    return {w for w in title.split() if len(w) > 2}


def same_news(a, b):
    """عنوانين أغلب كلامهم واحد = نفس الإعلان."""
    x, y = words(a), words(b)
    return bool(x and y) and len(x & y) / len(x | y) >= 0.6


def read_feed(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (job-bot)"})
    with urllib.request.urlopen(req, timeout=60) as res:
        root = ET.fromstring(res.read())
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        if title and link:
            yield title, link


def load_seen():
    try:
        with open(SEEN_FILE, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return None


def check_feeds():
    seen = load_seen()
    first_run = seen is None
    seen = seen or []
    posted = 0
    for url in FEEDS:
        try:
            items = list(read_feed(url))
        except Exception as err:
            print("تعذر قراءة المصدر:", url, type(err).__name__)
            continue
        for title, link in items:
            if not is_job(title) or link in seen or any(
                    same_news(title, old) for old in seen if not old.startswith("http")):
                continue
            if first_run:  # أول تشغيل: نحفظ القديم من غير ما ننشره
                seen += [link, title]
                continue
            if posted >= MAX_PER_RUN:
                break
            post = (f"📢 {title}\n\nالتفاصيل من المصدر:\n{link}\n\n"
                    "⚠️ تأكد من الإعلان وقدّم من المنصة الرسمية: https://careers.gov.eg")
            ok = False
            for name, send in (("تليجرام", lambda: tg("sendMessage", chat_id=CHANNEL_ID, text=post)),
                               ("فيسبوك", lambda: fb_text(post))):
                try:
                    send()
                    ok = True
                except Exception as err:
                    print("فشل النشر على", name, type(err).__name__)
            if ok:
                seen += [link, title]
                posted += 1
    # لو المصدر ماتقراش في أول تشغيل، مانحفظش ملف فاضي
    if seen:
        with open(SEEN_FILE, "w", encoding="utf-8") as f:
            json.dump(seen[-1000:], f, ensure_ascii=False)
    print("اتنشر:", posted)


def main():
    for update in tg("getUpdates", timeout=0):
        # نعلّم الرسالة إنها اتقرت قبل النشر، عشان ماتتكررش
        tg("getUpdates", offset=update["update_id"] + 1, limit=1, timeout=0)
        if "channel_post" in update:
            try:
                mirror_hayat(update["channel_post"])
            except Exception as err:
                print("فشل نقل بوست حياة:", type(err).__name__)
        if "message" in update:
            try:
                handle(update["message"])
            except Exception as err:
                print("خطأ في رسالة:", type(err).__name__)


if __name__ == "__main__":
    main()
    check_feeds()
