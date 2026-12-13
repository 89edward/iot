"""PC/Jetson integration checks with fake model replies and a synthetic camera result."""
import argparse,json,tempfile,os
from pathlib import Path
from unittest.mock import patch
from agent import Turn,interact
def response(name,args,n):
    return {"role":"assistant","content":"","tool_calls":[{"type":"function","id":"call"+str(n),
            "function":{"name":name,"arguments":json.dumps(args)}}]}
def check():
    opts=argparse.Namespace(port=None,camera=0,allow_dispense=True,mock_present=True,no_empty_check=True)
    turn=Turn(opts,None)
    replies=[response("read_intake",{},1),response("classify_item",{},2),
             response("dispense_item",{"bin":"can","frame_id":"f1"},3),
             {"role":"assistant","content":"캔으로 판단해 모의 실행을 마쳤습니다."}]
    def fake(messages,final_only=False):
        n=sum(m['role']=='tool' for m in messages)
        if n:
            assert messages[-1]['tool_call_id']=="call"+str(n)
        if n==3:assert final_only and json.loads(messages[-1]['content'])['status']=='simulated'
        return replies[n]
    with patch("agent.local_model",fake),patch("agent.classify",return_value={"can":.98,"pet":.01,"paper":.01}):
        interact(turn,"분류해서 넣어줘")
    assert turn.finished
    opts.allow_dispense=False
    t=Turn(opts,None);t.detected=True
    assert t.run("dispense_item",{"bin":"can","frame_id":"f1"})['status']=='rejected'
    assert t.run("notify_user",{"reason":"invalid"})['status']=='rejected'
    print("모의 오케스트레이터 및 인자 검사 통과")
if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:
        os.chdir(tmp);check()
