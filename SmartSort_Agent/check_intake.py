"""Offline tests for the corrected intake flag, event log and kiosk startup."""
import contextlib,io,os,sys,json,tempfile,runpy
from types import SimpleNamespace
from unittest.mock import Mock,patch
from pathlib import Path
import agent
opts=SimpleNamespace(camera=0,allow_dispense=False,no_empty_check=False,mock_present=False,no_manual_bin=False)
def run(read,ack,cam,score,expected):
    b=Mock()
    def command(cmd):
        if cmd=="READ" and ack=="timeout":raise TimeoutError()
        return "t01",[ack if cmd=="READ" else "OK"]
    b.command.side_effect=command
    replies=[{"role":"assistant","content":"테스트"}]
    if read:
        replies.insert(0,{"role":"assistant","tool_calls":[{"id":"a","type":"function","function":{"name":"read_intake","arguments":"{}"}}]})
    t=agent.Turn(opts,b)
    with patch.object(agent,'local_model',side_effect=replies), patch('empty_check.grab',return_value=object()),patch('empty_check.judge',return_value=(cam,score)),contextlib.redirect_stdout(io.StringIO()):
        agent.interact(t,"확인" if read else "지원하는 품목은?")
    events=[json.loads(x) for x in Path('demo.jsonl').read_text().splitlines()]
    outcomes=[e['data'] for e in events if e['session']==t.session and e['event']=='outcome']
    assert t.intake_checked==read and outcomes==([expected] if expected else []),outcomes
    assert not any(c.args[0].startswith('DROP') for c in b.command.call_args_list)
    if not read:b.command.assert_not_called()
old=os.getcwd()
root=Path(__file__).resolve().parent
with tempfile.TemporaryDirectory() as tmp:
    try:
        os.chdir(tmp)
        run(False,'EMPTY',False,0,None)
        run(True,'EMPTY',False,0,'투입구 비어 있음')
        run(True,'PRESENT',False,0,'투입구 비어 있음')
        run(True,'timeout',None,None,'투입 센서 통신 오류')
        run(True,'INVALID',None,None,'투입 센서 통신 오류')
        run(True,'PRESENT',None,None,'카메라 또는 기준 사진 오류로 배출 보류')
    finally:os.chdir(old)
board=Mock()
def cmd(c):
    if c=='STATUS':raise KeyboardInterrupt()
    return 'id',['OK']
board.command.side_effect=cmd
with patch.object(agent,'Board',return_value=board),patch.object(sys,'argv',['kiosk_v3.py','--no-dispense']):
    state=runpy.run_path(str(root/'kiosk_v3.py'))
    assert not state['opts'].allow_dispense
    board.dev.close.assert_called_once()
print('6 intake/log checks and kiosk startup/shutdown OK')
