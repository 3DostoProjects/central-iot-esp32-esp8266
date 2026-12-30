/*
  Central IoT para ESP32 e ESP8266: firmware de exemplo para ESP32 (DostoLab Board v2)
  Dostoiewsky Carvalho | DostoLab Tecnologia LTDA | https://dostolab.com.br
  Licença: veja o arquivo LICENSE

  Na placa:
  - HUD local no TFT
  - MPU6050
  - joystick
  - botões
  - touch
  - LED
  - buzzer

  Na plataforma:
  - tópicos por dispositivo
  - status retained
  - last will offline
  - comando por JSON
  - telemetria a cada meio segundo
*/

#include <WiFi.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>
#include <Wire.h>
#include <Adafruit_MPU6050.h>
#include <Adafruit_Sensor.h>
#include <TFT_eSPI.h>

// =========================
// CONFIGURAÇÃO DE REDE
// =========================
// Wi-Fi e broker ficam em config.h (copie de config.example.h)
#include "config.h"

// =========================
// IDENTIDADE DO DEVICE
// =========================
const char* DEVICE_ID      = "dostolab_board_v2";
const char* MQTT_CLIENT_ID = "dostolab_board_v2_client";

// Tópicos da Central IoT
const char* TOPIC_TELEMETRY = "dostolab/dostolab_board_v2/telemetry";
const char* TOPIC_STATUS    = "dostolab/dostolab_board_v2/status";
const char* TOPIC_COMMAND   = "dostolab/dostolab_board_v2/cmd";

// =========================
// PINOUT DOSTOLAB BOARD
// =========================
#define BUZZER_PIN 19
#define btnUp      13
#define btnLeft    12
#define btnRight   14
#define btnDown    27
#define btnFire    26
#define bJoy       25
#define fLed       33
#define potX       35
#define potY       34
#define touchPin   32
#define I2C_SDA    23
#define I2C_SCL    22

// =========================
// OBJETOS GLOBAIS
// =========================
WiFiClient espClient;
PubSubClient client(espClient);
Adafruit_MPU6050 mpu;

TFT_eSPI tft = TFT_eSPI();
TFT_eSprite spr = TFT_eSprite(&tft);

// =========================
// ESTADOS DOS BOTÕES E SAÍDAS
// =========================
bool stateUp = false;
bool stateDown = false;
bool stateLeft = false;
bool stateRight = false;
bool stateFire = false;
bool stateJoy = false;

bool ledState = false;
bool buzzerState = false;

// =========================
// CONTROLE DE TEMPO
// =========================
unsigned long lastDisplayMs   = 0;
unsigned long lastTelemetryMs = 0;
unsigned long lastStatusMs    = 0;

// HUD local mais rápido
const unsigned long DISPLAY_INTERVAL_MS   = 150;

// Telemetria para a plataforma a cada meio segundo
const unsigned long TELEMETRY_INTERVAL_MS = 500;

// Heartbeat de status um pouco mais espaçado
const unsigned long STATUS_INTERVAL_MS    = 3000;

// =========================
// PARÂMETROS
// =========================
const int TOUCH_THRESHOLD = 40;

// =========================
// FUNÇÕES AUXILIARES
// =========================

// Aplica o estado atual do LED e buzzer nos pinos físicos
void applyOutputs() {
  digitalWrite(fLed, ledState ? HIGH : LOW);
  digitalWrite(BUZZER_PIN, buzzerState ? HIGH : LOW);
}

// Lê os botões físicos da placa
void readButtons() {
  stateUp    = (digitalRead(btnUp)    == LOW);
  stateDown  = (digitalRead(btnDown)  == LOW);
  stateLeft  = (digitalRead(btnLeft)  == LOW);
  stateRight = (digitalRead(btnRight) == LOW);
  stateFire  = (digitalRead(btnFire)  == LOW);
  stateJoy   = (digitalRead(bJoy)     == LOW);
}

// Mostra mensagem de boot/estado no TFT
void drawBootMessage(const String& line1, const String& line2 = "", const String& line3 = "") {
  tft.fillScreen(TFT_BLACK);
  tft.setTextColor(TFT_CYAN, TFT_BLACK);
  tft.drawString("DostoLab Board v2", 10, 10, 2);

  tft.setTextColor(TFT_WHITE, TFT_BLACK);
  tft.drawString(line1, 10, 40, 2);
  if (line2.length()) tft.drawString(line2, 10, 60, 2);
  if (line3.length()) tft.drawString(line3, 10, 80, 2);
}

