#include "settopdistancephase.h"
#include "commandhandlingphase.h"
#include <cmath>
#include <cstdlib>

static bool parseBoundedWholeNumber(
    const AsyncWebParameter* parameter,
    int minimum,
    int maximum,
    int& result
) {
    if (parameter == nullptr) {
        return false;
    }

    String value = parameter->value();
    value.trim();
    if (value.length() == 0) {
        return false;
    }

    char* end = nullptr;
    double parsed = strtod(value.c_str(), &end);
    if (end == value.c_str() || *end != '\0' || !std::isfinite(parsed)) {
        return false;
    }

    double rounded = std::round(parsed);
    if (std::abs(parsed - rounded) > 0.0001 || rounded < minimum || rounded > maximum) {
        return false;
    }

    result = int(rounded);
    return true;
}
SetTopDistancePhase::SetTopDistancePhase(PhaseManager* manager, Movement* movement, Pen* pen) : CommandHandlingPhase(movement) {
    this->manager = manager;
    this->movement = movement;
    this->pen = pen;
}

void SetTopDistancePhase::setTopDistance(AsyncWebServerRequest *request) {
    const AsyncWebParameter* p = request->getParam(0);
    int distance = p->value().toInt();
    Serial.println("Setting distance");
    movement->setTopDistance(distance);
    manager->setPhase(PhaseManager::SvgSelect);
    manager->respondWithState(request);
}

void SetTopDistancePhase::setServo(AsyncWebServerRequest *request) {
    const AsyncWebParameter* p = request->getParam(0);
    int angle = p->value().toInt();
    pen->setRawValue(angle);
    request->send(200, "text/plain", "OK"); 
}

void SetTopDistancePhase::estepsCalibration(AsyncWebServerRequest* request) {
    Serial.println("Extending 1000mm");
    movement->extend1000mm();
    request->send(200, "text/plain", "OK");
}

void SetTopDistancePhase::resumeTopDistance(AsyncWebServerRequest* request) {
    const AsyncWebParameter* distanceParam = request->getParam("distance", true);
    const AsyncWebParameter* angleParam = request->getParam("angle", true);
    const AsyncWebParameter* xParam = request->getParam("x", true);
    const AsyncWebParameter* yParam = request->getParam("y", true);
    int distance = 0;
    int angle = 0;
    if (!parseBoundedWholeNumber(distanceParam, 100, 10000, distance)) {
        request->send(400, "text/plain", "distance must be a whole number from 100 to 10000 mm");
        return;
    }
    if (!parseBoundedWholeNumber(angleParam, 0, 90, angle)) {
        request->send(400, "text/plain", "angle must be a whole number from 0 to 90 degrees");
        return;
    }

    const bool hasX = xParam != nullptr;
    const bool hasY = yParam != nullptr;
    if (hasX != hasY) {
        request->send(400, "text/plain", "x and y must be supplied together");
        return;
    }

    Serial.println("Resuming from already homed distance");
    try {
        if (hasX) {
            int currentX = 0;
            int currentY = 0;
            if (!parseBoundedWholeNumber(xParam, 0, 10000, currentX) ||
                !parseBoundedWholeNumber(yParam, 0, 10000, currentY)) {
                request->send(400, "text/plain", "x and y must be whole millimeter coordinates from 0 to 10000");
                return;
            }
            movement->resumeTopDistance(distance, currentX, currentY);
        } else {
            movement->resumeTopDistance(distance);
        }
    } catch (const std::invalid_argument&) {
        request->send(400, "text/plain", "resume coordinates are outside the configured drawing area");
        return;
    }
    pen->setPenDistance(angle);
    pen->slowUp();
    manager->setPhase(PhaseManager::BeginDrawing);
    manager->respondWithState(request);
}

const char* SetTopDistancePhase::getName() {
    return "SetTopDistance";
}
