from django.urls import include, path
from rest_framework import routers

from . import views

router = routers.SimpleRouter()  # 루트 목록은 blog 의 api/ 가 담당
router.register('sessions', views.StudySessionViewSet, basename='session')

urlpatterns = [
    path('api/', include(router.urls)),
    path('api/settings/', views.UserSettingView.as_view(), name='focus-settings'),
    path('api/stats/daily/', views.DailyStatsView.as_view(), name='stats-daily'),
]
