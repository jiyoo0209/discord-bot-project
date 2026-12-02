'''
* 마커 몽글이 — 구글 시트 저장소
*   pet      : 길드원 1명당 1줄 (logic.FIELDS 순서). 봇이 시작할 때 전부 읽어 메모리에 두고, 바뀐 줄만 다시 씀
*   pet_book : 다 키운 펫 기록 (user_name · species · grade · date · pet_name) → 도감 (도감 그림엔 종만 표시)
*   탭이 없으면 첫 사용 때 자동으로 만듦 (헤더 포함)
'''
import re

import gspread

from sheet.sheet import get_sheet, _locked
from pet.logic import FIELDS, normalize

BOOK_FIELDS = ['user_name', 'species', 'grade', 'date', 'pet_name']
_ws = {}
upgraded = set()   # 이번 실행에서 헤더(항목)가 늘어난 탭


def _sheet(name, header):
    if name in _ws:
        return _ws[name]
    sp = get_sheet()
    try:
        ws = sp.worksheet(name)
    except gspread.WorksheetNotFound:
        ws = sp.add_worksheet(title=name, rows=300, cols=max(len(header), 10))
        ws.append_row(header, value_input_option='RAW')
    else:   # 항목이 늘었으면 맨 윗줄(헤더)도 맞춰줌 — 새 칸은 오른쪽 끝에 추가
        if ws.row_values(1) != header:
            upgraded.add(name)
            if ws.col_count < len(header):
                ws.add_cols(len(header) - ws.col_count)
            ws.update(range_name=f'A1:{_col(len(header))}1', values=[header], value_input_option='RAW')
    _ws[name] = ws
    return ws


def _col(n):
    s = ''
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def load_pets():
    '''{닉네임: 펫} 과 {닉네임: 시트 줄 번호}'''
    ws = _sheet('pet', FIELDS)
    rows = ws.get_all_values()
    if not rows:
        return {}, {}
    head = rows[0]
    pets, row_of = {}, {}
    for i, r in enumerate(rows[1:], start=2):
        rec = dict(zip(head, r))
        name = (rec.get('user_name') or '').strip()
        if not name:
            continue
        pets[name] = normalize(rec)
        row_of[name] = i
    return pets, row_of


@_locked
def save_pet(p, row_of):
    '''한 줄 저장 — 줄 번호를 알면 그 줄만 덮어쓰고, 처음이면 맨 아래에 추가'''
    ws = _sheet('pet', FIELDS)
    values = [str(p.get(f, '')) for f in FIELDS]
    r = row_of.get(p['user_name'])
    if r:
        ws.update(range_name=f'A{r}:{_col(len(FIELDS))}{r}', values=[values], value_input_option='RAW')
    else:
        ws.append_row(values, value_input_option='RAW')
        row_of[p['user_name']] = len(ws.col_values(1))


def load_book():
    '''{닉네임: [(species, grade, date, pet_name, 시트 줄 번호), ...]}'''
    ws = _sheet('pet_book', BOOK_FIELDS)
    out = {}
    for i, r in enumerate(ws.get_all_values()[1:], start=2):
        r = (r + ['', '', '', '', ''])[:5]
        if r[0].strip():
            out.setdefault(r[0].strip(), []).append((r[1], r[2], r[3], r[4].strip(), i))
    return out


@_locked
def add_book(name, species, grade, date, pet_name=''):
    '''추가한 줄 번호 반환 (모르면 0)'''
    res = _sheet('pet_book', BOOK_FIELDS).append_row([name, species, grade, date, pet_name], value_input_option='RAW')
    m = re.search(r'![A-Z]+(\d+)', str((res or {}).get('updates', {}).get('updatedRange', '')))
    return int(m.group(1)) if m else 0


@_locked
def set_book_name(row, entry, new_name):
    '''다 키운 펫 이름 바꾸기 — entry = (닉네임, species, grade, date, 예전 이름). 줄 번호가 맞는지 확인 후 E칸만 수정
    (줄 번호를 모르거나 어긋나면 같은 기록을 찾아서). 고친 줄 번호 반환'''
    ws = _sheet('pet_book', BOOK_FIELDS)
    want = [str(x) for x in entry]
    if row:
        r = (ws.row_values(row) + [''] * 5)[:5]
        if [x.strip() for x in r] != want:
            row = 0
    if not row:
        for i, r in enumerate(ws.get_all_values()[1:], start=2):
            if [x.strip() for x in (r + [''] * 5)[:5]] == want:
                row = i
                break
    if row:
        ws.update(range_name=f'E{row}', values=[[new_name]], value_input_option='RAW')
    return row
