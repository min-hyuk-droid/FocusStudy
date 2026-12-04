"""FocusTracker 단위 테스트 (웹캠 없이 프레임 시퀀스를 합성해 판정 규칙 확인)

실행:  python -m unittest test_focus_tracker -v
"""
import random
import unittest

from focus_tracker import CELL_PHONE, PERSON, FocusConfig, FocusTracker, analyze

FPS = 10
W, H = 640, 480
ME = (160, 60, 480, 480)          # 화면 가운데 큰 사람 (본인)
BACK = (20, 100, 110, 260)         # 뒤쪽을 지나가는 작은 사람
PHONE_IN_HAND = (280, 200, 340, 300)
PHONE_FAR = (560, 40, 600, 80)     # 본인과 떨어진 곳의 휴대폰


def run(tracker, seconds, phone=lambda i: False, me=lambda i: True, start=0.0):
    """seconds 동안 FPS 로 프레임을 넣고 [(시각, Event)] 를 돌려준다."""
    out = []
    n = int(seconds * FPS)
    for i in range(n):
        t = start + i / FPS
        out += [(t, e) for e in tracker.update(t, phone(i), me(i))]
    return out, start + n / FPS


class TrackerPhoneTest(unittest.TestCase):
    def setUp(self):
        self.tracker = FocusTracker(FocusConfig())

    def test_short_check_under_30s(self):
        events, t = run(self.tracker, 16, phone=lambda i: i < 10 * FPS)
        types = [e.type for _, e in events]
        self.assertEqual(types, ['short_check'])
        e = events[0][1]
        self.assertAlmostEqual(e.started_at, 0.0, places=6)
        self.assertAlmostEqual(e.at - e.started_at, 9.9, places=6)
        self.assertGreaterEqual(events[0][0] - e.at, 4.99)  # 5초 동안 안 보여야 확정

    def test_phone_use_over_30s(self):
        events, _ = run(self.tracker, 52, phone=lambda i: i < 45 * FPS)
        self.assertEqual([e.type for _, e in events], ['phone_start', 'phone_end'])
        (t_start, start), (_, end) = events
        self.assertAlmostEqual(start.at, 0.0, places=6)      # 처음 든 시각
        self.assertAlmostEqual(t_start, 30.0, places=6)     # 30초 유예가 지난 뒤 게시
        self.assertAlmostEqual(end.at, 44.9, places=6)      # 마지막으로 보인 시각
        self.assertTrue(not self.tracker.phone_in_use)

    def test_put_down_at_29s_is_short_check(self):
        """29초에 내려놓으면 판정 대기(5초) 중에 30초가 지나도 사용으로 바뀌지 않는다"""
        events, _ = run(self.tracker, 40, phone=lambda i: i < 29 * FPS)
        self.assertEqual([e.type for _, e in events], ['short_check'])

    def test_flickering_detection_is_one_use(self):
        """손에 든 휴대폰이 프레임의 57%만 검출돼도 한 번의 사용으로 잰다"""
        rnd = random.Random(5607)
        seen = [rnd.random() < 0.57 for _ in range(60 * FPS)]
        seen[:3] = [True, True, True]
        events, _ = run(self.tracker, 70, phone=lambda i: i < 60 * FPS and seen[i])
        self.assertEqual([e.type for _, e in events], ['phone_start', 'phone_end'])
        self.assertGreater(events[1][1].at, 59.0)

    def test_two_frame_false_positive_ignored(self):
        events, _ = run(self.tracker, 20, phone=lambda i: i in (30, 31, 80, 81))
        self.assertEqual(events, [])

    def test_reset(self):
        run(self.tracker, 35, phone=lambda i: True)
        self.assertTrue(self.tracker.phone_in_use)
        self.tracker.reset()
        events, _ = run(self.tracker, 10, start=100.0)
        self.assertEqual(events, [])
        self.assertFalse(self.tracker.phone_in_use)


class TrackerAwayTest(unittest.TestCase):
    def setUp(self):
        self.tracker = FocusTracker(FocusConfig())

    def test_away_over_60s(self):
        present = lambda i: i < 10 * FPS or i >= 90 * FPS  # noqa: E731  10초 앉아 있다가 80초 비움
        events, _ = run(self.tracker, 95, me=present)
        self.assertEqual([e.type for _, e in events], ['away_start', 'away_end'])
        (t_away, away), (_, back) = events
        self.assertAlmostEqual(away.at, 9.9, places=6)     # 마지막으로 보인 시각
        self.assertAlmostEqual(t_away, 69.9, delta=0.11)   # 60초 뒤 확정
        self.assertAlmostEqual(back.at, 90.0, places=6)

    def test_short_absence_ignored(self):
        events, _ = run(self.tracker, 80, me=lambda i: not (10 * FPS <= i < 55 * FPS))
        self.assertEqual(events, [])

    def test_absent_from_start(self):
        events, _ = run(self.tracker, 61, me=lambda i: False)
        self.assertEqual([(e.type, e.at) for _, e in events], [('away_start', 0.0)])


class AnalyzeTest(unittest.TestCase):
    def setUp(self):
        self.cfg = FocusConfig()

    def test_self_and_phone(self):
        obs = analyze([(PERSON, 0.9, ME), (CELL_PHONE, 0.7, PHONE_IN_HAND)], W, H, self.cfg)
        self.assertTrue(obs.self_seen and obs.phone_seen)
        self.assertEqual(obs.self_box, ME)

    def test_background_person_is_not_me(self):
        obs = analyze([(PERSON, 0.9, BACK), (CELL_PHONE, 0.8, (40, 150, 70, 190))], W, H, self.cfg)
        self.assertFalse(obs.self_seen)
        self.assertFalse(obs.phone_seen)  # 뒤쪽 사람의 휴대폰은 세지 않음

    def test_largest_central_person_wins(self):
        other_center = (200, 100, 400, 400)  # 가운데 있지만 본인보다 작은 사람
        obs = analyze([(PERSON, 0.9, BACK), (PERSON, 0.9, other_center), (PERSON, 0.8, ME)], W, H, self.cfg)
        self.assertEqual(obs.self_box, ME)

    def test_low_confidence_or_far_phone(self):
        self.assertFalse(analyze([(PERSON, 0.9, ME), (CELL_PHONE, 0.45, PHONE_IN_HAND)], W, H, self.cfg).phone_seen)
        self.assertFalse(analyze([(PERSON, 0.9, (160, 160, 400, 480)), (CELL_PHONE, 0.9, PHONE_FAR)], W, H, self.cfg).phone_seen)

    def test_config_from_env(self):
        import os
        from unittest import mock
        with mock.patch.dict(os.environ, {'PHONE_GRACE': '10', 'N_FRAMES': '5'}):
            cfg = FocusConfig.from_env()
        self.assertEqual((cfg.phone_grace, cfg.n_frames), (10.0, 5))


if __name__ == '__main__':
    unittest.main()
