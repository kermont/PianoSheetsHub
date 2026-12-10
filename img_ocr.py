"""midi-converter.arijan.dev 화면 캡처 -> VP 악보 글자 (무료, 사이트 전용 인식기).

일반 OCR 대신 이 사이트 화면만 읽는다: 글자 종류가 정해져 있고(건반 글자 + []{}-.,:'), 배경과 색이 고정.
1) 이미지를 키운다 (글자 높이가 작으면 확대)
2) 줄 -> 글자 덩어리로 자르고, 여러 글꼴로 그린 글자 본과 모양을 비교해 고른다
3) 글자 색을 사이트 색표(음 길이)와 맞춘다 -> 빨간 음(32/64분)까지 그대로
자신 없는 글자가 있으면 ok=False 를 돌려준다 (틀린 악보를 넣지 않기 위해).

사용: python img_ocr.py 그림.png   -> 인식 결과와 자신도 출력
"""
import os, sys, glob
import numpy as np
from PIL import Image, ImageDraw, ImageFont

NOTE_CHARS = "1234567890qwertyuiopasdfghjklzxcvbnm!@#$%^&*()QWERTYUIOPASDFGHJKLZXCVBNM"
SYM_CHARS = "[]{}-.,:'"
CHARSET = NOTE_CHARS + SYM_CHARS

# site palette (note length colours)
PALETTE = {
    "64th": (0x9c, 0x0f, 0x00), "32nd": (0xff, 0x19, 0x00), "16th": (0xda, 0xa6, 0xa6),
    "8th": (0xda, 0x7e, 0x5a), "4th": (0xc0, 0xc0, 0x5a), "half": (0x9a, 0xda, 0x5a),
    "whole": (0x74, 0xda, 0x74), "quad": (0xa3, 0xf0, 0xa3), "long": (0xff, 0xff, 0xff),
}

FONT_DIRS = ["C:/Windows/Fonts", "/usr/share/fonts", os.path.join(os.path.dirname(__file__), "fonts")]
FONT_NAMES = ["verdana", "tahoma", "segoeui", "arial", "Roboto-Regular", "DejaVuSans", "LiberationSans-Regular"]


def find_fonts():
    out = []
    for n in FONT_NAMES:
        for d in FONT_DIRS:
            hit = glob.glob(os.path.join(d, "**", n + ".ttf"), recursive=True)
            if hit:
                out.append(hit[0]); break
    return out


