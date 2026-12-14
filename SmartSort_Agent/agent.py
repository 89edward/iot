import argparse
import datetime
import json
import sys
import time
import uuid
import urllib.request
from pathlib import Path
from contract import SYSTEM, TOOLS, LABELS

def now():
    return datetime.datetime.now().isoformat(timespec="milliseconds")

def classify(camera,frame=None):
    for d in (Path(__file__).resolve().parents[1]/"SmartSort_Can", Path.home()/"SmartSort_Can"):   # GitHub 구조 / 젯슨 구조 둘 다
        if (d/"predict.py").exists() and (d/"sort.onnx").exists():
            if str(d) not in sys.path: sys.path.insert(0,str(d))
            break
    from predict import classify as predict, MODEL, cv2
    if not hasattr(classify,"net"):
        classify.net=cv2.dnn.readNetFromONNX(str(MODEL))
    if frame is None:
        from empty_check import grab
        frame=grab(camera)
    _,p=predict(classify.net,frame)
    return dict(zip(LABELS,[round(float(v),4) for v in p]))

def camera_presence(turn):
    """카메라로 물건 유무 판단: True 물건 있음 / False 비었음 / None 확인 불가(기준 사진 없음 등)"""
    if turn.opts.no_empty_check and not turn.board: return None
    try:
        from empty_check import grab, judge
        frame=grab(turn.opts.camera)
        item,s=judge(frame)
    except Exception as e:
        turn.log("empty_check",{"skipped":str(e)}); return None
    if s is None:
        turn.log("empty_check",{"skipped":"no reference images (python3 empty_check.py --capture 10)"}); return None
    turn.log("empty_check",{"score":round(s,3),"camera":("item" if item else ("empty" if item is False else "unsure"))})
    turn.fresh=(frame,time.monotonic())
    return item                      # None(애매)이면 적외선 판단을 따름

def camera_says_empty(turn):
    """적외선이 PRESENT라고 해도 카메라로 한 번 더 확인 (빈 깔때기 기준 사진과 비교)"""
    if turn.opts.no_empty_check: return False
    try:
        from empty_check import grab, is_empty
        frame=grab(turn.opts.camera)
        empty,s=is_empty(frame)
    except Exception as e:
        turn.log("empty_check",{"skipped":str(e)}); return False
    if empty is None:
        turn.log("empty_check",{"skipped":"no reference images (python3 empty_check.py --capture 10)"}); return False
    turn.log("empty_check",{"score":round(s,3),"empty":empty})
    turn.fresh=(frame,time.monotonic())      # 바로 이어지는 분류에 같은 사진 재사용
    return empty

class Board:
    def __init__(self,port):
        import serial
        self.dev=serial.Serial(port,115200,timeout=0.2,write_timeout=1,exclusive=True)
        time.sleep(2)
        self.dev.reset_input_buffer()
    def command(self,cmd):
        token=uuid.uuid4().hex[:10]
        self.dev.write((token+" "+cmd+"\n").encode())
        deadline=time.monotonic()+15   # 배출 동작이 길어져서(최대 약 7초) 여유 있게
        while time.monotonic()<deadline:
            parts=self.dev.readline().decode("ascii",errors="replace").strip().split()
            if len(parts)>=2 and parts[0]==token: return token,parts[1:]
        raise TimeoutError("ACK timeout "+token)

def lcd(board,top,bottom=""):
    """LCD 1602에 안내 표시 (영문·숫자만, 실패해도 무시)"""
    if not board: return
    try: board.command("LCD "+top[:32]+"|"+bottom[:32])
    except Exception: pass

