'''
* 몽글이 깜짝 이벤트 — 지정 채널에 하루 5번(점심 12:00~15:00 1번 · 저녁 17:00~20:30 2번 · 밤 21:00~24:00 2번, 시각은 랜덤) 이벤트 카드가 등장
*   종류 (랜덤): ⚡ 선착순 (버튼 먼저 누른 순) · 🥤 야바위 (컵 3개 중 정답, 틀려도 무한 재도전)
*               ✊ 가위바위보 (몽글이를 이기면 당첨, 비기거나 져도 무한 재도전)
*   당첨 인원 3~10명 랜덤 · 다 차면 즉시 종료 · 최대 30분 · 끝나면 이벤트 메시지는 지움 (채널이 지저분해지지 않게)
*   보상: 🪙 몽글 포인트 (logic.POINT['event']) — 펫 일지에 기록
*   참여: 시트 user 탭에 디스코드 ID 가 등록되어 있고 몽글이를 키우는 길드원만 · 한 이벤트에 1번만 당첨
* + /깜짝이벤트 [종류] : (길마/서마) 지금 바로 하나 올리기 (테스트용)
'''
import io
import time
import random
from datetime import datetime, timedelta

import discord
from discord import app_commands
from discord.ext import commands, tasks

from roleSetting.roleSetting import has_role
from util.dates import KST
from util.memory import run_heavy
from pet import pet as P
from pet import logic as L
from pet.event_render import render_event, TITLES

EVENT_CHANNEL_ID = 1414434694308696175
# (시작시, 분, 끝시, 분, 횟수) — 점심 1번 · 저녁 2번 · 밤 2번 → 하루 5번 (KST)
WINDOWS = [(12, 0, 15, 0, 1), (17, 0, 20, 30, 2), (21, 0, 24, 0, 2)]
LIMIT_MIN = 30
NEED_MIN, NEED_MAX = 3, 10
KINDS = ['rush', 'cup', 'rps']
RPS = ['가위', '바위', '보']
RPS_EMOJI = ['✌️', '✊', '✋']
ACCENT = {'rush': 0xFFBE5A, 'cup': 0x7CCDF7, 'rps': 0xF08CB4}
_cog = None


class Ev:
    def __init__(self, kind, need, end_ts, file_name):
        self.kind, self.need, self.end_ts, self.file_name = kind, need, end_ts, file_name
        self.winners = []        # 닉네임 (순서)
        self.ids = set()         # 당첨된 디스코드 ID
        self.tries = 0
        self.closed = False
        self.reason = ''


class EvButton(discord.ui.Button):
    def __init__(self, cid, label, emoji=None, style=discord.ButtonStyle.secondary, disabled=False):
        super().__init__(label=label, emoji=emoji, style=style, custom_id=cid, disabled=disabled)

    async def callback(self, interaction: discord.Interaction):
        if _cog is None:
            await interaction.response.send_message('잠시 후 다시 눌러주세요.', ephemeral=True)
            return
        await _cog.on_press(interaction, self.custom_id)


class EventCard(discord.ui.LayoutView):
    def __init__(self, kind='rush', ev=None):
        super().__init__(timeout=None)
        done = ev is not None and ev.closed
        items = []
        if ev is not None:
            items.append(discord.ui.MediaGallery(discord.MediaGalleryItem(f'attachment://{ev.file_name}')))
            items.append(discord.ui.TextDisplay(status_text(ev)))
            items.append(discord.ui.Separator())
        row = discord.ui.ActionRow()
        if kind == 'rush':
            row.add_item(EvButton('ev:rush', '간식 받기!', '🍪', discord.ButtonStyle.success, disabled=done))
        elif kind == 'cup':
            for i in range(3):
                row.add_item(EvButton(f'ev:cup:{i}', f'{i + 1}번 컵', '🥤', disabled=done))
        else:
            for i in range(3):
                row.add_item(EvButton(f'ev:rps:{i}', RPS[i], RPS_EMOJI[i], disabled=done))
        items.append(row)
        self.add_item(discord.ui.Container(*items, accent_colour=discord.Colour(ACCENT[kind])))


