'''
* 마커 몽글이 — 🛒 상점 (몽글 포인트로 구매)
*   /상점설치 : (길마/서마) 지금 채널에 상점 메시지(버튼)를 올림 — 재시작해도 버튼 유지
*   상품     : 🍚 밥 · 🍖 특식 (내 펫 먹이 칸으로) · ✏️ 이름 변경권 (지금 펫에 「종·이름」) · 🖼️ 카드 배경 (영구 소장, 자유 교체)
*   가격·포인트 규칙은 pet/logic.py (POINT · PRICE · BACKGROUNDS), 배경 그림은 pet/backgrounds/{키}.png
'''
import io

import discord
from discord import app_commands
from discord.ext import commands

from roleSetting.roleSetting import has_role
from pet import logic as L
from pet import pet as P
from pet.render import render_card, bg_path
from util.memory import run_heavy


def _bg_list():
    '''그림 파일이 실제로 있는 배경만'''
    return [(k, v) for k, v in L.BACKGROUNDS.items() if bg_path(k)]


async def _mine(interaction):
    '''상점 버튼 공통 — (펫 cog, 내 펫) 또는 안내 후 (None, None)'''
    pc = P._cog
    if pc is None or not pc.ready:
        await interaction.response.send_message('펫 정보를 불러오는 중이에요. 잠시 후 다시 눌러주세요.', ephemeral=True)
        return None, None
    p = pc.my_pet(interaction.user)
    if not p:
        await interaction.response.send_message('아직 내 펫이 없어요. 관리자에게 알 지급을 부탁해 주세요!', ephemeral=True)
        return None, None
    return pc, p


def shop_embed():
    bgs = _bg_list()
    e = discord.Embed(title='🛒 몽글이 상점',
                      description='길드 활동으로 모은 🪙 **몽글 포인트**로 살 수 있어요!\n-# 1P = 경험치 1 · 버튼을 누르면 나만 보이게 처리돼요',
                      color=0x3fb8f3)
    e.add_field(name='🪙 포인트 모으기',
                value=(f"그날 첫 길퀘 체크 **{L.POINT['check']}P** · 점령 참여 **{L.POINT['capture']}P**\n"
                       f"통화 {L.PLAY_MIN}분마다 **{L.POINT['voice']}P** (깐부와 함께면 {L.PLAY_MIN // L.BUDDY_BOOST}분 · 하루 {L.PLAY_DAY_MAX}번)\n"
                       f"깜짝 이벤트 당첨 **{L.POINT['event']}P** · 다 키운 축하 선물 **10~30P**"), inline=False)
    e.add_field(name='🛍️ 상품',
                value=(f"🍚 **밥** {L.PRICE['rice']}P — 경험치 +{L.EXP['rice']} (최대 {L.STOCK_MAX['rice']}개 보관)\n"
                       f"🍖 **특식** {L.PRICE['special']}P — 경험치 +{L.EXP['special']} · 정성 점수 UP (최대 {L.STOCK_MAX['special']}개 보관)\n"
                       f"✏️ **이름 변경권** {L.PRICE['rename']}P — 지금 키우는 펫에게 이름을! (예: 닥스훈트·태태)\n"
                       f"🖼️ **카드 배경** {L.PRICE['bg']}P — 한 번 사면 계속, 언제든 무료로 바꿔 끼기"
                       + ('' if bgs else '\n-# 배경 상품은 곧 들어와요!')), inline=False)
    return e


class ShopButton(discord.ui.Button):
    def __init__(self, action, label, emoji, style=discord.ButtonStyle.secondary, row=0):
        super().__init__(label=label, emoji=emoji, style=style, row=row, custom_id=f'shop:{action}')
        self.action = action

    async def callback(self, interaction):
        await ACTIONS[self.action](interaction)


