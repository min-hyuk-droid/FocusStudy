"""FocusStudy 실측 분석 (교수님 피드백: 30초 유예의 근거, 책상 위 / 손에 든 휴대폰 구분)

입력
  frames.csv  : detect.py 를 FOCUS_EXPERIMENT=1 FOCUS_LOG=<경로> 로 켜서 남긴 프레임 기록 (상자 좌표만, 영상 없음)
  markers.csv : guide.py 가 남긴 단계별 시작·끝 시각
프레임 기록을 같은 판정기(yolov5/focus_tracker.py)로 다시 재생한다.
  A  자연 행동(시간 확인·알림·짧은 답장·인증번호·딴짓)마다 시스템이 잰 '들고 있던 시간'
     -> 유예 시간을 5~90초로 바꿨을 때 '확인'을 사용으로 잘못 알리는 비율 / '딴짓'을 놓치는 비율
  B  정해진 시간(10·20·30·40초)만 들었을 때의 측정 오차 = 이 계측기의 노이즈
  C  장면별(휴대폰 없음·책상 위·책상에서 만지기·손에 들기) 검출률과 판정, 상자 위치·크기·움직임,
     후보 필터(움직임·위치)를 켰을 때 장면별 판정
  D  같은 프레임 기록을 ch08 기본 시스템 규칙(직전 프레임에 없던 클래스가 보이면 게시)으로 재생 -> 게시 수 비교
결과: <out>/summary.md, markers_result.csv, fig_*.png

usage: python analyze.py frames.csv markers.csv [-o results]
"""
import argparse
import csv
import json
import math
import pathlib
import statistics
import sys
from dataclasses import dataclass, replace

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / 'yolov5'))
from focus_tracker import CELL_PHONE, PERSON, Event, FocusConfig, FocusTracker, analyze  # noqa: E402

CHECK = ('A1', 'A2', 'A3', 'A4')  # 잠깐의 확인 (계획서: 30초 이하는 공부로 인정)
USE = ('A5',)                     # 사용 (딴짓)
WINDOW = (-1.0, 5.0)              # 단계 구간 앞뒤 여유: 신호음 직전에 든 경우, 끝 신호음 뒤 내려놓는 시간
GRACES = list(range(5, 91))
NEVER = 1e9                       # 유예를 무한대로 두면 한 번 든 구간이 통째로 short_check 하나가 된다
MOTION_SPAN = 2.0                 # 움직임: 최근 2초 동안 휴대폰 중심이 움직인 범위
FILTERS = [('현재 규칙 (본인 주변)', None),
           ('+ 움직임 ≥ 0.02', ('motion', 0.02)), ('+ 움직임 ≥ 0.05', ('motion', 0.05)),
           ('+ 움직임 ≥ 0.10', ('motion', 0.10)),
           ('+ 위치 y ≤ 0.75', ('pos', 0.75)), ('+ 위치 y ≤ 0.85', ('pos', 0.85))]
BLUE, ORANGE, INK, INK2, GRID = '#257de0', '#f47230', '#191919', '#666666', '#e6e6e6'


@dataclass
class Frame:
    t: float
    w: int
    h: int
    boxes: list  # [(class, conf, [x1, y1, x2, y2]), ...]


def load_frames(path):
    frames = []
    with open(path, encoding='utf-8', newline='') as f:
        for r in csv.DictReader(f):
            boxes = [(PERSON, b[0], b[1:]) for b in json.loads(r['people'])]
            boxes += [(CELL_PHONE, b[0], b[1:]) for b in json.loads(r['phones'])]
            frames.append(Frame(float(r['t']), int(r['w']), int(r['h']), boxes))
    frames.sort(key=lambda fr: fr.t)
    return frames


def load_markers(path):
    with open(path, encoding='utf-8', newline='') as f:
        rows = [r for r in csv.DictReader(f) if r['skipped'] != '1']
    for r in rows:
        r['t_start'], r['t_end'], r['planned_s'] = float(r['t_start']), float(r['t_end']), float(r['planned_s'])
        r['kind'] = r['id'].split('-')[0]  # A1-6 -> A1
    return rows


