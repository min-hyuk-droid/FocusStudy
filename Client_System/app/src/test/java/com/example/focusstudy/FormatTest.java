package com.example.focusstudy;

import static org.junit.Assert.assertEquals;

import org.junit.Test;

import java.util.Calendar;

public class FormatTest {
    @Test
    public void duration() {
        assertEquals("40초", Format.duration(40));
        assertEquals("0초", Format.duration(-3));
        assertEquals("1분 10초", Format.duration(70));
        assertEquals("7분", Format.duration(7 * 60));
        assertEquals("12분", Format.duration(12 * 60 + 59));
        assertEquals("1시간 42분", Format.duration(102 * 60));
        assertEquals("2시간", Format.duration(120 * 60));
        assertEquals("1시간 30분", Format.goal(90));
    }

    @Test
    public void clockAndDate() {
        String iso = "2026-12-04T16:00:54.805103+09:00";
        assertEquals("16:00", Format.clock(iso));
        assertEquals("16:00:54", Format.clockSeconds(iso));
        assertEquals("12/04", Format.monthDay(iso));
        assertEquals("", Format.clock(""));
    }

    @Test
    public void epochSecondsUsesOffset() {
        long kst = Format.epochSeconds("2026-12-04T16:00:54.805103+09:00");
        long utc = Format.epochSeconds("2026-12-04T07:00:54Z");
        assertEquals(utc, kst);
        assertEquals(40, Format.epochSeconds("2026-12-04T16:01:34+09:00") - kst);
        assertEquals(0, Format.epochSeconds("오늘"));
    }

    @Test
    public void percent() {
        assertEquals(85, Format.percent(102 * 60, 120 * 60));
        assertEquals(100, Format.percent(200, 100));
        assertEquals(0, Format.percent(10, 0));
    }

    @Test
    public void mondayOfWeek() {
        for (int offset = -2; offset <= 0; offset++) {
            assertEquals(Calendar.MONDAY, StatsActivity.monday(offset).get(Calendar.DAY_OF_WEEK));
        }
    }
}
