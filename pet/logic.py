'''
* 마커 몽글이 — 규칙과 계산만 모아둔 곳 (디스코드·시트와 무관 → 숫자 조정은 여기만 고치면 됨)
*   펫 기록은 dict 한 개 (시트 pet 탭 한 줄과 같음). 날짜는 'YYYYMMDD' 문자열.
'''
import random
from datetime import datetime, timedelta

# ── 종 · 등급 ──
SPECIES = {   # 키: 그림 파일 앞부분 (pet/images/{키}_2.png …)
    'maltese': '말티즈',
    'corgi': '웰시코기',
    'pomeranian': '포메라니안',
    'dachshund': '닥스훈트',
    'poodle': '갈색푸들',
    'cheesecat': '치즈냥이',
    'britishlh': '브리티시롱헤어',
    'hiddenfox': '별빛여우',        # ★ 히든펫
}
GRADES = ['common', 'rare', 'unique', 'legendary', 'prestige', 'mythology']   # 낮음 → 높음
GRADE_KO = {'common': '일반', 'rare': '레어', 'unique': '유니크',
            'legendary': '레전더리', 'prestige': '프레스티지', 'mythology': '미솔로지'}
PROB_BASE = [45, 28, 15, 7, 4, 1]     # 등급 확률 (%) — 모두 같음
PROB_LUCK = [30, 30, 20, 11, 6, 3]    # 🧪 행운 포션을 가진 채로 다 자라면 (레전더리 이상 12% → 20%)
SPECIES_CHARM = (35, 60)              # ⚗️ 종류 포션: 알이 깨질 때 고른 종이 나올 확률 (%) — 깨질 때마다 이 사이에서 랜덤 · 히든 3% 는 그대로
CHARM_TXT = f'{SPECIES_CHARM[0]}~{SPECIES_CHARM[1]}%'
PITY_COMMON = 3                       # 일반 연속 N번 → 다음은 레어 이상
PITY_LEGEND = 10                      # N마리 동안 레전더리 이상 없음 → 다음은 레전더리 이상

# ── ✦ 히든펫 ── 알을 받을 때 HIDDEN_RATE% 확률. 4단계는 6등급 대신 모습 3가지 (천장과 무관)
HIDDEN = 'hiddenfox'
GIFT_HIDDEN = 'hiddenfox'             # 🏆 꽁꽁이 토벌 1위 히든 확정 알 — 히든이 늘어나도(1/7 노을판다) 언제 깨든 항상 별빛여우
HIDDEN_RATE = 3                       # %
HIDDEN_GRADES = ['h1', 'h2', 'h3']    # 그림: hiddenfox_h1.png (리본) · _h2 (한복) · _h3 (사람 모습)
HIDDEN_PROB = [60, 30, 10]
GRADE_KO.update({'h1': '리본', 'h2': '꽃한복', 'h3': '소녀'})   # 이름 임시
NORMAL_SPECIES = [k for k in SPECIES if k != HIDDEN]

# ── 🎄 시즌 몽글이 (크리스마스) ── 상점의 크리스마스 알에서만 · 등급은 시즌 레어 고정 · 중복 없이
#   그림: pet/images/x_{종}_xrare.png (다 자란 모습). 2·3단계는 원래 종 그림을 씀
XMAS = {'x_maltese': '크리스마스 말티즈', 'x_corgi': '크리스마스 웰시코기', 'x_pomeranian': '크리스마스 포메라니안',
        'x_dachshund': '크리스마스 닥스훈트', 'x_poodle': '크리스마스 갈색푸들', 'x_cheesecat': '크리스마스 치즈냥이',
        'x_britishlh': '크리스마스 브리티시롱헤어'}
XMAS_EGG_EMOJI = '<:xmas_egg:1579829529851994182>'   # 🎄 서버 이모지 (크리스마스 알)
XMAS_GRADE = 'xrare'
GRADE_KO[XMAS_GRADE] = '시즌 레어'
SEASON_START, SEASON_END = '20261209', '20270107'   # 크리스마스 시즌: 12/9 00:00 ~ 1/6 23:59 (END 는 포함 안 함)
SPECIES_ALL = {**SPECIES, **XMAS}


def season_open(today):
    return SEASON_START <= str(today) < SEASON_END


def sp_name(sp):
    return SPECIES_ALL.get(sp, sp)


def xmas_got(p):
    return [x for x in str(p.get('xmas_got') or '').split(',') if x in XMAS]


