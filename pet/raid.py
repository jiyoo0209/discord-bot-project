'''
* 🎄 크리스마스 시즌 (12/9 ~ 1/6) — 🎄 시즌 상점 + ❄️ 꽁꽁이 토벌
*   자정 배치 (이 파일의 자정 작업 · 2분마다 확인도 함께 — 봇이 꺼져 있었으면 켜지자마자 처리)
*     12/9 00:00  몽글이상점 채널에 🎄 크리스마스 시즌 상점 · 토벌 채널에 꽁꽁이 그림 + 현황판 게시
*     매일 00:00  안 던진 눈덩이 자동으로 던지기
*     1/7 00:00   두 채널의 시즌 메시지 삭제 · 못 쓰러뜨렸으면 참여자 모두 50P
*   ❄️ 눈덩이: 길퀘 체크 점수×100 (같은 날 다시 체크하면 차이만) · 점령 2,500 (토요일마다 1번)
*             · 통화 30분 40 (통화 포인트와 같이 · 하루 12번) · 🔥 핫타임 22:00~22:30 / 00:00~00:30 에
*               ❤️│단체 채널 10분 → 200 (시간대마다 1번)
*   [❄️ 눈덩이 던지기] 모은 눈덩이를 한 번에 → 데미지 · [🎒 내 눈덩이] 나만 보기
*   체력 250,000 을 다 깎으면: 참여자(데미지 1 이상) 모두 카드 배경 성탄 밤하늘 + 농장 배경 구름 위 크리스마스 마을 + 100P
*                              기여도 1위 ★ 히든 확정 알(언제 깨든 별빛여우) · 2위 프레스티지 이상 확정 알 · 3위 레전더리 이상 확정 알
*                              막타가 들어가면 모두의 남은 눈덩이를 자동으로 던진 뒤 순위·보상 계산
*                              동점은 같은 등수 (공동 1위 모두 히든) · 다음 등수는 인원만큼 건너뜀 — 1위 2명이면 다음은 3위, 3명 이상이면 2·3위 없음
*   기록: 시트 raid 탭 (길드원 1줄 + _state 1줄) — 2분마다 한 번에 저장 · 그림은 눈덩이를 던지면 15초 뒤 (모아서 1번) · 그 밖엔 2분마다
'''
import io
import json
import asyncio
from datetime import datetime, time as dtime

import discord
from discord.ext import commands, tasks

from util.dates import KST
from util.memory import run_heavy
from sheet.sheet import _locked
from pet import logic as L
from pet import pet as P
from pet.store import _sheet, _col
from pet.raid_render import render_boss, render_status

SHOP_CHANNEL_ID = 1577537497989390456      # 몽글이상점 채널
RAID_CHANNEL_ID = 1578016609161977988      # 꽁꽁이 토벌 채널
HOT_VOICE_ID = 1414412254710861978         # ❤️│단체 음성 채널 (핫타임)

HP = 250_000
SNOW_PER_PT = 100          # 길퀘 점수 1점
SNOW_CAPTURE = 2500        # 점령 참여 (토요일마다 1번)
SNOW_VOICE = 40            # 통화 30분 (통화 포인트가 나올 때마다)
SNOW_HOT = 200             # 핫타임
HOT_NEED = 10              # 핫타임 시간대 안에 단체 채널에 있어야 하는 시간 (분)
HOT_HOURS = (22, 0)        # 22:00~22:30 · 00:00~00:30
REWARD_POINT, FAIL_POINT = 100, 50
TOP_GIFT = ['hidden', 'prestige', 'legendary']
SAVE_MIN = 2
DRAW_SEC = 15         # 눈덩이를 던지면 15초 뒤 그림 갱신 (그 사이 던진 것은 한 번에 모아서) · 시트 저장은 그대로 2분
LOG_MAX = 7
FIELDS = ['user_name', 'snow', 'dmg', 'data']
_cog = None


# ── 다른 기능에서 부르는 곳 (토벌 중이 아니면 아무 일도 안 함) ──
def on_check(names, score, pdate):
    '''길퀘 체크 (/체크 · 관리 패널) — 사람·날짜마다 마지막 점수 기준'''
    if _cog is not None:
        _cog.on_check(names, score, pdate)


