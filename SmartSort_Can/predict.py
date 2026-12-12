"""C270 single-frame demo: python3 predict.py [--camera 0 | --image sample.png]."""
import argparse
from pathlib import Path
import cv2
import numpy as np

LABELS = ('can', 'paper', 'pet')
MODEL = Path(__file__).resolve().parent / 'sort.onnx'

def classify(net, frame):
    rgb = cv2.cvtColor(cv2.resize(frame, (224, 224)), cv2.COLOR_BGR2RGB)
    normalized = rgb.astype(np.float32) / 255.0
    normalized -= np.array([.485, .456, .406], np.float32)
    normalized /= np.array([.229, .224, .225], np.float32)
    net.setInput(np.ascontiguousarray(normalized.transpose(2, 0, 1)[None]))
    scores = net.forward().reshape(len(LABELS))
    probabilities = np.exp(scores - scores.max())
    probabilities /= probabilities.sum()
    return LABELS[int(scores.argmax())], probabilities

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    source = parser.add_mutually_exclusive_group()
    source.add_argument('--image')
    source.add_argument('--camera', type=int, default=0)
    args = parser.parse_args()
    if args.image:
        frame = cv2.imread(args.image)
    else:
        camera = cv2.VideoCapture(args.camera)
        try:
            frame = None
            for _ in range(10):
                ok, frame = camera.read()
                if not ok:
                    break
        finally:
            camera.release()
    if frame is None:
        raise SystemExit('이미지 또는 카메라 입력을 확인하세요.')
    label, probabilities = classify(cv2.dnn.readNetFromONNX(str(MODEL)), frame)
    print(label, dict(zip(LABELS, probabilities.round(3).tolist())))
