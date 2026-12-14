// SmartSort TowerController v3 — 실물 센서 구성
//   적외선 = 투입 감지, 초음파 3개 = 통별 채움량, PIR = 사람 접근, 서보 2 = 슈트·게이트, LCD + RGB LED = 결과 표시
// 프로토콜(팀 v1과 같은 방식): "<요청ID> <명령>" -> "<요청ID> <응답>"
//   READ              -> PRESENT | EMPTY                (적외선, 5번 읽어 3번 이상 감지면 PRESENT)
//   BINS              -> BINS <can%> <paper%> <pet%>    (초음파 3개, 측정 실패 -1)
//   BINM              -> BINM <manual%> <cm>            (보류함 초음파, 보정용 거리 포함)
//   DROP can|paper|pet-> DONE | FULL | SENSOR_FAULT | REJECTED         (보정 전·물체 없음 = REJECTED, 해당 통 90%↑ = FULL)
//   DROP manual       -> DONE | FULL | SENSOR_FAULT | REJECTED (애매한 물건 -> 4번 보류함, 사람이 분류. MANUAL_US=false면 초음파 확인 생략)
//   DROP <통> cam     -> 적외선 재확인 생략 (젯슨 카메라가 물건을 확인한 경우)
//   ALERT <reason> [bin] -> DONE                        (상태 LED 빨강 깜빡, bin_full이면 그 통 LED 깜빡)
//   LCD 위|아래, LIGHT ready|busy|alert|off, WAKE 1|0 -> OK      STATUS -> STATUS <pir> <gas>
// ----------------------------------------------------------------------------------------------
//  D9 슈트 SG90 · D10 게이트 SG90 · D8 적외선 OUT(감지 LOW) · D2 PIR OUT · A0 WS2812B 8구×4(0캔 1종이 2페트 3상태)
//  초음파 캔 D4/D5 · 종이 D6/D7 · 페트 D11/D12 · 보류함 D13/D3 (TRIG/ECHO) · A4/A5 LCD I2C(0x27, 안 되면 0x3F) · A3 MQ-135(선택)
// 라이브러리: arduino-cli lib install Servo@1.2.2 "LiquidCrystal I2C" "Adafruit NeoPixel"
#include <Servo.h>
#include <Wire.h>
#include <LiquidCrystal_I2C.h>
#include <Adafruit_NeoPixel.h>

const bool CALIBRATED = true;           // ServoCalib로 각도 측정 후 true
const byte CHUTE_PIN=9, GATE_PIN=10, IR_PIN=8, PIR_PIN=2, LED_PIN=A0;      // LED는 A0 (D3·D13은 보류함 초음파)
const byte TRIG[4]={4,6,11,13}, ECHO[4]={5,7,12,3};   // can, paper, pet, manual(보류함)
const bool MANUAL_US=true;             // 보류함 초음파를 안 달았으면 false (확인 없이 배출)
const byte GAS_PIN=A3;
const byte CAN_ANGLE=20, PAPER_ANGLE=60, PET_ANGLE=105, MANUAL_ANGLE=150;   // MANUAL = 4번 확인함 통
const byte GATE_CLOSED=90, GATE_OPEN=180;
const int GATE_OPEN_MS=1500;           // 게이트 열려 있는 시간 (물건이 다 떨어지도록)
const int CHUTE_SETTLE_MS=700;         // 미끄럼틀이 도착한 뒤 게이트 열기 전 기다리는 시간
const bool GATE_HOLD=false;            // false: 평소 서보 둘 다 쉼(전류·잡음 줄임). 물건 무게에 게이트가 밀려 열리면 true
const float EMPTY_CM[4]={28.1, 28.0, 28.2, 26.3};   // 캔, 종이, 페트, 보류함: 센서 → 빈 통 바닥 (2026-12-14 실측)
const float FULL_CM[4] ={ 7.9,  6.7, 12.2,  4.7};   // 센서 → 통 입구 (2026-12-14 실측, 판지로 덮고)
const int FULL_PCT=90;
const byte BRIGHT=15, PER=8;            // 외부 전원 없이 USB로 쓸 때 15 (어댑터 있으면 40)

Adafruit_NeoPixel strip(4*PER, LED_PIN, NEO_GRB + NEO_KHZ800);
LiquidCrystal_I2C lcd(0x27,16,2);
Servo chute, gate;
String lastDropId, lastReply;
int fillPct[4]={-1,-1,-1,-1};
bool awake=true;
uint32_t statusColor=0;

