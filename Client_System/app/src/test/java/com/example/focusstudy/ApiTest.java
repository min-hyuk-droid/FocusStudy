package com.example.focusstudy;

import static org.junit.Assert.assertEquals;

import org.junit.Test;

public class ApiTest {
    @Test
    public void queryString() {
        assertEquals("?from=2026-12-01&to=2026-12-07", Api.query("from", "2026-12-01", "to", "2026-12-07"));
        assertEquals("?to=2026-12-07", Api.query("from", null, "to", "2026-12-07"));
        assertEquals("", Api.query("from", ""));
        assertEquals("?session=5", Api.query("session", "5"));
    }

    @Test
    public void errorMessage() {
        assertEquals("이미 진행 중인 공부가 있습니다.", Api.message(409, "{\"detail\":\"이미 진행 중인 공부가 있습니다.\",\"active_session\":3}"));
        assertEquals("다시 로그인하세요", Api.message(401, "<html>"));
        assertEquals("서버 오류 (500)", Api.message(500, ""));
    }
}
