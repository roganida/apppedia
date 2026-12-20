"""앱 상세 페이지(/app/<id>)에 쓰는 순수 함수 모음.

DB나 네트워크에 직접 닿지 않는 로직만 여기에 둬요. 그래서 서버 없이도 확인할 수 있어요.
- 스토어 응답을 페이지용 기본 정보로 바꾸기
- 에디터 평 데이터 정리와 '다 채워졌는지' 판단 (noindex 해제와 sitemap 포함 기준)
- 문장 중간에서 잘리지 않는 메타 설명 만들기
"""
import json
import re
from datetime import datetime, timezone, timedelta

KST = timezone(timedelta(hours=9))

STORE_LABELS = {"appstore": "App Store", "googleplay": "Google Play"}

# 순위 기록(rank_history)의 tab 값 → 화면에 보여줄 이름. 앞에 있을수록 우선해서 보여줘요.
RANK_TAB_LABELS = [
    ("downloads",  "인기 차트"),
    ("games",      "게임 차트"),
    ("revenue",    "매출 차트"),
    ("new",        "신규 차트"),
    ("googleplay", "구글플레이 인기 차트"),
]

PROS_CONS_COUNT = 3
FAQ_MAX = 3
ALTERNATIVES_MAX = 4

# 에디터 평 필드와 최대 길이. 여기 없는 키는 저장하지 않아요.
EDITORIAL_TEXT_FIELDS = {
    "verdict_fit":     200,   # 이런 분께 맞아요
    "verdict_not_fit": 200,   # 이런 분은 다른 앱이 나아요
    "review_body":     5000,  # 직접 써본 기록
    "author":          40,    # 작성자
    "checked_at":      10,    # 확인일 YYYY-MM-DD
    "other_store_url": 300,   # 다른 스토어 주소(선택)
}

