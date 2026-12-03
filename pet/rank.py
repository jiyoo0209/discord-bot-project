'''
* 마커 몽글이 — 🏆 도감 랭킹 (이미지 대시보드 1장)
*   몽글이랭킹 채널(RANK_CHANNEL_ID)에 이미지 1장을 걸어두고 이후엔 '수정'만 함
*   점수: 다 키운 몽글이마다 등급 점수 (logic.RANK_PTS) — 같은 펫을 여러 번 키우면 모두 더함
*   갱신: 몽글이가 다 자랄 때·이름을 바꿀 때 (마지막 요청 후 DEBOUNCE 초 뒤 한 번) · [🔄] 길마/서마 즉시 갱신
*   /몽글랭킹설치 : (길마/서마) 랭킹 채널에 새로 올림 (이전 메시지는 삭제)
*   재시작 때: 설정의 메시지 ID → 없으면 채널에서 봇이 올린 monggle_rank.png 를 찾아 수정 (중복은 지움)
'''
import io
import os
import asyncio
from datetime import datetime

import discord
from discord import app_commands
from discord.ext import commands
from PIL import Image, ImageDraw

from roleSetting.roleSetting import has_role
from config.guild_config import get_setting, set_setting
from util.dates import KST
from util.memory import heavy, run_heavy
from board.render import _background, _glass, _glow, _font, _FONT_BOLD, _FONT_MED, WHITE, SKY
from halloffame.render import _fit
from pet import logic as L
from pet import pet as P
from pet.render import _img, GRADE_COLOR, _png

RANK_CHANNEL_ID = 1577518758866587648
TOP = 10
DEBOUNCE = 10
FILE = 'monggle_rank.png'
W = 1200
_cog = None
MEDAL = [(255, 210, 120), (223, 230, 243), (233, 168, 122)]


def request():
    '''다른 곳에서 호출 — 랭킹 다시 그리기 예약'''
    if _cog is not None:
        _cog.schedule()


def _pill(d, x, y, text, font, fill, color, dot=None, h=36, pad=14):
    w = d.textlength(text, font=font) + pad * 2 + (20 if dot else 0)
    d.rounded_rectangle([x, y, x + w, y + h], radius=h // 2, fill=fill, outline=(200, 225, 255, 60), width=2)
    tx = x + pad
    if dot:
        d.ellipse([tx, y + h / 2 - 6, tx + 12, y + h / 2 + 6], fill=dot)
        tx += 20
    d.text((tx, y + (h - font.size) / 2 - 2), text, font=font, fill=color)
    return w


def _medal(img, cx, cy, r, n):
    c = MEDAL[n - 1]
    _glow(img, cx, cy, r + 6, c, 120, 10)
    d = ImageDraw.Draw(img, 'RGBA')
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=c, outline=(255, 255, 255, 200), width=3)
    f = _font(_FONT_BOLD, int(r * 1.15))
    t = str(n)
    d.text((cx - d.textlength(t, font=f) / 2, cy - f.size * 0.62), t, font=f, fill=(60, 45, 20) if n == 1 else (50, 60, 80))


