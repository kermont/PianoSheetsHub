"""Discord 채널의 메시지를 모두 읽어 docs/sheets.txt 로 만든다 (월드가 이 파일을 내려받음).

메시지 형식 (고인물 채널에 올리는 법):
    첫 줄 = 곡 제목
    둘째 줄부터 = 악보 글자 (midi-converter 의 Copy Text 그대로)
  길어서 디스코드가 message.txt 파일로 바꿔 올려도 된다 (첫 줄 제목, 나머지 악보).
메시지를 지우면 다음 동기화 때 월드에서도 빠진다 (매번 채널 전체로 새로 만든다).
"""
import json, os, re, sys, urllib.error, urllib.request

TOKEN = os.environ.get("DISCORD_TOKEN", "")
CHANNEL = os.environ.get("DISCORD_CHANNEL_ID", "").strip()
OUT = "docs/sheets.txt"
MAX_SHEET = 12000          # 월드 쪽 한 곡 최대 글자 수와 맞춤
MAX_TOTAL = 900_000        # 파일 전체 상한 (VRChat 문자열 다운로드 여유)
API = "https://discord.com/api/v10"


def get(url, raw=False):
    req = urllib.request.Request(url, headers={"Authorization": "Bot " + TOKEN, "User-Agent": "PianoSheetsHub (sync, 1.0)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = r.read()
    return data if raw else json.loads(data)


def all_messages():
    msgs, before = [], None
    while True:
        url = f"{API}/channels/{CHANNEL}/messages?limit=100" + (f"&before={before}" if before else "")
        page = get(url)
        if not page:
            break
        msgs.extend(page)
        before = page[-1]["id"]
        if len(page) < 100:
            break
    msgs.reverse()  # 오래된 것부터
    return msgs


def decode(data):
    """메모장 파일: UTF-8(BOM 포함) / UTF-16(BOM) / ANSI(CP949) 모두 받기."""
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        pass
    if data.count(b"\x00") > len(data) // 4:  # BOM 없는 UTF-16
        return data.decode("utf-16-le", "replace")
    return data.decode("cp949", "replace")


def looks_like_sheet(line):
    """제목이 아니라 악보 줄처럼 보이는가 (괄호/기호가 있거나 한 글자 토큰이 대부분)."""
    line = line.strip()
    if re.match(r"^[A-Za-z ]{3,20}:\s*[-+]?\d", line):  # midi-converter 머리줄 (Transposition: -2 등)
        return True
    if re.search(r"transpos|조옮김|移調|移调", line, re.I):  # "Transpose by +4" 같은 조옮김 줄은 제목이 아님
        return True
    if any(c in line for c in "[]|{}") or len(line) > 60:
        return True
    toks = line.split()
    return len(toks) >= 4 and sum(len(x) == 1 for x in toks) * 2 > len(toks)


# (2026-12-10) 메모장 머리줄: "제목: ..." / "장르: ..." (+ "조옮김: -2" 는 본문에 그대로 두면 월드가 읽음)
TITLE_RE = re.compile(r"^\s*(제목|곡\s*이름|곡명|곡|title|song)\s*[:：=]\s*(.+?)\s*$", re.I)
GENRE_RE = re.compile(r"^\s*(장르|목록|분류|카테고리|genre|category)\s*[:：=]\s*(.+?)\s*$", re.I)
GENRES = [  # 월드 메인 목록 칸 키 (클래식/뉴에이지/K-POP/애니/OST, 나머지는 hub = '고인물' 칸)
    ("classic", ["클래식", "classic", "クラシック", "古典"]),
    ("newage", ["뉴에이지", "뉴 에이지", "newage", "new age", "new-age", "ニューエイジ", "新世纪"]),
    ("kpop", ["k-pop", "kpop", "k pop", "케이팝", "가요", "케이 팝"]),
    ("anime", ["애니", "애니메이션", "anime", "animation", "アニメ", "动漫", "動漫"]),
    ("ost", ["ost", "영화", "드라마", "게임", "movie", "film", "drama", "game", "サントラ", "原声"]),
]


def genre_key(g):
    g = (g or "").strip().lower()
    for key, words in GENRES:
        if any(w in g for w in words):
            return key
    return "hub"


def split_header(t):
    """맨 위 몇 줄의 제목:/장르: 를 떼어 낸다. (title or None, genre key, 나머지 글)"""
    lines = t.split("\n")
    title, genre, i = None, "hub", 0
    while i < len(lines) and i < 8:
        ln = lines[i]
        if not ln.strip():
            i += 1; continue
        m = TITLE_RE.match(ln)
        if m and title is None:
            title = m.group(2)[:60]; i += 1; continue
        m = GENRE_RE.match(ln)
        if m:
            genre = genre_key(m.group(2)); i += 1; continue
        break
    return title, genre, "\n".join(lines[i:])


# ---- (2026-12-10) 사진 악보: midi-converter 화면 캡처 -> img_ocr.py 로 글자 인식 ----
IMG_EXT = (".png", ".jpg", ".jpeg", ".webp")
CACHE_PATH = os.path.join("docs", "ocr_cache.json")   # 첨부 id -> 인식 글자 ("" = 실패). 매번 다시 읽지 않게
MAX_UNSURE = 0.02                                       # 자신 없는 글자가 이 비율을 넘으면 넣지 않음
_cache = None


def ocr_cache():
    global _cache
    if _cache is None:
        try:
            with open(CACHE_PATH, encoding="utf-8") as f:
                _cache = json.load(f)
        except (OSError, ValueError):
            _cache = {}
    return _cache


def ocr_image(a):
    key = str(a.get("id") or a.get("url"))
    c = ocr_cache()
    if key in c:
        return c[key]
    text = ""
    try:
        import tempfile
        import img_ocr
        data = get(a["url"], raw=True)
        ext = os.path.splitext(a.get("filename") or "x.png")[1] or ".png"
        with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as f:
            f.write(data); tmp = f.name
        try:
            lines, low, total, _ = img_ocr.recognise(tmp)
        finally:
            os.unlink(tmp)
        if total and low / total <= MAX_UNSURE:
            text = "\n".join(ln[0].rstrip() for ln in lines).strip()
        print(f"OCR {a.get('filename')}: {total} glyphs, {low} unsure -> {'ok' if text else 'skip'}")
    except Exception as e:   # 인식 실패해도 다른 악보 동기화는 계속
        print(f"OCR {a.get('filename')} 실패: {e}", file=sys.stderr)
    c[key] = text
    return text


def save_ocr_cache(used):
    c = {k: v for k, v in ocr_cache().items() if k in used}   # 지운 메시지의 캐시는 버림
    with open(CACHE_PATH, "w", encoding="utf-8") as f:
        json.dump(c, f, ensure_ascii=False)


_used_imgs = set()


def text_of(m):
    t = (m.get("content") or "").strip()
    imgs = [a for a in m.get("attachments", []) if (a.get("filename") or "").lower().endswith(IMG_EXT) and a.get("size", 0) < 8_000_000]
    if imgs and not any((a.get("filename") or "").lower().endswith(".txt") for a in m.get("attachments", [])):
        parts = []
        for a in sorted(imgs, key=lambda a: a.get("filename") or ""):   # 여러 장이면 파일 이름 순서
            _used_imgs.add(str(a.get("id") or a.get("url")))
            parts.append(ocr_image(a))
        if not all(parts):
            return ""   # 한 장이라도 못 읽으면 곡 전체를 넣지 않음 (반쪽 악보 방지)
        body = "\n".join(parts)
        if not t:
            stem = os.path.splitext(imgs[0].get("filename") or "")[0].replace("_", " ").strip()
            t = stem if stem.lower() not in ("image", "unknown", "") else "Untitled"
        return t + "\n" + body
    for a in m.get("attachments", []):
        fname = a.get("filename") or ""
        if fname.lower().endswith(".txt") and a.get("size", 0) < 200_000:
            body = decode(get(a["url"], raw=True)).replace("\r", "").strip()
            if not t:
                stem = fname[:-4].replace("_", " ").strip()
                first = body.split("\n", 1)[0]
                # 본문 없이 파일만 올렸고 첫 줄이 악보면 파일 이름을 제목으로
                if looks_like_sheet(first):
                    t = stem if stem.lower() not in ("message", "") else "Untitled"
            t = (t + "\n" + body).strip() if t else body
            break
    return t


def main():
    if not TOKEN or not CHANNEL:
        print("DISCORD_TOKEN / DISCORD_CHANNEL_ID secret 이 없습니다", file=sys.stderr)
        sys.exit(1)
    try:
        msgs = all_messages()
    except urllib.error.HTTPError as e:
        hint = {401: "봇 토큰이 틀렸거나 재발급됨 -> DISCORD_TOKEN 갱신",
                403: "봇이 채널을 볼 권한 없음 (채널 보기/메시지 기록 보기) 또는 MESSAGE CONTENT INTENT 꺼짐",
                404: "채널 ID 가 틀림 (서버 ID 가 아니라 채널 우클릭 -> 채널 ID 복사) 또는 봇이 그 서버에 없음"}.get(e.code, "")
        print(f"Discord API {e.code}: {e.read()[:200]!r}\n{hint}", file=sys.stderr)
        sys.exit(1)
    out, total, n = [], 0, 0
    for m in msgs:
        if m.get("author", {}).get("bot"):
            continue
        t = text_of(m).replace("\r", "")
        if "\n" not in t:
            continue  # 제목만 있거나 잡담 한 줄은 건너뜀
        # 메시지 본문 + 메모장 내용 어디에 적었든 머리줄(제목:/장르:)을 찾는다
        htitle, genre, rest = split_header(t)
        if htitle is None:
            first, rest2 = rest.split("\n", 1) if "\n" in rest else (rest, "")
            # 첫 줄이 '제목:' 없이 그냥 제목이고 그 다음에 장르 줄이 올 수도 있음
            t2, g2, rest3 = split_header(rest2)
            if g2 != "hub" or t2:
                genre = g2 if g2 != "hub" else genre
                rest2 = rest3
            title, body = first, rest2
            if re.search(r"transpos|조옮김|移調|移调", first, re.I):
                title, body = "Untitled", rest   # 조옮김 줄은 본문에 남겨 월드가 읽게
        else:
            title, body = htitle, rest
        title = title.strip().lstrip("#").strip()[:60] or "Untitled"
        body = body.strip("\n")
        if body.startswith("```"):  # 코드블록으로 올린 경우
            body = body.strip("`").split("\n", 1)[-1]
        body = "\n".join(l for l in body.split("\n") if not l.lstrip().startswith("//"))   # template help lines
        body = body.replace("(이 줄을 지우고 악보 글자를 붙여 넣으세요)", "").strip("\n")
        body = body.replace("\n### ", "\n# ")[:MAX_SHEET]
        block = f"### {title}\nGenre: {genre}\n" + body + "\n"   # no uploader name; Genre = main-list column
        if total + len(block) > MAX_TOTAL:
            break
        out.append(block); total += len(block); n += 1
    os.makedirs("docs", exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write("".join(out))
    save_ocr_cache(_used_imgs)
    print(f"{n} sheets, {total} chars")


if __name__ == "__main__":
    main()
