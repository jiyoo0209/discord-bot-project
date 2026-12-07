'''
* 대시보드 이미지 렌더러 — 길드 마크 컨셉(남색 밤하늘 · 흰 꽃 · 하늘빛)
*   render_remaining(...) : 1. 이번 주 길퀘 남은 횟수 (모두 완료 화면 포함)
*   render_race(...)      : 2. 누적 길퀘 레이스 (반영 전 누적 점수 · 길퀘+점령)
*   render_warnings(...)  : 3. 누적 경고
*   모두 PNG bytes 반환. 프로필: {닉네임: 이미지 bytes} (없으면 첫 글자)
*   램 절약: 바탕은 RGB(투명도 없는 3바이트) 한 장, 배경 그라데이션·성운은 1/4 크기로 그려 키움,
*            반투명 칸·빛 번짐은 필요한 영역만 잘라 그려 붙임 (큰 레이어를 여러 장 만들지 않음)
*   폰트: halloffame/fonts (Pretendard, SIL OFL 1.1) · 길드 마크: board/emblem.png
'''
import io
import os
import random

from PIL import Image, ImageDraw, ImageFilter

from halloffame.render import _font, _FONT_BOLD, _FONT_MED, _avatar, _fit
from util.memory import heavy

W = 1200
HEAD = 250
WHITE = (255, 255, 255)
SKY = (120, 205, 250)
ICE = (190, 228, 252)
MUTE = (150, 175, 210)
GOLD = (250, 205, 120)
AMBER = (246, 178, 80)
RED = (240, 96, 110)
PINK = (240, 130, 150)
GRAY = (170, 185, 210)
_EMBLEM = os.path.join(os.path.dirname(__file__), 'emblem.png')


