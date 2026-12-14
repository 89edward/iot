# SmartSort 실시간 대시보드 (오프라인, 인터넷 없이 동작)
#   python3 dashboard.py            -> 노트북/젯슨 브라우저에서 http://젯슨IP:8002 (젯슨 화면이면 http://localhost:8002)
#   python3 dashboard.py --log demo_record/demo.jsonl   -> 로그 위치를 직접 지정
# agent.py / kiosk_v3.py 를 따로 실행하면, 그 프로그램이 남기는 기록(/tmp/smartsort, demo.jsonl)을 읽어서 보여줌.
# 시리얼 포트와 카메라는 직접 열지 않으므로 함께 실행해도 충돌하지 않음.  Ctrl+C = 종료
import argparse, json, time, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("--port", type=int, default=8002)
ap.add_argument("--log", default=None, help="demo.jsonl 경로 (기본: agent가 알려준 위치 또는 이 폴더)")
a = ap.parse_args()

DIR = Path("/tmp/smartsort")
HERE = Path(__file__).resolve().parent
_llm = {"ok": None, "at": 0}

def llm_ok():
    if time.time() - _llm["at"] > 5:
        try:
            urllib.request.urlopen("http://127.0.0.1:8080/health", timeout=0.4); _llm["ok"] = True
        except Exception:
            _llm["ok"] = False
        _llm["at"] = time.time()
    return _llm["ok"]

def read_state():
    try: return json.loads((DIR / "state.json").read_text())
    except Exception: return {}

def tail(path, n=400):
    try:
        with open(path, "rb") as f:
            f.seek(0, 2); size = f.tell(); f.seek(max(0, size - 200_000))
            lines = f.read().decode("utf-8", "replace").splitlines()[-n:]
        out = []
        for ln in lines:
            try: out.append(json.loads(ln))
            except Exception: pass
        return out
    except Exception:
        return []

def summarize(ev):
    """로그에서 마지막 세션 요약 + 최근 결과 목록"""
    sessions = []
    for e in ev:
        if e.get("event") == "request" or not sessions or sessions[-1]["id"] != e.get("session"):
            if not sessions or sessions[-1]["id"] != e.get("session"):
                sessions.append({"id": e.get("session"), "events": []})
        sessions[-1]["events"].append(e)
    recent = []
    for s in sessions[-12:]:
        o = next((x["data"] for x in reversed(s["events"]) if x.get("event") == "outcome"), None)
        t = s["events"][0].get("time", "")[11:19]
        if o: recent.append({"time": t, "outcome": o})
    last = sessions[-1] if sessions else None
    cur = {}
    if last:
        E = last["events"]; cur["id"] = last["id"]; cur["request"] = next((x["data"] for x in E if x.get("event") == "request"), "")
        cur["time"] = E[0].get("time", "")[11:19]
        cur["elapsed"] = E[-1].get("elapsed_s", 0)
        steps = []
        for x in E:
            k, d = x.get("event"), x.get("data")
            if k == "assistant" and isinstance(d, dict):
                for c in d.get("tool_calls") or []:
                    steps.append({"t": x.get("elapsed_s"), "kind": "call", "text": c["function"]["name"] + " " + (c["function"].get("arguments") or "")})
                if not d.get("tool_calls") and d.get("content"): cur["qwen"] = d["content"]
            elif k == "tool_result": steps.append({"t": x.get("elapsed_s"), "kind": "result", "text": d.get("name", "") + " → " + json.dumps(d.get("result"), ensure_ascii=False)[:140]})
            elif k == "presence": cur["presence"] = d
            elif k == "empty_check": cur["empty_check"] = d
            elif k == "drop_ack": cur["drop_ack"] = d
            elif k == "manual_bin": cur["manual_bin"] = d
            elif k == "reply_fixed": cur["fixed"] = d.get("shown")
            elif k == "guide": cur["guide"] = d.get("text")
            elif k == "bin_full": cur["bin_full"] = d.get("bin")
            elif k == "outcome": cur["outcome"] = d
            if k == "tool_result" and isinstance(d, dict) and d.get("name") == "classify_item":
                r = d.get("result") or {}
                if "scores" in r: cur["scores"] = r["scores"]; cur["label"] = r.get("label"); cur.setdefault("scans", 0); cur["scans"] += 1
        cur["steps"] = steps[-14:]
    return cur, recent[::-1]

