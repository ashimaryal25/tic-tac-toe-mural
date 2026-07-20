#include "begindrawingphase.h"
#include "LittleFS.h"
#include <stdexcept>
BeginDrawingPhase::BeginDrawingPhase(PhaseManager* manager, Runner* runner, AsyncWebServer* server) {
    this->manager = manager;
    this->runner = runner;
    this->server = server;
}

void BeginDrawingPhase::run(AsyncWebServerRequest *request) {
    if (!runner->canAcceptBatch()) {
        request->send(400, "text/plain", "Runner is not ready for a new batch");
        return;
    }
    try {
        runner->start();
        request->send(200, "text/plain", "OK");
    } catch (const std::exception& e) {
        request->send(400, "text/plain", e.what());
    }
}

void BeginDrawingPhase::handleUpload(AsyncWebServerRequest *request, String filename, size_t index, uint8_t *data, size_t len, bool final) {
    if (!runner->canAcceptBatch()) {
        return;
    }

    if (!index) {
        if (LittleFS.exists("/commands.tmp")) {
            LittleFS.remove("/commands.tmp");
        }

        Serial.printf("%d bytes total, %d bytes free\n",  LittleFS.totalBytes(), LittleFS.totalBytes() - LittleFS.usedBytes());
        Serial.printf("Upload size: %d bytes\n", request->contentLength());

        if (LittleFS.totalBytes() -  LittleFS.usedBytes() < request->contentLength()) {
            Serial.println("Not enough space on LittleFS");
            return;
        }

        request->_tempFile = LittleFS.open("/commands.tmp", "w");
        Serial.println("Upload started in BeginDrawingPhase");
    }

    if (len && request->_tempFile) {
        request->_tempFile.write(data, len);
    }

    if (final && request->_tempFile) {
        request->_tempFile.close();
        Serial.println("Upload finished in BeginDrawingPhase");
    }
}

void BeginDrawingPhase::doneWithPhase(AsyncWebServerRequest *request) {
    manager->reset();
    manager->respondWithState(request);
}

const char* BeginDrawingPhase::getName() {
    return "BeginDrawing";
}