_APP_ID_RE = re.compile(r"^(gp_)?[A-Za-z0-9_.]{1,150}$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_OTHER_STORE_PREFIXES = ("https://apps.apple.com/", "https://play.google.com/store/apps/")


def today_kst():
    return datetime.now(KST).strftime("%Y-%m-%d")


def is_valid_app_id(app_id):
    return bool(app_id) and bool(_APP_ID_RE.match(app_id))


def bare_store_id(app_id):
    """gp_com.foo → com.foo, 숫자 ID는 그대로."""
    return app_id[3:] if app_id.startswith("gp_") else app_id


def store_of(app_id):
    return "googleplay" if app_id.startswith("gp_") else "appstore"


def _date_from_any(value):
    """스토어마다 다른 날짜 형식을 YYYY-MM-DD로 맞춰요. 모르면 빈 문자열."""
    if value is None or value == "":
        return ""
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(value, KST).strftime("%Y-%m-%d")
        except (OverflowError, OSError, ValueError):
            return ""
    text = str(value)
    if _DATE_RE.match(text[:10]):
        return text[:10]
    return ""


def info_from_itunes(d, app_id):
    """iTunes lookup 결과 1건 → 페이지용 기본 정보."""
    price = d.get("formattedPrice") or ""
    if not price and d.get("price") == 0:
        price = "무료"
    return {
        "app_id":       app_id,
        "name":         d.get("trackName", ""),
        "icon":         d.get("artworkUrl512") or d.get("artworkUrl100", ""),
        "developer":    d.get("artistName", ""),
        "category":     d.get("primaryGenreName", ""),
        "description":  d.get("description") or "",
        "screenshots":  (d.get("screenshotUrls") or [])[:5],
        "version":      d.get("version", ""),
        "updated":      _date_from_any(d.get("currentVersionReleaseDate")),
        "price":        price,
        "iap":          None,  # iTunes lookup은 앱 내 구매 여부를 주지 않아요
        "rating":       round(d.get("averageUserRating") or 0, 1),
        "rating_count": d.get("userRatingCount") or 0,
        "store":        "appstore",
        "url":          d.get("trackViewUrl", ""),
    }


def info_from_googleplay(d, app_id):
    """google_play_scraper.app() 결과 → 페이지용 기본 정보."""
    gp_id = bare_store_id(app_id)
    if d.get("free", True):
        price = "무료"
    else:
        price = d.get("priceText") or (f"{d.get('price')}원" if d.get("price") else "")
    return {
        "app_id":       app_id,
        "name":         d.get("title", ""),
        "icon":         d.get("icon", ""),
        "developer":    d.get("developer", ""),
        "category":     d.get("genre", ""),
        "description":  d.get("description") or "",
        "screenshots":  (d.get("screenshots") or [])[:5],
        "version":      d.get("version") or "",
        "updated":      _date_from_any(d.get("updated")),
        "price":        price,
        "iap":          bool(d.get("offersIAP")) if "offersIAP" in d else None,
        "rating":       round(d.get("score") or 0, 1),
        "rating_count": d.get("ratings") or 0,
        "store":        "googleplay",
        "url":          f"https://play.google.com/store/apps/details?id={gp_id}",
    }


def info_from_curated(row, app_id):
    """스토어 응답이 없을 때 에디터픽 표에 저장된 값으로 최소 정보를 채워요."""
    return {
        "app_id":       app_id,
        "name":         row.get("name", ""),
        "icon":         row.get("icon", ""),
        "developer":    row.get("developer", ""),
        "category":     row.get("category", ""),
        "description":  "",
        "screenshots":  [],
        "version":      "",
        "updated":      "",
        "price":        "",
        "iap":          None,
        "rating":       0,
        "rating_count": 0,
        "store":        row.get("store") or store_of(app_id),
        "url":          row.get("url", ""),
    }


def safe_store_url(url):
    """다운로드 버튼에는 실제 스토어 주소만 걸어요. 아니면 빈 문자열(버튼을 숨김)."""
    if not url:
        return ""
    if url.startswith("https://apps.apple.com/") or url.startswith("https://itunes.apple.com/") \
            or url.startswith("https://play.google.com/store/apps/"):
        return url
    return ""


# ── 에디터 평 ─────────────────────────────────────────────

def _clean_text(value, limit):
    return " ".join(str(value or "").split())[:limit] if limit <= 300 else str(value or "").strip()[:limit]


def _clean_list(values, count, limit=200):
    out = []
    for v in (values or [])[:count]:
        t = " ".join(str(v or "").split())[:limit]
        if t:
            out.append(t)
    return out


def normalize_editorial(data):
    """관리자 화면에서 온 값을 저장 가능한 형태로 정리해요. (정리된 값, 오류 목록)을 돌려줘요."""
    errors = []
    data = data or {}
    out = {}
    for key, limit in EDITORIAL_TEXT_FIELDS.items():
        out[key] = _clean_text(data.get(key), limit)

    if out["checked_at"] and not _DATE_RE.match(out["checked_at"]):
        errors.append("확인일은 YYYY-MM-DD 형식으로 적어주세요")
    if out["other_store_url"] and not out["other_store_url"].startswith(_OTHER_STORE_PREFIXES):
        errors.append("다른 스토어 주소는 apps.apple.com 또는 play.google.com 주소만 받아요")

    out["pros"] = _clean_list(data.get("pros"), PROS_CONS_COUNT)
    out["cons"] = _clean_list(data.get("cons"), PROS_CONS_COUNT)

    faq = []
    for item in (data.get("faq") or [])[:FAQ_MAX]:
        q = " ".join(str((item or {}).get("q") or "").split())[:200]
        a = str((item or {}).get("a") or "").strip()[:1000]
        if q and a:
            faq.append({"q": q, "a": a})
        elif q or a:
            errors.append("FAQ는 질문과 답을 함께 적어주세요")
    out["faq"] = faq

    alts = []
    for item in (data.get("alternatives") or [])[:ALTERNATIVES_MAX]:
        aid = str((item or {}).get("app_id") or "").strip()
        note = " ".join(str((item or {}).get("note") or "").split())[:120]
        if not aid:
            continue
        if not is_valid_app_id(aid):
            errors.append(f"대안 앱 ID 형식이 맞지 않아요: {aid[:40]}")
            continue
        alts.append({"app_id": aid, "note": note})
    out["alternatives"] = alts

    post_ids = []
    for p in (data.get("related_post_ids") or [])[:10]:
        try:
            post_ids.append(int(p))
        except (TypeError, ValueError):
            errors.append("관련 글 번호는 숫자로 적어주세요")
    out["related_post_ids"] = post_ids
    return out, errors


EDITORIAL_JSON_FIELDS = ("pros", "cons", "faq", "alternatives", "related_post_ids")


def editorial_to_row(e):
    row = {k: e.get(k, "") for k in EDITORIAL_TEXT_FIELDS}
    for k in EDITORIAL_JSON_FIELDS:
        row[k] = json.dumps(e.get(k) or [], ensure_ascii=False)
    return row


def editorial_from_row(row):
    if not row:
        return None
    e = {k: row.get(k) or "" for k in EDITORIAL_TEXT_FIELDS}
    for k in EDITORIAL_JSON_FIELDS:
        try:
            e[k] = json.loads(row.get(k) or "[]")
        except ValueError:
            e[k] = []
    e["updated_at"] = row.get("updated_at") or ""
    return e


def editorial_missing(e):
    """검색 공개(noindex 해제)에 아직 비어 있는 항목 이름 목록. 빈 목록이면 공개 가능."""
    if not e:
        return ["에디터 평 전체"]
    missing = []
    labels = [
        ("verdict_fit", "이런 분께 맞아요"),
        ("verdict_not_fit", "이런 분은 다른 앱이 나아요"),
        ("review_body", "직접 써본 기록"),
        ("author", "작성자"),
        ("checked_at", "확인일"),
    ]
    for key, label in labels:
        if not e.get(key):
            missing.append(label)
    if len(e.get("pros") or []) < PROS_CONS_COUNT:
        missing.append(f"좋은 점 {PROS_CONS_COUNT}개")
    if len(e.get("cons") or []) < PROS_CONS_COUNT:
        missing.append(f"아쉬운 점 {PROS_CONS_COUNT}개")
    return missing


def editorial_complete(e):
    return not editorial_missing(e)


def editorial_status(e):
    """관리자 화면용 상태: 'none' 작성 전, 'draft' 작성 중, 'public' 검색 공개."""
    if not e:
        return "none"
    return "public" if editorial_complete(e) else "draft"


# ── 메타 설명 ─────────────────────────────────────────────

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?。])\s+")


