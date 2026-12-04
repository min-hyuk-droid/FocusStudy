package com.example.focusstudy;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

import android.content.Context;

import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;

import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;

import java.util.List;

/** 오프라인 기록 저장소(SQLite): 에뮬레이터에서 실행 (메모리 DB) */
@RunWith(AndroidJUnit4.class)
public class ReportStoreTest {
    private ReportStore store;

    @Before
    public void setUp() {
        Context context = InstrumentationRegistry.getInstrumentation().getTargetContext();
        store = new ReportStore(context, null);
    }

    @After
    public void tearDown() {
        store.close();
    }

    @Test
    public void saveReplaceAndOrder() {
        store.saveReport("cloud", 1, "2026-12-03T20:00:00+09:00", "{\"v\":1}");
        store.saveReport("cloud", 2, "2026-12-04T14:00:00+09:00", "{\"v\":2}");
        store.saveReport("cloud", 1, "2026-12-03T20:00:00+09:00", "{\"v\":3}");  // 다시 열면 최신으로
        List<ReportStore.Saved> list = store.reports("cloud");
        assertEquals(2, list.size());
        assertEquals(2, list.get(0).sessionId);  // 최근 공부 먼저
        assertEquals("{\"v\":3}", store.reportJson("cloud", 1));
    }

    @Test
    public void serversAreSeparated() {
        store.saveReport("local", 1, "2026-12-04T10:00:00+09:00", "{}");
        assertTrue(store.reports("cloud").isEmpty());
        assertNull(store.reportJson("cloud", 1));
    }

    @Test
    public void photosAndDelete() {
        store.saveReport("cloud", 5, "2026-12-04T14:00:00+09:00", "{}");
        store.savePhoto("cloud", 5, new ReportStore.Photo(10, "[5607] cell phone", new byte[]{1, 2, 3}));
        store.savePhoto("cloud", 5, new ReportStore.Photo(11, "[5607] cell phone", new byte[]{4}));
        List<ReportStore.Photo> photos = store.photos("cloud", 5);
        assertEquals(2, photos.size());
        assertEquals(11, photos.get(0).imageId);
        assertEquals(3, photos.get(1).jpeg.length);
        store.delete("cloud", 5);
        assertTrue(store.photos("cloud", 5).isEmpty());
        assertNull(store.reportJson("cloud", 5));
    }
}