# ---- 재생 ----
def replay(frames, obs, cfg, phone=None):
    """같은 판정기로 재생 -> 사건 목록. 기록이 끝날 때 열려 있는 휴대폰 구간은 마지막으로 보인 시각으로 닫는다"""
    tracker = FocusTracker(cfg)
    events = []
    for i, (fr, o) in enumerate(zip(frames, obs)):
        events += tracker.update(fr.t, o.phone_seen if phone is None else phone[i], o.self_seen)
    if tracker.phone_state == 'grace':
        events.append(Event('short_check', tracker.phone_last, started_at=tracker.phone_first))
    elif tracker.phone_state == 'using':
        events.append(Event('phone_end', tracker.phone_last))
    return events


def episodes(frames, obs, cfg, phone=None):
    """한 번 들었다 내려놓은 구간들 [(처음 본 시각, 마지막 본 시각)] — 판정기가 유예와 비교하는 바로 그 값"""
    events = replay(frames, obs, replace(cfg, phone_grace=NEVER), phone)
    return [(e.started_at, e.at) for e in events if e.type == 'short_check']


def in_window(m, t):
    return m['t_start'] + WINDOW[0] <= t <= m['t_end'] + WINDOW[1]


def overlaps(m, a, b):
    return a <= m['t_end'] + WINDOW[1] and b >= m['t_start'] + WINDOW[0]


def flagged_ids(frames, obs, cfg, markers, phone=None):
    """phone_start(사용 알림)가 난 단계 id"""
    starts = [e.at for e in replay(frames, obs, cfg, phone) if e.type == 'phone_start']
    return {m['id'] for m in markers if any(in_window(m, s) for s in starts)}


def indices(frames, m):
    return [i for i, fr in enumerate(frames) if m['t_start'] <= fr.t <= m['t_end']]


def judge(frames, obs, idx, cfg, phone=None):
    """장면 하나만 새 판정기로 재생 -> 사용 알림 / 짧은 확인 / -"""
    sub = [frames[i] for i in idx]
    types = {e.type for e in replay(sub, [obs[i] for i in idx], cfg, None if phone is None else [phone[i] for i in idx])}
    return '사용 알림' if 'phone_start' in types else ('짧은 확인' if 'short_check' in types else '-')


def ch08_posts(frames, cls):
    """ch08 기본 시스템(changedetection.py 원래 add()): 직전 프레임에 없던 클래스가 이번 프레임에 있으면 게시.
    위치·신뢰도(detect.py 0.25 이상이면 모두)·지속 시간을 보지 않는다 -> 게시 시각 목록"""
    posts, prev = [], False
    for fr in frames:
        now = any(c == cls for c, _, _ in fr.boxes)
        if now and not prev:
            posts.append(fr.t)
        prev = now
    return posts


# ---- 휴대폰 상자 특징 ----
def center(b):
    return (b[0] + b[2]) / 2, (b[1] + b[3]) / 2


def phone_boxes(fr, cfg):
    return [(conf, b) for cls, conf, b in fr.boxes if cls == CELL_PHONE and conf >= cfg.phone_conf]


def best_phone(fr, o, cfg, near_self):
    """가장 신뢰도 높은 휴대폰 상자. near_self 면 판정에 쓰인(본인 주변) 것만"""
    boxes = phone_boxes(fr, cfg)
    if near_self:
        if not o.phone_seen:
            return None
        x1, y1, x2, y2 = o.self_box
        mx, my = (x2 - x1) * cfg.phone_margin, (y2 - y1) * cfg.phone_margin
        boxes = [(c, b) for c, b in boxes
                 if x1 - mx <= center(b)[0] <= x2 + mx and y1 - my <= center(b)[1] <= y2 + my]
    return max(boxes, key=lambda cb: cb[0])[1] if boxes else None


def motion(frames, boxes, span=MOTION_SPAN):
    """프레임마다: 최근 span 초 동안 휴대폰 중심이 움직인 범위 / 상자 대각선. 점이 3개 미만이면 None"""
    out, hist = [None] * len(frames), []
    for i, (fr, b) in enumerate(zip(frames, boxes)):
        if b is None:
            continue
        hist = [p for p in hist if p[0] >= fr.t - span] + [(fr.t, *center(b))]
        if len(hist) >= 3:
            xs, ys = [p[1] for p in hist], [p[2] for p in hist]
            out[i] = max(max(xs) - min(xs), max(ys) - min(ys)) / (math.hypot(b[2] - b[0], b[3] - b[1]) or 1)
    return out


