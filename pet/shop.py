'''
* 마커 몽글이 — 🛒 상점 (몽글 포인트로 구매) · Components V2 (상자 안에 줄마다 버튼)
*   /상점설치 : (길마/서마) 지금 채널에 ① 몽글이 상점 ② 카드 배경 상점 메시지를 올림 — 재시작해도 버튼 유지
*   ① 🍚 밥 · 🍖 특식 (내 펫 먹이 칸으로) · ✏️ 이름 변경권 (사서 모아둠 → 카드 버튼으로 사용)
*      🧪 행운 포션 (다 자랄 때 레전더리 이상 20%) · ⚗️ 종류 포션 (알이 깨질 때 고른 종 약 50%) · 🪙 내 포인트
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
from pet.render import render_card, bg_path, img_name, farm_bg_path
from util.memory import run_heavy

SHOP_COLOR = 0x3fb8f3
BG_COLOR = 0xff8fb1


def _bg_list():
    '''그림 파일이 실제로 있는 배경만 (키, 이모지, 이름, 설명)'''
    return [(k, *v) for k, v in L.BACKGROUNDS.items() if bg_path(k) and k not in L.REWARD_ONLY]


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
        elif kind == 'farmshop':
            await _farm_preview(interaction, arg)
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
            row(f"🍖 **특식** · **{L.PRICE['special']}P**\n-# 경험치 +{L.EXP['special']} · 최대 {L.STOCK_MAX['special']}개 보관", 'special', '구매', '🍖'),
            row(f"✏️ **이름 변경권** · **{L.PRICE['rename']}P**\n-# 지금 키우는 몽글이나 다 키운 몽글이에게 이름을! (예: 닥스훈트·태태) · 몽글이 카드의 [✏️] 버튼으로 사용", 'rename', '구매', '✏️'),
            row(f"🧪 **행운 포션** · **{L.PRICE['luck']}P**\n-# 가진 채로 몽글이가 다 자라면 레전더리 이상 12% → 20% · 1개만 보관 · 다 자랄 때 사용", 'luck', '구매', '🧪'),
            row(f"⚗️ **종류 포션** · **{L.PRICE['sp_charm']}P**\n-# 원하는 종을 골라요 · 알이 깨질 때 그 종 확률 약 {L.SPECIES_CHARM}% (히든 제외) · 1개만 보관", 'sp_charm', '구매', '⚗️'),
            discord.ui.Separator(),
            row(f"🪙 **포인트 모으기**\n-# 그날 첫 길퀘 체크 {L.POINT['check']}P · 점령 참여 {L.POINT['capture']}P · "
                f"통화 {L.PLAY_MIN}분마다 {L.POINT['voice']}P (깐부와 함께면 {L.PLAY_MIN // L.BUDDY_BOOST}분 · 하루 {L.PLAY_DAY_MAX}번) · "
                f"깜짝 이벤트 {L.POINT['event']}P · 농장 좋아요 1번에 {L.POINT['like']}P · 다 키운 축하 선물 10~30P", 'me', '내 포인트', '🪙', discord.ButtonStyle.primary),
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


# ── ③ 농장 배경 상점 ──
FARM_COLOR = 0x7bc96f


def _farm_list():
    return [(k, *v) for k, v in L.FARM_BGS.items() if farm_bg_path(k) and k not in L.REWARD_ONLY]


class FarmShopView(discord.ui.LayoutView):
    def __init__(self):
        super().__init__(timeout=None)
        TD = discord.ui.TextDisplay
        bgs = _farm_list()
        items = [TD(f"### 🏡 농장 배경 상점\n몽글이 농장을 꾸며요! 한 장에 🪙 **{L.PRICE['farm_bg']}P** · 한 번 사면 계속 가지고 있어요\n"
                    f"-# 산 배경은 농장 밑 [🎨 농장 배경] 버튼으로 바꿔 껴요 · 기본 농장(봄 피크닉)은 언제든 무료")]
        if bgs:
            items += [discord.ui.Separator(),
                      discord.ui.MediaGallery(*[discord.MediaGalleryItem(f'attachment://farm_{k}.jpg') for k, *_ in bgs[:10]]),
                      discord.ui.Separator()]
            items += [discord.ui.Section(TD(f"{e} **{n}** · {L.PRICE['farm_bg']}P\n-# {d}"),
                                         accessory=Btn(f'farmshop:{k}', '내 농장으로 보기', '👀')) for k, e, n, d in bgs[:9]]
        else:
            items.append(TD('-# 농장 배경은 곧 들어와요!'))
        self.add_item(discord.ui.Container(*items, accent_colour=FARM_COLOR))


def farm_files():
    return [discord.File(farm_bg_path(k), filename=f'farm_{k}.jpg') for k, *_ in _farm_list()[:10]]


async def _farm_preview(interaction, key):
    pc, p = await _mine(interaction)
    if not p:
        return
    if key not in L.FARM_BGS or not farm_bg_path(key) or key in L.REWARD_ONLY:
        await interaction.response.send_message('지금은 살 수 없는 농장 배경이에요.', ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True, thinking=True)
    data = await pc.farm_png(p['user_name'], key)
    own, on = key in L.owned_farm_bg(p), p['farm_bg'] == key
    text = f"{L.farm_bg_name(key)} · 내 농장에 입혀봤어요! " + ('(지금 적용 중)' if on else '(보유 중)' if own else f"(보유 {p['point']}P)")
    v = discord.ui.View(timeout=300)
    if not on:
        b = discord.ui.Button(label='적용하기' if own else f"사고 바로 적용 ({L.PRICE['farm_bg']}P)",
                              emoji='✅' if own else '🛒', style=discord.ButtonStyle.success)

        async def go(i):
            pc2, p2 = await _mine(i)
            if not p2:
                return
            have = L.owned_farm_bg(p2)
            if key not in have:
                if p2['point'] < L.PRICE['farm_bg']:
                    await i.response.send_message(_short(p2).format(L.PRICE['farm_bg']), ephemeral=True)
                    return
                p2['point'] -= L.PRICE['farm_bg']
                p2['farm_bg_own'] = ','.join(have + [key])
                await pc2.log(p2, f'🏡 새 농장 배경 **{L.farm_bg_name(key)}**을 샀어요!')
            p2['farm_bg'] = key
            pc2.touch(p2['user_name'])
            pc2.farm_dirty.add(p2['user_name'])
            await i.response.send_message(f"✅ 농장 배경을 **{L.farm_bg_name(key)}**으로 바꿨어요! (보유 {p2['point']}P)", ephemeral=True)
        b.callback = go
        v.add_item(b)
    await interaction.followup.send(text, file=discord.File(io.BytesIO(data), filename='farm_preview.jpg'), view=v, ephemeral=True)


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
             f"✏️ 펫 이름: {p['pet_name'] or '없음'} · 이름 변경권 {p['rename_cnt']}장",
             f"🧪 포션: {L.charm_text(p) or '없음'}",
             f"🖼️ 배경: {L.bg_name(p['bg'])}" + (f"\n-# 가진 배경: {', '.join(own)}" if own else '')]
    await interaction.response.send_message('\n'.join(lines), ephemeral=True)


# ── 이름 변경권 (사서 모아두기 → 몽글이 카드의 [✏️ 이름 변경권] 버튼으로 사용) ──
async def _rename(interaction):
    pc, p = await _mine(interaction)
    if not p:
        return
    if p['point'] < L.PRICE['rename']:
        await interaction.response.send_message(_short(p).format(L.PRICE['rename']), ephemeral=True)
        return
    p['point'] -= L.PRICE['rename']
    p['rename_cnt'] += 1
    pc.touch(p['user_name'])
    await interaction.response.send_message(
        f"✏️ 이름 변경권 1장을 샀어요! (-{L.PRICE['rename']}P · 남은 포인트 {p['point']}P · 변경권 {p['rename_cnt']}장)\n"
        f"-# 몽글이 카드의 [✏️ 이름 변경권] 버튼으로 지금 키우는 몽글이나 다 키운 몽글이에게 쓸 수 있어요", ephemeral=True)


# ── 카드 배경: 미리보기 → 사기 ──
async def _bg_preview(interaction, key):
    pc, p = await _mine(interaction)
    if not p:
        return
    if key not in L.BACKGROUNDS or not bg_path(key) or key in L.REWARD_ONLY:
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
    if key in L.REWARD_ONLY and key not in own:
        await interaction.response.send_message('꽁꽁이 토벌 보상으로만 받을 수 있는 배경이에요.', ephemeral=True)
        return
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


# ── 🧪 행운 포션 · ⚗️ 종류 포션 ──
async def _luck(interaction):
    pc, p = await _mine(interaction)
    if not p:
        return
    ok, msg = L.buy_charm(p, 'luck')
    await interaction.response.send_message(msg, ephemeral=True)
    if ok:
        pc.touch(p['user_name'])
        await pc.log(p, '🧪 행운 포션을 샀어요! 다 자랄 때 좋은 일이 생길지도…')


async def _sp_charm(interaction):
    pc, p = await _mine(interaction)
    if not p:
        return
    if p['sp_charm']:
        await interaction.response.send_message(L.buy_charm(p, 'sp_charm', p['sp_charm'])[1], ephemeral=True)
        return
    if p['point'] < L.PRICE['sp_charm']:
        await interaction.response.send_message(_short(p).format(L.PRICE['sp_charm']), ephemeral=True)
        return
    opts = [discord.SelectOption(label=L.SPECIES[k], value=k) for k in L.NORMAL_SPECIES]
    sel = discord.ui.Select(placeholder='만나고 싶은 몽글이를 골라주세요', options=opts)

    async def pick(i):
        pc2, p2 = await _mine(i)
        if not p2:
            return
        ok, msg = L.buy_charm(p2, 'sp_charm', sel.values[0])
        await i.response.send_message(msg, ephemeral=True)
        if ok:
            pc2.touch(p2['user_name'])
            await pc2.log(p2, f"⚗️ {L.SPECIES[sel.values[0]]} 포션을 샀어요! 알이 깨질 때 만날 수 있을까요?")
    sel.callback = pick
    v = discord.ui.View(timeout=300)
    v.add_item(sel)
    when = '지금 알' if p['stage'] == 1 else '다음 알'
    await interaction.response.send_message(f"⚗️ **종류 포션** {L.PRICE['sp_charm']}P · {when}이 깨질 때 고른 종 확률이 약 {L.SPECIES_CHARM}%로 올라가요\n"
                                            f"-# ★ 히든은 고를 수 없어요 (히든 확률 3%는 그대로)", view=v, ephemeral=True)


ACTIONS = {'rice': lambda i: _buy_food(i, 'rice'), 'special': lambda i: _buy_food(i, 'special'),
           'rename': _rename, 'me': _me, 'luck': _luck, 'sp_charm': _sp_charm}


class Shop(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        self.bot.add_view(ShopView())
        self.bot.add_view(BgShopView())
        self.bot.add_view(FarmShopView())

    @app_commands.command(name='상점설치', description='(길마/서마) 지금 채널에 몽글이 상점 + 카드 배경 + 농장 배경 상점을 올림')
    @app_commands.guild_only()
    async def install(self, interaction: discord.Interaction):
        if not (has_role(interaction, '길마') or has_role(interaction, '서마')):
            await interaction.response.send_message('길마/서마만 사용 가능합니다!', ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        await interaction.channel.send(view=ShopView())
        await interaction.channel.send(view=BgShopView(), files=bg_files())
        await interaction.channel.send(view=FarmShopView(), files=farm_files())
        await interaction.followup.send('🛒 상점 · 🖼️ 카드 배경 상점 · 🏡 농장 배경 상점을 올렸어요!', ephemeral=True)


async def setup(bot):
    await bot.add_cog(Shop(bot))
