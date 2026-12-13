# 빈 깔때기 2차 확인 (카메라) — 적외선이 실수로 PRESENT를 내도 배출을 막음
#   python3 empty_check.py --capture 10   깔때기를 비운 상태에서 기준 사진 10장 저장 (카메라 위치 바꾸면 다시)
#   python3 empty_check.py                실시간 점수 확인 (물건 넣고 빼 보기)  Ctrl+C 종료
# 원리: 빈 깔때기 기준 사진들에 없던 '새 경계선'이 화면에서 차지하는 비율(%)을 잼.
#       빈 깔때기 0.0~0.05 / 물건 0.2 이상 (직접 찍은 442장 기준) -> THRESH 0.15
import argparse, time
from pathlib import Path
import numpy as np
import cv2

REF_DIR = Path(__file__).resolve().parents[1] / "SmartSort_Can" / "empty_ref"
THRESH = 0.15      # 이 아래면 확실히 빔
ITEM_THRESH = 1.5  # 이 위면 확실히 물건. 그 사이(0.15~1.5)는 조명·게이트 흔들림일 수 있어 '모름'
_refs = None

def _feat(bgr):
    g = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY) if bgr.ndim == 3 else bgr
    g = cv2.GaussianBlur(cv2.resize(g, (160, 120)), (3, 3), 0)
    gx = cv2.Sobel(g, cv2.CV_32F, 1, 0); gy = cv2.Sobel(g, cv2.CV_32F, 0, 1)
    return np.hypot(gx, gy)

def load_refs():
    global _refs
    if _refs is None:
        fs = sorted(REF_DIR.glob("*.jpg"))
        _refs = [cv2.dilate(_feat(cv2.imread(str(f))), np.ones((5, 5), np.uint8)) for f in fs]
    return _refs

def score(bgr):
    refs = load_refs()
    if not refs:
        return None
    f = _feat(bgr)
    return min(float(((f > 60) & (f > r * 1.5 + 20)).mean() * 100) for r in refs)

def is_empty(bgr):
    s = score(bgr)
    return (None if s is None else s < THRESH), s

def judge(bgr):
    """True 물건 확실 / False 빔 확실 / None 애매(적외선에 맡김)"""
    s = score(bgr)
    if s is None: return None, None
    if s >= ITEM_THRESH: return True, s
    if s < THRESH: return False, s
    return None, s

def grab(camera=0, warm=10):
    cap = cv2.VideoCapture(camera)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640); cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    try:
        frame = None
        for _ in range(warm):
            ok, frame = cap.read()
            if not ok: raise RuntimeError("C270 frame read failed")
        return frame
    finally:
        cap.release()

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--capture", type=int, default=0, help="빈 깔때기 기준 사진 장수")
    ap.add_argument("--cam", type=int, default=0)
    a = ap.parse_args()
    if a.capture:
        REF_DIR.mkdir(parents=True, exist_ok=True)
        for old in REF_DIR.glob("*.jpg"): old.unlink()
        cap = cv2.VideoCapture(a.cam)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640); cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        for _ in range(15): cap.read()
        for i in range(a.capture):
            ok, f = cap.read()
            if ok: cv2.imwrite(str(REF_DIR / f"empty_{i:02d}.jpg"), f)
            time.sleep(0.4)
        cap.release()
        print(f"기준 사진 {len(list(REF_DIR.glob('*.jpg')))}장 저장 -> {REF_DIR}")
    else:
        if not load_refs():
            raise SystemExit("기준 사진이 없어요 -> 깔때기를 비우고 python3 empty_check.py --capture 10")
        cap = cv2.VideoCapture(a.cam)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640); cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        print(f"기준 {len(load_refs())}장, 기준값 {THRESH}  (Ctrl+C 종료)")
        try:
            while True:
                for _ in range(3): cap.read()
                ok, f = cap.read()
                if not ok: continue
                j, s = judge(f)
                print(f"score {s:6.2f}  ->  " + ("ITEM (물건 있음)" if j else ("EMPTY (비었음)" if j is False else "애매 (적외선 판단에 맡김)")))
                time.sleep(0.8)
        except KeyboardInterrupt:
            cap.release()
