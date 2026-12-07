'''
* 📔 몽글이 일지 — 하루 한 장 (펫 스레드에 임베드 1개를 계속 고쳐 씀)
*   오늘의 숙제: 길퀘 체크 · 씻기기 · 통화 30분(금빛 로딩바 · 깐부와 함께 횟수/시각) · 간식 받기/주기 · 농장 좋아요
*   오늘의 소식: 밥/특식 · 자라기 · 알 깨짐 · 구매 · 깜짝 이벤트처럼 특별한 일 (시간순, 최근 위)
*   자정: 어제 일지 메시지는 지우고 새 하루 일지 · 지난 일지는 [📅 지난 일지]로 최근 25일까지 주인만 (나만 보기)
*   기록: 시트 pet 탭 diary 칸 (JSON {날짜: 하루 기록}) — 펫 저장할 때 같이 저장
*   색 포인트: 봇 전용 이모지 (pet/diary_emoji/*.png) — 처음 켤 때 한 번 올림 · 실패하면 기본 이모지로
'''
import os
import json
from datetime import datetime

import discord

from util.dates import KST
from pet import logic as L

KEEP_DAYS = 26               # 오늘 + 지난 25일 (디스코드 선택 목록 최대 25개)
NEWS_LEN = 120
HOMEWORK = 6
COLOR = {'normal': 0xf2a65a, 'done': 0x43b581, 'special': 0xf0c674}
EMOJI_DIR = os.path.join(os.path.dirname(__file__), 'diary_emoji')
EMOJI = {}                   # 이름 → '<:이름:ID>' (봇 전용 이모지)
EP = 'mg2_'                  # 이모지 그림을 바꾸면 이 앞글자를 올림 (예전 것은 자동 삭제)
WEEK = '월화수목금토일'


def _now():
    return datetime.now(KST)


def new_day():
    return dict(check=0, wash=0, rice=0, special=0, voice=0, voice_p=0, bud=0, bud_t=[],
                sin=[], sout=[], like=0, like_p=0, earn=0, last_pt=None, news=[], special_day=0, snow=None)


def _all(p):
    raw = p.get('_diary')
    if raw is None:
        try:
            raw = json.loads(p.get('diary') or '{}')
            if not isinstance(raw, dict):
                raw = {}
        except ValueError:
            raw = {}
        p['_diary'] = raw
    return raw


def day(p, date=None):
    '''그날 기록 (없으면 새로) — 포인트 변화도 여기서 이어받음'''
    date = date or L.today_str()
    allx = _all(p)
    d = allx.get(date)
    if d is None:
        prev = [k for k in allx if k < date]
        last = allx[max(prev)].get('last_pt') if prev else None
        d = new_day()
        d['last_pt'] = last if last is not None else p['point']
        allx[date] = d
        for k in sorted(allx)[:-KEEP_DAYS]:
            del allx[k]
    for k, v in new_day().items():
        d.setdefault(k, v)
    return d


def sync(p, d, today, givers=()):
    '''펫 기록에 남아 있는 오늘 숙제를 일지에 맞춤 (일지가 생기기 전에 한 것 · 재시작해도 빠지지 않게)'''
    if p.get('rice_date') == today:
        d['check'] = max(d['check'], 1)
    if p.get('wash_date') == today:
        d['wash'] = max(d['wash'], 1)
    if p.get('play_date') == today:
        d['voice'] = max(d['voice'], int(p.get('play_given') or 0))
        d['voice_p'] = max(d['voice_p'], d['voice'] * L.POINT['voice'])
    if p.get('snack_date') == today:
        n = int(p.get('snack_cnt') or 0)
        if len(d['sin']) > n:                                       # 같은 사람이 두 번 적힌 것 정리 (한 사람은 하루 1번만 줄 수 있음)
            seen = []
            for x in d['sin']:
                if not x or x not in seen:
                    seen.append(x)
            d['sin'] = seen
        if n > len(d['sin']):
            d['sin'] = d['sin'] + [''] * (n - len(d['sin']))        # 누가 줬는지 모르는 간식 (일지 생기기 전)
    for who in givers:                                    # 준 사람 기록(given_list)으로 이름 되살리기 · 재시작 후에도
        if who in d['sin']:
            continue
        if '' in d['sin']:
            d['sin'][d['sin'].index('')] = who
        else:
            d['sin'].append(who)
    for who in L.given_today(p, today):
        if who not in d['sout']:
            d['sout'].append(who)
    liked = len(L.liked_today(p, today))                  # 누른 농장 목록이 정답 — 더 크게 세진 것도 바로잡음
    if p.get('like_date') == today and liked != d['like']:
        d['like'], d['like_p'] = liked, liked * L.POINT['like']
    d['earn'] = max(d['earn'], (L.POINT['check'] if d['check'] else 0) + d['voice_p'] + d['like_p'])