@heavy
def render_rank(rows, stamp):
    top = rows[:TOP]
    pod, rest = top[:3], top[3:]
    H = 300 + (400 if pod else 120) + (24 + len(rest) * 72 + 16 if rest else 0) + 80
    img = _background(H, 77)
    d = ImageDraw.Draw(img, 'RGBA')
    # 머리
    try:
        em = Image.open(os.path.join(os.path.dirname(__file__), '..', 'board', 'emblem.png')).convert('RGBA')
        em = em.resize((int(em.width * 110 / em.height), 110), Image.LANCZOS)
        _glow(img, 56 + em.width / 2, 46 + 55, 55, (90, 170, 255), 100, 20)
        img.paste(em, (56, 46), em)
        hx = 56 + em.width + 26
    except Exception:
        hx = 60
    d = ImageDraw.Draw(img, 'RGBA')
    d.text((hx, 58), '몽글이 도감 랭킹', font=_font(_FONT_BOLD, 52), fill=WHITE)
    d.text((hx, 126), '다 키운 몽글이 등급 점수 합계 · 같은 펫을 여러 번 키워도 모두 점수!', font=_font(_FONT_MED, 20), fill=(159, 180, 216))
    # 점수표
    pf = _font(_FONT_MED, 17)
    x, y = 56, 190
    for g in L.GRADES:
        w = _pill(d, x, y, f'{L.GRADE_KO[g]} {L.RANK_PTS[g]}점', pf, (255, 255, 255, 22), (230, 238, 252), GRADE_COLOR[g])
        x += w + 8
    _pill(d, 56, y + 46, f"★ 히든 {L.RANK_PTS['h1']} · {L.RANK_PTS['h2']} · {L.RANK_PTS['h3']}점  (모습마다 달라요)",
          pf, (120, 90, 220, 70), (236, 228, 255), GRADE_COLOR['h2'])
    y = 300
    if not pod:
        f = _font(_FONT_BOLD, 30)
        t = '아직 다 키운 몽글이가 없어요 · 첫 1위를 노려보세요!'
        _glass(img, [56, y, W - 56, y + 100], r=24, a=190, line=60)
        d = ImageDraw.Draw(img, 'RGBA')
        d.text(((W - d.textlength(t, font=f)) / 2, y + 32), t, font=f, fill=WHITE)
    else:
        # 시상대: 2위 · 1위 · 3위
        cw, cc, gap = 330, 380, 18
        x0 = (W - (cw * 2 + cc + gap * 2)) / 2
        places = [(1, x0, cw, 340), (0, x0 + cw + gap, cc, 380), (2, x0 + cw + gap + cc + gap, cw, 340)]
        base = y + 390
        for i, cx0, w, h in places:
            if i >= len(pod):
                continue
            name, score, n, cnt, (sp, gr) = pod[i]
            top_y = base - h
            if i == 0:
                _glow(img, cx0 + w / 2, top_y + h / 2, w * 0.55, (255, 210, 120), 70, 40)
            _glass(img, [cx0, top_y, cx0 + w, base], r=26, a=205, line=70)
            d = ImageDraw.Draw(img, 'RGBA')
            if i == 0:
                d.rounded_rectangle([cx0, top_y, cx0 + w, base], radius=26, outline=(255, 210, 120, 255), width=3)
            cx = cx0 + w / 2
            _medal(img, cx, top_y + 8, 24 if i else 28, i + 1)
            size = 170 if i == 0 else 140
            _glow(img, cx, top_y + 50 + size / 2, size * 0.45, GRADE_COLOR.get(gr, SKY), 90, 24)
            pic = _img.__wrapped__(f'{sp}_{gr}', size)
            img.paste(pic, (int(cx - size / 2), int(top_y + 42)), pic)
            d = ImageDraw.Draw(img, 'RGBA')
            nf = _font(_FONT_BOLD, 28)
            nm = _fit(d, name, nf, w - 40)
            yy = top_y + 48 + size
            d.text((cx - d.textlength(nm, font=nf) / 2, yy), nm, font=nf, fill=WHITE)
            sf, uf = _font(_FONT_BOLD, 46 if i == 0 else 40), _font(_FONT_MED, 20)
            t = str(score)
            tw = d.textlength(t, font=sf) + d.textlength(' 점', font=uf)
            d.text((cx - tw / 2, yy + 36), t, font=sf, fill=MEDAL[i])
            d.text((cx - tw / 2 + d.textlength(t, font=sf), yy + 36 + sf.size - 26), ' 점', font=uf, fill=(159, 180, 216))
            best = ('★ 히든 ' if gr in L.HIDDEN_GRADES else '') + L.GRADE_KO.get(gr, gr)
            sub = f'{n}마리 · 최고 {best}'
            bf = _font(_FONT_MED, 16)
            d.text((cx - d.textlength(sub, font=bf) / 2, yy + 40 + sf.size + 6), sub, font=bf, fill=(159, 180, 216))
        y = base + 24
        # 4위부터
        if rest:
            mx = max(r[1] for r in top)
            _glass(img, [56, y, W - 56, y + len(rest) * 72 + 16], r=24, a=190, line=55)
            d = ImageDraw.Draw(img, 'RGBA')
            rf, nf, cf, sf, uf = (_font(_FONT_BOLD, 26), _font(_FONT_BOLD, 22), _font(_FONT_MED, 17),
                                  _font(_FONT_BOLD, 28), _font(_FONT_MED, 16))
            prev, rank = None, 3
            for k, (name, score, n, cnt, (sp, gr)) in enumerate(rest):
                ry = y + 8 + k * 72
                if k:
                    d.line([(80, ry), (W - 80, ry)], fill=(200, 225, 255, 28), width=1)
                rank = 4 + k
                t = str(rank)
                d.text((104 - d.textlength(t, font=rf) / 2, ry + 20), t, font=rf, fill=SKY)
                pic = _img(f'{sp}_{gr}', 56)
                img.paste(pic, (136, int(ry + 8)), pic)
                d = ImageDraw.Draw(img, 'RGBA')
                d.text((208, ry + 22), _fit(d, name, nf, 170), font=nf, fill=WHITE)
                bx, bw = 400, 520
                d.rounded_rectangle([bx, ry + 28, bx + bw, ry + 44], radius=8, fill=(255, 255, 255, 22))
                cur = bx
                for g in L.GRADES + L.HIDDEN_GRADES + [L.XMAS_GRADE]:
                    c = cnt.get(g, 0)
                    if not c:
                        continue
                    seg = bw * L.RANK_PTS[g] * c / mx
                    d.rectangle([cur, ry + 28, cur + seg, ry + 44], fill=GRADE_COLOR[g])
                    cur += seg
                t = f'{n}마리'
                d.text((1000 - d.textlength(t, font=cf), ry + 26), t, font=cf, fill=(159, 180, 216))
                t = str(score)
                tw = d.textlength(t, font=sf)
                d.text((W - 96 - tw - d.textlength(' 점', font=uf), ry + 19), t, font=sf, fill=WHITE)
                d.text((W - 96 - d.textlength(' 점', font=uf), ry + 30), ' 점', font=uf, fill=(159, 180, 216))
    ff = _font(_FONT_MED, 16)
    d = ImageDraw.Draw(img, 'RGBA')
    d.text((56, H - 46), '막대 = 등급별 점수 비율 · 그림 = 가장 높은 등급 몽글이', font=ff, fill=(142, 163, 199))
    d.text((W - 56 - d.textlength(f'{stamp} 기준', font=ff), H - 46), f'{stamp} 기준', font=ff, fill=(142, 163, 199))
    return _png(img)