// Conecta ao Wi-Fi
void setupWifi() {
  drawBootMessage("Iniciando sistema...", "Conectando Wi-Fi...");

  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

  int dotsX = 10;

  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    tft.drawString(".", dotsX, 100, 2);
    dotsX += 6;
    if (dotsX > 220) dotsX = 10;
  }

  drawBootMessage(
    "Wi-Fi OK!",
    "IP: " + WiFi.localIP().toString(),
    "RSSI: " + String(WiFi.RSSI()) + " dBm"
  );
  delay(1500);
}

// Publica o status do dispositivo
void publishStatus(bool retained = true) {
  StaticJsonDocument<256> doc;

  doc["device_id"] = DEVICE_ID;
  doc["online"] = true;
  doc["led_builtin"] = ledState;
  doc["buzzer"] = buzzerState;
  doc["wifi_connected"] = (WiFi.status() == WL_CONNECTED);
  doc["rssi"] = WiFi.RSSI();
  doc["ip"] = WiFi.localIP().toString();
  doc["time_ms"] = millis();

  char buffer[256];
  size_t n = serializeJson(doc, buffer, sizeof(buffer));
  client.publish(TOPIC_STATUS, buffer, retained);
}

// Publica telemetria completa para a plataforma
void publishTelemetry() {
  sensors_event_t a, g, temp;
  mpu.getEvent(&a, &g, &temp);

  int pX = analogRead(potX);
  int pY = analogRead(potY);
  int touchRaw = touchRead(touchPin);
  bool touchState = (touchRaw < TOUCH_THRESHOLD);

  readButtons();

  StaticJsonDocument<512> doc;

  // Joystick
  doc["potX"] = pX;
  doc["potY"] = pY;

  // Acelerômetro
  doc["accX"] = a.acceleration.x;
  doc["accY"] = a.acceleration.y;
  doc["accZ"] = a.acceleration.z;

  // Giroscópio
  doc["gyroX"] = g.gyro.x;
  doc["gyroY"] = g.gyro.y;
  doc["gyroZ"] = g.gyro.z;

  // Temperatura do MPU
  doc["mpuTemp"] = temp.temperature;

  // Botões
  doc["up"] = stateUp;
  doc["down"] = stateDown;
  doc["left"] = stateLeft;
  doc["right"] = stateRight;
  doc["fire"] = stateFire;
  doc["joy"] = stateJoy;

  // Touch
  doc["touch"] = touchState;
  doc["touch_raw"] = touchRaw;

  // Saídas
  doc["led_builtin"] = ledState;
  doc["buzzer"] = buzzerState;

  // Sistema
  doc["rssi"] = WiFi.RSSI();
  doc["uptime"] = millis() / 1000;
  doc["heap_free"] = ESP.getFreeHeap();

  char buffer[512];
  serializeJson(doc, buffer, sizeof(buffer));
  client.publish(TOPIC_TELEMETRY, buffer, false);
}

