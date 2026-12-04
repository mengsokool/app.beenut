#pragma once

#include <QString>
#include <QVector>

namespace beenut {

// VL6180X time-of-flight sensor (ToF050C module) on Linux I2C, read in continuous mode.
// Readings are smoothed with a median over the last N samples, and tray presence uses
// hysteresis so a sensor that swings around the threshold cannot toggle counting on/off.
class TofSensor {
public:
    struct Settings {
        int bus = 1;
        int address = 0x29;
        int thresholdMm = 60;
        int hysteresisMm = 10;
        int medianWindow = 5;
    };

    TofSensor() = default;
    ~TofSensor();
    TofSensor(const TofSensor&) = delete;
    TofSensor& operator=(const TofSensor&) = delete;

    bool start(const Settings& settings);
    void stop();

    // Reads any new sample (non-blocking). Call often (e.g. every 50 ms).
    void poll();

    bool isReady() const { return fd_ >= 0; }
    bool present() const { return present_; }
    int medianMm() const { return medianMm_; }  // 255 = nothing in range, -1 = no data yet
    int lastMm() const { return lastMm_; }
    QString detail() const { return detail_; }

private:
    bool write8(int reg, int value);
    int read8(int reg);
    bool init();

    Settings settings_;
    int fd_ = -1;
    QVector<int> window_;
    int medianMm_ = -1;
    int lastMm_ = -1;
    bool present_ = false;
    int failures_ = 0;
    QString detail_ = "ToF sensor not started";
};

}  // namespace beenut