# 🏆 꽁꽁이 토벌 TOP 3 보상 — 확정 알 (gift_egg)
GIFT_EGG = {'hidden': '★ 히든 확정 알', 'prestige': '프레스티지 이상 확정 알', 'legendary': '레전더리 이상 확정 알'}


def grades_of(species):
    if species in XMAS:
        return [XMAS_GRADE]
    return HIDDEN_GRADES if species == HIDDEN else GRADES


def is_top(grade):
    '''🌟 로 축하할 등급 — 레전더리 이상 또는 히든'''
    return grade in HIDDEN_GRADES or (grade in GRADES and GRADES.index(grade) >= 3)

# ── 성장 ──
EXP = {'rice': 10, 'special': 30, 'wash': 3, 'snack': 3}
STAGE_AT = [0, 20, 80, 180]           # 누적 경험치: 2단계 20 · 3단계 80 · 4단계 180
STAGE_NAME = {1: '수수께끼 알', 2: '빼꼼 아기', 3: '아기', 4: '다 자란'}
PLAY_MIN = 30                         # 통화 N분 = POINT['voice'] 포인트
PLAY_DAY_MAX = 12                     # 통화 포인트 하루 최대 횟수 (혼자 6시간 · 깐부와 함께면 3시간)
BUDDY_BOOST = 2                       # 깐부와 같은 음성채널이면 통화 시간이 N배로 쌓임 (30분 → 15분)
SNACK_RECV_MAX = 3                    # 하루에 받을 수 있는 간식
SNACK_GIVE_MAX = 3                    # 하루에 줄 수 있는 간식 (서로 다른 펫에게)
STOCK_MAX = {'rice': 7, 'special': 4}   # 모아둘 수 있는 최대 개수 (상점에서 이만큼까지 살 수 있음)
SAD_DAYS = 3                          # N일 동안 돌봄이 없으면 시무룩 (주인 돌봄 경험치 절반)

FOOD_KO = {'rice': '🍚 밥', 'special': '🍖 특식'}

# ── 🪙 몽글 포인트 · 상점 ── 1P = 경험치 1 (밥 10P = +10, 특식 30P = +30)
POINT = {'check': 10,                 # 그날 첫 길퀘 체크 (하루 1번)
         'capture': 50,               # 점령 참여 (일주일에 1번이라 혜택으로 크게)
         'voice': 4,                  # 통화 PLAY_MIN 분마다 (하루 PLAY_DAY_MAX 번)
         'event': 10,                 # 깜짝 이벤트 당첨
         'like': 2}                   # 몽글이 농장 좋아요 1번마다 (농장마다 하루 1번)
PRICE = {'rice': 10, 'special': 30, 'rename': 60, 'bg': 120, 'luck': 80, 'sp_charm': 80, 'farm_bg': 150, 'xmas_egg': 60}
NAME_MAX = 6                          # 펫 이름 최대 글자 수
# 카드 배경 — 그림 pet/backgrounds/{키}.jpg (1200×520) · 색 테마는 pet/render.py THEMES. 여기 적힌 순서대로 상점에 나옴
BACKGROUNDS = {   # 키: (이모지, 이름, 한 줄 설명)
    'meadow': ('🌼', '봄 들판 피크닉', '햇살 가득 초록 들판과 딸기 바구니'),
    'sakura': ('🌸', '벚꽃 동산', '꽃잎 흩날리는 하늘 위 분홍 성'),
    'autumn': ('🍁', '가을 노을', '호숫가 단풍과 따뜻한 등불'),
    'night': ('🌙', '달빛 밤하늘', '보름달과 별똥별이 쏟아지는 밤'),
    'aurora': ('❄️', '겨울 오로라', '눈 덮인 호수 위 춤추는 오로라'),
    'ocean': ('🫧', '바닷속', '햇빛이 일렁이는 산호초 바다'),
    'xmas': ('🎄', '성탄 밤하늘', '꽁꽁이 토벌 보상 · 눈 내리는 성탄 밤'),
}
REWARD_ONLY = {'xmas'}                # 상점에서 팔지 않는 보상 전용 배경 (카드 · 농장 공통)