def trim_to_sentences(text, limit=155):
    """limit 안에 들어가는 완결된 문장까지만 남겨요. 첫 문장부터 넘치면 단어 경계에서 자르고 '…'를 붙여요."""
    text = " ".join(str(text or "").split())
    if len(text) <= limit:
        return text
    out = ""
    for sentence in _SENTENCE_SPLIT.split(text):
        candidate = f"{out} {sentence}".strip()
        if len(candidate) > limit:
            break
        out = candidate
    if out:
        return out
    cut = text[: limit - 1]
    if " " in cut:
        cut = cut[: cut.rfind(" ")]
    return cut.rstrip(" ,·") + "…"


def _first_sentences(text, limit):
    """스토어 설명 앞부분에서 완결된 문장만 뽑아요. 한 문장도 안 들어가면 빈 문자열."""
    text = " ".join(str(text or "").split())
    out = ""
    for sentence in _SENTENCE_SPLIT.split(text):
        if not re.search(r"[.!?。]$", sentence):
            break
        candidate = f"{out} {sentence}".strip()
        if len(candidate) > limit:
            break
        out = candidate
    return out


def build_meta_description(info, editorial, limit=155):
    name = info.get("name") or "이 앱"
    if editorial and editorial.get("verdict_fit"):
        base = f"{name} 직접 써본 평. 이런 분께 맞아요: {editorial['verdict_fit'].rstrip('.')}."
        if editorial.get("verdict_not_fit"):
            base += f" 이런 분은 다른 앱이 나아요: {editorial['verdict_not_fit'].rstrip('.')}."
        return trim_to_sentences(base, limit)

    facts = []
    if info.get("developer"):
        facts.append(f"개발사 {info['developer']}")
    if info.get("category"):
        facts.append(f"분류 {info['category']}")
    if info.get("price"):
        facts.append(f"가격 {info['price']}")
    base = f"{name} 앱 정보예요."
    if facts:
        base += " " + ", ".join(facts) + "."
    store = STORE_LABELS.get(info.get("store"), "")
    if store and info.get("updated"):
        base += f" {store} 최근 업데이트 {info['updated']}."
    base = trim_to_sentences(base, limit)
    room = limit - len(base) - 1
    if room > 20:
        extra = _first_sentences(info.get("description"), room)
        if extra:
            base = f"{base} {extra}"
    return base


def pick_rank(rows):
    """rank_history에서 뽑은 (tab, date, rank) 목록 중 보여줄 하나를 골라요.

    가장 최근 날짜를 우선하고, 같은 날이면 RANK_TAB_LABELS 순서를 따라요.
    """
    order = {tab: i for i, (tab, _) in enumerate(RANK_TAB_LABELS)}
    labels = dict(RANK_TAB_LABELS)
    best = None
    for tab, date, rank in rows or []:
        if tab not in order or not rank:
            continue
        key = (date, -order[tab])
        if best is None or key > best[0]:
            best = (key, {"label": labels[tab], "rank": rank, "date": date})
    return best[1] if best else None


def _price_number(price_text):
    if not price_text:
        return None
    if price_text == "무료":
        return "0"
    digits = re.sub(r"[^\d.]", "", price_text)
    return digits or None


def build_structured_data(info, editorial, indexable, app_id):
    """JSON-LD 블록 목록. 평점(aggregateRating)은 스토어 평점이라 넣지 않아요(사이트 자체 평가로 오해될 수 있어서)."""
    blocks = []
    software = {
        "@context": "https://schema.org",
        "@type": "SoftwareApplication",
        "name": info.get("name", ""),
        "operatingSystem": "iOS" if info.get("store") == "appstore" else "Android",
        "applicationCategory": info.get("category") or "Application",
        "url": f"https://www.apppedia.co.kr/app/{app_id}",
    }
    if info.get("icon"):
        software["image"] = info["icon"]
    if info.get("developer"):
        software["author"] = {"@type": "Organization", "name": info["developer"]}
    price = _price_number(info.get("price"))
    if price is not None:
        software["offers"] = {"@type": "Offer", "price": price, "priceCurrency": "KRW"}
    blocks.append(software)

    if indexable and editorial and editorial.get("faq"):
        blocks.append({
            "@context": "https://schema.org",
            "@type": "FAQPage",
            "mainEntity": [
                {"@type": "Question", "name": f["q"],
                 "acceptedAnswer": {"@type": "Answer", "text": f["a"]}}
                for f in editorial["faq"]
            ],
        })
    return blocks