# ---------------------------------------------------------------- image
def load(path):
    im = np.asarray(Image.open(path).convert("RGB")).astype(np.float32)
    # background = most common colour
    q = (im // 4).astype(np.int32)
    key = q[..., 0] * 4096 + q[..., 1] * 64 + q[..., 2]
    vals, cnt = np.unique(key, return_counts=True)
    k = vals[cnt.argmax()]
    bg = np.array([(k // 4096) * 4 + 2, ((k // 64) % 64) * 4 + 2, (k % 64) * 4 + 2], np.float32)
    return im, bg


def runs(v):
    out, s = [], None
    for i, x in enumerate(v):
        if x and s is None: s = i
        if not x and s is not None: out.append((s, i)); s = None
    if s is not None: out.append((s, len(v)))
    return out


# ---------------------------------------------------------------- templates
BOLD = {"verdana": "verdanab", "tahoma": "tahomabd", "segoeui": "segoeuib", "arial": "arialbd",
        "Roboto-Regular": "Roboto-Bold", "DejaVuSans": "DejaVuSans-Bold", "LiberationSans-Regular": "LiberationSans-Bold"}


def bold_of(path):
    n = os.path.splitext(os.path.basename(path))[0]
    b = os.path.join(os.path.dirname(path), BOLD.get(n, n) + ".ttf")
    return b if os.path.exists(b) else path


class Templates:
    def __init__(self, font_path, cap_h, chars=None, ref_path=None):
        self.font_path = font_path
        # size from the REGULAR font's cap height so bold glyphs come out at the same size the browser uses
        f = ImageFont.truetype(ref_path or font_path, 100)
        b = f.getbbox("H")
        self.size = 100 * cap_h / (b[3] - b[1])
        self.font = ImageFont.truetype(font_path, self.size)
        asc = int(round(cap_h * 1.45)); desc = int(round(cap_h * 0.55))
        self.asc, self.desc = asc, desc
        self.g = {}
        for ch in (chars or CHARSET):
            W = int(self.font.getlength(ch)) + 12
            img = Image.new("L", (W, asc + desc + 4), 0)
            d = ImageDraw.Draw(img)
            # draw so that baseline sits at row asc
            d.text((4, asc), ch, fill=255, font=self.font, anchor="ls")
            a = np.asarray(img, np.float32) / 255.0
            cols = np.where(a.max(0) > 0.15)[0]
            if len(cols) == 0: continue
            self.g[ch] = a[:asc + desc, cols[0]:cols[-1] + 1]


MASK_T = float(os.environ.get("OCR_MASK", "0.16"))
_RS = {}
SHIFT = os.environ.get("OCR_SHIFT", "1") == "1"


def score(patch, tmpl):
    """lower = better. patch/tmpl same rows; widths may differ by a few px."""
    pw, tw = patch.shape[1], tmpl.shape[1]
    if abs(pw - tw) > max(2, 0.3 * tw):
        return 9.0
    if pw != tw:
        k = (id(tmpl), pw)
        hit = _RS.get(k)
        if hit is None or hit[0] is not tmpl:
            r = np.asarray(Image.fromarray((tmpl * 255).astype(np.uint8)).resize((pw, tmpl.shape[0]), Image.BILINEAR), np.float32) / 255
            hit = (tmpl, r, r.sum()); _RS[k] = hit
        t, ts = hit[1], hit[2]
    else:
        t, ts = tmpl, tmpl.sum()
    den = patch.sum() + ts + 1e-3
    diff = np.abs(patch - t).sum() / den
    if diff > 0.15 and SHIFT:
        # blurry / rescaled screenshots: the baseline can be off by a pixel
        for dy in (-1, 1):
            if dy < 0: d = np.abs(patch[:dy] - t[-dy:]).sum() + patch[dy:].sum() + t[:-dy].sum()
            else: d = np.abs(patch[dy:] - t[:-dy]).sum() + patch[:dy].sum() + t[-dy:].sum()
            diff = min(diff, d / den + 0.02)
    return diff + 0.03 * abs(pw - tw)


# ---------------------------------------------------------------- recognise
class BankTemplates:
    """glyph shapes learned from a real screenshot (bank_*.npz), rescaled to this screenshot's cap height."""
    def __init__(self, path, cap, bold=False, degrade=1.0):
        d = np.load(path, allow_pickle=True)
        cap0 = float(d["cap"])
        f = cap / cap0
        self.font_path = path
        self.asc = int(round(cap * 1.45)); self.desc = int(round(cap * 0.55))
        rows = self.asc + self.desc
        src = d["bold"].item() if bold else d["reg"].item()
        self.g = {}
        for ch, a in src.items():
            w = max(1, int(round(a.shape[1] * f)))
            # template rows are [base-asc0, base+desc0]; rescale then crop/pad to the new window
            r = np.asarray(Image.fromarray((a * 255).astype(np.uint8)).resize((w, max(1, int(round(a.shape[0] * f)))), Image.BOX), np.float32) / 255
            out = np.zeros((rows, w), np.float32)
            asc0 = int(round(int(d["asc"]) * f))
            off = self.asc - asc0
            for y in range(r.shape[0]):
                yy = y + off
                if 0 <= yy < rows: out[yy] = r[y]
            if degrade > 1.05:
                # the screenshot was shrunk then re-enlarged by us: put the template through the same round trip
                big = Image.fromarray((out * 255).astype(np.uint8))
                pad = 4
                canvas = Image.new("L", (big.width + 2 * pad, big.height), 0); canvas.paste(big, (pad, 0))
                sm = canvas.resize((max(1, int(round(canvas.width / degrade))), max(1, int(round(canvas.height / degrade)))), Image.BOX)
                back = np.asarray(sm.resize(canvas.size, Image.LANCZOS), np.float32) / 255
                cols = np.where(back.max(0) > 0.12)[0]
                out = back[:, cols[0]:cols[-1] + 1] if len(cols) else back
            m = out.max()
            self.g[ch] = out / m if m > 0 else out


BANK_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bank")


def denoise(x, win=9):
    """compressed screenshots (webp/jpg) have speckle on the background: remove the noise floor.
    Then boost dim glyphs (dark-red 1/32-1/64 notes) to the same strength as bright ones using the local maximum."""
    floor = float(np.percentile(x, 70)) * 1.8
    if floor >= 0.02:
        x = np.clip((x - floor) / (1 - floor), 0, 1)
    from PIL import ImageFilter
    lm = np.asarray(Image.fromarray((x * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(win | 1)), np.float32) / 255
    gain = np.where((lm > 0.1) & (lm < 0.45), 0.6 / np.maximum(lm, 0.1), 1.0)   # only dim glyphs get boosted
    return np.clip(x * gain, 0, 1)


def line_pitch(lines):
    st = [a for a, b in lines if b - a > 4]
    if len(st) < 3: return 0
    d = np.diff(st); md = np.median(d)
    # fit start = a + pitch*k over lines whose gap is ~1 pitch (robust to skipped lines)
    k = np.concatenate([[0], np.cumsum(np.maximum(1, np.round(d / md)))])
    return float(np.polyfit(k, st, 1)[0])


def save_bank(t, tb, cap, out, pitch=0):
    np.savez_compressed(out, cap=cap, asc=t.asc, pitch=pitch, reg=np.array(dict(t.g), dtype=object), bold=np.array(dict(tb.g), dtype=object))


def recognise(path, verbose=False, upscale=True, bank_out=None):
    im, bg = load(path)
    inten = denoise(np.abs(im - bg).max(2) / 255.0)
    H0 = im.shape[0]
    mask = inten > MASK_T
    # 1) line pitch -> rescale the screenshot to the pitch of the learned glyph bank (the "auto enlarge" step).
    #    Screenshots shared on phones / Discord are often shrunk; matching works best at the bank's own size.
    lines = [r for r in runs(mask.sum(1) > 0)]
    pitch = line_pitch(lines)
    banks = sorted(glob.glob(os.path.join(BANK_DIR, "*.npz"))) if bank_out is None else []
    scale = 1.0
    target = float(np.load(banks[0])["pitch"]) if banks else 0
    if upscale and target and pitch and abs(target / pitch - 1) > 0.04:
        scale = target / pitch
    elif upscale and not target and pitch and pitch < 20:
        scale = 22.5 / pitch
    if scale != 1.0:
        newsz = (int(round(im.shape[1] * scale)), int(round(im.shape[0] * scale)))
        im = np.asarray(Image.fromarray(im.astype(np.uint8)).resize(newsz, Image.LANCZOS if scale > 1 else Image.BOX)).astype(np.float32)
        inten = denoise(np.abs(im - bg).max(2) / 255.0)
        mask = inten > MASK_T
        lines = runs(mask.sum(1) > 0)
        pitch = line_pitch(lines)
    # 2) lines; thin rows right under a line = underline (out-of-range mark)
    med = np.median([b - a for a, b in lines if b - a > 3])
    L = []
    for a, b in lines:
        if (a == 0 or b >= mask.shape[0]) and b - a < med * 0.8:
            continue   # line cut by the screenshot edge
        if b - a < med * 0.35 and L:
            if a - L[-1]["b"] <= 4: L[-1]["under"].append((a, b))
            continue
        L.append({"a": a, "b": b, "under": []})
    # 3) per line: segments, baseline, cap height
    allsegs = []
    for ln in L:
        a, b = ln["a"], ln["b"]
        sub = mask[a:b]
        segs = runs(sub.sum(0) > 0)
        ln["segs"] = segs
        bots, tops = [], []
        for s, e in segs:
            r = np.where(sub[:, s:e].sum(1) > 0)[0]
            bots.append(a + r[-1] + 1); tops.append(a + r[0])
        ln["bots"], ln["tops"] = bots, tops
        short = [bt for tp, bt in zip(tops, bots) if 0.5 * med <= bt - tp < 0.88 * med]   # letters: not hyphens, not brackets
        vals, cnt = np.unique(short if short else bots, return_counts=True)
        ln["base"] = int(vals[cnt.argmax()]) if len(vals) else b
        allsegs += [ln["base"] - tp for tp, bt in zip(tops, bots) if abs(bt - ln["base"]) <= 0]
    # 2b) underline (out-of-range notes are bold + underlined): thin horizontal runs at the bottom of a line.
    for ln in L:
        a, b = ln["a"], ln["b"]
        spans = []
        rows = [r for r in range(ln["base"] + 1, b) ] + [r for u in ln["under"] for r in range(u[0], u[1])]
        for r in rows:
            for s0, e0 in runs(mask[r]):
                if e0 - s0 >= 6 and mask[max(r - 3, 0):r, s0:e0].mean() < 0.5 and (r + 1 >= mask.shape[0] or mask[r + 1, s0:e0].mean() < 0.9 or r + 2 >= mask.shape[0] or mask[r + 2, s0:e0].mean() < 0.5):
                    # a run is an underline if it is much wider than a bracket foot and flat
                    if (e0 - s0) >= 8 and mask[r, s0:e0].all():
                        spans.append((r, s0, e0))
        ln["ul"] = []
        for r, s0, e0 in spans:
            # erase that row (and an adjacent thin row) from the glyph image
            for rr in (r - 1, r, r + 1):
                if 0 <= rr < mask.shape[0] and mask[rr, s0:e0].mean() > 0.9:
                    inten[rr, s0:e0] = 0; mask[rr, s0:e0] = False
            ln["ul"].append((s0, e0))
        if ln["under"]:
            ln["b"] = max(ln["b"], max(u[1] for u in ln["under"]))
        if ln["ul"]:
            ln["segs"] = runs(mask[ln["a"]:ln["b"]].sum(0) > 0)
    hv, hc = np.unique([h for h in allsegs if h > 3], return_counts=True)
    cap = float(hv[hc.argmax()]) if len(hv) else 12
    if target and abs(pitch / target - 1) < 0.05:
        cap = float(np.load(banks[0])["cap"])   # rescaled to the bank: use its exact cap height
    fonts = find_fonts()
    T = [Templates(f, cap) for f in fonts]
    T += [BankTemplates(b, cap, degrade=scale) for b in banks]
    # choose the font that fits best on a sample of segments
    def seg_patch(ln, s, e, t):
        r0 = ln["base"] - t.asc; r1 = ln["base"] + t.desc
        p = np.zeros((t.asc + t.desc, e - s), np.float32)
        y0 = max(r0, 0); y1 = min(r1, inten.shape[0])
        p[y0 - r0:y1 - r0] = inten[y0:y1, s:e]
        m = p.max()
        return p / m if m > 0 else p
    def best_single(p, t):
        sc = sorted((score(p, g), ch) for ch, g in t.g.items())
        return sc[0], sc[1]
    # font choice: median best-match on narrow (single glyph) segments of many lines
    sample = [(ln, s, e) for ln in L[:60] for (s, e) in ln["segs"] if (e - s) <= cap * 1.05]
    sample = sample[:: max(1, len(sample) // 300)]
    fscore = []
    for t in T:
        v = [best_single(seg_patch(ln, s, e, t), t)[0][0] for ln, s, e in sample]
        fscore.append(float(np.median(v)) if v else 9)
    t = T[int(np.argmin(fscore))] if not os.environ.get("OCR_FONT") else T[int(os.environ["OCR_FONT"])]
    # second opinion: the runner-up template set is kept as alternates ("Z#") - helps letters the best set renders differently
    order = list(np.argsort(fscore))
    if len(order) > 1 and not os.environ.get("OCR_FONT"):
        alts = [T[order[1]]] + [x for x in T if isinstance(x, BankTemplates) and x is not t and x is not T[order[1]]]
        for k, alt in enumerate(alts):
            for ch, g in alt.g.items():
                t.g[ch + "#" * (k + 1)] = g
    if isinstance(t, BankTemplates):
        tb = BankTemplates(t.font_path, cap, bold=True, degrade=scale)
    else:
        tb = Templates(bold_of(t.font_path), cap, chars=NOTE_CHARS, ref_path=t.font_path)
    tb.g[":"] = t.g[":"]; tb.g["'"] = t.g["'"]
    if verbose: print("scale", scale, "cap", round(cap, 1), "font", os.path.basename(t.font_path), [round(x, 3) for x in fscore])
    # space threshold from this screenshot's own gap histogram (two clusters: letter gaps vs word spaces)
    gaps = [s2 - e1 for ln in L for (s1, e1), (s2, e2) in zip(ln["segs"][:-1], ln["segs"][1:])]
    space_gap = otsu(gaps, lo=cap * 0.2, hi=cap * 0.7) if len(gaps) > 20 else cap * 0.33
    if verbose: print("space_gap", round(space_gap, 2))

    def run_pass():
        res = []
        for ln in L:
            items = []
            prev_e = None
            uls = sorted(set(ln.get("ul", [])))
            for (s, e) in ln["segs"]:
                if prev_e is not None and s - prev_e >= space_gap: items.append(None)
                prev_e = e
                # cut the segment where an underline starts/ends: bold out-of-range glyphs vs regular ones
                cuts = sorted({s, e} | {c for us, ue in uls for c in (us, ue) if s + 1 < c < e - 1})
                for s1, e1 in zip(cuts[:-1], cuts[1:]):
                    sub = mask[ln["a"]:ln["b"], s1:e1]
                    if not sub.any(): continue
                    cols = np.where(sub.any(0))[0]
                    s2, e2 = s1 + int(cols[0]), s1 + int(cols[-1]) + 1
                    p = seg_patch(ln, s2, e2, t)
                    oor = any(s2 < ue and e2 > us and min(e2, ue) - max(s2, us) >= (e2 - s2) * 0.5 for us, ue in uls)
                    tt = tb if oor else t
                    gl = split_segment(p, tt)
                    ban = set()
                    for _ in range(3):
                        bad = [g[0] for g in gl if g[0] in WIDE and not plausible(gl)]
                        if not bad: break
                        ban |= set(bad)
                        g2 = split_segment(p, tt, ban)
                        if plausible(g2) or sum(g[1] for g in g2) / len(g2) < sum(g[1] for g in gl) / len(gl): gl = g2
                    if len(gl) == 1 and gl[0][1] > 0.27 and p.shape[1] >= cap * 0.9:
                        g2 = split_segment(p, tt, ban={gl[0][0]})
                        if len(g2) >= 2 and sum(g[1] for g in g2) / len(g2) < gl[0][1]: gl = g2
                    gl = [fix_case(g, p[:, sum(q[2] for q in gl[:k]):sum(q[2] for q in gl[:k + 1])], tt, cap) for k, g in enumerate(gl)]
                    x = s2
                    for ch, sc, w in gl:
                        items.append((ch, sc, x, w, p[:, x - s2:x - s2 + w], oor))
                        x += w
            # out-of-range run: first glyph under the underline is the ':' marker
            for us, ue in uls:
                for k, g in enumerate(items):
                    if g is not None and g[5] and us - 2 <= g[2] < ue:
                        if g[0] != ":" and g[3] <= cap * 0.55:
                            items[k] = (":",) + g[1:]
                        break
            res.append((ln, close_groups(repair_line(items, t), t)))
        return res

    # pass 1 -> learn this screenshot's real glyph shapes from confident glyphs -> pass 2
    res = run_pass()
    calibrate_case(res, t, cap)
    for it in range(2):
        bank, bankb = {}, {}
        for ln, items in res:
            for g in items:
                if g is None or g[1] > 0.22 or g[0] in WIDE and g[1] > 0.1: continue
                (bankb if g[5] else bank).setdefault(g[0], []).append(g[4])
        for tt, bk, need in ((t, bank, 2), (tb, bankb, 1)):
            for ch, ps in bk.items():
                if len(ps) < need or ch in ":'" and tt is tb: continue
                w = int(np.median([q.shape[1] for q in ps]))
                tt.g[ch] = np.mean([np.asarray(Image.fromarray((q * 255).astype(np.uint8)).resize((w, q.shape[0]), Image.BILINEAR), np.float32) / 255 for q in ps], 0)
        res = run_pass()
    out_lines, low, total = [], 0, 0
    for ln, items in res:
        text, cols = "", []
        for g in items:
            if g is None: text += " "; cols.append(None); continue
            ch, sc, x, w = g[:4]
            total += 1
            if sc > 0.35: low += 1
            reg = im[ln["a"]:ln["b"], x:x + w]; ri = inten[ln["a"]:ln["b"], x:x + w]
            sel = ri > ri.max() * 0.7 if ri.size else None
            col = reg[sel].mean(0) if sel is not None and sel.any() else bg
            text += ch; cols.append(nearest(col))
        out_lines.append((text, cols, ln))
    if bank_out: save_bank(t, tb, cap, bank_out, pitch)
    return out_lines, low, total, t


def split_segment(p, t, ban=()):
    """segment may hold 1..4 touching glyphs: DP over split columns."""
    W = p.shape[1]
    one = min(((score(p, g), ch[0]) for ch, g in t.g.items() if ch[0] not in ban))
    maxw = max(g.shape[1] for g in t.g.values())
    if one[0] < 0.12 or W < 7:
        return [(one[1], one[0], W)]
    # candidate cut columns: low ink columns (valleys between touching glyphs)
    colsum = p.sum(0)
    cuts = [0] + [x for x in range(2, W - 1) if colsum[x] <= np.sort(colsum)[max(0, W // 3)] or colsum[x] < 0.6] + [W]
    cuts = sorted(set(cuts) | set(range(0, W + 1, 1)) if W <= 40 else set(cuts))
    best = {0: (0.0, [])}
    for x in cuts[1:]:
        cand = None
        for x0 in [c for c in cuts if c < x and x - c <= maxw + 2]:
            if x0 not in best: continue
            sub = p[:, x0:x]
            if sub.max() < 0.2: continue
            sc = min(((score(sub, g), ch[0]) for ch, g in t.g.items() if ch[0] not in ban))
            tot = best[x0][0] + sc[0] + 0.06   # per-glyph cost favours fewer glyphs
            if cand is None or tot < cand[0]:
                cand = (tot, best[x0][1] + [(sc[1], sc[0], x - x0)])
        if cand: best[x] = cand
    r = best.get(W)
    if r is None or one[0] + 0.06 <= r[0]: return [(one[1], one[0], W)]
    return r[1]


WIDE = set("Wm@MwV%")


def repair_line(items, t):
    """bracket grammar: a ']' with no open '[' means a '[' got glued into a wide glyph before it (e.g. '[Y' -> 'W')."""
    for _ in range(6):
        depth, start, fixed = 0, 0, False
        for i, g in enumerate(items):
            if g is None or g[0] == "-":
                start = i + 1; continue
            c = g[0]
            if c in "[{": depth += 1
            elif c in "]}":
                if depth == 0:
                    opener = "[" if c == "]" else "{"
                    for j in range(start, i):
                        h = items[j]
                        if h is not None and h[0] in "(<|lI1!":
                            items = items[:j] + [(opener,) + h[1:]] + items[j + 1:]
                            fixed = True
                            break
                    if fixed: break
                    for j in range(i - 1, start - 1, -1):
                        h = items[j]
                        if h is not None and h[0] in WIDE:
                            alt = split_segment(h[4], t, ban=set(WIDE))
                            if len(alt) >= 2 and alt[0][0] in "[{":
                                x = h[2]; new = []
                                for ch, sc, w in alt:
                                    new.append((ch, sc, x, w, h[4][:, x - h[2]:x - h[2] + w], h[5])); x += w
                                items = items[:j] + new + items[j + 1:]
                                fixed = True
                            break
                    if fixed: break
                else: depth -= 1
        if not fixed: break
    return items


def plausible(gl):
    """a touching-glyph segment must look like VP text: '[' only first, ']' only last, no wide glyph glued to a bracket."""
    t = "".join(g[0] for g in gl)
    if len(t) <= 1: return True
    for i, c in enumerate(t):
        if c in "[{" and i != 0: return False
        if c in "]}" and i != len(t) - 1: return False
    return not (t[0] in WIDE and t[-1] in "]}" and "[" not in t and "{" not in t)


CASE = {c: c.upper() for c in "cosuvwxz"}
CASE.update({v: k for k, v in list(CASE.items())})


CASE_T = [2.2]
CASE_UP = [0.0]   # measured top of capitals relative to cap_top (blur moves it up)


def fix_stem(g, patch, t, cap):
    """'!' (gap near the bottom), 'i' (gap near the top), 'l'/'I'/'1' (no gap): look for the gap in the stem."""
    ch = g[0]
    prof = patch.max(1)
    rows = np.where(prof > 0.35)[0]
    if len(rows) < 4 or ch in "I1": return g
    top, bot = rows[0], rows[-1]
    med = float(np.median(prof[top:bot + 1]))
    gaps = [r for r in range(top + 1, bot) if prof[r] < 0.6 * med]
    if not gaps: 
        return ("l", g[1], g[2]) if ch in "!i" and top <= t.asc - cap + CASE_UP[0] + 1 else g
    gmid = (gaps[0] + gaps[-1]) / 2
    rel = (gmid - top) / max(1, bot - top)
    if rel > 0.6: return ("!", g[1], g[2])
    if rel < 0.4: return ("i", g[1], g[2])
    return g
UP_REF = set("BDEFHIKLNPRT")
LO_REF = set("acemnr")


def calibrate_case(res, t, cap):
    """threshold between capital-top and x-height-top, measured on unambiguous letters of this screenshot"""
    up, lo = [], []
    for ln, items in res:
        for g in items:
            if g is None or g[1] > 0.25: continue
            rows = np.where(g[4].max(1) > 0.35)[0]
            if not len(rows): continue
            if g[0] in UP_REF: up.append(rows[0])
            elif g[0] in LO_REF: lo.append(rows[0])
    if len(up) > 5 and len(lo) > 5:
        cap_top = t.asc - cap
        CASE_T[0] = (np.median(up) + np.median(lo)) / 2 - cap_top
        CASE_UP[0] = float(np.median(up)) - cap_top
    else:
        CASE_T[0] = cap * 0.18


def otsu(v, lo, hi):
    v = np.asarray(v, np.float32)
    best = None
    for th in np.arange(lo, hi, 0.25):
        a, b = v[v < th], v[v >= th]
        if len(a) < 3 or len(b) < 3: continue
        sc = len(a) * a.var() + len(b) * b.var()
        if best is None or sc < best[0]: best = (sc, th)
    return best[1] if best else (lo + hi) / 2


def close_groups(items, t):
    """a chord opened with '[' / '{' must close at the end of its group: a final ')', 'j', 'l'... is the closer."""
    out = list(items)
    i = 0
    while i <= len(out):
        # find group [start, i)
        start = i
        while i < len(out) and out[i] is not None and out[i][0] != "-": i += 1
        grp = out[start:i]
        if grp:
            op = grp[0][0]
            closer = {"[": "]", "{": "}"}.get(op)
            if closer and grp[-1][0] != closer and not any(g[0] == closer for g in grp[1:]):
                last = grp[-1]
                if last[0] in ")jJbl1|I}]" and len(grp) >= 2:
                    out[i - 1] = (closer,) + last[1:]
                elif last[0] in WIDE or last[0] in "MNHbdDh":
                    alt = split_segment(last[4], t, ban=set(WIDE) | {last[0]})
                    if len(alt) >= 2 and alt[-1][0] in ")jJbl1|I}]":
                        x = last[2]; new = []
                        for k, (ch, sc, w) in enumerate(alt):
                            if k == len(alt) - 1: ch = closer
                            new.append((ch, sc, x, w, last[4][:, x - last[2]:x - last[2] + w], last[5])); x += w
                        out = out[:i - 1] + new + out[i:]
                        i += len(new) - 1
        i += 1
    return out


def fix_case(g, patch, t, cap):
    """same-shape letters (w/W, o/O, s/S, z/Z...): decide by how high the glyph reaches."""
    ch = g[0]
    if ch in "!liI1|":
        return fix_stem(g, patch, t, cap)
    if ch not in CASE and ch not in "0Oft": return g
    rows = np.where(patch.max(1) > 0.35)[0]
    if len(rows) == 0: return g
    top = rows[0]
    if ch in CASE:
        # column tops, 35th percentile: robust to a neighbour's arm leaking into the slice
        tops = [np.where(patch[:, c] > 0.35)[0][0] for c in range(patch.shape[1]) if (patch[:, c] > 0.35).any()]
        top = int(np.percentile(tops, 35))
    cap_top = t.asc - cap
    if ch in "ft":
        sf, st = score(patch, t.g["f"]), score(patch, t.g["t"])
        if abs(sf - st) > 0.04:
            return ("f" if sf < st else "t", g[1], g[2])
        return ("f" if top < cap_top + CASE_UP[0] - 0.5 else "t", g[1], g[2])
    tall = top <= cap_top + CASE_T[0]
    if ch in CASE:
        want = ch.upper() if tall else ch.lower()
        return (want, g[1], g[2])
    if ch in "0O" and not tall:
        return ("o", g[1], g[2])
    return g


def fix_oor(gl):
    """out-of-range run is ':' + notes + "'" ; the bold ':' is often read as i/l/!/;"""
    gl = list(gl)
    for i, g in enumerate(gl):
        if g[0] in "il!|;1:" and (i + 1 < len(gl)):
            gl[i] = (":", g[1], g[2]); break
    return gl


def nearest(c):
    best = None
    for name, rgb in PALETTE.items():
        d = sum((float(c[i]) - rgb[i]) ** 2 for i in range(3))
        if best is None or d < best[0]: best = (d, name)
    return best[1] if best[0] < 60 ** 2 else "other"


if __name__ == "__main__":
    lines, low, total, t = recognise(sys.argv[1], verbose=True)
    for text, cols, _ in lines:
        print(text)
    print("glyphs", total, "unsure", low)
