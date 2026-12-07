package com.example.focusstudy;

import android.os.Bundle;
import android.view.View;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;

import androidx.appcompat.app.AlertDialog;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.content.ContextCompat;
import androidx.recyclerview.widget.GridLayoutManager;
import androidx.recyclerview.widget.RecyclerView;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * ③ 세션 리포트. GET /api/sessions/{id}/ 와 [요구조건] Image 목록·획득 API
 * (GET /api/images/?session=, GET /api/images/{id}/file/) 를 사용한다.
 * 받은 리포트와 사진은 오프라인 기록(SQLite)에 저장하고, 서버에 연결되지 않으면 저장된 것을 보여 준다.
 */
public class ReportActivity extends AppCompatActivity {
    public static final String EXTRA_SESSION_ID = "session_id";
    public static final String EXTRA_OFFLINE = "offline";

    private final ExecutorService executor = Executors.newSingleThreadExecutor();
    private Account account;
    private ReportStore store;
    private PhotoAdapter photoAdapter;
    private TextView textStatus;
    private TextView textPhotosEmpty;
    private int sessionId;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_report);
        account = new Account(this);
        store = new ReportStore(this);
        sessionId = getIntent().getIntExtra(EXTRA_SESSION_ID, 0);
        ((TextView) findViewById(R.id.textScreenTitle)).setText("세션 리포트");
        findViewById(R.id.btnBack).setOnClickListener(v -> finish());
        textStatus = findViewById(R.id.textStatus);
        textPhotosEmpty = findViewById(R.id.textPhotosEmpty);
        RecyclerView recycler = findViewById(R.id.recyclerPhotos);
        recycler.setLayoutManager(new GridLayoutManager(this, 2));
        photoAdapter = new PhotoAdapter(this::showPhoto);
        recycler.setAdapter(photoAdapter);

        if (getIntent().getBooleanExtra(EXTRA_OFFLINE, false)) {
            showSaved("저장된 기록 (오프라인)");
        } else {
            load();
        }
    }

    @Override
    protected void onDestroy() {
        executor.shutdownNow();
        super.onDestroy();
    }

    private void load() {
        textStatus.setText("불러오는 중…");
        Api api = account.api();
        String server = account.serverKey();
        executor.execute(() -> {
            try {
                JSONObject json = api.session(sessionId);
                SessionInfo session = new SessionInfo(json);
                store.saveReport(server, sessionId, session.startedAt, json.toString());
                runOnUiThread(() -> render(session));

                // Image 목록 → 각 Image 획득 (보안키 필요, 본인 사진만)
                JSONArray images = api.images(sessionId);
                List<PhotoAdapter.Item> items = new ArrayList<>();
                for (int i = 0; i < images.length(); i++) {
                    JSONObject image = images.getJSONObject(i);
                    byte[] jpeg = api.imageBytes(image.getString("file_url"));
                    int imageId = image.getInt("id");
                    String title = image.optString("title");
                    store.savePhoto(server, sessionId, new ReportStore.Photo(imageId, title, jpeg));
                    items.add(new PhotoAdapter.Item(imageId, title, Format.clockSeconds(image.optString("published_date")),
                            Api.decode(jpeg)));
                }
                runOnUiThread(() -> {
                    showPhotos(items);
                    textStatus.setText(account.serverName() + " 서버 · " + account.username() + " · 기기에 저장됨 (오프라인으로 다시 볼 수 있음)");
                });
            } catch (Api.ApiException e) {
                runOnUiThread(() -> showSaved(account.username() + " · 서버에 연결할 수 없어 저장된 기록을 보여 줍니다: " + e.getMessage()));
            } catch (JSONException e) {
                runOnUiThread(() -> textStatus.setText("서버 응답 형식 오류"));
            }
        });
    }

    /** 오프라인 기록(SQLite)에서 보여 주기 */
    private void showSaved(String status) {
        String server = account.serverKey();
        executor.execute(() -> {
            String json = store.reportJson(server, sessionId);
            List<PhotoAdapter.Item> items = new ArrayList<>();
            for (ReportStore.Photo p : store.photos(server, sessionId)) {
                items.add(new PhotoAdapter.Item(p.imageId, p.title, "저장된 사진", Api.decode(p.jpeg)));
            }
            runOnUiThread(() -> {
                textStatus.setText(status);
                if (json == null) {
                    textStatus.setText(status + "\n이 세션은 기기에 저장된 기록이 없습니다.");
                    return;
                }
                try {
                    render(new SessionInfo(new JSONObject(json)));
                    showPhotos(items);
                } catch (JSONException e) {
                    textStatus.setText("저장된 기록이 손상되었습니다");
                }
            });
        });
    }

    private void render(SessionInfo s) {
        String end = s.active ? "공부 중" : Format.clock(s.endedAt);
        ((TextView) findViewById(R.id.textPeriod)).setText(Format.monthDay(s.startedAt) + "  "
                + Format.clock(s.startedAt) + " ~ " + end + "  (세션 " + Format.duration(s.totalSeconds) + ")");
        ((TextView) findViewById(R.id.textStudy)).setText(Format.duration(s.studySeconds));
        ((TextView) findViewById(R.id.textFocus)).setText(s.focusText());
        ((TextView) findViewById(R.id.textPhone)).setText(Format.duration(s.phoneSeconds));
        ((TextView) findViewById(R.id.textPhoneCount)).setText(s.phoneCount + "회 · 짧은 확인 " + s.checkCount + "회");
        ((TextView) findViewById(R.id.textAway)).setText(Format.duration(s.awaySeconds));
        ((TextView) findViewById(R.id.textAwayCount)).setText(s.awayCount + "회");
        ((TextView) findViewById(R.id.textGoalResult)).setText("목표 " + Format.goal(s.goalMinutes) + " 중 "
                + Format.percent(s.studySeconds, s.goalMinutes * 60) + "% 달성");
        ((TimelineView) findViewById(R.id.timeline)).setSession(s);

        LinearLayout list = findViewById(R.id.listEvents);
        list.removeAllViews();
        if (s.events.isEmpty()) {
            TextView row = (TextView) getLayoutInflater().inflate(R.layout.item_event, list, false);
            row.setText("휴대폰 사용·자리 비움 기록 없음");
            list.addView(row);
        }
        for (SessionInfo.Event e : s.events) {
            TextView row = (TextView) getLayoutInflater().inflate(R.layout.item_event, list, false);
            String length = e.endedAt.isEmpty() ? "진행 중" : Format.duration(e.seconds);
            row.setText(Format.clockSeconds(e.startedAt) + "  " + e.label() + "  " + length + (e.imageId > 0 ? "  · 사진" : ""));
            int color = "phone".equals(e.kind) ? R.color.phone : "away".equals(e.kind) ? R.color.text_secondary : R.color.text_primary;
            row.setTextColor(ContextCompat.getColor(this, color));
            list.addView(row);
        }
    }

    private void showPhotos(List<PhotoAdapter.Item> items) {
        photoAdapter.setItems(items);
        textPhotosEmpty.setVisibility(items.isEmpty() ? View.VISIBLE : View.GONE);
        textPhotosEmpty.setText("감지 사진이 없습니다 (30초 넘게 휴대폰을 사용하면 사진이 남습니다)");
    }

    private void showPhoto(PhotoAdapter.Item item) {
        ImageView image = new ImageView(this);
        image.setAdjustViewBounds(true);
        image.setImageBitmap(item.bitmap);
        int pad = (int) (16 * getResources().getDisplayMetrics().density);
        image.setPadding(pad, pad, pad, 0);
        new AlertDialog.Builder(this)
                .setTitle(item.title + "  " + item.time)
                .setView(image)
                .setPositiveButton("닫기", null)
                .show();
    }
}
