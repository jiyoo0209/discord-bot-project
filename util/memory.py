'''
* 램 절약 도우미 (램 128MB 서버)
*   heavy : 이미지를 그리는 함수에 붙이면 한 번에 하나씩만 그리고(겹치면 메모리가 두 배),
*           다 그린 뒤 파이썬이 잡고 있던 빈 메모리를 운영체제에 돌려줌 (malloc_trim)
'''
import gc
import ctypes
import functools
import threading

_lock = threading.Lock()
try:
    _libc = ctypes.CDLL('libc.so.6')
except OSError:      # 리눅스가 아니면 정리만 건너뜀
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