# 농장 배경 — 그림 pet/farm_bgs/{키}.jpg (1600×900). 기본은 pet/images/farm_bg.jpg (봄 피크닉)
FARM_BGS = {
    'autumn': ('🍁', '가을 수확 농장', '노을빛 들판과 단풍 · 호박 바구니'),
    'winter': ('❄️', '오로라 설원 농장', '눈 덮인 들판 위 오로라 · 반짝이는 수정'),
    'lavender': ('🌸', '라벤더 꽃밭 농장', '분홍 · 보라 꽃이 가득한 들판'),
    'sky': ('🌈', '하늘섬 농장', '구름 위 떠 있는 섬 · 무지개와 하늘 성'),
    'star': ('🌌', '별빛 천문대 농장', '은하수 아래 별빛 정원과 천문대'),
    'sea': ('🐚', '바닷속 산호 농장', '햇빛 일렁이는 산호 정원 · 진주 조개'),
    'xmas': ('🎄', '구름 위 크리스마스 마을', '꽁꽁이 토벌 보상 · 구름 위 눈 마을'),
}


def farm_bg_name(key):
    if not key:
        return '🌼 기본 농장'
    e, n, _ = FARM_BGS.get(key, ('🏡', key, ''))
    return f'{e} {n}'


def owned_farm_bg(p):
    return [x for x in str(p['farm_bg_own']).split(',') if x]


def bg_name(key):
    if not key:
        return '🌌 기본 배경'
    e, n, _ = BACKGROUNDS.get(key, ('🖼️', key, ''))
    return f'{e} {n}'

FIELDS = ['user_name', 'discord_id', 'species', 'stage', 'exp', 'grade',
          'rice', 'special', 'play',
          'rice_date', 'wash_date', 'play_date', 'play_min', 'play_given',
          'snack_date', 'snack_cnt', 'given_date', 'given_list', 'last_care',
          'q_wash', 'q_snack', 'q_special', 'egg_date', 'done_date',
          'common_streak', 'since_legend', 'total_raised', 'msg_id', 'thread_id',
          'buddy', 'buddy_date', 'bonus_upto', 'point', 'pet_name', 'bg', 'bg_own',
          'farm_msg', 'likes', 'like_date', 'like_list', 'farm_pets', 'rename_cnt', 'luck', 'sp_charm', 'farm_bg', 'farm_bg_own',
          'xmas_egg', 'xmas_got', 'gift_egg', 'diary', 'diary_msg', 'diary_clean']
INT_FIELDS = {'xmas_egg', 'bonus_upto', 'point', 'likes', 'rename_cnt', 'luck', 'stage', 'exp', 'rice', 'special', 'play', 'play_min', 'play_given', 'snack_cnt',
              'q_wash', 'q_snack', 'q_special', 'common_streak', 'since_legend', 'total_raised'}


def _days(a, b):
    try:
        return (datetime.strptime(str(b), '%Y%m%d') - datetime.strptime(str(a), '%Y%m%d')).days
    except Exception:
        return 0


def normalize(rec):
    '''시트에서 읽은 문자열 → 숫자 필드는 int'''
    out = {f: rec.get(f, '') for f in FIELDS}
    for f in INT_FIELDS:
        try:
            out[f] = int(float(str(out[f]).strip() or 0))
        except ValueError:
            out[f] = 0
    out['stage'] = max(1, out['stage'])
    return out


def new_egg(name, discord_id, today, prev=None, rnd=random):
    '''새 알 — 종은 아직 안 정함 (알이 깨지는 2단계 순간에 뽑음 → 시트에도 미리 안 보임). 천장 기록·인벤토리는 이어감'''
    p = normalize({'user_name': name, 'discord_id': discord_id})
    p.update(species='', stage=1, egg_date=today, last_care=today)
    if prev:   # 이름(pet_name)만 새로 — 포인트·배경·먹이·이름 변경권·천장 기록은 이어감
        for f in ('rice', 'special', 'point', 'bg', 'bg_own', 'farm_msg', 'likes', 'like_date', 'like_list', 'farm_pets', 'rename_cnt', 'luck', 'sp_charm', 'farm_bg', 'farm_bg_own',
                  'xmas_egg', 'xmas_got', 'gift_egg', 'diary', 'diary_msg', 'diary_clean', 'rice_date', 'wash_date', 'play_date', 'play_min', 'play_given',
                  'snack_date', 'snack_cnt', 'given_date', 'given_list', 'common_streak', 'since_legend',
                  'total_raised', 'msg_id', 'thread_id', 'buddy', 'buddy_date', 'bonus_upto'):
            p[f] = prev[f]
    return p


