// 来源: https://raw.githubusercontent.com/Noetix-Robotics/noetix_sdk_bumi/main/include/common.h
// SDK_VERSION "3.1.0"  namespace: noetix  ControlCmd: uint32_t

#ifndef COMMON_H
#define COMMON_H

#include <atomic>
#include <chrono>
#include <eigen3/Eigen/Dense>
#include <map>
#include <string>
#include "thread"

namespace noetix {

#define SDK_VERSION "3.1.0"

// ==================== MOTION ====================
using scalar_t = double;
using vector_t = Eigen::Matrix<scalar_t, Eigen::Dynamic, 1>;
using matrix_t = Eigen::Matrix<scalar_t, Eigen::Dynamic, Eigen::Dynamic>;
using vector3_t = Eigen::Matrix<scalar_t, 3, 1>;
using matrix3_t = Eigen::Matrix<scalar_t, 3, 3>;
using quaternion_t = Eigen::Quaternion<scalar_t>;
using Vecjoint = Eigen::VectorXd;
using Clock = std::chrono::high_resolution_clock;
using Duration = std::chrono::duration<double>;
using tensor_element_t = float;

template <typename T> using feet_array_t = std::array<T, 4>;

// ... (DataBuffer, RobotCfg, etc.)

enum class ControlMode : uint8_t { LOWMODE, HIGHMODE, USERMODE, DEFAULT };

enum class ControlCmd : uint32_t {
    WALK,
    SWING,
    SHAKE,
    CHEER,
    RUN,
    START,
    SWITCH,
    STARTTEACH,
    SAVETEACH,
    ENDTEACH,
    PLAYTEACH,
    DANCE,
    FALLTOSTAND,
    STANDTOFALL,
    DANCE1,
    DANCE2,
    TEAR,
    DEFAULT
};

struct RobotBmsData {
    uint16_t battery_temp_ = 0;
    uint16_t battery_alarm_ = 0;
    uint16_t battery_soc_ = 0;
    uint16_t battery_soh_ = 0;
};

struct MotorState {
    double pos;
    double vel;
    double tau;
    uint16_t motor_id;
    uint8_t error;
    int temperature;
};

struct MotorCmd {
    double pos;
    double vel;
    double tau;
    double kp;
    double kd;
    uint16_t motor_id;
};

struct NingImuData {
    double ori[4];
    double ori_cov[9];
    double angular_vel[3];
    double angular_vel_cov[9];
    double linear_acc[3];
    double linear_acc_cov[9];
};

struct joydata {
    double axes[2]; // horz, vert;
    int button[14];
};

} // namespace noetix

#define sleep_ms(x) std::this_thread::sleep_for(std::chrono::milliseconds(x))
#define sleep_us(x) std::this_thread::sleep_for(std::chrono::microseconds(x))
#define get_time_us() \
    std::chrono::duration_cast<std::chrono::microseconds>( \
        std::chrono::steady_clock::now().time_since_epoch()) \
        .count()
#endif
