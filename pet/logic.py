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
    'dachshund': '닥스훈트·태태',
    'poodle': '갈색푸들·모띠',
    'cheesecat': '치즈냥이·오뎅',
    'britishlh': '브리티시롱헤어',
    'hiddenfox': '별빛여우',        # ★ 히든펫
}
GRADES = ['common', 'rare', 'unique', 'legendary', 'prestige', 'mythology']   # 낮음 → 높음
GRADE_KO = {'common': '일반', 'rare': '레어', 'unique': '유니크',
            'legendary': '레전더리', 'prestige': '프레스티지', 'mythology': '미솔로지'}
PROB_BASE = [45, 28, 15, 7, 4, 1]     # 기본 확률 (%)
PROB_MAX = [30, 30, 20, 11, 6, 3]     # 정성 점수 100% 일 때
PITY_COMMON = 3                       # 일반 연속 N번 → 다음은 레어 이상
PITY_LEGEND = 10                      # N마리 동안 레전더리 이상 없음 → 다음은 레전더리 이상

# ── ✦ 히든펫 ── 알을 받을 때 HIDDEN_RATE% 확률. 4단계는 6등급 대신 모습 3가지 (천장·정성 점수와 무관)
HIDDEN = 'hiddenfox'
HIDDEN_RATE = 3                       # %
HIDDEN_GRADES = ['h1', 'h2', 'h3']    # 그림: hiddenfox_h1.png (리본) · _h2 (한복) · _h3 (사람 모습)
HIDDEN_PROB = [60, 30, 10]
GRADE_KO.update({'h1': '리본', 'h2': '꽃한복', 'h3': '소녀'})   # 이름 임시
NORMAL_SPECIES = [k for k in SPECIES if k != HIDDEN]


def grades_of(species):
    return HIDDEN_GRADES if species == HIDDEN else GRADES


def is_top(grade):
    '''🌟 로 축하할 등급 — 레전더리 이상 또는 히든'''
    return grade in HIDDEN_GRADES or (grade in GRADES and GRADES.index(grade) >= 3)

# ── 성장 ──
EXP = {'rice': 10, 'special': 30, 'play': 4, 'wash': 3, 'snack': 3}
STAGE_AT = [0, 20, 80, 180]           # 누적 경험치: 2단계 20 · 3단계 80 · 4단계 180
STAGE_NAME = {1: '수수께끼 알', 2: '빼꼼 아기', 3: '아기', 4: '다 자란'}
PLAY_MIN = 30                         # 통화 N분 = 놀아주기 1개
PLAY_DAY_MAX = 12                     # 놀아주기 하루 최대 (혼자 6시간 · 깐부와 함께면 3시간)
BUDDY_BOOST = 2                       # 깐부와 같은 음성채널이면 통화 시간이 N배로 쌓임 (30분 → 15분)
SNACK_RECV_MAX = 3                    # 하루에 받을 수 있는 간식
SNACK_GIVE_MAX = 3                    # 하루에 줄 수 있는 간식 (서로 다른 펫에게)
STOCK_MAX = {'rice': 7, 'special': 4, 'play': 24}   # 모아둘 수 있는 최대 개수
SAD_DAYS = 3                          # N일 동안 돌봄이 없으면 시무룩 (주인 돌봄 경험치 절반)

FIELDS = ['user_name', 'discord_id', 'species', 'stage', 'exp', 'grade',
          'rice', 'special', 'play',
          'rice_date', 'wash_date', 'play_date', 'play_min', 'play_given',
          'snack_date', 'snack_cnt', 'given_date', 'given_list', 'last_care',
          'q_wash', 'q_snack', 'q_special', 'egg_date', 'done_date',
          'common_streak', 'since_legend', 'total_raised', 'msg_id', 'thread_id',
          'buddy', 'buddy_date', 'bonus_upto']
