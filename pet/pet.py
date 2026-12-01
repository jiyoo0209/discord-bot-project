'''
* 마커 몽글이 (마커농장) — 길드원마다 펫 카드 1장 + 버튼 + 펫별 일지 스레드
*   /알지급 : (길마/서마) 길드원 목록에서 아직 알이 없는 멤버에게 알 카드를 농장 채널에 순서대로 올림
*   버튼   : [🍚 밥] [🍖 특식] [🎾 놀아주기] [🫧 씻기기] (주인만) · [🍪 간식 주기] (다른 길드원, 하루 3번) · [📖 도감]
*            다 자라면 바로 [🥚 새 알 받기]
*   먹이   : 밥 = 그날 첫 길퀘 체크 · 특식 = 점령 참여 · 놀아주기 = 통화 30분마다(하루 6개) · 씻기기 = 하루 1번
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
from pet.store import load_pets, save_pet, load_book, add_book
from pet.render import render_card, render_book
from util.memory import run_heavy

FARM_CHANNEL_ID = 1576887599459733604     # 마커농장 채널
VOICE_TICK = 5                             # 통화 확인 주기 (분)
_cog = None

EMOJI = {'rice': '🍚', 'special': '🍖', 'play': '🎾', 'wash': '🫧', 'snack': '🍪'}
DONE_TEXT = {'rice': '밥을 줬어요', 'special': '특식을 줬어요', 'play': '놀아줬어요', 'wash': '씻겨줬어요'}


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
            return
        n = (lambda k: p[k]) if p is not None else (lambda k: 1)
        wash_ok = True if p is None else L.can_wash(p, today)
        self.add_item(PetButton('rice', f'밥 {n("rice")}' if p else '밥', '🍚', disabled=not n('rice'), row=0))
        self.add_item(PetButton('special', f'특식 {n("special")}' if p else '특식', '🍖', disabled=not n('special'), row=0))
        self.add_item(PetButton('play', f'놀아주기 {n("play")}' if p else '놀아주기', '🎾', disabled=not n('play'), row=0))
        self.add_item(PetButton('wash', '씻기기', '🫧', disabled=not wash_ok, row=0))
        self.add_item(PetButton('snack', '간식 주기', '🍪', row=1))
        self.add_item(PetButton('book', '도감', '📖', discord.ButtonStyle.primary, row=1))
        if p is None:
            self.add_item(PetButton('newegg', '새 알 받기', '🥚', discord.ButtonStyle.success, row=1))


class Pet(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.pets, self.row_of, self.book = {}, {}, {}
        self.by_msg = {}            # 메시지 ID → 닉네임
        self.ids = {}               # 디스코드 ID → 닉네임 (시트 user 탭 + 펫에 연결된 계정)
        self.sheet_ids = {}         # 디스코드 ID → 닉네임 (시트 user 탭 discord_id 에 적힌 것만)
        self.extra_givers = {}      # 펫이 없는 사람이 준 간식 기록 (메모리)
        self.dirty, self.card_dirty = set(), set()
        self.ready = False
        self.last_day = None

    async def cog_load(self):
        global _cog
        _cog = self
        self.bot.add_view(PetView())
        asyncio.create_task(self._load())

    async def cog_unload(self):
        global _cog
        _cog = None
        for t in (self.flush, self.voice_tick):
            t.cancel()

    async def _load(self):
        try:
            self.pets, self.row_of = await asyncio.to_thread(load_pets)
            self.book = await asyncio.to_thread(load_book)
            await self._load_ids()
            self.by_msg = {int(p['msg_id']): n for n, p in self.pets.items() if str(p['msg_id']).isdigit()}
            self.ready = True
            self.last_day = L.today_str()
            print(f'[pet] 펫 {len(self.pets)}마리 · 도감 {sum(len(v) for v in self.book.values())}건 불러옴')
        except Exception as e:
            print(f'[pet] 불러오기 실패: {type(e).__name__} {e}')
            return
        self.flush.start()
        self.voice_tick.start()

    async def _load_ids(self):
        users = (await asyncio.to_thread(get_dashboard_records))[0]
        ids = {}
        for r in users:
            r = r + ['', '', '', '']
            if r[0].strip() and str(r[3]).strip().isdigit():
                ids[int(str(r[3]).strip())] = r[0].strip()
        self.sheet_ids = dict(ids)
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
        if card:
            self.card_dirty.add(name)

    # ── 저장 · 카드 갱신 (3초마다 모아서) ──
    @tasks.loop(seconds=3)
    async def flush(self):
        today = L.today_str()
        if today != self.last_day:           # 날이 바뀌면 씻기기·간식·새 알 버튼 상태가 바뀌므로 카드 전체 갱신
            self.last_day = today
            self.card_dirty |= set(self.pets)
        for name in list(self.dirty):
            self.dirty.discard(name)
            p = self.pets.get(name)
            if p:
                try:
                    await asyncio.to_thread(save_pet, dict(p), self.row_of)
                except Exception as e:
                    print(f'[pet] 저장 실패({name}): {e}')
                    self.dirty.add(name)
                    break
        if not self.card_dirty:
            return
        ch = self.bot.get_channel(FARM_CHANNEL_ID)
        if ch is None:
            return
        for name in list(self.card_dirty)[:6]:   # 한 번에 6장까지 (나머지는 다음 차례)
            self.card_dirty.discard(name)
            p = self.pets.get(name)
            if not p or not str(p['msg_id']).isdigit():
                continue
            try:
                png = await run_heavy(render_card, dict(p), today)
                await ch.get_partial_message(int(p['msg_id'])).edit(
                    attachments=[discord.File(io.BytesIO(png), filename='pet.png')], view=PetView(p, today))
            except discord.NotFound:
                print(f'[pet] {name} 카드 메시지가 없어요 — /알지급 으로 다시 올릴 수 있어요')
                p['msg_id'] = ''
                self.by_msg = {k: v for k, v in self.by_msg.items() if v != name}
                self.dirty.add(name)
            except Exception as e:
                print(f'[pet] 카드 갱신 실패({name}): {type(e).__name__} {e}')

    @flush.before_loop
    async def _wait1(self):
        await self.bot.wait_until_ready()

    # ── 통화 → 놀아주기 ──
    @tasks.loop(minutes=VOICE_TICK)
    async def voice_tick(self):
        today = L.today_str()
        self.ensure_buddies(today)
        for g in self.bot.guilds:
            for vc in g.voice_channels:
                if g.afk_channel and vc.id == g.afk_channel.id:
                    continue
                here = {m.id for m in vc.members if not m.bot}
                for m in vc.members:
                    if m.bot:
                        continue
                    name = self.name_of(m)
                    p = self.pets.get(name) if name else None
                    if not p:
                        continue
                    bud = self.pets.get(p['buddy']) if p['buddy_date'] == today else None
                    with_buddy = bool(bud) and str(bud['discord_id']).isdigit() and int(bud['discord_id']) in here
                    got = L.add_voice_minutes(p, VOICE_TICK * (L.BUDDY_BOOST if with_buddy else 1), today)
                    if got:
                        self.touch(name)
                        mins = L.PLAY_MIN // L.BUDDY_BOOST
                        text = (f'🎾 깐부랑 같이 있어서 {mins}분만에 놀아주기를 얻었어요! ' if with_buddy
                                else f'🎾 통화 {L.PLAY_MIN}분! 놀아주기를 얻었어요 ')
                        text += f'(오늘 {p["play_given"]} / {L.PLAY_DAY_MAX})'
                        if p['play_given'] >= L.PLAY_DAY_MAX:
                            text += '\n-# 오늘 놀아주기를 다 모았어요!'
                        await self.log(p, text)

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
        '''당첨 보상: 밥 1개 (보관 한도를 넘어도 받음)'''
        p = self.pets.get(name)
        if not p:
            return ''
        p['rice'] += 1
        got = '밥 1개'
        self.touch(name)
        await self.log(p, f'🎉 깜짝 이벤트 「{title}」 당첨! 🍚 {got}를 받았어요')
        return got

    # ── 길드 활동 → 먹이 ──
    def grant(self, kind, names):
        if not self.ready:
            return
        today = L.today_str()

        async def run():
            for n in names:
                p = self.pets.get(str(n).strip())
                if not p:
                    continue
                if kind == 'rice' and L.grant_rice(p, today):
                    self.touch(p['user_name'])
                    await self.log(p, '🍚 길퀘 체크! 밥 1개가 생겼어요')
                elif kind == 'special' and L.grant_special(p):
                    self.touch(p['user_name'])
                    await self.log(p, '🍖 점령 참여! 특식 1개가 생겼어요')
        asyncio.create_task(run())

    # ── 스레드 일지 ──
    async def log(self, p, text):
        tid = str(p.get('thread_id') or '')
        if not tid.isdigit():
            return
        try:
            th = self.bot.get_channel(int(tid)) or await self.bot.fetch_channel(int(tid))
            if getattr(th, 'archived', False):
                await th.edit(archived=False)
            now = datetime.now(KST).strftime('%m/%d %H:%M')
            await th.send(f'-# {now}\n{text}', allowed_mentions=discord.AllowedMentions.none())
        except Exception as e:
            print(f'[pet] 일지 기록 실패({p["user_name"]}): {type(e).__name__} {e}')

    async def after_events(self, p, events):
        sp = L.species_ko(p, reveal=True)
        for kind, v in events:
            if kind == 'stage' and v == 2 and p['species'] == L.HIDDEN:
                await self.log(p, f'✨🐣 알이 깨졌어요… 이건?! **✦ 히든 {sp}**예요!! (2단계 · 빼꼼 아기)')
            elif kind == 'stage' and v == 2:
                await self.log(p, f'🐣 알이 깨졌어요! **{sp}**였어요! (2단계 · 빼꼼 아기)')
            elif kind == 'stage' and v == 3:
                await self.log(p, f'🌱 **3단계 · 아기 {sp}**로 자랐어요!')
            elif kind == 'grade':
                today = L.today_str()
                self.book.setdefault(p['user_name'], []).append((p['species'], v, today))
                try:
                    await asyncio.to_thread(add_book, p['user_name'], p['species'], v, today)
                except Exception as e:
                    print(f'[pet] 도감 저장 실패: {e}')
                star = '🌟' if L.is_top(v) else '🎉'
                gift = L.give_bonus(p, v)
                p['bonus_upto'] = len(self.book[p['user_name']])
                self.touch(p['user_name'])
                await self.log(p, f'{star} **{L.GRADE_KO[v]} {sp}**로 다 자랐어요! 도감에 등록됐어요\n'
                                  f'🎁 다 키운 축하 선물: **{gift}**\n'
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

        if action == 'book':
            await interaction.response.defer(ephemeral=True, thinking=True)
            stamp = datetime.now(KST).strftime('%Y/%m/%d %H:%M')
            png = await run_heavy(render_book, p['user_name'], list(self.book.get(p['user_name'], [])), stamp)
            await interaction.followup.send(file=discord.File(io.BytesIO(png), filename='book.png'), ephemeral=True)
            return

        if action in ('rice', 'special', 'play', 'wash'):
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
            await interaction.response.send_message(f'{EMOJI[action]} {DONE_TEXT[action]}! {msg}', ephemeral=True)
            self.touch(p['user_name'])
            await self.log(p, f"{EMOJI[action]} **{p['user_name']}**님이 {DONE_TEXT[action]} (+{gain})")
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
            left = L.SNACK_GIVE_MAX - len(L.given_today(giver, today))
            await interaction.response.send_message(f"🍪 {p['user_name']}님의 펫에게 간식을 줬어요! {msg}\n"
                                                    f"-# 오늘 줄 수 있는 간식 {left}개 남음", ephemeral=True)
            self.touch(p['user_name'])
            if me in self.pets:
                self.touch(me, card=False)
            await self.log(p, f"🍪 **{me}**님이 간식을 줬어요 (+{gain})" + ('\n💖 기운을 차렸어요!' if was_sad else ''))
            await self.after_events(p, events)
            return

        if action == 'newegg':
            if not owner:
                await interaction.response.send_message('주인만 새 알을 받을 수 있어요.', ephemeral=True)
                return
            if not L.can_new_egg(p, today):
                await interaction.response.send_message('다 자란 뒤에 새 알을 받을 수 있어요.', ephemeral=True)
                return
            new = L.new_egg(p['user_name'], p['discord_id'], today, prev=p)
            self.pets[p['user_name']] = new
            await interaction.response.send_message('🥚 새 알을 받았어요! 무엇이 태어날까요?', ephemeral=True)
            self.touch(new['user_name'])
            await self.log(new, f"🥚 **{new['user_name']}**님에게 새 수수께끼 알이 도착했어요! ({new['total_raised'] + 1}번째 알)")

    # ── /알지급 ──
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
                msg = await ch.send(file=discord.File(io.BytesIO(png), filename='pet.png'), view=PetView(p, today))
                th = await msg.create_thread(name=f'{name}님의 펫 일지', auto_archive_duration=10080)
                p['msg_id'], p['thread_id'] = str(msg.id), str(th.id)
                self.by_msg[msg.id] = name
                if did.isdigit():
                    self.ids[int(did)] = name
                await asyncio.to_thread(save_pet, dict(p), self.row_of)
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


    # ─────────────────────────────────────────────────────────────
    # ⚠️ 임시 치트 명령어 — 이전에 다 키운 사람들 축하 선물 지급용. 다 쓰면 이 블록 통째로 삭제
    @app_commands.command(name='밥지급', description='(임시·길마/서마) 길드원 펫에게 먹이 지급')
    @app_commands.describe(닉네임='받을 길드원', 종류='줄 먹이', 개수='1~10개')
    @app_commands.choices(종류=[app_commands.Choice(name='🍚 밥', value='rice'),
                              app_commands.Choice(name='🍖 특식', value='special'),
                              app_commands.Choice(name='🎾 놀아주기', value='play')])
    @app_commands.guild_only()
    async def cheat_feed(self, interaction: discord.Interaction, 닉네임: str,
                         종류: app_commands.Choice[str], 개수: app_commands.Range[int, 1, 10] = 1):
        if not (has_role(interaction, '길마') or has_role(interaction, '서마')):
            await interaction.response.send_message('길마/서마만 사용 가능합니다!', ephemeral=True)
            return
        p = self.pets.get(닉네임.strip())
        if not p:
            await interaction.response.send_message(f'{닉네임}님의 펫을 찾을 수 없어요.', ephemeral=True)
            return
        p[종류.value] += 개수                     # 보관 한도와 상관없이
        self.touch(p['user_name'])
        await interaction.response.send_message(
            f"{p['user_name']}님 펫에게 {종류.name} {개수}개를 줬어요. (지금 {종류.name} {p[종류.value]}개)", ephemeral=True)
        await self.log(p, f'🎁 관리자 선물! **{종류.name} {개수}개**를 받았어요')

    @cheat_feed.autocomplete('닉네임')
    async def _cheat_names(self, interaction: discord.Interaction, current: str):
        names = sorted(n for n in self.pets if current.strip() in n)
        return [app_commands.Choice(name=n, value=n) for n in names[:25]]
    # ⚠️ 임시 치트 명령어 끝
    # ─────────────────────────────────────────────────────────────


async def setup(bot):
    await bot.add_cog(Pet(bot))
