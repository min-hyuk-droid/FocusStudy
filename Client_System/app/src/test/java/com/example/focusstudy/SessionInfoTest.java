package com.example.focusstudy;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

import org.json.JSONObject;
import org.junit.Test;

/** 서버 /api/sessions/{id}/ 응답 해석 */
public class SessionInfoTest {
    private static final String DETAIL = "{\"id\":5,\"goal_minutes\":120,"
            + "\"started_at\":\"2026-12-04T14:00:00+09:00\",\"ended_at\":\"2026-12-04T16:02:00+09:00\","
            + "\"is_active\":false,\"summary\":{\"total_seconds\":7320,\"study_seconds\":6120,"
            + "\"phone_seconds\":720,\"away_seconds\":480,\"phone_count\":2,\"check_count\":1,\"away_count\":1,"
            + "\"focus_percent\":89},\"events\":["
            + "{\"id\":1,\"kind\":\"phone\",\"started_at\":\"2026-12-04T14:10:00+09:00\",\"ended_at\":\"2026-12-04T14:15:00+09:00\",\"seconds\":300,\"image_id\":7},"
            + "{\"id\":2,\"kind\":\"away\",\"started_at\":\"2026-12-04T14:30:00+09:00\",\"ended_at\":null,\"seconds\":480,\"image_id\":null}]}";

    @Test
    public void parsesPlanExample() throws Exception {
        SessionInfo s = new SessionInfo(new JSONObject(DETAIL));
        assertEquals(5, s.id);
        assertFalse(s.active);
        assertEquals(102 * 60, s.studySeconds);
        assertEquals("89%", s.focusText());
        assertEquals("12/04 14:00 · 1시간 42분 · 89%", s.oneLine());
        assertEquals(2, s.events.size());
        assertEquals("휴대폰 사용", s.events.get(0).label());
        assertEquals(7, s.events.get(0).imageId);
        assertEquals("", s.events.get(1).endedAt);
        assertEquals(0, s.events.get(1).imageId);
    }

    @Test
    public void activeSessionWithoutFocus() throws Exception {
        SessionInfo s = new SessionInfo(new JSONObject("{\"id\":9,\"goal_minutes\":60,"
                + "\"started_at\":\"2026-12-04T20:00:00+09:00\",\"ended_at\":null,\"is_active\":true,"
                + "\"summary\":{\"total_seconds\":120,\"study_seconds\":0,\"phone_seconds\":0,\"away_seconds\":120,"
                + "\"phone_count\":0,\"check_count\":0,\"away_count\":1,\"focus_percent\":null}}"));
        assertTrue(s.active);
        assertNull(s.focusPercent);
        assertEquals("-", s.focusText());
        assertTrue(s.events.isEmpty());
        assertTrue(s.oneLine().endsWith("공부 중"));
    }
}
