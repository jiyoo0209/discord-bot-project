'''
* ❄️ 꽁꽁이 토벌 — 이미지 2장 (보스 · 현황판)
*   바탕 그림(pet/raid/*.jpg)은 미리 만들어 둔 것 — 숫자·순위·기록만 그 위에 그려서 가볍게 (램 128MB)
*   글자 자리는 pet/raid/layout.json (바탕 그림을 만들 때 잰 좌표)
'''
import io
import json
import os

from PIL import Image, ImageDraw

from halloffame.render import _font, _FONT_BOLD, _FONT_MED, _fit
from util.memory import heavy

_DIR = os.path.join(os.path.dirname(__file__), 'raid')
with open(os.path.join(_DIR, 'layout.json'), encoding='utf-8') as f:
    LAY = json.load(f)

WHITE = (255, 255, 255)
GOLD = (255, 210, 120)
MUTE = (159, 180, 216)
SOFT = (207, 224, 247)
RED = (255, 143, 143)
MEDAL = [(255, 210, 120), (223, 230, 243), (233, 168, 122)] + [(124, 205, 247)] * 5


def _icon(name, size=24):
    with Image.open(os.path.join(_DIR, f'ico_{name}.png')) as im:
        return im.convert('RGBA').resize((size, size), Image.LANCZOS)


def _jpg(img):
    buf = io.BytesIO()
    img.convert('RGB').save(buf, 'JPEG', quality=88)
    img.close()
    return buf.getvalue()


def stage_of(left, hp, win=False):
    '''꽁꽁이 모습: 1 여유(67% 초과) · 2 짜증(34~66%) · 3 분노(33% 이하) · 4 토벌 성공'''
    if win:
        return 4
    r = left / hp if hp else 0
    return 1 if r > 0.66 else 2 if r > 0.33 else 3