class Turn:
    def __init__(self,opts,board):
        self.opts,self.board=opts,board
        self.scans=0
        self.frame=None
        self.finished=False
        self.detected=False
        self.intake_checked=False
        self.fresh=None
        self.cam_ok=False
        self.outcome=None          # 실제 결과 (Qwen 답과 별도로 정확히 출력)
        self.done_bin=None         # 실제로 배출된 통 (can/paper/pet/manual)
        self.query_only=False      # 종류만 확인 요청이라 배출을 막았는지
        self.started=time.monotonic()
        self.session=uuid.uuid4().hex[:12]
    def log(self,event,data):
        row={"session":self.session,"time":now(),"elapsed_s":round(time.monotonic()-self.started,3),"event":event,"data":data}
        print(json.dumps(row,ensure_ascii=False),flush=True)
        with Path("demo.jsonl").open("a",encoding="utf-8") as f:
            f.write(json.dumps(row,ensure_ascii=False)+"\n")
    def run(self,name,args):
        schemas={x['function']['name']:x['function']['parameters']['properties'] for x in TOOLS}
        if name not in schemas or not isinstance(args,dict) or set(args)!=set(schemas[name]):
            return {"status":"rejected","reason":"invalid call"}
        for k,spec in schemas[name].items():
            if not isinstance(args[k],str) or ('enum' in spec and args[k] not in spec['enum']):
                return {"status":"rejected","reason":"invalid argument"}
        if self.finished: return {"status":"rejected","reason":"already finished"}
        if name=="read_intake":
            self.intake_checked=True
            if self.board:
                try:
                    _,ack=self.board.command("READ")
                except (OSError,TimeoutError):
                    self.outcome="투입 센서 통신 오류"
                    self.detected=self.cam_ok=False
                    self.frame=self.fresh=None
                    self.finished=True
                    return {"status":"fault","present":False,"distance_cm":None}
                self.fresh=self.frame=None
                self.detected=self.cam_ok=False
                if not ack or ack[0] not in ("PRESENT","EMPTY"):
                    self.outcome="투입 센서 통신 오류"
                    self.finished=True
                    return {"status":"fault","present":False,"distance_cm":None}
                ir=ack[0]=="PRESENT"
                cam=camera_presence(self)            # True 물건 / False 빔 / None 확인 불가
                if self.fresh is None:
                    self.finished=True
                    self.outcome="카메라 또는 기준 사진 오류로 배출 보류"
                    lcd(self.board,"CAMERA ERROR","Check reference")
                    return {"status":"fault","present":False,"distance_cm":None}
                self.detected = ir if cam is None else cam      # 카메라가 확인되면 카메라 판단 우선
                self.cam_ok = cam is True
                self.log("presence",{"ir":ir,"camera":cam,"present":self.detected})
                if not self.detected: lcd(self.board,"NO ITEM","Put trash in")
                return {"present":self.detected,"status":"ok","distance_cm":None}
            self.detected=self.opts.mock_present
            if self.detected and camera_presence(self) is False:
                self.detected=False
            return {"status":"simulated","present":self.detected,"distance_cm":None}
        if name=="classify_item":
            if not self.detected or self.scans>=2:return {"status":"rejected","reason":"no item or scan limit"}
            self.scans+=1
            frame=None
            if self.fresh and time.monotonic()-self.fresh[1]<3:
                frame=self.fresh[0]
            self.fresh=None
            scores=classify(self.opts.camera,frame)
            label=max(scores,key=scores.get)
            result={"frame_id":"f"+str(self.scans),"label":label,"scores":scores,"captured":now()}
            lcd(self.board,label.upper()+" "+format(scores[label],".2f"),"Checking..." if self.scans==1 else "Rescanned")
            self.frame=(result,time.monotonic())
            return result
        if name=="notify_user":
            self.finished=True
            manual=None
            # 애매한 물건 -> 4번 '확인함' 통으로 (배출 허용 요청 + 물건 있음 + uncertain 일 때만)
            uncertain=False
            if self.frame and self.scans>=2 and time.monotonic()-self.frame[1]<=120:
                top=sorted(self.frame[0]["scores"].values(), reverse=True)
                uncertain=top[0]<0.8 or top[0]-top[1]<0.2
            if uncertain and args['reason']=="uncertain" and self.opts.allow_dispense and self.detected and not self.opts.no_manual_bin:
                if not self.board:
                    manual="simulated"
                else:
                    try:
                        _,mack=self.board.command("DROP manual"+(" cam" if self.cam_ok else ""))
                        manual="done" if mack==["DONE"] else "fault:"+" ".join(mack)
                    except (OSError,TimeoutError) as e:
                        manual="unknown:"+str(e)
                self.log("manual_bin",{"result":manual})
                if manual=="done": self.done_bin="manual"
                if manual=="fault:FULL":
                    lcd(self.board,"CHECK BIN FULL","Please empty it")
                    try: self.board.command("ALERT bin_full manual")
                    except Exception: pass
                    self.log("bin_full",{"bin":"manual"})
                    print("※ 보류함이 90% 이상 차서 배출하지 않았어요. 사람이 분류해서 비운 뒤 다시 시도하세요.")
                elif manual=="fault:SENSOR_FAULT":
                    lcd(self.board,"SENSOR ERROR","Check bin")
                self.outcome="확인함 모의 동작" if manual=="simulated" else "확인함 서보 동작 완료" if manual=="done" else "보류함이 가득 차서 배출 안 함" if manual=="fault:FULL" else "보류함 채움량 측정 실패로 배출 보류" if manual=="fault:SENSOR_FAULT" else "애매함 - 확인함 통 배출 실패("+str(manual)+")"
            if not self.board:return {"status":"simulated"}
            if args['reason']=="sensor_fault": lcd(self.board,"SENSOR ERROR","Call staff")
            elif manual is None: lcd(self.board,"NOT SURE","Please check")
            token,ack=self.board.command("ALERT")
            return {"command_id":token,"status":"done" if ack==["DONE"] else "fault"}
        if not self.opts.allow_dispense or not self.detected or not self.frame:
            if not self.opts.allow_dispense: self.query_only=True
            return {"status":"rejected","reason":"dispensing not enabled or missing observation"}
        frame,at=self.frame
        values=sorted(frame['scores'].values(),reverse=True)
        if (args['frame_id']!=frame['frame_id'] or args['bin']!=frame['label'] or
            values[0]<0.80 or values[0]-values[1]<0.20 or time.monotonic()-at>120):
            return {"status":"rejected","reason":"stale frame, mismatch or uncertain"}
        self.finished=True
        if not self.board:return {"status":"simulated","bin":args['bin']}
        try:
            token,ack=self.board.command("DROP "+args['bin']+(" cam" if self.cam_ok else ""))
        except (OSError,TimeoutError) as e:
            self.outcome="응답 지연으로 배출 결과 미확인. 재투하 금지"
            return {"status":"unknown","detail":str(e)}
        self.log("drop_ack",{"id":token,"bin":args["bin"],"ack":ack})
        if ack==["SENSOR_FAULT"]:
            self.outcome="채움량 측정 실패로 배출 보류"
            lcd(self.board,"SENSOR ERROR","Check bin")
        elif ack==["DONE"]:
            if args['bin']=="pet":         # 라벨 유무는 감지하지 않음: 페트로 배출될 때마다 안내
                lcd(self.board,"-> PET BIN","Remove label/cap")
                print("※ 페트병은 라벨과 뚜껑을 떼서 버려 주세요.")
                self.log("guide",{"bin":"pet","text":"라벨·뚜껑 제거 안내"})
            else:
                lcd(self.board,"-> "+args['bin'].upper()+" BIN","Thank you!")
            self.done_bin=args['bin']
            self.outcome=f"{args['bin']} 통 서보 동작 완료 ({args['bin']} {frame['scores'][args['bin']]:.2f})"
        elif ack==["FULL"]:
            self.outcome=f"{args['bin']} 통이 가득 차서 배출 안 함"
            lcd(self.board,args['bin'].upper()+" BIN FULL","Please empty it")
            try: self.board.command("ALERT bin_full "+args['bin'])
            except Exception: pass
            self.log("bin_full",{"bin":args['bin']})
            print(f"※ {args['bin']} 수거함이 90% 이상 차서 배출하지 않았어요. 비운 뒤 다시 시도하세요.")
            ack=["REJECTED"]      # Qwen은 FULL을 학습하지 않음 -> 학습한 거부 형식으로 전달
        return {"command_id":token,"status":"done" if ack==["DONE"] else "fault","detail":ack}

