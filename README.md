# Central IoT para ESP32 e ESP8266

Painel para acompanhar placas ESP32 e ESP8266 ao vivo, com gráficos e comandos por MQTT, rodando no seu próprio servidor.

Material aberto e gratuito para consulta, estudo e download. É a minha forma de retribuir o que aprendi com a comunidade open source.

## O que faz

- **Mostra o estado agora:** cada placa vira um cartão, com online ou offline e as últimas leituras.
- **Desenha gráficos ao vivo:** escolha a métrica e acompanhe sem recarregar a página.
- **Envia comandos:** botões para ligar, desligar e alternar LED, relé, buzzer e outras saídas.
- **Cadastra sozinho:** a placa que publica no padrão de tópicos aparece no painel.
- **Não acumula dados:** guarda só as últimas 24 horas, e você pode mudar esse prazo.

## Como funciona

```text
ESP32 / ESP8266 --> Mosquitto (MQTT) --> FastAPI --> PostgreSQL
                                            |
Navegador <-- Nginx <-- API e WebSocket ----+
```

A telemetria chega ao navegador na hora e vai para o banco em lotes, a cada 5 segundos.

## O que você precisa

- Docker com Docker Compose
- Uma placa com Wi-Fi, ou só o terminal para simular uma

## Como usar

1. Copie a configuração e troque a senha do banco nas duas linhas:

   ```bash
   cp .env.example .env
   ```

2. Suba:

   ```bash
   docker compose up -d --build
   ```

3. Abra http://localhost:8088. Um dispositivo de exemplo já aparece.
4. Simule uma placa:

   ```bash
   docker compose exec mosquitto mosquitto_pub \
     -t "dostolab/minha-placa/telemetry" \
     -m '{"temperature":29.8,"humidity":61.4,"rssi":-58}'
   docker compose exec mosquitto mosquitto_pub \
     -t "dostolab/minha-placa/status" \
     -m '{"online":true,"relay1":false}'
   ```

## Como ligar a sua placa

| Tópico | Quem publica | Exemplo |
| --- | --- | --- |
| `dostolab/<placa>/telemetry` | placa | `{"temperature":25.1,"rssi":-60}` |
| `dostolab/<placa>/status` | placa, com `retain` | `{"online":true,"relay1":false}` |
| `dostolab/<placa>/cmd` | painel | `{"relay1":true}` |

- Números viram gráfico. Campos verdadeiro ou falso que começam com `relay`, `led`, `buzzer`, `switch`, `pump`, `fan` ou `valve` viram botões.
- Use o Last Will do MQTT com `{"online":false}` para o painel saber na hora que a placa caiu.
- O broker atende na porta **1884** do computador.

A pasta [firmware](firmware/dostolab_board_v2) tem um exemplo completo para ESP32, com display, joystick, acelerômetro MPU6050, toque, LED e buzzer. Copie `config.example.h` para `config.h` e preencha a sua rede. Ele usa as bibliotecas PubSubClient, ArduinoJson, Adafruit MPU6050 e TFT_eSPI, e o display é configurado no `User_Setup.h` da TFT_eSPI.

## Segurança

- **O painel não tem login.** Por padrão, só o próprio computador o abre. Para usar na rede de casa, mude `WEB_BIND` para `0.0.0.0` no `.env`.
- **O MQTT vem sem senha** e atende a rede local, para as placas alcançarem.
- Use os dois só em rede privada, nunca direto na internet: quem chega ao painel ou ao broker aciona as suas saídas.

### Senha no MQTT

1. Crie o usuário e digite a senha:

   ```bash
   docker run --rm -it -v "$PWD/mosquitto:/m" eclipse-mosquitto:2 mosquitto_passwd -c /m/senhas placa
   sudo chown 1883:1883 mosquitto/senhas
   ```

2. Em `mosquitto/mosquitto.conf`, troque `allow_anonymous true` pelas duas linhas indicadas no fim do arquivo.
3. Preencha `MQTT_USERNAME` e `MQTT_PASSWORD` no `.env` e no `config.h` da placa.
4. Rode `docker compose up -d --force-recreate`.

## Licença

MIT. Veja o arquivo [LICENSE](LICENSE). Mosquitto, PostgreSQL, Nginx e as bibliotecas do firmware são baixados à parte e têm as próprias licenças.

---

**Dostoiewsky Carvalho** | [DostoLab Tecnologia LTDA](https://dostolab.com.br)
