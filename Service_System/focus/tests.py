"""FocusStudy 공부 세션·사용 기록·통계 API 테스트

실행:  python manage.py test focus
"""
import io
import shutil
import tempfile
from datetime import timedelta

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from blog.models import Post
from .models import StudySession, UsageEvent, UserSetting

MEDIA_ROOT = tempfile.mkdtemp()


def make_image(name='phone.jpg'):
    buf = io.BytesIO()
    Image.new('RGB', (32, 24), (0, 120, 255)).save(buf, 'JPEG')
    return SimpleUploadedFile(name, buf.getvalue(), content_type='image/jpeg')


class ApiTestBase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('student5607', password='pw-12345')
        self.other = User.objects.create_user('other', password='pw-12345')
        self.client = APIClient()
        self.login(self.user)

    def login(self, user):
        token, _ = Token.objects.get_or_create(user=user)
        self.client.credentials(HTTP_AUTHORIZATION=f'JWT {token.key}')

    def start_session(self, minutes_ago=0, goal=120, user=None):
        return StudySession.objects.create(user=user or self.user, goal_minutes=goal,
                                           started_at=timezone.now() - timedelta(minutes=minutes_ago))


class SummaryModelTest(ApiTestBase):
    """계획서 예시: 122분 세션, 휴대폰 5분+7분, 자리 비움 8분, 짧은 확인 20초 -> 순공부 102분, 집중도 89%"""

    def test_plan_example(self):
        t0 = timezone.now() - timedelta(minutes=200)
        s = StudySession.objects.create(user=self.user, started_at=t0, ended_at=t0 + timedelta(minutes=122))
        m = lambda minutes: t0 + timedelta(minutes=minutes)  # noqa: E731
        s.events.create(kind=UsageEvent.PHONE, started_at=m(10), ended_at=m(15))
        s.events.create(kind=UsageEvent.AWAY, started_at=m(30), ended_at=m(38))
        s.events.create(kind=UsageEvent.PHONE, started_at=m(60), ended_at=m(67))
        s.events.create(kind=UsageEvent.CHECK, started_at=m(80), ended_at=m(80) + timedelta(seconds=20))
        r = s.summary()
        self.assertEqual(r['total_seconds'], 122 * 60)
        self.assertEqual(r['phone_seconds'], 12 * 60)
        self.assertEqual(r['away_seconds'], 8 * 60)
        self.assertEqual(r['study_seconds'], 102 * 60)  # 짧은 확인 20초는 공부로 인정
        self.assertEqual(r['focus_percent'], 89)  # 102 / 114
        self.assertEqual((r['phone_count'], r['check_count'], r['away_count']), (2, 1, 1))

    def test_open_event_counts_until_now_and_is_clipped_to_session(self):
        s = self.start_session(minutes_ago=10)
        s.events.create(kind=UsageEvent.PHONE, started_at=s.started_at - timedelta(minutes=5))  # 세션 전부터
        r = s.summary(now=s.started_at + timedelta(minutes=10))
        self.assertEqual(r['phone_seconds'], 600)
        self.assertEqual(r['study_seconds'], 0)
        self.assertEqual(r['focus_percent'], 0)

    def test_all_away_has_no_focus(self):
        s = self.start_session(minutes_ago=5)
        s.events.create(kind=UsageEvent.AWAY, started_at=s.started_at)
        r = s.summary(now=s.started_at + timedelta(minutes=5))
        self.assertEqual(r['away_seconds'], 300)
        self.assertIsNone(r['focus_percent'])

    def test_end_closes_open_events(self):
        s = self.start_session(minutes_ago=30)
        e = s.events.create(kind=UsageEvent.PHONE, started_at=timezone.now() - timedelta(minutes=2))
        s.end()
        e.refresh_from_db()
        self.assertEqual(e.ended_at, s.ended_at)
        self.assertFalse(s.is_active)