def local_model(messages,final_only=False):
    body={"model":"smartsort","messages":messages,"temperature":0,"max_tokens":180}
    if not final_only:body["tools"]=TOOLS
    req=urllib.request.Request("http://127.0.0.1:8080/v1/chat/completions",data=json.dumps(body).encode(),headers={"Content-Type":"application/json"})
    with urllib.request.urlopen(req,timeout=240) as response:
        return json.load(response)["choices"][0]["message"]

try:                                   # 대시보드(dashboard.py)용 상태 기록. 실패해도 동작에는 영향 없음
    import live_state; live_state.install(sys.modules[__name__])
    live_state.put(log=str(Path("demo.jsonl").resolve()))
except Exception as e:
    print("대시보드 기록 꺼짐:", e)

KO={"can":"캔","paper":"종이","pet":"페트"}
def check_reply(turn,text):
    """Qwen 마지막 답 검사: 한자 등 이상한 글자, 실제로 넣은 통과 다른 품목을 말하면 실행 결과로 만든 문장을 돌려줌 (정상이면 None)"""
    bad=any('\u4e00'<=ch<='\u9fff' or '\u3040'<=ch<='\u30ff' for ch in text) or not text.strip()
    b=turn.done_bin
    if b in KO:
        others=[w for k,w in KO.items() if k!=b and w in text]
        if others and KO[b] not in text: bad=True
    if turn.query_only and turn.frame and b is None:       # 종류만 확인: 품목을 말하지 않거나 고장 탓으로 말하면 교체
        lab=turn.frame[0]["label"]; sc=turn.frame[0]["scores"][lab]
        if KO[lab] not in text or "아두이노" in text or "응답이 없" in text:
            return f"{KO[lab]}(으)로 분류돼요 ({sc:.2f}). 요청대로 배출은 하지 않았어요."
    if not bad: return None
    if b in KO:
        msg=f"{KO[b]}로 분류해 {KO[b]} 통에 넣었어요."
        return msg+(" 페트병은 라벨과 뚜껑을 떼 주세요." if b=="pet" else "")
    if b=="manual": return "판단이 불확실해 보류함에 넣었어요. 사람이 확인해 분류할게요."
    return turn.outcome or "처리 결과를 확인하지 못했어요. 직원에게 알려 주세요."