def roll_species(rnd=random, pick=''):
    '''알이 깨질 때(2단계) 종 결정 — 히든 HIDDEN_RATE%, 나머지는 일반 종이 똑같이.
    pick(⚗️ 종류 포션)이 있으면 히든이 아닐 때 SPECIES_CHARM 사이 랜덤 % 로 그 종, 아니면 나머지 종 중에서'''
    if rnd.random() * 100 < HIDDEN_RATE:
        return HIDDEN
    if pick in NORMAL_SPECIES:
        if rnd.random() * 100 < rnd.randint(*SPECIES_CHARM):
            return pick
        return rnd.choice([s for s in NORMAL_SPECIES if s != pick])
    return rnd.choice(NORMAL_SPECIES)


def species_ko(p, reveal=None):
    if reveal is None:
        reveal = p['stage'] >= 2
    if not reveal:
        return '???'
    if p['species'] in XMAS and p['stage'] < 4:          # 🎄 시즌 몽글이는 2·3단계까지 원래 종처럼 — 다 자랄 때 공개
        return SPECIES.get(p['species'][2:], '???')
    return SPECIES_ALL.get(p['species'], '???')


def pet_title(p, reveal=None):
    '''카드·일지용 이름 — 이름 변경권을 쓴 펫만 「종·이름」'''
    sp = species_ko(p, reveal)
    return f"{sp}·{p['pet_name']}" if p['pet_name'] and sp != '???' else sp


def migrate(p):
    '''예전 놀아주기 재고 → 포인트로 바꿈 (1개 = POINT['voice']P). 바뀌었으면 True'''
    if p['play'] > 0:
        p['point'] += p['play'] * POINT['voice']
        p['play'] = 0
        return True
    return False


def owned_bg(p):
    return [x for x in str(p['bg_own']).split(',') if x]


def check_name(text):
    '''이름 검사 → (정리된 이름, 오류 문구)'''
    t = ' '.join(str(text).split())
    if not t:
        return '', '이름을 적어주세요.'
    if len(t) > NAME_MAX:
        return '', f'이름은 {NAME_MAX}글자까지예요.'
    if any(c in t for c in '·@#`*_~|<>'):
        return '', '이름에 쓸 수 없는 글자가 있어요.'
    return t, ''


def buy_charm(p, item, pick=''):
    '''🧪 행운 포션(luck) / ⚗️ 종류 포션(sp_charm, pick=종 키) → (성공, 문구)'''
    cost = PRICE[item]
    if item == 'luck' and p['luck']:
        return False, '🧪 행운 포션을 이미 가지고 있어요. 몽글이가 다 자랄 때 쓰여요!'
    if item == 'sp_charm':
        if p['sp_charm']:
            return False, f"⚗️ {SPECIES.get(p['sp_charm'], '')} 포션을 이미 가지고 있어요. 다음에 알이 깨질 때 쓰여요!"
        if pick not in NORMAL_SPECIES:
            return False, '종류를 골라주세요.'
    if p['point'] < cost:
        return False, f"포인트가 부족해요. (필요 {cost}P · 보유 {p['point']}P)"
    p['point'] -= cost
    if item == 'luck':
        p['luck'] = 1
        when = '지금 키우는 몽글이가 다 자랄 때' if p['stage'] < 4 else '다음 몽글이가 다 자랄 때'
        return True, f"🧪 행운 포션을 샀어요! {when} 레전더리 이상 확률이 12% → 20%로 올라가요 (-{cost}P · 남은 {p['point']}P)"
    p['sp_charm'] = pick
    when = '지금 알이 깨질 때' if p['stage'] == 1 else '다음 알이 깨질 때'
    return True, (f"⚗️ {SPECIES[pick]} 포션을 샀어요! {when} {SPECIES[pick]} 확률이 {CHARM_TXT}로 올라가요 "
                  f"(-{cost}P · 남은 {p['point']}P)")


def charm_text(p):
    out = []
    if p.get('xmas_egg'):
        out.append('크리스마스 알')
    if p.get('gift_egg') in GIFT_EGG:
        out.append(GIFT_EGG[p['gift_egg']])
    if p['luck']:
        out.append('행운 포션')
    if p['sp_charm']:
        out.append(f"{SPECIES.get(p['sp_charm'], '')} 포션")
    return ' · '.join(out)


