package com.example.focusstudy;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.RectF;
import android.util.AttributeSet;
import android.view.View;

import androidx.core.content.ContextCompat;

/** 세션 타임라인 막대: 전체(순공부, 노랑) 위에 휴대폰 사용(빨강)·짧은 확인(연한 빨강)·자리 비움(회색) 구간 */
public class TimelineView extends View {
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final RectF rect = new RectF();
    private SessionInfo session;

    public TimelineView(Context context, AttributeSet attrs) {
        super(context, attrs);
    }

    public void setSession(SessionInfo session) {
        this.session = session;
        invalidate();
    }

    @Override
    protected void onMeasure(int widthMeasureSpec, int heightMeasureSpec) {
        int height = (int) (28 * getResources().getDisplayMetrics().density);
        setMeasuredDimension(MeasureSpec.getSize(widthMeasureSpec), height);
    }

    @Override
    protected void onDraw(Canvas canvas) {
        float w = getWidth(), h = getHeight(), r = h / 3;
        paint.setColor(ContextCompat.getColor(getContext(), R.color.study));
        rect.set(0, 0, w, h);
        canvas.drawRoundRect(rect, r, r, paint);
        if (session == null || session.totalSeconds <= 0) {
            return;
        }
        long start = Format.epochSeconds(session.startedAt);
        for (SessionInfo.Event e : session.events) {
            float from = (Format.epochSeconds(e.startedAt) - start) / (float) session.totalSeconds;
            float to = from + e.seconds / (float) session.totalSeconds;
            from = Math.max(0, Math.min(1, from));
            to = Math.max(from + 0.004f, Math.min(1, to));  // 짧은 구간도 보이게 최소 폭
            int color = "phone".equals(e.kind) ? R.color.phone : "away".equals(e.kind) ? R.color.away : R.color.check;
            paint.setColor(ContextCompat.getColor(getContext(), color));
            canvas.drawRect(from * w, 0, to * w, h, paint);
        }
    }
}