# ── 공통 그리기 ──────────────────────────────────────────────
def _background(h, seed):
    '''남색 그라데이션 + 성운 + 보케 + 별 (성운은 1/4 크기로 그려서 키움 → 메모리 절약)'''
    top, bot = (8, 14, 46), (16, 30, 78)
    rnd = random.Random(seed)
    sw, sh = W // 4, max(2, h // 4)
    small = Image.new('RGB', (sw, sh))
    sd0 = ImageDraw.Draw(small)
    for y in range(sh):
        t = y / max(1, sh - 1)
        sd0.line([(0, y), (sw, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(top, bot)))
    neb = Image.new('RGBA', (sw, sh), (0, 0, 0, 0))
    nd = ImageDraw.Draw(neb)
    for c in ((63, 140, 230, 60), (90, 110, 210, 55), (63, 184, 243, 40), (120, 100, 200, 35)):
        for _ in range(max(1, h // 700)):
            cx, cy, r = rnd.randint(0, sw), rnd.randint(0, sh), rnd.randint(55, 95)
            nd.ellipse([cx - r, cy - r * .7, cx + r, cy + r * .7], fill=c)
    neb = neb.filter(ImageFilter.GaussianBlur(25))
    small.paste(neb, (0, 0), neb)
    bg = small.resize((W, h), Image.BILINEAR)   # 흐린 배경이라 키워도 티 안 남
    del small, neb
    for _ in range(int(h / 60)):   # 보케 (작은 원은 그 자리만 흐리게)
        cx, cy, r = rnd.randint(0, W), rnd.randint(0, h), rnd.randint(14, 46)
        _soft_circle(bg, cx, cy, r, (170, 210, 255), rnd.randint(14, 34), 3)
    sd = ImageDraw.Draw(bg, 'RGBA')
    for _ in range(int(W * h / 5000)):
        x, y = rnd.randint(0, W), rnd.randint(0, h)
        r = rnd.choice((.6, .8, 1, 1.3, 1.8))
        sd.ellipse([x - r, y - r, x + r, y + r], fill=(220, 238, 255, rnd.randint(110, 255)))
    for _ in range(max(4, h // 250)):   # 글자 영역을 피해 가장자리 위주
        _sparkle(sd, rnd.choice((rnd.randint(25, 60), rnd.randint(W - 60, W - 25), rnd.randint(700, W - 60))),
                 rnd.randint(20, h - 90), rnd.choice((7, 9, 12)))
    return bg


def _soft_circle(img, cx, cy, r, color, a, blur):
    pad = blur * 3
    lay = Image.new('RGBA', (r * 2 + pad * 2, r * 2 + pad * 2), color + (0,))         # 투명 부분도 같은 색 — 흐리게 할 때 가장자리가 검게 번지지 않게
    ImageDraw.Draw(lay).ellipse([pad, pad, pad + r * 2, pad + r * 2], fill=color + (a,))
    lay = lay.filter(ImageFilter.GaussianBlur(blur))
    img.paste(lay, (int(cx - r - pad), int(cy - r - pad)), lay)


def _glow(img, cx, cy, r, color, a=120, blur=16):
    _soft_circle(img, cx, cy, int(r), color, a, blur)


def _sparkle(d, x, y, s):
    d.polygon([(x, y - s), (x + s * .18, y - s * .18), (x + s, y), (x + s * .18, y + s * .18),
               (x, y + s), (x - s * .18, y + s * .18), (x - s, y), (x - s * .18, y - s * .18)],
              fill=(255, 255, 255, 230))


def _glass(img, box, r=22, a=170, line=60, fill=(20, 34, 84)):
    '''반투명 남색 칸 — 칸 크기만큼만 레이어를 만들어 합성'''
    x0, y0, x1, y1 = (int(v) for v in box)
    lay = Image.new('RGBA', (x1 - x0 + 1, y1 - y0 + 1), (0, 0, 0, 0))
    ImageDraw.Draw(lay).rounded_rectangle([0, 0, x1 - x0, y1 - y0], radius=r, fill=fill + (a,),
                                          outline=(200, 225, 255, line), width=2)
    img.paste(lay, (x0, y0), lay)


def _header(img, title, sub):
    '''길드 마크(원본 모양 그대로) + 제목 + 하늘색 밑줄 + 부제'''
    try:
        em = Image.open(_EMBLEM).convert('RGBA')
        h = 168
        w = int(em.width * h / em.height)
        _glow(img, 60 + w / 2, 44 + h / 2, h // 2, (90, 170, 255), 110, 22)
        em = em.resize((w, h), Image.LANCZOS)
        img.paste(em, (60, 44), em)
    except Exception:
        w = 0
    d = ImageDraw.Draw(img, 'RGBA')
    x = 60 + w + 36
    d.text((x, 70), title, font=_font(_FONT_BOLD, 50), fill=WHITE)
    d.line([(x + 2, 142), (x + 62, 142)], fill=SKY, width=3)
    d.text((x, 158), sub, font=_font(_FONT_MED, 22), fill=MUTE)


def _footer(img, text):
    d = ImageDraw.Draw(img, 'RGBA')
    h = img.height
    d.line([(60, h - 58), (W - 60, h - 58)], fill=(200, 225, 255, 50), width=1)
    f = _font(_FONT_MED, 18)
    d.text(((W - d.textlength(text, font=f)) / 2, h - 42), text, font=f, fill=(140, 165, 200))


def _avatar_at(img, x, y, size, name, data, ring, glow_a=0):
    if glow_a:
        _glow(img, x + size / 2, y + size / 2, size // 2 + 4, ring, glow_a, 10)
    ImageDraw.Draw(img, 'RGBA').ellipse([x - 3, y - 3, x + size + 3, y + size + 3], fill=ring)
    av = _avatar(data, size, name)
    img.paste(av, (int(x), int(y)), av)


def _section_title(img, y, label, color, count):
    d = ImageDraw.Draw(img, 'RGBA')
    hf, cf = _font(_FONT_BOLD, 26), _font(_FONT_MED, 20)
    _sparkle(d, 72, y + 15, 9)
    d.text((92, y - 1), label, font=hf, fill=color)
    d.text((92 + d.textlength(label, font=hf) + 12, y + 5), count, font=cf, fill=MUTE)


def _chips(img, y, names, avatars, ring):
    nf = _font(_FONT_BOLD, 22)
    for i, n in enumerate(names):
        cx, cy = 60 + (i % 4) * 275, y + (i // 4) * 78
        _glass(img, [cx, cy, cx + 255, cy + 62], r=31)
        _avatar_at(img, cx + 9, cy + 9, 44, n, avatars.get(n), ring)
        d = ImageDraw.Draw(img, 'RGBA')
        d.text((cx + 68, cy + 17), _fit(d, n, nf, 172), font=nf, fill=WHITE)
    return y + ((len(names) + 3) // 4) * 78


def _png(img):
    buf = io.BytesIO()
    img.save(buf, 'PNG')
    img.close()
    return buf.getvalue()


# ── 1. 이번 주 길퀘 남은 횟수 ─────────────────────────────────
@heavy
def render_remaining(two, one, resting, done_n, week, stamp, avatars, limit=2):
    rows = lambda n: (n + 3) // 4
    all_done = not two and not one
    if all_done:
        h = HEAD + 30 + 300 + ((52 + rows(len(resting)) * 78 + 30) if resting else 0) + 70
    else:
        h = HEAD + 30 + sum(52 + rows(len(g)) * 78 + 30 for g in (two, one, resting) if g) + 90 + 70
    img = _background(h, 11)
    _header(img, '이번 주 길퀘 남은 횟수', week)
    y = HEAD + 30
    if all_done:
        _glass(img, [60, y, W - 60, y + 270], r=28, a=200, fill=(24, 52, 110), line=110)
        _glow(img, W / 2, y + 95, 70, (120, 205, 250), 120, 30)
        d = ImageDraw.Draw(img, 'RGBA')
        for sx, sy, ss in ((W / 2 - 250, y + 58, 14), (W / 2 + 260, y + 52, 18), (W / 2 - 150, y + 150, 9),
                           (W / 2 + 160, y + 160, 11), (W / 2 - 340, y + 140, 8), (W / 2 + 340, y + 130, 9)):
            _sparkle(d, sx, sy, ss)
        for text, font, color, ty in (('이번 주 길퀘 모두 완료!', _font(_FONT_BOLD, 56), WHITE, 70),
                                      (f'{done_n}명 모두 {limit}회 달성', _font(_FONT_BOLD, 26), SKY, 154),
                                      ('이번 주도 수고 많으셨어요', _font(_FONT_MED, 22), MUTE, 200)):
            d.text(((W - d.textlength(text, font=font)) / 2, y + ty), text, font=font, fill=color)
        y += 300
        groups = [('이번 주 쉬어요 (불가 사유)', GRAY, resting)]
    else:
        groups = [(f'{limit}회 남음', PINK, two), ('1회 남음', AMBER, one), ('이번 주 쉬어요 (불가 사유)', GRAY, resting)]
    for label, color, names in groups:
        if not names:
            continue
        _section_title(img, y, label, color, f'{len(names)}명')
        y = _chips(img, y + 52, names, avatars, color) + 30
    if not all_done:
        _glass(img, [60, y, W - 60, y + 64], r=20, a=200, fill=(28, 70, 130), line=90)
        d = ImageDraw.Draw(img, 'RGBA')
        f = _font(_FONT_BOLD, 24)
        t = f'이번 주 완료 {done_n}명  ·  모두 함께 {limit}회 채워봐요'
        d.text(((W - d.textlength(t, font=f)) / 2, y + 17), t, font=f, fill=ICE)
    _footer(img, f'{stamp} 기준  ·  한 주 길퀘 {limit}회')
    return _png(img)


# ── 2. 누적 길퀘 레이스 ───────────────────────────────────────
LANE_H, X0, X1 = 72, 140, 1080
_RING = {0: GOLD, 1: (215, 225, 240), 2: (225, 165, 115)}


def _crown(d, cx, y, s=0.8):
    pts = [(-22, 0), (-22, -18), (-11, -8), (0, -26), (11, -8), (22, -18), (22, 0)]
    d.polygon([(cx + x * s, y + yy * s) for x, yy in pts], fill=GOLD, outline=(200, 150, 50))
    for x, yy in ((-22, -18), (0, -26), (22, -18)):
        d.ellipse([cx + x * s - 4, y + yy * s - 4, cx + x * s + 4, y + yy * s + 4], fill=(255, 240, 190))


@heavy
def render_race(rows, stamp, avatars, lanes=10):
    '''rows: [(닉네임, 점수)] 점수 높은 순'''
    top, rest = rows[:lanes], rows[lanes:]
    n = max(1, len(top))
    rest_h = 0 if not rest else 76 + ((len(rest) + 2) // 3) * 40
    TOP = HEAD + 40
    h = TOP + n * LANE_H + 40 + rest_h + 70
    img = _background(h, 23)
    _header(img, '마커 누적 길퀘 레이스', '반영 전 누적 점수 (길퀘 + 점령) · 다음 명예/우수 집계 기준')
    _glass(img, [40, TOP - 12, W - 40, TOP + n * LANE_H + 12], r=26, a=185)
    d = ImageDraw.Draw(img, 'RGBA')
    if not top:
        f = _font(_FONT_MED, 24)
        t = '아직 누적된 점수가 없어요'
        d.text(((W - d.textlength(t, font=f)) / 2, TOP + 22), t, font=f, fill=MUTE)
    lf = _font(_FONT_BOLD, 22)
    for i in range(len(top)):
        y = TOP + i * LANE_H
        if i:
            for x in range(70, W - 70, 22):   # 점선 레인
                d.line([(x, y), (x + 10, y)], fill=(200, 225, 255, 45), width=2)
        s = str(i + 1)
        d.text((86 - d.textlength(s, font=lf) / 2, y + 22), s, font=lf, fill=(150, 180, 220))
    if top:
        d.line([(X0 - 18, TOP), (X0 - 18, TOP + n * LANE_H)], fill=(200, 225, 255, 70), width=2)
    lead = max((p for _, p in top), default=1) or 1
    nf, pf, A = _font(_FONT_BOLD, 21), _font(_FONT_MED, 17), 52
    for i, (name, pts) in enumerate(top):
        y = TOP + i * LANE_H + (LANE_H - A) // 2
        cx = X0 + (max(0, pts) / lead) * (X1 - X0 - A)
        ring = _RING.get(i, ICE)
        L = int(cx - X0 + 10)   # 혜성 꼬리 (레인 한 줄 크기 레이어)
        if L > 4:
            tail = Image.new('RGBA', (L + 12, LANE_H), (0, 0, 0, 0))
            td = ImageDraw.Draw(tail)
            for k in range(L):
                t = k / L
                w = 2 + 16 * t
                td.line([(k + 6, LANE_H / 2 - w / 2), (k + 6, LANE_H / 2 + w / 2)], fill=ring + (int(150 * t ** 1.6),))
            tail = tail.filter(ImageFilter.GaussianBlur(3))
            img.paste(tail, (X0 - 16, TOP + i * LANE_H), tail)
        _avatar_at(img, cx, y, A, name, avatars.get(name), ring, 160 if i < 3 else 90)
        d = ImageDraw.Draw(img, 'RGBA')
        if i == 0:
            _crown(d, cx + A / 2, y - 3)
        label, sc = _fit(d, name, nf, 170), f'{pts:g}점'
        w = d.textlength(label, font=nf) + d.textlength(sc, font=pf) + 30
        px = cx + A + 14 if cx + A + 14 + w < W - 50 else cx - w - 14
        _glass(img, [px, y + 9, px + w, y + 43], r=17, a=230, line=80, fill=(32, 52, 110))
        d = ImageDraw.Draw(img, 'RGBA')
        d.text((px + 12, y + 14), label, font=nf, fill=WHITE)
        d.text((px + 18 + d.textlength(label, font=nf), y + 17), sc, font=pf, fill=SKY)
    y = TOP + n * LANE_H + 40
    if rest:
        _glass(img, [40, y, W - 40, y + rest_h - 20], r=22)
        d = ImageDraw.Draw(img, 'RGBA')
        hf, rf = _font(_FONT_BOLD, 22), _font(_FONT_MED, 20)
        _sparkle(d, 74, y + 32, 8)
        d.text((92, y + 18), f'{lanes + 1}위 ~', font=hf, fill=SKY)
        colw = (W - 140) / 3
        for j, (name, pts) in enumerate(rest):
            cx, cy = 74 + (j % 3) * colw, y + 62 + (j // 3) * 40
            d.text((cx, cy), f'{lanes + 1 + j}. {_fit(d, name, rf, colw - 90)}', font=rf, fill=(225, 235, 250))
            sc = f'{pts:g}점'
            d.text((cx + colw - 40 - d.textlength(sc, font=rf), cy), sc, font=rf, fill=MUTE)
    _footer(img, f'{stamp} 기준  ·  반영 전(N) 누적 점수 (길퀘 + 점령)  ·  길마·서마 제외')
    return _png(img)


# ── 3. 누적 경고 ──────────────────────────────────────────────
@heavy
def render_warnings(rows, stamp, avatars, alert=3):
    '''rows: [(닉네임, 경고 수)] 많은 순'''
    h = HEAD + 30 + (max(1, len(rows)) * 86 if rows else 200) + 30 + 70
    img = _background(h, 37)
    _header(img, '누적 경고', f'경고 {alert}회가 되면 관리진에게 알림이 가요')
    y = HEAD + 30
    if not rows:
        _glass(img, [60, y, W - 60, y + 170], r=28, a=200, fill=(24, 52, 110), line=110)
        d = ImageDraw.Draw(img, 'RGBA')
        for text, font, color, ty in (('경고 받은 길드원이 없어요', _font(_FONT_BOLD, 40), WHITE, 42),
                                      ('모두 잘하고 있어요!', _font(_FONT_MED, 22), SKY, 106)):
            d.text(((W - d.textlength(text, font=font)) / 2, y + ty), text, font=font, fill=color)
        _sparkle(d, W / 2 - 290, y + 60, 12)
        _sparkle(d, W / 2 + 290, y + 70, 14)
    nf, cf, sf, ef = _font(_FONT_BOLD, 26), _font(_FONT_BOLD, 24), _font(_FONT_BOLD, 17), _font(_FONT_BOLD, 22)
    for name, w in rows:
        danger = w >= alert
        acc = RED if danger else AMBER
        _glass(img, [60, y, W - 60, y + 70], r=24, a=200, fill=(80, 30, 60) if danger else (78, 58, 40),
               line=170 if danger else 120)
        _avatar_at(img, 80, y + 10, 50, name, avatars.get(name), acc, 120 if danger else 60)
        d = ImageDraw.Draw(img, 'RGBA')
        label = _fit(d, name, nf, 420)
        d.text((150, y + 19), label, font=nf, fill=WHITE)
        if danger:
            nx, tw = 150 + d.textlength(label, font=nf) + 14, d.textlength('주의', font=sf)
            d.rounded_rectangle([nx, y + 22, nx + tw + 22, y + 50], radius=14, fill=RED)
            d.text((nx + 11, y + 25), '주의', font=sf, fill=WHITE)
        slots = min(max(alert, w), 8)
        bx = W - 60 - 30 - 70 - slots * 50
        for k in range(slots):
            x, cy = bx + k * 50, y + 35
            if k < w:
                _glow(img, x + 18, cy, 12, acc, 140, 8)
                d = ImageDraw.Draw(img, 'RGBA')
                d.ellipse([x + 4, cy - 14, x + 32, cy + 14], fill=acc)
                d.text((x + 15, cy - 14), '!', font=ef, fill=WHITE)
            else:
                d.ellipse([x + 4, cy - 14, x + 32, cy + 14], outline=(200, 225, 255, 70), width=2)
        t = f'{w}회'
        d.text((W - 60 - 28 - d.textlength(t, font=cf), y + 20), t, font=cf, fill=acc)
        y += 86
    _footer(img, f'{stamp} 기준  ·  매주 월요일 0시 정산')
    return _png(img)
