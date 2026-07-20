#include <Arduino.h>
#include <WiFiManager.h>
#include <AsyncTCP.h>
#include <ESPAsyncWebServer.h>
#include <FS.h>
#include <LittleFS.h>
#include <Wire.h>
#include <ESPmDNS.h>
#include "movement.h"
#include "runner.h"
#include "pen.h"
#include "display.h"
#include "phases/phasemanager.h"

AsyncWebServer server(80);

Movement *movement;
Runner *runner;
Pen *pen;
Display *display;

PhaseManager* phaseManager;

void notFound(AsyncWebServerRequest *request)
{
    request->send(404, "text/plain", "Not found");
}

void handleUpload(AsyncWebServerRequest *request, String filename, size_t index, uint8_t *data, size_t len, bool final) {
    phaseManager->getCurrentPhase()->handleUpload(request, filename, index, data, len, final);
}

void handleGetState(AsyncWebServerRequest *request) {
    phaseManager->respondWithState(request);
}

bool isNumber(String value) {
    value.trim();
    if (value.length() == 0) return false;

    int start = 0;
    if (value.charAt(0) == '-') start = 1;
    bool sawDigit = false;
    bool sawDot = false;

    for (int i = start; i < value.length(); i++) {
        char c = value.charAt(i);
        if (c >= '0' && c <= '9') {
            sawDigit = true;
        } else if (c == '.' && !sawDot) {
            sawDot = true;
        } else {
            return false;
        }
    }

    return sawDigit;
}

