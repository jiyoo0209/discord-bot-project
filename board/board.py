'''
* 이미지 대시보드 — 한 채널에 이미지 메시지 3개를 순서대로 걸어두고, 이후엔 '수정'만 함 (순서 유지)
*   1. 이번 주 길퀘 남은 횟수   : /체크 · 패널 체크 · 길퀘 불가 사유 등록 시, 새 주가 되면 갱신
*   2. 누적 길퀘 레이스         : /체크 · 패널 체크/점령 · 점령 투표 마감 · 명예우수 확정 시 갱신
*   3. 누적 경고               : 매주 월요일 0시 경고 정산 후 (패널 경고처리 포함) 갱신
*   점수가 연달아 바뀌면 마지막 변경 후 DEBOUNCE 초 뒤에 한 번만 그림 (램·속도 절약)
*   재시작해도 채널에서 봇이 올린 board_1~3.png 메시지를 찾아 이어서 수정 → 설정 파일을 덮어써도 중복 X
* + /대시보드설치 : (길마/서마) 지금 채널에 3개 설치 (이전 대시보드·이미지는 삭제)
* + [🔄] (3번 메시지 아래) : 길마/서마가 3개 모두 즉시 갱신
* date   2026.11.29
'''
import gc
import io
import asyncio
from datetime import datetime

import discord
from discord.ext import commands, tasks

from sheet.sheet import get_dashboard_records
from roleSetting.roleSetting import has_role
from config.guild_config import get_setting, set_setting
from util.dates import KST
from dashboard.dashboard import (get_week_range, load_roster, collect_points, this_week_denied,
                                 WEEKLY_QUEST_LIMIT, RANK_EXCLUDE, _int)
from board.render import render_remaining, render_race, render_warnings
from util.memory import run_heavy

DEBOUNCE = 10          # 마지막 변경 후 이 초만큼 기다렸다가 한 번에 갱신
FILES = {1: 'board_1.png', 2: 'board_2.png', 3: 'board_3.png'}
_cog = None            # 실행 중인 Board 인스턴스 (다른 모듈에서 request_update 로 호출)


def request_update(*pages):
    '''점수·경고가 바뀐 곳에서 호출: request_update(1, 2). 봇 밖(테스트 등)에선 조용히 무시'''
    if _cog is not None:
        _cog.schedule(set(pages) or {1, 2, 3})


def _week_label(st, en):
    wd = '월화수목금토일'
    a, b = (datetime.strptime(str(x), '%Y%m%d') for x in (st, en))
    return f'{a.month}월 {a.day}일({wd[a.weekday()]}) ~ {b.month}월 {b.day}일({wd[b.weekday()]})'


def build_data(records):
    '''시트 기록 → 이미지 3장에 들어갈 데이터 (대시보드 기존 규칙 그대로)'''
    users, points, denies, _ranks = records
    rank_of, warning_of = load_roster(users)
    ids = {}
    for r in users:
        r = r + ['', '', '', '']
        if r[0].strip() and str(r[3]).strip().isdigit():
            ids[r[0].strip()] = int(str(r[3]).strip())
    st, en = get_week_range()
    quest_cnt, _wp, refl_points, _rt = collect_points(points, st, en)
    denied = this_week_denied(denies, st, en)
    two, one, resting, done = [], [], [], 0
    for name in sorted(rank_of):
        if name in denied:
            resting.append(name)
            continue
        left = WEEKLY_QUEST_LIMIT - quest_cnt.get(name, 0)
        if left >= 2:
            two.append(name)
        elif left == 1:
            one.append(name)
        else:
            done += 1
    race = sorted(((n, p) for n, p in refl_points.items() if p > 0 and rank_of.get(n) not in RANK_EXCLUDE),
                  key=lambda x: (-x[1], x[0]))
    race = [(n, int(p) if float(p).is_integer() else round(p, 1)) for n, p in race]
    warns = sorted(((n, w) for n, w in warning_of.items() if w > 0), key=lambda x: (-x[1], x[0]))
    return {'ids': ids, 'week': (st, en), 'two': two, 'one': one, 'resting': resting, 'done': done,
            'race': race, 'warns': warns}