// Desenha o mini dashboard no TFT
void drawMiniDashboard(float ax, float ay, int px, int py) {
  spr.fillSprite(TFT_BLACK);

  // Cabeçalho
  spr.setTextColor(TFT_CYAN, TFT_BLACK);
  spr.drawString("DOSTOLAB BOARD v2", 10, 10, 2);

  // Indicadores Wi-Fi e MQTT
  spr.fillCircle(205, 15, 4, (WiFi.status() == WL_CONNECTED) ? TFT_BLUE : TFT_RED);
  spr.fillCircle(220, 15, 4, client.connected() ? TFT_GREEN : TFT_RED);

  spr.drawLine(0, 30, 240, 30, TFT_DARKGREY);

  // Estado rápido
  spr.setTextColor(TFT_WHITE, TFT_BLACK);
  spr.drawString("LED:", 10, 35, 2);
  spr.setTextColor(ledState ? TFT_GREEN : TFT_DARKGREY, TFT_BLACK);
  spr.drawString(ledState ? "ON" : "OFF", 45, 35, 2);

  spr.setTextColor(TFT_WHITE, TFT_BLACK);
  spr.drawString("BZ:", 95, 35, 2);
  spr.setTextColor(buzzerState ? TFT_YELLOW : TFT_DARKGREY, TFT_BLACK);
  spr.drawString(buzzerState ? "ON" : "OFF", 125, 35, 2);

  spr.setTextColor(TFT_WHITE, TFT_BLACK);
  spr.drawString("RSSI:" + String(WiFi.RSSI()), 165, 35, 2);

  // Barras do joystick
  spr.setTextColor(TFT_WHITE, TFT_BLACK);
  spr.drawString("Joy X:", 10, 55, 2);
  spr.drawRect(60, 55, 100, 10, TFT_WHITE);
  spr.fillRect(60, 55, map(px, 0, 4095, 0, 100), 10, TFT_CYAN);

  spr.drawString("Joy Y:", 10, 70, 2);
  spr.drawRect(60, 70, 100, 10, TFT_WHITE);
  spr.fillRect(60, 70, map(py, 0, 4095, 0, 100), 10, TFT_CYAN);

  // Indicadores dos botões
  int btn_y = 95;
  int step = 22;

  spr.fillCircle(10, btn_y + 6, 4, stateUp ? TFT_GREEN : TFT_DARKGREY);
  spr.drawString("UP", 20, btn_y, 2);

  spr.fillCircle(10, btn_y + step + 6, 4, stateDown ? TFT_GREEN : TFT_DARKGREY);
  spr.drawString("DWN", 20, btn_y + step, 2);

  spr.fillCircle(10, btn_y + 2 * step + 6, 4, stateLeft ? TFT_GREEN : TFT_DARKGREY);
  spr.drawString("LFT", 20, btn_y + 2 * step, 2);

  spr.fillCircle(10, btn_y + 3 * step + 6, 4, stateRight ? TFT_GREEN : TFT_DARKGREY);
  spr.drawString("RGT", 20, btn_y + 3 * step, 2);

  spr.fillCircle(10, btn_y + 4 * step + 6, 4, stateFire ? TFT_RED : TFT_DARKGREY);
  spr.drawString("FIRE", 20, btn_y + 4 * step, 2);

  spr.fillCircle(10, btn_y + 5 * step + 6, 4, stateJoy ? TFT_YELLOW : TFT_DARKGREY);
  spr.drawString("JOY", 20, btn_y + 5 * step, 2);

  bool touchState = (touchRead(touchPin) < TOUCH_THRESHOLD);
  spr.fillCircle(10, btn_y + 6 * step + 6, 4, touchState ? TFT_CYAN : TFT_DARKGREY);
  spr.drawString("TOUCH", 20, btn_y + 6 * step, 2);

  // Plano inercial
  int box_x = 85;
  int box_y = 90;
  int box_size = 145;

  spr.drawRect(box_x, box_y, box_size, box_size, TFT_DARKGREY);
  spr.drawLine(box_x + box_size / 2, box_y, box_x + box_size / 2, box_y + box_size, TFT_DARKGREY);
  spr.drawLine(box_x, box_y + box_size / 2, box_x + box_size, box_y + box_size / 2, TFT_DARKGREY);

  int cursor_x = map((int)(ax * 100), -1000, 1000, box_x, box_x + box_size);
  int cursor_y = map((int)(ay * 100), 1000, -1000, box_y, box_y + box_size);

  cursor_x = constrain(cursor_x, box_x, box_x + box_size);
  cursor_y = constrain(cursor_y, box_y, box_y + box_size);

  spr.drawLine(cursor_x - 8, cursor_y, cursor_x + 8, cursor_y, TFT_GREEN);
  spr.drawLine(cursor_x, cursor_y - 8, cursor_x, cursor_y + 8, TFT_GREEN);
  spr.drawCircle(cursor_x, cursor_y, 4, TFT_RED);

  spr.pushSprite(0, 0);
}

