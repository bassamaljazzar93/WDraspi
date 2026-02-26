/**
 * ═══════════════════════════════════════════════════════
 *  WDraspi v2 — ESP32-S3 AI Camera Firmware
 *  IP Camera with MJPEG streaming for face recognition
 * ═══════════════════════════════════════════════════════
 *
 *  Endpoints:
 *    GET  http://<IP>/stream   → MJPEG live stream
 *    GET  http://<IP>/capture  → Single JPEG frame
 *    GET  http://<IP>/status   → JSON status
 *    GET  http://<IP>/control?var=<VAR>&val=<VAL> → Camera settings
 *
 *  Control variables:
 *    framesize  : 5=SVGA(800x600), 6=XGA, 8=FHD
 *    quality    : 0-63  (lower = better quality)
 *    brightness : -2 to 2
 *    contrast   : -2 to 2
 *    saturation : -2 to 2
 *    hmirror    : 0/1
 *    vflip      : 0/1
 *
 *  Supported boards — uncomment ONE below:
 *    BOARD_AI_THINKER_S3  → AI-Thinker ESP32-S3-CAM (most common)
 *    BOARD_ESP32S3_EYE    → Espressif ESP32-S3-EYE
 *    BOARD_XIAO_S3        → Seeed Studio XIAO ESP32S3 Sense
 *    BOARD_FREENOVE_S3    → Freenove ESP32-S3-WROOM CAM
 *
 *  Requirements (Arduino IDE):
 *    Board: "ESP32S3 Dev Module"
 *    PSRAM: "OPI PSRAM"
 *    Flash: "16MB (128Mb)"
 *    Partition: "Huge APP (3MB No OTA/1MB SPIFFS)"
 *    Library: "esp32" by Espressif v2.0.11+
 * ═══════════════════════════════════════════════════════
 */

#include "esp_camera.h"
#include <WiFi.h>
#include "esp_http_server.h"
#include "esp_timer.h"
#include "img_converters.h"
#include "Arduino.h"

// ── WiFi Configuration ────────────────────────────────────
#define WIFI_SSID  "Bassam2"   // ← Change this
#define WIFI_PASS  "123456789"   // ← Change this

// ── Board Selection ───────────────────────────────────────
// Uncomment ONE of the following:
#define BOARD_DFR1154           // ✅ DFRobot ESP32-S3 AI Camera (DFR1154)
// #define BOARD_AI_THINKER_S3
// #define BOARD_ESP32S3_EYE
// #define BOARD_XIAO_S3
// #define BOARD_FREENOVE_S3

// ── Stream Settings ───────────────────────────────────────
#define CAM_QUALITY   10    // JPEG quality (0-63, lower = better)
#define CAM_FPS       15    // Target FPS

// ═══════════════════════════════════════════════════════
//  Camera Pin Definitions
// ═══════════════════════════════════════════════════════

// ── DFRobot DFR1154 — Pins from official examples ────────
#if defined(BOARD_DFR1154)
  // Source: DFRobot official examples (5_3.ino, edge_camera.ino, etc.)
  #define PWDN_GPIO_NUM     -1
  #define RESET_GPIO_NUM    -1
  #define XCLK_GPIO_NUM      5
  #define SIOD_GPIO_NUM      8   // I2C SDA
  #define SIOC_GPIO_NUM      9   // I2C SCL
  #define Y9_GPIO_NUM        4
  #define Y8_GPIO_NUM        6
  #define Y7_GPIO_NUM        7
  #define Y6_GPIO_NUM       14
  #define Y5_GPIO_NUM       17
  #define Y4_GPIO_NUM       21
  #define Y3_GPIO_NUM       18
  #define Y2_GPIO_NUM       16
  #define VSYNC_GPIO_NUM     1
  #define HREF_GPIO_NUM      2
  #define PCLK_GPIO_NUM     15
  #define LED_GPIO_NUM      47   // Flash LED (GPIO 47 on DFR1154)

#elif defined(BOARD_AI_THINKER_S3)
  #define PWDN_GPIO_NUM     -1
  #define RESET_GPIO_NUM    -1
  #define XCLK_GPIO_NUM     15
  #define SIOD_GPIO_NUM      4
  #define SIOC_GPIO_NUM      5
  #define Y9_GPIO_NUM       16
  #define Y8_GPIO_NUM       17
  #define Y7_GPIO_NUM       18
  #define Y6_GPIO_NUM       12
  #define Y5_GPIO_NUM       10
  #define Y4_GPIO_NUM        8
  #define Y3_GPIO_NUM        9
  #define Y2_GPIO_NUM       11
  #define VSYNC_GPIO_NUM     6
  #define HREF_GPIO_NUM      7
  #define PCLK_GPIO_NUM     13
  #define LED_GPIO_NUM      48  // Flash LED (optional)

