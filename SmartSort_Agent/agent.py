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

def classify(camera):
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"SmartSort_Can"))
    from predict import classify as predict, MODEL, cv2
    if not hasattr(classify,"net"):
        classify.net=cv2.dnn.readNetFromONNX(str(MODEL))
    cap=cv2.VideoCapture(camera)
    try:
        for _ in range(10):
            ok,frame=cap.read()
            if not ok: raise RuntimeError("C270 frame read failed")
        _,p=predict(classify.net,frame)
        return dict(zip(LABELS,[round(float(v),4) for v in p]))
    finally: cap.release()

class Board:
    def __init__(self,port):
        import serial
        self.dev=serial.Serial(port,115200,timeout=0.2,write_timeout=1,exclusive=True)
        time.sleep(2)
        self.dev.reset_input_buffer()
    def command(self,cmd):
        token=uuid.uuid4().hex[:10]
        self.dev.write((token+" "+cmd+"\n").encode())
        deadline=time.monotonic()+7
        while time.monotonic()<deadline:
            parts=self.dev.readline().decode("ascii",errors="replace").strip().split()
            if len(parts)>=2 and parts[0]==token: return token,parts[1:]
        raise TimeoutError("ACK timeout "+token)

class Turn:
    def __init__(self,opts,board):
        self.opts,self.board=opts,board
        self.scans=0
        self.frame=None
        self.finished=False
        self.detected=False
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
            if self.board:
                _,ack=self.board.command("READ")
                self.detected=ack[0]=="PRESENT"
                return {"present":self.detected,"status":"fault" if ack[0] not in ("EMPTY","PRESENT") else "ok",
                        "distance_cm":float(ack[1]) if len(ack)==2 and ack[0] in ("PRESENT","EMPTY") else None}
            self.detected=self.opts.mock_present
            return {"status":"simulated","present":self.detected,"distance_cm":None}
        if name=="classify_item":
            if not self.detected or self.scans>=2:return {"status":"rejected","reason":"no item or scan limit"}
            self.scans+=1
            scores=classify(self.opts.camera)
            label=max(scores,key=scores.get)
            result={"frame_id":"f"+str(self.scans),"label":label,"scores":scores,"captured":now()}
            self.frame=(result,time.monotonic())
            return result
        if name=="notify_user":
            self.finished=True
            if not self.board:return {"status":"simulated"}
            token,ack=self.board.command("ALERT")
            return {"command_id":token,"status":"done" if ack==["DONE"] else "fault"}
        if not self.opts.allow_dispense or not self.detected or not self.frame:
            return {"status":"rejected","reason":"dispensing not enabled or missing observation"}
        frame,at=self.frame
        values=sorted(frame['scores'].values(),reverse=True)
        if (args['frame_id']!=frame['frame_id'] or args['bin']!=frame['label'] or
            values[0]<0.80 or values[0]-values[1]<0.20 or time.monotonic()-at>120):
            return {"status":"rejected","reason":"stale frame, mismatch or uncertain"}
        self.finished=True
        if not self.board:return {"status":"simulated","bin":args['bin']}
        try:
            token,ack=self.board.command("DROP "+args['bin'])
        except (OSError,TimeoutError) as e:
            return {"status":"unknown","detail":str(e)}
        return {"command_id":token,"status":"done" if ack==["DONE"] else "fault","detail":ack}

def local_model(messages,final_only=False):
    body={"model":"smartsort","messages":messages,"temperature":0,"max_tokens":180}
    if not final_only:body["tools"]=TOOLS
    req=urllib.request.Request("http://127.0.0.1:8080/v1/chat/completions",data=json.dumps(body).encode(),headers={"Content-Type":"application/json"})
    with urllib.request.urlopen(req,timeout=240) as response:
        return json.load(response)["choices"][0]["message"]

def interact(turn,request):
    history=[{"role":"system","content":SYSTEM},{"role":"user","content":request}]
    turn.log("request",request)
    for step in range(9):
        answer=local_model(history,turn.finished or step==8)
        turn.log("assistant",answer)
        calls=answer.get("tool_calls") or []
        if not calls:
            print("Qwen:",answer.get("content") or "(빈 응답)")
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
    opts=p.parse_args()
    board=Board(opts.port) if opts.port else None
    try:interact(Turn(opts,board),opts.request)
    finally:
        if board:board.dev.close()
