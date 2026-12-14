"""대시보드용 상태 기록 (dashboard.py가 읽음)
agent.py / kiosk_v3.py가 아두이노에 보내는 명령과 응답, 카메라가 찍은 마지막 사진을
/tmp/smartsort/ 에 남긴다. 시리얼·카메라를 직접 열지 않으므로 다른 프로그램과 충돌하지 않음.
"""
import json, os, time
from pathlib import Path

DIR = Path("/tmp/smartsort")
STATE = DIR / "state.json"
FRAME = DIR / "frame.jpg"
_state = {}

def _save():
    try:
        DIR.mkdir(parents=True, exist_ok=True)
        tmp = STATE.with_suffix(".tmp")
        tmp.write_text(json.dumps(_state, ensure_ascii=False))
        os.replace(tmp, STATE)
    except Exception:
        pass

def put(**kv):
    _state.update(kv); _state["updated"] = time.time(); _save()

def record(cmd, reply):
    """아두이노 명령/응답을 상태로 바꿔 저장"""
    r = list(reply or [])
    now = time.time()
    if cmd == "STATUS" and len(r) >= 2: put(pir=r[1] == "1", pir_at=now)
    elif cmd == "READ" and r: put(ir=r[0] == "PRESENT", ir_at=now)
    elif cmd == "BINS" and len(r) >= 4: put(bins=[int(x) for x in r[1:4]], bins_at=now)
    elif cmd == "BINM" and len(r) >= 2: put(bin_manual=int(r[1]), bins_at=now)
    elif cmd.startswith("LCD "):
        t = cmd[4:]; top, _, bottom = t.partition("|")
        put(lcd=[top, bottom], lcd_at=now)
    elif cmd.startswith("WAKE "): put(awake=cmd.endswith("1"), wake_at=now)
    elif cmd.startswith("DROP "):
        put(drop={"cmd": cmd[5:], "ack": " ".join(r), "at": now})

def save_frame(frame):
    try:
        import cv2
        DIR.mkdir(parents=True, exist_ok=True)
        ok, jpg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
        if ok:
            tmp = DIR / "frame.tmp"
            tmp.write_bytes(jpg.tobytes()); os.replace(tmp, FRAME)
            put(frame_at=time.time())
    except Exception:
        pass

def install(agent_module):
    """agent 모듈의 Board.command와 empty_check.grab을 감싸서 기록"""
    Board = agent_module.Board
    if not getattr(Board.command, "_live", False):
        orig = Board.command
        def command(self, cmd):
            if cmd.startswith("DROP "): put(drop={"cmd": cmd[5:], "ack": "moving...", "at": time.time()})
            token, reply = orig(self, cmd)
            record(cmd, reply)
            return token, reply
        command._live = True
        Board.command = command
    try:
        import empty_check
        if not getattr(empty_check.grab, "_live", False):
            g = empty_check.grab
            def grab(*a, **k):
                f = g(*a, **k)
                if f is not None: save_frame(f)
                return f
            grab._live = True
            empty_check.grab = grab
    except Exception:
        pass
    put(started=time.time())
