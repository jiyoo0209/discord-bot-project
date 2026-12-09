'''
* 마커 몽글이 (마커농장) — 길드원마다 펫 카드 1장 + 버튼 + 펫별 일지 스레드
*   /알지급 : (길마/서마) 길드원 목록에서 아직 알이 없는 멤버에게 알 카드를 농장 채널에 순서대로 올림
*   버튼   : [🍚 밥] [🍖 특식] [🫧 씻기기] (주인만) · [🍪 간식 주기] (다른 길드원, 하루 3번) · [📖 도감]
*            [🎨 배경] (주인만, 상점에서 산 배경 바꿔 끼기) · [✏️ 이름 변경권 N] (지금 펫 / 다 키운 펫 골라 이름 짓기) · 다 자라면 바로 [🥚 새 알 받기]
*   포인트 : 길퀘 첫 체크 10P · 점령 30P · 통화 30분 4P(하루 12번) · 깜짝 이벤트 10P · 축하 선물
*            → 🛒 상점(pet/shop.py)에서 밥·특식·이름 변경권·카드 배경을 삼
*   🏡 농장 : /농장설치 (길마/서마) 한 채널에 길드원별 농장 이미지 + [❤️ 좋아요] [🐾 몽글이 배치] — 다 자라면 자동 갱신
*            배치: 다 키운 몽글이 중 최대 10마리 (주인만, 고르지 않으면 높은 등급 순 자동) · 이름표 표시
*            좋아요는 농장마다 하루 1번 · 누를 때마다 누른 사람에게 2P
*   기록   : 시트 pet / pet_book 탭 (자동 생성). 로그는 각 펫 메시지의 스레드에만 쌓임
*   카드 갱신·시트 저장은 몇 초 모아서 한 번에 (램·시트 요청 절약)
* date   2026.11.30
'''
import io
import random
import asyncio
from datetime import datetime

import discord
from discord import app_commands
from discord.ext import commands, tasks

from roleSetting.roleSetting import has_role
from sheet.sheet import get_dashboard_records
from util.dates import KST
from pet import logic as L
from pet import store
from pet.store import load_pets, save_pet, load_book, add_book, set_book_name
from pet.render import render_card, render_book, render_farm, render_season, img_name
from pet import diary as DY
from config.guild_config import get_setting, set_setting
from util.memory import run_heavy

FARM_CHANNEL_ID = 1576887599459733604     # 마커농장 채널
VOICE_TICK = 5                             # 통화 확인 주기 (분)
_cog = None

EMOJI = {'rice': '🍚', 'special': '🍖', 'wash': '🫧', 'snack': '🍪'}
DONE_TEXT = {'rice': '밥을 줬어요', 'special': '특식을 줬어요', 'wash': '씻겨줬어요'}


def grant(kind, names):
    '''다른 기능에서 호출: grant('rice', [닉네임…]) — 길퀘 체크 / grant('special', […]) — 점령 참여'''
    if _cog is not None:
        _cog.grant(kind, names)


class PetButton(discord.ui.Button):
    def __init__(self, action, label, emoji, style=discord.ButtonStyle.secondary, disabled=False, row=0):
        super().__init__(label=label, emoji=emoji, style=style, disabled=disabled, row=row,
                         custom_id=f'pet:{action}')
        self.action = action

    async def callback(self, interaction: discord.Interaction):
        if _cog is None:
            await interaction.response.send_message('잠시 후 다시 눌러주세요.', ephemeral=True)
            return
        await _cog.on_button(interaction, self.action)


class PetView(discord.ui.View):
    '''p 가 없으면 재시작 후 버튼을 받기 위한 기본 형태 (모두 활성)'''
    def __init__(self, p=None, today=None):
        super().__init__(timeout=None)
        if p is not None and p['stage'] >= 4:
            self.add_item(PetButton('newegg', '새 알 받기', '🥚', discord.ButtonStyle.success,
                                    disabled=not L.can_new_egg(p, today), row=0))
            self.add_item(PetButton('book', '도감', '📖', discord.ButtonStyle.primary, row=0))
            self.add_item(PetButton('bg', '배경', '🎨', row=0))
            self.add_item(PetButton('rename', f"이름 변경권 {p['rename_cnt']}", '✏️', row=0))
            return
        n = (lambda k: p[k]) if p is not None else (lambda k: 1)
        wash_ok = True if p is None else L.can_wash(p, today)
        self.add_item(PetButton('rice', f'밥 {n("rice")}' if p else '밥', '🍚', disabled=not n('rice'), row=0))
        self.add_item(PetButton('special', f'특식 {n("special")}' if p else '특식', '🍖', disabled=not n('special'), row=0))
        self.add_item(PetButton('wash', '씻기기', '🫧', disabled=not wash_ok, row=0))
        self.add_item(PetButton('snack', '간식 주기', '🍪', row=1))
        self.add_item(PetButton('book', '도감', '📖', discord.ButtonStyle.primary, row=1))
        self.add_item(PetButton('bg', '배경', '🎨', row=1))
        self.add_item(PetButton('rename', f"이름 변경권 {p['rename_cnt']}" if p else '이름 변경권', '✏️', row=1))
        if p is None:
            self.add_item(PetButton('newegg', '새 알 받기', '🥚', discord.ButtonStyle.success, row=1))


class FarmLike(discord.ui.Button):
    def __init__(self, likes=0):
        super().__init__(label=str(likes), emoji='❤️', style=discord.ButtonStyle.secondary, custom_id='farm:like')

    async def callback(self, interaction: discord.Interaction):
        if _cog is None:
            await interaction.response.send_message('잠시 후 다시 눌러주세요.', ephemeral=True)
            return
        await _cog.on_like(interaction)


class FarmPlace(discord.ui.Button):
    def __init__(self):
        super().__init__(label='몽글이 배치', emoji='🐾', style=discord.ButtonStyle.secondary, custom_id='farm:place')

    async def callback(self, interaction: discord.Interaction):
        if _cog is None:
            await interaction.response.send_message('잠시 후 다시 눌러주세요.', ephemeral=True)
            return
        await _cog.on_place(interaction)


class FarmBg(discord.ui.Button):
    def __init__(self):
        super().__init__(label='농장 배경', emoji='🎨', style=discord.ButtonStyle.secondary, custom_id='farm:bg')

    async def callback(self, interaction: discord.Interaction):
        if _cog is None:
            await interaction.response.send_message('잠시 후 다시 눌러주세요.', ephemeral=True)
            return
        await _cog.on_farm_bg(interaction)


class FarmView(discord.ui.View):
    def __init__(self, likes=0):
        super().__init__(timeout=None)
        self.add_item(FarmLike(likes))
        self.add_item(FarmPlace())
        self.add_item(FarmBg())


class NameModal(discord.ui.Modal, title='✏️ 몽글이 이름 짓기'):
    def __init__(self, cog, owner, target, current):
        super().__init__()
        self.cog, self.owner, self.target = cog, owner, target
        self.name = discord.ui.TextInput(label=f'이름 ({L.NAME_MAX}글자까지) · 변경권 1장 사용',
                                         default=current or None, max_length=L.NAME_MAX, required=True)
        self.add_item(self.name)

    async def on_submit(self, interaction: discord.Interaction):
        await self.cog.apply_name(interaction, self.owner, self.target, self.name.value)


