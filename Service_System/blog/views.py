import mimetypes

from django.conf import settings
from django.http import FileResponse, Http404, HttpResponseForbidden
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
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from .serializers import ImageSerializer, PostSerializer
from .permissions import IsAuthorOrReadOnly

def post_list(request):
    posts = Post.objects.filter(
        published_date__lte=timezone.now()
    ).order_by('-published_date')
    return render(request, 'blog/post_list.html', {'posts': posts})

def post_detail(request, pk):
    post = get_object_or_404(Post, pk=pk)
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
    post = get_object_or_404(Post, pk=pk)
    # [편의기능] API 와 같은 규칙: 작성자 본인(또는 관리자)만 수정, 작성자는 바뀌지 않음
    if post.author != request.user and not request.user.is_staff:
        return HttpResponseForbidden('작성자만 수정할 수 있습니다.')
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
    # [편의기능] 조회는 누구나, 작성은 로그인/토큰 사용자, 수정·삭제는 작성자만
    permission_classes = [permissions.IsAuthenticatedOrReadOnly, IsAuthorOrReadOnly]

    def perform_create(self, serializer):
        # 앱에서 게시일을 보내지 않으면 지금 시각으로 게시 (웹 목록에도 바로 보이도록)
        published = serializer.validated_data.get('published_date') or timezone.now()
        serializer.save(author=self.request.user, published_date=published)

    @action(detail=False, methods=['get'])
    def alerts(self, request):
        # [편의기능] 침입 알림: YOLOv5 Edge 가 올린 검출만 돌려줌 (앱이 직접 올린 사진은 알리지 않음)
        detections = Post.objects.filter(author__username=settings.EDGE_USERNAME)
        after = request.query_params.get('after')
        if after is None:
            # 감시를 막 시작한 앱의 기준점: 가장 최근 검출 1개 (지난 검출을 한꺼번에 알리지 않도록)
            posts = detections.order_by('-id')[:1]
        elif after.isdecimal():
            posts = detections.filter(id__gt=int(after)).order_by('id')
        else:
            raise ValidationError({'after': '게시물 번호(0 이상의 정수)를 입력하세요.'})
        return Response(self.get_serializer(posts, many=True).data)


class ImageViewSet(viewsets.ReadOnlyModelViewSet):
    """[요구조건 2-4] Image 목록·획득 API (보안키로 로그인한 사용자만)
    GET /api/images/?session=&from=YYYY-MM-DD&to=YYYY-MM-DD  목록 (공부 세션·게시일 기간 필터, 최신 먼저)
    GET /api/images/{id}/                             사진 정보
    GET /api/images/{id}/file/                        사진 파일"""
    serializer_class = ImageSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        posts = Post.objects.order_by('-published_date', '-id')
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