float pingCm(byte t, byte e){
  digitalWrite(t,LOW); delayMicroseconds(2);
  digitalWrite(t,HIGH); delayMicroseconds(10); digitalWrite(t,LOW);
  unsigned long us=pulseIn(e,HIGH,30000);
  return us ? us*0.0343/2 : -1;
}
float measureCm(int b){                  // 3번 측정 중간값 (cm, 실패 -1)
  float v[3];
  for(int i=0;i<3;i++){ v[i]=pingCm(TRIG[b],ECHO[b]); delay(30); }
  if(v[0]>v[1]){float t=v[0];v[0]=v[1];v[1]=t;}
  if(v[1]>v[2]){float t=v[1];v[1]=v[2];v[2]=t;}
  if(v[0]>v[1]){float t=v[0];v[0]=v[1];v[1]=t;}
  return v[1];
}
int measurePct(int b){                   // 중간값 -> %
  float d=measureCm(b);
  if(d<0) return -1;
  return constrain((int)((EMPTY_CM[b]-d)/(EMPTY_CM[b]-FULL_CM[b])*100+0.5),0,100);
}
bool intakePresent(){ int n=0; for(int i=0;i<5;i++){ if(digitalRead(IR_PIN)==LOW) n++; delay(10);} return n>=3; }
int binIndex(String b){ return b=="can"?0:(b=="paper"?1:(b=="pet"?2:(b=="manual"?3:-1))); }
int chutePos=PAPER_ANGLE;
void servoOn(){                          // 배출할 때만 서보에 힘을 줌 (현재 위치 그대로 시작해 튀지 않게)
  if(!gate.attached()){ gate.write(GATE_CLOSED); gate.attach(GATE_PIN); delay(150); }
  if(!chute.attached()){ chute.write(chutePos); chute.attach(CHUTE_PIN); delay(150); }
}
void servoOff(){                         // 평소에는 서보를 쉬게 해서 USB 전원 안정 (PIR·초음파 오작동 방지)
  delay(250);
  chute.detach();
  if(!GATE_HOLD) gate.detach();
}
void moveChute(int to){                  // 천천히 돌려서 전류 급증·흔들림 줄이기, 도착할 때까지 기다림
  int step = to>chutePos ? 1 : -1;
  while(chutePos!=to){ chutePos+=step; chute.write(chutePos); delay(12); }
  delay(CHUTE_SETTLE_MS);
}
byte binAngle(int i){ return i==0?CAN_ANGLE:(i==1?PAPER_ANGLE:(i==2?PET_ANGLE:MANUAL_ANGLE)); }

void draw(){
  for(int b=0;b<3;b++){
    int p=fillPct[b]; int level=p<0?0:(p*PER+50)/100;
    uint32_t col= p>=FULL_PCT?strip.Color(255,0,0):(p>=70?strip.Color(255,140,0):strip.Color(0,200,0));
    for(int i=0;i<PER;i++){
      uint32_t c=(i<level)?col:0;
      if(p<0&&i==0) c=strip.Color(0,0,150);
      strip.setPixelColor(b*PER+i, awake?c:0);
    }
  }
  for(int i=0;i<PER;i++) strip.setPixelColor(3*PER+i, awake?statusColor:0);
  strip.show();
}
void setStatus(String m){
  statusColor = m=="ready"?strip.Color(0,150,0):(m=="busy"?strip.Color(0,0,200):(m=="alert"?strip.Color(255,0,0):0));
  draw();
}
void flash(int stick){
  for(int k=0;k<3;k++){
    for(int i=0;i<PER;i++) strip.setPixelColor(stick*PER+i, strip.Color(255,0,0));
    strip.show(); delay(180);
    for(int i=0;i<PER;i++) strip.setPixelColor(stick*PER+i, 0);
    strip.show(); delay(120);
  }
  draw();
}
String lcdLine[2]; int lcdOff[2]={0,0}; unsigned long lcdTick=0;   // 16자보다 긴 줄은 옆으로 흐름
void lcdPut(int r){
  String t=lcdLine[r];
  if(t.length()>16){ String w=t+"   "+t; t=w.substring(lcdOff[r], lcdOff[r]+16); }
  while(t.length()<16) t+=' ';
  lcd.setCursor(0,r); lcd.print(t);
}
void lcdShow(String a,String b){ lcdLine[0]=a; lcdLine[1]=b; lcdOff[0]=lcdOff[1]=0; lcd.clear(); lcdPut(0); lcdPut(1); lcdTick=millis(); }
void lcdScroll(){
  if(millis()-lcdTick<350) return; lcdTick=millis();
  for(int r=0;r<2;r++) if(lcdLine[r].length()>16){ lcdOff[r]=(lcdOff[r]+1)%(lcdLine[r].length()+3); lcdPut(r); }
}
void reply(String id,String v){ Serial.println(id+" "+v); }

