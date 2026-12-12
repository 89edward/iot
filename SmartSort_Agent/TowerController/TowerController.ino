#include <Servo.h>
// Arduino Uno R3 example. Set these with the real linkage removed, then calibrate unloaded.
const bool CALIBRATED = false;
const byte CHUTE_PIN=9, GATE_PIN=10, TRIG=6, ECHO=7;
const byte CAN_ANGLE=45, PAPER_ANGLE=90, PET_ANGLE=135;
const byte GATE_CLOSED=75, GATE_OPEN=110;
const float PRESENT_CM=12.0;
Servo chute, gate;
String lastDropId, lastReply;
float distanceCm() {
  digitalWrite(TRIG,LOW); delayMicroseconds(2);
  digitalWrite(TRIG,HIGH); delayMicroseconds(10); digitalWrite(TRIG,LOW);
  unsigned long us=pulseIn(ECHO,HIGH,30000);
  return us ? us*0.0343/2 : -1;
}
void reply(String id,String value) {Serial.println(id+" "+value);}
void setup(){
  Serial.begin(115200); Serial.setTimeout(250);
  pinMode(TRIG,OUTPUT); pinMode(ECHO,INPUT); pinMode(LED_BUILTIN,OUTPUT);
  if(CALIBRATED){
    gate.write(GATE_CLOSED); gate.attach(GATE_PIN);
    chute.write(PAPER_ANGLE); chute.attach(CHUTE_PIN);
  }
}
void loop(){
  if(!Serial.available()) return;
  String line=Serial.readStringUntil('\n');line.trim();
  int split=line.indexOf(' ');if(split<1)return;
  String id=line.substring(0,split),cmd=line.substring(split+1);
  if(cmd=="READ"){
    float cm=distanceCm();
    if(cm<0)reply(id,"FAULT");
    else reply(id,String(cm<=PRESENT_CM?"PRESENT ":"EMPTY ")+String(cm,1));
  } else if(cmd=="ALERT"){
    digitalWrite(LED_BUILTIN,HIGH);delay(400);digitalWrite(LED_BUILTIN,LOW);reply(id,"DONE");
  } else if(cmd.startsWith("DROP ")){
    if(id==lastDropId){reply(id,lastReply);return;}
    String bin=cmd.substring(5);
    lastDropId=id;lastReply="REJECTED";
    float cm=distanceCm();
    if(CALIBRATED && cm>0 && cm<=PRESENT_CM && (bin=="can"||bin=="paper"||bin=="pet")){
      gate.write(GATE_CLOSED);delay(400);
      chute.write(bin=="can"?CAN_ANGLE:(bin=="paper"?PAPER_ANGLE:PET_ANGLE));delay(850);
      gate.write(GATE_OPEN);delay(650);gate.write(GATE_CLOSED);delay(500);
      lastReply="DONE";
    }
    reply(id,lastReply);
  } else reply(id,"INVALID");
}