#elif defined(BOARD_ESP32S3_EYE)
  #define PWDN_GPIO_NUM     -1
  #define RESET_GPIO_NUM    -1
  #define XCLK_GPIO_NUM     15
  #define SIOD_GPIO_NUM      4
  #define SIOC_GPIO_NUM      5
  #define Y9_GPIO_NUM       16
  #define Y8_GPIO_NUM       17
  #define Y7_GPIO_NUM       18
  #define Y6_GPIO_NUM       12
  #define Y5_GPIO_NUM       10
  #define Y4_GPIO_NUM        8
  #define Y3_GPIO_NUM        9
  #define Y2_GPIO_NUM       11
  #define VSYNC_GPIO_NUM     6
  #define HREF_GPIO_NUM      7
  #define PCLK_GPIO_NUM     13
  #define LED_GPIO_NUM      -1

#elif defined(BOARD_XIAO_S3)
  #define PWDN_GPIO_NUM     -1
  #define RESET_GPIO_NUM    -1
  #define XCLK_GPIO_NUM     10
  #define SIOD_GPIO_NUM     40
  #define SIOC_GPIO_NUM     39
  #define Y9_GPIO_NUM       48
  #define Y8_GPIO_NUM       11
  #define Y7_GPIO_NUM       12
  #define Y6_GPIO_NUM       14
  #define Y5_GPIO_NUM       16
  #define Y4_GPIO_NUM       18
  #define Y3_GPIO_NUM       17
  #define Y2_GPIO_NUM       15
  #define VSYNC_GPIO_NUM    38
  #define HREF_GPIO_NUM     47
  #define PCLK_GPIO_NUM     13
  #define LED_GPIO_NUM      -1

#elif defined(BOARD_FREENOVE_S3)
  #define PWDN_GPIO_NUM     -1
  #define RESET_GPIO_NUM    -1
  #define XCLK_GPIO_NUM     15
  #define SIOD_GPIO_NUM      4
  #define SIOC_GPIO_NUM      5
  #define Y9_GPIO_NUM       16
  #define Y8_GPIO_NUM       17
  #define Y7_GPIO_NUM       18
  #define Y6_GPIO_NUM       12
  #define Y5_GPIO_NUM       10
  #define Y4_GPIO_NUM        8
  #define Y3_GPIO_NUM        9
  #define Y2_GPIO_NUM       11
  #define VSYNC_GPIO_NUM     6
  #define HREF_GPIO_NUM      7
  #define PCLK_GPIO_NUM     13
  #define LED_GPIO_NUM      48

#else
  #error "No board selected! Uncomment one BOARD_xxx define above."
#endif

// ═══════════════════════════════════════════════════════
//  MJPEG Stream Constants
// ═══════════════════════════════════════════════════════

#define STREAM_BOUNDARY  "wdraspi_boundary"
static const char* STREAM_CONTENT_TYPE =
    "multipart/x-mixed-replace;boundary=" STREAM_BOUNDARY;
static const char* STREAM_BOUNDARY_STR =
    "\r\n--" STREAM_BOUNDARY "\r\n";
static const char* STREAM_PART_FMT =
    "Content-Type: image/jpeg\r\nContent-Length: %u\r\nX-Timestamp: %lu.%06lu\r\n\r\n";

httpd_handle_t camera_httpd = NULL;

// ═══════════════════════════════════════════════════════
//  HTTP Handlers
// ═══════════════════════════════════════════════════════

