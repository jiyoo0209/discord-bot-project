'''
* 🐣 몽글이봇 연동 — 길퀘 체크 · 점령 기록을 몽글이봇 API 로 알려서 몽글이 포인트를 같이 지급
*   .env 에 MONGLE_API_URL · MONGLE_API_KEY 가 있을 때만 동작 (비어 있으면 아무것도 안 함 → 서버 이전 날 키를 넣으면 켜짐)
*     MONGLE_API_URL     예: https://macmini.xxx.ts.net/mongle
*     MONGLE_API_KEY     몽글이봇 /연동키발급 으로 받은 키
*     MONGLE_ACT_CHECK   몽글이봇 /활동설정 의 활동 이름 (기본 '길퀘')
*     MONGLE_ACT_CAPTURE 〃 (기본 '점령')
*   체크는 그대로 끝나고, 몽글이 쪽은 뒤에서 보냄 (실패해도 길퀘 기록엔 영향 없음)
*     → 3번까지 다시 시도 · 그래도 안 되면 체크한 사람에게 [🐣 몽글이 다시 보내기] 버튼
*     → 같은 체크는 같은 request_id 라 다시 보내도 두 번 지급되지 않음
*   체크한 날짜를 같이 보냄 → 몽글이봇이 그 날짜 몫으로 지급 (소급 4일 체크 = 4일치 · 미래 날짜는 미리 지급)
*     몽글이봇이 받는 범위: 지난 7일 ~ 앞으로 7일 — 밖이면 몽글이 포인트만 안 나감 (시트 기록은 그대로)
'''
import asyncio
import os

import aiohttp
import discord

RETRY_WAIT = (1, 3, 7)        # 실패하면 이만큼 쉬고 다시 (초)
TIMEOUT = aiohttp.ClientTimeout(total=10)
STATUS = {'ok': '지급', 'limit': '이미 받음', 'duplicate': '이미 처리', 'no_mongle': '몽글이 없음',
          'not_registered': '몽글이봇 미등록'}


def _conf():
    url = (os.getenv('MONGLE_API_URL') or '').strip().rstrip('/')
    key = (os.getenv('MONGLE_API_KEY') or '').strip()
    return url, key


def enabled():
    url, key = _conf()
    return bool(url and key)


def _activity(kind):
    if kind == 'capture':
        return (os.getenv('MONGLE_ACT_CAPTURE') or '점령').strip()
    return (os.getenv('MONGLE_ACT_CHECK') or '길퀘').strip()


def _discord_ids(names):
    '''시트 user 탭의 닉네임 → 디스코드 ID (없는 사람은 뺌)'''
    from sheet.sheet import get_dashboard_records
    users, _p, _d, _r = get_dashboard_records()
    by_name = {r[0].strip(): r[3].strip() for r in users if r and len(r) > 3 and r[0].strip() and r[3].strip()}
    return [by_name[n.strip()] for n in names if n.strip() in by_name]


async def _post(payload):
    '''몽글이 API 호출 — 성공하면 응답 JSON, 끝내 실패하면 예외'''
    url, key = _conf()
    last = None
    for wait in (0,) + RETRY_WAIT:
        if wait:
            await asyncio.sleep(wait)
        try:
            async with aiohttp.ClientSession(timeout=TIMEOUT) as s:
                async with s.post(f'{url}/v1/activity', json=payload,
                                  headers={'Authorization': f'Bearer {key}'}) as r:
                    data = await r.json(content_type=None)
                    if r.status == 200 and data.get('ok'):
                        return data
                    last = RuntimeError(f"{r.status} {data.get('error', '')}")
                    if r.status in (400, 401, 404):        # 다시 보내도 안 되는 오류 (설정 문제)
                        break
        except Exception as e:                             # 연결 끊김 · 시간 초과 · 몽글이봇 재시작 중
            last = e
    raise last or RuntimeError('알 수 없는 오류')


def _summary(data):
    cnt = {}
    for r in data.get('results', []):
        cnt[r['status']] = cnt.get(r['status'], 0) + 1
    return ' · '.join(f'{STATUS.get(k, k)} {v}명' for k, v in cnt.items()) or '대상 없음'


class RetryView(discord.ui.View):
    def __init__(self, payload):
        super().__init__(timeout=3600)
        self.payload = payload

    @discord.ui.button(label='🐣 몽글이 다시 보내기', style=discord.ButtonStyle.primary)
    async def retry(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer(ephemeral=True)
        try:
            data = await _post(self.payload)
        except Exception as e:
            await interaction.followup.send(f'⚠️ 몽글이봇에 아직 연결되지 않아요: {e}', ephemeral=True)
            return
        self.stop()
        await interaction.edit_original_response(
            content=f"🐣 몽글이 · {data.get('activity')} — {_summary(data)} (다시 보내기 완료)", view=None)


async def _run(interaction, kind, names, day, score):
    try:
        ids = await asyncio.to_thread(_discord_ids, names)
    except Exception as e:
        print(f'[mongle_link] 디스코드 ID 찾기 실패: {e}')
        return
    if not ids:
        return
    payload = {'activity': _activity(kind), 'users': ids, 'request_id': f'{kind}-{interaction.id}'}
    if day:                                  # 20261216 → '2026-12-16'
        ds = str(day)
        payload['date'] = f'{ds[:4]}-{ds[4:6]}-{ds[6:8]}'
    if score is not None:                    # 길퀘 점수 — 몽글이봇 🎄 꽁꽁이 토벌 눈덩이(점수×100)에 씀
        payload['score'] = int(score)
    try:
        data = await _post(payload)
    except Exception as e:
        print(f'[mongle_link] 몽글이 API 실패: {e}')
        if str(e).startswith('400') and 'date' in str(e):     # 날짜가 몽글이 지급 범위 밖 → 다시 보내도 안 됨
            try:
                await interaction.followup.send('🐣 몽글이 포인트는 지난 7일 ~ 앞으로 7일 날짜만 나가요. 시트 기록은 정상이에요.',
                                                ephemeral=True)
            except Exception:
                pass
            return
        try:
            await interaction.followup.send(f'⚠️ 몽글이 포인트를 보내지 못했어요 ({e}). 시트 기록은 정상이에요.',
                                            view=RetryView(payload), ephemeral=True)
        except Exception:
            pass
        return
    try:
        await interaction.followup.send(f"🐣 몽글이 · {data.get('activity')} — {_summary(data)}", ephemeral=True)
    except Exception:
        pass


def send(interaction, kind, names, day=None, score=None):
    '''kind: 'check'(길퀘 체크) · 'capture'(점령 참여) · names: 시트에 기록된 닉네임들 · day: 체크 날짜 YYYYMMDD
       — 뒤에서 보내고 바로 돌아옴'''
    if not names or not enabled():
        return
    asyncio.create_task(_run(interaction, kind, list(names), day, score))