def pack(p):
    '''시트에 저장할 문자열 (pet 탭 diary 칸)'''
    allx = _all(p)
    s = json.dumps(allx, ensure_ascii=False, separators=(',', ':'))
    while len(s) > 40000 and len(allx) > 1:           # 시트 칸 한도(5만 자) 안쪽으로
        del allx[min(allx)]
        s = json.dumps(allx, ensure_ascii=False, separators=(',', ':'))
    p['diary'] = s
    return s


def observe(p):
    '''포인트가 늘었으면 오늘 모은 포인트에 더함 (구매로 줄어든 건 빼지 않음)'''
    d = day(p)
    last = d.get('last_pt')
    if last is not None and p['point'] > last:
        d['earn'] += p['point'] - last
    d['last_pt'] = p['point']


def news(p, text, special=False):
    d = day(p)
    t = ' '.join(str(text).split('\n')[0].split())
    d['news'] = [[_now().strftime('%H:%M'), t[:NEWS_LEN]]] + d['news']   # 하루 소식은 모두 보관
    if special:
        d['special_day'] = 1


# ── 봇 전용 이모지 ──
async def ensure_emojis(bot):
    try:
        have = {e.name: e for e in await bot.fetch_application_emojis()}
        files = {fn[:-4] for fn in os.listdir(EMOJI_DIR) if fn.endswith('.png')}
        for name, e in list(have.items()):              # 예전 버전 이모지 정리
            if name.startswith('mg') and name not in files:
                try:
                    await e.delete()
                except Exception:
                    pass
        for fn in sorted(os.listdir(EMOJI_DIR)):
            if not fn.endswith('.png'):
                continue
            name = fn[:-4]
            e = have.get(name)
            if e is None:
                with open(os.path.join(EMOJI_DIR, fn), 'rb') as f:
                    e = await bot.create_application_emoji(name=name, image=f.read())
                print(f'[diary] 이모지 등록: {name}')
            EMOJI[name] = str(e)
    except Exception as e:
        print(f'[diary] 이모지 준비 실패 — 기본 이모지로 표시해요: {type(e).__name__} {e}')


def _e(name, fallback):
    return EMOJI.get(name, fallback)


def bar(n, total=L.PLAY_DAY_MAX):
    n = max(0, min(total, n))
    if all(f'{EP}bar{i:02d}_{f}' in EMOJI for i in range(total) for f in (0, 1)):
        return ''.join(EMOJI[f'{EP}bar{i:02d}_{1 if i < n else 0}'] for i in range(total))
    return '▰' * n + '▱' * (total - n)


def _mark(done):
    return _e(f'{EP}done', '✅') if done else _e(f'{EP}todo', '⚪')


def homework(d, farms):
    '''(다 한 숙제 수, [(다 했나, 줄)…])'''
    rows = []
    rows.append((d['check'] >= 1, f"길퀘 체크 **{min(1, d['check'])}/1**" + (f" · 🪙 **+{L.POINT['check']}P**" if d['check'] else '')))
    rows.append((d['wash'] >= 1, f"씻기기 **{min(1, d['wash'])}/1**"))
    rows.append((d['voice'] >= L.PLAY_DAY_MAX, f"통화 {L.PLAY_MIN}분 **{d['voice']}/{L.PLAY_DAY_MAX}**"
                 + (f" · 🪙 **+{d['voice_p']}P**" if d['voice_p'] else '')))
    names = [x for x in d['sin'] if x]
    rows.append((len(d['sin']) >= L.SNACK_RECV_MAX, f"간식 받기 **{len(d['sin'])}/{L.SNACK_RECV_MAX}**"
                 + (' · ' + ', '.join(names) if names else '')))
    rows.append((len(d['sout']) >= L.SNACK_GIVE_MAX, f"간식 주기 **{len(d['sout'])}/{L.SNACK_GIVE_MAX}**"
                 + (' · ' + ', '.join(d['sout']) if d['sout'] else '')))
    rows.append((farms > 0 and d['like'] >= farms, f"농장 좋아요 누르기 **{min(d['like'], farms) if farms else d['like']}/{farms}**"
                 + (f" · 🪙 **+{d['like_p']}P**" if d['like_p'] else '')))
    return sum(1 for ok, _ in rows if ok), rows


