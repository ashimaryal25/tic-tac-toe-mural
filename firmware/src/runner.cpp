#include "runner.h"
#include "tasks/movementtask.h"
#include "tasks/interpolatingmovementtask.h"
#include "tasks/pentask.h"
#include "pen.h"
#include "display.h"
#include "LittleFS.h"
using namespace std;

Runner::Runner(Movement *movement, Pen *pen, Display *display) {
    stopped = true;
    progress = 0;
    runId = 0;
    currentTask = NULL;
    finishingSequence[0] = NULL;
    runState = Idle;
    stopRequested = false;
    this->movement = movement;
    this->pen = pen;
    this->display = display;
}

const char* Runner::getRunStatus() {
    if (stopRequested) {
        return "stopping";
    }
    switch (runState) {
        case Idle: return "idle";
        case Running: return "running";
        case Completed: return "completed";
        case Aborted: return "aborted";
        case Error: return "error";
        default: return "error";
    }
}

void Runner::cleanupTasks() {
    if (currentTask != NULL) {
        delete currentTask;
        currentTask = NULL;
    }
    for (int i = 0; i < int(end(finishingSequence) - begin(finishingSequence)); i++) {
        if (finishingSequence[i] != NULL) {
            delete finishingSequence[i];
            finishingSequence[i] = NULL;
        }
    }
    if (openedFile) {
        openedFile.close();
    }
}

void Runner::requestStop() {
    if (!stopped || movement->isMoving()) {
        stopRequested = true;
    }
}

void Runner::performStop() {
    movement->stopAndHold();
    if (pen->isDown()) {
        pen->slowUp();
    }
    cleanupTasks();
    stopped = true;
    stopRequested = false;
    runState = Aborted;
}

void Runner::initTaskProvider() {
    cleanupTasks();
    openedFile = LittleFS.open("/commands");
    if (!openedFile || !openedFile.available()) {
        Serial.println("Failed to open file");
        throw std::invalid_argument("No File");
    }

    auto line = openedFile.readStringUntil('\n');
    if (line.charAt(0) == 'd') {
        totalDistance = line.substring(1, line.length() - 1).toDouble();
    } else {
        Serial.println("Bad file - no distance");
        openedFile.close();
        throw std::invalid_argument("bad file");
    }

    auto heightLine = openedFile.readStringUntil('\n');
    if (heightLine.charAt(0) == 'h') {
        auto height = heightLine.substring(1, heightLine.length() - 1).toDouble();
        // we actually dont need it, just validating
    } else {
        Serial.println("Bad file - no height");
        openedFile.close();
        throw std::invalid_argument("bad file");
    }

    Serial.println("Total distance to travel: " + String(totalDistance));

    distanceSoFar = 0;
    progress = 0;
    startPosition = movement->getCoordinates();
    sequenceIx = 0;

    auto parkCoordinates = movement->getParkCoordinates();
    finishingSequence[0] = new InterpolatingMovementTask(
        movement,
        parkCoordinates,
        moveSpeedSteps
    );
}

void Runner::start() {
    if (!canAcceptBatch()) {
        throw std::invalid_argument("Runner is not ready for a new batch");
    }

    stopRequested = false;
    try {
        initTaskProvider();
        currentTask = getNextTask();
        if (currentTask == NULL) {
            throw std::invalid_argument("No drawable commands");
        }
        runId++;
        stopped = false;
        runState = Running;
        currentTask->startRunning();
    } catch (...) {
        cleanupTasks();
        stopped = true;
        runState = Error;
        throw;
    }
}

Task *Runner::getNextTask()
{
    if (openedFile.available())
    {
        auto line = openedFile.readStringUntil('\n');
        if (line.charAt(0) == 'p')
        {
            if (line.charAt(1) == '1')
            {
                //Serial.println("Pen down");
                return new PenTask(false, pen);
            }
            else
            {
                //Serial.println("Pen up");
                return new PenTask(true, pen);
            }
        }
        else
        {
            auto x = line.substring(0, line.indexOf(" ")).toDouble();
            auto y = line.substring(line.indexOf(" ") + 1).toDouble();
            targetPosition = Movement::Point(x, y);
            const int speed = pen->isDown() ? printSpeedSteps : moveSpeedSteps;
            return new InterpolatingMovementTask(movement, targetPosition, speed);
        }
    }
    else
    {
        if (sequenceIx < (end(finishingSequence) - begin(finishingSequence))) {
            auto currentIx = sequenceIx;
            sequenceIx = sequenceIx + 1;
            Task *task = finishingSequence[currentIx];
            finishingSequence[currentIx] = NULL;
            return task;
        } else {
            // DistanceState::storeDistance(movement->getTopDistance());
            delay(200);
            openedFile.close();
            return NULL;
        }
    }
}

void Runner::run()
{
    if (stopRequested)
    {
        performStop();
        return;
    }

    if (stopped)
    {
        return;
    }

    if (currentTask->isDone())
    {
        if (currentTask->name() == InterpolatingMovementTask::NAME) {
            auto distanceCovered = Movement::distanceBetweenPoints(startPosition, targetPosition);
            distanceSoFar += distanceCovered;
            startPosition = targetPosition;
            auto newProgress = int(floor(distanceSoFar / totalDistance * 100));
            if (newProgress > 100) {
                newProgress = 100;
            }
            if (progress != newProgress) {
                Serial.println("Progress: " + String(newProgress));
                progress = newProgress;
                display->displayText(String(progress) + "%");
            }

        }
        delete currentTask;
        currentTask = NULL;
        currentTask = getNextTask();
        if (currentTask != NULL)
        {
            currentTask->startRunning();
        }
        else
        {
            progress = 100;
            stopped = true;
            runState = Completed;
        }
    }
}

void Runner::dryRun() {
    initTaskProvider();
    auto task = getNextTask();
    auto index = 1;
    while (task != NULL) {
        //Serial.println(String(index));
        index = index + 1;
        delete task;
        task = getNextTask();
    }
    Serial.println("All done");
}