class SessionApiTest(ApiTestBase):
    URL = '/api/sessions/'

    def test_requires_token(self):
        self.client.credentials()
        for url in (self.URL, f'{self.URL}active/', '/api/settings/', '/api/stats/daily/'):
            self.assertEqual(self.client.get(url).status_code, 401, url)

    def test_start_and_end(self):
        res = self.client.post(self.URL, {'goal_minutes': 90}, format='json')
        self.assertEqual(res.status_code, 201)
        sid = res.json()['id']
        self.assertTrue(res.json()['is_active'])
        self.assertEqual(res.json()['goal_minutes'], 90)
        # 진행 중이면 또 시작할 수 없음
        res = self.client.post(self.URL, {'goal_minutes': 30}, format='json')
        self.assertEqual(res.status_code, 409)
        self.assertEqual(res.json()['active_session'], sid)
        # 종료
        res = self.client.patch(f'{self.URL}{sid}/', {'ended': True}, format='json')
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.json()['is_active'])
        self.assertIsNotNone(res.json()['ended_at'])
        self.assertEqual(self.client.post(self.URL, {}, format='json').status_code, 201)

    def test_android_patch_override(self):
        """Android 앱은 POST + X-HTTP-Method-Override: PATCH 로 공부를 끝낸다"""
        s = self.start_session()
        res = self.client.post(f'{self.URL}{s.pk}/', {'ended': True}, format='json', HTTP_X_HTTP_METHOD_OVERRIDE='PATCH')
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.json()['is_active'])
        res = self.client.post(f'{self.URL}{s.pk}/', {}, format='json', HTTP_X_HTTP_METHOD_OVERRIDE='DELETE')
        self.assertEqual(res.status_code, 405)  # PATCH 말고는 바꾸지 않음
        res = self.client.post('/api/settings/', {'face_blur': True}, format='json', HTTP_X_HTTP_METHOD_OVERRIDE='patch')
        self.assertEqual(res.json(), {'face_blur': True})

    def test_goal_validation(self):
        for goal in (0, 24 * 60 + 1):
            self.assertEqual(self.client.post(self.URL, {'goal_minutes': goal}, format='json').status_code, 400)

    def test_no_delete_or_put(self):
        s = self.start_session()
        self.assertEqual(self.client.delete(f'{self.URL}{s.pk}/').status_code, 405)
        self.assertEqual(self.client.put(f'{self.URL}{s.pk}/', {}, format='json').status_code, 405)

    def test_active_for_edge(self):
        res = self.client.get(f'{self.URL}active/').json()
        self.assertEqual(res, {'active': False, 'session': None, 'face_blur': False})
        s = self.start_session(minutes_ago=3)
        UserSetting.objects.filter(user=self.user).update(face_blur=True)  # 첫 조회 때 기본값(OFF)으로 생성됨
        res = self.client.get(f'{self.URL}active/').json()
        self.assertTrue(res['active'])
        self.assertEqual(res['session']['id'], s.pk)
        self.assertTrue(res['face_blur'])
        self.assertAlmostEqual(res['session']['summary']['total_seconds'], 180, delta=2)

    def test_only_own_sessions(self):
        mine = self.start_session()
        theirs = self.start_session(user=self.other)
        ids = [s['id'] for s in self.client.get(self.URL).json()]
        self.assertEqual(ids, [mine.pk])
        self.assertEqual(self.client.get(f'{self.URL}{theirs.pk}/').status_code, 404)
        self.assertEqual(self.client.patch(f'{self.URL}{theirs.pk}/', {'ended': True}, format='json').status_code, 404)
        self.assertEqual(self.client.post(f'{self.URL}{theirs.pk}/events/', {'type': 'phone_start'}).status_code, 404)
        self.assertTrue(StudySession.objects.get(pk=theirs.pk).is_active)

    def test_date_filter(self):
        old = StudySession.objects.create(user=self.user, started_at=timezone.now() - timedelta(days=3),
                                          ended_at=timezone.now() - timedelta(days=3) + timedelta(hours=1))
        new = self.start_session()
        today = timezone.localdate().isoformat()
        self.assertEqual([s['id'] for s in self.client.get(self.URL, {'from': today}).json()], [new.pk])
        self.assertEqual([s['id'] for s in self.client.get(self.URL, {'to': (timezone.localdate() - timedelta(days=1)).isoformat()}).json()], [old.pk])
        self.assertEqual(self.client.get(self.URL, {'from': '2026-02-30'}).status_code, 400)


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class EventApiTest(ApiTestBase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_ROOT, ignore_errors=True)

    def setUp(self):
        super().setUp()
        self.session = self.start_session(minutes_ago=20)
        self.url = f'/api/sessions/{self.session.pk}/events/'

    def post(self, **data):
        return self.client.post(self.url, data, format='json')

    def test_phone_use_with_photo(self):
        """Edge 흐름: 사진 게시(/api_root/Post/) -> phone_start(사진 번호) -> phone_end"""
        first_seen = timezone.now() - timedelta(seconds=40)
        res = self.client.post('/api_root/Post/', {'title': '[5607] cell phone', 'text': '휴대폰 사용',
                                                   'image': make_image(), 'session': self.session.pk})
        self.assertEqual(res.status_code, 201)
        post_id = res.json()['id']
        res = self.post(type='phone_start', at=first_seen.isoformat(), image=post_id)
        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.json()['kind'], 'phone')
        self.assertEqual(res.json()['image_id'], post_id)
        self.assertIsNone(res.json()['ended_at'])
        self.assertEqual(self.post(type='phone_start').status_code, 409)  # 이미 사용 중
        res = self.post(type='phone_end')
        self.assertEqual(res.status_code, 201)
        self.assertAlmostEqual(res.json()['seconds'], 40, delta=2)
        self.assertEqual(self.post(type='phone_end').status_code, 409)  # 끝낼 기록 없음
        # 사진은 세션 사진 목록(Image API)에서 찾을 수 있음
        images = self.client.get('/api/images/', {'session': self.session.pk}).json()
        self.assertEqual([p['id'] for p in images], [post_id])

    def test_short_check_and_away(self):
        now = timezone.now()
        res = self.post(type='short_check', started_at=(now - timedelta(seconds=12)).isoformat(), at=now.isoformat())
        self.assertEqual(res.status_code, 201)
        self.assertEqual((res.json()['kind'], res.json()['seconds']), ('check', 12))
        self.assertEqual(self.post(type='short_check').status_code, 400)  # 시작 시각 필요
        self.assertEqual(self.post(type='away_start', at=(now - timedelta(seconds=90)).isoformat()).status_code, 201)
        self.assertEqual(self.post(type='away_end').status_code, 201)
        summary = self.client.get(f'/api/sessions/{self.session.pk}/').json()
        self.assertEqual([e['kind'] for e in summary['events']], ['away', 'check'])
        self.assertAlmostEqual(summary['summary']['away_seconds'], 90, delta=2)
        self.assertEqual(summary['summary']['check_count'], 1)

    def test_invalid_reports(self):
        self.assertEqual(self.post(type='dance').status_code, 400)
        future = (timezone.now() + timedelta(minutes=5)).isoformat()
        self.assertEqual(self.post(type='phone_start', at=future).status_code, 400)
        theirs = Post.objects.create(author=self.other, title='x', text='x')
        self.assertEqual(self.post(type='phone_start', image=theirs.pk).status_code, 400)
        self.assertEqual(self.post(type='phone_start', image=999999).status_code, 400)

    def test_time_before_session_is_clipped(self):
        res = self.post(type='away_start', at=(self.session.started_at - timedelta(hours=1)).isoformat())
        self.assertEqual(res.status_code, 201)
        self.assertEqual(UsageEvent.objects.get(pk=res.json()['id']).started_at, self.session.started_at)

    def test_ended_session_rejects_reports(self):
        self.session.end()
        self.assertEqual(self.post(type='phone_start').status_code, 409)

    def test_photo_cannot_join_others_session(self):
        theirs = self.start_session(user=self.other)
        res = self.client.post('/api_root/Post/', {'title': 't', 'text': 'x', 'image': make_image(),
                                                   'session': theirs.pk})
        self.assertEqual(res.status_code, 400)
        self.assertIn('session', res.json())

    def test_events_list(self):
        self.session.events.create(kind=UsageEvent.PHONE, started_at=timezone.now() - timedelta(minutes=1))
        data = self.client.get(self.url).json()
        self.assertEqual(len(data), 1)
        self.assertIsNone(data[0]['ended_at'])