def buy_xmas_egg(p, today):
    '''🎁 크리스마스 알 (시즌 상점) → (성공, 문구). 1개만 보관 · 이미 만난 종은 다시 안 나옴'''
    if not season_open(today):
        return False, '🎄 크리스마스 시즌 상점이 닫혔어요.'
    if p['xmas_egg']:
        return False, f'{XMAS_EGG_EMOJI} 크리스마스 알을 이미 가지고 있어요. 알이 깨지면 또 살 수 있어요!'
    got = xmas_got(p)
    if len(got) >= len(XMAS):
        return False, f'🎄 크리스마스 몽글이 {len(XMAS)}마리를 모두 모았어요! 더 살 수 없어요'
    cost = PRICE['xmas_egg']
    if p['point'] < cost:
        return False, f"포인트가 부족해요. (필요 {cost}P · 보유 {p['point']}P)"
    p['point'] -= cost
    p['xmas_egg'] = 1
    when = ('**지금 알**이 다 자랄 때 크리스마스 몽글이로 변신해요' if p['stage'] == 1 and not p['species']
            else '**다음 알**이 크리스마스 알로 와요 · 다 자랄 때 크리스마스 몽글이로 변신해요')
    return True, (f"{XMAS_EGG_EMOJI} **크리스마스 알**을 샀어요! {when}\n(-{cost}P · 남은 포인트 {p['point']}P)\n"
                  f"-# 아직 못 만난 크리스마스 몽글이 {len(XMAS) - len(got)} / {len(XMAS)}")


def buy(p, item, today=None):
    '''상점 구매 (밥·특식) → (성공, 문구)'''
    cost = PRICE[item]
    if p[item] >= STOCK_MAX[item]:
        return False, f"{FOOD_KO[item]}은 {STOCK_MAX[item]}개까지 모아둘 수 있어요. 먼저 먹여주세요!"
    if p['point'] < cost:
        return False, f"포인트가 부족해요. (필요 {cost}P · 보유 {p['point']}P)"
    p['point'] -= cost
    p[item] += 1
    return True, f"{FOOD_KO[item]} 1개를 샀어요! (-{cost}P · 남은 포인트 {p['point']}P)"


def image_key(p):
    if p['stage'] == 1:
        return 'x_egg' if p.get('xmas_egg') else 'egg_1'    # 🎁 크리스마스 알 (2단계는 x_종_2 · 3단계는 원래 종 그림)
    if p['stage'] == 4 and p['grade']:
        return f"{p['species']}_{p['grade']}"
    return f"{p['species']}_{p['stage']}"


def is_sad(p, today):
    return p['stage'] < 4 and bool(p['last_care']) and _days(p['last_care'], today) >= SAD_DAYS


def can_wash(p, today):
    return p['stage'] < 4 and p['wash_date'] != today


def snack_left_recv(p, today):
    return SNACK_RECV_MAX - (p['snack_cnt'] if p['snack_date'] == today else 0)


def given_today(p, today):
    if p['given_date'] != today or not p['given_list']:
        return []
    return [x for x in str(p['given_list']).split(',') if x]


def grade_probs(p, today):
    probs = list(PROB_LUCK if p['luck'] else PROB_BASE)
    if p['since_legend'] >= PITY_LEGEND:
        probs = [0, 0, 0] + probs[3:]
    elif p['common_streak'] >= PITY_COMMON:
        probs = [0] + probs[1:]
    s = sum(probs)
    return [x / s * 100 for x in probs]


def roll_grade(p, today, rnd=random):
    if p['species'] in XMAS:     # 🎄 시즌 몽글이 — 시즌 레어 고정 (천장 기록 · 포션은 그대로)
        p['grade'], p['done_date'] = XMAS_GRADE, today
        p['total_raised'] += 1
        return XMAS_GRADE
    if p.get('gift_egg') in ('prestige', 'legendary') and p['species'] != HIDDEN:   # 🏆 토벌 확정 알
        lo = GRADES.index(p['gift_egg'])
        grade = rnd.choices(GRADES[lo:], weights=PROB_BASE[lo:])[0]
        p['_gift_used'] = p['gift_egg']
        p['gift_egg'] = ''
        p['grade'], p['done_date'] = grade, today
        p['common_streak'], p['since_legend'] = 0, 0
        p['total_raised'] += 1
        return grade
    if p['species'] == HIDDEN:   # 히든은 모습 3가지 중 하나 (천장 기록은 그대로 둠)
        grade = rnd.choices(HIDDEN_GRADES, weights=HIDDEN_PROB)[0]
        p['grade'], p['done_date'] = grade, today
        p['total_raised'] += 1
        return grade
    grade = rnd.choices(GRADES, weights=grade_probs(p, today))[0]
    if p['luck']:                                       # 🧪 행운 포션은 다 자랄 때 사라짐 (히든이면 다음 몽글이로)
        p['luck'] = 0
        p['_luck_used'] = True
    p['grade'] = grade
    p['common_streak'] = p['common_streak'] + 1 if grade == 'common' else 0
    p['since_legend'] = 0 if GRADES.index(grade) >= 3 else p['since_legend'] + 1
    p['done_date'] = today
    p['total_raised'] += 1
    return grade


