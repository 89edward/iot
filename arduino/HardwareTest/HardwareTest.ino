// SmartSort 하드웨어 테스트 + 보정 v3 (보류함 초음파 포함) — TowerController_v3와 같은 핀
// 서보 미끄럼틀 D9 · 게이트 D10 · 적외선 D8(감지 LOW) · PIR D2 · LED A0(선택)
// 초음파 캔 D4/D5 · 종이 D6/D7 · 페트 D11/D12 · 보류함 D13/D3 · LCD A4/A5 (0x27)
// 시리얼 모니터 115200, 줄 끝 "새 줄".  h = 도움말
// 찾은 값은 save로 아두이노 안(EEPROM)에 저장 -> 리셋해도 남음. s = 펌웨어에 붙일 줄 출력
#include <Servo.h>
#include <Wire.h>
#include <EEPROM.h>
#include <LiquidCrystal_I2C.h>
#include <Adafruit_NeoPixel.h>

const byte CHUTE_PIN=9, GATE_PIN=10, IR_PIN=8, PIR_PIN=2, LED_PIN=A0;      // LED는 A0 (D3·D13은 보류함 초음파)
const byte NB=4;                                   // 초음파 4개 (캔, 종이, 페트, 보류함)
const byte TRIG[NB]={4,6,11,13}, ECHO[NB]={5,7,12,3};
const char NAME[NB][7]={"can","paper","pet","manual"};
const char ANG_NAME[6][7]={"can","paper","pet","close","open","manual"};
const char ANG_CONST[6][13]={"CAN_ANGLE","PAPER_ANGLE","PET_ANGLE","GATE_CLOSED","GATE_OPEN","MANUAL_ANGLE"};

struct Cfg {
  uint16_t magic;
  int ang[6];          // can, paper, pet, close, open, manual
  float emptyCm[NB];
  float fullCm[NB];
  byte bright;
};
const uint16_t MAGIC=0x5A18;   // 4번째 초음파 추가로 바뀜 (예전 저장값은 기본값으로 대체)
Cfg cfg;
void defaults(){
  cfg.magic=MAGIC;
  int a[6]={20,60,105,90,180,150}; for(int i=0;i<6;i++) cfg.ang[i]=a[i];   // 2026-12 확정 각도
  float e[NB]={28.1,28.0,28.2,26.3}, f[NB]={7.9,6.7,12.2,4.7};          // 2026-12-14 실측
  for(int b=0;b<NB;b++){ cfg.emptyCm[b]=e[b]; cfg.fullCm[b]=f[b]; }
  cfg.bright=15;
}

LiquidCrystal_I2C lcd(0x27,16,2);          // 글자가 안 나오면 0x3F
Adafruit_NeoPixel strip(32, LED_PIN, NEO_GRB + NEO_KHZ800);
Servo chute, gate;
bool live=true;
int cA=90, gA=90;
unsigned long lastLive=0;

// ---------- LCD (16자 넘으면 옆으로 흐름) ----------
String lcdLine[2]; int lcdOff[2]={0,0}; unsigned long lcdTick=0;
void lcdPut(int r){
  String t=lcdLine[r];
  if(t.length()>16){ String w=t+"   "+t; t=w.substring(lcdOff[r], lcdOff[r]+16); }
  while(t.length()<16) t+=' ';
  lcd.setCursor(0,r); lcd.print(t);
}
void lcd2(const String& a, const String& b){ lcdLine[0]=a; lcdLine[1]=b; lcdOff[0]=lcdOff[1]=0; lcd.clear(); lcdPut(0); lcdPut(1); lcdTick=millis(); }
void lcdScroll(){
  if(millis()-lcdTick<350) return; lcdTick=millis();
  for(int r=0;r<2;r++) if(lcdLine[r].length()>16){ lcdOff[r]=(lcdOff[r]+1)%(lcdLine[r].length()+3); lcdPut(r); }
}

// ---------- 센서 ----------
float pingCm(int b){
  digitalWrite(TRIG[b],LOW); delayMicroseconds(2);
  digitalWrite(TRIG[b],HIGH); delayMicroseconds(10); digitalWrite(TRIG[b],LOW);
  unsigned long us=pulseIn(ECHO[b],HIGH,30000);
  return us ? us*0.0343/2 : -1;
}
float median5(int b){
  float v[5]; for(int i=0;i<5;i++){ v[i]=pingCm(b); delay(40); }
  for(int i=0;i<5;i++) for(int j=i+1;j<5;j++) if(v[j]<v[i]){ float t=v[i]; v[i]=v[j]; v[j]=t; }
  return v[2];
}
int pct(int b, float d){
  if(d<0) return -1;
  float span=cfg.emptyCm[b]-cfg.fullCm[b]; if(span<1) span=1;
  return constrain((int)((cfg.emptyCm[b]-d)/span*100+0.5),0,100);
}
bool irOn(){ return digitalRead(IR_PIN)==LOW; }
bool pirOn(){ return digitalRead(PIR_PIN)==HIGH; }