class ShopView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(ShopButton('rice', f"밥 {L.PRICE['rice']}P", '🍚'))
        self.add_item(ShopButton('special', f"특식 {L.PRICE['special']}P", '🍖'))
        self.add_item(ShopButton('rename', f"이름 변경권 {L.PRICE['rename']}P", '✏️'))
        self.add_item(ShopButton('bg', '카드 배경', '🖼️', row=1))
        self.add_item(ShopButton('me', '내 포인트', '🪙', discord.ButtonStyle.primary, row=1))


# ── 밥 · 특식 ──
async def _buy_food(interaction, item):
    pc, p = await _mine(interaction)
    if not p:
        return
    ok, msg = L.buy(p, item)
    await interaction.response.send_message(msg, ephemeral=True)
    if ok:
        pc.touch(p['user_name'])


# ── 내 포인트 ──
async def _me(interaction):
    pc, p = await _mine(interaction)
    if not p:
        return
    today = L.today_str()
    voice = p['play_given'] if p['play_date'] == today else 0
    names = dict(L.BACKGROUNDS)
    own = [names.get(k, k) for k in L.owned_bg(p)]
    lines = [f"🪙 보유 포인트 **{p['point']}P**",
             f"🍚 밥 {p['rice']} / {L.STOCK_MAX['rice']} · 🍖 특식 {p['special']} / {L.STOCK_MAX['special']}",
             f"✅ 오늘 길퀘 체크 포인트: {'받음' if p['rice_date'] == today else '아직'}",
             f"🎧 오늘 통화 포인트: {voice} / {L.PLAY_DAY_MAX}번",
             f"✏️ 펫 이름: {p['pet_name'] or '없음'}",
             f"🖼️ 배경: {names.get(p['bg'], '기본 밤하늘') if p['bg'] else '기본 밤하늘'}"
             + (f" · 보유 {', '.join(own)}" if own else '')]
    await interaction.response.send_message('\n'.join(lines), ephemeral=True)


# ── 이름 변경권 ──
class NameModal(discord.ui.Modal, title='✏️ 펫 이름 짓기'):
    def __init__(self, current):
        super().__init__()
        self.name = discord.ui.TextInput(label=f"이름 ({L.NAME_MAX}글자까지) · {L.PRICE['rename']}P",
                                         default=current or None, max_length=L.NAME_MAX, required=True)
        self.add_item(self.name)

    async def on_submit(self, interaction):
        pc, p = await _mine(interaction)
        if not p:
            return
        name, err = L.check_name(self.name.value)
        if err:
            await interaction.response.send_message(err, ephemeral=True)
            return
        if p['point'] < L.PRICE['rename']:
            await interaction.response.send_message(f"포인트가 부족해요. (필요 {L.PRICE['rename']}P · 보유 {p['point']}P)", ephemeral=True)
            return
        if p['stage'] < 2:
            await interaction.response.send_message('알이 깨진 뒤에 이름을 지을 수 있어요!', ephemeral=True)
            return
        p['point'] -= L.PRICE['rename']
        p['pet_name'] = name
        pc.touch(p['user_name'])
        title = L.pet_title(p)
        await interaction.response.send_message(f"✏️ 이제 **{title}**예요! (-{L.PRICE['rename']}P · 남은 포인트 {p['point']}P)\n"
                                                f"-# 새 알을 받으면 이름은 다시 비어요", ephemeral=True)
        await pc.log(p, f"✏️ 이름이 생겼어요! 오늘부터 **{title}**")


async def _rename(interaction):
    pc, p = await _mine(interaction)
    if not p:
        return
    if p['stage'] < 2:
        await interaction.response.send_message('알이 깨진 뒤(2단계부터) 이름을 지을 수 있어요!', ephemeral=True)
        return
    if p['point'] < L.PRICE['rename']:
        await interaction.response.send_message(f"포인트가 부족해요. (필요 {L.PRICE['rename']}P · 보유 {p['point']}P)", ephemeral=True)
        return
    await interaction.response.send_modal(NameModal(p['pet_name']))


