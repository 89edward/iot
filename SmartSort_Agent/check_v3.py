"""Offline smoke test with synthetic frames and a simulated serial board."""
from types import SimpleNamespace
from unittest.mock import Mock,patch
import numpy as np
import agent, empty_check
from pathlib import Path
from hashlib import sha256
path=Path(__file__).resolve().parents[1]/"SmartSort_Can"/"sort.onnx"
assert sha256(path.read_bytes()).hexdigest()=="2927dc1fa8621430fbb389adce6fb11193418acbb7a03c03495c3831bc6cd4e9"
frame=np.zeros((480,640,3),dtype=np.uint8)
for image in [frame,np.random.default_rng(42).integers(0,256,frame.shape,dtype=np.uint8)]:
    p=agent.classify(0,image)
    assert list(p)==['can','paper','pet'] and abs(sum(p.values())-1)<.001
print("ONNX + predict.py OK")
def trial(cam=True,ir="PRESENT",reply="DONE",allow=True,scores=None):
    b=Mock()
    b.command.side_effect=lambda c:("id",[ir if c=="READ" else reply if c.startswith("DROP") else "DONE"])
    t=agent.Turn(SimpleNamespace(camera=0,no_empty_check=False,allow_dispense=allow,no_manual_bin=False),b)
    t.log=Mock()
    with patch.object(empty_check,'grab',return_value=frame),patch.object(empty_check,'judge',return_value=(cam,None if cam=="error" else .4)),patch.object(agent,'classify',return_value=scores or dict(can=.95,paper=.03,pet=.02)):
        t.run("read_intake",{})
        t.run("classify_item",{})
        if scores:
            t.run("classify_item",{})
            result=t.run("notify_user",dict(reason="uncertain"))
        else:result=t.run("dispense_item",dict(bin="can",frame_id="f1"))
    return [x.args[0] for x in b.command.call_args_list],result
def drops(*args,**kwargs):
    return [x for x in trial(*args,**kwargs)[0] if x.startswith("DROP")]
assert drops(False)==[]
assert drops("error")==[]
assert drops(True,"EMPTY")==["DROP can cam"]
assert drops(None)==["DROP can"]
assert drops(None,"EMPTY")==[]
assert drops(allow=False)==[]
cmds,res=trial(reply="FULL")
assert res["detail"]==["REJECTED"] and "ALERT bin_full can" in cmds and any("BIN FULL" in c for c in cmds)
assert trial(reply="SENSOR_FAULT")[1]["status"]=="fault"
assert trial()[1]["status"]=="done"
unc=dict(can=.5,paper=.4,pet=.1)
assert drops(scores=unc)==["DROP manual cam"]
assert drops(scores=unc,allow=False)==[]
assert drops(scores=dict(can=.95,paper=.03,pet=.02))==[]
print("12 simulated checks OK")
