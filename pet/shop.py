'''
* 마커 몽글이 — 🛒 상점 (몽글 포인트로 구매) · Components V2 (상자 안에 줄마다 버튼)
*   /상점설치 : (길마/서마) 지금 채널에 ① 몽글이 상점 ② 카드 배경 상점 메시지를 올림 — 재시작해도 버튼 유지
*   ① 🍚 밥 · 🍖 특식 (내 펫 먹이 칸으로) · ✏️ 이름 변경권 (지금 펫에 「종·이름」) · 🪙 내 포인트
*   ② 배경 그림 모음 + 배경마다 [👀 내 카드로 보기] → 내 카드 미리보기(나만 보임) → [🛒 사고 바로 적용]
*      산 배경은 영구 소장 · 바꿔 끼기는 펫 카드의 [🎨 배경] 버튼 (pet.py → bg_picker)
*   가격·포인트는 pet/logic.py (POINT · PRICE · BACKGROUNDS), 배경 그림은 pet/backgrounds/{키}.jpg
'''
import io

import discord
from discord import app_commands
from discord.ext import commands

from roleSetting.roleSetting import has_role
from pet import logic as L
from pet import pet as P
from pet.render import render_card, bg_path, img_name
from util.memory import run_heavy

SHOP_COLOR = 0x3fb8f3
BG_COLOR = 0xff8fb1


def _bg_list():
    '''그림 파일이 실제로 있는 배경만 (키, 이모지, 이름, 설명)'''
    return [(k, *v) for k, v in L.BACKGROUNDS.items() if bg_path(k)]


def _short(p):
    return f"포인트가 부족해요. (필요 {{}}P · 보유 {p['point']}P)"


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


class Btn(discord.ui.Button):
    '''custom_id 'shop:{action}' / 'bgshop:{배경 키}' → 아래 함수로'''
    def __init__(self, custom_id, label, emoji, style=discord.ButtonStyle.secondary):
        super().__init__(label=label, emoji=emoji, style=style, custom_id=custom_id)

    async def callback(self, interaction):
        kind, _, arg = self.custom_id.partition(':')
        if kind == 'bgshop':
            await _bg_preview(interaction, arg)
        else:
            await ACTIONS[arg](interaction)


# ── ① 몽글이 상점 ──
class ShopView(discord.ui.LayoutView):
    def __init__(self):
        super().__init__(timeout=None)
        TD, buy = discord.ui.TextDisplay, discord.ButtonStyle.success

        def row(text, action, label, emoji, style=buy):
            return discord.ui.Section(TD(text), accessory=Btn(f'shop:{action}', label, emoji, style))
        self.add_item(discord.ui.Container(
            TD('### 🛒 몽글이 상점\n-# 길드 활동으로 모은 🪙 몽글 포인트로 사요 · 1P = 경험치 1 · 누르면 나만 보이게 처리돼요'),
            discord.ui.Separator(),
            row(f"🍚 **밥** · **{L.PRICE['rice']}P**\n-# 경험치 +{L.EXP['rice']} · 최대 {L.STOCK_MAX['rice']}개 보관", 'rice', '구매', '🍚'),
            row(f"🍖 **특식** · **{L.PRICE['special']}P**\n-# 경험치 +{L.EXP['special']} · 정성 점수 UP · 최대 {L.STOCK_MAX['special']}개 보관", 'special', '구매', '🍖'),
            row(f"✏️ **이름 변경권** · **{L.PRICE['rename']}P**\n-# 지금 키우는 펫에게 이름을! (예: 닥스훈트·태태) · 새 알을 받으면 비워져요", 'rename', '구매', '✏️'),
            discord.ui.Separator(),
            row(f"🪙 **포인트 모으기**\n-# 그날 첫 길퀘 체크 {L.POINT['check']}P · 점령 참여 {L.POINT['capture']}P · "
                f"통화 {L.PLAY_MIN}분마다 {L.POINT['voice']}P (깐부와 함께면 {L.PLAY_MIN // L.BUDDY_BOOST}분 · 하루 {L.PLAY_DAY_MAX}번) · "
                f"깜짝 이벤트 {L.POINT['event']}P · 다 키운 축하 선물 10~30P", 'me', '내 포인트', '🪙', discord.ButtonStyle.primary),
            accent_colour=SHOP_COLOR))


# ── ② 카드 배경 상점 ──
class BgShopView(discord.ui.LayoutView):
    def __init__(self):
        super().__init__(timeout=None)
        TD = discord.ui.TextDisplay
        bgs = _bg_list()
        items = [TD(f"### 🖼️ 카드 배경 상점\n내 펫 카드를 꾸며요! 한 장에 🪙 **{L.PRICE['bg']}P** · "
                    f"한 번 사면 계속 가지고 있어요\n-# 배경마다 경험치 바 · 먹이 칸 색도 함께 바뀌어요 ✨ "
                    f"· 산 배경은 펫 카드의 [🎨 배경] 버튼으로 바꿔 껴요")]
        if bgs:
            items += [discord.ui.Separator(),
                      discord.ui.MediaGallery(*[discord.MediaGalleryItem(f'attachment://bg_{k}.jpg') for k, *_ in bgs[:10]]),
                      discord.ui.Separator()]
            items += [discord.ui.Section(TD(f"{e} **{n}** · {L.PRICE['bg']}P\n-# {d}"),
                                         accessory=Btn(f'bgshop:{k}', '내 카드로 보기', '👀')) for k, e, n, d in bgs[:9]]
        else:
            items.append(TD('-# 배경 상품은 곧 들어와요!'))
        self.add_item(discord.ui.Container(*items, accent_colour=BG_COLOR))