def add_exp(p, amount, today, rnd=random):
    '''경험치 추가 → 단계가 오르면 이벤트 목록 반환 [('stage', 2), ('grade', 'rare')]'''
    events = []
    if p['stage'] >= 4:
        return events
    p['exp'] += amount
    while p['stage'] < 4 and p['exp'] >= STAGE_AT[p['stage']]:
        p['stage'] += 1
        if p['stage'] == 2 and not p['species'] and p.get('xmas_egg'):   # 🎁 크리스마스 알 — 아직 못 만난 종 중에서
            got = xmas_got(p)
            left = [s for s in XMAS if s not in got]
            p['xmas_egg'] = 0
            if left:
                p['species'] = rnd.choice(left)
                p['xmas_got'] = ','.join(got + [p['species']])
                p['_xmas_hatch'] = True
        if p['stage'] == 2 and not p['species'] and p.get('gift_egg') == 'hidden':   # 🏆 토벌 1위 — 히든 확정
            p['species'] = GIFT_HIDDEN
            p['gift_egg'] = ''
            p['_gift_used'] = 'hidden'
        if p['stage'] == 2 and not p['species']:
            pick = p['sp_charm']
            p['species'] = roll_species(rnd, pick)
            if pick:                                    # ⚗️ 종류 포션은 알이 깨질 때 사라짐
                p['sp_charm'] = ''
                p['_sp_charm_used'] = (pick, p['species'] == pick)
        events.append(('stage', p['stage']))
        if p['stage'] == 4:
            events.append(('grade', roll_grade(p, today, rnd)))
    return events