// Callback para comandos vindos da plataforma
void mqttCallback(char* topic, byte* payload, unsigned int length) {
  StaticJsonDocument<256> doc;
  DeserializationError err = deserializeJson(doc, payload, length);

  if (err) return;

  // Liga/desliga LED
  if (doc.containsKey("led_builtin")) {
    ledState = doc["led_builtin"].as<bool>();
  }

  // Liga/desliga buzzer
  if (doc.containsKey("buzzer")) {
    buzzerState = doc["buzzer"].as<bool>();
  }

  // Beep temporário
  if (doc.containsKey("beep_ms")) {
    int beepMs = doc["beep_ms"].as<int>();
    digitalWrite(BUZZER_PIN, HIGH);
    delay(constrain(beepMs, 10, 2000));
    digitalWrite(BUZZER_PIN, LOW);
    buzzerState = false;
  }

  applyOutputs();

  // Após comando, republica status e telemetria para refletir o novo estado
  publishStatus(true);
  publishTelemetry();
}

// Reconexão MQTT
void reconnectMqtt() {
  while (!client.connected()) {
    drawBootMessage(
      "Wi-Fi OK",
      "Conectando MQTT...",
      "Broker: " + String(MQTT_HOST) + ":" + String(MQTT_PORT)
    );

    // Last Will: se o device cair sem avisar, a plataforma verá offline
    String willPayload = String("{\"device_id\":\"") + DEVICE_ID + "\",\"online\":false}";

    bool ok;

    if (strlen(MQTT_USERNAME) > 0) {
      ok = client.connect(
        MQTT_CLIENT_ID,
        MQTT_USERNAME,
        MQTT_PASSWORD,
        TOPIC_STATUS,
        0,
        true,
        willPayload.c_str()
      );
    } else {
      ok = client.connect(
        MQTT_CLIENT_ID,
        nullptr,
        nullptr,
        TOPIC_STATUS,
        0,
        true,
        willPayload.c_str()
      );
    }

    if (ok) {
      client.subscribe(TOPIC_COMMAND);
      publishStatus(true);
      tft.fillScreen(TFT_BLACK);
    } else {
      tft.drawString("Falha MQTT. Retry...", 10, 110, 2);
      delay(2000);
    }
  }
}

// =========================
// SETUP
// =========================
void setup() {
  // Saídas
  pinMode(BUZZER_PIN, OUTPUT);
  pinMode(fLed, OUTPUT);

  // Entradas
  pinMode(btnUp, INPUT_PULLUP);
  pinMode(btnLeft, INPUT_PULLUP);
  pinMode(btnRight, INPUT_PULLUP);
  pinMode(btnDown, INPUT_PULLUP);
  pinMode(btnFire, INPUT_PULLUP);
  pinMode(bJoy, INPUT_PULLUP);

  applyOutputs();

  // TFT
  tft.init();
  tft.setRotation(3);
  tft.fillScreen(TFT_BLACK);

  spr.setColorDepth(8);
  spr.createSprite(240, 240);

  // Wi-Fi
  setupWifi();

  // MQTT
  client.setServer(MQTT_HOST, MQTT_PORT);
  client.setCallback(mqttCallback);
  client.setBufferSize(1024);

  // I2C / MPU6050
  Wire.begin(I2C_SDA, I2C_SCL);
  if (!mpu.begin()) {
    drawBootMessage("ERRO: MPU6050 nao encontrado");
    while (true) delay(1000);
  }
}

// =========================
// LOOP PRINCIPAL
// =========================
void loop() {
  // Garante Wi-Fi
  if (WiFi.status() != WL_CONNECTED) {
    setupWifi();
  }

  // Garante MQTT
  if (!client.connected()) {
    reconnectMqtt();
  }

  client.loop();
  readButtons();

  sensors_event_t a, g, temp;
  mpu.getEvent(&a, &g, &temp);

  int pX = analogRead(potX);
  int pY = analogRead(potY);

  unsigned long now = millis();

  // Atualiza HUD local
  if (now - lastDisplayMs >= DISPLAY_INTERVAL_MS) {
    lastDisplayMs = now;
    drawMiniDashboard(a.acceleration.x, a.acceleration.y, pX, pY);
  }

  // Publica telemetria para a plataforma
  if (now - lastTelemetryMs >= TELEMETRY_INTERVAL_MS) {
    lastTelemetryMs = now;
    publishTelemetry();
  }

  // Publica heartbeat/status
  if (now - lastStatusMs >= STATUS_INTERVAL_MS) {
    lastStatusMs = now;
    publishStatus(true);
  }
}
