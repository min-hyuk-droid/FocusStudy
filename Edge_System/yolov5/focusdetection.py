"""FocusStudy Edge: 공부 세션 중에만 휴대폰 사용·자리 비움을 판정해 서버에 기록

강의 ch08 ChangeDetection(토큰 로그인·사진 게시)을 이어받고, 판정은 focus_tracker.py 가 한다.
detect.py 에서 ChangeDetection 대신 FocusDetection 을 쓴다 (# added 표시).

1. 백그라운드에서 SESSION_POLL 초마다 GET /api/sessions/active/ -> 진행 중 세션·얼굴 흐림 설정
2. 세션이 없으면 판정하지 않는다 (대기)
3. phone_start: 휴대폰이 보인 마지막 프레임을 (얼굴 흐림을 켰으면 [F3] 얼굴을 흐린 뒤) 320x240 으로 줄여
   /api_root/Post/ 에 게시(세션 연결)하고 POST /api/sessions/{id}/events/ {type, at, image}
   얼굴 흐림을 켰는데 얼굴 검출 모델을 쓸 수 없으면 사진 없이 기록만 남긴다
4. phone_end, short_check, away_start, away_end: 사진 없이 시각만 기록
"""
import os
import threading
import time
from datetime import datetime

import cv2
import requests

from changedetection import ChangeDetection, save_jpg
from face_blur import FaceBlurrer
from focus_tracker import FocusConfig, FocusTracker, analyze

PHOTO_SIZE = (320, 240)


def iso(t):
    return datetime.fromtimestamp(t).astimezone().isoformat(timespec='milliseconds')


def clock(t):
    return datetime.fromtimestamp(t).strftime('%H:%M:%S')


class FocusDetection(ChangeDetection):
    def __init__(self, names):
        super().__init__(names)  # .env 읽기, 토큰 발급
        self.cfg = FocusConfig.from_env()
        self.tracker = FocusTracker(self.cfg)
        self.headers = {'Authorization': 'JWT ' + self.token, 'Accept': 'application/json'}
        self.poll_interval = float(os.environ.get('SESSION_POLL', '5'))
        self.session_id = None      # 서버에서 받은 진행 중 세션
        self.face_blur = False
        self.tracked_session = None  # 지금 판정 중인 세션
        self.last_phone_frame = None
        self.blurrer = None  # 얼굴 흐림을 처음 켤 때 모델을 읽음
        threading.Thread(target=self._poll_loop, daemon=True).start()
        print(f'[FocusStudy] 감시 준비: 휴대폰 유예 {self.cfg.phone_grace:.0f}초, 자리 비움 {self.cfg.away_after:.0f}초, '
              f'연속 {self.cfg.n_frames}프레임, 세션 확인 {self.poll_interval:.0f}초마다')

    # ---- 서버 통신 ----
    def _poll_loop(self):
        while True:
            try:
                res = requests.get(self.HOST + '/api/sessions/active/', headers=self.headers, timeout=5)
                res.raise_for_status()
                data = res.json()
                self.face_blur = bool(data.get('face_blur'))
                self.session_id = data['session']['id'] if data.get('active') else None
            except (requests.RequestException, ValueError, KeyError) as e:
                print('[FocusStudy] 세션 확인 실패:', e)  # 서버가 잠시 안 되면 마지막 상태 유지
            time.sleep(self.poll_interval)

    def _post_photo(self, session_id, frame, save_dir):
        photo = cv2.resize(frame, dsize=PHOTO_SIZE, interpolation=cv2.INTER_AREA)
        now = datetime.now()
        folder = os.path.join(str(save_dir), 'detected', now.strftime('%Y'), now.strftime('%m'), now.strftime('%d'))
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, now.strftime('%H-%M-%S-%f') + '.jpg')
        jpg = save_jpg(path, photo)  # 로컬에도 남김 (runs/.../detected)
        title = f'[{self.title_tag}] cell phone' if self.title_tag else 'cell phone'
        res = requests.post(self.HOST + '/api_root/Post/', headers=self.headers, timeout=10,
                            data={'title': title, 'text': '휴대폰 사용 (30초 초과)', 'session': session_id,
                                  'published_date': now.astimezone().isoformat()},
                            files={'image': (os.path.basename(path), jpg, 'image/jpeg')})
        res.raise_for_status()
        return res.json()['id']

    def _report(self, session_id, event, save_dir):
        body = {'type': event.type, 'at': iso(event.at)}
        if event.started_at is not None:
            body['started_at'] = iso(event.started_at)
        photo = ''
        try:
            frame = self.last_phone_frame if event.type == 'phone_start' else None
            if frame is not None and self.face_blur:
                frame, photo = self._blur(frame)
            if frame is not None:
                body['image'] = self._post_photo(session_id, frame, save_dir)
                photo += f' 사진 #{body["image"]}'
            res = requests.post(f'{self.HOST}/api/sessions/{session_id}/events/', json=body,
                                headers=self.headers, timeout=10)
            print(f'[FocusStudy] {clock(time.time())} 세션 {session_id} {event} (시각 {clock(event.at)}){photo} -> {res.status_code}')
        except (requests.RequestException, OSError, ValueError, KeyError) as e:  # 기록이 실패해도 감시는 계속
            print(f'[FocusStudy] {event.type} 기록 실패:', e)

    def _blur(self, frame):
        """[F3] 얼굴 흐림. 검출기를 쓸 수 없으면 (None, 사유) -> 사진을 올리지 않음"""
        if self.blurrer is None:
            self.blurrer = FaceBlurrer()
            if not self.blurrer.ready:
                print('[FocusStudy] 얼굴 흐림 사용 불가:', self.blurrer.error)
        if not self.blurrer.ready:
            return None, ' (얼굴 흐림 불가 -> 사진 게시 안 함)'
        blurred, count = self.blurrer.blur(frame)
        return blurred, f' 얼굴 {count}개 흐림'

    # ---- detect.py 에서 프레임마다 호출 ----
    def add(self, names, detected, save_dir, image, boxes=()):
        session_id = self.session_id
        if session_id != self.tracked_session:
            self.tracker.reset()
            self.last_phone_frame = None
            self.tracked_session = session_id
            print(f'[FocusStudy] {clock(time.time())} ' +
                  (f'세션 {session_id} 감시 시작 (얼굴 흐림 {"ON" if self.face_blur else "OFF"})' if session_id else '대기 (진행 중인 공부 없음)'))
        if session_id is None:
            return
        h, w = image.shape[:2]
        obs = analyze(boxes, w, h, self.cfg)
        if obs.phone_seen:
            self.last_phone_frame = image.copy()
        for event in self.tracker.update(time.time(), obs.phone_seen, obs.self_seen):
            self._report(session_id, event, save_dir)
