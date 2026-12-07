# FocusStudy

모바일/웹서비스 프로젝트 FinalTerm. 노트북 웹캠과 YOLOv5로 공부 중 **휴대폰 사용**과 **자리 비움**을 자동으로 기록하고,
순공부 시간·집중도·주간 통계를 Android 앱으로 보여 주는 서비스.

```
Root
├─ Edge_System/      YOLOv5 + 판정(휴대폰 30초 유예, 자리 비움, 얼굴 흐림) → 서버에 기록·사진 게시
├─ Service_System/   Django REST 서버 (PythonAnywhere)
├─ Client_System/    Android Native App (Java)
└─ url.txt           배포 주소·조회용 계정 안내
```

외부 원본 코드: [ultralytics/yolov5](https://github.com/ultralytics/yolov5) `af08ba1` (2026-10-21), AGPL-3.0 ([LICENSE](Edge_System/yolov5/LICENSE)).
첫 커밋이 원본 그대로이고, 이후 커밋에서 바꾼 줄은 `# added` 로 표시했다.

## 판정 규칙

| 구분 | 조건 | 처리 |
|---|---|---|
| 짧은 확인 | 휴대폰 30초 이하 | 공부로 인정, 알림 없음 (기록만) |
| 휴대폰 사용 | 휴대폰 30초 초과 | 사진 게시 + 앱 "다시 집중" 알림, 순공부에서 제외 |
| 자리 비움 | 본인이 1분 넘게 안 보임 | 순공부에서 제외, 집중도 감점 없음 |

- 순공부 = 세션 − 자리 비움 − 휴대폰 사용(30초 초과), 집중도 = 순공부 ÷ (세션 − 자리 비움) × 100
- 본인 = 화면 가운데 쪽에서 가장 큰 사람(화면의 10% 이상). 휴대폰은 본인 주변에서 신뢰도 0.5 이상, 연속 3프레임
- 손에 든 휴대폰도 프레임마다 검출이 끊기므로 5초 동안 안 보여야 내려놓은 것으로 본다

## Service_System (Django)

```powershell
cd Service_System
python -m venv venv
venv\Scripts\pip install -r requirements.txt
venv\Scripts\python manage.py migrate
venv\Scripts\python manage.py create_app_user student      # 사용자 생성, 토큰 출력 (Edge 의 BLOG_TOKEN)
venv\Scripts\python manage.py changepassword student       # 앱·웹 로그인 비밀번호
venv\Scripts\python manage.py runserver                    # http://127.0.0.1:8000
venv\Scripts\python manage.py test blog focus              # 서버 테스트
```

| 환경변수 | 설명 |
|---|---|
| `DJANGO_SECRET_KEY` | 비밀키 (저장소에 넣지 않음). 배포 서버는 필수, 로컬(DEBUG)에서 비우면 실행할 때마다 임시 키 |
| `DJANGO_DEBUG` | 배포 서버는 `False` |

배포(PythonAnywhere): 업로드 사진 폴더 `/media/` 는 Static files 에 연결하지 않는다. 사진은 로그인한 본인만
`/api/images/{id}/file/` 로 받는다.

| 메소드 | 주소 | 설명 |
|---|---|---|
| POST | `/api-token-auth/` | 보안키(토큰) 발급 (1분 5회 제한) |
| GET·POST | `/api_root/Post/` | 사진 게시 (본인 글만, Edge 가 사용) |
| GET | `/api/images/?session=&from=&to=` | **Image 목록** (본인 사진만) |
| GET | `/api/images/{id}/`, `/api/images/{id}/file/` | **Image 획득** |
| POST | `/api/sessions/` | 공부 시작 `{"goal_minutes":120}` |
| PATCH | `/api/sessions/{id}/` | 공부 종료 `{"ended":true}` |
| GET | `/api/sessions/?from=&to=`, `/api/sessions/{id}/` | 세션 목록, 리포트(타임라인) |
| GET | `/api/sessions/active/` | 진행 중 세션·얼굴 흐림 설정 (Edge·앱) |
| POST | `/api/sessions/{id}/events/` | `phone_start`·`phone_end`·`short_check`·`away_start`·`away_end` |
| GET·PATCH | `/api/settings/` | 얼굴 흐림 `{"face_blur":true}` |
| GET | `/api/stats/daily/?from=&to=` | 일별 순공부·휴대폰·자리 비움·집중도, 시간대별 휴대폰 사용 |

모든 API 는 `Authorization: JWT <토큰>` 이 필요하고 본인 기록만 돌려준다. 웹 화면(`/`)도 로그인한 본인 사진만 보여 준다.

## Edge_System (YOLOv5)

```powershell
cd Edge_System\yolov5
python -m venv venv
venv\Scripts\pip install -r requirements.txt
copy .env.example .env                                     # 값 채우기 (.env 는 저장소에 올리지 않음)
venv\Scripts\python detect.py --weights yolov5s.pt --source 0 --classes 0 67   # 노트북 웹캠, person·cell phone
venv\Scripts\python -m unittest test_focus_tracker test_face_blur              # 판정·얼굴 흐림 테스트
```

얼굴 흐림 모델: [opencv_zoo YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet)
`face_detection_yunet_2023mar.onnx` 를 `Edge_System/models_extra/` 에 둔다 (저장소에는 넣지 않음).
얼굴 흐림을 켰는데 모델이 없으면 사진 없이 기록만 남긴다.

| 환경변수 (`.env`) | 설명 |
|---|---|
| `BLOG_HOST` | 서버 주소 (예: `https://smh0927.pythonanywhere.com`) |
| `BLOG_TOKEN` | 사용자 토큰 (또는 `BLOG_USERNAME`·`BLOG_PASSWORD` 로 발급) |
| `TITLE_TAG` | 게시 제목 앞 표시 (`5607`) |
| `SESSION_POLL` | 진행 중 세션 확인 주기(초), 기본 5 |
| `PHONE_CONF` `PERSON_CONF` `N_FRAMES` `PHONE_GRACE` `PHONE_GONE` `AWAY_AFTER` `SELF_MIN_AREA` `SELF_CENTER` `PHONE_MARGIN` | 판정 값 조정 (`focus_tracker.py` 의 `FocusConfig`) |
| `FACE_MODEL` `FACE_SCORE` | 얼굴 검출 모델 경로, 신뢰도 하한 |
| `FOCUS_EXPERIMENT` | `1` 이면 실험 모드: 서버 없이 판정만, 사진 저장·게시 안 함 |
| `FOCUS_LOG` | 프레임 기록 CSV 경로 (`1` 이면 `runs/focus_logs/`). 상자 좌표와 판정만 남기고 영상은 남기지 않음 |

### 실측 실험: 30초 유예의 근거, 책상 위 / 손에 든 휴대폰 구분

`Edge_System/experiments/` — 안내 창(`guide.py`, 맨 앞에 뜨고 신호음으로 단계 안내)을 따라
장면 6개(C), 정해진 시간 들기 8번(B), 자연 행동 13번(A)을 하고, 프레임 기록을 같은 판정기로 다시 재생해 분석한다.

```powershell
cd Edge_System\yolov5
$env:FOCUS_EXPERIMENT='1'; $env:FOCUS_LOG='..\experiments\data\frames.csv'
venv\Scripts\python detect.py --weights yolov5s.pt --source 0 --classes 0 67 --nosave --view-img
# 다른 터미널에서 (스페이스: 시작/완료, S: 건너뛰기, Esc: 끝내기)
venv\Scripts\python ..\experiments\guide.py ..\experiments\data\markers.csv
# 끝난 뒤
venv\Scripts\python ..\experiments\analyze.py ..\experiments\data\frames.csv ..\experiments\data\markers.csv -o ..\experiments\results
cd ..\experiments; ..\yolov5\venv\Scripts\python -m unittest test_analyze   # 가상 기록으로 분석 스크립트 검증
```

## Client_System (Android)

Android Studio 로 `Client_System` 을 열어 실행하거나:

```powershell
cd Client_System
.\gradlew.bat testDebugUnitTest assembleDebug               # 단위 테스트 + APK
.\gradlew.bat connectedDebugAndroidTest                     # 오프라인 기록(SQLite) 테스트 (에뮬레이터)
.\gradlew.bat -PlocalUrl=http://10.0.2.2:8765 assembleDebug # 로컬 서버 포트가 8000 이 아닐 때
```

화면: ① 홈(로그인·목표·공부 시작/종료·얼굴 흐림·최근 기록) ② 휴대폰 사용 알림(사진 포함)
③ 세션 리포트(순공부·집중도·타임라인·감지 사진) ④ 주간 통계(요일별 막대 차트·흐트러지는 시간대), 저장된 기록(오프라인).
서버는 앱 위쪽에서 로컬(`10.0.2.2:8000`)·클라우드를 고른다. 토큰은 Android Keystore 로 암호화해 저장한다.