// ── MJPEG Stream (matches DFR1154 official example pattern) ──
static esp_err_t stream_handler(httpd_req_t *req) {
    camera_fb_t *fb      = NULL;
    uint8_t     *jpg_buf = NULL;
    size_t       jpg_len = 0;
    char         part_hdr[128];
    esp_err_t    res     = ESP_OK;
    size_t       hlen    = 0;

    res = httpd_resp_set_type(req, STREAM_CONTENT_TYPE);
    if (res != ESP_OK) return res;

    httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");
    httpd_resp_set_hdr(req, "X-Framerate", "15");

    while (true) {
        fb = esp_camera_fb_get();
        if (!fb) {
            Serial.println("Frame capture failed");
            res = ESP_FAIL;
            break;
        }

        if (fb->format != PIXFORMAT_JPEG) {
            bool ok = frame2jpg(fb, 80, &jpg_buf, &jpg_len);
            esp_camera_fb_return(fb);
            fb = NULL;
            if (!ok) {
                Serial.println("JPEG conversion failed");
                res = ESP_FAIL;
                break;
            }
        } else {
            jpg_len = fb->len;
            jpg_buf = fb->buf;
        }

        // Timestamp: sec.usec (same format as official example)
        int64_t ts = esp_timer_get_time();
        hlen = snprintf(part_hdr, sizeof(part_hdr), STREAM_PART_FMT,
                        (uint32_t)jpg_len,
                        (unsigned long)(ts / 1000000),
                        (unsigned long)(ts % 1000000));

        if (res == ESP_OK)
            res = httpd_resp_send_chunk(req, STREAM_BOUNDARY_STR, strlen(STREAM_BOUNDARY_STR));
        if (res == ESP_OK)
            res = httpd_resp_send_chunk(req, part_hdr, hlen);
        if (res == ESP_OK)
            res = httpd_resp_send_chunk(req, (const char*)jpg_buf, jpg_len);

        // Release frame
        if (fb) { esp_camera_fb_return(fb); fb = NULL; }
        else if (jpg_buf) { free(jpg_buf); jpg_buf = NULL; }

        if (res != ESP_OK) break;
        // No artificial delay — stream as fast as the sensor delivers
    }

    return res;
}

// ── Single Capture ────────────────────────────────────────
static esp_err_t capture_handler(httpd_req_t *req) {
    camera_fb_t *fb  = esp_camera_fb_get();
    if (!fb) {
        httpd_resp_send_500(req);
        return ESP_FAIL;
    }

    httpd_resp_set_type(req, "image/jpeg");
    httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");
    httpd_resp_set_hdr(req, "Content-Disposition", "inline; filename=capture.jpg");

    esp_err_t res;
    if (fb->format == PIXFORMAT_JPEG) {
        res = httpd_resp_send(req, (const char*)fb->buf, fb->len);
    } else {
        uint8_t *jpg_buf = NULL;
        size_t   jpg_len = 0;
        if (frame2jpg(fb, CAM_QUALITY, &jpg_buf, &jpg_len)) {
            res = httpd_resp_send(req, (const char*)jpg_buf, jpg_len);
            free(jpg_buf);
        } else {
            httpd_resp_send_500(req);
            res = ESP_FAIL;
        }
    }
    esp_camera_fb_return(fb);
    return res;
}

// ── Status ────────────────────────────────────────────────
static esp_err_t status_handler(httpd_req_t *req) {
    sensor_t *s = esp_camera_sensor_get();
    char json[320];
    snprintf(json, sizeof(json),
        "{"
        "\"ready\":true,"
        "\"ip\":\"%s\","
        "\"rssi\":%d,"
        "\"fps\":%d,"
        "\"quality\":%d,"
        "\"framesize\":%d,"
        "\"brightness\":%d,"
        "\"contrast\":%d,"
        "\"saturation\":%d,"
        "\"hmirror\":%d,"
        "\"vflip\":%d,"
        "\"psram\":%s"
        "}",
        WiFi.localIP().toString().c_str(),
        WiFi.RSSI(),
        CAM_FPS,
        s->status.quality,
        s->status.framesize,
        s->status.brightness,
        s->status.contrast,
        s->status.saturation,
        s->status.hmirror,
        s->status.vflip,
        psramFound() ? "true" : "false"
    );
    httpd_resp_set_type(req, "application/json");
    httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");
    return httpd_resp_send(req, json, strlen(json));
}