class SettingsApiTest(ApiTestBase):
    def test_toggle_face_blur(self):
        self.assertEqual(self.client.get('/api/settings/').json(), {'face_blur': False})
        res = self.client.patch('/api/settings/', {'face_blur': True}, format='json')
        self.assertEqual(res.json(), {'face_blur': True})
        self.assertTrue(UserSetting.objects.get(user=self.user).face_blur)
        self.assertEqual(self.client.patch('/api/settings/', {'face_blur': 'maybe'}, format='json').status_code, 400)
        self.login(self.other)
        self.assertEqual(self.client.get('/api/settings/').json(), {'face_blur': False})  # 사용자별 설정


class DailyStatsTest(ApiTestBase):
    URL = '/api/stats/daily/'

    def make_day(self, days_ago, minutes, phone_minutes=0, away_minutes=0, user=None):
        start = timezone.localtime().replace(hour=20, minute=0, second=0, microsecond=0) - timedelta(days=days_ago)
        s = StudySession.objects.create(user=user or self.user, started_at=start, ended_at=start + timedelta(minutes=minutes))
        if phone_minutes:
            s.events.create(kind=UsageEvent.PHONE, started_at=start + timedelta(minutes=1),
                            ended_at=start + timedelta(minutes=1 + phone_minutes))
        if away_minutes:
            s.events.create(kind=UsageEvent.AWAY, started_at=start + timedelta(minutes=30),
                            ended_at=start + timedelta(minutes=30 + away_minutes))
        return s

    def test_week(self):
        self.make_day(1, 60, phone_minutes=6, away_minutes=10)
        self.make_day(1, 30)
        self.make_day(3, 50, phone_minutes=5)
        self.make_day(2, 999, user=self.other)  # 다른 사람 기록은 빠짐
        data = self.client.get(self.URL).json()
        self.assertEqual(len(data['days']), 7)
        self.assertEqual(data['to'], timezone.localdate().isoformat())
        by_date = {d['date']: d for d in data['days']}
        d1 = by_date[(timezone.localdate() - timedelta(days=1)).isoformat()]
        self.assertEqual(d1['sessions'], 2)
        self.assertEqual(d1['session_seconds'], 90 * 60)
        self.assertEqual(d1['study_seconds'], 74 * 60)
        self.assertEqual(d1['focus_percent'], round(74 / 80 * 100))
        d2 = by_date[(timezone.localdate() - timedelta(days=2)).isoformat()]
        self.assertEqual((d2['sessions'], d2['focus_percent']), (0, None))
        self.assertEqual(data['phone_by_hour'][20], 2)
        self.assertEqual(sum(data['phone_by_hour']), 2)

    def test_range_validation(self):
        today = timezone.localdate()
        self.assertEqual(self.client.get(self.URL, {'from': today.isoformat(), 'to': (today - timedelta(days=1)).isoformat()}).status_code, 400)
        self.assertEqual(self.client.get(self.URL, {'from': (today - timedelta(days=400)).isoformat()}).status_code, 400)
        self.assertEqual(self.client.get(self.URL, {'to': 'yesterday'}).status_code, 400)
