package com.example.focusstudy;

import android.content.Context;
import android.content.SharedPreferences;

/**
 * 접속할 서버(로컬·클라우드)와 그 서버의 로그인 정보.
 * 토큰은 SecureTokenStore(Android Keystore 암호화)에만 두고, 비밀번호는 저장하지 않는다.
 */
public final class Account {
    public static final String[] SERVER_NAMES = {"로컬", "클라우드"};
    private static final String[] SERVER_URLS = {BuildConfig.LOCAL_URL, BuildConfig.REMOTE_URL};
    private static final String[] SERVER_KEYS = {"local", "cloud"};
    private static final String PREFS = "focusstudy";

    private final Context context;
    private final SharedPreferences prefs;
    private final SecureTokenStore tokens;

    public Account(Context context) {
        this.context = context.getApplicationContext();
        prefs = this.context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        tokens = new SecureTokenStore(this.context);
    }

    public int serverIndex() {
        return Math.max(0, Math.min(SERVER_KEYS.length - 1, prefs.getInt("server", 1)));
    }

    public void setServerIndex(int index) {
        prefs.edit().putInt("server", index).apply();
    }

    public String serverKey() {
        return SERVER_KEYS[serverIndex()];
    }

    public String serverName() {
        return SERVER_NAMES[serverIndex()];
    }

    public String baseUrl() {
        return SERVER_URLS[serverIndex()];
    }

    public String token() {
        return tokens.load(serverKey());
    }

    public String username() {
        return prefs.getString("user_" + serverKey(), "");
    }

    public boolean isLoggedIn() {
        return !token().isEmpty();
    }

    public boolean saveLogin(String username, String token) {
        if (!tokens.save(serverKey(), token)) {
            return false;
        }
        prefs.edit().putString("user_" + serverKey(), username).apply();
        return true;
    }

    public void logout() {
        tokens.clear(serverKey());
        prefs.edit().remove("user_" + serverKey()).apply();
    }

    public int goalMinutes() {
        return prefs.getInt("goal_minutes", 120);
    }

    public void setGoalMinutes(int minutes) {
        prefs.edit().putInt("goal_minutes", minutes).apply();
    }

    public Api api() {
        return new Api(baseUrl(), token());
    }
}