def filtered(frames, obs, cfg, spec):
    """후보 필터를 켰을 때 프레임별 '휴대폰 보임'"""
    if spec is None:
        return [o.phone_seen for o in obs]
    kind, value = spec
    near = [best_phone(fr, o, cfg, True) for fr, o in zip(frames, obs)]
    if kind == 'motion':  # 책상 위 휴대폰은 움직이지 않는다
        return [o.phone_seen and (mv is None or mv >= value) for o, mv in zip(obs, motion(frames, near))]
    if kind == 'pos':  # 책상은 화면 아래쪽
        return [o.phone_seen and b is not None and center(b)[1] / fr.h <= value for o, b, fr in zip(obs, near, frames)]
    raise ValueError(kind)


def scene_features(frames, obs, cfg, idx, moves):
    rows = []
    for i in idx:
        fr = frames[i]
        b = best_phone(fr, obs[i], cfg, False)
        if b is None:
            continue
        bw, bh = b[2] - b[0], b[3] - b[1]
        rows.append({'t': fr.t, 'y': center(b)[1] / fr.h, 'size': bw * bh / (fr.w * fr.h) * 100,
                     'ratio': bw / bh if bh else 0.0, 'move': moves[i]})
    return rows


def med_range(rows, key, chunks, t0, t1):
    """장면 전체 중앙값 (장면을 chunks 등분한 조각별 중앙값의 최소–최대) — 조각 간 차이 = 장면 안 노이즈"""
    vals = [r[key] for r in rows if r[key] is not None]
    if not vals:
        return '-'
    parts = []
    for k in range(chunks):
        a, b = t0 + (t1 - t0) * k / chunks, t0 + (t1 - t0) * (k + 1) / chunks
        part = [r[key] for r in rows if a <= r['t'] < b and r[key] is not None]
        if part:
            parts.append(statistics.median(part))
    rng = f' ({min(parts):.2f}–{max(parts):.2f})' if len(parts) > 1 else ''
    return f'{statistics.median(vals):.2f}{rng}'


def pct(x):
    return f'{x * 100:.0f}%'


