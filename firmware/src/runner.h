#ifndef Runner_h
#define Runner_h
#include "movement.h"
#include "tasks/task.h"
#include "pen.h"
#include "display.h"
#include "LittleFS.h"
class Runner {
    private:
    enum RunState { Idle, Running, Completed, Aborted, Error };
    Movement *movement;
    Pen *pen;
    Display *display;
    void initTaskProvider();
    Task* getNextTask();
    Task* currentTask;
    volatile bool stopped;
    File openedFile;
    double totalDistance;
    double distanceSoFar;
    Movement::Point startPosition;
    Movement::Point targetPosition;
    int progress;
    uint32_t runId;
    Task *finishingSequence[1];
    int sequenceIx = 0;
    volatile RunState runState;
    volatile bool stopRequested;
    void cleanupTasks();
    void performStop();
    public:
    Runner(Movement *movement, Pen *pen, Display *display);
    void start();
    void run();
    void dryRun();
    void requestStop();
    bool isStopped() { return stopped; }
    bool canAcceptBatch() { return stopped && (runState == Idle || runState == Completed); }
    int getProgress() { return progress; }
    uint32_t getRunId() { return runId; }
    const char* getRunStatus();
};
#endif
