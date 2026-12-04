"""[F3] 얼굴 흐림: 사용자가 켜면(앱 설정 → 서버 → Edge) 게시 전에 사진 속 얼굴(뒤쪽 사람 포함)을 흐린다.

얼굴 검출은 OpenCV FaceDetectorYN(YuNet, opencv_zoo 의 ONNX 모델)을 쓴다.
모델 파일은 저장소에 넣지 않으며 FACE_MODEL(기본 Edge_System/models_extra/face_detection_yunet_2023mar.onnx)에 둔다.
흐림을 켰는데 모델을 쓸 수 없으면 얼굴이 그대로 올라가지 않도록 사진을 게시하지 않는다(기록만 남김).
"""
import os
import pathlib

import cv2
import numpy as np

DEFAULT_MODEL = pathlib.Path(__file__).resolve().parent.parent / 'models_extra' / 'face_detection_yunet_2023mar.onnx'


def pixelate(image, boxes, margin=0.25, blocks=8):
    """boxes: [(x, y, w, h), ...] 영역을 넓혀서 모자이크 (원본은 바꾸지 않고 사본을 돌려줌)"""
    out = image.copy()
    H, W = out.shape[:2]
    for x, y, w, h in boxes:
        mx, my = w * margin, h * margin
        x1, y1 = max(0, int(x - mx)), max(0, int(y - my))
        x2, y2 = min(W, int(x + w + mx)), min(H, int(y + h + my))
        if x2 - x1 < 2 or y2 - y1 < 2:
            continue
        roi = out[y1:y2, x1:x2]
        small = cv2.resize(roi, (blocks, blocks), interpolation=cv2.INTER_LINEAR)
        out[y1:y2, x1:x2] = cv2.resize(small, (x2 - x1, y2 - y1), interpolation=cv2.INTER_NEAREST)
    return out


class FaceBlurrer:
    def __init__(self, model_path=None, score=0.6):
        self.model_path = pathlib.Path(model_path or os.environ.get('FACE_MODEL') or DEFAULT_MODEL)
        self.score = float(os.environ.get('FACE_SCORE', score))
        self.detector = None
        self.error = ''
        if not self.model_path.exists():
            self.error = f'얼굴 검출 모델 없음: {self.model_path.name}'
            return
        try:
            # cv2 는 한글 경로의 파일을 못 여는 경우가 있어(사진 저장 문제와 같은 원인) 파일 내용을 메모리로 넘긴다
            model = np.frombuffer(self.model_path.read_bytes(), dtype=np.uint8)
            self.detector = cv2.FaceDetectorYN.create('onnx', model, np.zeros(0, np.uint8), (320, 320), self.score)
        except (cv2.error, OSError) as e:
            self.error = f'얼굴 검출기를 만들 수 없음: {e}'

    @property
    def ready(self):
        return self.detector is not None

    def faces(self, image):
        h, w = image.shape[:2]
        self.detector.setInputSize((w, h))
        _, found = self.detector.detect(image)
        return [] if found is None else [tuple(map(float, f[:4])) for f in found]

    def blur(self, image):
        """얼굴을 흐린 사본과 얼굴 수"""
        boxes = self.faces(image)
        return pixelate(image, boxes), len(boxes)
