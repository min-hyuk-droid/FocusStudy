package com.example.focusstudy;

import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import android.database.sqlite.SQLiteOpenHelper;

import java.util.ArrayList;
import java.util.List;

/**
 * 오프라인 기록: 열어 본 세션 리포트(JSON)와 감지 사진(JPEG)을 기기 SQLite 에 저장해
 * 서버에 연결되지 않아도 다시 볼 수 있게 한다. 서버(로컬·클라우드)별로 구분한다.
 */
public class ReportStore extends SQLiteOpenHelper {
    private static final String DB_NAME = "focusstudy_reports.db";
    private static final int DB_VERSION = 1;

    public static final class Saved {
        public final String server;
        public final int sessionId;
        public final String startedAt;
        public final String json;

        Saved(String server, int sessionId, String startedAt, String json) {
            this.server = server;
            this.sessionId = sessionId;
            this.startedAt = startedAt;
            this.json = json;
        }
    }

    public static final class Photo {
        public final int imageId;
        public final String title;
        public final byte[] jpeg;

        public Photo(int imageId, String title, byte[] jpeg) {
            this.imageId = imageId;
            this.title = title;
            this.jpeg = jpeg;
        }
    }

    public ReportStore(Context context) {
        this(context, DB_NAME);
    }

    /** name 이 null 이면 메모리 DB (테스트용) */
    public ReportStore(Context context, String name) {
        super(context.getApplicationContext(), name, null, DB_VERSION);
    }

    @Override
    public void onCreate(SQLiteDatabase db) {
        db.execSQL("CREATE TABLE reports (server TEXT NOT NULL, session_id INTEGER NOT NULL, "
                + "started_at TEXT NOT NULL, json TEXT NOT NULL, saved_at INTEGER NOT NULL, "
                + "PRIMARY KEY (server, session_id))");
        db.execSQL("CREATE TABLE photos (server TEXT NOT NULL, session_id INTEGER NOT NULL, "
                + "image_id INTEGER NOT NULL, title TEXT NOT NULL, jpeg BLOB NOT NULL, "
                + "PRIMARY KEY (server, image_id))");
    }

    @Override
    public void onUpgrade(SQLiteDatabase db, int oldVersion, int newVersion) {
        db.execSQL("DROP TABLE IF EXISTS photos");
        db.execSQL("DROP TABLE IF EXISTS reports");
        onCreate(db);
    }

    /** 같은 세션을 다시 열면 최신 내용으로 바꾼다 */
    public void saveReport(String server, int sessionId, String startedAt, String json) {
        ContentValues v = new ContentValues();
        v.put("server", server);
        v.put("session_id", sessionId);
        v.put("started_at", startedAt);
        v.put("json", json);
        v.put("saved_at", System.currentTimeMillis());
        getWritableDatabase().insertWithOnConflict("reports", null, v, SQLiteDatabase.CONFLICT_REPLACE);
    }

    public void savePhoto(String server, int sessionId, Photo photo) {
        ContentValues v = new ContentValues();
        v.put("server", server);
        v.put("session_id", sessionId);
        v.put("image_id", photo.imageId);
        v.put("title", photo.title);
        v.put("jpeg", photo.jpeg);
        getWritableDatabase().insertWithOnConflict("photos", null, v, SQLiteDatabase.CONFLICT_REPLACE);
    }

    /** 최근 공부 먼저 */
    public List<Saved> reports(String server) {
        List<Saved> list = new ArrayList<>();
        try (Cursor c = getReadableDatabase().query("reports",
                new String[]{"server", "session_id", "started_at", "json"},
                "server = ?", new String[]{server}, null, null, "started_at DESC")) {
            while (c.moveToNext()) {
                list.add(new Saved(c.getString(0), c.getInt(1), c.getString(2), c.getString(3)));
            }
        }
        return list;
    }

    public String reportJson(String server, int sessionId) {
        try (Cursor c = getReadableDatabase().query("reports", new String[]{"json"},
                "server = ? AND session_id = ?", new String[]{server, String.valueOf(sessionId)},
                null, null, null)) {
            return c.moveToFirst() ? c.getString(0) : null;
        }
    }

    public List<Photo> photos(String server, int sessionId) {
        List<Photo> list = new ArrayList<>();
        try (Cursor c = getReadableDatabase().query("photos", new String[]{"image_id", "title", "jpeg"},
                "server = ? AND session_id = ?", new String[]{server, String.valueOf(sessionId)},
                null, null, "image_id DESC")) {
            while (c.moveToNext()) {
                list.add(new Photo(c.getInt(0), c.getString(1), c.getBlob(2)));
            }
        }
        return list;
    }

    public void delete(String server, int sessionId) {
        SQLiteDatabase db = getWritableDatabase();
        String[] args = {server, String.valueOf(sessionId)};
        db.delete("photos", "server = ? AND session_id = ?", args);
        db.delete("reports", "server = ? AND session_id = ?", args);
    }
}
