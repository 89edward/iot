# 실시간 분류 확인 (젯슨 + C270 + ~/SmartSort_Can/sort.onnx)
#   python3 predict_live.py              -> 노트북 브라우저에서 http://젯슨IP:8001
#   python3 predict_live.py --cam 1      -> 카메라 번호 바꾸기
# 화면에 1등 클래스·점수와 '배출 가능/애매'가 계속 표시됩니다.  Ctrl+C = 종료
import argparse, sys, threading, time, json
from pathlib import Path
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "SmartSort_Can"))
from predict import classify, MODEL, LABELS, cv2   # 젯슨에 있는 것과 같은 전처리·모델

ap = argparse.ArgumentParser()
ap.add_argument("--cam", type=int, default=0)
ap.add_argument("--port", type=int, default=8001)
a = ap.parse_args()

net = cv2.dnn.readNetFromONNX(str(MODEL))
cap = cv2.VideoCapture(a.cam)
cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
if not cap.isOpened():
    raise SystemExit(f"카메라 {a.cam}번이 안 열려요 -> ls /dev/video* 확인 후 --cam 바꾸기")

lock = threading.Lock()
shown = None
state = {"label": "-", "scores": {}, "ok": False}

def decide(scores):
    s = sorted(scores.values(), reverse=True)
    return s[0] >= 0.80 and s[0] - s[1] >= 0.20      # 에이전트 배출 기준

def loop():
    global shown
    last_print = 0
    while True:
        ok, f = cap.read()
        if not ok:
            time.sleep(0.05); continue
        label, prob = classify(net, f)
        scores = {k: float(v) for k, v in zip(LABELS, prob)}
        good = decide(scores)
        view = f.copy()
        col = (60, 200, 60) if good else (0, 170, 255)
        cv2.rectangle(view, (0, 0), (640, 88), (25, 25, 25), -1)
        cv2.putText(view, f"{label.upper()}  {scores[label]:.2f}  {'DISPENSE OK' if good else 'UNSURE'}",
                    (12, 36), cv2.FONT_HERSHEY_SIMPLEX, 1.0, col, 2)
        for i, k in enumerate(LABELS):
            w = int(scores[k] * 180)
            x = 12 + i * 210
            cv2.rectangle(view, (x, 52), (x + 180, 76), (70, 70, 70), -1)
            cv2.rectangle(view, (x, 52), (x + w, 76), col if k == label else (150, 150, 150), -1)
            cv2.putText(view, f"{k} {scores[k]:.2f}", (x + 4, 71), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1)
        with lock:
            shown = view
            state.update(label=label, scores=scores, ok=good)
        if time.time() - last_print > 1.0:
            last_print = time.time()
            print(f"{label:6s} " + "  ".join(f"{k} {scores[k]:.2f}" for k in LABELS) + ("   배출 가능" if good else "   애매(재촬영)"))
threading.Thread(target=loop, daemon=True).start()

PAGE = """<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>SmartSort 실시간 분류</title><style>body{font-family:sans-serif;background:#f4f2ea;margin:0;padding:16px;color:#182f32}
img{width:100%;max-width:640px;border-radius:10px;border:3px solid #476359;display:block}p{max-width:640px}</style>
<h2>SmartSort 실시간 분류</h2><img src="/stream">
<p>초록 DISPENSE OK = 최고점 0.80 이상, 1·2위 차이 0.20 이상(에이전트가 배출하는 기준). 주황 UNSURE = 다시 촬영.
빈 깔때기는 empty 클래스가 없어서 흰 바탕과 닮은 paper로, 높은 점수로도 나올 수 있어요. 실제 동작에서는 적외선 센서가 '비었음'을 먼저 알려 카메라 판정 자체를 막아요.</p></html>"""

class H(BaseHTTPRequestHandler):
    def log_message(self, *x): pass
    def do_GET(self):
        if self.path == "/":
            b = PAGE.encode()
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
        elif self.path == "/stream":
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame"); self.end_headers()
            try:
                while True:
                    with lock:
                        f = None if shown is None else shown.copy()
                    if f is not None:
                        ok, jpg = cv2.imencode(".jpg", f, [cv2.IMWRITE_JPEG_QUALITY, 70])
                        self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpg.tobytes() + b"\r\n")
                    time.sleep(0.1)
            except (BrokenPipeError, ConnectionResetError):
                pass
        elif self.path == "/state":
            b = json.dumps(state).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
        else:
            self.send_error(404)

print(f"브라우저에서 접속: http://<젯슨IP>:{a.port}   (Ctrl+C = 종료)")
try:
    ThreadingHTTPServer(("0.0.0.0", a.port), H).serve_forever()
except KeyboardInterrupt:
    cap.release()