# ---- 분석 ----
def run(frames_path, markers_path, out):
    out = pathlib.Path(out)
    out.mkdir(parents=True, exist_ok=True)
    frames, markers = load_frames(frames_path), load_markers(markers_path)
    cfg = FocusConfig.from_env()
    obs = [analyze(fr.boxes, fr.w, fr.h, cfg) for fr in frames]
    seen = [o.phone_seen for o in obs]
    eps = episodes(frames, obs, cfg)
    dts = [b.t - a.t for a, b in zip(frames, frames[1:])]
    md = ['# FocusStudy 실측 결과 (analyze.py 자동 생성)', '',
          f'- 프레임 기록 {len(frames)}개, {(frames[-1].t - frames[0].t) / 60:.1f}분, '
          f'프레임 간격 중앙값 {statistics.median(dts):.2f}초 (약 {1 / statistics.median(dts):.1f} fps)',
          f'- 재생에 쓴 판정 값: 휴대폰 신뢰도 ≥ {cfg.phone_conf}, 연속 {cfg.n_frames}프레임, '
          f'{cfg.phone_gone:g}초 안 보이면 내려놓음, 유예 {cfg.phone_grace:g}초',
          '- "측정 시간" = 판정기가 유예와 비교하는 값 (휴대폰을 처음 본 프레임 ~ 마지막으로 본 프레임)', '']

    result_rows = []
    for m in markers:
        idx = indices(frames, m)
        mine = [(a, b) for a, b in eps if overlaps(m, a, b)]
        m['episodes'] = mine
        m['measured'] = max((b - a for a, b in mine), default=None)
        m['detect_rate'] = sum(seen[i] for i in idx) / len(idx) if idx else 0.0
        m['idx'] = idx

    # A. 자연 행동 -> 유예 시간 근거
    acts = [m for m in markers if m['group'] == 'A']
    sweep = []
    if acts:
        for g in GRACES:
            flag = flagged_ids(frames, obs, replace(cfg, phone_grace=g), acts)
            checks = [m for m in acts if m['kind'] in CHECK]
            uses = [m for m in acts if m['kind'] in USE]
            sweep.append((g, sum(m['id'] in flag for m in checks) / max(1, len(checks)),
                          sum(m['id'] not in flag for m in uses) / max(1, len(uses))))
        md += ['## A. 자연 행동별 측정 시간 (30초 유예의 근거)', '',
               '| 행동 | 구분 | 횟수 | 측정 시간(초) 각 회 | 최대 | 단계 길이(초, 상한) | 검출 안 됨 |', '|---|---|---|---|---|---|---|']
        for kind in CHECK + USE:
            ms = [m for m in acts if m['kind'] == kind]
            if not ms:
                continue
            vals = [m['measured'] for m in ms if m['measured'] is not None]
            each = ', '.join(f'{v:.1f}' for v in vals) or '-'
            top = f'{max(vals):.1f}' if vals else '-'
            steps = ', '.join(f"{m['t_end'] - m['t_start']:.0f}" for m in ms)
            group = '확인' if kind in CHECK else '사용'
            missing = sum(m['measured'] is None for m in ms)
            md.append(f"| {kind} {ms[0]['label']} | {group} | {len(ms)} | {each} | {top} | {steps} | {missing} |")
        cv = [m['measured'] for m in acts if m['kind'] in CHECK and m['measured'] is not None]
        uv = [m['measured'] for m in acts if m['kind'] in USE and m['measured'] is not None]
        at = {g: (fa, mi) for g, fa, mi in sweep}
        ok = [g for g, fa, mi in sweep if fa == 0 and mi == 0]
        md += ['', f'- 확인(A1~A4) 측정 시간: 최대 {max(cv):.1f}초, 중앙값 {statistics.median(cv):.1f}초' if cv else '- 확인 측정값 없음',
               f'- 사용(A5) 측정 시간: 최소 {min(uv):.1f}초, 중앙값 {statistics.median(uv):.1f}초' if uv else '- 사용 측정값 없음']
        g0 = int(cfg.phone_grace)
        if g0 in at:
            md.append(f'- 유예 {g0}초에서: 확인을 사용으로 알림 {pct(at[g0][0])}, 딴짓을 놓침 {pct(at[g0][1])}')
        md += [f'- 두 오류가 모두 0인 유예: {ok[0]}~{ok[-1]}초' if ok else '- 두 오류가 모두 0인 유예: 없음', '',
               '| 유예(초) | ' + ' | '.join(str(g) for g in (10, 15, 20, 25, 30, 35, 40, 45, 60, 90)) + ' |',
               '|---|' + '---|' * 10,
               '| 확인을 사용으로 알림 | ' + ' | '.join(pct(at[g][0]) for g in (10, 15, 20, 25, 30, 35, 40, 45, 60, 90)) + ' |',
               '| 딴짓을 놓침 | ' + ' | '.join(pct(at[g][1]) for g in (10, 15, 20, 25, 30, 35, 40, 45, 60, 90)) + ' |', '']

    # B. 정해진 시간 들기 -> 측정 오차
    holds = [m for m in markers if m['group'] == 'B']
    errs = []
    if holds:
        flag = flagged_ids(frames, obs, cfg, holds)
        md += ['## B. 정해진 시간 들기 (측정 오차 = 계측기 노이즈)', '',
               '| 단계 | 정해진 시간 | 측정 시간 | 오차 | 끊긴 구간 수 | 검출률 | 유예 30초 판정 |', '|---|---|---|---|---|---|---|']
        for m in holds:
            got = m['measured']
            if got is not None:
                errs.append(got - m['planned_s'])
            shown = '-' if got is None else f'{got:.1f}'
            err = '-' if got is None else f"{got - m['planned_s']:+.1f}"
            verdict = '사용 알림' if m['id'] in flag else '알림 없음'
            md.append(f"| {m['id']} | {m['planned_s']:.0f} | {shown} | {err} | {len(m['episodes'])} | "
                      f"{pct(m['detect_rate'])} | {verdict} |")
        if errs:
            sd = statistics.stdev(errs) if len(errs) > 1 else 0.0
            md += ['', f'- 오차 평균 {statistics.mean(errs):+.2f}초, 표준편차 {sd:.2f}초, 최대 |오차| {max(map(abs, errs)):.2f}초',
                   f'- 측정 노이즈 Y ≈ 최대 |오차| {max(map(abs, errs)):.1f}초 → 유예와 이만큼 가까운 행동은 판정이 흔들릴 수 있음']
            if acts:
                near = [m for m in acts if m['measured'] is not None and abs(m['measured'] - cfg.phone_grace) <= max(map(abs, errs))]
                md.append(f'- 유예 {cfg.phone_grace:g}초 ± {max(map(abs, errs)):.1f}초 안에 든 자연 행동: '
                          + (', '.join(f"{m['id']}({m['measured']:.1f}초)" for m in near) or '없음'))
        md.append('')

    # C. 장면 -> 책상 위 / 손에 든 휴대폰
    scenes = [m for m in markers if m['group'] == 'C']
    raw_moves = motion(frames, [best_phone(fr, o, cfg, False) for fr, o in zip(frames, obs)])
    scene_rows = []
    if scenes:
        md += ['## C. 장면별 검출과 판정 (책상 위 vs 손에 든 휴대폰)', '',
               '값 = 장면 전체 중앙값 (10초 조각별 중앙값의 최소–최대). 위치 y: 화면 위 0 ~ 아래 1, 크기: 화면 대비 %, '
               f'움직임: 최근 {MOTION_SPAN:g}초 중심 이동 범위 / 상자 대각선', '',
               '| 장면 | 프레임 | 본인 검출 | 휴대폰 검출(화면 어디든) | 판정에 쓰인 검출(본인 주변) | 장면 판정 | 위치 y | 크기 % | 가로/세로 | 움직임 |',
               '|---|---|---|---|---|---|---|---|---|---|']
        for m in scenes:
            idx = m['idx']
            n = max(1, len(idx))
            raw = sum(bool(phone_boxes(frames[i], cfg)) for i in idx) / n
            feats = scene_features(frames, obs, cfg, idx, raw_moves)
            verdict = judge(frames, obs, idx, cfg)
            chunks = max(1, round((m['t_end'] - m['t_start']) / 10))
            cells = [med_range(feats, k, chunks, m['t_start'], m['t_end']) for k in ('y', 'size', 'ratio', 'move')]
            scene_rows.append((m, raw, m['detect_rate'], verdict))
            md.append(f"| {m['id']} {m['label']} | {len(idx)} | {pct(sum(obs[i].self_seen for i in idx) / n)} | {pct(raw)} | "
                      f"{pct(m['detect_rate'])} | {verdict} | " + ' | '.join(cells) + ' |')
        md += ['', '### 후보 필터를 켰을 때', '',
               '| 필터 | ' + ' | '.join(m['id'] for m in scenes) + ' | B 40초 들기 알림 | A5 딴짓 알림 |',
               '|---|' + '---|' * (len(scenes) + 2)]
        long_holds = [m for m in holds if m['planned_s'] >= 40]
        uses = [m for m in acts if m['kind'] in USE]
        for name, spec in FILTERS:
            phone = filtered(frames, obs, cfg, spec)
            flag = flagged_ids(frames, obs, cfg, long_holds + uses, phone)
            cells = [f"{judge(frames, obs, m['idx'], cfg, phone)} {pct(sum(phone[i] for i in m['idx']) / max(1, len(m['idx'])))}"
                     for m in scenes]
            md.append(f'| {name} | ' + ' | '.join(cells) +
                      f" | {sum(m['id'] in flag for m in long_holds)}/{len(long_holds)} | {sum(m['id'] in flag for m in uses)}/{len(uses)} |")
        md.append('')

    # D. ch08 기본 시스템과 비교 (같은 입력)
    base_phone, base_person = ch08_posts(frames, CELL_PHONE), ch08_posts(frames, PERSON)
    alerts = [e.at for e in replay(frames, obs, cfg) if e.type == 'phone_start']
    minutes = (frames[-1].t - frames[0].t) / 60
    ch08 = {'minutes': minutes, 'phone': len(base_phone), 'person': len(base_person), 'alerts': len(alerts), 'steps': []}
    md += ['## D. ch08 기본 시스템과 비교 (같은 프레임 기록을 두 규칙으로 재생)', '',
           f'- 기록 {minutes:.1f}분 전체: ch08 규칙 게시 휴대폰 {len(base_phone)}건 + 사람 {len(base_person)}건'
           f' / FocusStudy 사용 알림 {len(alerts)}건', '',
           '| 단계 | ch08 휴대폰 게시 | ch08 사람 게시 | FocusStudy 사용 알림 |', '|---|---|---|---|']
    for m in markers:
        row = (m, sum(in_window(m, t) for t in base_phone), sum(in_window(m, t) for t in base_person),
               sum(in_window(m, t) for t in alerts))
        ch08['steps'].append(row)
        md.append(f"| {m['id']} {m['label']} | {row[1]} | {row[2]} | {row[3]} |")
    for group, name in (('C', '장면'), ('B', '정해진 시간'), ('A', '자연 행동')):
        rows = [r for r in ch08['steps'] if r[0]['group'] == group]
        if rows:
            md.append(f'| **{name} 합계** | **{sum(r[1] for r in rows)}** | **{sum(r[2] for r in rows)}** | **{sum(r[3] for r in rows)}** |')
    md.append('')

    with open(out / 'markers_result.csv', 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f)
        w.writerow(['id', 'group', 'label', 'planned_s', 'step_s', 'measured_s', 'episodes', 'detect_rate'])
        for m in markers:
            w.writerow([m['id'], m['group'], m['label'], m['planned_s'], f"{m['t_end'] - m['t_start']:.1f}",
                        '' if m['measured'] is None else f"{m['measured']:.2f}", len(m['episodes']), f"{m['detect_rate']:.3f}"])
    (out / 'summary.md').write_text('\n'.join(md) + '\n', encoding='utf-8')
    charts(out, cfg, acts, sweep, holds, scene_rows)
    return {'acts': acts, 'sweep': sweep, 'holds': holds, 'errors': errs, 'scenes': scene_rows, 'ch08': ch08}


