package com.example.focusstudy;

import android.graphics.Bitmap;
import android.graphics.BitmapFactory;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.io.UnsupportedEncodingException;
import java.net.HttpURLConnection;
import java.net.URL;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;

/**
 * FocusStudy 서버 REST API (보안키 'Authorization: JWT <token>').
 * 네트워크 작업이므로 반드시 백그라운드 스레드에서 호출한다.
 */
public final class Api {
    private static final int CONNECT_TIMEOUT_MS = 8000;
    private static final int READ_TIMEOUT_MS = 15000;

    /** HTTP 오류 (code=-1 이면 서버에 연결하지 못함) */
    public static final class ApiException extends Exception {
        public final int code;

        ApiException(int code, String message) {
            super(message);
            this.code = code;
        }

        public boolean unauthorized() {
            return code == HttpURLConnection.HTTP_UNAUTHORIZED;
        }
    }

    private final String baseUrl;
    private final String token;

    public Api(String baseUrl, String token) {
        this.baseUrl = baseUrl;
        this.token = token;
    }

    // ---------------------------------------------------------------- 로그인

    /** POST /api-token-auth/ → 토큰 */
    public static String login(String baseUrl, String username, String password) throws ApiException {
        String form = "username=" + enc(username)
                + "&password=" + enc(password);
        byte[] body = send(baseUrl + "/api-token-auth/", "POST", null,
                "application/x-www-form-urlencoded", form.getBytes(StandardCharsets.UTF_8));
        try {
            return new JSONObject(new String(body, StandardCharsets.UTF_8)).getString("token");
        } catch (JSONException e) {
            throw new ApiException(-1, "응답 형식 오류");
        }
    }

    // ---------------------------------------------------------------- 공부 세션

    /** POST /api/sessions/ 공부 시작 */
    public JSONObject startSession(int goalMinutes) throws ApiException {
        return object("POST", "/api/sessions/", "{\"goal_minutes\":" + goalMinutes + "}");
    }

    /** PATCH /api/sessions/{id}/ {"ended": true} 공부 종료 */
    public JSONObject endSession(int id) throws ApiException {
        return object("PATCH", "/api/sessions/" + id + "/", "{\"ended\":true}");
    }

    /** GET /api/sessions/active/ 진행 중 세션·얼굴 흐림 설정 */
    public JSONObject active() throws ApiException {
        return object("GET", "/api/sessions/active/", null);
    }

    /** GET /api/sessions/{id}/ 세션 리포트 (타임라인 포함) */
    public JSONObject session(int id) throws ApiException {
        return object("GET", "/api/sessions/" + id + "/", null);
    }

    /** GET /api/sessions/?from= 세션 목록 */
    public JSONArray sessions(String from, String to) throws ApiException {
        return array("/api/sessions/" + query("from", from, "to", to));
    }

    /** GET /api/stats/daily/?from=&to= 일별 통계 */
    public JSONObject dailyStats(String from, String to) throws ApiException {
        return object("GET", "/api/stats/daily/" + query("from", from, "to", to), null);
    }

    /** PATCH /api/settings/ 얼굴 흐림 켜기·끄기 */
    public JSONObject setFaceBlur(boolean on) throws ApiException {
        return object("PATCH", "/api/settings/", "{\"face_blur\":" + on + "}");
    }

    // ---------------------------------------------------------------- [요구조건] Image 목록·획득 API

    /** GET /api/images/?session= Image 목록 */
    public JSONArray images(int sessionId) throws ApiException {
        return array("/api/images/" + query("session", String.valueOf(sessionId)));
    }

    /** GET /api/images/{id}/file/ Image 획득 (원본 JPEG 바이트) */
    public byte[] imageBytes(String fileUrl) throws ApiException {
        return send(fileUrl, "GET", token, null, null);
    }

    public static Bitmap decode(byte[] jpeg) {
        return jpeg == null ? null : BitmapFactory.decodeByteArray(jpeg, 0, jpeg.length);
    }

    // ---------------------------------------------------------------- 공통

