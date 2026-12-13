# 실시간 화면 보면서 쓰레기 사진 찍기 (젯슨 + C270)
#   python3 capture_live.py                 -> 노트북 브라우저에서 http://젯슨IP:8000 접속
#   python3 capture_live.py --cam 1         -> 카메라 번호 바꾸기
#   python3 capture_live.py --burst 3       -> 버튼 한 번에 찍는 장수
# 브라우저 화면의 버튼(또는 키보드 1~5)을 누르면 dataset/<클래스>/ 에 저장됩니다.  Ctrl+C = 종료
import argparse, os, threading, time, json
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
import cv2

ap = argparse.ArgumentParser()
ap.add_argument("--cam", type=int, default=0)
ap.add_argument("--classes", default="can,pet,paper,other,empty")
ap.add_argument("--burst", type=int, default=5)
ap.add_argument("--port", type=int, default=8000)
a = ap.parse_args()
CLS = a.classes.split(",")
for c in CLS:
    os.makedirs(f"dataset/{c}", exist_ok=True)

cap = cv2.VideoCapture(a.cam)
cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
if not cap.isOpened():
    raise SystemExit(f"카메라 {a.cam}번이 안 열려요 -> ls /dev/video* 확인 후 --cam 바꾸기")

latest = None
lock = threading.Lock()
busy = False

def grab():
    global latest
    while True:
        ok, f = cap.read()
        if ok:
            with lock:
                latest = f
        else:
            time.sleep(0.05)
threading.Thread(target=grab, daemon=True).start()

def count():
    return {c: len(os.listdir(f"dataset/{c}")) for c in CLS}

def shoot(c):
    global busy
    busy = True
    saved = 0
    for _ in range(a.burst):
        time.sleep(0.35)                       # 그 사이 물건을 조금씩 돌리기
        with lock:
            f = None if latest is None else latest.copy()
        if f is None:
            continue
        cv2.imwrite(f"dataset/{c}/{c}_{int(time.time()*1000)}.jpg", f)
        saved += 1
    busy = False
    print(f"{c} +{saved}  {count()}")
    return saved

PAGE = """<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>SmartSort 촬영</title>
<style>body{font-family:sans-serif;background:#f4f2ea;margin:0;padding:16px;color:#182f32}
img{width:100%;max-width:640px;border-radius:10px;border:3px solid #476359;display:block}
.row{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0}button{font-size:18px;padding:12px 16px;border-radius:10px;border:0;background:#154e49;color:#fff;cursor:pointer}
button.e{background:#888}#msg{font-size:16px;min-height:22px}#cnt{font-family:monospace;font-size:15px}
.guide{position:relative;max-width:640px}.guide:after{content:"";position:absolute;left:50%;top:50%;width:46%;height:61%;transform:translate(-50%,-50%);border:2px dashed #edab41;border-radius:50%;pointer-events:none}</style>
<h2>SmartSort 쓰레기 촬영</h2>
<div class="guide"><img src="/stream"></div>
<div class="row" id="btns"></div>
<div id="msg">버튼 또는 키보드 숫자를 누르면 BURST장씩 저장돼요. 찍히는 동안 물건을 조금씩 돌려 주세요.</div>
<div id="cnt"></div>
<script>
const CLS=CLASSES;
const b=document.getElementById('btns');
CLS.forEach((c,i)=>{const x=document.createElement('button');x.textContent=(i+1)+'. '+c;if(c=='empty')x.className='e';x.onclick=()=>snap(c);b.appendChild(x)});
async function snap(c){document.getElementById('msg').textContent=c+' 찍는 중...';
 const r=await fetch('/snap?c='+c);const j=await r.json();
 document.getElementById('msg').textContent=j.ok?(c+' +'+j.saved+'장 저장'):'잠깐만요, 이전 촬영 중';show(j.count)}
function show(o){document.getElementById('cnt').textContent=Object.entries(o).map(([k,v])=>k+': '+v).join('   ')}
document.addEventListener('keydown',e=>{const n=parseInt(e.key);if(n>=1&&n<=CLS.length)snap(CLS[n-1])});
fetch('/count').then(r=>r.json()).then(show);
</script></html>"""

class H(BaseHTTPRequestHandler):
    def log_message(self, *x):
        pass
    def send_json(self, o):
        b = json.dumps(o).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/":
            b = PAGE.replace("CLASSES", json.dumps(CLS)).replace("BURST", str(a.burst)).encode()
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
        elif u.path == "/stream":
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame"); self.end_headers()
            try:
                while True:
                    with lock:
                        f = None if latest is None else latest.copy()
                    if f is not None:
                        ok, jpg = cv2.imencode(".jpg", f, [cv2.IMWRITE_JPEG_QUALITY, 70])
                        self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpg.tobytes() + b"\r\n")
                    time.sleep(0.07)
            except (BrokenPipeError, ConnectionResetError):
                pass
        elif u.path == "/snap":
            c = parse_qs(u.query).get("c", [""])[0]
            if c not in CLS or busy:
                return self.send_json({"ok": False, "count": count()})
            n = shoot(c)
            self.send_json({"ok": True, "saved": n, "count": count()})
        elif u.path == "/count":
            self.send_json(count())
        else:
            self.send_error(404)

print(f"브라우저에서 접속:  http://<젯슨IP>:{a.port}   (젯슨 화면이면 http://localhost:{a.port})")
print("클래스:", ", ".join(f"{i+1}={c}" for i, c in enumerate(CLS)), " / Ctrl+C = 종료")
print("현재:", count())
try:
    ThreadingHTTPServer(("0.0.0.0", a.port), H).serve_forever()
except KeyboardInterrupt:
    print("\n최종:", count())
    cap.release()
