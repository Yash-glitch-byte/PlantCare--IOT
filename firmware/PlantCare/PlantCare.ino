#include <Wire.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>
#include <Adafruit_BMP280.h>
#include <BH1750.h>
// Local display works with CLOUD_ENABLED=0. For cloud, copy secrets.example.h to secrets.h.
#define CLOUD_ENABLED 0
#if CLOUD_ENABLED
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include <ArduinoJson.h>
#include <time.h>
#include "secrets.h"
#endif
Adafruit_SSD1306 display(128,64,&Wire,-1);
Adafruit_BMP280 bmp;
BH1750 lightMeter;
bool oledOK,bmpOK,lightOK,calibrated=false;
// Measured air/water references, not soil-specific calibration.
int dry=2910,wet=930,low=20,high=85,raw=0,revision=1;
float moisture=0,temp=NAN,pressure=NAN,lux=NAN;
String specimen="jade-1",status="Starting";
// Explicit declarations prevent Arduino sketch auto-prototype inference errors.
void setup();
void loop();
bool present(byte addr);
void sample();
void show();
void readUSBConfig();
#if CLOUD_ENABLED
void syncCloud();
void wifiEvent(WiFiEvent_t event, WiFiEventInfo_t info);
#endif

unsigned long lastSample=0;
bool firstSample=true;
char usbLine[96]; size_t usbLen=0; bool usbOverflow=false;
void readUSBConfig(){
#if !CLOUD_ENABLED
 while(Serial.available()){
  char ch=Serial.read();
  if(ch=='\r')continue;
  if(ch=='\n'){
   usbLine[usbLen]=0; int d,w,l,h,r,v; char extra;
   if(!usbOverflow&&sscanf(usbLine,"PCFG %d %d %d %d %d %d %c",&d,&w,&l,&h,&r,&v,&extra)==6&&d>w&&d<=4095&&w>=0&&l>=0&&h<=100&&l<h&&r>=1&&(v==0||v==1)){
    dry=d;wet=w;low=l;high=h;revision=r;calibrated=v;firstSample=true;
    Serial.printf("PCFG OK %d %d %d %d %d %d\n",dry,wet,low,high,revision,(int)calibrated);
   }
   usbLen=0;usbOverflow=false;
  }else if(usbLen<sizeof(usbLine)-1)usbLine[usbLen++]=ch;else usbOverflow=true;
 }
#endif
}
#if CLOUD_ENABLED
unsigned long lastCloud=0,lastWiFiAttempt=0;
String normalizedSSID(String name){name.trim();name.replace(" ","");name.toLowerCase();return name;}
void connectConfiguredWiFi(){
 lastWiFiAttempt=millis();
 Serial.println("Wi-Fi: scanning using working diagnostic method");
 int n=WiFi.scanNetworks();
 Serial.printf("Configured SSID: [%s], length=%u\n",WIFI_SSID,(unsigned)strlen(WIFI_SSID));
 String exact="",candidate="";bool ambiguous=false;
 String target=normalizedSSID(String(WIFI_SSID));
 for(int i=0;i<n;i++){
  String name=WiFi.SSID(i);
  Serial.printf("Network %d: [%s], length=%u, channel=%d\n",i+1,name.c_str(),(unsigned)name.length(),(int)WiFi.channel(i));
  if(name==WIFI_SSID)exact=name;
  if(normalizedSSID(name)==target){if(candidate.length()&&candidate!=name)ambiguous=true;else candidate=name;}
 }
 WiFi.scanDelete();
 String actual=exact.length()?exact:(!ambiguous?candidate:String(""));
 if(!actual.length()){Serial.printf("Wi-Fi: target unavailable or ambiguous (scan=%d); will retry\n",n);return;}
 Serial.printf("Wi-Fi: selected [%s]; connecting\n",actual.c_str());
 WiFi.begin(actual.c_str(),WIFI_PASSWORD);
}
void wifiEvent(WiFiEvent_t event, WiFiEventInfo_t info) {
 if(event==ARDUINO_EVENT_WIFI_STA_DISCONNECTED) Serial.printf("Wi-Fi disconnected; reason=%u\n", (unsigned)info.wifi_sta_disconnected.reason);
 if(event==ARDUINO_EVENT_WIFI_STA_CONNECTED) Serial.println("Wi-Fi associated with hotspot");
 if(event==ARDUINO_EVENT_WIFI_STA_GOT_IP) Serial.println("Wi-Fi received IP address");
}
#endif

