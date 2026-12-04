from django.contrib import admin

from .models import StudySession, UsageEvent, UserSetting


class UsageEventInline(admin.TabularInline):
    model = UsageEvent
    extra = 0


@admin.register(StudySession)
class StudySessionAdmin(admin.ModelAdmin):
    list_display = ('id', 'user', 'started_at', 'ended_at', 'goal_minutes')
    list_filter = ('user',)
    inlines = [UsageEventInline]


admin.site.register(UserSetting)
