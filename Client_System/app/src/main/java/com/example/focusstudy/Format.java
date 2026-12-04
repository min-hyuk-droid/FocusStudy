package com.example.focusstudy;

/** 화면 표시용 시간 형식. 서버 시각은 "2026-12-04T16:00:54.123+09:00" (서버 시간대 Asia/Seoul) */
public final class Format {
    private Format() {
    }

    /** 초 → "1시간 42분", "7분", "1분 10초"(10분 미만은 초까지), "40초" */
    public static String duration(int seconds) {
        if (seconds < 60) {
            return Math.max(0, seconds) + "초";
        }
        int minutes = seconds / 60;
        int hours = minutes / 60;
        if (hours == 0) {
            return minutes < 10 && seconds % 60 != 0 ? minutes + "분 " + (seconds % 60) + "초" : minutes + "분";
        }
        return minutes % 60 == 0 ? hours + "시간" : hours + "시간 " + (minutes % 60) + "분";
    }

    /** 분 → "2시간", "1시간 30분", "45분" */
    public static String goal(int minutes) {
        return duration(minutes * 60);
    }

    /** "2026-12-04T16:00:54..." → "16:00" */
    public static String clock(String iso) {
        return iso != null && iso.length() >= 16 ? iso.substring(11, 16) : "";
    }

    /** "2026-12-04T16:00:54..." → "16:00:54" */
    public static String clockSeconds(String iso) {
        return iso != null && iso.length() >= 19 ? iso.substring(11, 19) : clock(iso);
    }

    /** "2026-12-04..." → "12/04" */
    public static String monthDay(String iso) {
        return iso != null && iso.length() >= 10 ? iso.substring(5, 7) + "/" + iso.substring(8, 10) : "";
    }

    /** "2026-12-04T16:00:54.123456+09:00" → 1970년부터 초 (시간대 반영). 형식이 다르면 0 */
    public static long epochSeconds(String iso) {
        if (iso == null || iso.length() < 19) {
            return 0;
        }
        try {
            java.util.Calendar c = java.util.Calendar.getInstance(java.util.TimeZone.getTimeZone("UTC"));
            c.clear();
            c.set(Integer.parseInt(iso.substring(0, 4)), Integer.parseInt(iso.substring(5, 7)) - 1,
                    Integer.parseInt(iso.substring(8, 10)), Integer.parseInt(iso.substring(11, 13)),
                    Integer.parseInt(iso.substring(14, 16)), Integer.parseInt(iso.substring(17, 19)));
            long seconds = c.getTimeInMillis() / 1000;
            String tail = iso.substring(19);
            int sign = Math.max(tail.lastIndexOf('+'), tail.lastIndexOf('-'));
            if (sign >= 0 && tail.length() - sign >= 6) {  // +09:00
                int offset = Integer.parseInt(tail.substring(sign + 1, sign + 3)) * 3600
                        + Integer.parseInt(tail.substring(sign + 4, sign + 6)) * 60;
                seconds -= tail.charAt(sign) == '+' ? offset : -offset;
            }
            return seconds;
        } catch (NumberFormatException e) {
            return 0;
        }
    }

    /** 진행 비율 0~100 */
    public static int percent(int value, int total) {
        if (total <= 0) {
            return 0;
        }
        return (int) Math.min(100, Math.round(value * 100.0 / total));
    }
}
