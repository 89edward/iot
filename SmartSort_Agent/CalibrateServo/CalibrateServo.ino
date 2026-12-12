// Unloaded bench calibration. Send "gate 90", "chute 90", or "off".
#include <Servo.h>
Servo axis;
int currentPin=-1;
void setup(){ Serial.begin(115200); Serial.setTimeout(250); }
void loop(){
  if(!Serial.available()) return;
  String line=Serial.readStringUntil('\n');line.trim();
  if(line=="off"){
    axis.detach();currentPin=-1;Serial.println("OFF");return;
  }
  int sep=line.indexOf(' ');
  if(sep<1){Serial.println("use: gate 90 | chute 90 | off");return;}
  String name=line.substring(0,sep), value=line.substring(sep+1);
  if(name!="gate" && name!="chute"){Serial.println("invalid axis");return;}
  if(value.length()<1 || value.length()>3){Serial.println("invalid angle");return;}
  for(unsigned int i=0;i<value.length();i++) if(!isDigit(value[i])){Serial.println("invalid angle");return;}
  int angle=value.toInt();
  if(angle<5 || angle>175){Serial.println("use 5..175");return;}
  int pin=name=="gate"?10:9;
  if(currentPin!=pin){
    if(axis.attached())axis.detach();
    axis.write(angle);axis.attach(pin);currentPin=pin;
  } else axis.write(angle);
  Serial.println(name+" "+String(angle));
}