# ── 카드 배경 ──
class BgSelect(discord.ui.Select):
    def __init__(self, p):
        own = set(L.owned_bg(p))
        opts = [discord.SelectOption(label='기본 밤하늘', value='-', emoji='🌌', description='무료',
                                     default=not p['bg'])]
        for k, v in _bg_list()[:24]:
            opts.append(discord.SelectOption(label=v, value=k, emoji='🖼️', default=p['bg'] == k,
                                             description='보유 중' if k in own else f"{L.PRICE['bg']}P"))
        super().__init__(placeholder='배경을 골라 미리보기', options=opts)

    async def callback(self, interaction):
        pc, p = await _mine(interaction)
        if not p:
            return
        key = '' if self.values[0] == '-' else self.values[0]
        await interaction.response.defer(ephemeral=True, thinking=True)
        png = await run_heavy(render_card, dict(p), L.today_str(), key)
        own = key == '' or key in L.owned_bg(p)
        label = '기본 밤하늘' if not key else L.BACKGROUNDS.get(key, key)
        text = (f'🖼️ **{label}** 미리보기' + ('' if own else f" · {L.PRICE['bg']}P (보유 {p['point']}P)"))
        await interaction.followup.send(text, file=discord.File(io.BytesIO(png), filename='preview.png'),
                                        view=BgConfirm(key, own), ephemeral=True)


class BgConfirm(discord.ui.View):
    def __init__(self, key, own):
        super().__init__(timeout=300)
        self.key = key
        btn = discord.ui.Button(label='적용하기' if own else f"사고 적용하기 ({L.PRICE['bg']}P)",
                                emoji='✅' if own else '🛒', style=discord.ButtonStyle.success)
        btn.callback = self.go
        self.add_item(btn)

    async def go(self, interaction):
        pc, p = await _mine(interaction)
        if not p:
            return
        key, own = self.key, L.owned_bg(p)
        label = '기본 밤하늘' if not key else L.BACKGROUNDS.get(key, key)
        if key and key not in own:
            if p['point'] < L.PRICE['bg']:
                await interaction.response.send_message(f"포인트가 부족해요. (필요 {L.PRICE['bg']}P · 보유 {p['point']}P)", ephemeral=True)
                return
            p['point'] -= L.PRICE['bg']
            p['bg_own'] = ','.join(own + [key])
            await pc.log(p, f'🖼️ 새 배경 **{label}**을 샀어요!')
        p['bg'] = key
        pc.touch(p['user_name'])
        await interaction.response.send_message(f"✅ 카드 배경을 **{label}**으로 바꿨어요! (보유 {p['point']}P)", ephemeral=True)


async def _bg(interaction):
    pc, p = await _mine(interaction)
    if not p:
        return
    if not _bg_list():
        await interaction.response.send_message('배경 상품은 곧 들어와요! 조금만 기다려 주세요 🙏', ephemeral=True)
        return
    v = discord.ui.View(timeout=300)
    v.add_item(BgSelect(p))
    await interaction.response.send_message(f"🖼️ 카드 배경 · 한 번 사면 계속 가지고 있어요 (보유 {p['point']}P)", view=v, ephemeral=True)


ACTIONS = {'rice': lambda i: _buy_food(i, 'rice'), 'special': lambda i: _buy_food(i, 'special'),
           'rename': _rename, 'bg': _bg, 'me': _me}


class Shop(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        self.bot.add_view(ShopView())

    @app_commands.command(name='상점설치', description='(길마/서마) 지금 채널에 몽글이 상점을 올림')
    @app_commands.guild_only()
    async def install(self, interaction: discord.Interaction):
        if not (has_role(interaction, '길마') or has_role(interaction, '서마')):
            await interaction.response.send_message('길마/서마만 사용 가능합니다!', ephemeral=True)
            return
        await interaction.channel.send(embed=shop_embed(), view=ShopView())
        await interaction.response.send_message('🛒 상점을 올렸어요!', ephemeral=True)


async def setup(bot):
    await bot.add_cog(Shop(bot))
