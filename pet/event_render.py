'''
* 깜짝 이벤트 배너 이미지 (1200×440, 밤하늘 테마) — 이벤트마다 한 번만 그림
'''
import io
import os
import random

from PIL import Image, ImageDraw

from board.render import _background, _glow, _sparkle, _glass, _font, _FONT_BOLD, _FONT_MED, WHITE, SKY
from util.memory import heavy
from pet import logic as L

_DIR = os.path.join(os.path.dirname(__file__), 'images')
W, H = 1200, 440
TITLES = {
    'rush': ('선착순 간식 배달!', '버튼을 가장 먼저 누른 사람에게 간식을 배달해요'),
    'cup': ('야바위 — 간식은 어느 컵에?', '컵 3개 중 하나에 간식이! 맞히면 당첨 (틀려도 무한 도전)'),
    'rps': ('몽글이와 가위바위보!', '몽글이를 이기면 당첨 (비기거나 져도 무한 도전)'),
}
ACCENT = {'rush': (255, 190, 90), 'cup': (124, 205, 247), 'rps': (240, 140, 180)}


def _pet(key, size):
    path = os.path.join(_DIR, f'{key}.png')
    with Image.open(path) as im:
        return im.convert('RGBA').resize((size, size), Image.LANCZOS)


def _cup(d, cx, base, w=130, h=140, fill=(250, 236, 222), line=(128, 96, 80)):
    """엎어 놓은 야바위 컵 — 위가 좁고 아래(입구)가 넓음"""
    top = base - h
    d.polygon([(cx - w * 0.32, top), (cx + w * 0.32, top), (cx + w / 2, base), (cx - w / 2, base)], fill=fill, outline=line)
    d.rounded_rectangle([cx - w * 0.32 - 4, top - 10, cx + w * 0.32 + 4, top + 6], radius=8, fill=fill, outline=line, width=4)
    d.rounded_rectangle([cx - w / 2 - 6, base - 14, cx + w / 2 + 6, base + 4], radius=8, fill=fill, outline=line, width=4)
    d.line([(cx - w * 0.40, top + 50), (cx + w * 0.40, top + 50)], fill=(240, 200, 170), width=8)


@heavy
def render_event(kind, need, seed=0):
    img = _background(H, 90 + seed % 7)
    d = ImageDraw.Draw(img, 'RGBA')
    acc = ACCENT[kind]
    title, sub = TITLES[kind]
    # 왼쪽 글자
    _glass(img, [48, 48, 330, 98], r=25, a=230, line=0, fill=acc)
    d = ImageDraw.Draw(img, 'RGBA')
    tag = f'깜짝 이벤트 · {need}명'
    tf = _font(_FONT_BOLD, 26)
    d.text((48 + (282 - d.textlength(tag, font=tf)) / 2, 58), tag, font=tf, fill=(20, 30, 70))
    d.text((48, 120), title, font=_font(_FONT_BOLD, 52), fill=WHITE)
    d.text((50, 196), sub, font=_font(_FONT_MED, 23), fill=(190, 210, 240))
    rf = _font(_FONT_BOLD, 26)
    d.text((50, 250), '당첨 보상', font=_font(_FONT_MED, 21), fill=(150, 175, 210))
    d.text((50, 280), f"몽글 포인트 {L.POINT['event']}P", font=rf, fill=acc)
    d.text((50, 324), '30분 안에 마감 · 자리가 다 차면 끝!', font=_font(_FONT_MED, 20), fill=(150, 175, 210))

    # 오른쪽 그림
    rnd = random.Random(seed)
    if kind == 'rush':
        keys = rnd.sample(['maltese_3', 'corgi_3', 'pomeranian_3', 'dachshund_3', 'cheesecat_3', 'britishlh_3'], 3)
        for i, k in enumerate(keys):
            x, y, s = 700 + i * 150, 120 + (i % 2) * 70, 190
            _glow(img, x + s / 2, y + s / 2, s // 2, acc, 60, 20)
            for j in range(3):   # 달리는 선
                d = ImageDraw.Draw(img, 'RGBA')
                d.line([(x - 40 - j * 14, y + 70 + j * 22), (x + 10 - j * 14, y + 70 + j * 22)], fill=acc + (150,), width=5)
            pet = _pet(k, s)
            img.paste(pet, (int(x), int(y)), pet)
    elif kind == 'cup':
        _glow(img, 900, 290, 200, acc, 50, 40)
        d = ImageDraw.Draw(img, 'RGBA')
        for i, cx in enumerate((750, 900, 1050)):
            _cup(d, cx, 360)
            n = str(i + 1)
            f = _font(_FONT_BOLD, 34)
            d.text((cx - d.textlength(n, font=f) / 2, 280), n, font=f, fill=(128, 96, 80))
        f = _font(_FONT_BOLD, 80)
        d.text((900 - d.textlength('?', font=f) / 2, 70), '?', font=f, fill=WHITE)
        pet = _pet('maltese_3', 150)
        img.paste(pet, (585, 250), pet)
    else:
        _glow(img, 900, 230, 200, acc, 55, 40)
        pet = _pet(rnd.choice(['corgi_3', 'cheesecat_3', 'pomeranian_3']), 230)
        img.paste(pet, (785, 40), pet)
        d = ImageDraw.Draw(img, 'RGBA')
        for i, t in enumerate(('가위', '바위', '보')):
            x = 700 + i * 140
            d.rounded_rectangle([x, 300, x + 120, 362], radius=31, fill=(255, 255, 255, 235), outline=acc, width=4)
            f = _font(_FONT_BOLD, 28)
            d.text((x + 60 - d.textlength(t, font=f) / 2, 314), t, font=f, fill=(60, 50, 80))
    d = ImageDraw.Draw(img, 'RGBA')
    for x, y, s in ((640, 60, 12), (1150, 70, 10), (660, 380, 9), (1160, 390, 11)):
        _sparkle(d, x, y, s)
    buf = io.BytesIO()
    img.save(buf, 'PNG')
    img.close()
    return buf.getvalue()
