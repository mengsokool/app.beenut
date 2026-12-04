#include "tof_sensor.h"

#include <algorithm>
#include <chrono>
#include <thread>

#if defined(__linux__)
#include <fcntl.h>
#include <linux/i2c-dev.h>
#include <sys/ioctl.h>
#include <unistd.h>
#endif

namespace beenut {
namespace {

// VL6180X registers (datasheet / AN4545)
constexpr int kModelId = 0x000;
constexpr int kFreshOutOfReset = 0x016;
constexpr int kSysrangeStart = 0x018;
constexpr int kInterruptClear = 0x015;
constexpr int kInterruptConfig = 0x014;
constexpr int kResultRangeStatus = 0x04D;
constexpr int kResultInterruptStatus = 0x04F;
constexpr int kResultRangeVal = 0x062;
constexpr int kOutOfRangeMm = 255;

}  // namespace

TofSensor::~TofSensor()
{
    stop();
}

bool TofSensor::write8(int reg, int value)
{
#if defined(__linux__)
    const unsigned char buf[3] = {static_cast<unsigned char>(reg >> 8), static_cast<unsigned char>(reg & 0xFF),
                                  static_cast<unsigned char>(value & 0xFF)};
    return ::write(fd_, buf, 3) == 3;
#else
    Q_UNUSED(reg);
    Q_UNUSED(value);
    return false;
#endif
}

int TofSensor::read8(int reg)
{
#if defined(__linux__)
    const unsigned char addr[2] = {static_cast<unsigned char>(reg >> 8), static_cast<unsigned char>(reg & 0xFF)};
    unsigned char value = 0;
    if (::write(fd_, addr, 2) != 2 || ::read(fd_, &value, 1) != 1) {
        return -1;
    }
    return value;
#else
    Q_UNUSED(reg);
    return -1;
#endif
}

bool TofSensor::init()
{
    const int model = read8(kModelId);
    if (model != 0xB4) {
        detail_ = model < 0 ? QString("ToF: no response at 0x%1 on i2c-%2").arg(settings_.address, 2, 16, QChar('0')).arg(settings_.bus)
                            : QString("ToF: unexpected model id 0x%1 (not VL6180X)").arg(model, 2, 16, QChar('0'));
        return false;
    }
    if (read8(kFreshOutOfReset) == 1) {
        static const int privateSettings[][2] = {
            {0x0207, 0x01}, {0x0208, 0x01}, {0x0096, 0x00}, {0x0097, 0xFD}, {0x00E3, 0x00}, {0x00E4, 0x04},
            {0x00E5, 0x02}, {0x00E6, 0x01}, {0x00E7, 0x03}, {0x00F5, 0x02}, {0x00D9, 0x05}, {0x00DB, 0xCE},
            {0x00DC, 0x03}, {0x00DD, 0xF8}, {0x009F, 0x00}, {0x00A3, 0x3C}, {0x00B7, 0x00}, {0x00BB, 0x3C},
            {0x00B2, 0x09}, {0x00CA, 0x09}, {0x0198, 0x01}, {0x01B0, 0x17}, {0x01AD, 0x00}, {0x00FF, 0x05},
            {0x0100, 0x05}, {0x0199, 0x05}, {0x01A6, 0x1B}, {0x01AC, 0x3E}, {0x01A7, 0x1F}, {0x0030, 0x00},
        };
        for (const auto& item : privateSettings) {
            write8(item[0], item[1]);
        }
        write8(kFreshOutOfReset, 0x00);
    }
    write8(0x0011, 0x10);  // GPIO1: new-sample interrupt
    write8(0x010A, 0x30);  // averaging period
    write8(0x003F, 0x46);  // light/dark gain
    write8(0x0031, 0xFF);  // auto calibration period
    write8(0x0040, 0x63);  // ALS integration 100 ms
    write8(0x002E, 0x01);  // temperature calibration
    write8(0x001B, 0x09);  // continuous range period (9 + 1) x 10 ms = 100 ms
    write8(0x003E, 0x31);
    write8(kInterruptConfig, 0x04);  // interrupt on new range sample
    // Stop any previous continuous run, clear, then start continuous ranging.
    write8(kSysrangeStart, 0x01);
    std::this_thread::sleep_for(std::chrono::milliseconds(120));
    write8(kInterruptClear, 0x07);
    return write8(kSysrangeStart, 0x03);
}

bool TofSensor::start(const Settings& settings)
{
    stop();
    settings_ = settings;
    settings_.medianWindow = std::max(1, settings_.medianWindow);
    window_.clear();
    medianMm_ = -1;
    lastMm_ = -1;
    present_ = false;
    failures_ = 0;
#if defined(__linux__)
    const auto path = QString("/dev/i2c-%1").arg(settings_.bus).toLocal8Bit();
    fd_ = ::open(path.constData(), O_RDWR | O_CLOEXEC);
    if (fd_ < 0) {
        detail_ = QString("ToF: cannot open %1 (enable I2C: raspi-config nonint do_i2c 0)").arg(QString::fromLocal8Bit(path));
        return false;
    }
    if (::ioctl(fd_, I2C_SLAVE, settings_.address) < 0 || !init()) {
        if (detail_.isEmpty() || detail_.startsWith("ToF sensor not")) {
            detail_ = QString("ToF: I2C setup failed at 0x%1").arg(settings_.address, 2, 16, QChar('0'));
        }
        ::close(fd_);
        fd_ = -1;
        return false;
    }
    detail_ = QString("ToF VL6180X ready on i2c-%1 @0x%2").arg(settings_.bus).arg(settings_.address, 2, 16, QChar('0'));
    return true;
#else
    detail_ = "ToF sensor requires Linux I2C";
    return false;
#endif
}

void TofSensor::stop()
{
#if defined(__linux__)
    if (fd_ >= 0) {
        write8(kSysrangeStart, 0x01);
        ::close(fd_);
    }
#endif
    fd_ = -1;
}

void TofSensor::poll()
{
    if (fd_ < 0) {
        return;
    }
    const int irq = read8(kResultInterruptStatus);
    if (irq < 0) {
        if (++failures_ >= 20) {  // ~1 s of I2C errors: treat as no tray, report it
            present_ = false;
            detail_ = "ToF: I2C read errors (check wiring)";
        }
        return;
    }
    failures_ = 0;
    if ((irq & 0x07) != 0x04) {
        return;  // no new sample yet
    }
    const int raw = read8(kResultRangeVal);
    const int status = read8(kResultRangeStatus);
    write8(kInterruptClear, 0x07);
    if (raw < 0 || status < 0) {
        return;
    }
    // Error codes 8 (no target) and 13-15 (overflow) mean nothing within range: count as far away.
    const int code = status >> 4;
    const int mm = code == 0 ? raw : kOutOfRangeMm;
    lastMm_ = mm;

    window_.append(mm);
    while (window_.size() > settings_.medianWindow) {
        window_.removeFirst();
    }
    auto sorted = window_;
    std::sort(sorted.begin(), sorted.end());
    medianMm_ = sorted.at(sorted.size() / 2);

    // Hysteresis on the median: in below threshold, out only above threshold + hysteresis.
    if (!present_ && medianMm_ < settings_.thresholdMm) {
        present_ = true;
    } else if (present_ && medianMm_ > settings_.thresholdMm + settings_.hysteresisMm) {
        present_ = false;
    }
    detail_ = QString("ToF %1 mm (median of %2) · tray %3 · in < %4 mm, out > %5 mm")
                  .arg(medianMm_ >= kOutOfRangeMm ? QString(">200") : QString::number(medianMm_))
                  .arg(window_.size())
                  .arg(present_ ? "in" : "out")
                  .arg(settings_.thresholdMm)
                  .arg(settings_.thresholdMm + settings_.hysteresisMm);
}

}  // namespace beenut