// ── Camera Control ────────────────────────────────────────
static esp_err_t control_handler(httpd_req_t *req) {
    char  buf[128], var[32], val[16];
    if (httpd_req_get_url_query_str(req, buf, sizeof(buf)) == ESP_OK &&
        httpd_query_key_value(buf, "var", var, sizeof(var)) == ESP_OK &&
        httpd_query_key_value(buf, "val", val, sizeof(val)) == ESP_OK) {

        sensor_t *s = esp_camera_sensor_get();
        int v = atoi(val);

        if      (!strcmp(var, "framesize"))   s->set_framesize(s, (framesize_t)v);
        else if (!strcmp(var, "quality"))     s->set_quality(s, v);
        else if (!strcmp(var, "brightness"))  s->set_brightness(s, v);
        else if (!strcmp(var, "contrast"))    s->set_contrast(s, v);
        else if (!strcmp(var, "saturation"))  s->set_saturation(s, v);
        else if (!strcmp(var, "hmirror"))     s->set_hmirror(s, v);
        else if (!strcmp(var, "vflip"))       s->set_vflip(s, v);
        else if (!strcmp(var, "awb"))         s->set_whitebal(s, v);
        else if (!strcmp(var, "awb_gain"))    s->set_awb_gain(s, v);
        else if (!strcmp(var, "aec"))         s->set_exposure_ctrl(s, v);
        else if (!strcmp(var, "aec2"))        s->set_aec2(s, v);
        else if (!strcmp(var, "ae_level"))    s->set_ae_level(s, v);
        else if (!strcmp(var, "aec_value"))   s->set_aec_value(s, v);
        else if (!strcmp(var, "agc"))         s->set_gain_ctrl(s, v);
        else if (!strcmp(var, "agc_gain"))    s->set_agc_gain(s, v);
        else if (!strcmp(var, "denoise"))     s->set_denoise(s, v);
#if defined(LED_GPIO_NUM) && LED_GPIO_NUM != -1
        else if (!strcmp(var, "led"))         digitalWrite(LED_GPIO_NUM, v ? HIGH : LOW);
#endif
    }
    httpd_resp_set_type(req, "application/json");
    httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");
    return httpd_resp_send(req, "{\"ok\":true}", 10);
}

// ═══════════════════════════════════════════════════════
//  Start HTTP Server
// ═══════════════════════════════════════════════════════

void startCameraServer() {
    httpd_config_t cfg = HTTPD_DEFAULT_CONFIG();
    cfg.max_uri_handlers = 8;
    cfg.stack_size       = 8192;      // Enough for stream handler
    cfg.server_port      = 80;
    cfg.lru_purge_enable = true;      // Drop idle connections when needed
    cfg.max_open_sockets = 7;

    httpd_uri_t uris[] = {
        { .uri = "/stream",  .method = HTTP_GET, .handler = stream_handler,  .user_ctx = NULL },
        { .uri = "/capture", .method = HTTP_GET, .handler = capture_handler, .user_ctx = NULL },
        { .uri = "/status",  .method = HTTP_GET, .handler = status_handler,  .user_ctx = NULL },
        { .uri = "/control", .method = HTTP_GET, .handler = control_handler, .user_ctx = NULL },
    };

    if (httpd_start(&camera_httpd, &cfg) == ESP_OK) {
        for (auto &u : uris)
            httpd_register_uri_handler(camera_httpd, &u);
        Serial.println("HTTP server started on port 80");
    } else {
        Serial.println("HTTP server FAILED!");
    }
}

// ═══════════════════════════════════════════════════════
//  Setup
// ═══════════════════════════════════════════════════════