// ---------- 서보 ----------
void moveC(int a){ cA=constrain(a,0,180); chute.write(cA); Serial.print(F("chute = ")); Serial.println(cA); }
void moveG(int a){ gA=constrain(a,0,180); gate.write(gA);  Serial.print(F("gate  = ")); Serial.println(gA); }
int angIdx(const String& n){ for(int i=0;i<6;i++) if(n==ANG_NAME[i]) return i; return -1; }
bool isChute(int i){ return i<3 || i==5; }
int binAng(int b){ return b<3?cfg.ang[b]:cfg.ang[5]; }
int binIdx(const String& n){ if(n=="1"||n=="can") return 0; if(n=="2"||n=="paper") return 1; if(n=="3"||n=="pet") return 2; if(n=="4"||n=="manual") return 3; return -1; }

void dropSeq(int b){
  Serial.print(F("DROP ")); Serial.println(NAME[b]);
  lcd2("DROP", NAME[b]);
  moveG(cfg.ang[3]); delay(400);
  moveC(binAng(b)); delay(850);
  moveG(cfg.ang[4]); delay(650);
  moveG(cfg.ang[3]); delay(500);
  moveC(cfg.ang[1]);
  Serial.println(F("DONE"));
}

// ---------- LED ----------
void ledTest(){
  strip.setBrightness(cfg.bright);
  uint32_t col[]={strip.Color(255,0,0), strip.Color(0,200,0), strip.Color(0,0,200)};
  const char* nm[]={"red","green","blue"};
  for(int k=0;k<3;k++){
    for(int i=0;i<32;i++) strip.setPixelColor(i,col[k]);
    strip.show(); Serial.print(F("LED ")); Serial.println(nm[k]); delay(700);
  }
  strip.clear(); strip.show(); Serial.println(F("LED off"));
}

// ---------- 출력 ----------
void printCfg(){
  Serial.println(F("---- TowerController_v3.ino 에 붙일 줄 ----"));
  Serial.print(F("const byte CAN_ANGLE=")); Serial.print(cfg.ang[0]);
  Serial.print(F(", PAPER_ANGLE=")); Serial.print(cfg.ang[1]);
  Serial.print(F(", PET_ANGLE=")); Serial.print(cfg.ang[2]);
  Serial.print(F(", MANUAL_ANGLE=")); Serial.print(cfg.ang[5]); Serial.println(F(";"));
  Serial.print(F("const byte GATE_CLOSED=")); Serial.print(cfg.ang[3]);
  Serial.print(F(", GATE_OPEN=")); Serial.print(cfg.ang[4]); Serial.println(F(";"));
  Serial.print(F("const float EMPTY_CM[4]={"));
  for(int b=0;b<NB;b++){ Serial.print(cfg.emptyCm[b],1); Serial.print(b<NB-1?F(", "):F("};\n")); }
  Serial.print(F("const float FULL_CM[4] ={"));
  for(int b=0;b<NB;b++){ Serial.print(cfg.fullCm[b],1); Serial.print(b<NB-1?F(", "):F("};\n")); }
  Serial.print(F("const byte BRIGHT=")); Serial.print(cfg.bright); Serial.println(F(", PER=8;"));
  Serial.println(F("-------------------------------------------"));
}

void help(){
  Serial.println(F("======== SmartSort 하드웨어 테스트 · 보정 ========"));
  Serial.println(F("[보기]  live 실시간 켜기/끄기 · us 초음파 · ir 적외선 · pir 인체감지"));
  Serial.println(F("[서보]  c90 / g75 이동 · c+ c- c++ c-- / g+ g- g++ g-- (1도/5도)"));
  Serial.println(F("        set can|paper|pet|manual : 지금 미끄럼틀 각도 저장"));
  Serial.println(F("        set close|open     : 지금 게이트 각도 저장"));
  Serial.println(F("        go can|paper|pet|manual|close|open : 저장 위치로"));
  Serial.println(F("        drop can|paper|pet|manual : 닫힘>이동>열림>닫힘 (실제 배출 순서)"));
  Serial.println(F("[초음파] empty 1|2|3|4|all : 지금 거리를 빈 통(EMPTY)으로 저장 (4 = 보류함)"));
  Serial.println(F("        full 1|2|3|4        : 지금 거리를 가득(FULL)으로 저장 (입구를 덮고)"));
  Serial.println(F("[LCD]   lcd 윗줄|아랫줄 : 글자 표시 (16자 넘으면 흐름, live 자동 꺼짐)"));
  Serial.println(F("[LED]   led 색 시험 · bright 15 밝기(0~255)"));
  Serial.println(F("[전체]  test 자동 점검 · s 펌웨어용 줄 · cfg 현재 값"));
  Serial.println(F("        save 저장(리셋해도 유지) · load 불러오기 · reset 기본값"));
}

