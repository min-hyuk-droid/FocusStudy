"""FocusStudy Service System 자동 테스트

실행:  python manage.py test blog
커버리지: coverage run manage.py test blog && coverage html  (htmlcov/index.html)
"""
import io
import shutil
import tempfile
from unittest import mock

from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.files.storage import default_storage
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from .models import DEFAULT_IMAGE, Post
from .serializers import MAX_IMAGE_BYTES

API_URL = '/api_root/Post/'
MEDIA_ROOT = tempfile.mkdtemp()


def make_image(name='test.jpg', color=(255, 148, 0)):
    buf = io.BytesIO()
    Image.new('RGB', (40, 30), color).save(buf, 'JPEG')
    return SimpleUploadedFile(name, buf.getvalue(), content_type='image/jpeg')


class MediaTestMixin:
    """업로드 이미지는 임시 폴더에 저장하고 테스트가 끝나면 지운다."""

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_ROOT, ignore_errors=True)


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class PostModelTest(MediaTestMixin, TestCase):
    def test_str_and_publish(self):
        user = User.objects.create_user('writer', password='pw-12345')
        post = Post.objects.create(author=user, title='제목', text='본문')
        self.assertEqual(str(post), '제목')
        self.assertIsNone(post.published_date)
        post.publish()
        self.assertIsNotNone(Post.objects.get(pk=post.pk).published_date)

    def test_default_image(self):
        user = User.objects.create_user('writer', password='pw-12345')
        post = Post.objects.create(author=user, title='t', text='x')
        self.assertEqual(post.image.name, 'images/default_error.png')


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class PostApiTest(MediaTestMixin, TestCase):
    """강의자료 6~7p: GET(목록, JSON Array) / POST(Multipart: Text + Image)"""

    def setUp(self):
        self.user = User.objects.create_user('kiok', password='pw-12345')
        self.other = User.objects.create_user('other', password='pw-12345')
        self.token = Token.objects.create(user=self.user)
        now = timezone.now()
        self.p1 = Post.objects.create(author=self.user, title='서진이', text='서진이가 그림을 그린다',
                                      published_date=now - timezone.timedelta(days=1),
                                      image=make_image('a.jpg'))
        self.p2 = Post.objects.create(author=self.other, title='우주이야기', text='제임스웹이 보내온 성운',
                                      published_date=now, image=make_image('b.jpg'))
        self.client = APIClient()

    def auth(self, keyword='Token'):
        self.client.credentials(HTTP_AUTHORIZATION=f'{keyword} {self.token.key}')

    # ---- GET ----
    def test_list_requires_token(self):
        self.assertEqual(self.client.get(API_URL).status_code, 401)
        self.assertEqual(self.client.get(f'{API_URL}{self.p1.pk}/').status_code, 401)

    def test_get_list_is_json_array_of_own_posts(self):
        self.auth()
        res = self.client.get(API_URL)
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual([p['title'] for p in data], ['서진이'])  # [F3] 다른 사람 글(우주이야기)은 없음
        self.assertEqual(data[0]['image'], f'http://testserver/api/images/{self.p1.pk}/file/')
        self.assertEqual(data[0]['author_name'], 'kiok')

    def test_newest_first(self):
        Post.objects.create(author=self.user, title='새 글', text='x', published_date=timezone.now())
        self.auth()
        self.assertEqual([p['title'] for p in self.client.get(API_URL).json()], ['새 글', '서진이'])

    def test_allowed_methods(self):
        self.auth()
        res = self.client.options(API_URL)
        for method in ('GET', 'POST', 'HEAD', 'OPTIONS'):
            self.assertIn(method, res['Allow'])

    def test_get_detail(self):
        self.auth()
        res = self.client.get(f'{API_URL}{self.p1.pk}/')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()['title'], '서진이')
        self.assertEqual(self.client.get(f'{API_URL}{self.p2.pk}/').status_code, 404)  # 다른 사람 글

    def test_search(self):
        self.auth()
        res = self.client.get(API_URL, {'search': '그림'})
        self.assertEqual([p['title'] for p in res.json()], ['서진이'])
        res = self.client.get(API_URL, {'search': '성운'})  # 다른 사람 글은 검색에도 안 나옴
        self.assertEqual(res.json(), [])

    # ---- POST ----
    def test_post_requires_auth(self):
        res = self.client.post(API_URL, {'title': 't', 'text': 'x', 'image': make_image()},
                               format='multipart')
        self.assertEqual(res.status_code, 401)

    def test_post_with_token_multipart(self):
        for keyword in ('Token', 'JWT'):
            self.auth(keyword)
            res = self.client.post(API_URL, {'title': f'업로드 {keyword}', 'text': '앱에서 올린 글',
                                             'image': make_image()}, format='multipart')
            self.assertEqual(res.status_code, 201, res.content)
            body = res.json()
            self.assertEqual(body['author'], self.user.pk)
            self.assertIsNotNone(body['published_date'])  # 게시일 자동 지정
            self.assertIn('/api/images/', body['image'])
        self.assertEqual(Post.objects.filter(title__startswith='업로드').count(), 2)

    def test_post_keeps_given_published_date(self):
        self.auth()
        res = self.client.post(API_URL, {'title': 't', 'text': 'x', 'image': make_image(),
                                         'published_date': '2024-10-07T18:05:00+09:00'},
                               format='multipart')
        self.assertEqual(res.status_code, 201)
        self.assertTrue(res.json()['published_date'].startswith('2024-10-07T18:05:00'))

    def test_post_validation_error(self):
        self.auth()
        res = self.client.post(API_URL, {'text': '제목 없음'}, format='multipart')
        self.assertEqual(res.status_code, 400)
        self.assertIn('title', res.json())

    def test_token_issue(self):
        res = self.client.post('/api-token-auth/', {'username': 'kiok', 'password': 'pw-12345'})
        self.assertEqual(res.json()['token'], self.token.key)

    # ---- 수정/삭제 권한 (작성자만) ----
    def test_author_can_delete(self):
        self.auth()
        res = self.client.delete(f'{API_URL}{self.p1.pk}/')
        self.assertEqual(res.status_code, 204)
        self.assertFalse(Post.objects.filter(pk=self.p1.pk).exists())

    def test_other_user_cannot_delete_or_edit(self):
        self.auth()
        self.assertEqual(self.client.delete(f'{API_URL}{self.p2.pk}/').status_code, 404)
        self.assertEqual(self.client.patch(f'{API_URL}{self.p2.pk}/', {'title': 'x'}).status_code, 404)
        self.assertTrue(Post.objects.filter(pk=self.p2.pk).exists())

    def test_media_folder_is_not_public(self):
        """[F3] 업로드 사진 파일 주소(/media/...)를 알아도 받을 수 없다"""
        self.assertEqual(self.client.get('/' + 'media/' + self.p1.image.name).status_code, 404)


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class WebViewTest(MediaTestMixin, TestCase):
    """서버 브라우저 화면(웹 블로그)"""

    def setUp(self):
        self.user = User.objects.create_user('kiok', password='pw-12345')
        self.post = Post.objects.create(author=self.user, title='웹 글', text='본문',
                                        published_date=timezone.now())

    def test_requires_login(self):
        for url in (reverse('post_list'), reverse('post_detail', kwargs={'pk': self.post.pk}), reverse('post_new')):
            res = self.client.get(url)
            self.assertEqual(res.status_code, 302, url)
            self.assertTrue(res['Location'].startswith('/accounts/login/'), res['Location'])

    def test_login_page(self):
        res = self.client.get('/accounts/login/')
        self.assertContains(res, '로그인')
        res = self.client.post('/accounts/login/', {'username': 'kiok', 'password': 'pw-12345'})
        self.assertRedirects(res, '/')
        self.assertContains(self.client.get('/'), '웹 글')
        res = self.client.post('/accounts/logout/')
        self.assertRedirects(res, '/accounts/login/')

    def test_list_and_detail_show_only_own(self):
        other = User.objects.create_user('other', password='pw-12345')
        theirs = Post.objects.create(author=other, title='남의 글', text='비밀', published_date=timezone.now())
        self.client.force_login(self.user)
        res = self.client.get(reverse('post_list'))
        self.assertContains(res, 'FocusStudy')
        self.assertContains(res, '웹 글')
        self.assertNotContains(res, '남의 글')
        self.assertContains(res, f'/api/images/{self.post.pk}/file/')  # 사진도 인증이 필요한 주소로
        self.assertContains(self.client.get(reverse('post_detail', kwargs={'pk': self.post.pk})), '본문')
        self.assertEqual(self.client.get(reverse('post_detail', kwargs={'pk': theirs.pk})).status_code, 404)

    def test_web_session_can_load_own_photo_only(self):
        mine = Post.objects.create(author=self.user, title='사진', text='x', image=make_image('w.jpg'))
        other = User.objects.create_user('other', password='pw-12345')
        theirs = Post.objects.create(author=other, title='남의 사진', text='x', image=make_image('o.jpg'))
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(f'/api/images/{mine.pk}/file/').status_code, 200)
        self.assertEqual(self.client.get(f'/api/images/{theirs.pk}/file/').status_code, 404)

    def test_new_and_edit(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse('post_new')).status_code, 200)
        res = self.client.post(reverse('post_new'), {'title': '새 글', 'text': '내용',
                                                     'image': make_image()})
        new = Post.objects.get(title='새 글')
        self.assertRedirects(res, reverse('post_detail', kwargs={'pk': new.pk}))
        url = reverse('post_edit', kwargs={'pk': new.pk})
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.post(url, {'title': '수정된 글', 'text': '내용'})
        self.assertEqual(Post.objects.get(pk=new.pk).title, '수정된 글')
        self.assertContains(self.client.get(reverse('post_detail', kwargs={'pk': new.pk})), url)

    def test_other_user_cannot_edit_on_web(self):
        other = User.objects.create_user('other', password='pw-12345')
        self.client.force_login(other)
        url = reverse('post_edit', kwargs={'pk': self.post.pk})
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url, {'title': '탈취', 'text': 'x'}).status_code, 404)
        self.post.refresh_from_db()
        self.assertEqual((self.post.title, self.post.author), ('웹 글', self.user))


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class ImageApiTest(MediaTestMixin, TestCase):
    """[요구조건 2-4] Image 목록·획득 API: 보안키 필요, 기간 필터, 사진 파일 받기"""
    URL = '/api/images/'

    def setUp(self):
        self.user = User.objects.create_user('student', password='pw-12345')
        self.token = Token.objects.create(user=self.user)
        now = timezone.now()
        self.old = Post.objects.create(author=self.user, title='[5607] cell phone', text='cell phone,',
                                       published_date=now - timezone.timedelta(days=3), image=make_image('old.jpg'))
        self.new = Post.objects.create(author=self.user, title='[5607] book', text='book,',
                                       published_date=now, image=make_image('new.jpg'))
        self.client = APIClient()

    def auth(self):
        self.client.credentials(HTTP_AUTHORIZATION=f'JWT {self.token.key}')

    def test_requires_token(self):
        self.assertEqual(self.client.get(self.URL).status_code, 401)
        self.assertEqual(self.client.get(f'{self.URL}{self.new.pk}/file/').status_code, 401)

    def test_list_newest_first_with_file_url(self):
        self.auth()
        data = self.client.get(self.URL).json()
        self.assertEqual([p['id'] for p in data], [self.new.pk, self.old.pk])
        self.assertEqual(data[0]['file_url'], f'http://testserver/api/images/{self.new.pk}/file/')
        self.assertEqual(data[0]['author_name'], 'student')

    def test_date_filter(self):
        self.auth()
        today = timezone.localdate()
        ids = [p['id'] for p in self.client.get(self.URL, {'from': today.isoformat()}).json()]
        self.assertEqual(ids, [self.new.pk])
        before = (today - timezone.timedelta(days=1)).isoformat()
        ids = [p['id'] for p in self.client.get(self.URL, {'to': before}).json()]
        self.assertEqual(ids, [self.old.pk])

    def test_invalid_date_is_rejected(self):
        self.auth()
        for bad in ('어제', '2026-13-01'):
            res = self.client.get(self.URL, {'from': bad})
            self.assertEqual(res.status_code, 400, bad)
            self.assertIn('from', res.json())

    def test_detail_and_file(self):
        self.auth()
        self.assertEqual(self.client.get(f'{self.URL}{self.new.pk}/').json()['title'], '[5607] book')
        res = self.client.get(f'{self.URL}{self.new.pk}/file/')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res['Content-Type'], 'image/jpeg')
        self.assertEqual(Image.open(io.BytesIO(b''.join(res.streaming_content))).size, (40, 30))

    def test_missing_file_is_404(self):
        self.auth()
        default_storage.delete(self.new.image.name)
        self.assertEqual(self.client.get(f'{self.URL}{self.new.pk}/file/').status_code, 404)

    def test_read_only(self):
        self.auth()
        self.assertEqual(self.client.post(self.URL, {}).status_code, 405)

    def test_only_own_images(self):
        other = User.objects.create_user('other', password='pw-12345')
        theirs = Post.objects.create(author=other, title='남의 사진', text='x', published_date=timezone.now(),
                                     image=make_image('o.jpg'))
        self.auth()
        self.assertNotIn(theirs.pk, [p['id'] for p in self.client.get(self.URL).json()])
        self.assertEqual(self.client.get(f'{self.URL}{theirs.pk}/').status_code, 404)
        self.assertEqual(self.client.get(f'{self.URL}{theirs.pk}/file/').status_code, 404)


