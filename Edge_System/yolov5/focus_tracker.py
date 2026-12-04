"""FocusStudy Edge 판정 로직 (네트워크·카메라와 분리해 단위 테스트 가능)

강의 ch08 Change Detection 은 클래스가 0 -> 1 로 바뀌는 순간(출현)만 게시한다.
여기서는 출현과 사라짐(1 -> 0)을 모두 보고 그 사이 시간을 잰다.

[F1] 휴대폰 사용 판정
  - 본인 주변에서 휴대폰(cell phone, 67)이 신뢰도 PHONE_CONF 이상으로 연속 N 프레임 보이면 '들었다'
  - 처음 본 뒤 30초(PHONE_GRACE)가 지나도록 계속 보이면 phone_start (사진 게시, 앱 알림)
  - 30초 안에 내려놓으면 short_check (중요한 연락 확인 등, 공부로 인정·알림 없음)
  - 검출이 프레임마다 끊기므로(손에 든 휴대폰도 일부 프레임만 검출) PHONE_GONE 초 동안
    한 번도 안 보여야 '내려놓았다'로 본다 -> phone_end
[F2] 자리 비움 판정
  - 본인 = 화면 가운데 쪽에서 가장 큰 사람(person, 0) 상자, 화면의 SELF_MIN_AREA 이상
    (뒤쪽을 지나가는 사람은 작아서 본인으로 보지 않는다)
  - 본인이 AWAY_AFTER 초 넘게 안 보이면 away_start(마지막으로 보인 시각),
    다시 연속 N 프레임 보이면 away_end
"""
import os
from dataclasses import dataclass, field

PERSON, CELL_PHONE = 0, 67  # COCO 클래스 번호


@dataclass
class FocusConfig:
    phone_conf: float = 0.5      # 휴대폰 신뢰도 하한
    person_conf: float = 0.4     # 사람 신뢰도 하한
    n_frames: int = 3            # 연속 N 프레임 (오탐 방지)
    phone_grace: float = 30.0    # 짧은 확인 유예 시간 (초)
    phone_gone: float = 5.0      # 이 시간 동안 안 보이면 내려놓은 것으로 봄 (초)
    away_after: float = 60.0     # 자리 비움 판정 시간 (초)
    self_min_area: float = 0.10  # 본인 상자 최소 넓이 (화면 대비)
    self_center: float = 0.70    # 본인 상자 중심이 화면 가운데 이 비율 안에 있어야 함 (가로)
    phone_margin: float = 0.25   # 본인 상자를 이만큼 넓힌 영역 안의 휴대폰만 셈

    ENV = {'phone_conf': 'PHONE_CONF', 'person_conf': 'PERSON_CONF', 'n_frames': 'N_FRAMES',
           'phone_grace': 'PHONE_GRACE', 'phone_gone': 'PHONE_GONE', 'away_after': 'AWAY_AFTER',
           'self_min_area': 'SELF_MIN_AREA', 'self_center': 'SELF_CENTER', 'phone_margin': 'PHONE_MARGIN'}

    @classmethod
    def from_env(cls):
        """.env 로 값 조정 (실측 튜닝용). 없으면 기본값"""
        cfg = cls()
        for name, key in cls.ENV.items():
            if os.environ.get(key):
                setattr(cfg, name, type(getattr(cfg, name))(os.environ[key]))
        return cfg


@dataclass
class Observation:
    self_seen: bool
    phone_seen: bool
    self_box: tuple = None


@dataclass
class Event:
    type: str            # phone_start, phone_end, short_check, away_start, away_end
    at: float            # 시각 (time.time() 초)
    started_at: float = None  # short_check 시작 시각

    def __str__(self):
        return self.type if self.started_at is None else f'{self.type} ({self.at - self.started_at:.1f}초)'


def _area(xyxy):
    return max(0.0, xyxy[2] - xyxy[0]) * max(0.0, xyxy[3] - xyxy[1])


def analyze(boxes, width, height, cfg):
    """boxes: [(class, confidence, (x1, y1, x2, y2)), ...] -> Observation"""
    lo, hi = width * (1 - cfg.self_center) / 2, width * (1 + cfg.self_center) / 2
    people = [xyxy for cls, conf, xyxy in boxes
              if cls == PERSON and conf >= cfg.person_conf
              and lo <= (xyxy[0] + xyxy[2]) / 2 <= hi
              and _area(xyxy) >= cfg.self_min_area * width * height]
    if not people:
        return Observation(self_seen=False, phone_seen=False)
    me = max(people, key=_area)
    mx, my = (me[2] - me[0]) * cfg.phone_margin, (me[3] - me[1]) * cfg.phone_margin
    region = (me[0] - mx, me[1] - my, me[2] + mx, me[3] + my)
    phone = any(cls == CELL_PHONE and conf >= cfg.phone_conf
                and region[0] <= (xyxy[0] + xyxy[2]) / 2 <= region[2]
                and region[1] <= (xyxy[1] + xyxy[3]) / 2 <= region[3]
                for cls, conf, xyxy in boxes)
    return Observation(self_seen=True, phone_seen=phone, self_box=tuple(me))


@dataclass
class FocusTracker:
    cfg: FocusConfig = field(default_factory=FocusConfig)

    def __post_init__(self):
        self.reset()

    def reset(self):
        self.phone_state = 'none'  # none -> grace(30초 유예) -> using
        self.phone_run = 0
        self.phone_run_start = None
        self.phone_first = None
        self.phone_last = None
        self.self_run = 0
        self.self_run_start = None
        self.self_last = None
        self.away = False

    def update(self, t, phone_seen, self_seen):
        """한 프레임 결과를 넣고, 이번 프레임에서 확정된 Event 목록을 돌려준다."""
        events = []
        if self.self_last is None:
            self.self_last = t  # 감시 시작 시각부터 자리 비움을 잰다

        # [F2] 자리 비움
        if self_seen:
            self.self_run += 1
            if self.self_run == 1:
                self.self_run_start = t
            self.self_last = t
        else:
            self.self_run = 0
        if not self.away and t - self.self_last >= self.cfg.away_after:
            self.away = True
            events.append(Event('away_start', self.self_last))
        elif self.away and self.self_run >= self.cfg.n_frames:
            self.away = False
            events.append(Event('away_end', self.self_run_start))

        # [F1] 휴대폰 사용
        if phone_seen:
            self.phone_run += 1
            if self.phone_run == 1:
                self.phone_run_start = t
            if self.phone_state != 'none' or self.phone_run >= self.cfg.n_frames:
                self.phone_last = t
        else:
            self.phone_run = 0

        if self.phone_state == 'none' and self.phone_run >= self.cfg.n_frames:
            self.phone_state = 'grace'
            self.phone_first = self.phone_run_start
        elif self.phone_state != 'none' and t - self.phone_last >= self.cfg.phone_gone:
            if self.phone_state == 'grace':
                events.append(Event('short_check', self.phone_last, started_at=self.phone_first))
            else:
                events.append(Event('phone_end', self.phone_last))
            self.phone_state = 'none'
        # 30초가 지난 시점에 실제로 보였을 때만 사용으로 확정 (내려놓은 뒤 판정 대기 중에 확정되지 않게)
        if self.phone_state == 'grace' and self.phone_last - self.phone_first >= self.cfg.phone_grace:
            self.phone_state = 'using'
            events.append(Event('phone_start', self.phone_first))
        return events

    @property
    def phone_in_use(self):
        return self.phone_state == 'using'
