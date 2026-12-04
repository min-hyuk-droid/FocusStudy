from datetime import timedelta

from django.utils import timezone
from rest_framework import serializers

from blog.models import Post
from .models import StudySession, UsageEvent, UserSetting


class UserSettingSerializer(serializers.ModelSerializer):
    class Meta:
        model = UserSetting
        fields = ('face_blur',)


class UsageEventSerializer(serializers.ModelSerializer):
    image_id = serializers.IntegerField(source='post_id', read_only=True)
    seconds = serializers.SerializerMethodField()

    class Meta:
        model = UsageEvent
        fields = ('id', 'kind', 'started_at', 'ended_at', 'seconds', 'image_id')

    def get_seconds(self, event):
        session = event.session
        return round(event.seconds(session.started_at, session.ended_at or timezone.now()))


class StudySessionSerializer(serializers.ModelSerializer):
    """세션 + 순공부 시간·집중도 요약. PATCH {"ended": true} 로 공부 종료"""
    is_active = serializers.BooleanField(read_only=True)
    summary = serializers.SerializerMethodField()
    ended = serializers.BooleanField(write_only=True, required=False)

    class Meta:
        model = StudySession
        fields = ('id', 'goal_minutes', 'started_at', 'ended_at', 'is_active', 'summary', 'ended')
        read_only_fields = ('started_at', 'ended_at')

    def get_summary(self, session):
        return session.summary()

    def update(self, session, validated_data):
        ended = validated_data.pop('ended', False)
        session = super().update(session, validated_data)
        if ended and session.is_active:
            session.end()
        return session


class StudySessionDetailSerializer(StudySessionSerializer):
    events = UsageEventSerializer(many=True, read_only=True)

    class Meta(StudySessionSerializer.Meta):
        fields = StudySessionSerializer.Meta.fields + ('events',)


class EventReportSerializer(serializers.Serializer):
    """Edge 가 보내는 판정 결과.
    phone_start(30초 유예가 지난 뒤, at=처음 든 시각, image=사진 글 번호), phone_end,
    short_check(30초 안에 내려놓음, started_at~at), away_start(at=마지막으로 보인 시각), away_end"""
    TYPES = ('phone_start', 'phone_end', 'short_check', 'away_start', 'away_end')

    type = serializers.ChoiceField(choices=TYPES)
    at = serializers.DateTimeField(required=False)
    started_at = serializers.DateTimeField(required=False)
    image = serializers.PrimaryKeyRelatedField(queryset=Post.objects.all(), required=False, allow_null=True)

    def validate(self, data):
        session, user = self.context['session'], self.context['request'].user
        now = timezone.now()
        at = data.get('at') or now
        if at > now + timedelta(minutes=1):
            raise serializers.ValidationError({'at': '미래 시각은 기록할 수 없습니다.'})
        data['at'] = max(at, session.started_at)
        if data['type'] == 'short_check':
            if 'started_at' not in data:
                raise serializers.ValidationError({'started_at': '짧은 확인은 시작 시각이 필요합니다.'})
            data['started_at'] = min(max(data['started_at'], session.started_at), data['at'])
        image = data.get('image')
        if image is not None and image.author_id != user.id:
            raise serializers.ValidationError({'image': '본인 사진만 연결할 수 있습니다.'})
        return data