def on_capture(names, sat):
    '''점령 참여 기록 (투표 마감 · 관리 패널) — 토요일마다 1번'''
    if _cog is not None:
        _cog.on_capture(names, sat)


def on_voice(name, n):
    '''통화 포인트가 n번 나왔을 때 (pet.py 통화 확인)'''
    if _cog is not None:
        _cog.add(name, 'voice', n * SNOW_VOICE, n)


def on_hot(names, minutes):
    '''❤️│단체 채널에 있는 사람들 (pet.py 통화 확인 — minutes 분마다)'''
    if _cog is not None:
        _cog.on_hot(names, minutes)


def _now():
    return datetime.now(KST)


def _today():
    return _now().strftime('%Y%m%d')


def _new_user(name):
    return dict(name=name, snow=0, dmg=0, checks={}, caps=[], hot={}, day='', td={})


def _new_state():
    return dict(posted=0, ended=0, win='', paid=0, fail_paid=0, top=[], shop_msg='', boss_msg='', status_msg='',
                day='', day_dmg=0, hot={}, log=[])


# ── 시트 raid 탭 ──
def _load():
    ws = _sheet('raid', FIELDS)
    users, state = {}, _new_state()
    for r in ws.get_all_values()[1:]:
        r = (r + ['', '', '', ''])[:4]
        name = r[0].strip()
        if not name:
            continue
        try:
            data = json.loads(r[3] or '{}')
        except ValueError:
            data = {}
        if name == '_state':
            state.update(data)
            continue
        u = _new_user(name)
        u.update({k: v for k, v in data.items() if k in u})
        u['snow'], u['dmg'] = int(float(r[1] or 0)), int(float(r[2] or 0))
        users[name] = u
    return users, state


@_locked
def _save(rows):
    ws = _sheet('raid', FIELDS)
    if ws.row_count < len(rows) + 1:
        ws.add_rows(len(rows) + 1 - ws.row_count)
    ws.update(range_name=f'A2:{_col(len(FIELDS))}{len(rows) + 1}', values=rows, value_input_option='RAW')


class Btn(discord.ui.Button):
    def __init__(self, custom_id, label, emoji, style=discord.ButtonStyle.secondary):
        super().__init__(label=label, emoji=emoji, style=style, custom_id=custom_id)

    async def callback(self, interaction):
        if _cog is None or not _cog.ready:
            await interaction.response.send_message('잠시 후 다시 눌러주세요.', ephemeral=True)
            return
        await _cog.on_button(interaction, self.custom_id)


class RaidView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(Btn('raid:throw', '눈덩이 던지기', '❄️', discord.ButtonStyle.success))
        self.add_item(Btn('raid:me', '내 눈덩이', '🎒'))


XMAS_COLOR = 0xe83e4e


class XmasShopView(discord.ui.LayoutView):
    '''🎄 크리스마스 시즌 상점 (몽글이상점 채널 · 12/9 ~ 1/6)'''
    def __init__(self):
        super().__init__(timeout=None)
        TD = discord.ui.TextDisplay
        n = len(L.XMAS)
        self.add_item(discord.ui.Container(
            TD('### 🎄 크리스마스 시즌 상점\n-# 12월 9일(수) ~ 1월 6일(수) · 시즌 동안만 열려요'),
            discord.ui.Separator(),
            discord.ui.MediaGallery(discord.MediaGalleryItem('attachment://xmas_banner.jpg')),
            discord.ui.Separator(),
            discord.ui.Section(TD(f"{L.XMAS_EGG_EMOJI} **크리스마스 알** · **{L.PRICE['xmas_egg']}P**\n"
                                  f"-# 크리스마스 옷을 입은 시즌 한정 몽글이 · 등급은 **시즌 레어** 고정\n"
                                  f"-# 중복 없이 {n}마리 · 1개만 보관 · 다음 알 크리스마스 알 확정"),
                               accessory=Btn('xshop:buy', '구매', L.XMAS_EGG_EMOJI, discord.ButtonStyle.success)),
            accent_colour=XMAS_COLOR))