class RankView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(emoji='🔄', style=discord.ButtonStyle.secondary, custom_id='mrank_refresh')
    async def refresh(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not (has_role(interaction, '길마') or has_role(interaction, '서마')):
            await interaction.response.send_message('길마/서마만 갱신할 수 있어요.', ephemeral=True)
            return
        await interaction.response.send_message('랭킹을 새로 그리고 있어요…', ephemeral=True)
        if _cog:
            await _cog.update()


class MonggleRank(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.timer = None
        self.lock = asyncio.Lock()

    async def cog_load(self):
        global _cog
        _cog = self
        self.bot.add_view(RankView())

    async def cog_unload(self):
        global _cog
        _cog = None

    def schedule(self):
        if self.timer and not self.timer.done():
            self.timer.cancel()

        async def later():
            await asyncio.sleep(DEBOUNCE)
            await self.update()
        self.timer = asyncio.create_task(later())

    async def _png(self):
        pc = P._cog
        book = pc.book if pc else {}
        rows = L.rank_rows(book)
        stamp = datetime.now(KST).strftime('%Y/%m/%d %H:%M')
        return await run_heavy(render_rank, rows, stamp)

    async def update(self):
        '''걸어둔 랭킹 메시지 수정 — 없으면 새로 올림'''
        async with self.lock:
            ch = self.bot.get_channel(RANK_CHANNEL_ID)
            if ch is None:
                return
            try:
                png = await self._png()
                msg = await self._find(ch)
                if msg:
                    await msg.edit(attachments=[discord.File(io.BytesIO(png), filename=FILE)], view=RankView())
                    return
                msg = await ch.send(file=discord.File(io.BytesIO(png), filename=FILE), view=RankView())
                set_setting(ch.guild.id, '_mrank_msg', msg.id)
            except Exception as e:
                print(f'[rank] 몽글이 랭킹 갱신 실패: {type(e).__name__} {e}')

    async def _find(self, ch):
        '''걸어둔 랭킹 메시지 — 설정의 ID → 없거나 못 찾으면 채널에서 봇이 올린 monggle_rank.png 를 찾음
        (배포 때 설정 파일이 덮어써져도 새로 올리지 않게). 여러 개면 가장 최근 것만 남기고 지움'''
        mid = get_setting(ch.guild.id, '_mrank_msg')
        if mid:
            try:
                return await ch.fetch_message(int(mid))
            except (discord.NotFound, ValueError):
                pass
        found = []
        try:
            async for m in ch.history(limit=50):
                if m.author.id == ch.guild.me.id and any(a.filename == FILE for a in m.attachments):
                    found.append(m)
        except Exception as e:
            print(f'[rank] 랭킹 메시지 찾기 실패: {type(e).__name__} {e}')
            return None
        if not found:
            return None
        for old in found[1:]:                  # 재시작 때 중복으로 올라간 것 정리
            try:
                await old.delete()
            except Exception:
                pass
        set_setting(ch.guild.id, '_mrank_msg', found[0].id)
        return found[0]

    @commands.Cog.listener()
    async def on_ready(self):
        # 재시작 후 한 번 — 펫 정보가 다 읽힐 때까지 잠깐 기다렸다가 최신으로
        for _ in range(30):
            if P._cog and P._cog.ready:
                break
            await asyncio.sleep(2)
        self.schedule()

    @app_commands.command(name='몽글랭킹설치', description='(길마/서마) 몽글이랭킹 채널에 도감 랭킹을 새로 올림')
    @app_commands.guild_only()
    async def install(self, interaction: discord.Interaction):
        if not (has_role(interaction, '길마') or has_role(interaction, '서마')):
            await interaction.response.send_message('길마/서마만 사용 가능합니다!', ephemeral=True)
            return
        ch = self.bot.get_channel(RANK_CHANNEL_ID)
        if ch is None:
            await interaction.response.send_message('몽글이랭킹 채널을 찾을 수 없어요.', ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        old = await self._find(ch)
        if old:
            try:
                await old.delete()
            except Exception:
                pass
        set_setting(interaction.guild.id, '_mrank_msg', '')
        await self.update()
        await interaction.followup.send(f'🏆 {ch.mention} 에 몽글이 도감 랭킹을 올렸어요!', ephemeral=True)


async def setup(bot):
    await bot.add_cog(MonggleRank(bot))
