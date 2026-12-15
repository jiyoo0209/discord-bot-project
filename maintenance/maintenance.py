'''🔧 몽글이 서버 이전(2027.1.7~1.8) 동안 몽글이 전체 잠금 — 이전 끝나면 이 폴더째 삭제

* bot.py 에서 MONGLE_MOVING = True 이면 pet.* 확장을 아예 안 불러오고 이 cog 만 불러온다.
  → 몽글이 버튼·명령어·자동 작업(일지·깜짝 이벤트·통화 포인트·랭킹 갱신) 전부 멈춤
  → 길퀘 체크·점령 기록의 먹이 지급(pet_grant 등)도 저절로 아무 일 안 함 (_cog 가 없으면 건너뜀)
  → 구글 시트의 몽글이 데이터가 그대로 멈춰 있어서 옮기는 동안 바뀌지 않음
* 이미 채널에 올라가 있는 몽글이 카드·상점·농장·랭킹 버튼을 누르면
  '상호작용 실패' 대신 아래 안내를 나에게만 보이게 잠깐 띄운다.
'''
import discord
from discord.ext import commands

NOTICE = ('## 🔧 몽글이 이사 중이에요\n'
          '1월 7일~8일 이틀 동안 몽글이 서버를 옮기느라 잠시 쉬어요.\n'
          '이사가 끝나면 공지로 알려드릴게요!')
NOTICE_SEC = 6   # 안내가 떠 있는 시간(초)

# 몽글이 버튼 custom_id 앞부분 (카드·농장·일지·상점·배경 상점·깜짝 이벤트·랭킹·토벌·크리스마스 상점)
PREFIXES = ('pet:', 'farm:', 'diary:', 'shop:', 'bgshop:', 'farmshop:',
            'ev:', 'raid:', 'xshop:', 'mrank_refresh')


class MongleMoving(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_interaction(self, interaction: discord.Interaction):
        if interaction.type != discord.InteractionType.component:
            return
        cid = str((interaction.data or {}).get('custom_id') or '')
        if not cid.startswith(PREFIXES) or interaction.response.is_done():
            return
        try:
            await interaction.response.send_message(NOTICE, ephemeral=True, delete_after=NOTICE_SEC)
        except Exception:
            pass


async def setup(bot):
    await bot.add_cog(MongleMoving(bot))