def status_text(ev):
    title = TITLES[ev.kind][0]
    if ev.closed:
        head = f'### 🔒 「{title}」 종료 · {ev.reason}'
    else:
        head = f'### 🎉 깜짝 이벤트! 「{title}」'
    seats = '🟡' * len(ev.winners) + '⚪' * (ev.need - len(ev.winners))
    lines = [head, f'{seats}  **{len(ev.winners)} / {ev.need}명**']
    if not ev.closed:
        lines.append(f'⏰ <t:{int(ev.end_ts)}:R> 마감 · 당첨 보상: 🪙 {L.POINT["event"]}P')
    if ev.winners:
        lines.append('🏆 당첨: ' + ', '.join(f'**{n}**' for n in ev.winners))
    elif ev.closed:
        lines.append('아무도 당첨되지 않았어요…')
    return '\n'.join(lines)


def plan_for(today):
    '''오늘의 이벤트 시각·종류·인원 — 날짜로 정해서 재시작해도 같음'''
    rnd = random.Random(f'mongle-event-{today}')
    base = datetime.strptime(today, '%Y%m%d').replace(tzinfo=KST)
    out = []
    for (h1, m1, h2, m2, n) in WINDOWS:
        a, b = h1 * 60 + m1, h2 * 60 + m2 - LIMIT_MIN
        while True:   # 같은 시간대 2번이 겹치지 않게 (앞 이벤트가 끝나고 10분 뒤부터)
            mins = sorted(rnd.randint(a, b) for _ in range(n))
            if all(y - x >= LIMIT_MIN + 10 for x, y in zip(mins, mins[1:])):
                break
        for m in mins:
            out.append((len(out), base + timedelta(minutes=m), rnd.choice(KINDS), rnd.randint(NEED_MIN, NEED_MAX)))
    return out


