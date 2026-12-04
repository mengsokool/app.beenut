#pragma once

#ifdef ANDROID
#include "qt_compat.h"
#else
#include <QJsonObject>
#include <QString>
#include <QVector>
#endif

namespace beenut {

int currentConfigSchemaVersion();

struct PartType {
    QString id;
    QString name;
    QString image;
    QStringList keywords;
    bool enabled = true;
    QJsonObject classNames;
};

struct GpioConfig {
    QString backend = "auto";
    QString chip = "gpiochip0";
    int traySensorPin = 17;
    int relayPin = 27;
    bool activeLow = false;
    int debounceMs = 80;
    // Tray detection: "gpio" (switch on traySensorPin) or "tof" (VL6180X / ToF050C on I2C).
    QString traySensor = "gpio";
    int tofBus = 1;
    int tofAddress = 0x29;
    int tofThresholdMm = 60;   // tray present when the median distance is below this
    int tofHysteresisMm = 10;  // must rise above threshold + hysteresis to count as removed
    int tofMedianWindow = 5;   // median of the last N readings (~100 ms each) smooths sensor swing
};

struct CameraConfig {
    QString source = "auto";
    QString device;
    QString previewTransport = "auto";
    int width = 1280;
    int height = 1280;
    int fps = 30;
    int idleFps = 5;
    int warmupFrames = 5;
    QString exposureMode = "auto";
    bool flipHorizontal = false;
    bool flipVertical = false;
    // libcamera autofocus: < 0 continuous AF, >= 0 fixed lens position in dioptres (1 / metres).
    double lensPosition = -1.0;
};

struct ModelConfig {
    QString engine = "onnx";
    QString modelPath;
    QString ncnnBinPath;
    QString ncnnDevice = "cpu";
    int ncnnThreads = 2;
    QString labelsMode = "auto";
    QString labelsPath;
    int inputSize = 640;
    double confidenceThreshold = 0.45;
    double nmsThreshold = 0.5;
    double maxFps = 10.0;
};

struct CountingConfig {
    int stableFrames = 5;
    int timeoutMs = 2500;
    QString selectedPartType;
    QString triggerMode = "tray_sensor";
    QVector<PartType> partTypes;
};

struct UiConfig {
    double scale = 1.0;
    QString language = "en";
    QString theme = "system";
};

struct AppConfig {
    int schemaVersion = currentConfigSchemaVersion();
    QString controlSocket = "/tmp/beenutd.sock";
    QString previewSocket = "/tmp/beenut-preview.sock";
    // Optional override for the system poweroff command. When non-empty this
    // takes precedence over BEENUT_POWEROFF_COMMAND and the built-in shutdown
    // commands. Intended for development dry-run testing.
    QString poweroffCommand;
    GpioConfig gpio;
    CameraConfig camera;
    ModelConfig model;
    CountingConfig counting;
    UiConfig ui;
    bool safeMode = false;
};

AppConfig loadConfig(const QString& path);
AppConfig parseConfig(const QJsonObject& root, AppConfig base = {});
bool saveConfig(const AppConfig& config, const QString& path, QString* error = nullptr);
QJsonObject toJson(const AppConfig& config);
QString resolvedLabelsPath(const ModelConfig& model);

}  // namespace beenut