def bg_files():
    return [discord.File(bg_path(k), filename=f'bg_{k}.jpg') for k, *_ in _bg_list()[:10]]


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
    own = [L.bg_name(k) for k in L.owned_bg(p)]
    lines = [f"🪙 보유 포인트 **{p['point']}P**",
             f"🍚 밥 {p['rice']} / {L.STOCK_MAX['rice']} · 🍖 특식 {p['special']} / {L.STOCK_MAX['special']}",
             f"✅ 오늘 길퀘 체크 포인트: {'받음' if p['rice_date'] == today else '아직'}",
             f"🎧 오늘 통화 포인트: {voice} / {L.PLAY_DAY_MAX}번",
             f"✏️ 펫 이름: {p['pet_name'] or '없음'}",
             f"🖼️ 배경: {L.bg_name(p['bg'])}" + (f"\n-# 가진 배경: {', '.join(own)}" if own else '')]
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
        if not err and p['stage'] < 2:
            err = '알이 깨진 뒤에 이름을 지을 수 있어요!'
        if not err and p['point'] < L.PRICE['rename']:
            err = _short(p).format(L.PRICE['rename'])
        if err:
            await interaction.response.send_message(err, ephemeral=True)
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
        await interaction.response.send_message(_short(p).format(L.PRICE['rename']), ephemeral=True)
        return
    await interaction.response.send_modal(NameModal(p['pet_name']))


# ── 카드 배경: 미리보기 → 사기 ──
async def _bg_preview(interaction, key):
    pc, p = await _mine(interaction)
    if not p:
        return
    if key not in L.BACKGROUNDS or not bg_path(key):
        await interaction.response.send_message('지금은 살 수 없는 배경이에요.', ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True, thinking=True)
    png = await run_heavy(render_card, dict(p), L.today_str(), key)
    own, on = key in L.owned_bg(p), p['bg'] == key
    text = f"{L.bg_name(key)} · 내 카드에 입혀봤어요! " + ('(지금 적용 중)' if on else '(보유 중)' if own else f"(보유 {p['point']}P)")
    v = discord.ui.View(timeout=300)
    if not on:
        b = discord.ui.Button(label='적용하기' if own else f"사고 바로 적용 ({L.PRICE['bg']}P)",
                              emoji='✅' if own else '🛒', style=discord.ButtonStyle.success)

        async def go(i):
            await _bg_apply(i, key)
        b.callback = go
        v.add_item(b)
    await interaction.followup.send(text, file=discord.File(io.BytesIO(png), filename=img_name(png, 'preview')), view=v, ephemeral=True)


async def _bg_apply(interaction, key):
    pc, p = await _mine(interaction)
    if not p:
        return
    own = L.owned_bg(p)
    if key and key not in own:
        if p['point'] < L.PRICE['bg']:
            await interaction.response.send_message(_short(p).format(L.PRICE['bg']), ephemeral=True)
            return
        p['point'] -= L.PRICE['bg']
        p['bg_own'] = ','.join(own + [key])
        await pc.log(p, f'🖼️ 새 배경 **{L.bg_name(key)}**을 샀어요!')
    p['bg'] = key
    pc.touch(p['user_name'])
    await interaction.response.send_message(f"✅ 카드 배경을 **{L.bg_name(key)}**으로 바꿨어요! (보유 {p['point']}P)", ephemeral=True)


# ── 펫 카드의 [🎨 배경] 버튼 (pet.py 에서 호출) — 가진 배경 중에서 바꿔 끼기 ──
async def bg_picker(interaction, p):
    own = [k for k in L.owned_bg(p) if k in L.BACKGROUNDS]
    opts = [discord.SelectOption(label='기본 배경', value='-', emoji='🌌', description='처음 카드 그대로 (무료)',
                                 default=not p['bg'])]
    for k in own[:24]:
        e, n, _ = L.BACKGROUNDS[k]
        opts.append(discord.SelectOption(label=n, value=k, emoji=e, default=p['bg'] == k))
    sel = discord.ui.Select(placeholder='바꿔 낄 배경을 골라주세요', options=opts)

    async def pick(i):
        await _bg_apply(i, '' if sel.values[0] == '-' else sel.values[0])
    sel.callback = pick
    v = discord.ui.View(timeout=300)
    v.add_item(sel)
    tip = '' if own else '\n-# 아직 산 배경이 없어요. 🖼️ 카드 배경 상점에서 구경해 보세요!'
    await interaction.response.send_message(f'🎨 내 배경 바꾸기 · 지금: {L.bg_name(p["bg"])}{tip}', view=v, ephemeral=True)


ACTIONS = {'rice': lambda i: _buy_food(i, 'rice'), 'special': lambda i: _buy_food(i, 'special'),
           'rename': _rename, 'me': _me}


class Shop(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        self.bot.add_view(ShopView())
        self.bot.add_view(BgShopView())

    @app_commands.command(name='상점설치', description='(길마/서마) 지금 채널에 몽글이 상점 + 카드 배경 상점을 올림')
    @app_commands.guild_only()
    async def install(self, interaction: discord.Interaction):
        if not (has_role(interaction, '길마') or has_role(interaction, '서마')):
            await interaction.response.send_message('길마/서마만 사용 가능합니다!', ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        await interaction.channel.send(view=ShopView())
        await interaction.channel.send(view=BgShopView(), files=bg_files())
        await interaction.followup.send('🛒 상점과 🖼️ 카드 배경 상점을 올렸어요!', ephemeral=True)


async def setup(bot):
    await bot.add_cog(Shop(bot))