std::vector<const char *> menu = {"wifi", "sep"};
void setup()
{
    delay(10);
    Serial.begin(9600);

    if (!LittleFS.begin(true)) {
        Serial.println("An Error has occurred while mounting LittleFS");
        return;
    }

    display = new Display();
    Serial.println("Initialized display");

    // initialize movement right away or the motors can start creeping due to floating output
    movement = new Movement(display);
    Serial.println("Initialized steppers");

    bool resetAfterConnect = false;
    std::function<void()> serverCallback = [&] () {
        resetAfterConnect = true;
    };
    
    WiFiManager wifiManager;
    
    wifiManager.setConnectTimeout(20);
    wifiManager.setTitle("Connect to WiFi");
    wifiManager.setMenu(menu);
    wifiManager.setWebServerCallback(serverCallback);
    wifiManager.autoConnect("Mural");

    if (resetAfterConnect) {
        Serial.println("Connected to WiFi through captive portal, restarting...");
        ESP.restart();
    }
    
    Serial.println("Connected to wifi");

    MDNS.begin("mural");

    Serial.println("Started mDNS for mural");

    pen = new Pen();
    Serial.println("Initialized servo");

    runner = new Runner(movement, pen, display);
    Serial.println("Initialized runner");

    server.serveStatic("/", LittleFS, "/www/").setDefaultFile("index.html").setCacheControl("no-cache");

    server.on("/command", HTTP_POST, [](AsyncWebServerRequest *request)
              { phaseManager->getCurrentPhase()->handleCommand(request); });

    server.on("/setTopDistance", HTTP_POST, [](AsyncWebServerRequest *request)
              { phaseManager->getCurrentPhase()->setTopDistance(request); });

    server.on("/extendToHome", HTTP_POST, [](AsyncWebServerRequest *request)
              { phaseManager->getCurrentPhase()->extendToHome(request); });

    server.on("/setServo", HTTP_POST, [](AsyncWebServerRequest *request)
              { phaseManager->getCurrentPhase()->setServo(request); });

    server.on("/setPenDistance", HTTP_POST, [](AsyncWebServerRequest *request)
              { phaseManager->getCurrentPhase()->setPenDistance(request); });

    server.on("/estepsCalibration", HTTP_POST, [](AsyncWebServerRequest *request)
              { phaseManager->getCurrentPhase()->estepsCalibration(request); });

    server.on("/doneWithPhase", HTTP_POST, [](AsyncWebServerRequest *request)
              { phaseManager->getCurrentPhase()->doneWithPhase(request); });

    server.on("/run", HTTP_POST, [](AsyncWebServerRequest *request)
              { phaseManager->getCurrentPhase()->run(request); });

    server.on("/stop", HTTP_POST, [](AsyncWebServerRequest *request) {
        runner->requestStop();
        phaseManager->respondWithState(request);
    });

    server.on("/resume", HTTP_POST, [](AsyncWebServerRequest *request)
              { phaseManager->getCurrentPhase()->resumeTopDistance(request); });

    server.on("/getState", HTTP_GET, [](AsyncWebServerRequest *request)
              { handleGetState(request); });

    server.on(
        "/uploadCommands", HTTP_POST,
        [](AsyncWebServerRequest *request) {
            if (!LittleFS.exists("/commands.tmp")) {
                handleGetState(request);
                return;
            }

            if (!runner->canAcceptBatch()) {
                LittleFS.remove("/commands.tmp");
                request->send(400, "text/plain", "Runner is not ready for a new batch");
                return;
            }
            File f = LittleFS.open("/commands.tmp", "r");
            if (!f) {
                LittleFS.remove("/commands.tmp");
                request->send(400, "text/plain", "Upload failed");
                return;
            }
            bool valid = true;
            int lines = 0;
            String line1 = f.readStringUntil('\n');
            line1.trim();
            double d_val = 0;
            if (line1.length() == 0 || line1.charAt(0) != 'd') {
                valid = false;
            } else {
                String numStr = line1.substring(1);
                if (!isNumber(numStr)) valid = false;
                else {
                    d_val = numStr.toDouble();
                    if (d_val <= 0) valid = false;
                }
            }
            double h_val = 0;
            if (valid) {
                String line2 = f.readStringUntil('\n');
                line2.trim();
                if (line2.length() == 0 || line2.charAt(0) != 'h') {
                    valid = false;
                } else {
                    String numStr = line2.substring(1);
                    if (!isNumber(numStr)) valid = false;
                    else {
                        h_val = numStr.toDouble();
                        if (h_val <= 0) valid = false;
                    }
                }
                lines += 2;
            }
            double maxWidth = movement->getWidth();

            while (f.available() && valid) {
                String l = f.readStringUntil('\n');
                l.trim();
                if (l.length() > 0) {
                    lines++;
                    if (lines > 1000) {
                        Serial.println("Validation failed: too many lines");
                        valid = false;
                        break;
                    }
                    if (l == "p0" || l == "p1") continue;
                    int space = l.indexOf(' ');
                    if (space == -1) {
                        Serial.println("Validation failed: missing space in coord");
                        valid = false;
                        break;
                    }
                    String xStr = l.substring(0, space);
                    String yStr = l.substring(space + 1);
                    if (!isNumber(xStr) || !isNumber(yStr)) {
                        Serial.println("Validation failed: bad numbers");
                        valid = false;
                        break;
                    }
                    double x = xStr.toDouble();
                    double y = yStr.toDouble();
                    if (x < 0 || y < 0) {
                        Serial.println("Validation failed: negative coords");
                        valid = false;
                        break;
                    }
                    if (y > h_val) {
                        Serial.println("Validation failed: y > h");
                        valid = false;
                        break;
                    }
                    if (maxWidth > 0 && x > maxWidth) {
                        Serial.println("Validation failed: x > width");
                        valid = false;
                        break;
                    }
                }
            }
            f.close();
            if (valid) {
                if (LittleFS.exists("/commands")) LittleFS.remove("/commands");
                LittleFS.rename("/commands.tmp", "/commands");
                handleGetState(request);
            } else {
                LittleFS.remove("/commands.tmp");
                request->send(400, "text/plain", "Invalid command file");
            }
        }, 
        handleUpload
    );

    server.on(
        "/downloadCommands", HTTP_GET,
        [](AsyncWebServerRequest *request) {
            request->send(LittleFS, "/commands", "text/plain");
        }
    );

    server.onNotFound(notFound);

    Serial.println("Finished setting up the server");

    phaseManager = new PhaseManager(movement, pen, runner, &server);

    server.begin();
    Serial.println("Server started");

    display->displayHomeScreen("http://" + WiFi.localIP().toString(), "or", "http://mural.local");
    
}

void loop()
{
    movement->runSteppers();
    runner->run();
    phaseManager->getCurrentPhase()->loopPhase();

    // Long command batches (for example the end-of-game vector text) can
    // keep this high-frequency motion loop continuously runnable. Give the
    // ESP background/idle tasks a bounded opportunity to service watchdog
    // and network work without materially changing step timing.
    static unsigned long lastCooperativeYieldMs = 0;
    const unsigned long nowMs = millis();
    if (nowMs - lastCooperativeYieldMs >= 250) {
        delay(1);
        lastCooperativeYieldMs = nowMs;
    }
}