class MongleEvent(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.active = {}        # message id → Ev
        self.done_keys = set()  # 오늘 올린 이벤트 'YYYYMMDD-i'

    async def cog_load(self):
        global _cog
        _cog = self
        for k in KINDS:
            self.bot.add_view(EventCard(k))
        self.tick.start()

    async def cog_unload(self):
        global _cog
        _cog = None
        self.tick.cancel()

    # ── 일정 ──
    @tasks.loop(seconds=30)
    async def tick(self):
        now = datetime.now(KST)
        for mid, ev in list(self.active.items()):    # 시간 끝난 이벤트 닫기
            if not ev.closed and time.time() >= ev.end_ts:
                await self.close(mid, '시간 종료')
        today = now.strftime('%Y%m%d')
        for i, at, kind, need in plan_for(today):
            key = f'{today}-{i}'
            if key in self.done_keys or not (at <= now < at + timedelta(minutes=5)):
                continue
            self.done_keys.add(key)
            ch = self.bot.get_channel(EVENT_CHANNEL_ID)
            if ch is None or await self._already_posted(ch, key):
                continue
            await self.post(ch, kind, need, key)

    @tick.before_loop
    async def _ready(self):
        await self.bot.wait_until_ready()
        await self._clean_orphans()

    async def _clean_orphans(self):
        '''재시작 전에 올라가 있던 이벤트 카드 지우기 (재시작하면 진행 상태를 잃어서 더 못 씀)'''
        ch = self.bot.get_channel(EVENT_CHANNEL_ID)
        if ch is None:
            return
        try:
            async for m in ch.history(limit=50):
                if m.author.id == self.bot.user.id and any(a.filename.startswith('event_') for a in m.attachments):
                    await m.delete()
        except Exception as e:
            print(f'[event] 남은 카드 정리 실패: {e}')

    async def _delete(self, mid):
        try:
            await self.bot.get_channel(EVENT_CHANNEL_ID).get_partial_message(mid).delete()
        except Exception as e:
            print(f'[event] 메시지 삭제 실패: {e}')

    async def _already_posted(self, ch, key):
        '''재시작 직후 같은 이벤트를 두 번 올리지 않게 — 최근 메시지의 첨부 이름으로 확인'''
        try:
            async for m in ch.history(limit=30):
                if m.author.id == self.bot.user.id and any(a.filename == f'event_{key}.png' for a in m.attachments):
                    return True
        except Exception:
            pass
        return False

    async def post(self, ch, kind, need, key):
        file_name = f'event_{key}.png'
        png = await run_heavy(render_event, kind, need, abs(hash(key)) % 1000)
        ev = Ev(kind, need, time.time() + LIMIT_MIN * 60, file_name)
        msg = await ch.send(view=EventCard(kind, ev), file=discord.File(io.BytesIO(png), filename=file_name))
        self.active[msg.id] = ev
        print(f'[event] {key} {kind} {need}명')
        return msg

    async def close(self, mid, reason, interaction=None):
        ev = self.active.get(mid)
        if not ev or ev.closed:
            return
        ev.closed, ev.reason = True, reason
        self.active.pop(mid, None)
        await self._delete(mid)

    # ── 버튼 ──
    async def on_press(self, interaction: discord.Interaction, cid):
        ev = self.active.get(interaction.message.id)
        if ev is None or ev.closed:
            await interaction.response.send_message('이미 끝난 이벤트예요. 다음 깜짝 이벤트를 기다려주세요!', ephemeral=True)
            return
        pc = P._cog
        name = pc.sheet_ids.get(interaction.user.id) if pc else None
        if not name or name not in pc.pets:
            await interaction.response.send_message('몽글이를 키우는 길드원만 참여할 수 있어요.\n'
                                                    '-# 길드원 목록(시트)에 디스코드 계정이 등록되어 있어야 해요.', ephemeral=True)
            return
        if interaction.user.id in ev.ids:
            await interaction.response.send_message('이미 당첨됐어요! 다른 길드원에게 기회를 양보해요 😊', ephemeral=True)
            return

        win, msg = False, ''
        if cid == 'ev:rush':
            win = True
        elif cid.startswith('ev:cup:'):
            pick, ans = int(cid[-1]), random.randrange(3)
            win = pick == ans
            if not win:
                msg = f'🥤 꽝! 간식은 **{ans + 1}번 컵**에 있었어요. 컵을 다시 섞었어요 — 또 도전!'
        elif cid.startswith('ev:rps:'):
            me, bot_ = int(cid[-1]), random.randrange(3)
            # 0 가위 · 1 바위 · 2 보 → 이기는 쪽: (내 것 - 상대 것) % 3 == 1
            r = (me - bot_) % 3
            win = r == 1
            if not win:
                msg = (f'{RPS_EMOJI[bot_]} 몽글이는 **{RPS[bot_]}**! ' + ('비겼어요' if r == 0 else '졌어요') + ' — 다시 도전!')
        if not win:
            ev.tries += 1
            await interaction.response.send_message(msg, ephemeral=True)
            return

        ev.ids.add(interaction.user.id)
        ev.winners.append(name)
        full = len(ev.winners) >= ev.need
        if full:
            ev.closed, ev.reason = True, '선착순 마감'
        await interaction.response.edit_message(view=EventCard(ev.kind, ev))
        got = await pc.reward(name, TITLES[ev.kind][0])
        try:
            await interaction.followup.send(f'🎉 당첨! **{name}**님 🪙 {got} 획득!\n-# 펫 일지에 기록됐어요',
                                            ephemeral=True)
        except Exception:
            pass
        if full:
            self.active.pop(interaction.message.id, None)
            await self._delete(interaction.message.id)

    # ── 수동 ──
    @app_commands.command(name='깜짝이벤트', description='(길마/서마) 몽글이 깜짝 이벤트를 지금 바로 올리기')
    @app_commands.describe(종류='비우면 랜덤', 인원='비우면 3~10 랜덤')
    @app_commands.choices(종류=[app_commands.Choice(name='선착순', value='rush'),
                              app_commands.Choice(name='야바위', value='cup'),
                              app_commands.Choice(name='가위바위보', value='rps')])
    @app_commands.guild_only()
    async def manual(self, interaction: discord.Interaction, 종류: app_commands.Choice[str] = None,
                     인원: app_commands.Range[int, 1, 30] = None):
        if not (has_role(interaction, '길마') or has_role(interaction, '서마')):
            await interaction.response.send_message('길마/서마만 사용 가능합니다!', ephemeral=True)
            return
        ch = interaction.guild.get_channel(EVENT_CHANNEL_ID)
        if ch is None:
            await interaction.response.send_message('이벤트 채널을 찾을 수 없어요.', ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        kind = 종류.value if 종류 else random.choice(KINDS)
        need = 인원 or random.randint(NEED_MIN, NEED_MAX)
        key = datetime.now(KST).strftime('%Y%m%d-m%H%M%S')
        msg = await self.post(ch, kind, need, key)
        await interaction.followup.send(f'깜짝 이벤트를 올렸어요 → {msg.jump_url}', ephemeral=True)


async def setup(bot):
    await bot.add_cog(MongleEvent(bot))
