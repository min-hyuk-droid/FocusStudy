package com.example.focusstudy;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.graphics.Bitmap;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;

import androidx.core.app.NotificationCompat;
import androidx.core.app.NotificationManagerCompat;
import androidx.core.content.ContextCompat;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * 휴대폰 사용 알림: 공부 중에는 앱을 닫아도 POLL_MS 마다 GET /api/sessions/active/ 로 확인하고,
 * Edge 가 '휴대폰 사용(30초 초과)'을 기록해 횟수가 늘면 "다시 집중" 알림(감지 사진 포함)을 띄운다.
 * 30초 이하 짧은 확인은 기록만 되고 알리지 않는다. 공부가 끝나면 스스로 멈춘다.
 */
public class FocusMonitorService extends Service {
    public static final long POLL_MS = 10_000;
    private static final String CHANNEL_STATUS = "focus_status";
    private static final String CHANNEL_ALERT = "focus_alert";
    private static final int ID_STATUS = 1;
    private static final int ID_ALERT = 2;
    // 상태 알림과 감지 알림이 시스템 자동 묶음으로 합쳐지면 눌러도 리포트가 열리지 않아 그룹을 나눔
    private static final String GROUP_STATUS = "com.example.focusstudy.STATUS";
    private static final String GROUP_ALERT = "com.example.focusstudy.ALERT";

    public static volatile boolean running = false;

    private final Handler handler = new Handler(Looper.getMainLooper());
    private final ExecutorService executor = Executors.newSingleThreadExecutor();
    private final Runnable poll = this::pollOnce;
    private int sessionId = 0;
    private int lastPhoneCount = -1;

    public static void start(Context context) {
        ContextCompat.startForegroundService(context, new Intent(context, FocusMonitorService.class));
    }

    @Override
    public void onCreate() {
        super.onCreate();
        createChannels();
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        Notification status = statusNotification("공부 중 · 휴대폰 사용을 확인하고 있어요");
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            startForeground(ID_STATUS, status, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC);
        } else {
            startForeground(ID_STATUS, status);
        }
        if (!running) {
            running = true;
            handler.post(poll);
        }
        return START_STICKY;
    }

    /** Android 15: dataSync 포그라운드 서비스는 하루 6시간 제한 → 시간이 다 되면 멈춤 */
    @Override
    public void onTimeout(int startId, int fgsType) {
        stopSelf();
    }

    private void pollOnce() {
        executor.execute(() -> {
            Account account = new Account(this);
            try {
                JSONObject active = account.api().active();
                if (!active.optBoolean("active")) {
                    handler.post(this::stopSelf);  // 공부 종료
                    return;
                }
                SessionInfo session = new SessionInfo(active.getJSONObject("session"));
                if (session.id != sessionId) {  // 새 세션: 지난 횟수는 알리지 않음
                    sessionId = session.id;
                    lastPhoneCount = session.phoneCount;
                }
                if (session.phoneCount > lastPhoneCount) {
                    lastPhoneCount = session.phoneCount;
                    alert(account, session);
                }
                updateStatus("공부 중 · 순공부 " + Format.duration(session.studySeconds)
                        + " · 휴대폰 " + session.phoneCount + "회");
            } catch (Api.ApiException e) {
                if (e.unauthorized()) {
                    handler.post(this::stopSelf);
                    return;
                }
                updateStatus("서버 확인 실패: " + e.getMessage());
            } catch (JSONException e) {
                updateStatus("서버 응답 형식 오류");
            }
            handler.postDelayed(poll, POLL_MS);
        });
    }

    /** "휴대폰 사용 감지 (3회째)" + 가장 최근 감지 사진 */
    private void alert(Account account, SessionInfo session) {
        Bitmap photo = null;
        try {
            JSONArray images = account.api().images(session.id);  // 최신 먼저
            if (images.length() > 0) {
                photo = Api.decode(account.api().imageBytes(images.getJSONObject(0).getString("file_url")));
            }
        } catch (Api.ApiException | JSONException e) {
            // 사진 없이 알림
        }
        Intent open = new Intent(this, ReportActivity.class)
                .putExtra(ReportActivity.EXTRA_SESSION_ID, session.id)
                .setFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        PendingIntent pi = PendingIntent.getActivity(this, session.id, open,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        NotificationCompat.Builder b = new NotificationCompat.Builder(this, CHANNEL_ALERT)
                .setSmallIcon(R.drawable.ic_phone_alert)
                .setContentTitle("휴대폰 사용 감지 (" + session.phoneCount + "회째)")
                .setContentText("30초 넘게 휴대폰을 봤어요. 다시 집중해 볼까요?")
                .setPriority(NotificationCompat.PRIORITY_HIGH)
                .setCategory(NotificationCompat.CATEGORY_REMINDER)
                .setGroup(GROUP_ALERT)
                .setAutoCancel(true)
                .setContentIntent(pi);
        if (photo != null) {
            b.setLargeIcon(photo).setStyle(new NotificationCompat.BigPictureStyle()
                    .bigPicture(photo).bigLargeIcon((Bitmap) null)
                    .setSummaryText("이번 공부 휴대폰 사용 " + session.phoneCount + "회 · " + Format.duration(session.phoneSeconds)));
        }
        notifySafely(ID_ALERT, b.build());
    }

    private Notification statusNotification(String text) {
        PendingIntent pi = PendingIntent.getActivity(this, 0,
                new Intent(this, MainActivity.class).setFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP),
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        return new NotificationCompat.Builder(this, CHANNEL_STATUS)
                .setSmallIcon(R.drawable.ic_phone_alert)
                .setContentTitle("FocusStudy")
                .setContentText(text)
                .setOngoing(true)
                .setOnlyAlertOnce(true)
                .setGroup(GROUP_STATUS)
                .setContentIntent(pi)
                .build();
    }

    private void updateStatus(String text) {
        notifySafely(ID_STATUS, statusNotification(text));
    }

    private void notifySafely(int id, Notification n) {
        try {
            NotificationManagerCompat.from(this).notify(id, n);
        } catch (SecurityException e) {
            // 알림 권한이 꺼져 있음
        }
    }

    private void createChannels() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) {
            return;
        }
        NotificationManager nm = getSystemService(NotificationManager.class);
        nm.createNotificationChannel(new NotificationChannel(CHANNEL_STATUS, "공부 중 상태",
                NotificationManager.IMPORTANCE_LOW));
        nm.createNotificationChannel(new NotificationChannel(CHANNEL_ALERT, "휴대폰 사용 알림",
                NotificationManager.IMPORTANCE_HIGH));
    }

    @Override
    public void onDestroy() {
        running = false;
        handler.removeCallbacksAndMessages(null);
        executor.shutdownNow();
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}