class LegacyView(discord.ui.View):
    '''예전 카드에 남아 있는 [🎾 놀아주기] 버튼 응답용 (카드가 새로 그려지면 사라짐)'''
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(PetButton('play', '놀아주기', '🎾'))


class Pet(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.pets, self.row_of, self.book = {}, {}, {}
        self.by_msg = {}            # 메시지 ID → 닉네임
        self.ids = {}               # 디스코드 ID → 닉네임 (시트 user 탭 + 펫에 연결된 계정)
        self.sheet_ids = {}         # 디스코드 ID → 닉네임 (시트 user 탭 discord_id 에 적힌 것만)
        self.extra_givers = {}      # 펫이 없는 사람이 준 간식 기록 (메모리)
        self.dirty, self.card_dirty = set(), set()
        self.card_urgent = set()          # 누가 버튼을 눌러서 바뀐 카드 — 자정 전체 갱신보다 먼저
        self.farm_dirty, self.like_dirty = set(), set()   # 농장: 그림 다시 그리기 / 좋아요 숫자만
        self.by_farm = {}           # 농장 메시지 ID → 닉네임
        self.ready = False
        self.last_day = None
        self.card_kick = asyncio.Event()  # 카드가 바뀌면 바로 깨워서 다시 그림 (3초 기다리지 않음)
        self.diary_dirty = set()          # 📔 하루 일지를 다시 써야 하는 펫
        self.book_cache = {}              # (닉네임, 'basic'/'season') → (도감 내용, 그림) — 바뀌었을 때만 다시 그림

    async def cog_load(self):
        global _cog
        _cog = self
        self.bot.add_view(PetView())
        self.bot.add_view(LegacyView())
        self.bot.add_view(FarmView())
        self.bot.add_view(DY.DiaryView())
        asyncio.create_task(self._load())

    async def cog_unload(self):
        global _cog
        _cog = None
        for t in (self.flush, self.voice_tick):
            t.cancel()
        for t in ('_card_task', '_diary_task'):
            if getattr(self, t, None):
                getattr(self, t).cancel()

    async def _load(self):
        for n in range(1, 7):                                  # 켜질 때 시트 연결이 끊기면 다시 시도 (15초 · 30초 · …)
            if await self._load_once():
                break
            if n < 6:
                print(f'[pet] {n * 15}초 뒤 다시 불러와요 ({n}/5)')
                await asyncio.sleep(n * 15)
        else:
            return
        self.flush.start()
        self.voice_tick.start()
        self._card_task = asyncio.create_task(self.card_worker())     # 카드 · 일지 갱신 (불러오기 성공 뒤에 시작)
        self._diary_task = asyncio.create_task(self.diary_worker())

    async def _load_once(self):
        try:
            self.pets, self.row_of = await asyncio.to_thread(load_pets)
            self.book = await asyncio.to_thread(load_book)
            await self._load_ids()
            self.by_msg = {int(p['msg_id']): n for n, p in self.pets.items() if str(p['msg_id']).isdigit()}
            self.by_farm = {int(p['farm_msg']): n for n, p in self.pets.items() if str(p['farm_msg']).isdigit()}
            self.like_dirty |= set(self.by_farm.values())   # 재시작 때 농장 버튼을 최신 모양으로 (그림은 그대로, 버튼만)
            moved = [n for n, p in self.pets.items() if L.migrate(p)]   # 예전 놀아주기 재고 → 포인트
            self.dirty |= set(moved)
            if moved or 'pet' in store.upgraded:                        # 카드 모양이 바뀌었으면 한 번 전체 갱신
                self.card_dirty |= set(self.pets)
            self.ready = True
            self.last_day = L.today_str()
            print(f'[pet] 펫 {len(self.pets)}마리 · 도감 {sum(len(v) for v in self.book.values())}건 불러옴')
        except Exception as e:
            print(f'[pet] 불러오기 실패: {type(e).__name__} {e}')
            return False
        return True

    async def _load_ids(self):
        users = (await asyncio.to_thread(get_dashboard_records))[0]
        ids = {}
        for r in users:
            r = r + ['', '', '', '']
            if r[0].strip() and str(r[3]).strip().isdigit():
                ids[int(str(r[3]).strip())] = r[0].strip()
        self.sheet_ids = dict(ids)
        seen = {}
        for n, p in self.pets.items():                      # 같은 디스코드 ID가 펫 여러 줄에 있으면 알려줌
            d = str(p['discord_id'])
            if d.isdigit():
                if d in seen:
                    print(f'[pet] ⚠️ 디스코드 ID {d} 가 펫 두 줄에 있어요: {seen[d]} · {n} (시트 pet 탭 확인)')
                seen.setdefault(d, n)
        for n, p in self.pets.items():
            if str(p['discord_id']).isdigit():
                ids.setdefault(int(p['discord_id']), n)
        self.ids = ids
        return users

    def name_of(self, member):
        '''디스코드 계정 → 길드원 닉네임. 디스코드 ID(시트 user 탭 discord_id)로만 찾음.
        서버 닉네임 비교는 '아직 어떤 계정과도 연결되지 않은 이름'일 때만 (닉네임을 바꿔 남인 척 못 하게)'''
        n = self.ids.get(member.id)
        if n:
            return n
        taken = set(self.ids.values())
        for name in (member.display_name, getattr(member, 'nick', None), member.name):
            name = (name or '').strip()
            p = self.pets.get(name)
            if p and name not in taken and not str(p['discord_id']).isdigit():
                return name
        return None

    def touch(self, name, card=True):
        self.dirty.add(name)
        p = self.pets.get(name)
        if p:
            DY.observe(p)                 # 📔 오늘 모은 포인트
            self.diary_dirty.add(name)
        if card:
            self.card_urgent.add(name)
            self.card_kick.set()

    # ── 저장 · 카드 갱신 (3초마다 모아서) ──
    @tasks.loop(seconds=3)
    async def flush(self):
        today = L.today_str()
        if today != self.last_day:           # 날이 바뀌면 씻기기·간식·새 알 버튼 상태가 바뀌므로 카드 전체 갱신
            self.last_day = today
            self.card_dirty |= set(self.pets)
            self.diary_dirty |= set(self.pets)        # 📔 새 하루 일지
            self.card_kick.set()
        if self.card_dirty or self.card_urgent:
            self.card_kick.set()
        for name in list(self.dirty):
            self.dirty.discard(name)
            p = self.pets.get(name)
            if p:
                DY.pack(p)
                try:
                    await asyncio.to_thread(save_pet, {f: p.get(f, '') for f in L.FIELDS}, self.row_of)
                except Exception as e:
                    print(f'[pet] 저장 실패({name}): {e}')
                    self.dirty.add(name)
                    break
        await self.flush_farm()

    # ── 카드 다시 그리기 — 바뀌면 바로 (시트 저장을 기다리지 않음 · 한 장씩 차례로) ──
    async def card_worker(self):
        while True:
            try:
                await asyncio.wait_for(self.card_kick.wait(), timeout=3)
            except asyncio.TimeoutError:
                pass
            self.card_kick.clear()
            await asyncio.sleep(1.5)               # 연달아 누른 버튼(밥 여러 번 등)은 모아서 카드 1번만 갱신 — 같은 채널 수정 횟수 제한 때문
            try:
                await self.redraw_cards()
            except asyncio.CancelledError:
                raise
            except Exception as e:
                print(f'[pet] 카드 갱신 오류: {type(e).__name__} {e}')

    async def reply_with_card(self, interaction, p, today, text):
        '''⚡ 누른 카드를 버튼 응답으로 바로 고침 (채널 수정 대기줄을 안 거쳐서 몰려도 즉시) → 안내는 나만 보이게 따로.
        그림이 2초 안에 안 나오면 예전처럼 안내만 먼저 보내고 카드는 대기줄로 (False)'''
        name = p['user_name']
        if interaction.message is None or str(interaction.message.id) != str(p['msg_id']):
            await interaction.response.send_message(text, ephemeral=True)
            return False
        try:
            png = await asyncio.wait_for(run_heavy(render_card, dict(p), today), 2.0)
            await interaction.response.edit_message(
                attachments=[discord.File(io.BytesIO(png), filename=img_name(png, 'pet'))], view=PetView(p, today))
        except Exception as e:
            if not interaction.response.is_done():
                await interaction.response.send_message(text, ephemeral=True)
                return False
            print(f'[pet] 카드 바로 고치기 실패({name}): {type(e).__name__} {e}')
            self.card_urgent.add(name)                  # 응답은 됐는데 카드가 안 바뀌었으면 대기줄로
            self.card_kick.set()
        else:
            self.card_urgent.discard(name)
            self.card_dirty.discard(name)
        try:
            await interaction.followup.send(text, ephemeral=True)
        except Exception as e:
            print(f'[pet] 안내 보내기 실패({name}): {type(e).__name__} {e}')
        return True

    async def redraw_cards(self):
        if not self.card_dirty and not self.card_urgent:
            return
        ch = self.bot.get_channel(FARM_CHANNEL_ID)
        if ch is None:
            return
        today = L.today_str()
        while self.card_urgent or self.card_dirty:
            if self.card_urgent:                       # 🙋 방금 버튼 누른 사람 카드가 항상 먼저 (자정에 전체 갱신 중이어도)
                name = self.card_urgent.pop()
                self.card_dirty.discard(name)
            else:
                name = self.card_dirty.pop()
            p = self.pets.get(name)
            if not p or not str(p['msg_id']).isdigit():
                continue
            try:
                png = await run_heavy(render_card, dict(p), today)
                await ch.get_partial_message(int(p['msg_id'])).edit(
                    attachments=[discord.File(io.BytesIO(png), filename=img_name(png, 'pet'))], view=PetView(p, today))
            except discord.NotFound:
                print(f'[pet] {name} 카드 메시지가 없어요 — /알지급 으로 다시 올릴 수 있어요')
                p['msg_id'] = ''
                self.by_msg = {k: v for k, v in self.by_msg.items() if v != name}
                self.dirty.add(name)
            except Exception as e:
                print(f'[pet] 카드 갱신 실패({name}): {type(e).__name__} {e}')

    def farm_channel(self):
        '''/농장설치 한 채널 — 설정이 없으면(배포로 설정 파일이 덮어써진 경우) 이름에 '몽글이농장'이 들어간 채널'''
        for g in self.bot.guilds:
            cid = get_setting(g.id, '_farm_ch')
            if cid and self.bot.get_channel(int(cid)):
                return self.bot.get_channel(int(cid))
            for ch in g.text_channels:
                if '몽글이농장' in ch.name.replace(' ', ''):
                    try:
                        set_setting(g.id, '_farm_ch', ch.id)
                    except Exception:
                        pass
                    return ch
        return None

    async def flush_farm(self):
        '''농장 갱신 — 새 펫이 생기면 그림 다시 그리기(한 번에 2장), 좋아요는 버튼 숫자만'''
        if not (self.farm_dirty or self.like_dirty):
            return
        ch = self.farm_channel()
        if ch is None:
            self.farm_dirty.clear()
            self.like_dirty.clear()
            return
        for name in list(self.farm_dirty)[:2]:
            self.farm_dirty.discard(name)
            self.like_dirty.discard(name)
            p = self.pets.get(name)
            if not p or not str(p['farm_msg']).isdigit():
                continue
            try:
                png = await self.farm_png(name)
                await ch.get_partial_message(int(p['farm_msg'])).edit(
                    attachments=[discord.File(io.BytesIO(png), filename='farm.jpg')], view=FarmView(p['likes']))
            except discord.NotFound:
                p['farm_msg'] = ''
                self.dirty.add(name)
            except Exception as e:
                print(f'[pet] 농장 갱신 실패({name}): {type(e).__name__} {e}')
        for name in list(self.like_dirty)[:5]:
            self.like_dirty.discard(name)
            p = self.pets.get(name)
            if p and str(p['farm_msg']).isdigit():
                try:
                    await ch.get_partial_message(int(p['farm_msg'])).edit(view=FarmView(p['likes']))
                except Exception as e:
                    print(f'[pet] 좋아요 갱신 실패({name}): {type(e).__name__} {e}')

    async def farm_png(self, name, bg=None):
        book = list(self.book.get(name, []))
        lineup = L.farm_lineup(self.pets[name], book)
        return await run_heavy(render_farm, name, lineup, len(book), len({(b[0], b[1]) for b in book if b[0] in L.SPECIES}),
                               self.pets[name]['farm_bg'] if bg is None else bg)

    async def on_farm_bg(self, interaction: discord.Interaction):
        '''농장 밑 [🎨 농장 배경] — 주인만, 가진 농장 배경 중에서 바꿔 끼기'''
        name = self.by_farm.get(interaction.message.id)
        p = self.pets.get(name) if name else None
        if not p:
            await interaction.response.send_message('이 농장 정보를 찾을 수 없어요.', ephemeral=True)
            return
        if str(p['discord_id']) != str(interaction.user.id):
            await interaction.response.send_message(f'{name}님의 농장이에요. 주인만 배경을 바꿀 수 있어요!', ephemeral=True)
            return
        own = [k for k in L.owned_farm_bg(p) if k in L.FARM_BGS]
        opts = [discord.SelectOption(label='기본 농장', value='-', emoji='🌼', description='봄 피크닉 (무료)', default=not p['farm_bg'])]
        for k in own[:24]:
            e, n, _ = L.FARM_BGS[k]
            opts.append(discord.SelectOption(label=n, value=k, emoji=e, default=p['farm_bg'] == k))
        sel = discord.ui.Select(placeholder='바꿔 낄 농장 배경을 골라주세요', options=opts)

        async def pick(i):
            key = '' if sel.values[0] == '-' else sel.values[0]
            p['farm_bg'] = key
            self.touch(name, card=False)
            self.farm_dirty.add(name)
            await i.response.send_message(f'✅ 농장 배경을 **{L.farm_bg_name(key)}**으로 바꿨어요! 몇 초 뒤 농장이 새로 그려져요', ephemeral=True)
        sel.callback = pick
        v = discord.ui.View(timeout=300)
        v.add_item(sel)
        tip = '' if own else '\n-# 아직 산 농장 배경이 없어요. 🏡 농장 배경 상점에서 구경해 보세요!'
        await interaction.response.send_message(f'🎨 농장 배경 바꾸기 · 지금: {L.farm_bg_name(p["farm_bg"])}{tip}', view=v, ephemeral=True)

    async def on_place(self, interaction: discord.Interaction):
        '''[🐾 몽글이 배치] — 농장 주인만. 다 키운 몽글이 중 최대 10마리 고르기 (나만 보임)'''
        if not self.ready:
            await interaction.response.send_message('펫 정보를 불러오는 중이에요. 잠시 후 다시 눌러주세요.', ephemeral=True)
            return
        name = self.by_farm.get(interaction.message.id)
        p = self.pets.get(name) if name else None
        if not p:
            await interaction.response.send_message('이 농장 정보를 찾을 수 없어요.', ephemeral=True)
            return
        if str(p['discord_id']) != str(interaction.user.id):
            await interaction.response.send_message(f'{name}님의 농장이에요. 주인만 몽글이를 배치할 수 있어요!', ephemeral=True)
            return
        choices = L.farm_choices(self.book.get(name, []))
        if not choices:
            await interaction.response.send_message('아직 다 키운 몽글이가 없어요. 몽글이가 다 자라면 농장에 데려올 수 있어요!', ephemeral=True)
            return
        now = {L.farm_key(*x) for x in L.farm_lineup(p, self.book.get(name, []))}
        opts = []
        for k, sp, gr, nm, last, c in choices[:25]:
            label = f"{L.GRADE_KO[gr]} {L.sp_name(sp)}" + (f'·{nm}' if nm else '')
            desc = (f'×{c} · ' if c > 1 else '') + (f'{last[4:6]}/{last[6:8]} 완성' if len(last) == 8 else '')
            opts.append(discord.SelectOption(label=label[:100], value=k, description=desc or None, default=k in now))
        sel = discord.ui.Select(placeholder=f'농장에 세울 몽글이를 골라주세요 (최대 {L.FARM_MAX}마리)',
                                min_values=1, max_values=min(L.FARM_MAX, len(opts)), options=opts)

        async def pick(i):
            p['farm_pets'] = ','.join(sel.values)
            self.touch(name, card=False)
            self.farm_dirty.add(name)
            await i.response.send_message(f'🐾 {len(sel.values)}마리를 농장에 배치했어요! 몇 초 뒤 농장이 새로 그려져요\n'
                                          f'-# 높은 등급일수록 앞자리에 서요', ephemeral=True)
        sel.callback = pick
        auto = discord.ui.Button(label='자동 배치 (높은 등급 순)', emoji='✨')

        async def go_auto(i):
            p['farm_pets'] = ''
            self.touch(name, card=False)
            self.farm_dirty.add(name)
            await i.response.send_message('✨ 높은 등급 순으로 자동 배치할게요! 새로 다 키운 몽글이도 알아서 들어가요', ephemeral=True)
        auto.callback = go_auto
        v = discord.ui.View(timeout=300)
        v.add_item(sel)
        v.add_item(auto)
        more = f'\n-# 몽글이가 많아서 높은 등급·최근 순으로 25가지만 보여요' if len(choices) > 25 else ''
        await interaction.response.send_message(f'🐾 **몽글이 배치** · 다 키운 몽글이 중 최대 {L.FARM_MAX}마리를 골라주세요{more}',
                                                view=v, ephemeral=True)

    async def on_like(self, interaction: discord.Interaction):
        if not self.ready:
            await interaction.response.send_message('펫 정보를 불러오는 중이에요. 잠시 후 다시 눌러주세요.', ephemeral=True)
            return
        name = self.by_farm.get(interaction.message.id)
        target = self.pets.get(name) if name else None
        if not target:
            await interaction.response.send_message('이 농장 정보를 찾을 수 없어요.', ephemeral=True)
            return
        me = self.sheet_ids.get(interaction.user.id)     # 부계정 방지 — 시트에 디스코드 ID 가 등록된 계정만
        giver = self.pets.get(me) if me else None
        if not giver:
            await interaction.response.send_message('길드원 목록(시트)에 디스코드 계정이 등록되고, 펫이 있는 길드원만 좋아요를 누를 수 있어요.', ephemeral=True)
            return
        ok, msg, got = L.like(target, giver, L.today_str())
        if not ok:
            await interaction.response.send_message(msg, ephemeral=True)
            return
        if got:                                          # 📔 응답 기다리기 전에 (일지 갱신과 겹쳐 두 번 세지 않게)
            d = DY.day(giver)
            d['like'] += 1
            d['like_p'] += got
        await interaction.response.send_message(msg + (f"\n🪙 **+{got}P** (보유 {giver['point']}P)" if got else ''),
                                                ephemeral=True)
        self.touch(target['user_name'], card=False)
        self.touch(giver['user_name'], card=bool(got))
        self.like_dirty.add(target['user_name'])

    @flush.before_loop
    async def _wait1(self):
        await self.bot.wait_until_ready()

    def my_pet(self, user):
        '''디스코드 계정 ID 로 내 펫 찾기 (주인 확인용)'''
        uid = str(user.id)
        name = self.sheet_ids.get(user.id)                  # 시트 user 탭의 닉네임이 1순위 (같은 ID가 펫 여러 줄에 적혀 있어도 엉뚱한 펫으로 안 가게)
        if name in self.pets:
            return self.pets[name]
        for p in self.pets.values():
            if str(p['discord_id']) == uid:
                return p
        return None

    # ── 통화 → 포인트 ──
    @tasks.loop(minutes=VOICE_TICK)
    async def voice_tick(self):
        from pet import raid
        today = L.today_str()
        self.ensure_buddies(today)
        hot = []                                 # ❄️ 토벌 핫타임: ❤️│단체 채널에 있는 사람
        for g in self.bot.guilds:
            for vc in g.voice_channels:
                if g.afk_channel and vc.id == g.afk_channel.id:
                    continue
                here = {m.id for m in vc.members if not m.bot}
                for m in vc.members:
                    if m.bot:
                        continue
                    name = self.name_of(m)
                    if name and vc.id == raid.HOT_VOICE_ID:
                        hot.append(name)
                    p = self.pets.get(name) if name else None
                    if not p:
                        continue
                    bud = self.pets.get(p['buddy']) if p['buddy_date'] == today else None
                    with_buddy = bool(bud) and str(bud['discord_id']).isdigit() and int(bud['discord_id']) in here
                    got = L.add_voice_minutes(p, VOICE_TICK * (L.BUDDY_BOOST if with_buddy else 1), today)
                    if got:
                        d = DY.day(p, today)
                        d['voice'] = p['play_given']
                        d['voice_p'] += got * L.POINT['voice']
                        if with_buddy:                     # 💞 깐부와 함께 — 깐부 추리 힌트 (이름은 비밀)
                            d['bud'] += got
                            d['bud_t'] = (d['bud_t'] + [datetime.now(KST).strftime('%H:%M')])[-24:]
                        self.touch(name)
                        raid.on_voice(name, got)
        if hot:
            raid.on_hot(hot, VOICE_TICK)

    # ── 오늘의 깐부 (비밀) ──
    def ensure_buddies(self, today):
        '''오늘 깐부가 안 정해진 펫이 있으면 정함. 누구인지는 어디에도 표시하지 않음 (시트 pet 탭에만 기록)'''
        names = [n for n, p in self.pets.items() if str(p['discord_id']).isdigit()]
        todo = [n for n in names if self.pets[n]['buddy_date'] != today]
        if not todo or len(names) < 2:
            return
        if len(todo) == len(names):          # 하루 첫 배정 — 전체를 2명씩 짝
            pairs = L.assign_buddies(names, today)
        else:                                # 중간에 들어온 사람만
            pairs = {n: L.late_buddy(n, names, today) for n in todo}
        for n, b in pairs.items():
            if n in todo:
                self.pets[n]['buddy'], self.pets[n]['buddy_date'] = b, today
                self.touch(n, card=False)

    @voice_tick.before_loop
    async def _wait2(self):
        await self.bot.wait_until_ready()

    # ── 깜짝 이벤트 보상 (pet/event.py 에서 호출) ──
    async def reward(self, name, title):
        '''당첨 보상: POINT['event'] 포인트'''
        p = self.pets.get(name)
        if not p:
            return ''
        p['point'] += L.POINT['event']
        got = f"{L.POINT['event']}P"
        self.touch(name)
        await self.log(p, f"🎉 깜짝 이벤트 「{title}」 당첨! 🪙 {got}를 받았어요 (보유 {p['point']}P)")
        return got

    # ── 길드 활동 → 포인트 (호출하는 쪽은 예전 이름 그대로 'rice' = 길퀘 체크, 'special' = 점령) ──
    def grant(self, kind, names):
        if not self.ready:
            return
        today = L.today_str()

        async def run():
            for n in names:
                p = self.pets.get(str(n).strip())
                if not p:
                    continue
                if kind == 'rice':
                    got, what = L.grant_check(p, today), '길퀘 체크'
                elif kind == 'special':
                    got, what = L.grant_capture(p), '점령 참여'
                else:
                    continue
                if got:
                    if kind == 'rice':
                        DY.day(p)['check'] = 1                 # 📔 숙제
                    else:
                        DY.news(p, f'⚔️ 점령 참여! 🪙 +{got}P')
                    self.touch(p['user_name'])
        asyncio.create_task(run())

    # ── 스레드 일지 ──
    async def log(self, p, text):
        '''📔 오늘의 소식에 한 줄 (스레드에 새 메시지를 올리지 않고 하루 일지를 고쳐 씀)'''
        special = any(w in text for w in ('알이 깨졌어요', '자랐어요', '도착했어요', '토벌 성공'))
        DY.news(p, text, special)
        self.diary_mark(p['user_name'])

    # ── 📔 하루 일지 ──
    def diary_mark(self, name):
        self.diary_dirty.add(name)

    def diary_owner(self, channel_id):
        for p in self.pets.values():
            if str(p.get('thread_id') or '') == str(channel_id):
                return p
        return None

    def farm_count(self, name):
        '''좋아요를 누를 수 있는 농장 수 (내 농장 빼고) — 오늘 이미 누른 농장은 글이 없어져도 포함 (20/19 방지)'''
        farms = {n for n, q in self.pets.items() if n != name and str(q['farm_msg']).isdigit()}
        p = self.pets.get(name)
        if p:
            farms |= set(L.liked_today(p, L.today_str())) - {name}
        return len(farms)

    def bot_icon(self):
        try:
            return self.bot.user.display_avatar.url
        except Exception:
            return None

    async def diary_worker(self):
        await self.bot.wait_until_ready()
        try:
            await DY.ensure_emojis(self.bot)
        except Exception as e:
            print(f'[diary] 이모지 준비 오류: {e}')
        self.diary_dirty |= set(self.pets)
        while True:
            await asyncio.sleep(3)
            for name in list(self.diary_dirty):
                self.diary_dirty.discard(name)
                try:
                    await self.push_diary(name)
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    print(f'[diary] 일지 갱신 실패({name}): {type(e).__name__} {e}')

    async def _thread(self, p):
        tid = str(p.get('thread_id') or '')
        if not tid.isdigit():
            return None
        th = self.bot.get_channel(int(tid)) or await self.bot.fetch_channel(int(tid))
        if getattr(th, 'archived', False):
            await th.edit(archived=False)
        return th

    async def push_diary(self, name):
        p = self.pets.get(name)
        if not p:
            return
        th = await self._thread(p)
        if th is None:
            return
        today = L.today_str()
        d = DY.day(p, today)
        givers = [q['user_name'] for q in list(self.pets.values()) + list(self.extra_givers.values())
                  if q['user_name'] != name and name in L.given_today(q, today)]
        DY.sync(p, d, today, givers)                         # 일지가 생기기 전에 한 숙제도 채움 (간식 준 사람 포함)
        from pet import raid
        rc = raid._cog
        d['snow'] = rc.users[name]['snow'] if rc and rc.earning() and name in rc.users else None
        embed = DY.build(p, today, d, self.farm_count(name), True, self.bot_icon())
        mid, mdate = (str(p.get('diary_msg') or '') + '::').split(':')[:2]
        if mid.isdigit() and mdate == today:
            try:
                await th.get_partial_message(int(mid)).edit(embed=embed, view=DY.DiaryView())
                return
            except discord.NotFound:
                pass
        m = await th.send(embed=embed, view=DY.DiaryView(), allowed_mentions=discord.AllowedMentions.none())
        p['diary_msg'] = f'{m.id}:{today}'
        self.dirty.add(name)
        if mid.isdigit():                                  # 어제 일지는 지움 (지난 일지 버튼으로 볼 수 있음)
            try:
                await th.get_partial_message(int(mid)).delete()
            except Exception:
                pass

    async def after_events(self, p, events):
        sp = L.pet_title(p, reveal=True)
        used = p.pop('_sp_charm_used', None)
        if used:
            pick, hit = used
            await self.log(p, f'⚗️ {L.SPECIES[pick]} 포션 효과로 ' + ('원하던 몽글이를 만났어요!' if hit else '빌어봤지만… 다른 친구가 찾아왔어요!'))
        if p.pop('_luck_used', False):
            await self.log(p, '🧪 행운 포션이 쓰였어요! (레전더리 이상 20%)')
        gift = p.pop('_gift_used', '')
        if gift:
            await self.log(p, f'🏆 꽁꽁이 토벌 보상 **{L.GIFT_EGG[gift]}**이 쓰였어요!')
        xmas = p.pop('_xmas_hatch', False)
        for kind, v in events:
            if kind == 'stage' and v == 2 and p['species'] == L.HIDDEN:
                await self.log(p, f'✨🐣 알이 깨졌어요… 이건?! **✦ 히든 {sp}**예요!! (2단계 · 빼꼼 아기)')
            elif kind == 'stage' and v == 2:
                await self.log(p, f'🐣 알이 깨졌어요! **{sp}**였어요! (2단계 · 빼꼼 아기)')
            elif kind == 'stage' and v == 3:
                await self.log(p, f'🌱 **3단계 · 아기 {sp}**로 자랐어요!')
            elif kind == 'grade':
                today = L.today_str()
                mine = self.book.setdefault(p['user_name'], [])
                mine.append((p['species'], v, today, p['pet_name'], 0))
                idx = len(mine) - 1
                picked = [k for k in str(p['farm_pets']).split(',') if k]
                if picked and len(picked) < L.FARM_MAX:      # 직접 고른 농장에 빈자리가 있으면 새 친구도 데려옴
                    k = L.farm_key(p['species'], v, p['pet_name'])
                    if k not in picked:
                        p['farm_pets'] = ','.join(picked + [k])
                try:
                    row = await asyncio.to_thread(add_book, p['user_name'], p['species'], v, today, p['pet_name'])
                    mine[idx] = mine[idx][:4] + (row,)
                except Exception as e:
                    print(f'[pet] 도감 저장 실패: {e}')
                star = '🌟' if L.is_top(v) else '🎉'
                gift = L.give_bonus(p, v)
                p['bonus_upto'] = len(self.book[p['user_name']])
                self.touch(p['user_name'])
                self.farm_dirty.add(p['user_name'])
                self.prerender_book(p['user_name'])                  # 📖 도감 미리 그려 두기
                from pet import rank
                rank.request()                                  # 🏆 도감 랭킹 다시 그리기 예약
                if p['species'] in L.XMAS:                      # 🎄 2·3단계는 원래 종처럼 보이다가 여기서 공개
                    star = '🎄✨'
                    await self.log(p, f'🎄 어라…? 몽글이가 반짝이기 시작했어요! **크리스마스 몽글이**로 변신!')
                await self.log(p, f'{star} **{L.GRADE_KO[v]} {L.pet_title(p, reveal=True)}**로 다 자랐어요! 도감에 등록됐어요\n'
                                  f"🎁 다 키운 축하 선물: **{gift}** (보유 {p['point']}P)\n"
                                  f'-# 지금 바로 [🥚 새 알 받기]로 새 알을 받을 수 있어요')

    # ── 버튼 ──
    async def on_button(self, interaction: discord.Interaction, action):
        if not self.ready:
            await interaction.response.send_message('펫 정보를 불러오는 중이에요. 잠시 후 다시 눌러주세요.', ephemeral=True)
            return
        name = self.by_msg.get(interaction.message.id)
        p = self.pets.get(name) if name else None
        if not p:
            await interaction.response.send_message('이 카드의 펫 정보를 찾을 수 없어요.', ephemeral=True)
            return
        today = L.today_str()
        me = self.name_of(interaction.user)
        # 주인 확인은 디스코드 계정 ID 로만 (닉네임은 누구나 바꿀 수 있어서 쓰지 않음)
        owner = str(p['discord_id']).isdigit() and str(p['discord_id']) == str(interaction.user.id)

        if action == 'book':                 # 📖 도감은 내 것만 — 남의 카드에서 눌러도 내 도감이 열림
            mine = p if owner else self.my_pet(interaction.user)
            if not mine:
                await interaction.response.send_message('도감은 내 것만 볼 수 있어요. 아직 내 펫이 없어요!', ephemeral=True)
                return
            await self.send_book(interaction, mine['user_name'], 'basic')
            return

        if action == 'rename':
            if not owner:
                await interaction.response.send_message('주인만 이름 변경권을 쓸 수 있어요.', ephemeral=True)
                return
            await self.rename_menu(interaction, p)
            return

        if action == 'bg':
            if not owner:
                await interaction.response.send_message('주인만 배경을 바꿀 수 있어요.', ephemeral=True)
                return
            from pet.shop import bg_picker
            await bg_picker(interaction, p)
            return

        if action == 'play':   # 예전 카드의 놀아주기 버튼 (카드가 갱신되기 전)
            await interaction.response.send_message('🎾 놀아주기는 이제 포인트로 바뀌었어요! 통화 30분마다 🪙 4P가 쌓여요.', ephemeral=True)
            self.card_dirty.add(p['user_name'])
            return

        if action in ('rice', 'special', 'wash'):
            if not owner:
                text = (f"{p['user_name']}님의 펫이에요. 다른 길드원 펫에게는 🍪 간식을 줄 수 있어요!"
                        if str(p['discord_id']).isdigit() else
                        '이 펫은 아직 디스코드 계정과 연결되지 않았어요. 관리자에게 알려주세요.')
                await interaction.response.send_message(text, ephemeral=True)
                return
            ok, msg, gain, events = L.care(p, action, today)
            if not ok:
                await interaction.response.send_message(msg, ephemeral=True)
                return
            DY.day(p, today)[action] += 1                       # 📔 씻기기는 숙제 · 밥/특식은 오늘의 소식
            if action in ('rice', 'special'):
                DY.news(p, f"{EMOJI[action]} {DONE_TEXT[action]} (+{gain})")
            fast = await self.reply_with_card(interaction, p, today, f'{EMOJI[action]} {DONE_TEXT[action]}! {msg}')
            self.touch(p['user_name'], card=not fast)
            back = msg.split('(다 자라고', 1)
            if len(back) > 1:
                await self.log(p, f"🪙 다 자라고{back[1].rstrip(')')}")
            await self.after_events(p, events)
            return

        if action == 'snack':
            # 부계정으로 간식 횟수를 늘리지 못하게 — 시트 user 탭에 디스코드 ID 가 적힌 계정만
            me = self.sheet_ids.get(interaction.user.id)
            if not me:
                await interaction.response.send_message(
                    '길드원 목록(시트)에 디스코드 계정이 등록된 길드원만 간식을 줄 수 있어요.\n'
                    '-# 등록이 안 되어 있다면 관리자에게 알려주세요.', ephemeral=True)
                return
            giver = self.pets.get(me) or self.extra_givers.setdefault(me, L.normalize({'user_name': me}))
            ok, msg, gain, events, was_sad = L.snack(p, giver, today)
            if not ok:
                await interaction.response.send_message(msg, ephemeral=True)
                return
            DY.day(p, today)['sin'].append(me)                     # 📔 간식 받기 · 주기 — 응답 기다리기 전에 (일지 갱신과 겹쳐 두 번 적히지 않게)
            if me in self.pets:
                DY.day(self.pets[me], today)['sout'].append(p['user_name'])
            left = L.SNACK_GIVE_MAX - len(L.given_today(giver, today))
            fast = await self.reply_with_card(interaction, p, today, f"🍪 {p['user_name']}님의 펫에게 간식을 줬어요! {msg}\n"
                                                                     f"-# 오늘 줄 수 있는 간식 {left}개 남음")
            self.touch(p['user_name'], card=not fast)
            if me in self.pets:
                self.touch(me, card=False)
            if was_sad:
                await self.log(p, f'💖 {me}님의 간식으로 기운을 차렸어요!')
            await self.after_events(p, events)
            return

        if action == 'newegg':
            if not owner:
                await interaction.response.send_message('주인만 새 알을 받을 수 있어요.', ephemeral=True)
                return
            if not L.can_new_egg(p, today):
                await interaction.response.send_message('다 자란 뒤에 새 알을 받을 수 있어요.', ephemeral=True)
                return
            DY.pack(p)                                           # 📔 일지 기록 이어가기
            new = L.new_egg(p['user_name'], p['discord_id'], today, prev=p)
            self.pets[p['user_name']] = new
            await interaction.response.send_message('🥚 새 알을 받았어요! 무엇이 태어날까요?', ephemeral=True)
            self.touch(new['user_name'])
            await self.log(new, f"🥚 **{new['user_name']}**님에게 새 수수께끼 알이 도착했어요! ({new['total_raised'] + 1}번째 알)")

    # ── 📖 도감 (기본 / 🎄 시즌) — 나만 보이는 메시지 아래 버튼으로 바꿔 보기 ──
    def book_counts(self, name):
        book = self.book.get(name, [])
        basic = len({(b[0], b[1]) for b in book if b[0] in L.SPECIES})
        season = len({b[0] for b in book if b[0] in L.XMAS})
        total = sum(len(L.grades_of(sp)) for sp in L.SPECIES)
        return basic, total, season

    def _book_key(self, name, which):
        book = self.book.get(name, [])
        rows = [b for b in book if (b[0] in L.XMAS) == (which == 'season')]
        return tuple(tuple(b[:4]) for b in book), rows

    async def book_png(self, name, which):
        '''도감 그림 — 도감 내용이 그대로면 그려 둔 그림을 바로 씀'''
        key, rows = self._book_key(name, which)
        hit = self.book_cache.get((name, which))
        if hit and hit[0] == key:
            return hit[1]
        last = max((str(b[2]) for b in rows), default='')
        stamp = f'마지막 등록 {last[:4]}/{last[4:6]}/{last[6:8]}' if len(last) == 8 else '아직 등록된 몽글이가 없어요'
        img = await run_heavy(render_season if which == 'season' else render_book, name, list(self.book.get(name, [])), stamp)
        self.book_cache[(name, which)] = (key, img)
        return img

    def prerender_book(self, name):
        '''도감이 바뀌었을 때 미리 그려 둠 (버튼을 누르면 바로 나오게)'''
        async def go():
            try:
                await self.book_png(name, 'basic')
                if any(b[0] in L.XMAS for b in self.book.get(name, [])):
                    await self.book_png(name, 'season')
            except Exception as e:
                print(f'[pet] 도감 미리 그리기 실패({name}): {e}')
        asyncio.create_task(go())

    def book_view(self, name, which):
        basic, total, season = self.book_counts(name)
        v = discord.ui.View(timeout=600)
        show_season = L.SEASON_START <= L.today_str() or season
        for key, label, emoji in (('basic', f'기본 도감 {basic}/{total}', '📖'),
                                  ('season', f'시즌 도감 {season}/{len(L.XMAS)}', '🎄')):
            if key == 'season' and not show_season:
                continue
            b = discord.ui.Button(label=label, emoji=emoji, disabled=key == which,
                                  style=discord.ButtonStyle.primary if key == which else discord.ButtonStyle.secondary)

            async def go(i, key=key):
                await i.response.defer()
                png = await self.book_png(name, key)
                await i.edit_original_response(attachments=[discord.File(io.BytesIO(png), filename=img_name(png, 'book'))],
                                               view=self.book_view(name, key))
            b.callback = go
            v.add_item(b)
        return v if len(v.children) > 1 else None

    async def send_book(self, interaction, name, which):
        kw = {}
        view = self.book_view(name, which)
        if view:
            kw['view'] = view
        hit = self.book_cache.get((name, which))
        if hit and hit[0] == self._book_key(name, which)[0]:   # 그려 둔 그림 → 바로 보냄
            await interaction.response.send_message(
                file=discord.File(io.BytesIO(hit[1]), filename=img_name(hit[1], 'book')), ephemeral=True, **kw)
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        png = await self.book_png(name, which)
        await interaction.followup.send(file=discord.File(io.BytesIO(png), filename=img_name(png, 'book')), ephemeral=True, **kw)

    # ── ✏️ 이름 변경권 — 지금 키우는 몽글이 / 다 키운 몽글이 중 골라서 이름 짓기 ──
    async def rename_menu(self, interaction, p):
        name = p['user_name']
        if p['rename_cnt'] <= 0:
            await interaction.response.send_message(f"이름 변경권이 없어요. 🛒 상점에서 {L.PRICE['rename']}P로 살 수 있어요!", ephemeral=True)
            return
        book = self.book.get(name, [])
        opts = []
        done_now = p['stage'] >= 4 and book         # 다 자란 지금 펫 = 도감 마지막 기록
        if 2 <= p['stage']:
            opts.append(discord.SelectOption(label=f"지금 키우는 {L.pet_title(p)}"[:100], value='cur', emoji='🐣',
                                             description=f"{L.STAGE_NAME[p['stage']]} · 이름: {p['pet_name'] or '없음'}"))
        idxs = list(range(len(book) - (1 if done_now else 0)))
        idxs.sort(key=lambda i: (L._RANK.get(book[i][1], 0), book[i][2]), reverse=True)
        for i in idxs[:25 - len(opts)]:
            sp, gr, dt, nm = book[i][:4]
            label = f"{L.GRADE_KO.get(gr, gr)} {L.sp_name(sp)}" + (f'·{nm}' if nm else '')
            opts.append(discord.SelectOption(label=label[:100], value=f'b{i}', emoji='🏆',
                                             description=f"{dt[4:6]}/{dt[6:8]} 완성" if len(dt) == 8 else None))
        if not opts:
            await interaction.response.send_message('아직 이름을 지을 몽글이가 없어요. 알이 깨지면(2단계부터) 지을 수 있어요!', ephemeral=True)
            return
        sel = discord.ui.Select(placeholder='이름을 지어줄 몽글이를 골라주세요', options=opts)

        async def pick(i):
            v = sel.values[0]
            cur = p['pet_name'] if v == 'cur' else book[int(v[1:])][3]
            await i.response.send_modal(NameModal(self, name, v, cur))
        sel.callback = pick
        view = discord.ui.View(timeout=300)
        view.add_item(sel)
        await interaction.response.send_message(f"✏️ **이름 변경권** {p['rename_cnt']}장 · 지금 키우는 몽글이나 다 키운 몽글이에게 이름을 지어줘요\n"
                                                f"-# 다 키운 몽글이 이름은 농장 이름표와 도감 기록에 남아요", view=view, ephemeral=True)

    async def apply_name(self, interaction, owner, target, new):
        p = self.pets.get(owner)
        if not p or str(p['discord_id']) != str(interaction.user.id):
            await interaction.response.send_message('주인만 이름을 지을 수 있어요.', ephemeral=True)
            return
        new, err = L.check_name(new)
        if not err and p['rename_cnt'] <= 0:
            err = '이름 변경권이 없어요.'
        if err:
            await interaction.response.send_message(err, ephemeral=True)
            return
        book = self.book.get(owner, [])
        done_now = p['stage'] >= 4 and book
        if target == 'cur' and done_now:
            target = f'b{len(book) - 1}'              # 다 자란 지금 펫 → 도감 기록도 같이
            p['pet_name'] = new
        if target == 'cur':
            if p['stage'] < 2:
                await interaction.response.send_message('알이 깨진 뒤에 이름을 지을 수 있어요!', ephemeral=True)
                return
            p['pet_name'] = new
            title = L.pet_title(p)
        else:
            i = int(target[1:])
            if i >= len(book):
                await interaction.response.send_message('그 몽글이 기록을 찾을 수 없어요.', ephemeral=True)
                return
            sp, gr, dt, old, row = (tuple(book[i]) + (0,))[:5]
            await interaction.response.defer(ephemeral=True, thinking=True)
            try:
                row = await asyncio.to_thread(set_book_name, row, (owner, sp, gr, dt, old), new)
            except Exception as e:
                print(f'[pet] 도감 이름 저장 실패: {type(e).__name__} {e}')
                await interaction.followup.send('시트 저장에 실패했어요. 잠시 후 다시 해주세요. (변경권은 그대로예요)', ephemeral=True)
                return
            book[i] = (sp, gr, dt, new, row)
            self.prerender_book(owner)
            L.rename_farm_key(p, L.farm_key(sp, gr, old), L.farm_key(sp, gr, new), book)
            self.farm_dirty.add(owner)
            title = f"{L.GRADE_KO.get(gr, gr)} {L.sp_name(sp)}·{new}"
        p['rename_cnt'] -= 1
        self.touch(owner)
        text = f"✏️ 이제 **{title}**예요! (남은 이름 변경권 {p['rename_cnt']}장)"
        if interaction.response.is_done():
            await interaction.followup.send(text, ephemeral=True)
        else:
            await interaction.response.send_message(text, ephemeral=True)
        await self.log(p, f'✏️ 이름을 지어줬어요! **{title}**')

    # ── /알지급 ──
    @app_commands.command(name='몽글이최신데이터', description='(길마/서마) 몽글이 카드·버튼·일지를 지금 데이터로 다시 그림 (닉네임 비우면 전체)')
    @app_commands.describe(닉네임='다시 그릴 길드원 (비우면 전체)')
    @app_commands.guild_only()
    async def refresh_pet(self, interaction: discord.Interaction, 닉네임: str = ''):
        if not (has_role(interaction, '길마') or has_role(interaction, '서마')):
            await interaction.response.send_message('길마/서마만 사용 가능합니다!', ephemeral=True)
            return
        if not self.ready:
            await interaction.response.send_message('펫 정보를 불러오는 중이에요. 잠시 후 다시 해주세요.', ephemeral=True)
            return
        name = 닉네임.strip()
        if name:
            if name not in self.pets:
                await interaction.response.send_message(f'**{name}** 님의 몽글이를 찾을 수 없어요.', ephemeral=True)
                return
            names = [name]
        else:
            names = list(self.pets)
        self.card_urgent |= set(names)
        self.diary_dirty |= set(names)
        self.card_kick.set()
        sec = max(3, len(names))
        await interaction.response.send_message(
            f"🔄 {'**' + name + '** 님' if name else f'전체 **{len(names)}명**'}의 카드·버튼·일지를 다시 그려요\n"
            f"-# 약 {sec}초 안에 반영돼요", ephemeral=True)

    @refresh_pet.autocomplete('닉네임')
    async def _refresh_ac(self, interaction: discord.Interaction, current: str):
        return [app_commands.Choice(name=n, value=n) for n in sorted(self.pets) if current in n][:25]

    @app_commands.command(name='알지급', description='(길마/서마) 알이 없는 길드원에게 마커농장 알 카드 지급')
    @app_commands.guild_only()
    async def give_eggs(self, interaction: discord.Interaction):
        if not (has_role(interaction, '길마') or has_role(interaction, '서마')):
            await interaction.response.send_message('길마/서마만 사용 가능합니다!', ephemeral=True)
            return
        if not self.ready:
            await interaction.response.send_message('펫 정보를 불러오는 중이에요. 잠시 후 다시 해주세요.', ephemeral=True)
            return
        ch = interaction.guild.get_channel(FARM_CHANNEL_ID)
        if ch is None:
            await interaction.response.send_message('마커농장 채널을 찾을 수 없어요.', ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        users = await self._load_ids()
        roster = []
        for r in users:
            r = r + ['', '', '', '']
            if r[0].strip() and r[2].strip() != '탈퇴':
                roster.append((r[0].strip(), str(r[3]).strip()))
        today = L.today_str()
        made, skipped, fails = [], 0, []
        for name, did in roster:
            p = self.pets.get(name)
            if p and str(p['msg_id']).isdigit():
                try:
                    await ch.fetch_message(int(p['msg_id']))
                    skipped += 1
                    continue
                except discord.NotFound:
                    pass   # 카드가 지워졌으면 지금 상태 그대로 다시 올림
            if not did.isdigit():
                m = discord.utils.find(lambda x: name in (x.display_name, x.nick, x.name), interaction.guild.members)
                did = str(m.id) if m else ''
            if p is None:
                p = L.new_egg(name, did, today)
                self.pets[name] = p
                fresh = True
            else:
                p['discord_id'] = p['discord_id'] or did
                fresh = False
            try:
                png = await run_heavy(render_card, dict(p), today)
                msg = await ch.send(file=discord.File(io.BytesIO(png), filename=img_name(png, 'pet')), view=PetView(p, today))
                th = await msg.create_thread(name=f'{name}님의 펫 일지', auto_archive_duration=10080)
                p['msg_id'], p['thread_id'] = str(msg.id), str(th.id)
                self.by_msg[msg.id] = name
                if did.isdigit():
                    self.ids[int(did)] = name
                DY.pack(p)
                await asyncio.to_thread(save_pet, {f: p.get(f, '') for f in L.FIELDS}, self.row_of)
                await self.log(p, f'🥚 **{name}**님에게 수수께끼 알이 도착했어요! 무엇이 태어날까요?' if fresh
                               else f'📌 **{name}**님의 펫 카드를 다시 걸었어요')
                made.append(name)
            except Exception as e:
                fails.append(f'{name}({type(e).__name__})')
                print(f'[pet] 알 지급 실패({name}): {e}')
        text = f'🥚 알 카드 {len(made)}개를 올렸어요' + (f' · 이미 있는 {skipped}명은 건너뜀' if skipped else '')
        if made:
            text += '\n' + ', '.join(made)
        if fails:
            text += '\n⚠️ 실패: ' + ', '.join(fails)
        await interaction.followup.send(text[:1900], ephemeral=True)


    # ── /농장설치 ──
    @app_commands.command(name='농장설치', description='(길마/서마) 지금 채널에 길드원별 몽글이 농장을 올림 (이미 있는 농장은 건너뜀)')
    @app_commands.guild_only()
    async def farm_install(self, interaction: discord.Interaction):
        if not (has_role(interaction, '길마') or has_role(interaction, '서마')):
            await interaction.response.send_message('길마/서마만 사용 가능합니다!', ephemeral=True)
            return
        if not self.ready:
            await interaction.response.send_message('펫 정보를 불러오는 중이에요. 잠시 후 다시 해주세요.', ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        ch = interaction.channel
        cur = self.farm_channel()
        moved = cur is None or cur.id != ch.id
        set_setting(interaction.guild.id, '_farm_ch', ch.id)
        made, skipped = [], 0
        for name, p in list(self.pets.items()):
            if not moved and str(p['farm_msg']).isdigit():
                try:
                    await ch.fetch_message(int(p['farm_msg']))
                    skipped += 1
                    continue
                except discord.NotFound:
                    pass
            try:
                png = await self.farm_png(name)
                msg = await ch.send(file=discord.File(io.BytesIO(png), filename='farm.jpg'), view=FarmView(p['likes']))
                self.by_farm = {k: v for k, v in self.by_farm.items() if v != name}
                p['farm_msg'] = str(msg.id)
                self.by_farm[msg.id] = name
                self.touch(name, card=False)
                made.append(name)
            except Exception as e:
                print(f'[pet] 농장 올리기 실패({name}): {type(e).__name__} {e}')
        text = f'🏡 농장 {len(made)}개를 올렸어요' + (f' · 이미 있는 {skipped}개는 건너뜀' if skipped else '')
        await interaction.followup.send(text, ephemeral=True)


async def setup(bot):
    await bot.add_cog(Pet(bot))
