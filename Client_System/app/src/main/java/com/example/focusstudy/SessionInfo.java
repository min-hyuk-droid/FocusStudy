package com.example.focusstudy;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;

/** 서버의 공부 세션 JSON (/api/sessions/...) */
public final class SessionInfo {

    /** 휴대폰 사용·짧은 확인·자리 비움 구간 (타임라인 한 줄) */
    public static final class Event {
        public final String kind;      // phone, check, away
        public final String startedAt;
        public final String endedAt;   // 진행 중이면 ""
        public final int seconds;
        public final int imageId;      // 사진이 없으면 0

        Event(JSONObject json) {
            kind = json.optString("kind");
            startedAt = json.optString("started_at");
            endedAt = json.isNull("ended_at") ? "" : json.optString("ended_at");
            seconds = json.optInt("seconds");
            imageId = json.isNull("image_id") ? 0 : json.optInt("image_id");
        }

        public String label() {
            switch (kind) {
                case "phone":
                    return "휴대폰 사용";
                case "check":
                    return "짧은 확인";
                case "away":
                    return "자리 비움";
                default:
                    return kind;
            }
        }
    }

    public final int id;
    public final int goalMinutes;
    public final String startedAt;
    public final String endedAt;
    public final boolean active;
    public final int totalSeconds;
    public final int studySeconds;
    public final int phoneSeconds;
    public final int awaySeconds;
    public final int phoneCount;
    public final int checkCount;
    public final int awayCount;
    public final Integer focusPercent;  // 계산할 수 없으면 null (자리 비움뿐인 세션)
    public final List<Event> events = new ArrayList<>();

    public SessionInfo(JSONObject json) throws JSONException {
        id = json.getInt("id");
        goalMinutes = json.optInt("goal_minutes");
        startedAt = json.optString("started_at");
        endedAt = json.isNull("ended_at") ? "" : json.optString("ended_at");
        active = json.optBoolean("is_active");
        JSONObject s = json.getJSONObject("summary");
        totalSeconds = s.optInt("total_seconds");
        studySeconds = s.optInt("study_seconds");
        phoneSeconds = s.optInt("phone_seconds");
        awaySeconds = s.optInt("away_seconds");
        phoneCount = s.optInt("phone_count");
        checkCount = s.optInt("check_count");
        awayCount = s.optInt("away_count");
        focusPercent = s.isNull("focus_percent") ? null : s.getInt("focus_percent");
        JSONArray list = json.optJSONArray("events");
        if (list != null) {
            for (int i = 0; i < list.length(); i++) {
                events.add(new Event(list.getJSONObject(i)));
            }
        }
    }

    public String focusText() {
        return focusPercent == null ? "-" : focusPercent + "%";
    }

    /** 목록 한 줄: "12/04 16:00 · 1시간 42분 · 89%" */
    public String oneLine() {
        return Format.monthDay(startedAt) + " " + Format.clock(startedAt) + " · "
                + Format.duration(studySeconds) + " · " + focusText() + (active ? " · 공부 중" : "");
    }
}