void showLive(){
  float d[NB]; int p[NB];
  for(int b=0;b<NB;b++){ d[b]=pingCm(b); p[b]=pct(b,d[b]); delay(25); }
  bool ir=irOn(), pr=pirOn();
  Serial.print(F("IR:")); Serial.print(ir?F("PRESENT"):F("EMPTY  "));
  Serial.print(F("  PIR:")); Serial.print(pr?1:0);
  for(int b=0;b<NB;b++){
    Serial.print(F("  ")); Serial.print(NAME[b]); Serial.print(F(" "));
    Serial.print(d[b],1); Serial.print(F("cm/")); Serial.print(p[b]); Serial.print(F("%"));
  }
  Serial.println();
  char l1[17], l2[17];
  snprintf(l1,17,"IR:%s PIR:%d", ir?"ON ":"OFF", pr?1:0);
  snprintf(l2,17,"C%d P%d T%d M%d", p[0], p[1], p[2], p[3]);
  lcd2(l1,l2);
}

void fullTest(){
  bool keep=live; live=false;
  Serial.println(F("\n[1/5] LCD — 'LCD TEST OK'가 보이면 정상"));
  lcd2("LCD TEST OK","SmartSort v3"); delay(1500);
  Serial.println(F("[2/5] 적외선 — 3초 동안 깔때기 비움/물건 넣기를 바꿔 보세요"));
  for(int i=0;i<6;i++){ Serial.print(F("  IR: ")); Serial.println(irOn()?F("PRESENT"):F("EMPTY")); lcd2("IR TEST", irOn()?"PRESENT":"EMPTY"); delay(500); }
  Serial.println(F("[3/5] PIR — 3초 동안 센서 앞에서 손을 흔드세요"));
  int hit=0; for(int i=0;i<6;i++){ if(pirOn()) hit++; delay(500); }
  Serial.print(F("  PIR 감지 횟수: ")); Serial.print(hit); Serial.println(hit?F(" (정상)"):F(" (감지 없음: 배선·1분 예열 확인)"));
  lcd2("PIR TEST", hit?"DETECTED":"NONE");
  Serial.println(F("[4/5] 초음파 4개 (캔, 종이, 페트, 보류함)"));
  for(int b=0;b<NB;b++){
    float d=median5(b);
    Serial.print(F("  ")); Serial.print(NAME[b]); Serial.print(F(": ")); Serial.print(d,1);
    Serial.print(F(" cm  ")); Serial.print(pct(b,d)); Serial.print(F("%"));
    Serial.println(d<0?F("  <- 응답 없음: TRIG/ECHO·전원 확인"):F(""));
  }
  delay(600);
  Serial.println(F("[5/5] 서보(저장된 각도) + LED"));
  for(int b=0;b<NB;b++){ moveC(binAng(b)); delay(800); }
  moveC(cfg.ang[1]); delay(500);
  moveG(cfg.ang[3]); delay(600); moveG(cfg.ang[4]); delay(600); moveG(cfg.ang[3]); delay(400);
  ledTest();
  Serial.println(F("==== 점검 끝 ====\n"));
  live=keep;
}

void setup(){
  Serial.begin(115200); Serial.setTimeout(200);
  for(int b=0;b<NB;b++){ pinMode(TRIG[b],OUTPUT); pinMode(ECHO[b],INPUT); }
  pinMode(IR_PIN,INPUT); pinMode(PIR_PIN,INPUT);
  EEPROM.get(0,cfg);
  bool loaded = (cfg.magic==MAGIC);
  if(!loaded) defaults();
  lcd.init(); lcd.backlight(); lcd2("SmartSort", loaded?"CFG LOADED":"HW TEST");
  strip.begin(); strip.setBrightness(cfg.bright); strip.clear(); strip.show();
  gA=cfg.ang[3]; cA=cfg.ang[1];
  gate.write(gA); gate.attach(GATE_PIN);
  delay(600);
  chute.write(cA); chute.attach(CHUTE_PIN);
  help();
  Serial.println(loaded?F(">> 저장된 값을 불러왔어요 (cfg 로 확인)"):F(">> 기본값으로 시작해요"));
}