def banner_file():
    import os
    return discord.File(os.path.join(os.path.dirname(__file__), 'season', 'xmas_banner.jpg'), filename='xmas_banner.jpg')


class XmasSeason(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.users, self.state = {}, _new_state()
        self.dirty = False
        self.img_dirty = True
        self.ready = False
        self.busy = asyncio.Lock()
        self._draw_task = None

    async def cog_load(self):
        global _cog
        _cog = self
        self.bot.add_view(RaidView())
        self.bot.add_view(XmasShopView())
        asyncio.create_task(self._start())

    async def cog_unload(self):
        global _cog
        _cog = None
        self.tick.cancel()
        self.at_midnight.cancel()

    async def _start(self):
        for n in range(1, 7):                                  # 켜질 때 시트 연결이 끊기면 다시 시도 (자정 배치가 빠지지 않게)
            try:
                self.users, self.state = await asyncio.to_thread(_load)
                break
            except Exception as e:
                print(f'[raid] 불러오기 실패: {type(e).__name__} {e}')
                if n == 6:
                    return
                print(f'[raid] {n * 15}초 뒤 다시 불러와요 ({n}/5)')
                await asyncio.sleep(n * 15)
        self.ready = True
        print(f"[raid] 토벌 기록 {len(self.users)}명 · 남은 체력 {self.left():,}")
        self.tick.start()
        self.at_midnight.start()

    # ── 상태 ──
    def total(self):
        return sum(u['dmg'] for u in self.users.values())

    def left(self):
        return max(0, HP - self.total())

    def earning(self):
        '''눈덩이를 모을 수 있는 때 — 시즌 중 · 아직 못 쓰러뜨림'''
        return self.ready and L.season_open(_today()) and not self.state['win'] and not self.state['ended']

    def ranking(self):
        rows = [(n, u['dmg']) for n, u in self.users.items() if u['dmg'] > 0]
        rows.sort(key=lambda r: (-r[1], r[0]))
        return rows

    def places(self):
        '''[(등수, 이름, 데미지)] — 동점은 같은 등수, 다음 등수는 그 인원만큼 건너뜀 (1·1·3위)'''
        rows = self.ranking()
        out = []
        for i, (n, dmg) in enumerate(rows):
            rk = out[-1][0] if out and out[-1][2] == dmg else i + 1
            out.append((rk, n, dmg))
        return out

    def rank_of(self, name):
        for rk, n, _ in self.places():
            if n == name:
                return rk
        return 0

    def user(self, name):
        name = str(name).strip()
        u = self.users.get(name)
        if u is None:
            u = self.users[name] = _new_user(name)
        if u['day'] != _today():
            u['day'], u['td'] = _today(), {}
        return u

    def _log(self, icon, name, act, dmg):
        self.state['log'] = ([[_now().strftime('%H:%M'), icon, name, act, dmg]] + self.state['log'])[:LOG_MAX]

    # ── 눈덩이 모으기 ──
    def add(self, name, kind, amount, n=0):
        if not self.earning() or not amount:
            return
        u = self.user(name)
        if amount < 0:       # 길퀘 점수를 낮춰서 다시 체크 — 남은 눈덩이에서 먼저, 모자라면 이미 넣은 데미지에서 뺌
            take = min(u['snow'], -amount)
            u['snow'] -= take
            rest = -amount - take
            if rest:
                u['dmg'] = max(0, u['dmg'] - rest)
                self.img_dirty = True
        else:
            u['snow'] += amount
        td = u['td']
        td[kind] = td.get(kind, 0) + amount
        if n:
            td[kind + '_n'] = td.get(kind + '_n', 0) + n
        self.dirty = True
        if P._cog:
            P._cog.diary_mark(name)              # 📔 일지의 눈덩이 줄

    def on_check(self, names, score, pdate):
        d = str(pdate)
        if not self.earning() or not L.season_open(d):
            return
        try:
            score = max(0, min(5, int(score)))
        except (TypeError, ValueError):
            return
        for n in names:
            u = self.user(n)
            old = int(u['checks'].get(d, 0))
            u['checks'][d] = score
            if d == _today():
                u['td']['check_pt'] = score
            self.add(n, 'check', (score - old) * SNOW_PER_PT)
            self.dirty = True

    def on_capture(self, names, sat):
        d = str(sat)
        if not self.earning() or not L.season_open(d):
            return
        for n in names:
            u = self.user(n)
            if d in u['caps']:
                continue
            u['caps'].append(d)
            self.add(n, 'cap', SNOW_CAPTURE)

    def hot_key(self, now=None):
        now = now or _now()
        if now.hour in HOT_HOURS and now.minute < 30:
            return f"{now.strftime('%Y%m%d')}-{now.hour:02d}"
        return None

    def on_hot(self, names, minutes):
        key = self.hot_key()
        if not key or not self.earning():
            return
        for n in set(names):
            u = self.user(n)
            before = u['hot'].get(key, 0)
            u['hot'] = {k: v for k, v in u['hot'].items() if k[:8] >= _today()[:8] or k == key}   # 지난 날 기록 정리
            u['hot'][key] = before + minutes
            if before < HOT_NEED <= before + minutes:
                self.add(n, 'hot', SNOW_HOT, 1)
                self.state['hot'][key] = self.state['hot'].get(key, 0) + 1
                self.img_dirty = True
            self.dirty = True

    # ── 던지기 ──
    def hit(self, u, amount):
        u['snow'] -= amount
        u['dmg'] += amount
        self.state['day_dmg'] += amount
        self.dirty = self.img_dirty = True
        if P._cog:
            P._cog.diary_mark(u['name'])

    def who(self, user):
        pc = P._cog
        if pc is None:
            return None
        return pc.sheet_ids.get(user.id) or pc.name_of(user)

    async def on_button(self, interaction, cid):
        if cid == 'xshop:buy':
            await self.buy_egg(interaction)
            return
        if cid == 'xshop:book':
            pc = P._cog
            p = pc.my_pet(interaction.user) if pc and pc.ready else None
            if not p:
                await interaction.response.send_message('아직 내 펫이 없어요. 관리자에게 알 지급을 부탁해 주세요!', ephemeral=True)
                return
            await pc.send_book(interaction, p['user_name'], 'season')
            return
        name = self.who(interaction.user)
        if not name:
            await interaction.response.send_message('길드원 목록(시트)에 디스코드 계정이 등록된 길드원만 참여할 수 있어요.', ephemeral=True)
            return
        if cid == 'raid:me':
            await interaction.response.send_message(self.me_text(name), ephemeral=True)
            return
        # raid:throw
        if self.state['win']:
            await interaction.response.send_message('🎉 꽁꽁이는 이미 쓰러졌어요! 보상은 몽글이 카드에서 확인해 보세요', ephemeral=True)
            return
        if self.state['ended'] or not L.season_open(_today()):
            await interaction.response.send_message('❄️ 꽁꽁이 토벌이 끝났어요.', ephemeral=True)
            return
        u = self.user(name)
        if u['snow'] <= 0:
            await interaction.response.send_message(
                '🌨️ **던질 눈덩이가 없어요**\n길퀘 · 점령 · 통화 · 🔥 핫타임(22:00 · 00:00 · ❤️│단체 채널)으로 모을 수 있어요', ephemeral=True)
            return
        before = self.rank_of(name)
        amount = u['snow']
        self.hit(u, amount)
        self._log('snow', name, '님이 눈덩이를 던졌어요', amount)
        after = self.rank_of(name)
        boom = '💥 눈사태!' if amount >= 2000 else '❄️ 퍽!' if amount >= 500 else '🌨️ 톡!'
        up = f' ({before}위 → {after}위)' if before and after < before else ''
        await interaction.response.send_message(
            f"{boom} 꽁꽁이에게 명중했어요\n## -{amount:,}\n모아둔 눈덩이 **{amount:,}개**를 모두 던졌어요\n"
            f"내 누적 데미지 **{u['dmg']:,}** · 지금 **{after}위**{' 🏆' if after == 1 else ''}{up}\n"
            f"-# 꽁꽁이 체력은 {DRAW_SEC}초 안에 그림에 반영돼요", ephemeral=True)
        if self.total() >= HP:
            await self.win()
        self.kick_redraw()

    def kick_redraw(self):
        '''던진 뒤 DRAW_SEC 초 모았다가 그림 한 번만 갱신 — 여러 명이 연달아 던져도 그림은 1번'''
        if self._draw_task and not self._draw_task.done():
            return

        async def later():
            await asyncio.sleep(DRAW_SEC)
            async with self.busy:
                if self.img_dirty and self.state['posted'] and not self.state['ended']:
                    await self.redraw()
        self._draw_task = asyncio.create_task(later())

    def me_text(self, name):
        u = self.user(name)
        td = u['td']
        pc = P._cog
        p = pc.pets.get(name) if pc else None
        today = _today()
        voice_n = p['play_given'] if p and p['play_date'] == today else td.get('voice_n', 0)
        hot_n = sum(1 for k, v in u['hot'].items() if k.startswith(today) and v >= HOT_NEED)
        lines = [f'🎒 **{name}님의 눈덩이**', f"## ❄️ {u['snow']:,}개", '-# 오늘 모은 눈덩이']
        if td.get('check'):
            pt = f" {td['check_pt']}점" if 'check_pt' in td else ''
            lines.append(f"✅ 길퀘 체크{pt} · **{td['check']:+,}**")
        if td.get('cap'):
            lines.append(f"⚔️ 점령 참여 · **+{td['cap']:,}**")
        lines.append(f"🔥 핫타임 단체 통화 (오늘 {hot_n} / {len(HOT_HOURS)}) · **+{td.get('hot', 0):,}**")
        lines.append(f"🎧 통화 30분 × {td.get('voice_n', 0)} (오늘 {voice_n} / {L.PLAY_DAY_MAX}) · **+{td.get('voice', 0):,}**")
        rk = self.rank_of(name)
        lines.append(f"내 누적 데미지 **{u['dmg']:,}**" + (f' · **{rk}위**' if rk else ''))
        if self.state['win']:
            lines.append('-# 🎉 꽁꽁이는 이미 쓰러졌어요!')
        else:
            lines.append('-# 🌙 안 던진 눈덩이는 매일 자정에 자동으로 던져요')
        return '\n'.join(lines)

    # ── 🎁 크리스마스 알 ──
    async def buy_egg(self, interaction):
        pc = P._cog
        if pc is None or not pc.ready:
            await interaction.response.send_message('펫 정보를 불러오는 중이에요. 잠시 후 다시 눌러주세요.', ephemeral=True)
            return
        p = pc.my_pet(interaction.user)
        if not p:
            await interaction.response.send_message('아직 내 펫이 없어요. 관리자에게 알 지급을 부탁해 주세요!', ephemeral=True)
            return
        ok, msg = L.buy_xmas_egg(p, _today())
        await interaction.response.send_message(msg, ephemeral=True)
        if ok:
            pc.touch(p['user_name'])
            await pc.log(p, f'{L.XMAS_EGG_EMOJI} 크리스마스 알을 샀어요! 어떤 크리스마스 몽글이가 찾아올까요?')

    # ── 토벌 성공 · 종료 ──
    async def win(self):
        if self.state['win']:
            return
        self.state['win'] = _now().strftime('%Y%m%d %H:%M')
        who = [(n, u) for n, u in self.users.items() if u['snow'] > 0]   # 🎯 막타 순간 남은 눈덩이도 모두 던진 걸로 — 모은 만큼 순위 · 참여 인정
        if who:
            amount = sum(u['snow'] for _, u in who)
            for n, u in who:
                self.hit(u, u['snow'])
            self._log('moon', f'{len(who)}명', '의 남은 눈덩이 자동 공격', amount)
            print(f'[raid] 토벌 성공 순간 남은 눈덩이 자동 공격 {len(who)}명 -{amount}')
        self.state['top'] = [[n, rk] for rk, n, _ in self.places() if rk <= 3]   # 공동 1위면 모두 히든 · 다음 등수는 건너뜀
        self._log('party', '꽁꽁이', ' 토벌 성공!', 0)
        self.dirty = self.img_dirty = True
        print(f"[raid] 꽁꽁이 토벌 성공 — TOP3 {self.state['top']}")
        await self.pay_win()
        ch = self.bot.get_channel(RAID_CHANNEL_ID)
        if ch:
            medal = ['🥇', '🥈', '🥉']
            top = ' · '.join(f'{medal[rk - 1]} **{n}** ({L.GIFT_EGG[TOP_GIFT[rk - 1]]})' for n, rk in self.state['top'])
            part = sum(1 for u in self.users.values() if u['dmg'] > 0)
            try:
                await ch.send(f'🎉 **꽁꽁이 토벌 성공!** 길드원 모두 고생했어요!\n'
                              f'참여한 {part}명에게 🖼️ 카드 배경 **성탄 밤하늘** · 🏡 농장 배경 **구름 위 크리스마스 마을** · 🪙 **{REWARD_POINT}P**를 드렸어요\n'
                              f'🏆 기여도 TOP 3 · {top}\n'
                              f'-# 카드 배경은 몽글이 카드 [🎨 배경], 농장 배경은 농장 [🎨 농장 배경]에서 바꿔 낄 수 있어요',
                              allowed_mentions=discord.AllowedMentions.none())
            except Exception as e:
                print(f'[raid] 성공 알림 실패: {e}')

    async def pay_win(self):
        '''성공 보상 — 펫 정보가 아직 없으면 다음 확인 때 다시'''
        pc = P._cog
        if self.state['paid'] or pc is None or not pc.ready:
            return
        top = {n: rk for n, rk in self.state['top']}
        for name, u in self.users.items():
            p = pc.pets.get(name)
            if u['dmg'] <= 0 or not p:
                continue
            own = L.owned_bg(p)
            if 'xmas' not in own:
                p['bg_own'] = ','.join(own + ['xmas'])
            fown = L.owned_farm_bg(p)
            if 'xmas' not in fown:
                p['farm_bg_own'] = ','.join(fown + ['xmas'])
            p['point'] += REWARD_POINT
            extra = ''
            if name in top:
                i = top[name] - 1
                joint = sum(1 for r in top.values() if r == top[name]) > 1
                p['gift_egg'] = TOP_GIFT[i]
                extra = f"\n🏆 기여도 {'공동 ' if joint else ''}{i + 1}위 보상: **{L.GIFT_EGG[TOP_GIFT[i]]}**" + (
                    ' (알이 깨질 때)' if i == 0 else ' (다 자랄 때)')
            pc.touch(name)
            await pc.log(p, f'🎉 **꽁꽁이 토벌 성공!** 보상: 🖼️ 카드 배경 성탄 밤하늘 · 🏡 농장 배경 구름 위 크리스마스 마을 · '
                            f"🪙 {REWARD_POINT}P (보유 {p['point']}P){extra}")
        self.state['paid'] = 1
        self.dirty = True

    async def pay_fail(self):
        pc = P._cog
        if self.state['win'] or self.state['fail_paid'] or pc is None or not pc.ready:
            return False
        for name, u in self.users.items():
            p = pc.pets.get(name)
            if u['dmg'] <= 0 or not p:
                continue
            p['point'] += FAIL_POINT
            pc.touch(name)
            await pc.log(p, f"🌨️ 꽁꽁이 토벌이 끝났어요… 아쉽지만 참여 보상 🪙 {FAIL_POINT}P (보유 {p['point']}P)")
        self.state['fail_paid'] = 1
        self.dirty = True
        return True

    # ── 자정 · 2분마다 ──
    async def midnight_auto(self):
        '''날이 바뀌면 안 던진 눈덩이를 모두 던짐 (그 전날 데미지로)'''
        today = _today()
        if self.state['day'] == today:
            return
        if self.state['posted'] and not self.state['win'] and not self.state['ended']:
            who = [(n, u) for n, u in self.users.items() if u['snow'] > 0]
            amount = sum(u['snow'] for _, u in who)
            for n, u in who:
                self.hit(u, u['snow'])
            if who:
                self._log('moon', f'{len(who)}명', '이 자정 자동 공격', amount)
                print(f'[raid] 자정 자동 공격 {len(who)}명 -{amount}')
            if self.total() >= HP:
                await self.win()
        self.state['day'] = today
        self.state['day_dmg'] = 0
        self.state['hot'] = {k: v for k, v in self.state['hot'].items() if k.startswith(today)}
        self.dirty = self.img_dirty = True

    async def season_batch(self):
        today = _today()
        if L.season_open(today) and not self.state['posted']:
            await self.post_all()
        if today >= L.SEASON_END and self.state['posted'] and not self.state['ended']:
            await self.end_all()

    @tasks.loop(time=dtime(hour=0, minute=0, second=5, tzinfo=KST))
    async def at_midnight(self):
        async with self.busy:
            await self.midnight_auto()
            await self.season_batch()
            await self.flush()

    @tasks.loop(minutes=SAVE_MIN)
    async def tick(self):
        async with self.busy:
            try:
                await self.midnight_auto()
                await self.season_batch()
                if self.state['win'] and not self.state['paid']:
                    await self.pay_win()
                await self.flush()
            except Exception as e:
                print(f'[raid] 확인 실패: {type(e).__name__} {e}')

    @tick.before_loop
    async def _w1(self):
        await self.bot.wait_until_ready()

    @at_midnight.before_loop
    async def _w2(self):
        await self.bot.wait_until_ready()

    async def flush(self):
        if self.dirty:
            rows = [['_state', '', '', json.dumps(self.state, ensure_ascii=False)]]
            for n, u in self.users.items():
                data = {k: u[k] for k in ('checks', 'caps', 'hot', 'day', 'td')}
                rows.append([n, str(u['snow']), str(u['dmg']), json.dumps(data, ensure_ascii=False)])
            self.dirty = False                  # 저장하는 동안 바뀐 것은 다음 차례에
            try:
                await asyncio.to_thread(_save, rows)
            except Exception as e:
                self.dirty = True
                print(f'[raid] 저장 실패: {type(e).__name__} {e}')
        if self.img_dirty and self.state['posted'] and not self.state['ended']:
            await self.redraw()

    # ── 그림 ──
    def _status_data(self):
        pc = P._cog
        today = _today()
        hot = sorted((k, v) for k, v in self.state['hot'].items() if k.startswith(today))
        hot_n, hot_at = (hot[-1][1], f"{hot[-1][0][-2:]}:00") if hot else (0, '')
        members = len([p for p in pc.pets.values() if str(p['discord_id']).isdigit()]) if pc else len(self.users)
        return dict(left=self.left(), hp=HP, win=bool(self.state['win']), day_dmg=self.state['day_dmg'],
                    part=sum(1 for u in self.users.values() if u['dmg'] > 0), members=members,
                    hot_n=hot_n, hot_at=hot_at, ranking=self.ranking()[:8], log=list(self.state['log']),
                    stamp=_now().strftime('%Y/%m/%d %H:%M'))

    def _dday(self):
        end = datetime.strptime(L.SEASON_END, '%Y%m%d').date()
        n = (end - _now().date()).days - 1          # 1/6 = D-DAY
        return 'D-DAY' if n <= 0 else f'D-{n}', f"{_now().strftime('%m/%d')} · 12/9 ~ 1/6"

    async def render_both(self):
        dd, dt = self._dday()
        boss = await run_heavy(render_boss, self.left(), HP, dd, dt, bool(self.state['win']))
        status = await run_heavy(render_status, self._status_data())
        return boss, status

    async def redraw(self):
        ch = self.bot.get_channel(RAID_CHANNEL_ID)
        if ch is None:
            return
        self.img_dirty = False
        try:
            boss, status = await self.render_both()
        except Exception as e:
            print(f'[raid] 그림 그리기 실패: {type(e).__name__} {e}')
            self.img_dirty = True
            return
        for key, data, fn, view in (('boss_msg', boss, 'kkong.jpg', RaidView()), ('status_msg', status, 'kkong_status.jpg', None)):
            mid = str(self.state.get(key) or '')
            kw = dict(view=view) if view else {}
            try:
                if mid.isdigit():
                    await ch.get_partial_message(int(mid)).edit(
                        attachments=[discord.File(io.BytesIO(data), filename=fn)], **kw)
                    continue
            except discord.NotFound:
                print(f'[raid] {key} 메시지가 없어요 — 다시 올림')
            except Exception as e:
                print(f'[raid] 그림 갱신 실패({key}): {type(e).__name__} {e}')
                self.img_dirty = True
                continue
            try:
                m = await ch.send(file=discord.File(io.BytesIO(data), filename=fn), **kw)
                self.state[key] = str(m.id)
                self.dirty = True
            except Exception as e:
                print(f'[raid] 다시 올리기 실패({key}): {type(e).__name__} {e}')

    # ── 12/9 게시 · 1/7 삭제 ──
    async def post_all(self):
        shop = self.bot.get_channel(SHOP_CHANNEL_ID)
        raid = self.bot.get_channel(RAID_CHANNEL_ID)
        if shop is None or raid is None:
            print('[raid] 시즌 채널을 찾을 수 없어요')
            return
        try:
            if not str(self.state.get('shop_msg') or '').isdigit():
                m = await shop.send(view=XmasShopView(), files=[banner_file()])
                self.state['shop_msg'] = str(m.id)
            if not str(self.state.get('boss_msg') or '').isdigit():
                boss, status = await self.render_both()
                m1 = await raid.send(file=discord.File(io.BytesIO(boss), filename='kkong.jpg'), view=RaidView())
                self.state['boss_msg'] = str(m1.id)
                m2 = await raid.send(file=discord.File(io.BytesIO(status), filename='kkong_status.jpg'))
                self.state['status_msg'] = str(m2.id)
            self.state['posted'] = 1
            if not self.state['day']:
                self.state['day'] = _today()
            self.dirty = True
            self.img_dirty = False
            print('[raid] 🎄 시즌 상점 · 꽁꽁이 토벌 게시 완료')
        except Exception as e:
            print(f'[raid] 시즌 게시 실패: {type(e).__name__} {e}')
            self.dirty = True

    async def end_all(self):
        if not self.state['win'] and not self.state['fail_paid']:
            if not await self.pay_fail():
                return                       # 펫 정보를 아직 못 불러옴 → 다음 확인 때
        me = self.bot.user
        for cid, check in ((SHOP_CHANNEL_ID, lambda m: any(str(getattr(c, 'custom_id', '')).startswith('xshop:')
                                                            for c in _walk(m.components))),
                           (RAID_CHANNEL_ID, lambda m: True)):
            ch = self.bot.get_channel(cid)
            if ch is None:
                continue
            ids = {str(self.state.get(k) or '') for k in (('shop_msg',) if cid == SHOP_CHANNEL_ID else ('boss_msg', 'status_msg'))}
            try:
                async for m in ch.history(limit=100):
                    if m.author.id == me.id and (str(m.id) in ids or check(m)):
                        await m.delete()
            except Exception as e:
                print(f'[raid] 시즌 메시지 삭제 실패({cid}): {type(e).__name__} {e}')
        self.state['ended'] = 1
        self.state['shop_msg'] = self.state['boss_msg'] = self.state['status_msg'] = ''
        self.dirty = True
        print('[raid] 🎄 크리스마스 시즌 종료 — 시즌 상점 · 토벌 메시지 삭제')


def _walk(components):
    for c in components or []:
        yield c
        yield from _walk(getattr(c, 'children', None) or getattr(c, 'components', None) or [])
        acc = getattr(c, 'accessory', None)
        if acc is not None:
            yield acc


async def setup(bot):
    await bot.add_cog(XmasSeason(bot))