# ---- 그림 (보고서용 PNG) ----
def charts(out, cfg, acts, sweep, holds, scene_rows):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    plt.rcParams.update({'font.family': 'Malgun Gothic', 'axes.unicode_minus': False, 'figure.dpi': 150,
                         'axes.spines.top': False, 'axes.spines.right': False, 'axes.edgecolor': '#999999',
                         'axes.labelcolor': INK, 'xtick.color': INK2, 'ytick.color': INK2, 'text.color': INK,
                         'axes.grid': True, 'grid.color': GRID, 'grid.linewidth': 0.8, 'font.size': 10})
    g0 = cfg.phone_grace

    if acts:  # 1) 행동별 측정 시간
        kinds = [k for k in CHECK + USE if any(m['kind'] == k for m in acts)]
        fig, ax = plt.subplots(figsize=(7.5, 3.6))
        for y, k in enumerate(kinds):
            ms = [m for m in acts if m['kind'] == k]
            color = BLUE if k in CHECK else ORANGE
            xs = [m['measured'] for m in ms if m['measured'] is not None]
            ax.scatter(xs, [y] * len(xs), s=70, color=color, edgecolor='white', linewidth=2, zorder=3)
            miss = sum(m['measured'] is None for m in ms)
            if miss:
                ax.scatter([0] * miss, [y] * miss, s=70, facecolor='none', edgecolor=color, linewidth=1.5, zorder=3)
        ax.axvline(g0, color=INK2, linestyle='--', linewidth=1.5)
        ax.text(g0, -0.55, f' 유예 {g0:g}초', color=INK2, va='bottom')
        ax.set_yticks(range(len(kinds)), [f"{k} {next(m['label'] for m in acts if m['kind'] == k)}" for k in kinds])
        ax.set_ylim(len(kinds) - 0.5, -0.9)  # 위에서 아래로 A1 -> A5, 맨 위에 유예 표시 자리
        ax.set_xlabel('시스템이 잰 휴대폰 시간 (초)')
        ax.set_xlim(left=-2)
        ax.scatter([], [], color=BLUE, s=50, label='잠깐의 확인')
        ax.scatter([], [], color=ORANGE, s=50, label='사용 (딴짓)')
        ax.legend(loc='lower right', bbox_to_anchor=(1, 1), ncol=2, frameon=False)
        ax.set_title('행동별 측정 시간 (빈 원 = 검출 안 됨)', loc='left')
        fig.tight_layout()
        fig.savefig(out / 'fig_action_durations.png')
        plt.close(fig)

    if sweep:  # 2) 유예 시간별 오류
        fig, ax = plt.subplots(figsize=(7.5, 3.4))
        gs = [g for g, _, _ in sweep]
        ax.plot(gs, [fa * 100 for _, fa, _ in sweep], color=BLUE, linewidth=2, label='확인을 사용으로 알림')
        ax.plot(gs, [mi * 100 for _, _, mi in sweep], color=ORANGE, linewidth=2, label='딴짓을 놓침')
        ax.axvline(g0, color=INK2, linestyle='--', linewidth=1.5)
        ax.text(g0, 104, f' 현재 {g0:g}초', color=INK2, va='center')
        ax.set_xlabel('유예 시간 (초)')
        ax.set_ylabel('오류 비율 (%)')
        ax.set_ylim(-3, 110)
        ax.legend(loc='lower right', bbox_to_anchor=(1, 1), ncol=2, frameon=False)
        ax.set_title('유예 시간을 바꿨을 때 두 가지 오류', loc='left')
        fig.tight_layout()
        fig.savefig(out / 'fig_grace_sweep.png')
        plt.close(fig)

    if holds:  # 3) 정해진 시간 vs 측정 시간
        fig, ax = plt.subplots(figsize=(5.2, 4.2))
        xs = [m['planned_s'] for m in holds if m['measured'] is not None]
        ys = [m['measured'] for m in holds if m['measured'] is not None]
        top = max(xs + ys + [g0]) + 5
        ax.plot([0, top], [0, top], color=GRID, linewidth=1.5, zorder=1)
        ax.axhline(g0, color=INK2, linestyle='--', linewidth=1.5)
        ax.text(1, g0, f'유예 {g0:g}초', color=INK2, va='bottom')
        ax.scatter(xs, ys, s=70, color=BLUE, edgecolor='white', linewidth=2, zorder=3)
        ax.set_xlim(0, top)
        ax.set_ylim(0, top)
        ax.set_xlabel('정해진 시간 (초)')
        ax.set_ylabel('시스템이 잰 시간 (초)')
        ax.set_title('정해진 시간만큼 들었을 때 측정값', loc='left')
        fig.tight_layout()
        fig.savefig(out / 'fig_timed_holds.png')
        plt.close(fig)

    if scene_rows:  # 4) 장면별 검출률
        fig, ax = plt.subplots(figsize=(7.5, 3.8))
        ys = range(len(scene_rows))
        ax.barh([y - 0.2 for y in ys], [r * 100 for _, r, _, _ in scene_rows], height=0.38, color=ORANGE,
                edgecolor='white', linewidth=2, label='휴대폰 검출 (화면 어디든)')
        ax.barh([y + 0.2 for y in ys], [c * 100 for _, _, c, _ in scene_rows], height=0.38, color=BLUE,
                edgecolor='white', linewidth=2, label='판정에 쓰인 검출 (본인 주변)')
        for y, (_, _, c, verdict) in zip(ys, scene_rows):
            ax.text(101, y, verdict, va='center', color=INK)
        ax.set_yticks(list(ys), [f"{m['id']} {m['label']}" for m, _, _, _ in scene_rows])
        ax.invert_yaxis()
        ax.set_xlim(0, 120)
        ax.set_xticks([0, 25, 50, 75, 100])
        ax.set_xlabel('프레임 중 휴대폰이 검출된 비율 (%)   ·   오른쪽: 장면 판정')
        ax.legend(loc='lower right', frameon=False, fontsize=9)
        ax.set_title('장면별 검출률과 판정', loc='left')
        fig.tight_layout()
        fig.savefig(out / 'fig_scenes.png')
        plt.close(fig)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('frames')
    p.add_argument('markers')
    p.add_argument('-o', '--out', default='results')
    a = p.parse_args()
    run(a.frames, a.markers, a.out)
    print('결과:', pathlib.Path(a.out).resolve() / 'summary.md')
