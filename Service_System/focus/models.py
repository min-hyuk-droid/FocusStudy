"""FocusStudy 공부 기록 모델

- StudySession: 앱에서 공부 시작~종료 (한 사용자당 진행 중 세션은 1개)
- UsageEvent:   Edge 가 판정한 휴대폰 사용·짧은 확인·자리 비움 구간
- UserSetting:  얼굴 흐림 켜기·끄기 (Edge 가 세션 조회 때 함께 받음)

순공부 시간 = 세션 시간 - 자리 비움 - 휴대폰 사용(30초 초과)
집중도     = 순공부 시간 / (세션 시간 - 자리 비움) x 100   (자리 비움은 집중도를 깎지 않음)
"""
from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone


class UserSetting(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='focus_setting')
    face_blur = models.BooleanField(default=False)

    @classmethod
    def for_user(cls, user):
        return cls.objects.get_or_create(user=user)[0]

    def __str__(self):
        return f'{self.user} (얼굴 흐림 {"ON" if self.face_blur else "OFF"})'


class StudySession(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='study_sessions')
    goal_minutes = models.PositiveIntegerField(default=120, validators=[MinValueValidator(1), MaxValueValidator(24 * 60)])
    started_at = models.DateTimeField(default=timezone.now)
    ended_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-started_at', '-id']
        constraints = [
            # 진행 중(종료 시각 없음) 세션은 사용자당 하나만
            models.UniqueConstraint(fields=['user'], condition=Q(ended_at__isnull=True), name='one_active_session_per_user'),
        ]

    def __str__(self):
        return f'{self.user} {timezone.localtime(self.started_at):%Y-%m-%d %H:%M}'

    @property
    def is_active(self):
        return self.ended_at is None

    def end(self, at=None):
        """공부 종료. 아직 끝나지 않은 휴대폰 사용·자리 비움은 종료 시각에 함께 끝낸다."""
        self.ended_at = max(at or timezone.now(), self.started_at)
        self.save(update_fields=['ended_at'])
        self.events.filter(ended_at__isnull=True).update(ended_at=self.ended_at)

    def summary(self, now=None):
        end = self.ended_at or now or timezone.now()
        total = max(0.0, (end - self.started_at).total_seconds())
        seconds = {UsageEvent.PHONE: 0.0, UsageEvent.AWAY: 0.0, UsageEvent.CHECK: 0.0}
        counts = {UsageEvent.PHONE: 0, UsageEvent.AWAY: 0, UsageEvent.CHECK: 0}
        for event in self.events.all():  # 목록 조회는 prefetch_related('events') 로 한 번에 읽음
            seconds[event.kind] += event.seconds(self.started_at, end)
            counts[event.kind] += 1
        away, phone = seconds[UsageEvent.AWAY], seconds[UsageEvent.PHONE]
        study = max(0.0, total - away - phone)
        present = total - away
        return {
            'total_seconds': round(total),
            'study_seconds': round(study),
            'phone_seconds': round(phone),
            'away_seconds': round(away),
            'phone_count': counts[UsageEvent.PHONE],
            'check_count': counts[UsageEvent.CHECK],
            'away_count': counts[UsageEvent.AWAY],
            'focus_percent': round(study / present * 100) if present > 0 else None,
        }


class UsageEvent(models.Model):
    PHONE, CHECK, AWAY = 'phone', 'check', 'away'
    KIND_CHOICES = [(PHONE, '휴대폰 사용 (30초 초과)'), (CHECK, '짧은 확인 (30초 이하)'), (AWAY, '자리 비움')]

    session = models.ForeignKey(StudySession, on_delete=models.CASCADE, related_name='events')
    kind = models.CharField(max_length=10, choices=KIND_CHOICES)
    started_at = models.DateTimeField()
    ended_at = models.DateTimeField(null=True, blank=True)
    post = models.ForeignKey('blog.Post', on_delete=models.SET_NULL, null=True, blank=True, related_name='usage_events')

    class Meta:
        ordering = ['started_at', 'id']

    def __str__(self):
        return f'{self.get_kind_display()} {timezone.localtime(self.started_at):%H:%M:%S}'

    def seconds(self, lower, upper):
        """세션 구간 [lower, upper] 안에 든 길이(초). 끝나지 않았으면 upper 까지로 본다."""
        start = max(self.started_at, lower)
        end = min(self.ended_at or upper, upper)
        return max(0.0, (end - start).total_seconds())
