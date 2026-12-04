package com.example.focusstudy;

import android.Manifest;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.View;
import android.widget.AdapterView;
import android.widget.ArrayAdapter;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.Spinner;
import android.widget.TextView;
import android.widget.Toast;

import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;
import androidx.appcompat.app.AlertDialog;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.content.ContextCompat;
import androidx.swiperefreshlayout.widget.SwipeRefreshLayout;

import com.google.android.material.button.MaterialButton;
import com.google.android.material.materialswitch.MaterialSwitch;
import com.google.android.material.progressindicator.LinearProgressIndicator;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Calendar;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** ① 홈: 로그인·목표 설정·공부 시작/종료·진행 중 기록·얼굴 흐림·최근 기록 */
public class MainActivity extends AppCompatActivity {
    private static final int GOAL_STEP = 30;
    private static final int GOAL_MIN = 30;
    private static final int GOAL_MAX = 12 * 60;
    private static final long LIVE_REFRESH_MS = 10_000;

    private final ExecutorService executor = Executors.newSingleThreadExecutor();
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final Runnable liveRefresh = this::refresh;

    private Account account;
    private SwipeRefreshLayout swipeRefresh;
    private MaterialButton btnAccount;
    private MaterialButton btnStartStop;
    private TextView textGoal;
    private TextView textTodayProgress;
    private LinearProgressIndicator progressToday;
    private View cardActive;
    private TextView textActiveTitle;
    private TextView textActiveStudy;
    private TextView textActivePhone;
    private TextView textActiveAway;
    private MaterialSwitch switchFaceBlur;
    private LinearLayout listRecent;
    private TextView textRecentEmpty;
    private TextView textStatus;

    private SessionInfo active;          // 진행 중 세션 (없으면 null)
    private boolean bindingSwitch = false;
    private boolean busy = false;
    private boolean askedLogin = false;
    private ActivityResultLauncher<String> notificationPermission;

    /** 화면에 그릴 서버 응답 묶음 */
    private static final class HomeData {
        SessionInfo active;
        boolean faceBlur;
        int todayStudySeconds;
        final List<SessionInfo> recent = new ArrayList<>();
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_main);
        account = new Account(this);

        swipeRefresh = findViewById(R.id.swipeRefresh);
        btnAccount = findViewById(R.id.btnAccount);
        btnStartStop = findViewById(R.id.btnStartStop);
        textGoal = findViewById(R.id.textGoal);
        textTodayProgress = findViewById(R.id.textTodayProgress);
        progressToday = findViewById(R.id.progressToday);
        cardActive = findViewById(R.id.cardActive);
        textActiveTitle = findViewById(R.id.textActiveTitle);
        textActiveStudy = findViewById(R.id.textActiveStudy);
        textActivePhone = findViewById(R.id.textActivePhone);
        textActiveAway = findViewById(R.id.textActiveAway);
        switchFaceBlur = findViewById(R.id.switchFaceBlur);
        listRecent = findViewById(R.id.listRecent);
        textRecentEmpty = findViewById(R.id.textRecentEmpty);
        textStatus = findViewById(R.id.textStatus);

        notificationPermission = registerForActivityResult(new ActivityResultContracts.RequestPermission(),
                granted -> {
                    if (!granted) {
                        Toast.makeText(this, "알림 권한이 없으면 휴대폰 사용 알림을 받을 수 없습니다", Toast.LENGTH_LONG).show();
                    }
                    FocusMonitorService.start(this);
                });

