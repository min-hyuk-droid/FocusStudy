"""analyze.py 검증: 정답을 아는 가상 프레임 기록으로 측정 시간·판정이 맞게 나오는지 확인 (웹캠 실험 전에)

실행 (Edge_System/experiments 에서):  python -m unittest test_analyze -v
"""
import csv
import json
import pathlib
import random
import tempfile
import unittest

import analyze

FPS, W, H = 8, 640, 480
ME = [0.92, 160.0, 60.0, 480.0, 480.0]  # 화면 가운데 큰 사람 = 본인
PICK, DROP = 0.8, 0.6                    # 신호음 뒤 드는 데 걸리는 시간, 끝 신호음 뒤 내려놓는 시간
ACTIONS = [('A1', '시간 확인', 3), ('A2', '알림 확인', 10), ('A3', '짧은 답장', 22), ('A4', '인증번호 확인', 14),
           ('A5', '딴짓 (SNS·웹)', 55), ('A1', '시간 확인', 4), ('A2', '알림 확인', 8), ('A5', '딴짓 (SNS·웹)', 70)]
HOLDS = [20, 40, 10, 30]
SCENES = [('C0', '휴대폰 없음', None, 0), ('C1', '책상 위 (눕혀 둠)', 'desk', 0.7), ('C3', '책상 위에 둔 채 만지기', 'touch', 0.6),
          ('C4', '손에 들고 보기 (가슴 높이)', 'hand', 0.7), ('C5', '손에 들고 보기 (낮게)', 'hand', 0.12)]


class Synth:
    """프레임 기록·마커 CSV 를 만든다. 손에 든 휴대폰은 흔들리고, 책상 위 휴대폰은 거의 움직이지 않는다"""

    def __init__(self, seed=5607):
        self.rng = random.Random(seed)
        self.t = 1_800_000_000.0
        self.frames, self.markers = [], []

    def run(self, seconds, phone=None, p=0.7):
        end = self.t + seconds
        while self.t < end:
            phones = []
            if phone and self.rng.random() < p:
                j = {'hand': 6.0, 'touch': 3.0, 'desk': 0.4}[phone]
                x, y = (300.0, 320.0) if phone == 'hand' else (470.0, 420.0)
                x, y = x + self.rng.uniform(-j, j), y + self.rng.uniform(-j, j)
                w, h = (60.0, 100.0) if phone == 'hand' else (70.0, 40.0)
                phones.append([0.8, x, y, x + w, y + h])
            self.frames.append((self.t, [ME], phones))
            self.t += 1 / FPS

    def step(self, sid, group, label, mode, planned, before, during, after=0.0, phone=None, p=0.7):
        """before: 시작 신호음 뒤 휴대폰 없이, during: 휴대폰 보임, after: 휴대폰 치운 뒤 끝 표시까지"""
        start = self.t
        self.run(before)
        self.run(during, phone, p)
        self.run(after)
        if mode == 'timed':  # 끝 신호음은 정해진 시간에 울리고, 내려놓는 동작은 그 뒤
            end = start + planned
        else:
            end = self.t
        self.markers.append([sid, group, label, mode, planned, f'{start:.3f}', f'{end:.3f}', 0])
        self.run(8)  # guide.py 의 휴식

    def build(self):
        self.run(5)
        for sid, label, phone, p in SCENES:
            self.step(sid, 'C', label, 'scene', 40, 0, 40, phone=phone, p=p)
        for i, sec in enumerate(HOLDS, 1):
            self.step(f'B{i}', 'B', f'{sec}초 들고 있기', 'timed', sec, PICK, sec - PICK + DROP, phone='hand')
        for n, (key, label, sec) in enumerate(ACTIONS, 1):
            self.step(f'{key}-{n}', 'A', label, 'free', 0, 1.0, sec, 1.5, phone='hand')
        return self

    def write(self, folder):
        frames, markers = folder / 'frames.csv', folder / 'markers.csv'
        with open(frames, 'w', newline='', encoding='utf-8') as f:
            w = csv.writer(f)
            w.writerow(['t', 'w', 'h', 'self_seen', 'phone_seen', 'people', 'phones', 'events'])
            for t, people, phones in self.frames:
                w.writerow([f'{t:.3f}', W, H, 1, int(bool(phones)), json.dumps(people), json.dumps(phones), ''])
        with open(markers, 'w', newline='', encoding='utf-8') as f:
            w = csv.writer(f)
            w.writerow(['id', 'group', 'label', 'mode', 'planned_s', 't_start', 't_end', 'skipped'])
            w.writerows(self.markers)
        return frames, markers


class AnalyzeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        folder = pathlib.Path(cls.tmp.name)
        frames, markers = Synth().build().write(folder)
        cls.out = folder / 'results'
        cls.r = analyze.run(frames, markers, cls.out)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_natural_actions_measured_close_to_truth(self):
        # 연속 3프레임이 처음 잡힌 때부터 재므로 검출이 띄엄띄엄이면(여기선 70%) 시작이 늦어 짧게 잰다 -> 실제 이하
        truth = [sec for _, _, sec in ACTIONS]
        for m, sec in zip(self.r['acts'], truth):
            self.assertIsNotNone(m['measured'], m['id'])
            self.assertTrue(sec - 1.5 <= m['measured'] <= sec + 1 / FPS, f"{m['id']} {m['measured']:.2f} vs {sec}")
            self.assertEqual(len(m['episodes']), 1, m['id'])

    def test_grace_sweep(self):
        at = {g: (fa, mi) for g, fa, mi in self.r['sweep']}
        self.assertEqual(at[30], (0.0, 0.0))  # 확인 최대 22초, 딴짓 최소 55초
        self.assertGreater(at[20][0], 0)      # 20초면 짧은 답장(22초)을 사용으로 알림
        self.assertEqual(at[60][1], 0.5)      # 60초면 55초 딴짓을 놓침

    def test_timed_hold_error(self):
        self.assertEqual(len(self.r['errors']), len(HOLDS))
        for e in self.r['errors']:  # 실제로 든 시간 = 정해진 시간 - 0.8 + 0.6, 측정은 그 이하
            self.assertTrue(DROP - PICK - 1.5 <= e <= DROP - PICK + 1 / FPS, f'{e:.2f}')

    def test_scenes_and_motion_filter(self):
        verdict = {m['id']: v for m, _, _, v in self.r['scenes']}
        self.assertEqual(verdict['C0'], '-')
        self.assertEqual(verdict['C1'], '사용 알림')  # 현재 규칙은 책상 위 휴대폰도 40초 보이면 알림 (가상 데이터)
        self.assertEqual(verdict['C4'], '사용 알림')
        summary = (self.out / 'summary.md').read_text(encoding='utf-8')
        row = next(line for line in summary.splitlines() if line.startswith('| + 움직임 ≥ 0.05'))
        cells = [c.strip() for c in row.split('|')[2:-1]]
        ids = [s[0] for s in SCENES]
        self.assertTrue(cells[ids.index('C1')].startswith('-'))           # 움직이지 않는 책상 휴대폰은 제외
        self.assertTrue(cells[ids.index('C4')].startswith('사용 알림'))   # 손에 든 휴대폰은 그대로
        self.assertEqual(cells[-2], '1/1')                                 # B 40초 들기 알림 유지

    def test_ch08_baseline_posts_on_every_flicker(self):
        c = self.r['ch08']
        steps = {m['id']: (phone, person, alert) for m, phone, person, alert in c['steps']}
        self.assertEqual(c['person'], 1)               # 본인은 계속 보이므로 처음 한 번만
        self.assertEqual(steps['C0'][0], 0)
        self.assertGreater(steps['A1-1'][0], 1)        # 검출이 70%로 끊기면 3초 확인에도 여러 번 게시
        self.assertEqual(steps['A1-1'][2], 0)          # FocusStudy 는 짧은 확인에 알림 없음
        self.assertEqual(steps['A5-5'][2], 1)          # 딴짓 55초는 알림 1번
        self.assertGreater(c['phone'], 10 * c['alerts'])

    def test_outputs(self):
        for name in ('summary.md', 'markers_result.csv', 'fig_action_durations.png', 'fig_grace_sweep.png',
                     'fig_timed_holds.png', 'fig_scenes.png'):
            self.assertTrue((self.out / name).exists(), name)


if __name__ == '__main__':
    unittest.main()
