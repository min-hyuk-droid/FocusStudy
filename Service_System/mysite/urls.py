from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from blog.views import ThrottledAuthToken

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('blog.urls')),
    path('', include('focus.urls')),
    path('api-token-auth/', ThrottledAuthToken.as_view()),
    path('accounts/login/', auth_views.LoginView.as_view(), name='login'),
    path('accounts/logout/', auth_views.LogoutView.as_view(), name='logout'),
]

urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
# [F3] 업로드 사진(/media/)은 공개로 내보내지 않는다. 사진은 본인 인증 후 /api/images/{id}/file/ 로만 받는다