        setupServerSpinner();
        swipeRefresh.setOnRefreshListener(this::refresh);
        btnAccount.setOnClickListener(v -> onClickAccount());
        btnStartStop.setOnClickListener(v -> onClickStartStop());
        findViewById(R.id.btnGoalMinus).setOnClickListener(v -> changeGoal(-GOAL_STEP));
        findViewById(R.id.btnGoalPlus).setOnClickListener(v -> changeGoal(GOAL_STEP));
        findViewById(R.id.btnStats).setOnClickListener(v -> startActivity(new Intent(this, StatsActivity.class)));
        findViewById(R.id.btnHistory).setOnClickListener(v -> startActivity(new Intent(this, HistoryActivity.class)));
        switchFaceBlur.setOnCheckedChangeListener((b, checked) -> {
            if (!bindingSwitch) {
                setFaceBlur(checked);
            }
        });
        showGoal(0);
    }

    @Override
    protected void onResume() {
        super.onResume();
        updateAccountButton();
        refresh();
    }

    @Override
    protected void onPause() {
        super.onPause();
        handler.removeCallbacks(liveRefresh);
    }

    @Override
    protected void onDestroy() {
        executor.shutdownNow();
        super.onDestroy();
    }

    // ------------------------------------------------------------------ 서버·로그인

    private void setupServerSpinner() {
        Spinner spinner = findViewById(R.id.spinnerServer);
        ArrayAdapter<String> adapter = new ArrayAdapter<>(this, android.R.layout.simple_spinner_item, Account.SERVER_NAMES);
        adapter.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);
        spinner.setAdapter(adapter);
        spinner.setSelection(account.serverIndex(), false);
        spinner.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener() {
            @Override
            public void onItemSelected(AdapterView<?> parent, View view, int position, long id) {
                if (position != account.serverIndex()) {
                    account.setServerIndex(position);
                    askedLogin = false;
                    updateAccountButton();
                    refresh();
                }
            }

            @Override
            public void onNothingSelected(AdapterView<?> parent) {
            }
        });
    }

    private void updateAccountButton() {
        btnAccount.setText(account.isLoggedIn() ? account.username() : "로그인");
    }

    private void onClickAccount() {
        if (!account.isLoggedIn()) {
            showLogin();
            return;
        }
        new AlertDialog.Builder(this)
                .setTitle(account.username() + " (" + account.serverName() + " 서버)")
                .setMessage("로그아웃할까요? 저장된 보안키(토큰)가 지워집니다.")
                .setNegativeButton("취소", null)
                .setPositiveButton("로그아웃", (d, w) -> {
                    stopService(new Intent(this, FocusMonitorService.class));
                    account.logout();
                    updateAccountButton();
                    refresh();
                })
                .show();
    }

    /** POST /api-token-auth/ → 토큰을 Keystore 로 암호화해 저장 (비밀번호는 저장하지 않음) */
    private void showLogin() {
        View form = getLayoutInflater().inflate(R.layout.dialog_login, null);
        EditText editUsername = form.findViewById(R.id.editUsername);
        EditText editPassword = form.findViewById(R.id.editPassword);
        AlertDialog dialog = new AlertDialog.Builder(this)
                .setTitle("로그인 (" + account.serverName() + " 서버)")
                .setView(form)
                .setNegativeButton("취소", null)
                .setPositiveButton("로그인", null)
                .create();
        dialog.setOnShowListener(d -> dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(b -> {
            String username = editUsername.getText().toString().trim();
            String password = editPassword.getText().toString();
            if (username.isEmpty()) {
                editUsername.setError("아이디를 입력하세요");
                return;
            }
            if (password.isEmpty()) {
                editPassword.setError("비밀번호를 입력하세요");
                return;
            }
            b.setEnabled(false);
            String baseUrl = account.baseUrl();
            executor.execute(() -> {
                String error = null;
                try {
                    String token = Api.login(baseUrl, username, password);
                    if (!account.saveLogin(username, token)) {
                        error = "보안키를 안전하게 저장하지 못했습니다";
                    }
                } catch (Api.ApiException e) {
                    error = e.code == 400 ? "아이디 또는 비밀번호가 틀렸습니다" : e.getMessage();
                }
                String message = error;
                runOnUiThread(() -> {
                    b.setEnabled(true);
                    if (message != null) {
                        editPassword.setError(message);
                        return;
                    }
                    dialog.dismiss();
                    updateAccountButton();
                    Toast.makeText(this, username + " 로그인 완료", Toast.LENGTH_SHORT).show();
                    refresh();
                });
            });
        }));
        dialog.show();
    }

    // ------------------------------------------------------------------ 화면 갱신

    private void refresh() {
        handler.removeCallbacks(liveRefresh);
        if (!account.isLoggedIn()) {
            swipeRefresh.setRefreshing(false);
            render(null);
            textStatus.setText(account.serverName() + " 서버에 로그인하세요");
            if (!askedLogin) {
                askedLogin = true;
                showLogin();
            }
            return;
        }
        Api api = account.api();
        executor.execute(() -> {
            HomeData data = new HomeData();
            String error = null;
            boolean unauthorized = false;
            try {
                JSONObject a = api.active();
                data.faceBlur = a.optBoolean("face_blur");
                data.active = a.optBoolean("active") ? new SessionInfo(a.getJSONObject("session")) : null;
                String today = day(0);
                JSONObject stats = api.dailyStats(today, today);
                data.todayStudySeconds = stats.getJSONArray("days").getJSONObject(0).optInt("study_seconds");
                JSONArray list = api.sessions(day(-6), null);
                for (int i = 0; i < list.length(); i++) {
                    data.recent.add(new SessionInfo(list.getJSONObject(i)));
                }
            } catch (Api.ApiException e) {
                error = e.getMessage();
                unauthorized = e.unauthorized();
            } catch (JSONException e) {
                error = "서버 응답 형식 오류";
            }
            String message = error;
            boolean relogin = unauthorized;
            runOnUiThread(() -> {
                swipeRefresh.setRefreshing(false);
                if (isFinishing()) {
                    return;
                }
                if (message != null) {
                    textStatus.setText(message + " (" + account.baseUrl() + ")");
                    if (relogin) {
                        account.logout();
                        updateAccountButton();
                        askedLogin = false;
                        refresh();
                    }
                    return;
                }
                textStatus.setText(account.serverName() + " 서버 · " + account.baseUrl());
                render(data);
            });
        });
    }

    private void render(HomeData data) {
        active = data == null ? null : data.active;
        btnStartStop.setEnabled(data != null && !busy);
        btnStartStop.setText(active == null ? "공부 시작" : "공부 종료");
        showGoal(data == null ? 0 : data.todayStudySeconds);

        cardActive.setVisibility(active == null ? View.GONE : View.VISIBLE);
        if (active != null) {
            textActiveTitle.setText("공부 중 · " + Format.duration(active.totalSeconds));
            textActiveStudy.setText("순공부 " + Format.duration(active.studySeconds) + " · 집중도 " + active.focusText());
            textActivePhone.setText("휴대폰 사용 " + active.phoneCount + "회 · " + Format.duration(active.phoneSeconds)
                    + "   (짧은 확인 " + active.checkCount + "회)");
            textActiveAway.setText("자리 비움 " + active.awayCount + "회 · " + Format.duration(active.awaySeconds));
            if (!FocusMonitorService.running) {
                startMonitor();
            }
            handler.postDelayed(liveRefresh, LIVE_REFRESH_MS);
        }

        bindingSwitch = true;
        switchFaceBlur.setEnabled(data != null);
        switchFaceBlur.setChecked(data != null && data.faceBlur);
        bindingSwitch = false;

        listRecent.removeAllViews();
        List<SessionInfo> recent = data == null ? new ArrayList<>() : data.recent;
        textRecentEmpty.setVisibility(recent.isEmpty() ? View.VISIBLE : View.GONE);
        for (SessionInfo s : recent) {
            TextView row = (TextView) getLayoutInflater().inflate(R.layout.item_session, listRecent, false);
            row.setText(s.oneLine());
            row.setOnClickListener(v -> openReport(s.id));
            listRecent.addView(row);
        }
    }

    private void showGoal(int todayStudySeconds) {
        int goal = account.goalMinutes();
        textGoal.setText(Format.goal(goal));
        progressToday.setProgressCompat(Format.percent(todayStudySeconds, goal * 60), true);
        textTodayProgress.setText("오늘 순공부 " + Format.duration(todayStudySeconds) + " / " + Format.goal(goal));
    }

    private void changeGoal(int delta) {
        int goal = Math.max(GOAL_MIN, Math.min(GOAL_MAX, account.goalMinutes() + delta));
        account.setGoalMinutes(goal);
        refresh();
    }

    // ------------------------------------------------------------------ 공부 시작·종료

    private void onClickStartStop() {
        if (active == null) {
            runSession(() -> account.api().startSession(account.goalMinutes()), "공부를 시작했습니다. 노트북 웹캠이 휴대폰 사용을 기록합니다", false);
        } else {
            int id = active.id;
            new AlertDialog.Builder(this)
                    .setTitle("공부를 끝낼까요?")
                    .setMessage("지금까지 " + Format.duration(active.totalSeconds) + " 공부했습니다.")
                    .setNegativeButton("계속하기", null)
                    .setPositiveButton("공부 종료", (d, w) -> runSession(() -> account.api().endSession(id), null, true))
                    .show();
        }
    }

    private interface SessionCall {
        JSONObject run() throws Api.ApiException;
    }

    private void runSession(SessionCall call, String doneMessage, boolean openReport) {
        busy = true;
        btnStartStop.setEnabled(false);
        executor.execute(() -> {
            String error = null;
            int sessionId = 0;
            try {
                sessionId = call.run().getInt("id");
            } catch (Api.ApiException e) {
                error = e.getMessage();
            } catch (JSONException e) {
                error = "서버 응답 형식 오류";
            }
            String message = error;
            int id = sessionId;
            runOnUiThread(() -> {
                busy = false;
                if (message != null) {
                    Toast.makeText(this, message, Toast.LENGTH_LONG).show();
                } else if (openReport) {
                    stopService(new Intent(this, FocusMonitorService.class));
                    openReport(id);
                } else {
                    Toast.makeText(this, doneMessage, Toast.LENGTH_LONG).show();
                    startMonitor();
                }
                refresh();
            });
        });
    }

    /** 휴대폰 사용 알림 서비스 시작 (Android 13+ 는 알림 권한을 먼저 묻는다) */
    private void startMonitor() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU
                && ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS)
                != PackageManager.PERMISSION_GRANTED) {
            notificationPermission.launch(Manifest.permission.POST_NOTIFICATIONS);
            return;
        }
        FocusMonitorService.start(this);
    }

    private void setFaceBlur(boolean on) {
        Api api = account.api();
        executor.execute(() -> {
            String error = null;
            try {
                api.setFaceBlur(on);
            } catch (Api.ApiException e) {
                error = e.getMessage();
            }
            String message = error;
            runOnUiThread(() -> {
                if (message != null) {
                    Toast.makeText(this, "설정 실패: " + message, Toast.LENGTH_LONG).show();
                    bindingSwitch = true;
                    switchFaceBlur.setChecked(!on);
                    bindingSwitch = false;
                } else {
                    Toast.makeText(this, on ? "얼굴 흐림 켜짐 (다음 사진부터)" : "얼굴 흐림 꺼짐", Toast.LENGTH_SHORT).show();
                }
            });
        });
    }

    private void openReport(int sessionId) {
        startActivity(new Intent(this, ReportActivity.class).putExtra(ReportActivity.EXTRA_SESSION_ID, sessionId));
    }

    /** 오늘 + offset 일 → "yyyy-MM-dd" */
    static String day(int offset) {
        Calendar c = Calendar.getInstance();
        c.add(Calendar.DAY_OF_MONTH, offset);
        return new SimpleDateFormat("yyyy-MM-dd", Locale.KOREA).format(c.getTime());
    }
}
