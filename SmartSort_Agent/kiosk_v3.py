# SmartSort 무인 모드 — PIR(사람 접근) · 적외선(투입) · 초음파(채움량) · LCD를 모두 사용
#   /usr/bin/python3 kiosk_v3.py --port /dev/ttyACM0
# 흐름: 사람이 다가오면(PIR) LCD 켜고 안내 -> 깔때기에 물건이 들어오면(적외선) Qwen 에이전트 실행
#       -> 배출 후 수거함 채움량(BINS)을 LCD에 표시 -> 아무도 없으면 잠시 뒤 LCD 끔
# 서버(./start_llm.sh)가 켜져 있어야 합니다.  Ctrl+C = 종료
import argparse, time
from types import SimpleNamespace
from agent import Board, Turn, interact, lcd
import empty_check

REQUEST = "앞에 보이는 물건을 분류해서 해당 수거함으로 보내 주세요."   # 학습 데이터와 같은 말투

ap = argparse.ArgumentParser()
ap.add_argument("--port", default="/dev/ttyACM0")
ap.add_argument("--camera", type=int, default=0)
ap.add_argument("--idle", type=int, default=30, help="사람이 없으면 몇 초 뒤 LCD 끄기")
ap.add_argument("--no-dispense", action="store_true", help="분류만 하고 배출은 안 함 (시험용)")
ap.add_argument("--pir-hits", type=int, default=3, help="PIR이 연속 몇 번 감지돼야 사람으로 볼지 (오감지 방지)")
a = ap.parse_args()

opts = SimpleNamespace(camera=a.camera, allow_dispense=not a.no_dispense, mock_present=False,
                       no_empty_check=False, no_manual_bin=False)
board = Board(a.port)

def cmd(c):
    try:
        return board.command(c)[1]
    except Exception as e:
        print("serial:", e); return ["ERR"]

def show_bins():
    r = cmd("BINS")
    if r[0] == "BINS" and len(r) == 4:
        m = cmd("BINM")
        mp = m[1] if m[0] == "BINM" and len(m) >= 2 else "?"
        lcd(board, f"C{r[1]} P{r[2]} T{r[3]} M{mp}", "Next item please")
        print("채움량 can/paper/pet/보류함:", r[1:], mp)

def camera_item():
    """적외선이 놓쳐도 카메라로 물건 확인 (빈 깔때기 기준 사진과 비교)"""
    try:
        item, sc = empty_check.judge(empty_check.grab(a.camera, warm=6))
        return item is True             # 확실히 물건일 때만 (애매하면 적외선에 맡김)
    except Exception:
        return False

awake, last_seen, last_cam = True, time.time(), 0
pir_hits = 0
slept_at = 0
BLANK_S = 6        # LCD를 끈 직후 PIR 무시 (백라이트 전류 변화로 PIR이 잘못 켜지는 것 방지)
lcd(board, "SMARTSORT READY", "Come closer")
print("무인 모드 시작 (Ctrl+C 종료)")
try:
    while True:
        st = cmd("STATUS")                         # STATUS <pir> <gas>
        raw = len(st) >= 2 and st[1] == "1"
        pir_hits = pir_hits + 1 if raw else 0      # 한 번 튄 신호는 무시, 연속으로 감지될 때만 사람
        if not awake and time.time() - slept_at < BLANK_S:
            raw = False; pir_hits = 0               # 끈 직후 몇 초는 PIR 신호 무시
        if not awake and raw:                       # 대기 중에는 빠르게 다시 확인
            for _ in range(a.pir_hits - 1):
                time.sleep(0.4)
                s2 = cmd("STATUS")
                if len(s2) >= 2 and s2[1] == "1": pir_hits += 1
                else: pir_hits = 0; break
        pir = pir_hits >= a.pir_hits or (awake and raw)
        if pir:
            last_seen = time.time()
            if not awake:
                cmd("WAKE 1"); awake = True
                lcd(board, "HELLO!", "Put trash in")
                print("사람 감지 -> 깨어남")
        elif awake and time.time() - last_seen > a.idle:
            cmd("WAKE 0"); awake = False; slept_at = time.time(); pir_hits = 0
            print("사람 없음 -> 대기")

        ir = awake and cmd("READ")[0] == "PRESENT"
        cam = False
        if awake and not ir and time.time() - last_cam > 3:      # 3초마다 카메라로도 확인
            last_cam = time.time(); cam = camera_item()
        if ir or cam:
            print("투입 감지:", "적외선" if ir else "카메라")
            last_seen = time.time()
            lcd(board, "ITEM DETECTED", "Please wait")
            time.sleep(1.0)                        # 물건이 자리 잡을 때까지
            try:
                interact(Turn(opts, board), REQUEST)
            except Exception as e:
                print("에이전트 오류:", e)
                lcd(board, "ERROR", "Try again")
            time.sleep(4)                          # 결과 안내(페트 라벨 등)를 읽을 시간
            show_bins()
            if a.no_dispense: lcd(board, "TAKE ITEM OUT", "Then next one")
            last_seen = time.time()
            while True:  # 물체가 남아 있을 때 같은 요청을 반복하지 않음 (기다리는 동안에도 PIR로 LCD 켜고 끄기)
                st = cmd("STATUS")
                if len(st) >= 2 and st[1] == "1" and (awake or time.time() - slept_at > BLANK_S):
                    last_seen = time.time()
                    if not awake:
                        cmd("WAKE 1"); awake = True
                        lcd(board, "TAKE ITEM OUT", "Then next one")
                        print("사람 감지 -> 깨어남 (물건이 아직 깔때기에 있음)")
                elif awake and time.time() - last_seen > a.idle:
                    cmd("WAKE 0"); awake = False; slept_at = time.time()
                    print("사람 없음 -> 대기 (물건이 아직 깔때기에 있음)")
                if cmd("READ")[0] == "EMPTY":
                    try:
                        if empty_check.judge(empty_check.grab(a.camera,warm=6))[0] is not True: break   # 비었거나 애매하면 적외선(EMPTY)을 따름
                    except Exception as exc:
                        print("camera:",exc); break
                time.sleep(0.5)
            print("깔때기 비었음 -> 다음 물건 기다림")
            if awake: lcd(board, "SMARTSORT READY", "Put trash in")
            last_cam = time.time()
        time.sleep(0.3)
except KeyboardInterrupt:
    lcd(board, "SMARTSORT", "Stopped")
finally:
    board.dev.close()