class CreateAppUserCommandTest(TestCase):
    """앱 전용 사용자 생성 명령: 관리자 아님, 비밀번호 로그인 불가, 다시 실행해도 같은 토큰"""

    def test_create_and_rerun(self):
        out = io.StringIO()
        call_command('create_app_user', stdout=out, stderr=io.StringIO())
        user = User.objects.get(username='photoviewer')
        self.assertFalse(user.is_staff or user.is_superuser)
        self.assertFalse(user.has_usable_password())
        self.assertEqual(out.getvalue().strip(), Token.objects.get(user=user).key)
        out2 = io.StringIO()
        call_command('create_app_user', stdout=out2, stderr=io.StringIO())
        self.assertEqual(out.getvalue(), out2.getvalue())

    def test_rerun_keeps_password_set_later(self):
        call_command('create_app_user', stdout=io.StringIO(), stderr=io.StringIO())
        user = User.objects.get(username='photoviewer')
        user.set_password('pw-12345')
        user.save()
        call_command('create_app_user', stdout=io.StringIO(), stderr=io.StringIO())
        user.refresh_from_db()
        self.assertTrue(user.check_password('pw-12345'))

    def test_app_user_cannot_delete_admin_post(self):
        admin = User.objects.create_superuser('admin2', password='pw-12345')
        post = Post.objects.create(author=admin, title='관리자 글', text='x', published_date=timezone.now())
        call_command('create_app_user', 'appuser', stdout=io.StringIO(), stderr=io.StringIO())
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION='Token ' + Token.objects.get(user__username='appuser').key)
        self.assertEqual(client.delete(f'{API_URL}{post.pk}/').status_code, 404)
        self.assertTrue(Post.objects.filter(pk=post.pk).exists())