bool present(byte addr){Wire.beginTransmission(addr);return Wire.endTransmission()==0;}
void setup(){
 Serial.begin(115200);
#if CLOUD_ENABLED
 Serial.println("PlantCare Wi-Fi v4 - connection before sensors");
#else
 Serial.println("PlantCare basic calibration + USB config v2");
#endif
 delay(1500);
#if CLOUD_ENABLED
 WiFi.mode(WIFI_STA);
 WiFi.onEvent(wifiEvent);
 WiFi.setAutoReconnect(false);
 WiFi.disconnect();
 delay(1000);
 connectConfiguredWiFi();
 unsigned long started=millis();
 while(WiFi.status()!=WL_CONNECTED && millis()-started<30000){delay(500);}
 Serial.printf("Wi-Fi initial connection status: %d\n",(int)WiFi.status());
 configTime(0,0,"pool.ntp.org","time.nist.gov");
#endif
  analogReadResolution(12); pinMode(34,INPUT); Wire.begin(21,22); Wire.setClock(100000);
 byte oa=present(0x3C)?0x3C:0x3D; oledOK=present(oa)&&display.begin(SSD1306_SWITCHCAPVCC,oa,true,false);
 bmpOK=bmp.begin(0x76)||bmp.begin(0x77); byte la=present(0x23)?0x23:0x5C; lightOK=present(la)&&lightMeter.begin(BH1750::CONTINUOUS_HIGH_RES_MODE,la,&Wire);
 Serial.printf("OLED: %s | BMP280: %s | BH1750: %s\n",oledOK?"OK":"NOT FOUND",bmpOK?"OK":"NOT FOUND",lightOK?"OK":"NOT FOUND");
 delay(200);
}
void sample(){
 long sum=0;for(int i=0;i<20;i++){sum+=analogRead(34);delay(5);} raw=sum/20;
 moisture=constrain(100.0f*(dry-raw)/(dry-wet),0.0f,100.0f);
 temp=bmpOK?bmp.readTemperature():NAN;pressure=bmpOK?bmp.readPressure()/100.0f:NAN;lux=lightOK?lightMeter.readLightLevel():NAN;if(lux<0)lux=NAN;
 if(!isfinite(temp)||!isfinite(pressure)||!isfinite(lux)) status="Check sensors";
 else if(moisture<low)status="Check soil";else if(moisture>high)status="Check drainage";else if(temp>35)status="Too hot";else if(temp<10)status="Too cold";else if(lux<100)status="Low light now";else status="Plant is happy";
 Serial.printf("Soil Raw: %d | Relative moisture: %.1f%% | Temp: %.2f C | Pressure: %.2f hPa | Light: %.2f lux | %s | %s\n",raw,moisture,temp,pressure,lux,status.c_str(),calibrated?"Soil validated":"Basic calibration");
}
void show(){
 if(!oledOK)return;display.clearDisplay();display.setTextSize(1);display.setTextColor(SSD1306_WHITE);
 if(millis()%10000<6000){bool blink=millis()%4000<180||status=="Low light now";display.fillRoundRect(24,blink?25:10,26,blink?5:28,blink?2:7,SSD1306_WHITE);display.fillRoundRect(78,blink?25:10,26,blink?5:28,blink?2:7,SSD1306_WHITE);bool happy=status=="Plant is happy";display.drawLine(51,happy?41:47,58,happy?47:41,SSD1306_WHITE);display.drawLine(58,happy?47:41,70,happy?47:41,SSD1306_WHITE);display.drawLine(70,happy?47:41,77,happy?41:47,SSD1306_WHITE);display.setCursor(0,55);display.print(status);if(!calibrated)display.print(" *");}
 else{display.setCursor(0,0);display.println(calibrated?"PLANT MONITOR":"BASIC MOISTURE INDEX");display.setCursor(0,15);display.printf("Moisture: %.1f%%",moisture);display.setCursor(0,27);display.printf("Temp: %.1f C",temp);display.setCursor(0,39);display.printf("Light: %.1f lx",lux);display.setCursor(0,51);display.printf("Pres: %.1f hPa",pressure);}display.display();
}
#if CLOUD_ENABLED
void syncCloud(){
 if(WiFi.status()!=WL_CONNECTED){Serial.printf("Cloud: Wi-Fi connecting; status=%d\n",(int)WiFi.status());if(millis()-lastWiFiAttempt>=30000){WiFi.disconnect();delay(1000);connectConfiguredWiFi();}return;}
 if(time(nullptr)<1700000000){Serial.println("Cloud: waiting for network time");return;}
 WiFiClientSecure tls;tls.setCACert(SERVER_ROOT_CA);HTTPClient http;http.setConnectTimeout(5000);http.setTimeout(12000);
 if(!http.begin(tls,String(API_BASE)+"/api/config"))return;http.addHeader("X-Device-Token",DEVICE_TOKEN);int code=http.GET();String body=code==200?http.getString():"";http.end();if(code!=200){Serial.printf("Cloud config HTTP: %d\n",code);return;}
 JsonDocument config;if(deserializeJson(config,body)){Serial.println("Cloud: invalid configuration");return;}
 int d=config["dry"]|-1,w=config["wet"]|-1,l=config["low"]|-1,h=config["high"]|-1,r=config["revision"]|0;const char* id=config["specimen"]|"";const char* plant=config["plant"]|"";
 // Physical sensor remains installed in this specimen; never silently relabel data.
 if(String(id)!="jade-1"||String(plant)!="jade"){Serial.println("Cloud: specimen mismatch, upload blocked");return;}
 if(d<=w||d>4095||w<0||l<0||h>100||l>=h||r<1||!*id)return;
 dry=d;wet=w;low=l;high=h;revision=r;specimen=id;calibrated=config["calibrated"]|false;
 sample();JsonDocument doc;doc["specimen"]=specimen;doc["revision"]=revision;doc["soil_raw"]=raw;if(isfinite(temp))doc["temperature"]=temp;else doc["temperature"]=nullptr;if(isfinite(pressure))doc["pressure"]=pressure;else doc["pressure"]=nullptr;if(isfinite(lux))doc["lux"]=lux;else doc["lux"]=nullptr;
 String payload;serializeJson(doc,payload);if(!http.begin(tls,String(API_BASE)+"/api/readings"))return;http.addHeader("Content-Type","application/json");http.addHeader("X-Device-Token",DEVICE_TOKEN);code=http.POST(payload);Serial.printf("Cloud HTTP: %d\n",code);if(code==200)Serial.println("Cloud: real sensor reading uploaded");http.end();
}
#endif
void loop() {
 readUSBConfig();
 if(firstSample || millis()-lastSample>=2000) {
  firstSample=false;
  lastSample=millis();
  sample();
 }
 show();
#if CLOUD_ENABLED
 if(millis()-lastCloud>=10000) {
  lastCloud=millis();
  syncCloud();
 }
#endif
 delay(100);
}
