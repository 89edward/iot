// SmartSort 서보 각도 찾기 — 미끄럼틀 D9 / 게이트 D10
// 시리얼 모니터 115200, 줄 끝 "새 줄"
#include <Servo.h>
Servo chute, gate;
int cA = 90, gA = 90;                       // 현재 각도
int sv[5] = {-1, -1, -1, -1, -1};           // can, paper, pet, close, open
const char* NM[5]  = {"CAN", "PAPER", "PET", "GATE_CLOSED", "GATE_OPEN"};
const char* KEY[5] = {"can", "paper", "pet", "close", "open"};

void moveC(int a){ cA = constrain(a,0,180); chute.write(cA); Serial.print("chute = "); Serial.println(cA); }
void moveG(int a){ gA = constrain(a,0,180); gate.write(gA);  Serial.print("gate  = "); Serial.println(gA); }
int idx(String n){ for(int i=0;i<5;i++) if(n==KEY[i]) return i; return -1; }

void help(){
  Serial.println("==== 서보 각도 찾기  chute D9 / gate D10 ====");
  Serial.println("c90 / g75      : 그 각도로 이동");
  Serial.println("c+ c- / g+ g-  : 1도씩     c++ c-- / g++ g-- : 5도씩");
  Serial.println("can paper pet  : 지금 chute 각도 저장");
  Serial.println("close open     : 지금 gate 각도 저장");
  Serial.println("go can|paper|pet|close|open : 저장한 위치로 이동");
  Serial.println("test can|paper|pet : 게이트 닫힘 > chute 이동 > 열림 > 닫힘");
  Serial.println("s : 펌웨어용 줄 출력    h : 도움말");
}

void setup(){
  Serial.begin(115200);
  gate.write(gA);  gate.attach(10);
  delay(600);
  chute.write(cA); chute.attach(9);
  help();
}

void loop(){
  if(!Serial.available()) return;
  String s = Serial.readStringUntil('\n'); s.trim(); s.toLowerCase();
  if(s == "") return;

  if(s == "h"){ help(); return; }
  if(s == "s"){
    Serial.print("const byte CAN_ANGLE="); Serial.print(sv[0]);
    Serial.print(", PAPER_ANGLE=");        Serial.print(sv[1]);
    Serial.print(", PET_ANGLE=");          Serial.print(sv[2]); Serial.println(";");
    Serial.print("const byte GATE_CLOSED="); Serial.print(sv[3]);
    Serial.print(", GATE_OPEN=");            Serial.print(sv[4]); Serial.println(";");
    return;
  }
  int k = idx(s);
  if(k >= 0){
    sv[k] = (k < 3) ? cA : gA;
    Serial.print(NM[k]); Serial.print(" 저장 = "); Serial.println(sv[k]);
    return;
  }
  if(s.startsWith("go ")){
    int i = idx(s.substring(3));
    if(i < 0 || sv[i] < 0){ Serial.println("저장 안 됨"); return; }
    if(i < 3) moveC(sv[i]); else moveG(sv[i]);
    return;
  }
  if(s.startsWith("test ")){
    int i = idx(s.substring(5));
    if(i < 0 || i > 2 || sv[i] < 0 || sv[3] < 0 || sv[4] < 0){
      Serial.println("chute 위치와 close/open을 먼저 저장하세요"); return;
    }
    moveG(sv[3]); delay(400);
    moveC(sv[i]); delay(850);
    moveG(sv[4]); delay(650);
    moveG(sv[3]); delay(500);
    if(sv[1] >= 0) moveC(sv[1]);
    return;
  }

  char w = s[0]; String r = s.substring(1);
  if(w != 'c' && w != 'g'){ Serial.println("? h 를 입력하면 도움말"); return; }
  int cur = (w == 'c') ? cA : gA, nx;
  if(r == "+") nx = cur + 1;
  else if(r == "-") nx = cur - 1;
  else if(r == "++") nx = cur + 5;
  else if(r == "--") nx = cur - 5;
  else nx = r.toInt();
  if(w == 'c') moveC(nx); else moveG(nx);
}
