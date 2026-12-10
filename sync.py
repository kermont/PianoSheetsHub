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
    if any(c in line for c in "[]|{}") or len(line) > 60:
        return True
    toks = line.split()
    return len(toks) >= 4 and sum(len(x) == 1 for x in toks) * 2 > len(toks)


def text_of(m):
    t = (m.get("content") or "").strip()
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
        title, body = t.split("\n", 1)
        title = title.strip().lstrip("#").strip()[:60] or "Untitled"
        body = body.strip("\n")
        if body.startswith("```"):  # 코드블록으로 올린 경우
            body = body.strip("`").split("\n", 1)[-1]
        body = body.replace("\n### ", "\n# ")[:MAX_SHEET]
        who = m.get("author", {}).get("global_name") or m.get("author", {}).get("username") or ""
        block = f"### {title}" + (f" ({who})" if who else "") + "\n" + body + "\n"
        if total + len(block) > MAX_TOTAL:
            break
        out.append(block); total += len(block); n += 1
    os.makedirs("docs", exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write("".join(out))
    print(f"{n} sheets, {total} chars")


if __name__ == "__main__":
    main()