def build(p, date, d, farms, today=True, bot_icon=None):
    '''하루 일지 임베드'''
    y, m, dd = int(date[:4]), int(date[4:6]), int(date[6:8])
    wd = WEEK[datetime(y, m, dd).weekday()]
    pet = L.pet_title(p, reveal=True) if p['stage'] >= 2 else '수수께끼 알'
    if p.get('pet_name'):
        pet = p['pet_name']
    done, rows = homework(d, farms)
    color = COLOR['done'] if done >= HOMEWORK else COLOR['special'] if d.get('special_day') else COLOR['normal']
    word = '오늘' if today else '그날'
    lines = [f'**{word}의 숙제**']
    for i, (ok, text) in enumerate(rows):
        lines.append(f'{_mark(ok)} {text}')
        if i == 2:                                   # 통화 줄 아래: 로딩바 · 깐부
            lines.append(bar(d['voice']))
            if d['bud']:
                lines.append(f"💞 └ 그중 깐부와 함께 **{d['bud']}회** ⚡")
                lines.append(f"-# 🕐 깐부와 함께 적립된 시각 · {' · '.join(d['bud_t'][-12:])} · 깐부는 비밀!")
    if d.get('snow') is not None:
        lines.append(f"❄️ 꽁꽁이 눈덩이 **{d['snow']:,}개**")
    news_at = None
    if d['news']:
        lines.append('')
        lines.append(f'**{word}의 소식**')
        news_at = len(lines)
        for hm, t in d['news']:
            lines.append(f'`{hm}` {t}')
    lines.append('')
    tail = f"🪙 {word} **+{d['earn']}P**"
    if today:
        tail += f" · 보유 **{p['point']}P**"
        if p['stage'] < 4:
            nxt = L.STAGE_AT[p['stage']] if p['stage'] < len(L.STAGE_AT) else L.STAGE_AT[-1]
            tail += f" · ✨ 경험치 **{p['exp']}/{nxt}**"
    lines.append(tail)
    desc = '\n'.join(lines)
    if len(desc) > 4000 and news_at is not None:     # 임베드 글자 한도(4,096) — 넘칠 때만 오래된 소식부터 접음
        n = len(d['news'])
        news = lines[news_at:news_at + n]
        rest = lines[news_at + n:]
        while news and len('\n'.join(lines[:news_at] + news + [f'-# …이전 소식 {n - len(news)}개'] + rest)) > 4000:
            news.pop()
        desc = '\n'.join(lines[:news_at] + news + [f'-# …이전 소식 {n - len(news)}개'] + rest)
    if len(desc) > 4000:
        desc = desc[:3990] + '\n…'
    e = discord.Embed(title=f'📔 {m}월 {dd}일 ({wd}) · {pet}의 하루', description=desc, colour=color)
    foot = f'숙제 {done} / {HOMEWORK}'
    if today:
        foot += f" · {_now().strftime('%H:%M')} 업데이트"
    e.set_footer(text=foot, icon_url=bot_icon)
    return e


# ── 📅 지난 일지 ──
class PastButton(discord.ui.Button):
    def __init__(self):
        super().__init__(label='지난 일지', emoji='📅', style=discord.ButtonStyle.secondary, custom_id='diary:past')

    async def callback(self, interaction):
        from pet import pet as P
        pc = P._cog
        if pc is None or not pc.ready:
            await interaction.response.send_message('잠시 후 다시 눌러주세요.', ephemeral=True)
            return
        p = pc.diary_owner(interaction.channel_id)
        if not p:
            await interaction.response.send_message('이 일지의 펫을 찾을 수 없어요.', ephemeral=True)
            return
        if str(p['discord_id']) != str(interaction.user.id):
            await interaction.response.send_message('📅 지난 일지는 주인만 볼 수 있어요.', ephemeral=True)
            return
        today = L.today_str()
        allx = _all(p)
        dates = sorted((k for k in allx if k < today), reverse=True)[:25]
        if not dates:
            await interaction.response.send_message('아직 지난 일지가 없어요. 내일부터 볼 수 있어요!', ephemeral=True)
            return
        farms = pc.farm_count(p['user_name'])
        opts = []
        for k in dates:
            dk = allx[k]
            done, _ = homework({**new_day(), **dk}, farms)
            wd = WEEK[datetime(int(k[:4]), int(k[4:6]), int(k[6:8])).weekday()]
            opts.append(discord.SelectOption(label=f'{int(k[4:6])}월 {int(k[6:8])}일 ({wd})', value=k, emoji='📔',
                                             description=f"+{dk.get('earn', 0)}P · 숙제 {done}/{HOMEWORK}"))
        sel = discord.ui.Select(placeholder='날짜를 골라주세요', options=opts)

        async def pick(i):
            k = sel.values[0]
            dk = {**new_day(), **allx.get(k, {})}
            await i.response.edit_message(content=None, embed=build(p, k, dk, farms, today=False,
                                                                     bot_icon=pc.bot_icon()), view=v)
        sel.callback = pick
        v = discord.ui.View(timeout=600)
        v.add_item(sel)
        await interaction.response.send_message(f"📅 **{p['user_name']}님의 지난 일지** · 최근 {len(dates)}일", view=v, ephemeral=True)


class DiaryView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(PastButton())