INT_FIELDS = {'bonus_upto', 'stage', 'exp', 'rice', 'special', 'play', 'play_min', 'play_given', 'snack_cnt',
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
    if prev:
        for f in ('rice', 'special', 'play', 'rice_date', 'wash_date', 'play_date', 'play_min', 'play_given',
                  'snack_date', 'snack_cnt', 'given_date', 'given_list', 'common_streak', 'since_legend',
                  'total_raised', 'msg_id', 'thread_id', 'buddy', 'buddy_date', 'bonus_upto'):
            p[f] = prev[f]
    return p


def roll_species(rnd=random):
    '''알이 깨질 때(2단계) 종 결정 — 히든 HIDDEN_RATE%, 나머지는 일반 종이 똑같이'''
    return HIDDEN if rnd.random() * 100 < HIDDEN_RATE else rnd.choice(NORMAL_SPECIES)


def species_ko(p, reveal=None):
    if reveal is None:
        reveal = p['stage'] >= 2
    return SPECIES.get(p['species'], '???') if reveal else '???'


def image_key(p):
    if p['stage'] == 1:
        return 'egg_1'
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


def quality(p, today):
    '''정성 점수 0~1 — 씻긴 날 비율 40% + 받은 간식 35% + 특식 25%'''
    alive = max(1, _days(p['egg_date'], today) + 1)
    return round(0.40 * min(1, p['q_wash'] / alive)
                 + 0.35 * min(1, p['q_snack'] / 9)
                 + 0.25 * min(1, p['q_special'] / 1), 3)


def grade_probs(p, today):
    q = quality(p, today)
    probs = [b + (m - b) * q for b, m in zip(PROB_BASE, PROB_MAX)]
    if p['since_legend'] >= PITY_LEGEND:
        probs = [0, 0, 0] + probs[3:]
    elif p['common_streak'] >= PITY_COMMON:
        probs = [0] + probs[1:]
    s = sum(probs)
    return [x / s * 100 for x in probs]


def roll_grade(p, today, rnd=random):
    if p['species'] == HIDDEN:   # 히든은 모습 3가지 중 하나 (천장 기록은 그대로 둠)
        grade = rnd.choices(HIDDEN_GRADES, weights=HIDDEN_PROB)[0]
        p['grade'], p['done_date'] = grade, today
        p['total_raised'] += 1
        return grade
    grade = rnd.choices(GRADES, weights=grade_probs(p, today))[0]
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
        if p['stage'] == 2 and not p['species']:
            p['species'] = roll_species(rnd)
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
            return False, {'rice': '밥이 없어요. 길퀘 체크를 받으면 하루 1개 생겨요!',
                           'special': '특식이 없어요. 점령에 참여하면 생겨요!',
                           'play': f'놀아주기가 없어요. 통화 {PLAY_MIN}분마다 1개 생겨요! '
                                   f'(깐부와 같이 있으면 {PLAY_MIN // BUDDY_BOOST}분 · 하루 최대 {PLAY_DAY_MAX}개)'}[kind], 0, []
        p[kind] -= 1
        if kind == 'special':
            p['q_special'] += 1
    gain = EXP[kind]
    sad = is_sad(p, today)
    if sad:
        gain = max(1, gain // 2)
    p['last_care'] = today
    events = add_exp(p, gain, today, rnd)
    return True, ('시무룩해서 절반만 받았어요… ' if sad else '') + f'+{gain}', gain, events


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


# ── 먹이 지급 (길드 활동) ──
def grant_rice(p, today):
    '''그날 첫 /체크 → 밥 1개 (하루 1번만)'''
    if p['rice_date'] == today:
        return False
    p['rice_date'] = today
    p['rice'] = min(STOCK_MAX['rice'], p['rice'] + 1)
    return True


def grant_special(p):
    p['special'] = min(STOCK_MAX['special'], p['special'] + 1)
    return True


def add_voice_minutes(p, minutes, today):
    '''통화 시간 누적 → 30분마다 놀아주기 1개 (하루 6개까지). 새로 생긴 개수 반환'''
    if p['play_date'] != today:
        p['play_date'], p['play_min'], p['play_given'] = today, 0, 0
    p['play_min'] += minutes
    can = min(PLAY_DAY_MAX, p['play_min'] // PLAY_MIN) - p['play_given']
    if can <= 0:
        return 0
    add = min(can, STOCK_MAX['play'] - p['play'])
    p['play_given'] += can          # 창고가 꽉 차도 오늘 몫은 쓴 걸로 (다음 날 다시)
    p['play'] += max(0, add)
    return max(0, add)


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
GRADE_BONUS = {'common': ('rice', 1), 'rare': ('rice', 1),
               'unique': ('rice', 2), 'legendary': ('rice', 2),
               'prestige': ('special', 1), 'mythology': ('special', 1),
               'h1': ('special', 1), 'h2': ('special', 1), 'h3': ('special', 1)}
FOOD_KO = {'rice': '🍚 밥', 'special': '🍖 특식'}


def give_bonus(p, grade):
    '''보관 한도와 상관없이 지급 → 안내 문구 반환'''
    kind, n = GRADE_BONUS.get(grade, ('rice', 1))
    p[kind] += n
    return f'{FOOD_KO[kind]} {n}개'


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
