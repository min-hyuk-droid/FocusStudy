package com.example.focusstudy;

import android.content.Intent;
import android.os.Bundle;
import android.widget.LinearLayout;
import android.widget.TextView;

import androidx.appcompat.app.AlertDialog;
import androidx.appcompat.app.AppCompatActivity;

import org.json.JSONException;
import org.json.JSONObject;

import java.util.List;

/** 저장된 기록 (오프라인): 서버 연결 없이 기기 SQLite 의 리포트 목록을 보여 준다 */
public class HistoryActivity extends AppCompatActivity {
    private Account account;
    private ReportStore store;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_history);
        account = new Account(this);
        store = new ReportStore(this);
        ((TextView) findViewById(R.id.textScreenTitle)).setText("저장된 기록 (" + account.serverName() + " · " + account.username() + ")");
        findViewById(R.id.btnBack).setOnClickListener(v -> finish());
    }

    @Override
    protected void onResume() {
        super.onResume();
        show();
    }

    private void show() {
        LinearLayout list = findViewById(R.id.listSaved);
        list.removeAllViews();
        List<ReportStore.Saved> saved = store.reports(account.serverKey());
        if (saved.isEmpty()) {
            TextView empty = (TextView) getLayoutInflater().inflate(R.layout.item_session, list, false);
            empty.setText("저장된 기록이 없습니다. 리포트를 한 번 열면 저장됩니다.");
            list.addView(empty);
            return;
        }
        for (ReportStore.Saved s : saved) {
            TextView row = (TextView) getLayoutInflater().inflate(R.layout.item_session, list, false);
            try {
                row.setText(new SessionInfo(new JSONObject(s.json)).oneLine());
            } catch (JSONException e) {
                row.setText(Format.monthDay(s.startedAt) + " (손상된 기록)");
            }
            row.setOnClickListener(v -> startActivity(new Intent(this, ReportActivity.class)
                    .putExtra(ReportActivity.EXTRA_SESSION_ID, s.sessionId)
                    .putExtra(ReportActivity.EXTRA_OFFLINE, true)));
            row.setOnLongClickListener(v -> {
                new AlertDialog.Builder(this)
                        .setTitle("저장된 기록 지우기")
                        .setMessage("이 기기에서만 지웁니다. 서버 기록은 남습니다.")
                        .setNegativeButton("취소", null)
                        .setPositiveButton("지우기", (d, w) -> {
                            store.delete(s.server, s.sessionId);
                            show();
                        })
                        .show();
                return true;
            });
            list.addView(row);
        }
    }
}