class LoginThrottleTest(TestCase):
    """[보안] 로그인은 1분에 5번까지, 6번째부터 429 (맞는 비밀번호여도 거절)"""

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        User.objects.create_user('kiok', password='pw-12345')

    def login(self, password, **extra):
        return self.client.post('/api-token-auth/', {'username': 'kiok', 'password': password}, **extra)

    def test_sixth_attempt_is_blocked(self):
        for _ in range(5):
            self.assertEqual(self.login('wrong').status_code, 400)
        self.assertEqual(self.login('wrong').status_code, 429)
        self.assertEqual(self.login('pw-12345').status_code, 429)

    def test_correct_password_returns_token(self):
        res = self.login('pw-12345')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()['token'], Token.objects.get(user__username='kiok').key)

    def test_forged_forwarded_header_does_not_bypass(self):
        for i in range(5):
            self.login('wrong', HTTP_X_FORWARDED_FOR=f'1.2.3.{i}, 9.9.9.9')
        self.assertEqual(self.login('wrong', HTTP_X_FORWARDED_FOR='8.8.8.8, 9.9.9.9').status_code, 429)


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class UploadValidationTest(MediaTestMixin, TestCase):
    """[보안] 사진이 아니거나 5MB 를 넘는 파일은 400, 게시물이 만들어지지 않음"""

    def setUp(self):
        user = User.objects.create_user('kiok', password='pw-12345')
        self.client = APIClient()
        self.client.credentials(HTTP_AUTHORIZATION='JWT ' + Token.objects.create(user=user).key)

    def post_image(self, image):
        return self.client.post(API_URL, {'title': 't', 'text': 'x', 'image': image}, format='multipart')

    def test_not_an_image(self):
        res = self.post_image(SimpleUploadedFile('virus.jpg', b'not an image', content_type='image/jpeg'))
        self.assertEqual(res.status_code, 400)
        self.assertIn('image', res.json())
        self.assertEqual(Post.objects.count(), 0)

    def test_too_large(self):
        with mock.patch('blog.serializers.MAX_IMAGE_BYTES', 10):
            res = self.post_image(make_image())
        self.assertEqual(res.status_code, 400)
        self.assertIn('5MB', res.json()['image'][0])
        self.assertEqual(Post.objects.count(), 0)

    def test_normal_image(self):
        self.assertEqual(self.post_image(make_image()).status_code, 201)
        self.assertLess(make_image().size, MAX_IMAGE_BYTES)


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class ImageFileCleanupTest(MediaTestMixin, TestCase):
    """글을 지우거나 사진을 바꾸면 서버의 사진 파일도 지워지고, 기본 이미지는 남는다"""

    def setUp(self):
        self.user = User.objects.create_user('kiok', password='pw-12345')

    def test_delete_post_removes_file(self):
        post = Post.objects.create(author=self.user, title='t', text='x', image=make_image('del.jpg'))
        name = post.image.name
        self.assertTrue(post.image.storage.exists(name))
        post.delete()
        self.assertFalse(default_storage.exists(name))

    def test_replace_image_removes_old_file(self):
        post = Post.objects.create(author=self.user, title='t', text='x', image=make_image('old.jpg'))
        old = post.image.name
        post.image = make_image('new.jpg')
        post.save()
        self.assertFalse(default_storage.exists(old))
        self.assertTrue(default_storage.exists(post.image.name))
        post.title = '제목만 수정'
        post.save()  # 사진을 바꾸지 않으면 그대로
        self.assertTrue(default_storage.exists(post.image.name))

    def test_default_image_is_kept(self):
        post = Post.objects.create(author=self.user, title='t', text='x')
        self.assertEqual(post.image.name, DEFAULT_IMAGE)
        with mock.patch.object(post.image.storage, 'delete') as delete:
            post.delete()
        delete.assert_not_called()
