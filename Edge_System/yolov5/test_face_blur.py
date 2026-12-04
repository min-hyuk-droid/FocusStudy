"""얼굴 흐림 단위 테스트 (모델 파일 없이 모자이크·안전장치 확인)

실행:  python -m unittest test_face_blur -v
"""
import unittest

import numpy as np

from face_blur import FaceBlurrer, pixelate


class PixelateTest(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(5607)
        self.image = rng.integers(0, 255, (240, 320, 3), dtype=np.uint8)

    def test_only_face_region_changes(self):
        out = pixelate(self.image, [(100, 60, 80, 80)], margin=0.25)
        region = (slice(40, 160), slice(80, 200))  # 상자를 25% 넓힌 영역
        self.assertFalse(np.array_equal(out[region], self.image[region]))
        self.assertTrue(np.array_equal(out[:, :70], self.image[:, :70]))
        self.assertTrue(np.array_equal(out[170:], self.image[170:]))
        self.assertLessEqual(len(np.unique(out[region].reshape(-1, 3), axis=0)), 8 * 8)  # 8x8 블록으로 뭉개짐

    def test_original_untouched_and_edges_clipped(self):
        before = self.image.copy()
        out = pixelate(self.image, [(-20, -20, 60, 60), (300, 220, 50, 50)])
        self.assertTrue(np.array_equal(self.image, before))
        self.assertEqual(out.shape, self.image.shape)

    def test_no_faces(self):
        self.assertTrue(np.array_equal(pixelate(self.image, []), self.image))


class SafetyTest(unittest.TestCase):
    def test_missing_model_is_not_ready(self):
        blurrer = FaceBlurrer(model_path='없는_모델.onnx')
        self.assertFalse(blurrer.ready)
        self.assertIn('모델 없음', blurrer.error)


if __name__ == '__main__':
    unittest.main()
