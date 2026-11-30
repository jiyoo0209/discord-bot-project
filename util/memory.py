'''
* 램 절약 도우미 (램 128MB 서버)
*   heavy : 이미지를 그리는 함수에 붙이면 한 번에 하나씩만 그리고(겹치면 메모리가 두 배),
*           다 그린 뒤 파이썬이 잡고 있던 빈 메모리를 운영체제에 돌려줌 (malloc_trim)
*   run_heavy : 이미지 그리기 전용 스레드 1개에서 실행 (여러 명이 동시에 눌러도 줄 서서 하나씩)
'''
import gc
import ctypes
import functools
import asyncio
import threading
from concurrent.futures import ThreadPoolExecutor

_lock = threading.Lock()
try:
    _libc = ctypes.CDLL('libc.so.6')
    # 스레드마다 따로 메모리 구역(arena)을 만들면, 이미지를 여러 스레드에서 번갈아 그릴 때
    # 빈 메모리가 구역마다 흩어져 램이 계속 늘어남 → 구역 수를 2개로 제한
    _libc.mallopt(-8, 2)   # M_ARENA_MAX = 2
except (OSError, AttributeError):      # 리눅스가 아니면 건너뜀
    _libc = None


def trim():
    gc.collect()
    if _libc is not None:
        try:
            _libc.malloc_trim(0)
        except Exception:
            pass


def heavy(fn):
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        with _lock:
            try:
                return fn(*args, **kwargs)
            finally:
                trim()
    return wrapper


_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='render')


async def run_heavy(fn, *args):
    return await asyncio.get_running_loop().run_in_executor(_pool, functools.partial(fn, *args))