def interact(turn,request):
    history=[{"role":"system","content":SYSTEM},{"role":"user","content":request}]
    turn.log("request",request)
    for step in range(9):
        answer=local_model(history,turn.finished or step==8)
        turn.log("assistant",answer)
        calls=answer.get("tool_calls") or []
        if not calls:
            text=answer.get("content") or ""
            fixed=check_reply(turn,text)
            if fixed:
                print("Qwen(원문):",text or "(빈 응답)")
                print("안내:",fixed,"  ← Qwen 답이 실제 결과와 달라 실행 결과로 바꿈")
                turn.log("reply_fixed",{"qwen":text,"shown":fixed})
            else:
                print("Qwen:",text or "(빈 응답)")
            if turn.frame and not turn.outcome:
                fr=turn.frame[0]; turn.outcome=f"분류 결과 {fr['label']} ({fr['scores'][fr['label']]:.2f}), 배출 안 함"
            elif turn.intake_checked and not turn.detected and not turn.outcome:
                turn.outcome="투입구 비어 있음"
            if turn.outcome:
                print("[실제 결과]",turn.outcome)
                turn.log("outcome",turn.outcome)
            return
        if len(calls)!=1 or step==8 or turn.finished:raise RuntimeError("부적절한 연속 호출. 동작 종료.")
        call=calls[0]; f=call['function']
        history.append({"role":"assistant","content":answer.get('content') or "", "tool_calls":calls})
        try:
            args=json.loads(f['arguments'])
            result=turn.run(f['name'],args)
        except (ValueError,RuntimeError,OSError) as e:
            turn.finished=True
            result={"status":"fault","detail":str(e)}
        turn.log("tool_result",{"name":f['name'],"result":result})
        history.append({"role":"tool","tool_call_id":call['id'],"name":f['name'],"content":json.dumps(result,ensure_ascii=False)})
    raise RuntimeError("round limit")

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("request");p.add_argument("--port");p.add_argument("--camera",type=int,default=0)
    p.add_argument("--allow-dispense",action="store_true",help="이번 요청에서 배출 허용")
    p.add_argument("--mock-present",action="store_true",help="보드 없는 시험에서 물체 감지 모의 입력")
    p.add_argument("--no-empty-check",action="store_true",help="보드 없는 모의 실행에서만 카메라 확인 생략")
    p.add_argument("--no-manual-bin",action="store_true",help="애매할 때 4번 확인함 통으로 보내지 않기")
    opts=p.parse_args()
    board=Board(opts.port) if opts.port else None
    try:interact(Turn(opts,board),opts.request)
    finally:
        if board:board.dev.close()
