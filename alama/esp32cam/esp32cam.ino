// Alama camera - firmware for an AI-Thinker ESP32-CAM.
// It makes its own Wi-Fi "Alama-Cam" and streams the camera as MJPEG (JPEG pictures one after another).
// Join that Wi-Fi with the PC; the Alama app reads the stream when you tap "ESP cam" on the Live drive page.
//
//   http://192.168.4.1:81/stream    the video       <- in the app: Settings > ESP32-CAM address = 192.168.4.1
//   http://192.168.4.1/capture      one picture
//   http://192.168.4.1/             "OK" + the addresses
//
// Flash it with PlatformIO (see platformio.ini).

#include "esp_camera.h"
#include "esp_http_server.h"
#include <WiFi.h>

const char* WIFI_NAME = "Alama-Cam";        // the ESP's own Wi-Fi: join it with the PC
const char* WIFI_PASSWORD = "alama1234";    // at least 8 characters
const bool UPSIDE_DOWN = false;   // true if the camera is mounted upside down

// AI-Thinker ESP32-CAM camera pins
#define PWDN_GPIO_NUM 32
#define RESET_GPIO_NUM -1
#define XCLK_GPIO_NUM 0
#define SIOD_GPIO_NUM 26
#define SIOC_GPIO_NUM 27
#define Y9_GPIO_NUM 35
#define Y8_GPIO_NUM 34
#define Y7_GPIO_NUM 39
#define Y6_GPIO_NUM 36
#define Y5_GPIO_NUM 21
#define Y4_GPIO_NUM 19
#define Y3_GPIO_NUM 18
#define Y2_GPIO_NUM 5
#define VSYNC_GPIO_NUM 25
#define HREF_GPIO_NUM 23
#define PCLK_GPIO_NUM 22

IPAddress ip;

// /stream: send pictures until the app closes the connection
static esp_err_t stream_handler(httpd_req_t* req) {
  httpd_resp_set_type(req, "multipart/x-mixed-replace;boundary=frame");
  char head[96];
  while (true) {
    camera_fb_t* fb = esp_camera_fb_get();
    if (!fb) return ESP_FAIL;
    int n = snprintf(head, sizeof(head), "\r\n--frame\r\nContent-Type: image/jpeg\r\nContent-Length: %u\r\n\r\n", fb->len);
    esp_err_t res = httpd_resp_send_chunk(req, head, n);
    if (res == ESP_OK) res = httpd_resp_send_chunk(req, (const char*)fb->buf, fb->len);
    esp_camera_fb_return(fb);
    if (res != ESP_OK) return res;
  }
}

// /capture: one JPEG picture
static esp_err_t capture_handler(httpd_req_t* req) {
  camera_fb_t* fb = esp_camera_fb_get();
  if (!fb) return httpd_resp_send_500(req);
  httpd_resp_set_type(req, "image/jpeg");
  esp_err_t res = httpd_resp_send(req, (const char*)fb->buf, fb->len);
  esp_camera_fb_return(fb);
  return res;
}

// /: a short status text
static esp_err_t index_handler(httpd_req_t* req) {
  char text[160];
  snprintf(text, sizeof(text), "Alama camera OK\nvideo:   http://%s:81/stream\npicture: http://%s/capture\n",
           ip.toString().c_str(), ip.toString().c_str());
  httpd_resp_set_type(req, "text/plain");
  return httpd_resp_send(req, text, HTTPD_RESP_USE_STRLEN);
}

void start_servers() {
  httpd_config_t config = HTTPD_DEFAULT_CONFIG();   // port 80: status page + single picture
  httpd_handle_t web = NULL;
  httpd_uri_t index_uri = {"/", HTTP_GET, index_handler, NULL};
  httpd_uri_t capture_uri = {"/capture", HTTP_GET, capture_handler, NULL};
  if (httpd_start(&web, &config) == ESP_OK) {
    httpd_register_uri_handler(web, &index_uri);
    httpd_register_uri_handler(web, &capture_uri);
  }
  config.server_port = 81;                          // port 81: the video, so it never blocks the page above
  config.ctrl_port += 1;
  httpd_handle_t video = NULL;
  httpd_uri_t stream_uri = {"/stream", HTTP_GET, stream_handler, NULL};
  if (httpd_start(&video, &config) == ESP_OK) httpd_register_uri_handler(video, &stream_uri);
}

void setup() {
  Serial.begin(115200);

  camera_config_t c = {};
  c.ledc_channel = LEDC_CHANNEL_0;
  c.ledc_timer = LEDC_TIMER_0;
  c.pin_d0 = Y2_GPIO_NUM; c.pin_d1 = Y3_GPIO_NUM; c.pin_d2 = Y4_GPIO_NUM; c.pin_d3 = Y5_GPIO_NUM;
  c.pin_d4 = Y6_GPIO_NUM; c.pin_d5 = Y7_GPIO_NUM; c.pin_d6 = Y8_GPIO_NUM; c.pin_d7 = Y9_GPIO_NUM;
  c.pin_xclk = XCLK_GPIO_NUM; c.pin_pclk = PCLK_GPIO_NUM; c.pin_vsync = VSYNC_GPIO_NUM; c.pin_href = HREF_GPIO_NUM;
  c.pin_sccb_sda = SIOD_GPIO_NUM; c.pin_sccb_scl = SIOC_GPIO_NUM;
  c.pin_pwdn = PWDN_GPIO_NUM; c.pin_reset = RESET_GPIO_NUM;
  c.xclk_freq_hz = 20000000;
  c.pixel_format = PIXFORMAT_JPEG;
  c.frame_size = psramFound() ? FRAMESIZE_HD : FRAMESIZE_VGA;   // 1280x720 (16:9, like the model's training pictures)
  c.jpeg_quality = 10;                                           // 0-63, lower = better: small signs need a clean picture
  c.fb_count = psramFound() ? 2 : 1;
  c.fb_location = psramFound() ? CAMERA_FB_IN_PSRAM : CAMERA_FB_IN_DRAM;
  c.grab_mode = CAMERA_GRAB_LATEST;                              // always the newest picture
  if (esp_camera_init(&c) != ESP_OK) {
    Serial.println("Camera not found - check the ribbon cable. Restarting in 5 s.");
    delay(5000);
    ESP.restart();
  }
  sensor_t* s = esp_camera_sensor_get();
  s->set_vflip(s, UPSIDE_DOWN);
  s->set_hmirror(s, UPSIDE_DOWN);

  WiFi.mode(WIFI_AP);                                            // its own Wi-Fi: the PC joins it
  WiFi.softAP(WIFI_NAME, WIFI_PASSWORD);
  WiFi.setSleep(false);                                          // no Wi-Fi power saving: smoother video
  ip = WiFi.softAPIP();                                          // always 192.168.4.1
  start_servers();
  Serial.printf("\nAlama camera ready. Join the Wi-Fi \"%s\", then in the app use: %s\n", WIFI_NAME, ip.toString().c_str());
}

void loop() {
  delay(1000);                                                   // the servers run on their own
}