def _bar(img, box, ratio, c0, c1, radius):
    '''둥근 막대 채우기 (왼쪽 c0 → 오른쪽 c1)'''
    x0, y0, x1, y1 = box
    w = int((x1 - x0) * max(0.0, min(1.0, ratio)))
    if w <= 0:
        return
    h = y1 - y0
    grad = Image.new('RGB', (w, h))
    gd = ImageDraw.Draw(grad)
    full = x1 - x0
    for i in range(w):
        t = i / max(1, full - 1)
        gd.line([(i, 0), (i, h)], fill=tuple(int(a + (b - a) * t) for a, b in zip(c0, c1)))
    mask = Image.new('L', (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], radius=min(radius, w // 2), fill=255)
    img.paste(grad, (x0, y0), mask)


@heavy
def render_boss(left, hp, dday, date_text, win=False):
    '''보스 그림 — left: 남은 체력 · dday: 'D-18' · date_text: '12/19 · 12/9 ~ 1/6' '''
    L = LAY['boss']
    st = stage_of(left, hp, win)
    with Image.open(os.path.join(_DIR, f'boss_{st}.jpg')) as im:
        img = im.convert('RGB')
    d = ImageDraw.Draw(img, 'RGBA')
    # D-day (오른쪽 위)
    x0, y0, x1, y1 = L['dday']
    big = _font(_FONT_BOLD, 42)
    d.text((x1, y0 + 26), '토벌 성공!' if win else dday, font=_font(_FONT_BOLD, 34) if win else big, fill=GOLD, anchor='rm')
    d.text((x1, y1 - 8), date_text, font=_font(_FONT_MED, 16), fill=MUTE, anchor='rm')
    # 체력 막대
    x0, y0, x1, y1 = L['hp']
    _bar(img, (x0 + 2, y0 + 2, x1 - 2, y1 - 2), left / hp if hp else 0, (255, 93, 108), (255, 154, 107), 21)
    d = ImageDraw.Draw(img, 'RGBA')
    f = _font(_FONT_BOLD, 22)
    t = f'{left:,} / {hp:,}'
    tw = d.textlength(t, font=f) + 30
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    heart = _icon('heart', 22)
    img.paste(heart, (int(cx - tw / 2), int(cy - 11)), heart)
    d.text((cx - tw / 2 + 30 + 2, cy + 2), t, font=f, fill=(0, 0, 0, 110), anchor='lm')
    d.text((cx - tw / 2 + 30, cy), t, font=f, fill=WHITE, anchor='lm')
    # 아래 글자 (가운데 안내문은 바탕 그림에 있음)
    x0, y0, x1, y1 = L['hpl']
    cy = (y0 + y1) / 2
    pct = round(left * 100 / hp) if hp else 0
    m = _font(_FONT_MED, 18)
    d.text((x0, cy), '남은 체력 ', font=m, fill=SOFT, anchor='lm')
    d.text((x0 + d.textlength('남은 체력 ', font=m), cy), f'{pct}%', font=_font(_FONT_BOLD, 22), fill=RED, anchor='lm')
    d.text((x1, cy), f'{100 - pct}% 토벌', font=m, fill=SOFT, anchor='rm')
    return _jpg(img)


@heavy
def render_status(s):
    '''현황판 — s: dict(left, hp, win, day_dmg, part, members, hot_n, hot_at, ranking=[(이름, 데미지)…], log=[[시각, 아이콘, 이름, 행동, 데미지]…], stamp)'''
    L = LAY['status']
    with Image.open(os.path.join(_DIR, 'status.jpg')) as im:
        img = im.convert('RGB')
    d = ImageDraw.Draw(img, 'RGBA')
    hp, left = s['hp'], s['left']
    # 오른쪽 위
    x0, y0, x1, y1 = L['dday']
    pct = 100 - (round(left * 100 / hp) if hp else 0)
    d.text((x1, y0 + 20), '토벌 성공!' if s['win'] else f'{pct}% 토벌', font=_font(_FONT_BOLD, 34),
           fill=GOLD if s['win'] else RED, anchor='rm')
    d.text((x1, y1 - 8), f'남은 체력 {left:,}', font=_font(_FONT_MED, 16), fill=MUTE, anchor='rm')
    # 숫자 3칸
    big, small = _font(_FONT_BOLD, 32), _font(_FONT_MED, 17)
    vals = [(f"{s['day_dmg']:,}", ''), (str(s['part']), f" / {s['members']}명"),
            (f"{s['hot_n']}", f"명 · {s['hot_at']}" if s['hot_at'] else '명 · 22:00 · 00:00')]
    for (x0, y0, x1, y1), (v, sub) in zip(L['vv'], vals):
        cy = (y0 + y1) / 2
        d.text((x0, cy), v, font=big, fill=WHITE, anchor='lm')
        if sub:
            d.text((x0 + d.textlength(v, font=big) + 2, cy + 4), sub, font=small, fill=MUTE, anchor='lm')
    # 기여도 순위
    rows = s['ranking'][:len(L['tr'])]
    nf, vf, kf = _font(_FONT_BOLD, 18), _font(_FONT_BOLD, 18), _font(_FONT_BOLD, 15)
    top = rows[0][1] if rows else 1
    rk = 0
    for i, (name, dmg) in enumerate(rows):
        if i == 0 or dmg != rows[i - 1][1]:              # 동점은 같은 등수 (1·1·3위)
            rk = i + 1
        rx0, ry0, rx1, ry1 = L['rk'][i]
        d.ellipse([rx0, ry0, rx1, ry1], fill=MEDAL[rk - 1])
        d.text(((rx0 + rx1) / 2, (ry0 + ry1) / 2), str(rk), font=kf, fill=(26, 32, 64), anchor='mm')
        tx0, ty0, tx1, ty1 = L['tn'][i]
        d.text((tx0, (ty0 + ty1) / 2), _fit(d, name, nf, tx1 - tx0), font=nf, fill=WHITE, anchor='lm')
        bx0, by0, bx1, by1 = L['tbar'][i]
        d.rounded_rectangle([bx0, by0, bx1, by1], radius=6, fill=(255, 255, 255, 26))
        _bar(img, (bx0, by0, bx1, by1), dmg / max(1, top), (124, 205, 247), (185, 166, 255), 6)
        d = ImageDraw.Draw(img, 'RGBA')
        vx0, vy0, vx1, vy1 = L['tv'][i]
        d.text((vx1, (vy0 + vy1) / 2), f'{dmg:,}', font=vf, fill=WHITE, anchor='rm')
    if not rows:
        cx0, cy0, cx1, cy1 = L['cards'][0]
        d.text(((cx0 + cx1) / 2, (cy0 + cy1) / 2), '아직 기록이 없어요 · 첫 눈덩이를 던져보세요!',
               font=_font(_FONT_MED, 17), fill=MUTE, anchor='mm')
    # 최근 활약
    tf, mf, bf, df = _font(_FONT_MED, 14), _font(_FONT_MED, 16), _font(_FONT_BOLD, 16), _font(_FONT_BOLD, 17)
    logs = s['log'][:len(L['lg'])]
    for i, (hm, ic, name, act, dmg) in enumerate(logs):
        lx0, ly0, lx1, ly1 = L['lg'][i]
        cy = (ly0 + ly1) / 2
        if i:
            d.line([(lx0, ly0), (lx1, ly0)], fill=(200, 225, 255, 30), width=1)
        d.text((lx0, cy), hm, font=tf, fill=(142, 163, 199), anchor='lm')
        x = L['lgt'][i][2] + 8
        try:
            ico = _icon(ic, 20)
            img.paste(ico, (int(x), int(cy - 10)), ico)
            d = ImageDraw.Draw(img, 'RGBA')
        except Exception:
            pass
        x += 28
        dm = f'-{dmg:,}' if dmg else ''
        room = lx1 - x - d.textlength(dm, font=df) - 12
        nm = _fit(d, name, bf, max(40, room * 0.5))
        d.text((x, cy), nm, font=bf, fill=WHITE, anchor='lm')
        x += d.textlength(nm, font=bf)
        d.text((x, cy), _fit(d, act, mf, max(20, lx1 - x - d.textlength(dm, font=df) - 12)), font=mf, fill=SOFT, anchor='lm')
        if dm:
            d.text((lx1, cy), dm, font=df, fill=RED, anchor='rm')
    if not logs:
        cx0, cy0, cx1, cy1 = L['cards'][1]
        d.text(((cx0 + cx1) / 2, (cy0 + cy1) / 2), '꽁꽁이 그림 아래 [눈덩이 던지기]를 눌러보세요!',
               font=_font(_FONT_MED, 17), fill=MUTE, anchor='mm')
    x0, y0, x1, y1 = L['foot']
    d.text((x1, (y0 + y1) / 2), f"{s['stamp']} 기준", font=_font(_FONT_MED, 15), fill=(142, 163, 199), anchor='rm')
    return _jpg(img)
