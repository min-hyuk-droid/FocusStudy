package com.example.focusstudy;

import android.os.Bundle;
import android.widget.TextView;

import androidx.appcompat.app.AppCompatActivity;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.text.SimpleDateFormat;
import java.util.Calendar;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** ④ 주간 통계: GET /api/stats/daily/?from=월요일&to=일요일 */
public class StatsActivity extends AppCompatActivity {
    private static final String[] DAYS = {"월", "화", "수", "목", "금", "토", "일"};

    private final ExecutorService executor = Executors.newSingleThreadExecutor();
    private Account account;
    private int weekOffset = 0;  // 0 = 이번 주

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_stats);
        account = new Account(this);
        ((TextView) findViewById(R.id.textScreenTitle)).setText("주간 통계");
        findViewById(R.id.btnBack).setOnClickListener(v -> finish());
        findViewById(R.id.btnPrevWeek).setOnClickListener(v -> {
            weekOffset--;
            load();
        });
        findViewById(R.id.btnNextWeek).setOnClickListener(v -> {
            weekOffset++;
            load();
        });
        load();
    }

    @Override
    protected void onDestroy() {
        executor.shutdownNow();
        super.onDestroy();
    }

    /** 이번 주(+offset) 월요일 */
    static Calendar monday(int weekOffset) {
        Calendar c = Calendar.getInstance(Locale.KOREA);
        int dow = c.get(Calendar.DAY_OF_WEEK);  // 일=1 ... 토=7
        c.add(Calendar.DAY_OF_MONTH, -((dow + 5) % 7) + 7 * weekOffset);
        return c;
    }

    private void load() {
        findViewById(R.id.btnNextWeek).setEnabled(weekOffset < 0);
        SimpleDateFormat iso = new SimpleDateFormat("yyyy-MM-dd", Locale.KOREA);
        Calendar mon = monday(weekOffset);
        Calendar sun = (Calendar) mon.clone();
        sun.add(Calendar.DAY_OF_MONTH, 6);
        String from = iso.format(mon.getTime()), to = iso.format(sun.getTime());
        ((TextView) findViewById(R.id.textWeek)).setText(Format.monthDay(from) + " ~ " + Format.monthDay(to));
        TextView status = findViewById(R.id.textStatus);
        status.setText("불러오는 중…");
        Api api = account.api();
        executor.execute(() -> {
            try {
                JSONObject stats = api.dailyStats(from, to);
                runOnUiThread(() -> {
                    try {
                        render(stats);
                        status.setText(account.serverName() + " 서버 · " + account.username());
                    } catch (JSONException e) {
                        status.setText("서버 응답 형식 오류");
                    }
                });
            } catch (Api.ApiException e) {
                runOnUiThread(() -> status.setText("불러오지 못했습니다: " + e.getMessage()));
            }
        });
    }

    private void render(JSONObject stats) throws JSONException {
        JSONArray days = stats.getJSONArray("days");
        String[] labels = new String[days.length()];
        int[] study = new int[days.length()], phone = new int[days.length()];
        int totalStudy = 0, totalPhone = 0, totalSession = 0, totalAway = 0, phoneCount = 0, sessions = 0;
        int bestDay = -1;
        for (int i = 0; i < days.length(); i++) {
            JSONObject d = days.getJSONObject(i);
            labels[i] = DAYS[i % 7];
            study[i] = d.optInt("study_seconds") / 60;
            phone[i] = d.optInt("phone_seconds") / 60;
            totalStudy += d.optInt("study_seconds");
            totalPhone += d.optInt("phone_seconds");
            totalSession += d.optInt("session_seconds");
            totalAway += d.optInt("away_seconds");
            phoneCount += d.optInt("phone_count");
            sessions += d.optInt("sessions");
            if (d.optInt("study_seconds") > 0 && (bestDay < 0 || d.optInt("study_seconds") > days.getJSONObject(bestDay).optInt("study_seconds"))) {
                bestDay = i;
            }
        }
        ((BarChartView) findViewById(R.id.chart)).setData(labels, study, phone);

        int present = totalSession - totalAway;
        String focus = present > 0 ? Math.round(totalStudy * 100.0 / present) + "%" : "-";
        String summary = "순공부 " + Format.duration(totalStudy) + " (공부 " + sessions + "회)\n"
                + "평균 집중도 " + focus + "\n"
                + "휴대폰 사용 " + phoneCount + "회 · " + Format.duration(totalPhone) + "\n"
                + "자리 비움 " + Format.duration(totalAway);
        if (bestDay >= 0) {
            summary += "\n가장 많이 공부한 날: " + DAYS[bestDay] + "요일 " + Format.duration(days.getJSONObject(bestDay).optInt("study_seconds"));
        }
        ((TextView) findViewById(R.id.textSummary)).setText(summary);

        JSONArray hours = stats.getJSONArray("phone_by_hour");
        int worst = -1;
        for (int h = 0; h < hours.length(); h++) {
            if (hours.getInt(h) > 0 && (worst < 0 || hours.getInt(h) > hours.getInt(worst))) {
                worst = h;
            }
        }
        TextView textHour = findViewById(R.id.textHour);
        TextView textHourDetail = findViewById(R.id.textHourDetail);
        if (worst < 0) {
            textHour.setText("없음");
            textHourDetail.setText("이번 주에는 30초 넘는 휴대폰 사용이 없었습니다");
        } else {
            textHour.setText(worst + "~" + (worst + 1) + "시");
            textHourDetail.setText("이 시간대에 휴대폰 사용이 가장 많았습니다 (" + hours.getInt(worst) + "회)");
        }
    }
}
