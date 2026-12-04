from datetime import timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import mixins, permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import StudySession, UsageEvent, UserSetting
from .serializers import (EventReportSerializer, StudySessionDetailSerializer, StudySessionSerializer,
                          UsageEventSerializer, UserSettingSerializer)

STATS_MAX_DAYS = 366


def date_param(request, name, default=None):
    value = request.query_params.get(name)
    if not value:
        return default
    try:
        day = parse_date(value)
    except ValueError:  # 형식은 맞지만 없는 날짜 (예: 2026-13-01)
        day = None
    if day is None:
        raise ValidationError({name: 'YYYY-MM-DD 형식의 날짜를 입력하세요.'})
    return day


class StudySessionViewSet(mixins.CreateModelMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin,
                          mixins.UpdateModelMixin, viewsets.GenericViewSet):
    """POST /api/sessions/ 공부 시작, PATCH /api/sessions/{id}/ {"ended": true} 공부 종료,
    GET /api/sessions/?from=&to= 목록, GET /api/sessions/{id}/ 리포트(타임라인 포함),
    GET /api/sessions/active/ Edge·앱이 진행 중 세션과 얼굴 흐림 설정 확인,
    GET·POST /api/sessions/{id}/events/ 휴대폰 사용·자리 비움 기록"""
    permission_classes = [permissions.IsAuthenticated]
    http_method_names = ['get', 'post', 'patch', 'head', 'options']

    def get_queryset(self):
        # [보안] 본인 세션만
        sessions = StudySession.objects.filter(user=self.request.user).prefetch_related('events')
        start, end = date_param(self.request, 'from'), date_param(self.request, 'to')
        if start:
            sessions = sessions.filter(started_at__date__gte=start)
        if end:
            sessions = sessions.filter(started_at__date__lte=end)
        return sessions

    def get_serializer_class(self):
        return StudySessionDetailSerializer if self.action == 'retrieve' else StudySessionSerializer

    def create(self, request, *args, **kwargs):
        active = StudySession.objects.filter(user=request.user, ended_at__isnull=True).first()
        if active is None:
            serializer = self.get_serializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            try:
                with transaction.atomic():
                    serializer.save(user=request.user)
                return Response(serializer.data, status=status.HTTP_201_CREATED)
            except IntegrityError:  # 동시에 두 번 눌러 이미 다른 요청이 만든 경우
                active = StudySession.objects.get(user=request.user, ended_at__isnull=True)
        return Response({'detail': '이미 진행 중인 공부가 있습니다.', 'active_session': active.pk},
                        status=status.HTTP_409_CONFLICT)

    @action(detail=False, methods=['get'])
    def active(self, request):
        session = StudySession.objects.filter(user=request.user, ended_at__isnull=True).prefetch_related('events').first()
        return Response({
            'active': session is not None,
            'session': StudySessionSerializer(session).data if session else None,
            'face_blur': UserSetting.for_user(request.user).face_blur,
        })

    @action(detail=True, methods=['get', 'post'])
    def events(self, request, pk=None):
        session = self.get_object()
        if request.method == 'GET':
            return Response(UsageEventSerializer(session.events.all(), many=True).data)
        if not session.is_active:
            return Response({'detail': '이미 끝난 공부입니다.'}, status=status.HTTP_409_CONFLICT)
        report = EventReportSerializer(data=request.data, context={'request': request, 'session': session})
        report.is_valid(raise_exception=True)
        data = report.validated_data
        kind_name, _, step = data['type'].partition('_')
        kind = {'phone': UsageEvent.PHONE, 'away': UsageEvent.AWAY, 'short': UsageEvent.CHECK}[kind_name]
        opened = session.events.filter(kind=kind, ended_at__isnull=True).first()

        if step == 'start':
            if opened:
                return Response({'detail': '이미 진행 중인 기록이 있습니다.', 'event': opened.pk},
                                status=status.HTTP_409_CONFLICT)
            event = session.events.create(kind=kind, started_at=data['at'], post=data.get('image'))
        elif step == 'end':
            if not opened:
                return Response({'detail': '끝낼 기록이 없습니다.'}, status=status.HTTP_409_CONFLICT)
            opened.ended_at = max(data['at'], opened.started_at)
            opened.save(update_fields=['ended_at'])
            event = opened
        else:  # short_check: 시작·끝을 한 번에
            event = session.events.create(kind=kind, started_at=data['started_at'], ended_at=data['at'],
                                          post=data.get('image'))
        if event.post and event.post.session_id is None:
            event.post.session = session
            event.post.save(update_fields=['session'])
        return Response(UsageEventSerializer(event).data, status=status.HTTP_201_CREATED)


class UserSettingView(APIView):
    """GET·PATCH /api/settings/ 얼굴 흐림 켜기·끄기"""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        return Response(UserSettingSerializer(UserSetting.for_user(request.user)).data)

    def patch(self, request):
        serializer = UserSettingSerializer(UserSetting.for_user(request.user), data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class DailyStatsView(APIView):
    """GET /api/stats/daily/?from=&to=  (기본: 오늘까지 7일)
    일별 순공부·휴대폰·자리 비움 시간과 집중도, 시간대별 휴대폰 사용 횟수(흐트러지는 시간대)"""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        today = timezone.localdate()
        end = date_param(request, 'to', today)
        start = date_param(request, 'from', end - timedelta(days=6))
        if start > end:
            raise ValidationError({'from': '시작 날짜가 끝 날짜보다 늦습니다.'})
        if (end - start).days >= STATS_MAX_DAYS:
            raise ValidationError({'from': f'최대 {STATS_MAX_DAYS}일까지 조회할 수 있습니다.'})

        keys = ('session_seconds', 'study_seconds', 'phone_seconds', 'away_seconds', 'phone_count', 'check_count')
        days = {start + timedelta(days=i): dict.fromkeys(keys, 0) | {'sessions': 0}
                for i in range((end - start).days + 1)}
        phone_by_hour = [0] * 24
        sessions = (StudySession.objects.filter(user=request.user, started_at__date__gte=start,
                                                started_at__date__lte=end).prefetch_related('events'))
        for session in sessions:
            day = days[timezone.localdate(session.started_at)]
            s = session.summary()
            day['sessions'] += 1
            day['session_seconds'] += s['total_seconds']
            for key in keys[1:]:
                day[key] += s[key]
            for event in session.events.all():
                if event.kind == UsageEvent.PHONE:
                    phone_by_hour[timezone.localtime(event.started_at).hour] += 1

        result = []
        for date, day in days.items():
            present = day['session_seconds'] - day['away_seconds']
            day['focus_percent'] = round(day['study_seconds'] / present * 100) if present > 0 else None
            result.append({'date': date.isoformat(), **day})
        return Response({'from': start.isoformat(), 'to': end.isoformat(), 'days': result,
                         'phone_by_hour': phone_by_hour})