void setup(){
  Serial.begin(115200); Serial.setTimeout(250);
  for(int b=0;b<4;b++){ pinMode(TRIG[b],OUTPUT); pinMode(ECHO[b],INPUT); }
  pinMode(IR_PIN,INPUT); pinMode(PIR_PIN,INPUT);
  strip.begin(); strip.setBrightness(BRIGHT);
  lcd.init(); lcd.backlight(); lcdShow("SMARTSORT", CALIBRATED?"READY":"NOT CALIBRATED");
  for(int b=0;b<3;b++) fillPct[b]=measurePct(b);
  setStatus("ready");
  if(CALIBRATED){
    gate.write(GATE_CLOSED); gate.attach(GATE_PIN);
    delay(600);                          // 서보 두 개가 동시에 켜지지 않게
    chute.write(PAPER_ANGLE); chute.attach(CHUTE_PIN); chutePos=PAPER_ANGLE;
    delay(700);                          // 제자리로 간 뒤
    servoOff();                          // 쉬게 함
  }
}

void loop(){
  lcdScroll();
  if(!Serial.available()) return;
  String line=Serial.readStringUntil('\n'); line.trim();
  int split=line.indexOf(' '); if(split<1) return;
  String id=line.substring(0,split), cmd=line.substring(split+1);
  if(cmd=="READ"){
    reply(id, intakePresent()?"PRESENT":"EMPTY");
  } else if(cmd=="BINS"){
    for(int b=0;b<3;b++) fillPct[b]=measurePct(b);
    draw();
    reply(id,"BINS "+String(fillPct[0])+" "+String(fillPct[1])+" "+String(fillPct[2]));
  } else if(cmd=="BINM"){
    float d=measureCm(3); fillPct[3]=measurePct(3);
    reply(id,"BINM "+String(fillPct[3])+" "+String(d,1));
  } else if(cmd.startsWith("DROP ")){
    if(id==lastDropId){ reply(id,lastReply); return; }
    String arg=cmd.substring(5); bool cam=arg.endsWith(" cam");
    if(cam) arg=arg.substring(0,arg.length()-4);
    int b=binIndex(arg);
    lastDropId=id; lastReply="REJECTED";
    if(CALIBRATED && b>=0 && (cam || intakePresent())){
      bool us = b<3 || MANUAL_US;                     // 이 통에 초음파가 있는지
      if(us) fillPct[b]=measurePct(b);
      if(us && fillPct[b]<0){ lastReply="SENSOR_FAULT"; setStatus("alert"); }
      else if(us && fillPct[b]>=FULL_PCT){ lastReply="FULL"; setStatus("alert"); }
      else{
        setStatus("busy");
        servoOn();                                    // 0) 서보 켜기
        gate.write(GATE_CLOSED); delay(500);          // 1) 게이트 닫힌 상태 확인
        moveChute(binAngle(b));                       // 2) 미끄럼틀이 해당 통까지 다 돈 뒤
        gate.write(GATE_OPEN); delay(GATE_OPEN_MS);   // 3) 게이트 열기
        gate.write(GATE_CLOSED); delay(600);          // 4) 게이트 닫기
        moveChute(PAPER_ANGLE);                       // 5) 대기 위치로
        servoOff();                                   // 6) 서보 쉬기
        if(us) fillPct[b]=measurePct(b);
        if(b==3) lcdShow("CHECK BIN","Manual sorting");
        lastReply="DONE"; setStatus(b<3?"ready":"alert");
      }
    }
    reply(id,lastReply);
  } else if(cmd.startsWith("ALERT")){
    String arg=cmd.length()>6?cmd.substring(6):"";
    int sp=arg.indexOf(' ');
    int b= sp>0?binIndex(arg.substring(sp+1)):-1;
    flash(b>=0?b:3); setStatus("alert");
    reply(id,"DONE");
  } else if(cmd.startsWith("LCD ")){
    String t=cmd.substring(4); int k=t.indexOf('|');
    if(k<0) lcdShow(t,""); else lcdShow(t.substring(0,k),t.substring(k+1));
    reply(id,"OK");
  } else if(cmd.startsWith("LIGHT ")){
    setStatus(cmd.substring(6)); reply(id,"OK");
  } else if(cmd.startsWith("WAKE ")){
    awake=cmd.substring(5)=="1";
    if(awake){ lcd.display(); lcd.backlight(); lcdPut(0); lcdPut(1); }
    else { lcd.noBacklight(); lcd.noDisplay(); }   // 글자까지 완전히 끄기
    draw(); reply(id,"OK");
  } else if(cmd=="STATUS"){
    reply(id,"STATUS "+String(digitalRead(PIR_PIN))+" "+String(analogRead(GAS_PIN)));
  } else reply(id,"INVALID");
}
