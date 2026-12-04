package com.example.focusstudy;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.RectF;
import android.graphics.Typeface;
import android.util.AttributeSet;
import android.view.View;

import androidx.core.content.ContextCompat;
import androidx.core.content.res.ResourcesCompat;

/** 주간 통계: 요일별 순공부(노랑)·휴대폰 사용(빨강) 시간 막대 차트 */
public class BarChartView extends View {
    private final Paint bar = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint text = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint grid = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final RectF rect = new RectF();
    private final float dp;
    private String[] labels = new String[0];
    private int[] study = new int[0];   // 분
    private int[] phone = new int[0];   // 분

    public BarChartView(Context context, AttributeSet attrs) {
        super(context, attrs);
        dp = getResources().getDisplayMetrics().density;
        Typeface font = ResourcesCompat.getFont(context, R.font.jua);
        text.setTypeface(font);
        text.setTextSize(12 * dp);
        text.setTextAlign(Paint.Align.CENTER);
        text.setColor(ContextCompat.getColor(context, R.color.text_secondary));
        grid.setColor(ContextCompat.getColor(context, R.color.outline));
        grid.setStrokeWidth(dp);
    }

    public void setData(String[] labels, int[] studyMinutes, int[] phoneMinutes) {
        this.labels = labels;
        this.study = studyMinutes;
        this.phone = phoneMinutes;
        setContentDescription(describe());
        invalidate();
    }

    private String describe() {
        StringBuilder sb = new StringBuilder("요일별 순공부·휴대폰 시간");
        for (int i = 0; i < labels.length; i++) {
            sb.append(", ").append(labels[i]).append(" 순공부 ").append(study[i]).append("분 휴대폰 ").append(phone[i]).append("분");
        }
        return sb.toString();
    }

    @Override
    protected void onMeasure(int widthMeasureSpec, int heightMeasureSpec) {
        setMeasuredDimension(MeasureSpec.getSize(widthMeasureSpec), (int) (220 * dp));
    }

    @Override
    protected void onDraw(Canvas canvas) {
        int n = labels.length;
        if (n == 0) {
            return;
        }
        float w = getWidth(), h = getHeight();
        float top = 20 * dp, bottom = h - 24 * dp, chartH = bottom - top;
        int max = 60;  // 최소 1시간 눈금
        for (int i = 0; i < n; i++) {
            max = Math.max(max, Math.max(study[i], phone[i]));
        }
        max = (max + 59) / 60 * 60;  // 시간 단위로 올림
        canvas.drawLine(0, bottom, w, bottom, grid);
        canvas.drawLine(0, top, w, top, grid);
        text.setTextAlign(Paint.Align.LEFT);
        canvas.drawText((max / 60) + "시간", 0, top - 6 * dp, text);
        text.setTextAlign(Paint.Align.CENTER);

        float slot = w / n, barW = Math.min(18 * dp, slot / 3), r = 4 * dp;
        for (int i = 0; i < n; i++) {
            float cx = slot * i + slot / 2;
            float sh = chartH * study[i] / max, ph = chartH * phone[i] / max;
            bar.setColor(ContextCompat.getColor(getContext(), R.color.study));
            rect.set(cx - barW - 1 * dp, bottom - sh, cx - 1 * dp, bottom);
            canvas.drawRoundRect(rect, r, r, bar);
            bar.setColor(ContextCompat.getColor(getContext(), R.color.phone));
            rect.set(cx + 1 * dp, bottom - ph, cx + barW + 1 * dp, bottom);
            canvas.drawRoundRect(rect, r, r, bar);
            canvas.drawText(labels[i], cx, h - 6 * dp, text);
        }
    }
}
