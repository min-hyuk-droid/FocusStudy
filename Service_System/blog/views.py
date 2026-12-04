import mimetypes

from django.http import FileResponse, Http404
from django.shortcuts import render, get_object_or_404, redirect
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.contrib.auth.decorators import login_required
from .models import Post
from .forms import PostForm
from rest_framework import viewsets, filters, permissions
from rest_framework.authtoken.views import ObtainAuthToken
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.throttling import AnonRateThrottle
from .serializers import ImageSerializer, PostSerializer
from .permissions import IsAuthorOrReadOnly

# [F3 개인정보 보호] 공부 중 찍힌 사진은 로그인한 본인만 본다 (다른 사람 글은 목록에 없고 주소로 열어도 404)
@login_required
def post_list(request):
    posts = Post.objects.filter(
        author=request.user, published_date__lte=timezone.now()
    ).order_by('-published_date')
    return render(request, 'blog/post_list.html', {'posts': posts})

@login_required
def post_detail(request, pk):
    post = get_object_or_404(Post, pk=pk, author=request.user)
    return render(request, 'blog/post_detail.html', {'post': post})

@login_required
def post_new(request):
    if request.method == "POST":
        form = PostForm(request.POST, request.FILES)
        if form.is_valid():
            post = form.save(commit=False)
            post.author = request.user
            post.published_date = timezone.now()
            post.save()
            return redirect('post_detail', pk=post.pk)
    else:
        form = PostForm()
    return render(request, 'blog/post_edit.html', {'form': form})

@login_required
def post_edit(request, pk):
    post = get_object_or_404(Post, pk=pk, author=request.user)  # 본인 글만
    if request.method == "POST":
        form = PostForm(request.POST, request.FILES, instance=post)
        if form.is_valid():
            post = form.save(commit=False)
            post.published_date = timezone.now()
            post.save()
            return redirect('post_detail', pk=post.pk)
    else:
        form = PostForm(instance=post)
    return render(request, 'blog/post_edit.html', {'form': form})

class LoginRateThrottle(AnonRateThrottle):
    scope = 'login'


class ThrottledAuthToken(ObtainAuthToken):
    # [보안] /api-token-auth/ 로그인 시도 제한 (settings.py 의 login 비율, 초과하면 429)
    throttle_classes = [LoginRateThrottle]


class BlogImages(viewsets.ModelViewSet):
    # 최신 게시물이 먼저 오도록 정렬 (앱 목록 상단 = 최신 글)
    queryset = Post.objects.all().order_by('-published_date', '-id')
    serializer_class = PostSerializer
    # [편의기능] ?search=키워드 로 제목/본문 검색
    filter_backends = [filters.SearchFilter]
    search_fields = ['title', 'text']
    # [F3] 조회·작성·수정·삭제 모두 보안키 필요, 본인 글만
    permission_classes = [permissions.IsAuthenticated, IsAuthorOrReadOnly]

    def get_queryset(self):
        return super().get_queryset().filter(author=self.request.user)

    def perform_create(self, serializer):
        # 앱에서 게시일을 보내지 않으면 지금 시각으로 게시 (웹 목록에도 바로 보이도록)
        published = serializer.validated_data.get('published_date') or timezone.now()
        serializer.save(author=self.request.user, published_date=published)


class ImageViewSet(viewsets.ReadOnlyModelViewSet):
    """[요구조건 2-4] Image 목록·획득 API (보안키로 로그인한 사용자 본인 사진만 [F3])
    GET /api/images/?session=&from=YYYY-MM-DD&to=YYYY-MM-DD  목록 (공부 세션·게시일 기간 필터, 최신 먼저)
    GET /api/images/{id}/                             사진 정보
    GET /api/images/{id}/file/                        사진 파일"""
    serializer_class = ImageSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        posts = Post.objects.filter(author=self.request.user).order_by('-published_date', '-id')
        session = self.request.query_params.get('session')
        if session:
            if not session.isdecimal():
                raise ValidationError({'session': '세션 번호(정수)를 입력하세요.'})
            posts = posts.filter(session_id=int(session))
        for param, lookup in (('from', 'published_date__date__gte'), ('to', 'published_date__date__lte')):
            value = self.request.query_params.get(param)
            if value:
                try:
                    day = parse_date(value)
                except ValueError:  # 형식은 맞지만 없는 날짜 (예: 2026-13-01)
                    day = None
                if day is None:
                    raise ValidationError({param: 'YYYY-MM-DD 형식의 날짜를 입력하세요.'})
                posts = posts.filter(**{lookup: day})
        return posts

    @action(detail=True, methods=['get'])
    def file(self, request, pk=None):
        post = self.get_object()
        try:
            image = post.image.open('rb')
        except FileNotFoundError:
            raise Http404('사진 파일이 없습니다.')
        content_type = mimetypes.guess_type(post.image.name)[0] or 'application/octet-stream'
        return FileResponse(image, content_type=content_type)