    static String query(String... pairs) {
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i + 1 < pairs.length; i += 2) {
            if (pairs[i + 1] == null || pairs[i + 1].isEmpty()) {
                continue;
            }
            sb.append(sb.length() == 0 ? '?' : '&')
                    .append(pairs[i]).append('=')
                    .append(enc(pairs[i + 1]));
        }
        return sb.toString();
    }

    /** encode(String, Charset) 는 API 33 부터라 minSdk 24 기기에서 멈춘다 -> 문자열 인코딩 이름을 쓴다 */
    static String enc(String s) {
        try {
            return URLEncoder.encode(s, "UTF-8");
        } catch (UnsupportedEncodingException e) {
            throw new IllegalStateException(e);
        }
    }

    private JSONObject object(String method, String path, String json) throws ApiException {
        byte[] body = send(baseUrl + path, method, token, json == null ? null : "application/json",
                json == null ? null : json.getBytes(StandardCharsets.UTF_8));
        try {
            return new JSONObject(new String(body, StandardCharsets.UTF_8));
        } catch (JSONException e) {
            throw new ApiException(-1, "응답 형식 오류");
        }
    }

    private JSONArray array(String path) throws ApiException {
        byte[] body = send(baseUrl + path, "GET", token, null, null);
        try {
            return new JSONArray(new String(body, StandardCharsets.UTF_8));
        } catch (JSONException e) {
            throw new ApiException(-1, "응답 형식 오류");
        }
    }

    private static byte[] send(String url, String method, String token, String contentType, byte[] body)
            throws ApiException {
        HttpURLConnection conn = null;
        try {
            conn = (HttpURLConnection) new URL(url).openConnection();
            conn.setConnectTimeout(CONNECT_TIMEOUT_MS);
            conn.setReadTimeout(READ_TIMEOUT_MS);
            conn.setRequestProperty("Accept", "application/json");
            if (token != null && !token.isEmpty()) {
                conn.setRequestProperty("Authorization", "JWT " + token);
            }
            if ("PATCH".equals(method)) {  // HttpURLConnection 은 PATCH 를 지원하지 않음 → Django 가 읽는 헤더로 대신
                conn.setRequestMethod("POST");
                conn.setRequestProperty("X-HTTP-Method-Override", "PATCH");
            } else {
                conn.setRequestMethod(method);
            }
            if (body != null) {
                conn.setDoOutput(true);
                conn.setRequestProperty("Content-Type", contentType);
                try (OutputStream out = conn.getOutputStream()) {
                    out.write(body);
                }
            }
            int code = conn.getResponseCode();
            if (code >= 400) {
                String detail = "";
                try (InputStream err = conn.getErrorStream()) {
                    if (err != null) {
                        detail = new String(readAll(err), StandardCharsets.UTF_8);
                    }
                }
                throw new ApiException(code, message(code, detail));
            }
            try (InputStream in = conn.getInputStream()) {
                return readAll(in);
            }
        } catch (IOException e) {
            throw new ApiException(-1, "서버에 연결할 수 없습니다");
        } finally {
            if (conn != null) {
                conn.disconnect();
            }
        }
    }

    static String message(int code, String body) {
        try {
            JSONObject json = new JSONObject(body);
            if (json.has("detail")) {
                return json.getString("detail");
            }
        } catch (JSONException ignored) {
            // HTML 오류 페이지 등
        }
        switch (code) {
            case HttpURLConnection.HTTP_UNAUTHORIZED:
                return "다시 로그인하세요";
            case HttpURLConnection.HTTP_NOT_FOUND:
                return "찾을 수 없습니다";
            case 429:
                return "요청이 너무 많습니다. 1분 뒤 다시 시도하세요";
            default:
                return "서버 오류 (" + code + ")";
        }
    }

    private static byte[] readAll(InputStream in) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buf = new byte[8192];
        int n;
        while ((n = in.read(buf)) != -1) {
            out.write(buf, 0, n);
        }
        return out.toByteArray();
    }
}