class RefreshView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(emoji='🔄', style=discord.ButtonStyle.secondary, custom_id='board_refresh')
    async def refresh(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not (has_role(interaction, '길마') or has_role(interaction, '서마')):
            await interaction.response.send_message('길마/서마만 갱신할 수 있어요.', ephemeral=True)
            return
        await interaction.response.send_message('대시보드 3개를 새로 그리고 있어요…', ephemeral=True)
        if _cog:
            await _cog.update({1, 2, 3}, interaction.guild)


class Board(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.pending = set()
        self.timer = None
        self.lock = asyncio.Lock()
        self.avatar_cache = {}      # 닉네임 -> (프로필 주소, bytes) — 작은 크기(64px)만 보관
        self.week_drawn = None      # 1번 이미지를 그린 주 (월요일) — 주가 바뀌면 다시 그림

    async def cog_load(self):
        global _cog
        _cog = self
        self.bot.add_view(RefreshView())
        self.week_check.start()

    async def cog_unload(self):
        global _cog
        _cog = None
        self.week_check.cancel()

    # ── 갱신 예약 (연달아 들어와도 마지막 요청 후 DEBOUNCE 초 뒤 한 번) ──
    def schedule(self, pages):
        self.pending |= pages
        if self.timer and not self.timer.done():
            self.timer.cancel()
        self.timer = asyncio.get_event_loop().create_task(self._later())

    async def _later(self):
        try:
            await asyncio.sleep(DEBOUNCE)
        except asyncio.CancelledError:
            return
        pages, self.pending = self.pending, set()
        await self.update(pages)

    @tasks.loop(minutes=10)
    async def week_check(self):
        '''새 주(월요일)가 되면 1번 이미지를 새 주로 다시 그림'''
        week = get_week_range()[0]
        if self.week_drawn is not None and self.week_drawn != week:
            self.schedule({1})

    @week_check.before_loop
    async def _ready(self):
        await self.bot.wait_until_ready()

    # ── 설치된 메시지 찾기 ──
    def _guild(self):
        return self.bot.guilds[0] if self.bot.guilds else None

    async def _find(self, guild):
        '''{1: message, 2: message, 3: message} — 설정의 채널 → 없으면 채널들을 훑어서 찾음'''
        chans = []
        ch_id = get_setting(guild.id, '_board_ch')
        if ch_id and guild.get_channel(int(ch_id)):
            chans.append(guild.get_channel(int(ch_id)))
        chans += [c for c in guild.text_channels if c not in chans]
        for ch in chans:
            if not ch.permissions_for(guild.me).read_message_history:
                continue
            found = {}
            try:
                async for m in ch.history(limit=30 if ch_id and ch.id == int(ch_id) else 10):
                    if m.author.id != guild.me.id:
                        continue
                    for a in m.attachments:
                        for k, fn in FILES.items():
                            if a.filename == fn and k not in found:
                                found[k] = m
            except Exception:
                continue
            if found:
                if str(ch.id) != str(ch_id):
                    set_setting(guild.id, '_board_ch', ch.id)
                return found
        return {}

    # ── 프로필 사진 (작게, 바뀐 사람만 새로 받음) ──
    async def _avatars(self, guild, names, ids):
        out = {}
        for n in names:
            mid = ids.get(n)
            m = guild.get_member(mid) if mid else None
            if m is None:
                continue
            asset = m.display_avatar.with_size(64).with_static_format('png')
            hit = self.avatar_cache.get(n)
            if hit and hit[0] == asset.url:
                out[n] = hit[1]
                continue
            try:
                data = await asset.read()
                self.avatar_cache[n] = (asset.url, data)
                out[n] = data
            except Exception:
                pass
        return out

    async def _render(self, pages, guild):
        records = await asyncio.to_thread(get_dashboard_records)
        data = build_data(records)
        need = set()
        if 1 in pages:
            need |= set(data['two'] + data['one'] + data['resting'])
        if 2 in pages:
            need |= {n for n, _ in data['race']}
        if 3 in pages:
            need |= {n for n, _ in data['warns']}
        avatars = await self._avatars(guild, need, data['ids'])
        stamp = datetime.now(KST).strftime('%Y/%m/%d %H:%M')

        def draw():
            out = {}
            if 1 in pages:
                out[1] = render_remaining(data['two'], data['one'], data['resting'], data['done'],
                                          _week_label(*data['week']), stamp, avatars, WEEKLY_QUEST_LIMIT)
            if 2 in pages:
                out[2] = render_race(data['race'], stamp, avatars)
            if 3 in pages:
                out[3] = render_warnings(data['warns'], stamp, avatars)
            gc.collect()
            return out
        imgs = await run_heavy(draw)   # 그리는 동안 봇이 멈추지 않게
        return imgs, data['week'][0]

    async def update(self, pages, guild=None):
        '''설치된 메시지들의 이미지만 교체 (없으면 조용히 넘어감)'''
        guild = guild or self._guild()
        if guild is None:
            return
        async with self.lock:
            try:
                msgs = await self._find(guild)
                pages = {p for p in pages if p in msgs}
                if not pages:
                    return
                imgs, week = await self._render(pages, guild)
                for p, png in sorted(imgs.items()):
                    f = discord.File(io.BytesIO(png), filename=FILES[p])
                    kw = {'view': RefreshView()} if p == 3 else {}
                    await msgs[p].edit(content=None, attachments=[f], **kw)
                if 1 in imgs:
                    self.week_drawn = week
                print(f'[board] 갱신: {sorted(imgs)}')
            except Exception as e:
                print(f'[board] 갱신 실패: {type(e).__name__} {e}')
            finally:
                gc.collect()

    async def install(self, interaction: discord.Interaction):
        '''지금 채널에 3개 설치. 이전 이미지 대시보드·예전 페이지 카드는 삭제'''
        guild, ch = interaction.guild, interaction.channel
        async with self.lock:
            for m in (await self._find(guild)).values():
                try:
                    await m.delete()
                except Exception:
                    pass
            old_ch, old_msg = get_setting(guild.id, '_dash_ch'), get_setting(guild.id, '_dash_msg')
            if old_ch and old_msg:   # 예전 ◀▶ 페이지 카드
                try:
                    c = guild.get_channel(int(old_ch)) or await self.bot.fetch_channel(int(old_ch))
                    await (await c.fetch_message(int(old_msg))).delete()
                except Exception:
                    pass
            imgs, week = await self._render({1, 2, 3}, guild)
            for p in (1, 2, 3):   # 순서대로 올림 → 이후엔 수정만
                f = discord.File(io.BytesIO(imgs[p]), filename=FILES[p])
                await ch.send(file=f, **({'view': RefreshView()} if p == 3 else {}))
            self.week_drawn = week
            set_setting(guild.id, '_board_ch', ch.id)
            gc.collect()


async def setup(bot):
    await bot.add_cog(Board(bot))
