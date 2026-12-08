'''
* 마커 몽글이 — 이미지
*   render_card(p, today) : 채널에 걸리는 펫 카드 (남색 밤하늘 · 이름표 · 펫 그림 · 단계/경험치/먹이)
*   render_book(name, book) : 도감 (종 × 등급 표, 못 얻은 칸은 실루엣)
*   render_farm(name, book) : 몽글이 농장 (모은 펫을 들판에 배치)
*   그림: pet/images/*.png (400px). 작게 줄인 그림만 메모리에 잠깐 보관
'''
import io
import os
import random
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFilter

from board.render import (_background, _glass, _glow, _sparkle, _font, _FONT_BOLD, _FONT_MED,
                          WHITE, SKY, ICE, MUTE, GOLD)
from halloffame.render import _fit
from pet import logic as L
from util.memory import heavy

_DIR = os.path.join(os.path.dirname(__file__), 'images')
_BG_DIR = os.path.join(os.path.dirname(__file__), 'backgrounds')
GRADE_COLOR = {'common': (183, 155, 140), 'rare': (90, 143, 224), 'unique': (154, 111, 224),
               'legendary': (224, 168, 46), 'prestige': (226, 103, 138), 'mythology': (138, 99, 216),
               'h1': (150, 140, 235), 'h2': (125, 110, 230), 'h3': (170, 110, 225),   # ✦ 히든
               L.XMAS_GRADE: (232, 62, 78)}                                           # 🎄 시즌 레어
W = 1200


@lru_cache(maxsize=36)      # 도감용 작은 그림(118px) 위주 — 카드용 큰 그림은 아래에서 캐시 없이 읽음
def _img(key, size):
    path = os.path.join(_DIR, f'{key}.png')
    if not os.path.exists(path) and key.startswith('x_'):   # 🎄 시즌 몽글이: 크리스마스 그림이 없는 단계(3단계)는 원래 종 그림
        path = os.path.join(_DIR, key[2:].replace('_' + L.XMAS_GRADE, '_rare') + '.png')
    if not os.path.exists(path):
        path = os.path.join(_DIR, 'egg_1.png')
    with Image.open(path) as im:
        return im.convert('RGBA').resize((size, size), Image.LANCZOS)


def img_name(data, stem):
    '''바이트 → 파일 이름 (JPEG 면 .jpg)'''
    return f"{stem}.{'jpg' if data[:2] == b'\xff\xd8' else 'png'}"


def _png(img):
    buf = io.BytesIO()
    img.save(buf, 'PNG')
    img.close()
    return buf.getvalue()


def _jpg(img, q=85):
    '''별 배경 그림 — PNG 보다 2~3배 작아서 디스코드에 빨리 올라감'''
    buf = io.BytesIO()
    img.convert('RGB').save(buf, 'JPEG', quality=q)
    img.close()
    return buf.getvalue()


