/*
 * Central IoT para ESP32 e ESP8266: configuração da placa
 * Dostoiewsky Carvalho | DostoLab Tecnologia LTDA | https://dostolab.com.br
 *
 * Copie este arquivo para config.h e preencha com os seus dados.
 * O config.h fica fora do Git. Nunca publique suas senhas.
 */
#pragma once

const char* WIFI_SSID     = "NOME_DO_SEU_WIFI";
const char* WIFI_PASSWORD = "SENHA_DO_SEU_WIFI";

// IP do computador que roda a Central IoT
const char* MQTT_HOST = "IP_DO_SEU_SERVIDOR";
const uint16_t MQTT_PORT = 1884;

// Deixe vazio enquanto o broker estiver sem senha
const char* MQTT_USERNAME = "";
const char* MQTT_PASSWORD = "";