void loop(){
  lcdScroll();
  if(Serial.available()){
    String raw=Serial.readStringUntil('\n'); raw.trim();
    String s=raw; s.toLowerCase();
    int sp=s.indexOf(' ');
    String cmd = sp<0 ? s : s.substring(0,sp);
    String arg = sp<0 ? "" : s.substring(sp+1);

    if(s=="h") help();
    else if(s=="live"){ live=!live; Serial.println(live?F("live ON"):F("live OFF")); }
    else if(s=="test") fullTest();
    else if(s=="us"){ for(int b=0;b<NB;b++){ float d=median5(b); Serial.print(NAME[b]); Serial.print(F(": ")); Serial.print(d,1); Serial.print(F(" cm  ")); Serial.print(pct(b,d)); Serial.println(F("%")); } }
    else if(s=="ir")  Serial.println(irOn()?F("IR PRESENT"):F("IR EMPTY"));
    else if(s=="pir") Serial.println(pirOn()?F("PIR 1"):F("PIR 0"));
    else if(s=="led") ledTest();
    else if(cmd=="bright"){ cfg.bright=constrain(arg.toInt(),0,255); strip.setBrightness(cfg.bright); Serial.print(F("bright = ")); Serial.println(cfg.bright); }
    else if(cmd=="lcd"){
      live=false;
      String t = sp<0 ? "" : raw.substring(sp+1);   // 대소문자 그대로
      int k=t.indexOf('|');
      if(k<0) lcd2(t,""); else lcd2(t.substring(0,k), t.substring(k+1));
      Serial.println(F("LCD OK (live OFF)"));
    }
    else if(cmd=="set"){
      int i=angIdx(arg);
      if(i<0) Serial.println(F("set can|paper|pet|manual|close|open"));
      else { cfg.ang[i] = isChute(i)?cA:gA; Serial.print(ANG_CONST[i]); Serial.print(F(" = ")); Serial.println(cfg.ang[i]); }
    }
    else if(cmd=="go"){
      int i=angIdx(arg);
      if(i<0) Serial.println(F("go can|paper|pet|manual|close|open"));
      else if(isChute(i)) moveC(cfg.ang[i]); else moveG(cfg.ang[i]);
    }
    else if(cmd=="drop"){
      int b=binIdx(arg);
      if(b<0) Serial.println(F("drop can|paper|pet|manual")); else { bool k=live; live=false; dropSeq(b); live=k; }
    }
    else if(cmd=="empty" || cmd=="full"){
      int from=0, to=NB-1;
      if(arg!="all"){ int b=binIdx(arg); if(b<0){ Serial.println(F("empty|full 1|2|3|4 (4 = 보류함, empty는 all도 가능)")); return; } from=to=b; }
      else if(cmd=="full"){ Serial.println(F("full은 통마다 따로: full 1 / full 2 / full 3 / full 4")); return; }
      for(int b=from;b<=to;b++){
        float d=median5(b);
        if(d<0){ Serial.print(NAME[b]); Serial.println(F(": 측정 실패")); continue; }
        if(cmd=="empty") cfg.emptyCm[b]=d; else cfg.fullCm[b]=d;
        Serial.print(NAME[b]); Serial.print(cmd=="empty"?F(" EMPTY_CM = "):F(" FULL_CM = ")); Serial.println(d,1);
      }
    }
    else if(s=="s" || s=="cfg") printCfg();
    else if(s=="save"){ cfg.magic=MAGIC; EEPROM.put(0,cfg); Serial.println(F("저장 완료 (리셋해도 유지)")); }
    else if(s=="load"){ EEPROM.get(0,cfg); if(cfg.magic!=MAGIC){ defaults(); Serial.println(F("저장된 값 없음 -> 기본값")); } else Serial.println(F("불러오기 완료")); }
    else if(s=="reset"){ defaults(); Serial.println(F("기본값으로 되돌림 (save 해야 저장)")); }
    else if(s.length()>1 && (s[0]=='c'||s[0]=='g') && (isDigit(s[1])||s[1]=='+'||s[1]=='-')){
      String r=s.substring(1); int cur=(s[0]=='c')?cA:gA, nx;
      if(r=="+") nx=cur+1; else if(r=="-") nx=cur-1;
      else if(r=="++") nx=cur+5; else if(r=="--") nx=cur-5;
      else nx=r.toInt();
      if(s[0]=='c') moveC(nx); else moveG(nx);
    }
    else if(s.length()) Serial.println(F("? h 를 입력하면 도움말"));
  }
  if(live && millis()-lastLive>700){ lastLive=millis(); showLive(); }
}