# ── 버튼 행동 ──  반환: (성공, 안내 문구, 얻은 경험치, 단계 이벤트)
def care(p, kind, today, rnd=random):
    '''주인이 주는 밥·특식·놀아주기·씻기기'''
    if p['stage'] >= 4:
        return False, '다 자란 펫이에요. 새 알을 받아 다시 키워주세요!', 0, []
    if kind == 'wash':
        if p['wash_date'] == today:
            return False, '오늘은 이미 씻겼어요. 내일 또 씻겨주세요!', 0, []
        p['wash_date'] = today
        p['q_wash'] += 1
    else:
        if p[kind] <= 0:
            return False, (f"{FOOD_KO[kind]}이 없어요. 🛒 상점에서 {PRICE[kind]}P로 살 수 있어요! "
                           f"(보유 {p['point']}P)"), 0, []
        p[kind] -= 1
        if kind == 'special':
            p['q_special'] += 1
    gain = EXP[kind]
    sad = is_sad(p, today)
    if sad:
        gain = max(1, gain // 2)
    p['last_care'] = today
    events = add_exp(p, gain, today, rnd)
    note = ''
    over = p['exp'] - STAGE_AT[-1]
    if kind in ('rice', 'special') and p['stage'] >= 4 and over > 0:   # 다 자라고 남은 경험치 → 포인트로 돌려줌
        back = min(over, gain)
        p['exp'] -= back
        p['point'] += back
        note = f' (다 자라고 남은 경험치 {back} → 🪙 {back}P 돌려받았어요)'
    return True, ('시무룩해서 절반만 받았어요… ' if sad else '') + f'+{gain}' + note, gain, events


def snack(p, giver, today, rnd=random):
    '''다른 길드원이 주는 간식 — giver 는 주는 사람의 펫 기록 (없으면 None) / 이름'''
    gname = giver if isinstance(giver, str) else giver['user_name']
    if gname == p['user_name']:
        return False, '내 펫에게는 간식을 줄 수 없어요. 다른 길드원 펫에게 주세요!', 0, [], False
    if p['stage'] >= 4:
        return False, '다 자란 펫이에요. 새 알이 생기면 간식을 주세요!', 0, [], False
    if snack_left_recv(p, today) <= 0:
        return False, f"{p['user_name']}님의 펫은 오늘 간식을 {SNACK_RECV_MAX}개 다 받았어요.", 0, [], False
    if not isinstance(giver, str):
        given = given_today(giver, today)
        if p['user_name'] in given:
            return False, '이 펫에게는 오늘 이미 간식을 줬어요.', 0, [], False
        if len(given) >= SNACK_GIVE_MAX:
            return False, f'오늘 줄 수 있는 간식 {SNACK_GIVE_MAX}개를 다 줬어요. 내일 또 주세요!', 0, [], False
        giver['given_date'] = today
        giver['given_list'] = ','.join(given + [p['user_name']])
    was_sad = is_sad(p, today)
    p['snack_cnt'] = (p['snack_cnt'] if p['snack_date'] == today else 0) + 1
    p['snack_date'] = today
    p['q_snack'] += 1
    p['last_care'] = today
    events = add_exp(p, EXP['snack'], today, rnd)
    return True, f"+{EXP['snack']}", EXP['snack'], events, was_sad


# ── 🏆 도감 랭킹 점수 ── 다 키운 몽글이마다 등급 점수 (같은 펫 여러 번 = 여러 번 더함)
RANK_PTS = {'common': 1, 'rare': 2, 'unique': 4, 'legendary': 8, 'prestige': 12, 'mythology': 20,
            'h1': 15, 'h2': 20, 'h3': 30, XMAS_GRADE: 2}


def rank_rows(book):
    '''{닉네임: [기록…]} → [(닉네임, 점수, 마리 수, {등급: 개수}, 대표(species, grade))] 점수 높은 순'''
    out = []
    for name, rows in book.items():
        cnt, best = {}, None
        for sp, gr, *_ in rows:
            if gr not in RANK_PTS:
                continue
            cnt[gr] = cnt.get(gr, 0) + 1
            if best is None or RANK_PTS[gr] > RANK_PTS[best[1]]:
                best = (sp, gr)
        if cnt:
            out.append((name, sum(RANK_PTS[g] * c for g, c in cnt.items()), sum(cnt.values()), cnt, best))
    out.sort(key=lambda r: (-r[1], -r[2], r[0]))
    return out


# ── 몽글이 농장 배치 ── 도감 기록(다 키운 펫) 중 최대 FARM_MAX 마리를 골라 농장에 세움
FARM_MAX = 10
_RANK = {g: i for i, g in enumerate(GRADES)}
_RANK.update({g: 10 for g in HIDDEN_GRADES})
_RANK[XMAS_GRADE] = 1.5


def farm_key(sp, gr, nm=''):
    return f'{sp}:{gr}:{nm}'


def farm_label(sp, gr, nm=''):
    '''농장 이름표 — 이름이 있으면 이름, 없으면 종 (히든은 이름을 숨김)'''
    if nm:
        return nm
    return '★ 히든' if sp == HIDDEN else sp_name(sp)


def rename_farm_key(p, old, new, book):
    '''다 키운 펫 이름이 바뀌면 농장 배치 목록도 맞춤 — 같은 이름표의 다른 펫이 남아 있으면 둘 다 둠'''
    picked = [k for k in str(p.get('farm_pets') or '').split(',') if k]
    if old not in picked or old == new:
        return
    still = any(farm_key(b[0], b[1], b[3] if len(b) > 3 else '') == old for b in book)
    if still:
        if new not in picked and len(picked) < FARM_MAX:
            picked.append(new)
    else:
        picked = [new if k == old else k for k in picked]
    p['farm_pets'] = ','.join(dict.fromkeys(picked))


def farm_choices(book):
    '''고를 수 있는 몽글이 — 같은 종·등급·이름은 하나로 묶음 (×N). 높은 등급 → 최근 순
    반환: [(key, species, grade, name, 마지막 날짜, 개수)]'''
    seen = {}
    for sp, gr, dt, *rest in book:
        nm = rest[0] if rest else ''
        k = farm_key(sp, gr, nm)
        c, last = seen.get(k, (0, ''))
        seen[k] = (c + 1, max(last, str(dt)))
    out = []
    for k, (c, last) in seen.items():
        sp, gr, nm = k.split(':', 2)
        out.append((k, sp, gr, nm, last, c))
    out.sort(key=lambda x: x[4], reverse=True)
    out.sort(key=lambda x: _RANK.get(x[2], 0), reverse=True)
    return out


def farm_lineup(p, book):
    '''농장에 세울 몽글이 [(species, grade, name)] — 고른 게 없으면 높은 등급 순으로 FARM_MAX 마리 자동'''
    ch = farm_choices(book)
    by = {c[0]: c for c in ch}
    picked = [k for k in str(p.get('farm_pets') or '').split(',') if k in by]
    rows = [by[k] for k in picked] if picked else ch
    rows = sorted(rows[:FARM_MAX], key=lambda x: _RANK.get(x[2], 0), reverse=True)
    return [(c[1], c[2], c[3]) for c in rows]


# ── 몽글이 농장 좋아요 ──
def liked_today(p, today):
    if p['like_date'] != today or not p['like_list']:
        return []
    return [x for x in str(p['like_list']).split(',') if x]


def like(target, giver, today):
    '''giver(펫 기록)가 target 농장에 좋아요 — 농장마다 하루 1번, 누를 때마다 giver 에게 POINT['like'].
    반환: (성공, 문구, 받은 포인트)'''
    if giver['user_name'] == target['user_name']:
        return False, '내 농장에는 좋아요를 누를 수 없어요. 다른 길드원 농장에 눌러주세요!', 0
    done = liked_today(giver, today)
    if target['user_name'] in done:
        return False, f"{target['user_name']}님 농장에는 오늘 이미 좋아요를 눌렀어요. 내일 또 눌러주세요!", 0
    giver['like_date'] = today
    giver['like_list'] = ','.join(done + [target['user_name']])
    target['likes'] += 1
    got = POINT['like']
    giver['point'] += got
    return True, f"❤️ {target['user_name']}님 농장에 좋아요! (좋아요 {target['likes']}개)", got


# ── 포인트 지급 (길드 활동) ──
def grant_check(p, today):
    '''그날 첫 /체크 → POINT['check'] (하루 1번만). 받은 포인트 반환 (0 = 오늘 이미 받음)'''
    if p['rice_date'] == today:
        return 0
    p['rice_date'] = today
    p['point'] += POINT['check']
    return POINT['check']


def grant_capture(p):
    p['point'] += POINT['capture']
    return POINT['capture']


def add_voice_minutes(p, minutes, today):
    '''통화 시간 누적 → PLAY_MIN 분마다 POINT['voice'] (하루 PLAY_DAY_MAX 번까지). 새로 생긴 횟수 반환'''
    if p['play_date'] != today:
        p['play_date'], p['play_min'], p['play_given'] = today, 0, 0
    p['play_min'] += minutes
    can = min(PLAY_DAY_MAX, p['play_min'] // PLAY_MIN) - p['play_given']
    if can <= 0:
        return 0
    p['play_given'] += can
    p['point'] += can * POINT['voice']
    return can


def assign_buddies(names, today):
    '''오늘의 깐부 — 날짜로 섞어 2명씩 짝 (서로가 서로의 깐부). 홀수면 남은 1명은 아무나 1명을 깐부로.
    날짜가 같으면 몇 번을 계산해도 같은 결과 (봇이 재시작해도 그대로)'''
    rnd = random.Random(f'kkanbu-{today}')
    lst = sorted(names)
    rnd.shuffle(lst)
    out = {}
    for i in range(0, len(lst) - 1, 2):
        out[lst[i]], out[lst[i + 1]] = lst[i + 1], lst[i]
    if len(lst) % 2 and len(lst) > 1:
        out[lst[-1]] = rnd.choice(lst[:-1])
    return out


def late_buddy(name, names, today):
    '''오늘 중간에 알을 받은 사람 — 아무나 1명을 깐부로 (한쪽 방향)'''
    others = sorted(n for n in names if n != name)
    return random.Random(f'kkanbu-{today}-{name}').choice(others) if others else ''


# ── 다 키운 축하 선물 (등급별) ──
GRADE_BONUS = {'common': 10, 'rare': 10, 'unique': 20, 'legendary': 20,
               'prestige': 30, 'mythology': 30, 'h1': 30, 'h2': 30, 'h3': 30, XMAS_GRADE: 10}


def give_bonus(p, grade):
    '''포인트 지급 → 안내 문구 반환'''
    n = GRADE_BONUS.get(grade, 10)
    p['point'] += n
    return f'🪙 {n}P'


def can_new_egg(p, today):
    '''다 자라면(4단계) 바로 새 알을 받을 수 있음'''
    return p['stage'] >= 4


def progress(p):
    '''(현재 단계 안에서 쌓은 경험치, 다음 단계까지 필요한 양)'''
    if p['stage'] >= 4:
        return 1, 1
    lo, hi = STAGE_AT[p['stage'] - 1], STAGE_AT[p['stage']]
    return p['exp'] - lo, hi - lo


def today_str():
    from util.dates import KST
    return datetime.now(KST).strftime('%Y%m%d')


def yesterday(today):
    return (datetime.strptime(today, '%Y%m%d') - timedelta(days=1)).strftime('%Y%m%d')