def _pill(d, x, y, text, font, fill, color, pad=16, h=40):
    w = d.textlength(text, font=font) + pad * 2
    d.rounded_rectangle([x, y, x + w, y + h], radius=h // 2, fill=fill)
    d.text((x + pad, y + (h - font.size) / 2 - 2), text, font=font, fill=color)
    return w


def bg_path(key):
    for ext in ('jpg', 'png'):
        path = os.path.join(_BG_DIR, f'{key}.{ext}')
        if key and os.path.exists(path):
            return path
    return None


# ── 배경별 색 테마 ── 키가 없으면 기본(밤하늘)
_BASE = dict(acc=(124, 205, 247), bar=(63, 184, 243), track=(255, 255, 255, 30),
             title=WHITE, sub=(159, 180, 216), text=(207, 224, 247), shadow=None,
             box=(20, 34, 84), box_a=200, line=(200, 225, 255, 70), num=WHITE, lab=(142, 163, 199), off=(120, 140, 175),
             tag=(255, 255, 255, 245), tagtext=(43, 53, 87), tagsub=(107, 120, 150), glow=(150, 200, 255),
             shade=((8, 14, 46, 40), (8, 14, 46, 120)))      # (왼쪽, 오른쪽 글씨 영역) 덮는 색
THEMES = {
    'meadow': dict(acc=(120, 210, 90), bar=(84, 190, 72), track=(255, 255, 255, 150),
                   title=(28, 62, 92), sub=(62, 98, 118), text=(36, 70, 88), shadow=(255, 255, 255, 170),
                   box=(240, 255, 240), box_a=205, line=(96, 190, 110, 230), num=(30, 96, 52), lab=(64, 116, 74), off=(140, 170, 150),
                   glow=(255, 250, 200), shade=((255, 255, 255, 0), (255, 255, 255, 60))),
    'sakura': dict(acc=(255, 150, 195), bar=(255, 120, 175), track=(255, 255, 255, 120),
                   title=WHITE, sub=(255, 244, 252), text=(112, 52, 108), shadow=(150, 90, 170, 110),
                   box=(255, 238, 245), box_a=225, line=(255, 170, 205, 255), num=(120, 50, 85), lab=(160, 90, 125), off=(200, 160, 180),
                   low=(112, 52, 108), tagtext=(110, 45, 80), glow=(255, 200, 225), shade=((90, 60, 150, 0), (90, 60, 150, 45))),
    'autumn': dict(acc=(255, 214, 120), bar=(255, 165, 60), track=(255, 230, 200, 60),
                   title=(255, 246, 228), sub=(255, 222, 185), text=(255, 236, 210), shadow=(60, 20, 30, 140),
                   box=(96, 40, 42), box_a=175, line=(255, 170, 90, 220), num=(255, 232, 195), lab=(255, 205, 165), off=(200, 150, 130),
                   tag=(255, 246, 228, 245), tagtext=(95, 50, 40), glow=(255, 190, 120), shade=((40, 15, 30, 10), (40, 15, 30, 70))),
    'night': dict(box=(30, 32, 100), box_a=170, line=(190, 200, 255, 120), glow=(170, 180, 255),
                  shade=((10, 10, 50, 0), (10, 10, 50, 50))),
    'aurora': dict(acc=(150, 225, 255), bar=(70, 205, 245), box=(45, 62, 140), box_a=150, line=(225, 238, 255, 190),
                   glow=(170, 235, 255), shadow=(20, 30, 80, 130), shade=((10, 20, 60, 0), (10, 20, 60, 55))),
    'ocean': dict(acc=(70, 235, 235), bar=(40, 215, 220), track=(255, 255, 255, 60),
                  sub=(205, 245, 250), text=(225, 250, 252), box=(18, 112, 140), box_a=150, line=(190, 250, 255, 200),
                  num=WHITE, lab=(200, 240, 245), glow=(150, 245, 245), shadow=(0, 60, 90, 140),
                  shade=((0, 40, 70, 0), (0, 40, 70, 55))),
    'xmas': dict(acc=(232, 62, 78), bar=(232, 62, 78), track=(255, 255, 255, 85),
                 title=WHITE, sub=(255, 232, 200), text=(255, 248, 238), low=(255, 232, 200), shadow=(40, 20, 60, 170),
                 box=(92, 28, 60), box_a=150, line=(255, 214, 140, 240), num=WHITE, lab=(255, 214, 180), off=(200, 190, 220),
                 tag=(206, 44, 58, 250), tagtext=WHITE, tagsub=(255, 214, 214),
                 glow=(255, 214, 150), shade=((25, 10, 50, 0), (25, 10, 50, 80))),
}


def theme(key):
    return {**_BASE, **THEMES.get(key or '', {})} if bg_path(key) else dict(_BASE)


def _card_bg(key, H, seed, T):
    '''상점 배경이 있으면 그 그림(꽉 채워 자름) + 글씨 영역만 살짝 덮기. 없으면 기본 밤하늘'''
    path = bg_path(key)
    if not path:
        return _background(H, seed)
    with Image.open(path) as im:
        im = im.convert('RGB')
        r = max(W / im.width, H / im.height)
        if r != 1:
            im = im.resize((round(im.width * r), round(im.height * r)), Image.LANCZOS)
        x, y = (im.width - W) // 2, (im.height - H) // 2
        bg = im.crop((x, y, x + W, y + H))
    left, right = T['shade']
    shade = Image.new('RGBA', (W, H), left)
    sd = ImageDraw.Draw(shade)
    for i in range(80):                                 # 왼쪽 → 오른쪽으로 부드럽게
        t = i / 79
        sd.line([(460 + i, 0), (460 + i, H)], fill=tuple(int(a + (b - a) * t) for a, b in zip(left, right)))
    sd.rectangle([540, 0, W, H], fill=right)
    bg.paste(shade, (0, 0), shade)
    return bg


def _box(img, box, T, r=18):
    x0, y0, x1, y1 = (int(v) for v in box)
    lay = Image.new('RGBA', (x1 - x0 + 1, y1 - y0 + 1), (0, 0, 0, 0))
    ImageDraw.Draw(lay).rounded_rectangle([0, 0, x1 - x0, y1 - y0], radius=r, fill=T['box'] + (T['box_a'],),
                                          outline=T['line'], width=3)
    img.paste(lay, (x0, y0), lay)


def _text(d, xy, text, font, fill, T):
    if T['shadow']:
        d.text((xy[0] + 2, xy[1] + 2), text, font=font, fill=T['shadow'])
    d.text(xy, text, font=font, fill=fill)


# ── 펫 카드 ─────────────────────────────────────────────
@heavy
def render_card(p, today, bg=None):
    '''bg: 미리보기용 배경 키 (없으면 펫에 적용된 배경)'''
    H = 520
    key = p['bg'] if bg is None else bg
    T = theme(key)
    img = _card_bg(key, H, 7 + len(p['user_name']), T)
    d = ImageDraw.Draw(img, 'RGBA')
    # 왼쪽: 이름표 + 펫
    nf = _font(_FONT_BOLD, 30)
    sf = _font(_FONT_MED, 22)
    label = _fit(d, p['user_name'], nf, 300)
    tw = d.textlength(label, font=nf) + d.textlength('의 펫', font=sf) + 44
    cx = 260
    _glow(img, cx, 60, 60, T['glow'], 90, 22)
    d = ImageDraw.Draw(img, 'RGBA')
    d.rounded_rectangle([cx - tw / 2, 30, cx + tw / 2, 84], radius=27, fill=T['tag'])
    d.text((cx - tw / 2 + 22, 40), label, font=nf, fill=T['tagtext'])
    d.text((cx - tw / 2 + 22 + d.textlength(label, font=nf) + 4, 49), '의 펫', font=sf, fill=T['tagsub'])
    glow_c = GRADE_COLOR.get(p['grade'], T['glow']) if p['stage'] == 4 else T['glow']
    _glow(img, cx, 300, 170, glow_c, 70 if p['stage'] < 4 else 120, 40)
    pet = _img.__wrapped__(L.image_key(p), 380)   # 큰 그림은 쓰고 바로 버림 (캐시 X)
    img.paste(pet, (cx - 190, 102), pet)
    d = ImageDraw.Draw(img, 'RGBA')
    sad = L.is_sad(p, today)

    # 오른쪽: 상태
    x = 520
    tf = _font(_FONT_BOLD, 46)
    sp = L.species_ko(p)
    name = L.pet_title(p)
    title = L.STAGE_NAME[p['stage']] + ('' if p['stage'] == 1 else f' {name}')
    if p['stage'] == 4:
        title = f"{L.GRADE_KO[p['grade']]} {name}"
    _text(d, (x, 40), _fit(d, title, tf, 640), tf, T['title'], T)
    if p['stage'] == 4:
        gc = GRADE_COLOR[p['grade']]
        tag = f"★ 히든 · {L.GRADE_KO[p['grade']]}" if p['species'] == L.HIDDEN else f"{L.GRADE_KO[p['grade']]} 등급"
        _pill(d, x, 104, tag, _font(_FONT_BOLD, 22), gc + (255,), WHITE, h=38)
    else:
        _text(d, (x, 108), f'종류 · {sp}', _font(_FONT_MED, 22), T['sub'], T)
    # 단계 점
    y = 168
    for i in range(4):
        on = i < p['stage']
        cx2 = x + 14 + i * 34
        if on:
            _glow(img, cx2, y + 12, 9, T['acc'], 140, 6)
            d = ImageDraw.Draw(img, 'RGBA')
        d.ellipse([cx2 - 11, y + 1, cx2 + 11, y + 23], fill=T['acc'] if on else (255, 255, 255, 60),
                  outline=T['line'][:3] + (150,), width=2)
    _text(d, (x + 150, y), f"{p['stage']} / 4단계", _font(_FONT_MED, 20), T['sub'], T)
    # 경험치 바
    y = 214
    have, need = L.progress(p)
    bw = 620
    d.rounded_rectangle([x, y, x + bw, y + 20], radius=10, fill=T['track'])
    fw = max(20, bw * min(1, have / need)) if p['stage'] < 4 else bw
    d.rounded_rectangle([x, y, x + fw, y + 20], radius=10, fill=T['bar'] if p['stage'] < 4 else GRADE_COLOR[p['grade']])
    ef = _font(_FONT_MED, 20)
    etext = (f'경험치 {have} / {need}  ·  다음 단계까지 {need - have}' if p['stage'] < 4
             else '다 자랐어요! 도감에 등록됐어요')
    _text(d, (x, y + 30), etext, ef, T['text'], T)
    # 먹이 칸
    y = 300
    boxes = [('밥', p['rice'], '🍚'), ('특식', p['special'], '🍖'),
             ('씻기기', 0 if not L.can_wash(p, today) else 1, '🫧'), ('포인트', p['point'], '🪙')]
    bwid, gap = 140, 20
    lf, nf2 = _font(_FONT_MED, 18), _font(_FONT_BOLD, 34)
    for i, (lab, n, _e) in enumerate(boxes):
        bx = x + i * (bwid + gap)
        _box(img, [bx, y, bx + bwid, y + 98], T)
        d = ImageDraw.Draw(img, 'RGBA')
        val = (('가능' if n else '완료') if lab == '씻기기' else f'{n}P' if lab == '포인트' else str(n))
        f = _font(_FONT_BOLD, 28) if lab == '씻기기' else nf2
        while d.textlength(val, font=f) > bwid - 16:
            f = _font(_FONT_BOLD, f.size - 2)
        col = T['num'] if (n or lab == '씻기기') else T['off']
        d.text((bx + (bwid - d.textlength(val, font=f)) / 2, y + 14), val, font=f, fill=col)
        d.text((bx + (bwid - d.textlength(lab, font=lf)) / 2, y + 62), lab, font=lf, fill=T['lab'])
    # 기분 · 간식
    y = 426
    mf = _font(_FONT_MED, 22)
    if p['stage'] == 4:
        mood = '💖 다 자랐어요!  ·  새 알을 받을 수 있어요'
    elif sad:
        mood = '시무룩해요… 간식을 주면 기운을 차려요'
    elif p['last_care'] == today:
        mood = '기분 좋음'
    else:
        mood = '심심해요'
    recv = 0 if p['snack_date'] != today else p['snack_cnt']
    ch = L.charm_text(p)
    if ch:
        mood = mood.replace('💖 ', '') + '  ·  ' + ch
    _text(d, (x, y), mood.replace('💖 ', ''), mf, (255, 190, 200) if sad and not T['shadow'] else T['text'], T)
    if p['stage'] < 4:
        _text(d, (x, y + 36), f'오늘 받은 간식 {recv} / {L.SNACK_RECV_MAX}', mf, T.get('low', T['sub']), T)
    if bg_path(key):                       # 그림 배경은 JPEG (PNG 의 1/3 크기)
        out = img.convert('RGB')
        img.close()
        buf = io.BytesIO()
        out.save(buf, 'JPEG', quality=90)
        return buf.getvalue()
    return _png(img)


# ── 도감 ────────────────────────────────────────────────
@heavy
def render_book(name, book, stamp):
    '''book: [(species, grade, date, pet_name)] — 같은 칸 여러 번 = ×N · stamp: 오른쪽 아래 글 (마지막 등록일)'''
    species = list(L.SPECIES)
    own = {}
    for sp, gr, dt, *_ in book:
        if sp not in L.SPECIES:                          # 🎄 시즌 몽글이는 시즌 도감에
            continue
        c, first = own.get((sp, gr), (0, dt))
        own[(sp, gr)] = (c + 1, min(first, dt) if first else dt)
    got = len(own)
    total = sum(len(L.grades_of(sp)) for sp in species)
    CELL_W, CELL_H, GAP, LEFT = 150, 178, 12, 190
    top = 250
    H = top + 40 + len(species) * (CELL_H + GAP) + 70
    img = _background(H, 41)
    d = ImageDraw.Draw(img, 'RGBA')
    # 머리
    try:
        em = Image.open(os.path.join(os.path.dirname(__file__), '..', 'board', 'emblem.png')).convert('RGBA')
        eh = 130
        em = em.resize((int(em.width * eh / em.height), eh), Image.LANCZOS)
        _glow(img, 50 + em.width / 2, 40 + eh / 2, eh // 2, (90, 170, 255), 100, 20)
        img.paste(em, (50, 40), em)
        hx = 50 + em.width + 30
    except Exception:
        hx = 60
    d = ImageDraw.Draw(img, 'RGBA')
    d.text((hx, 56), _fit(d, f'{name}님의 마커 몽글이 도감', _font(_FONT_BOLD, 44), 650), font=_font(_FONT_BOLD, 44), fill=WHITE)
    d.text((hx, 118), f'지금까지 키워낸 몽글이 친구들 · 총 {len(book)}마리 완성', font=_font(_FONT_MED, 21), fill=(159, 180, 216))
    bf = _font(_FONT_BOLD, 54)
    t = str(got)
    d.text((W - 60 - d.textlength(f' / {total}', font=_font(_FONT_MED, 26)) - d.textlength(t, font=bf), 44), t, font=bf, fill=SKY)
    d.text((W - 60 - d.textlength(f' / {total}', font=_font(_FONT_MED, 26)), 66), f' / {total}', font=_font(_FONT_MED, 26), fill=(159, 180, 216))
    pt = f'도감 완성률 {got * 100 // total}%'
    d.text((W - 60 - d.textlength(pt, font=_font(_FONT_MED, 18)), 112), pt, font=_font(_FONT_MED, 18), fill=(159, 180, 216))
    d.rounded_rectangle([50, 176, W - 50, 190], radius=7, fill=(255, 255, 255, 30))
    d.rounded_rectangle([50, 176, 50 + max(14, (W - 100) * got / total), 190], radius=7, fill=(63, 184, 243))
    # 열 제목
    hf = _font(_FONT_BOLD, 19)
    for j, g in enumerate(L.GRADES):
        cx = LEFT + j * (CELL_W + GAP) + CELL_W / 2
        t = L.GRADE_KO[g]
        d.text((cx - d.textlength(t, font=hf) / 2, top - 32), t, font=hf, fill=GRADE_COLOR[g])
    tag_f, date_f, cnt_f = _font(_FONT_BOLD, 14), _font(_FONT_MED, 14), _font(_FONT_BOLD, 14)
    for i, sp in enumerate(species):
        y = top + i * (CELL_H + GAP)
        grades = L.grades_of(sp)
        n = sum(1 for g in grades if (sp, g) in own)
        hidden = sp == L.HIDDEN
        label = ('★ ' + L.SPECIES[sp]) if (hidden and n) else ('★ ???' if hidden else L.SPECIES[sp])
        d.text((56, y + CELL_H / 2 - 26), label, font=_font(_FONT_BOLD, 22), fill=(200, 180, 255) if hidden else WHITE)
        d.text((56, y + CELL_H / 2 + 6), f'{n} / {len(grades)}' + ('  히든' if hidden else ''), font=_font(_FONT_MED, 18), fill=SKY)
        for j, g in enumerate(grades):
            x = LEFT + j * (CELL_W + GAP)
            gc = GRADE_COLOR[g]
            o = own.get((sp, g))
            pic = _img(f'{sp}_{g}', 118)
            if o:
                _glow(img, x + CELL_W / 2, y + CELL_H / 2, CELL_W // 2, gc, 70, 14)
                d = ImageDraw.Draw(img, 'RGBA')
                d.rounded_rectangle([x, y, x + CELL_W, y + CELL_H], radius=20, fill=(255, 250, 246), outline=gc, width=4)
                img.paste(pic, (int(x + (CELL_W - 118) / 2), y + 26), pic)
                d = ImageDraw.Draw(img, 'RGBA')
                _pill(d, x + 8, y + 8, L.GRADE_KO[g], tag_f, gc + (255,), WHITE, pad=9, h=24)
                if o[0] > 1:
                    t = f'×{o[0]}'
                    w = d.textlength(t, font=cnt_f) + 16
                    d.rounded_rectangle([x + CELL_W - 8 - w, y + 8, x + CELL_W - 8, y + 32], radius=12, fill=(43, 53, 87))
                    d.text((x + CELL_W - w, y + 11), t, font=cnt_f, fill=WHITE)
                t = f'{o[1][4:6]}/{o[1][6:8]} 첫 획득' if len(o[1]) == 8 else ''
                d.text((x + (CELL_W - d.textlength(t, font=date_f)) / 2, y + CELL_H - 26), t, font=date_f, fill=(160, 126, 110))
            else:
                _glass(img, [x, y, x + CELL_W, y + CELL_H], r=20, a=60, line=55, fill=(255, 255, 255))
                if hidden:   # 히든은 실루엣도 안 보여줌 — 물음표만
                    d = ImageDraw.Draw(img, 'RGBA')
                    qf = _font(_FONT_BOLD, 64)
                    d.text((x + (CELL_W - d.textlength('?', font=qf)) / 2, y + 48), '?', font=qf, fill=(200, 180, 255, 120))
                else:
                    sil = Image.new('RGBA', pic.size, (230, 238, 255, 0))
                    sil.putalpha(pic.getchannel('A').point(lambda v: v * 34 // 255))
                    img.paste(sil, (int(x + (CELL_W - 118) / 2), y + 26), sil)
                d = ImageDraw.Draw(img, 'RGBA')
                _pill(d, x + 8, y + 8, '???' if hidden else L.GRADE_KO[g], tag_f, (255, 255, 255, 46), (185, 198, 220), pad=9, h=24)
                d.text((x + (CELL_W - d.textlength('???', font=date_f)) / 2, y + CELL_H - 26), '???', font=date_f, fill=(108, 122, 152))
    ff = _font(_FONT_MED, 16)
    d.text((56, H - 44), '×숫자 = 같은 펫을 키운 횟수 · 어두운 칸 = 아직 못 만난 친구', font=ff, fill=(142, 163, 199))
    d.text((W - 56 - d.textlength(stamp, font=ff), H - 44), stamp, font=ff, fill=(142, 163, 199))
    return _jpg(img)


# ── 🎄 시즌 도감 ────────────────────────────────────────
SEASONS = [('크리스마스', '12/9 ~ 1/6', list(L.XMAS))]     # 새 시즌이 생기면 여기에 한 줄씩


@heavy
def render_season(name, book, stamp):
    '''시즌 몽글이 도감 — 시즌마다 한 줄 (7칸). book: [(species, grade, date, pet_name, …)]'''
    own = {}
    for sp, gr, dt, *_ in book:
        if sp in L.XMAS:
            c, first = own.get(sp, (0, dt))
            own[sp] = (c + 1, min(first, dt) if first else dt)
    total = sum(len(s[2]) for s in SEASONS)
    got = len(own)
    CW, CH, GAP = 142, 186, 12
    H = 250 + len(SEASONS) * 290 + 150
    img = _background(H, 77)
    _glow(img, W - 160, 40, 220, (230, 120, 140), 60, 60)
    d = ImageDraw.Draw(img, 'RGBA')
    try:
        em = Image.open(os.path.join(os.path.dirname(__file__), '..', 'board', 'emblem.png')).convert('RGBA')
        eh = 120
        em = em.resize((int(em.width * eh / em.height), eh), Image.LANCZOS)
        _glow(img, 50 + em.width / 2, 40 + eh / 2, eh // 2, (90, 170, 255), 100, 20)
        img.paste(em, (50, 40), em)
        hx = 50 + em.width + 30
    except Exception:
        hx = 60
    d = ImageDraw.Draw(img, 'RGBA')
    d.text((hx, 54), _fit(d, f'{name}님의 시즌 도감', _font(_FONT_BOLD, 44), 640), font=_font(_FONT_BOLD, 44), fill=WHITE)
    d.text((hx, 116), f'그 계절에만 만날 수 있는 특별한 몽글이 · 총 {sum(c for c, _ in own.values())}마리 완성',
           font=_font(_FONT_MED, 21), fill=(220, 200, 220))
    bf, sf = _font(_FONT_BOLD, 54), _font(_FONT_MED, 26)
    t, t2 = str(got), f' / {total}'
    d.text((W - 60 - d.textlength(t2, font=sf) - d.textlength(t, font=bf), 44), t, font=bf, fill=(255, 140, 140))
    d.text((W - 60 - d.textlength(t2, font=sf), 66), t2, font=sf, fill=(200, 190, 215))
    pt = f'시즌 도감 {got * 100 // max(1, total)}%'
    d.text((W - 60 - d.textlength(pt, font=_font(_FONT_MED, 18)), 112), pt, font=_font(_FONT_MED, 18), fill=(200, 190, 215))
    d.rounded_rectangle([50, 176, W - 50, 190], radius=7, fill=(255, 255, 255, 30))
    if got:
        d.rounded_rectangle([50, 176, 50 + max(14, (W - 100) * got / total), 190], radius=7, fill=(240, 110, 100))
    tag_f, date_f, nm_f, cnt_f = _font(_FONT_BOLD, 14), _font(_FONT_MED, 13), _font(_FONT_BOLD, 16), _font(_FONT_BOLD, 14)
    red = GRADE_COLOR[L.XMAS_GRADE]
    y0 = 222
    for title, period, sps in SEASONS:
        box = [50, y0, W - 50, y0 + 270]
        _glass(img, box, r=24, a=150, line=90, fill=(60, 30, 70))
        d = ImageDraw.Draw(img, 'RGBA')
        pf = _font(_FONT_BOLD, 22)
        pw = d.textlength(title, font=pf) + 36
        d.rounded_rectangle([76, y0 + 20, 76 + pw, y0 + 58], radius=12, fill=(206, 60, 70))
        d.rounded_rectangle([76 + pw * .55, y0 + 20, 76 + pw, y0 + 58], radius=12, fill=(70, 150, 100))
        d.rectangle([76 + pw * .55, y0 + 20, 76 + pw * .55 + 14, y0 + 58], fill=(70, 150, 100))
        d.text((94, y0 + 26), title, font=pf, fill=WHITE)
        d.text((76 + pw + 16, y0 + 30), period, font=_font(_FONT_MED, 17), fill=(220, 210, 230))
        n = sum(1 for s in sps if s in own)
        c = f'{n} / {len(sps)}'
        d.text((W - 76 - d.textlength(c, font=_font(_FONT_BOLD, 20)), y0 + 28), c, font=_font(_FONT_BOLD, 20), fill=GOLD)
        x0 = (W - (len(sps) * CW + (len(sps) - 1) * GAP)) / 2
        cy = y0 + 72
        for i, sp in enumerate(sps):
            x = x0 + i * (CW + GAP)
            o = own.get(sp)
            pic = _img(f'{sp}_{L.XMAS_GRADE}', 112)
            nm = L.SPECIES.get(sp[2:], sp)
            if o:
                _glow(img, x + CW / 2, cy + CH / 2, CW // 2, red, 70, 14)
                d = ImageDraw.Draw(img, 'RGBA')
                d.rounded_rectangle([x, cy, x + CW, cy + CH], radius=18, fill=(255, 250, 246), outline=red, width=4)
                img.paste(pic, (int(x + (CW - 112) / 2), cy + 30), pic)
                d = ImageDraw.Draw(img, 'RGBA')
                _pill(d, x + 8, cy + 8, '시즌 레어', tag_f, red + (255,), WHITE, pad=8, h=22)
                if o[0] > 1:
                    t = f'×{o[0]}'
                    w = d.textlength(t, font=cnt_f) + 14
                    d.rounded_rectangle([x + CW - 8 - w, cy + 8, x + CW - 8, cy + 30], radius=11, fill=(43, 53, 87))
                    d.text((x + CW - 1 - w, cy + 10), t, font=cnt_f, fill=WHITE)
                d.text((x + (CW - d.textlength(nm, font=nm_f)) / 2, cy + CH - 46), nm, font=nm_f, fill=(70, 50, 60))
                t = f'{o[1][4:6]}/{o[1][6:8]} 첫 획득' if len(o[1]) == 8 else ''
                d.text((x + (CW - d.textlength(t, font=date_f)) / 2, cy + CH - 24), t, font=date_f, fill=(160, 126, 110))
            else:
                _glass(img, [x, cy, x + CW, cy + CH], r=18, a=60, line=55, fill=(255, 255, 255))
                sil = Image.new('RGBA', pic.size, (230, 225, 255, 0))
                sil.putalpha(pic.getchannel('A').point(lambda v: v * 40 // 255))
                img.paste(sil, (int(x + (CW - 112) / 2), cy + 30), sil)
                d = ImageDraw.Draw(img, 'RGBA')
                _pill(d, x + 8, cy + 8, '시즌 레어', tag_f, (255, 255, 255, 46), (200, 195, 220), pad=8, h=22)
                d.text((x + (CW - d.textlength(nm, font=nm_f)) / 2, cy + CH - 46), nm, font=nm_f, fill=(200, 200, 225))
                d.text((x + (CW - d.textlength('???', font=date_f)) / 2, cy + CH - 24), '???', font=date_f, fill=(140, 140, 170))
        y0 += 290
    # 다음 시즌
    d = ImageDraw.Draw(img, 'RGBA')
    by = y0 + 4
    for xx in range(50, W - 50, 18):
        d.line([(xx, by), (xx + 9, by)], fill=(255, 255, 255, 70), width=2)
        d.line([(xx, by + 84), (xx + 9, by + 84)], fill=(255, 255, 255, 70), width=2)
    d.text((80, by + 16), '다음 시즌을 기다려요', font=_font(_FONT_BOLD, 22), fill=WHITE)
    d.text((80, by + 48), '새 시즌이 열리면 이 아래에 한 줄씩 추가돼요', font=_font(_FONT_MED, 17), fill=(190, 200, 225))
    ff = _font(_FONT_MED, 16)
    d.text((56, H - 44), '시즌 몽글이는 상점의 시즌 알에서 중복 없이 나와요 · 흐린 칸 = 아직 못 만난 친구', font=ff, fill=(142, 163, 199))
    d.text((W - 56 - d.textlength(stamp, font=ff), H - 44), stamp, font=ff, fill=(142, 163, 199))
    return _jpg(img)


# ── 몽글이 농장 ─────────────────────────────────────────
FW, FH = 1600, 900
# 자리 10곳 (발 위치 x, y, 그림 크기) — 좋은 자리(앞줄 가운데)부터. 높은 등급이 앞자리
FARM_SLOTS = [(727, 762, 210), (373, 708, 195), (1100, 642, 188), (833, 552, 172), (545, 580, 172),
              (191, 554, 168), (1263, 466, 152), (986, 432, 146), (689, 432, 146), (416, 442, 146)]
_SLOTS_HIGH = [(x, y - 60, z) for x, y, z in FARM_SLOTS]     # 섬 모양 배경은 조금 위로
# 배경마다 자리를 따로 정하고 싶으면 여기에 (없으면 FARM_SLOTS). 예: 'sky': [(x, y, 크기), … 10개]
FARM_SLOTS_BY = {'sky': _SLOTS_HIGH, 'star': _SLOTS_HIGH,
                 'xmas': [(x, y - 50, z) for x, y, z in FARM_SLOTS]}


# 농장 제목 간판 — 배경별 (채움, 테두리, 제목, 부제, 뒤 빛)
FARM_TITLE = {
    '': ((255, 255, 255, 225), (150, 205, 120, 255), (40, 90, 50), (80, 120, 90), None),
    'autumn': ((255, 244, 226, 232), (232, 128, 58, 255), (140, 62, 24), (170, 100, 60), (255, 190, 110)),
    'winter': ((246, 250, 255, 228), (150, 190, 255, 255), (70, 90, 170), (110, 130, 190), (190, 220, 255)),
    'lavender': ((255, 244, 250, 228), (240, 150, 200, 255), (150, 60, 120), (175, 105, 150), (255, 200, 230)),
    'sky': ((255, 255, 255, 230), (140, 200, 240, 255), (60, 110, 170), (100, 140, 180), (200, 235, 255)),
    'star': ((52, 40, 120, 220), (190, 160, 255, 255), (255, 255, 255), (210, 200, 250), (170, 130, 255)),
    'sea': ((230, 252, 255, 225), (80, 210, 225, 255), (20, 100, 130), (60, 130, 150), (150, 240, 250)),
    'xmas': ((255, 250, 244, 236), (196, 36, 52, 255), (170, 28, 42), (46, 112, 72), (255, 214, 150)),
}


def farm_bg_path(key):
    p = os.path.join(os.path.dirname(__file__), 'farm_bgs', f'{key}.jpg')
    return p if key and os.path.exists(p) else None


@heavy
def render_farm(name, lineup, book_n=0, kinds=0, bg=''):
    '''몽글이 농장 — lineup: [(species, grade, pet_name)] 최대 10마리 (logic.farm_lineup) · bg: 농장 배경 키'''
    path = farm_bg_path(bg) or next((x for x in (os.path.join(_DIR, 'farm_bg.jpg'), os.path.join(_DIR, 'farm_bg.png'))
                                     if os.path.exists(x)), bg_path('meadow'))
    with Image.open(path) as im:
        im = im.convert('RGB')
        r = max(FW / im.width, FH / im.height)
        if r != 1:
            im = im.resize((round(im.width * r), round(im.height * r)), Image.LANCZOS)
        x, y = (im.width - FW) // 2, (im.height - FH) // 2
        img = im.crop((x, y, x + FW, y + FH)).convert('RGBA')
    rnd = random.Random(name)
    slots = FARM_SLOTS_BY.get(bg if farm_bg_path(bg) else '', FARM_SLOTS)
    placed = sorted(zip(slots, lineup[:len(slots)]), key=lambda t: t[0][1])   # 뒤 → 앞 순서로 그림
    lf = _font(_FONT_BOLD, 20)
    for (cx, cy, size), (sp, gr, nm) in placed:
        if L.is_top(gr):
            _glow(img, cx, cy - size * 0.45, size * 0.45, GRADE_COLOR[gr], 80, 18)
        pic = _img.__wrapped__(f'{sp}_{gr}', size)
        if rnd.random() < .5:
            pic = pic.transpose(Image.FLIP_LEFT_RIGHT)
        img.paste(pic, (int(cx - size / 2), int(cy - size * 0.97)), pic)
        # 이름표
        d = ImageDraw.Draw(img, 'RGBA')
        t = L.farm_label(sp, gr, nm)
        tw = d.textlength(t, font=lf)
        gc = GRADE_COLOR.get(gr, (150, 150, 150))
        w = tw + 44
        bx, by = cx - w / 2, cy - 10
        d.rounded_rectangle([bx, by, bx + w, by + 32], radius=16, fill=(255, 255, 255, 235), outline=gc + (255,), width=2)
        d.ellipse([bx + 12, by + 11, bx + 22, by + 21], fill=gc)
        d.text((bx + 30, by + 4), t, font=lf, fill=(60, 60, 80))
    # 제목 (가운데 위)
    d = ImageDraw.Draw(img, 'RGBA')
    tf, sf = _font(_FONT_BOLD, 46), _font(_FONT_MED, 21)
    title = f'{name}님의 몽글이 농장'
    total = sum(len(L.grades_of(s)) for s in L.SPECIES)
    sub = f'도감 {kinds} / {total}  ·  지금까지 {book_n}마리 키웠어요'
    w = max(d.textlength(title, font=tf), d.textlength(sub, font=sf)) + 80
    x0 = (FW - w) / 2
    fill, line, tc, sc, glow = FARM_TITLE.get(bg if farm_bg_path(bg) else '', FARM_TITLE[''])
    if glow:
        _glow(img, FW / 2, 88, w * 0.42, glow, 110, 30)
        d = ImageDraw.Draw(img, 'RGBA')
    d.rounded_rectangle([x0, 26, x0 + w, 150], radius=30, fill=fill, outline=line, width=4)
    d.rounded_rectangle([x0 + 8, 34, x0 + w - 8, 142], radius=24, outline=line[:3] + (90,), width=2)
    d.text(((FW - d.textlength(title, font=tf)) / 2, 40), title, font=tf, fill=tc)
    d.text(((FW - d.textlength(sub, font=sf)) / 2, 106), sub, font=sf, fill=sc)
    if not lineup:
        ef = _font(_FONT_BOLD, 34)
        t3 = '아직 다 키운 몽글이가 없어요 · 첫 친구를 기다리는 중!'
        w3 = d.textlength(t3, font=ef) + 60
        d.rounded_rectangle([(FW - w3) / 2, 560, (FW + w3) / 2, 632], radius=36, fill=(255, 255, 255, 215))
        d.text(((FW - w3) / 2 + 30, 575), t3, font=ef, fill=(60, 110, 70))
    out = img.convert('RGB')
    img.close()
    buf = io.BytesIO()
    out.save(buf, 'JPEG', quality=88)     # 그림 배경이라 PNG 는 2MB 가까이 → JPEG
    out.close()
    return buf.getvalue()