void setup() {
    Serial.begin(115200);
    Serial.println("\n\nWDraspi v2 — ESP32-S3 AI Camera booting...");

#if defined(LED_GPIO_NUM) && LED_GPIO_NUM != -1
    pinMode(LED_GPIO_NUM, OUTPUT);
    digitalWrite(LED_GPIO_NUM, LOW);
#endif

    // Camera config
    camera_config_t config;
    config.ledc_channel  = LEDC_CHANNEL_0;
    config.ledc_timer    = LEDC_TIMER_0;
    config.pin_d0        = Y2_GPIO_NUM;
    config.pin_d1        = Y3_GPIO_NUM;
    config.pin_d2        = Y4_GPIO_NUM;
    config.pin_d3        = Y5_GPIO_NUM;
    config.pin_d4        = Y6_GPIO_NUM;
    config.pin_d5        = Y7_GPIO_NUM;
    config.pin_d6        = Y8_GPIO_NUM;
    config.pin_d7        = Y9_GPIO_NUM;
    config.pin_xclk      = XCLK_GPIO_NUM;
    config.pin_pclk      = PCLK_GPIO_NUM;
    config.pin_vsync     = VSYNC_GPIO_NUM;
    config.pin_href      = HREF_GPIO_NUM;
    config.pin_sccb_sda  = SIOD_GPIO_NUM;
    config.pin_sccb_scl  = SIOC_GPIO_NUM;
    config.pin_pwdn      = PWDN_GPIO_NUM;
    config.pin_reset     = RESET_GPIO_NUM;
    config.xclk_freq_hz  = 20000000;
    config.pixel_format  = PIXFORMAT_JPEG;
    config.fb_location   = CAMERA_FB_IN_PSRAM;
    config.jpeg_quality  = CAM_QUALITY;

    if (psramFound()) {
        config.frame_size = FRAMESIZE_VGA;    // 640×480 — reliable for streaming + face recog
        config.grab_mode  = CAMERA_GRAB_LATEST;  // Always latest frame (matches official example)
        config.fb_count   = 2;
        Serial.println("PSRAM found — using VGA (640x480) GRAB_LATEST");
    } else {
        config.frame_size   = FRAMESIZE_QVGA;  // 320×240 — fallback
        config.grab_mode    = CAMERA_GRAB_WHEN_EMPTY;
        config.fb_count     = 1;
        config.jpeg_quality = 12;
        config.fb_location  = CAMERA_FB_IN_DRAM;
        Serial.println("No PSRAM — using QVGA (320x240)");
    }

    esp_err_t err = esp_camera_init(&config);
    if (err != ESP_OK) {
        Serial.printf("Camera init FAILED: 0x%x — restarting\n", err);
        delay(2000);
        ESP.restart();
    }
    Serial.println("Camera initialized OK");

    // Sensor tuning for face recognition
    sensor_t *s = esp_camera_sensor_get();
    s->set_brightness(s,  0);
    s->set_contrast(s,    0);
    s->set_saturation(s,  0);
    s->set_sharpness(s,   0);
    s->set_denoise(s,     1);
    s->set_gainceiling(s, (gainceiling_t)6);
    s->set_bpc(s,  0);
    s->set_wpc(s,  1);
    s->set_raw_gma(s, 1);
    s->set_lenc(s, 1);
    s->set_hmirror(s, 0);
    s->set_vflip(s,   0);
    s->set_awb_gain(s, 1);
    s->set_agc_gain(s, 0);
    s->set_aec_value(s, 300);
    s->set_ae_level(s, 0);
    s->set_aec2(s,  0);
    s->set_dcw(s,   1);
    s->set_colorbar(s, 0);
    s->set_whitebal(s, 1);
    s->set_exposure_ctrl(s, 1);
    s->set_gain_ctrl(s, 1);

    // Connect WiFi
    WiFi.mode(WIFI_STA);
    WiFi.setSleep(false);        // Disable power-saving for faster response
    WiFi.begin(WIFI_SSID, WIFI_PASS);
    Serial.printf("Connecting to \"%s\"", WIFI_SSID);
    for (int i = 0; i < 40 && WiFi.status() != WL_CONNECTED; i++) {
        delay(250);
        Serial.print(".");
    }
    if (WiFi.status() != WL_CONNECTED) {
        Serial.printf("\nWiFi FAILED (status=%d) — restarting\n", WiFi.status());
        delay(1000);
        ESP.restart();
    }
    Serial.printf("\nWiFi connected! IP=%s RSSI=%d dBm\n",
                  WiFi.localIP().toString().c_str(), WiFi.RSSI());

    startCameraServer();

    Serial.println("\n================================================");
    Serial.println("  WDraspi v2 — ESP32-S3 AI Camera ONLINE");
    Serial.println("================================================");
    Serial.printf("  IP:      %s\n",              WiFi.localIP().toString().c_str());
    Serial.printf("  RSSI:    %d dBm\n",           WiFi.RSSI());
    Serial.printf("  Stream:  http://%s/stream\n",  WiFi.localIP().toString().c_str());
    Serial.printf("  Capture: http://%s/capture\n", WiFi.localIP().toString().c_str());
    Serial.printf("  Status:  http://%s/status\n",  WiFi.localIP().toString().c_str());
    Serial.println("================================================");
    Serial.println("Test: open /capture in browser first!");
    Serial.printf("main.py: ESP32_CAM_URL = \"http://%s/stream\"\n",
                  WiFi.localIP().toString().c_str());
}

// ═══════════════════════════════════════════════════════
//  Loop — WiFi watchdog only
// ═══════════════════════════════════════════════════════

void loop() {
    if (WiFi.status() != WL_CONNECTED) {
        Serial.println("WiFi lost — reconnecting...");
        WiFi.reconnect();
        for (int i = 0; i < 20 && WiFi.status() != WL_CONNECTED; i++)
            delay(500);
        if (WiFi.status() == WL_CONNECTED)
            Serial.printf("WiFi back: %s\n", WiFi.localIP().toString().c_str());
    }
    delay(5000);
}