def api():
    st = read_state()
    log = a.log or st.get("log") or str(HERE / "demo.jsonl")
    cur, recent = summarize(tail(log))
    return {"state": st, "now": time.time(), "llm": llm_ok(), "cur": cur, "recent": recent, "log": log}

PAGE = r"""<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>SmartSort 실시간 화면</title>
<style>
:root{--bg:#0b1726;--panel:#112237;--line:#22344d;--ink:#e8eef6;--sub:#93a3b8;--sky:#4fb3e8;--or:#ff7a1a;--ok:#3ecf6e;--bad:#ff4d5e;--can:#e8454f;--paper:#4fb3e8;--pet:#3ecf6e;--man:#b38cff}
*{box-sizing:border-box;min-width:0}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 "Noto Sans CJK KR","Noto Sans KR","Apple SD Gothic Neo","Malgun Gothic",sans-serif}
header{display:flex;align-items:center;gap:14px;flex-wrap:wrap;padding:14px 20px;background:var(--sky);color:#0b1726}
header h1{margin:0;font-size:26px;letter-spacing:-.5px}.pill{border-radius:20px;padding:4px 12px;font-weight:700;font-size:14px;background:#0b1726;color:#fff}
.pill.off{background:var(--bad)}.pill.on{background:#0b1726}.sp{flex:1}
main{display:grid;grid-template-columns:minmax(0,1.35fr) minmax(0,1fr);gap:16px;padding:16px 20px;max-width:1500px;margin:0 auto}
@media(max-width:900px){main{grid-template-columns:1fr}}
.card{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:16px}
.card h2{margin:0 0 10px;font-size:15px;color:var(--sub);font-weight:700}
.cam{position:relative;border-radius:10px;overflow:hidden;background:#000;aspect-ratio:4/3}
.cam img{width:100%;height:100%;object-fit:cover;display:block}
.cam .tag{position:absolute;left:12px;top:12px;background:rgba(11,23,38,.85);border-radius:10px;padding:8px 14px;font-size:24px;font-weight:800}
.cam .age{position:absolute;right:10px;bottom:10px;background:rgba(11,23,38,.8);border-radius:8px;padding:3px 9px;font-size:13px;color:var(--sub)}
.flow{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:6px;margin-top:14px}
.flow div{background:#0b1726;border:1px solid var(--line);border-radius:10px;padding:8px 4px;text-align:center;font-size:14px;color:var(--sub)}
.flow div.done{border-color:var(--ok);color:var(--ink)}.flow div.now{border-color:var(--or);color:#fff;background:#2a1a0b}
.flow b{display:block;font-size:18px}
.score{display:grid;grid-template-columns:52px minmax(0,1fr) 54px;gap:8px;align-items:center;margin:7px 0}
.score .bar{height:18px;background:#0b1726;border-radius:9px;overflow:hidden}.score .bar i{display:block;height:100%;transition:width .3s}
.score span:last-child{text-align:right;font-variant-numeric:tabular-nums}
.thr{font-size:13px;color:var(--sub)}
.grid2{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}
.tile{background:#0b1726;border:1px solid var(--line);border-radius:10px;padding:10px 12px}
.tile small{display:block;color:var(--sub);font-size:13px}.tile b{font-size:20px}
.y{color:var(--ok)}.n{color:var(--sub)}.w{color:var(--or)}
.lcd{background:#1d5c22;border:6px solid #0d2a10;border-radius:8px;padding:10px 12px;font:700 22px/1.25 ui-monospace,Consolas,monospace;color:#c8ff9a;letter-spacing:1px;white-space:pre;overflow:hidden}
.lcd.dark{background:#0d1a0e;color:#0d1a0e}
.bins{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;align-items:end}
.bin{text-align:center}.bin .tube{height:110px;background:#0b1726;border:1px solid var(--line);border-radius:8px;position:relative;overflow:hidden}
.bin .tube i{position:absolute;left:0;right:0;bottom:0;transition:height .4s}.bin b{display:block;margin-top:6px}
.bin small{color:var(--sub)}
.msg{font-size:18px;margin:4px 0}.msg.q{color:var(--sub);font-size:15px}
.out{font-size:22px;font-weight:800;color:var(--ok)}
.steps{font:13px/1.5 ui-monospace,Consolas,monospace;max-height:230px;overflow:auto}
.steps div{padding:3px 0;border-bottom:1px solid var(--line);overflow-wrap:anywhere}.steps .call{color:var(--sky)}.steps .result{color:var(--sub)}
.recent div{display:flex;gap:10px;padding:5px 0;border-bottom:1px solid var(--line);font-size:15px}.recent span{color:var(--sub);font-variant-numeric:tabular-nums}
.col{display:grid;gap:16px;align-content:start}
</style></head><body>
<header><h1>SmartSort 실시간 화면</h1><span class="pill" id="llm">LLM 서버 …</span><span class="pill" id="mode">상태 …</span><span class="sp"></span><span id="clock" style="font-weight:700"></span></header>
<main>
 <div class="col">
  <div class="card"><h2>카메라 (마지막으로 찍은 장면)</h2>
   <div class="cam"><img id="frame" alt="카메라 화면"><div class="tag" id="ctag">대기 중</div><div class="age" id="fage"></div></div>
   <div class="flow" id="flow"></div>
  </div>
  <div class="card"><h2>분류 점수 (MobileNetV3) <span class="thr">· 배출 기준: 0.80 이상 · 1·2위 차이 0.20 이상</span></h2><div id="scores"></div><div class="thr" id="scans"></div></div>
  <div class="card"><h2>Qwen 판단 과정 (함수 호출)</h2><div class="steps" id="steps"></div></div>
 </div>
 <div class="col">
  <div class="card"><h2>결과</h2><div class="out" id="outcome">—</div><div class="msg" id="shown"></div><div class="msg q" id="qwen"></div></div>
  <div class="card"><h2>LCD</h2><div class="lcd" id="lcd">
                </div></div>
  <div class="card"><h2>센서</h2><div class="grid2">
   <div class="tile"><small>사람 (PIR)</small><b id="pir">—</b></div>
   <div class="tile"><small>투입구 적외선</small><b id="ir">—</b></div>
   <div class="tile"><small>카메라 빈 깔때기 판정</small><b id="camp">—</b></div>
   <div class="tile"><small>서보 (마지막 배출)</small><b id="drop">—</b></div>
  </div></div>
  <div class="card"><h2>수거함 채움량 (초음파 · 90% 이상이면 배출 막음)</h2><div class="bins" id="bins"></div></div>
  <div class="card"><h2>최근 결과</h2><div class="recent" id="recent"></div></div>
 </div>
</main>
<script>
{
const $=id=>document.getElementById(id);
const KO={can:'캔',paper:'종이',pet:'페트',manual:'보류함'};
const COL={can:'var(--can)',paper:'var(--paper)',pet:'var(--pet)',manual:'var(--man)'};
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let lastFrame=0;
function ago(t,now){if(!t)return '';const s=Math.max(0,Math.round(now-t));return s<60?s+'초 전':Math.round(s/60)+'분 전'}
function render(d){
 const st=d.state||{},c=d.cur||{},now=d.now;
 $('clock').textContent=new Date().toLocaleTimeString('ko-KR');
 $('llm').textContent='LLM 서버 '+(d.llm?'켜짐':'꺼짐');$('llm').className='pill '+(d.llm?'on':'off');
 $('mode').textContent=st.awake===false?'대기 (사람 없음)':'동작 중';
 if(st.frame_at&&st.frame_at!==lastFrame){lastFrame=st.frame_at;$('frame').src='frame.jpg?'+st.frame_at}
 $('fage').textContent=st.frame_at?'찍은 지 '+ago(st.frame_at,now):'아직 사진 없음';
 const fresh=c.time&&now-(st.updated||0)<60;
 $('ctag').textContent=c.label?(KO[c.label]+' '+(c.scores[c.label]).toFixed(2)):(c.presence&&c.presence.present===false?'비어 있음':'대기 중');
 // 단계
 const has=k=>(c.steps||[]).some(s=>s.text.startsWith(k));
 const fl=[['감지',has('read_intake')],['분류',has('classify_item')],['LLM 판단',has('dispense_item')||has('notify_user')],['배출',!!(c.drop_ack||c.manual_bin)],['결과',!!c.outcome]];
 let nowIdx=fl.findIndex(f=>!f[1]);if(c.outcome)nowIdx=-1;
 $('flow').innerHTML=fl.map((f,i)=>`<div class="${f[1]?'done':(i===nowIdx?'now':'')}"><b>${i+1}</b>${f[0]}</div>`).join('');
 // 점수
 const sc=c.scores||{};
 $('scores').innerHTML=['can','paper','pet'].map(k=>{const v=sc[k]||0;return `<div class="score"><span>${KO[k]}</span><span class="bar"><i style="width:${v*100}%;background:${COL[k]}"></i></span><span>${v?v.toFixed(2):'—'}</span></div>`}).join('');
 $('scans').textContent=c.scans?('촬영 '+c.scans+'회'+(c.scans>1?' (애매해서 다시 찍음)':'')):'';
 $('steps').innerHTML=(c.steps||[]).map(s=>`<div class="${s.kind}">${esc((s.t??'').toString().padStart(5))}s  ${s.kind==='call'?'▶ ':'  '}${esc(s.text)}</div>`).join('')||'<div class="result">아직 요청 없음</div>';
 // 결과
 $('outcome').textContent=c.outcome||'—';
 $('shown').textContent=c.fixed?('안내: '+c.fixed):(c.guide?'※ 페트병은 라벨과 뚜껑을 떼 주세요':'');
 $('qwen').textContent=c.qwen?((c.fixed?'Qwen 원문: ':'Qwen: ')+c.qwen):'';
 // LCD
 const l=st.lcd||['',''];const pad=s=>(String(s)+' '.repeat(16)).slice(0,16);
 $('lcd').textContent=pad(l[0])+'\n'+pad(l[1]);$('lcd').className='lcd'+(st.awake===false?' dark':'');
 // 센서
 const yn=(v,a,b)=>v===undefined?'<span class="n">—</span>':(v?`<span class="y">${a}</span>`:`<span class="n">${b}</span>`);
 $('pir').innerHTML=yn(st.pir,'감지','없음');$('ir').innerHTML=yn(st.ir,'물건 있음','비어 있음');
 const p=c.presence||{};$('camp').innerHTML=p.camera===undefined?'<span class="n">—</span>':(p.camera===true?'<span class="y">물건</span>':p.camera===false?'<span class="n">비어 있음</span>':'<span class="w">애매</span>')+(c.empty_check?` <small style="display:inline">(${c.empty_check.score})</small>`:'');
 const dr=st.drop;$('drop').innerHTML=dr?`${esc(KO[dr.cmd.split(' ')[0]]||dr.cmd)} · <span class="${dr.ack==='DONE'?'y':'w'}">${esc(dr.ack)}</span>`:'<span class="n">—</span>';
 // 통
 const b=st.bins||[],vals={can:b[0],paper:b[1],pet:b[2],manual:st.bin_manual};
 $('bins').innerHTML=['can','paper','pet','manual'].map(k=>{const v=vals[k];const ok=typeof v==='number'&&v>=0;const h=ok?Math.min(100,v):0;const col=!ok?'var(--line)':v>=90?'var(--bad)':v>=70?'var(--or)':COL[k];
  return `<div class="bin"><div class="tube"><i style="height:${h}%;background:${col}"></i></div><b>${KO[k]}</b><small>${ok?v+'%':(v===-1?'측정 실패':'—')}</small></div>`}).join('');
 $('recent').innerHTML=(d.recent||[]).map(r=>`<div><span>${esc(r.time)}</span>${esc(r.outcome)}</div>`).join('')||'<div><span>—</span>아직 없음</div>';
}
async function tick(){try{const r=await fetch('api',{cache:'no-store'});render(await r.json())}catch(e){$('mode').textContent='대시보드 연결 끊김'}setTimeout(tick,700)}
tick();
}
</script></body></html>"""

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def send(self, code, body, ctype):
        self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        p = self.path.split("?")[0]
        if p == "/": self.send(200, PAGE.encode(), "text/html; charset=utf-8")
        elif p == "/api": self.send(200, json.dumps(api(), ensure_ascii=False).encode(), "application/json; charset=utf-8")
        elif p == "/frame.jpg":
            try: self.send(200, (DIR / "frame.jpg").read_bytes(), "image/jpeg")
            except Exception: self.send(404, b"", "text/plain")
        else: self.send(404, b"", "text/plain")

print(f"대시보드: http://localhost:{a.port}  (노트북에서는 http://젯슨IP:{a.port})  Ctrl+C 종료")
ThreadingHTTPServer(("0.0.0.0", a.port), H).serve_forever()
