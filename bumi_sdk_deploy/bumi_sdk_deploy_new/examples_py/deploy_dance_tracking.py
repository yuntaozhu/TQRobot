from pathlib import Path

import argparse
import os
import sys
import time

import numpy as np
import onnxruntime as ort

""" python3 -u examples_py/deploy_dance_tracking.py """


# SDK 根目录。
ROOT_DIR = Path(__file__).resolve().parents[1]

POLICY_PATH = ROOT_DIR / "policy" / "bumi_5650_a_6.onnx"
MOTION_PATH = ROOT_DIR / "motion" / "motion_5650_1.npz"
BUILD_DIR  = ROOT_DIR / "build"
DDS_CONFIG_PATH = ROOT_DIR / "config" / "dds.xml"

OBS_DIM = 114
ACTION_DIM = 21
POLICY_ACTION_CLIP = 20.0

# ONNX 输出、motion.npz 和观测中的关节顺序。
POLICY_JOINT_NAMES = [
    "l_leg_pitch_joint",
    "r_leg_pitch_joint",
    "waist_yaw_joint",
    "l_leg_roll_joint",
    "r_leg_roll_joint",
    "l_arm_pitch_joint",
    "r_arm_pitch_joint",
    "l_leg_yaw_joint",
    "r_leg_yaw_joint",
    "l_arm_roll_joint",
    "r_arm_roll_joint",
    "l_knee_pitch_joint",
    "r_knee_pitch_joint",
    "l_arm_yaw_joint",
    "r_arm_yaw_joint",
    "l_ankle_pitch_joint",
    "r_ankle_pitch_joint",
    "l_elbow_pitch_joint",
    "r_elbow_pitch_joint",
    "l_ankle_roll_joint",
    "r_ankle_roll_joint",
]

# 与上面每个策略关节对应的 SDK 关节名称。
SDK_JOINT_NAMES_IN_POLICY_ORDER = [
    "leg_l1_joint",
    "leg_r1_joint",
    "waist_1_joint",
    "leg_l2_joint",
    "leg_r2_joint",
    "arm_l1_joint",
    "arm_r1_joint",
    "leg_l3_joint",
    "leg_r3_joint",
    "arm_l2_joint",
    "arm_r2_joint",
    "leg_l4_joint",
    "leg_r4_joint",
    "arm_l3_joint",
    "arm_r3_joint",
    "leg_l5_joint",
    "leg_r5_joint",
    "arm_l4_joint",
    "arm_r4_joint",
    "leg_l6_joint",
    "leg_r6_joint",
]

# 策略序号 -> SDK 实体电机 ID。
POLICY_TO_MOTOR_ID = np.array(
    [
        4,   # l_leg_pitch
        14,  # r_leg_pitch
        20,  # waist_yaw
        5,   # l_leg_roll
        15,  # r_leg_roll
        0,   # l_arm_pitch
        10,  # r_arm_pitch
        6,   # l_leg_yaw
        16,  # r_leg_yaw
        1,   # l_arm_roll
        11,  # r_arm_roll
        7,   # l_knee_pitch
        17,  # r_knee_pitch
        2,   # l_arm_yaw
        12,  # r_arm_yaw
        8,   # l_ankle_pitch
        18,  # r_ankle_pitch
        3,   # l_elbow_pitch
        13,  # r_elbow_pitch
        9,   # l_ankle_roll
        19,  # r_ankle_roll
    ],
    dtype=np.int64,
)

# 策略顺序中的四个脚部（踝）关节。
FOOT_POLICY_INDICES = np.array(
    [15, 16, 19, 20],
    dtype=np.int64,
)
ANKLE_PITCH_POLICY_INDICES = np.array([15, 16], dtype=np.int64)
# 仅SDK站姿使用；策略阶段仍采用原来的ONNX/接管增益。
SDK_STAND_ANKLE_PITCH_KP = 30.0
SDK_STAND_ANKLE_PITCH_KD = 2.0

# 低层接管时负责站立支撑的腿、踝和腰关节（策略顺序）。
STANDING_SUPPORT_POLICY_INDICES = np.array(
    [0, 1, 2, 3, 4, 7, 8, 11, 12, 15, 16, 19, 20],
    dtype=np.int64,
)

# SDK自带test_policy.py使用的站立关节姿态。
# 数组顺序与POLICY_JOINT_NAMES完全一致。
SDK_STAND_POS_POLICY = np.array(
    [
        -0.1495,  # l_leg_pitch_joint
        -0.1495,  # r_leg_pitch_joint
        0.0,      # waist_yaw_joint
        0.0,      # l_leg_roll_joint
        0.0,      # r_leg_roll_joint
        0.0,      # l_arm_pitch_joint
        0.0,      # r_arm_pitch_joint
        0.0,      # l_leg_yaw_joint
        0.0,      # r_leg_yaw_joint
        0.2618,   # l_arm_roll_joint
        -0.2618,  # r_arm_roll_joint
        0.3215,   # l_knee_pitch_joint
        0.3215,   # r_knee_pitch_joint
        0.0,      # l_arm_yaw_joint
        0.0,      # r_arm_yaw_joint
        -0.1720,  # l_ankle_pitch_joint
        -0.1720,  # r_ankle_pitch_joint
        0.0,      # l_elbow_pitch_joint
        0.0,      # r_elbow_pitch_joint
        0.0,      # l_ankle_roll_joint
        0.0,      # r_ankle_roll_joint
    ],
    dtype=np.float32,
)

# 数组顺序与 POLICY_JOINT_NAMES 完全一致。
BUMI_DOCUMENTED_JOINT_MIN = np.array(
    [
        -2.09,  # l_leg_pitch_joint
        -2.09,  # r_leg_pitch_joint
        -1.57,  # waist_yaw_joint
        -0.66,  # l_leg_roll_joint
        -1.57,  # r_leg_roll_joint
        -2.36,  # l_arm_pitch_joint
        -2.36,  # r_arm_pitch_joint
        -2.53,  # l_leg_yaw_joint
        -2.53,  # r_leg_yaw_joint
        -0.14,  # l_arm_roll_joint
        -1.94,  # r_arm_roll_joint
        0.00,   # l_knee_pitch_joint
        0.00,   # r_knee_pitch_joint
        -1.57,  # l_arm_yaw_joint
        -1.57,  # r_arm_yaw_joint
        -0.96,  # l_ankle_pitch_joint
        -0.96,  # r_ankle_pitch_joint
        -2.26,  # l_elbow_pitch_joint
        -2.26,  # r_elbow_pitch_joint
        -0.17,  # l_ankle_roll_joint
        -0.17,  # r_ankle_roll_joint
    ],
    dtype=np.float32,
)

BUMI_DOCUMENTED_JOINT_MAX = np.array(
    [
        2.09,  # l_leg_pitch_joint
        2.09,  # r_leg_pitch_joint
        1.57,  # waist_yaw_joint
        1.57,  # l_leg_roll_joint
        0.66,  # r_leg_roll_joint
        2.36,  # l_arm_pitch_joint
        2.36,  # r_arm_pitch_joint
        2.53,  # l_leg_yaw_joint
        2.53,  # r_leg_yaw_joint
        1.94,  # l_arm_roll_joint
        0.14,  # r_arm_roll_joint
        2.24,  # l_knee_pitch_joint
        2.24,  # r_knee_pitch_joint
        1.57,  # l_arm_yaw_joint
        1.57,  # r_arm_yaw_joint
        0.44,  # l_ankle_pitch_joint
        0.44,  # r_ankle_pitch_joint
        0.00,  # l_elbow_pitch_joint
        0.00,  # r_elbow_pitch_joint
        0.17,  # l_ankle_roll_joint
        0.17,  # r_ankle_roll_joint
    ],
    dtype=np.float32,
)

# 限制，不等同于策略位置目标的逐周期斜率限制。过渡/返回阶段仍使用。
POLICY_COMMAND_SPEED_LIMIT_RAD_S = np.array(
    [
        14.0,  # l_leg_pitch_joint
        14.0,  # r_leg_pitch_joint
        14.0,  # waist_yaw_joint
        14.0,  # l_leg_roll_joint
        14.0,  # r_leg_roll_joint
        10.0,  # l_arm_pitch_joint
        10.0,  # r_arm_pitch_joint
        14.0,  # l_leg_yaw_joint
        14.0,  # r_leg_yaw_joint
        10.0,  # l_arm_roll_joint
        10.0,  # r_arm_roll_joint
        14.0,  # l_knee_pitch_joint
        14.0,  # r_knee_pitch_joint
        10.0,  # l_arm_yaw_joint
        10.0,  # r_arm_yaw_joint
        14.0,  # l_ankle_pitch_joint
        14.0,  # r_ankle_pitch_joint
        10.0,  # l_elbow_pitch_joint
        10.0,  # r_elbow_pitch_joint
        14.0,  # l_ankle_roll_joint
        14.0,  # r_ankle_roll_joint
    ],
    dtype=np.float32,
)
# 第0帧缓慢对齐阶段继续使用较保守的反馈速度终止阈值。
POLICY_TRANSITION_FEEDBACK_SPEED_LIMIT_RAD_S = 4.0
# 策略主动阶段的反馈速度采用两级失控兜底：贴近阈值的单帧尖峰
# 先告警并等待下一控制周期确认，明显超速则不等待、立即终止。
POLICY_FEEDBACK_SPEED_EMERGENCY_RAD_S = 12.0
POLICY_FEEDBACK_SPEED_HARD_STOP_RAD_S = 18.0
POLICY_FEEDBACK_SPEED_CONFIRM_FRAMES = 10
POLICY_POSITION_FEEDBACK_TOLERANCE_RAD = 0.03

MOTION_ANCHOR_BODY_INDEX = 0

def parse_float_metadata(metadata, key):
    if key not in metadata:
        raise RuntimeError(f"ONNX metadata 缺少字段：{key}")

    values = np.fromstring(
        metadata[key],
        dtype=np.float32,
        sep=",",
    )

    if values.shape != (ACTION_DIM,):
        raise RuntimeError(
            f"metadata {key} 应有 {ACTION_DIM} 项，实际为 {values.shape}"
        )

    return values


def parse_policy_metadata(metadata):
    if "joint_names" not in metadata:
        raise RuntimeError("ONNX metadata 缺少 joint_names")

    model_joint_names = [
        name.strip()
        for name in metadata["joint_names"].split(",")
        if name.strip()
    ]

    if model_joint_names != POLICY_JOINT_NAMES:
        raise RuntimeError(
            "ONNX 关节顺序与部署脚本不一致。\n"
            f"模型：{model_joint_names}\n"
            f"脚本：{POLICY_JOINT_NAMES}"
        )

    policy_parameters = {
        "joint_names": model_joint_names,
        "default_joint_pos": parse_float_metadata(
            metadata, "default_joint_pos"
        ),
        "action_scale": parse_float_metadata(
            metadata, "action_scale"
        ),
        "joint_stiffness": parse_float_metadata(
            metadata, "joint_stiffness"
        ),
        "joint_damping": parse_float_metadata(
            metadata, "joint_damping"
        ),
    }

    return policy_parameters


def validate_joint_mapping():
    if len(POLICY_JOINT_NAMES) != ACTION_DIM:
        raise RuntimeError("POLICY_JOINT_NAMES 长度错误")

    if len(SDK_JOINT_NAMES_IN_POLICY_ORDER) != ACTION_DIM:
        raise RuntimeError("SDK 关节名称长度错误")

    if sorted(POLICY_TO_MOTOR_ID.tolist()) != list(range(ACTION_DIM)):
        raise RuntimeError(
            "POLICY_TO_MOTOR_ID 必须包含且仅包含 0 到 20"
        )

    for name, values in {
        "BUMI_DOCUMENTED_JOINT_MIN": BUMI_DOCUMENTED_JOINT_MIN,
        "BUMI_DOCUMENTED_JOINT_MAX": BUMI_DOCUMENTED_JOINT_MAX,
    }.items():
        if np.asarray(values).shape != (ACTION_DIM,):
            raise RuntimeError(f"{name} 长度错误")

    if np.any(
        BUMI_DOCUMENTED_JOINT_MIN
        >= BUMI_DOCUMENTED_JOINT_MAX
    ):
        raise RuntimeError("Bumi文档关节范围上下界错误")

    if np.any(
        SDK_STAND_POS_POLICY < BUMI_DOCUMENTED_JOINT_MIN
    ) or np.any(
        SDK_STAND_POS_POLICY > BUMI_DOCUMENTED_JOINT_MAX
    ):
        raise RuntimeError("SDK站姿超出Bumi文档关节范围")

    print("\n关节映射：")
    print("策略序号 | 策略关节 | SDK关节 | 电机ID")

    for policy_index in range(ACTION_DIM):
        print(
            f"{policy_index:2d} | "
            f"{POLICY_JOINT_NAMES[policy_index]:24s} | "
            f"{SDK_JOINT_NAMES_IN_POLICY_ORDER[policy_index]:18s} | "
            f"{POLICY_TO_MOTOR_ID[policy_index]:2d}"
        )


def quat_inverse_wxyz(quat):
    quat = np.asarray(quat, dtype=np.float32).reshape(4)

    norm_squared = float(np.dot(quat, quat))
    if norm_squared < 1e-12:
        raise RuntimeError("检测到无效的零四元数")

    result = quat.copy()
    result[1:] *= -1.0
    result /= norm_squared

    return result


def quat_multiply_wxyz(quat_a, quat_b):
    aw, ax, ay, az = np.asarray(quat_a, dtype=np.float32)
    bw, bx, by, bz = np.asarray(quat_b, dtype=np.float32)

    return np.array(
        [
            aw * bw - ax * bx - ay * by - az * bz,
            aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw,
        ],
        dtype=np.float32,
    )


def quat_wxyz_to_matrix(quat):
    quat = np.asarray(quat, dtype=np.float32).reshape(4)

    norm = float(np.linalg.norm(quat))
    if norm < 1e-12:
        raise RuntimeError("检测到无效的零四元数")

    w, x, y, z = quat / norm

    return np.array(
        [
            [
                1.0 - 2.0 * (y * y + z * z),
                2.0 * (x * y - z * w),
                2.0 * (x * z + y * w),
            ],
            [
                2.0 * (x * y + z * w),
                1.0 - 2.0 * (x * x + z * z),
                2.0 * (y * z - x * w),
            ],
            [
                2.0 * (x * z - y * w),
                2.0 * (y * z + x * w),
                1.0 - 2.0 * (x * x + y * y),
            ],
        ],
        dtype=np.float32,
    )

def yaw_from_quat_wxyz(quat):
    quat = np.asarray(
        quat,
        dtype=np.float32,
    ).reshape(4)

    quat = quat / np.linalg.norm(quat)
    w, x, y, z = quat

    return float(
        np.arctan2(
            2.0 * (w * z + x * y),
            1.0 - 2.0 * (y * y + z * z),
        )
    )


def quat_from_yaw_wxyz(yaw):
    half_yaw = 0.5 * yaw

    return np.array(
        [
            np.cos(half_yaw),
            0.0,
            0.0,
            np.sin(half_yaw),
        ],
        dtype=np.float32,
    )


def align_robot_yaw_to_motion(
    robot_quat_wxyz,
    motion_quat_wxyz,
):
    """
    对齐机器人IMU世界坐标系与参考动作世界坐标系的yaw。
    保留实体机器人的真实roll和pitch。
    """
    robot_yaw = yaw_from_quat_wxyz(
        robot_quat_wxyz
    )
    motion_yaw = yaw_from_quat_wxyz(
        motion_quat_wxyz
    )

    yaw_difference = motion_yaw - robot_yaw

    # 将角度限制到[-pi, pi]。
    yaw_offset = np.arctan2(
        np.sin(yaw_difference),
        np.cos(yaw_difference),
    )

    yaw_alignment_quat = quat_from_yaw_wxyz(
        yaw_offset
    )

    aligned_robot_quat = quat_multiply_wxyz(
        yaw_alignment_quat,
        robot_quat_wxyz,
    )

    aligned_robot_quat /= np.linalg.norm(
        aligned_robot_quat
    )

    return (
        aligned_robot_quat.astype(np.float32),
        float(yaw_offset),
    )

def compute_relative_orientation_6d(robot_quat_wxyz, motion_quat_wxyz):
    # 训练环境中的定义：
    # q_relative = inverse(q_robot) * q_motion
    relative_quat = quat_multiply_wxyz(
        quat_inverse_wxyz(robot_quat_wxyz),
        motion_quat_wxyz,
    )

    rotation_matrix = quat_wxyz_to_matrix(relative_quat)

    # 取旋转矩阵前两列，并按行展开为 6 维。
    orientation_6d = rotation_matrix[:, :2].reshape(6)

    return orientation_6d.astype(np.float32)


def projected_gravity_body(quat_wxyz):
    """Return the world-down vector expressed in the body frame."""
    rotation_matrix = quat_wxyz_to_matrix(quat_wxyz)
    return (
        rotation_matrix.T
        @ np.array([0.0, 0.0, -1.0], dtype=np.float32)
    ).astype(np.float32)


def projected_gravity_similarity(robot_quat_wxyz, reference_quat_wxyz):
    """Cosine similarity used by Booster's deployment-side fall protection."""
    robot_gravity = projected_gravity_body(robot_quat_wxyz)
    reference_gravity = projected_gravity_body(reference_quat_wxyz)
    return float(np.dot(robot_gravity, reference_gravity))


def build_tracking_observation(
    frame,
    motion,
    policy_parameters,
    robot_quat_wxyz,
    base_ang_vel,
    joint_pos_policy,
    joint_vel_policy,
    last_action,
):
    # 建立114维观测构造函数
    frame_count = motion["joint_pos"].shape[0]

    if not 0 <= frame < frame_count:
        raise IndexError(
            f"参考帧越界：frame={frame}, frame_count={frame_count}"
        )

    robot_quat_wxyz = np.asarray(
        robot_quat_wxyz,
        dtype=np.float32,
    ).reshape(4)

    base_ang_vel = np.asarray(
        base_ang_vel,
        dtype=np.float32,
    ).reshape(3)  

    joint_pos_policy = np.asarray(
        joint_pos_policy,
        dtype=np.float32,
    ).reshape(ACTION_DIM)

    joint_vel_policy = np.asarray(
        joint_vel_policy,
        dtype=np.float32,
    ).reshape(ACTION_DIM)

    last_action = np.asarray(
        last_action,
        dtype=np.float32,
    ).reshape(ACTION_DIM)

    # 0:42，参考关节位置和参考关节速度。
    command = np.concatenate(
        [
            motion["joint_pos"][frame],
            motion["joint_vel"][frame],
        ]
    ).astype(np.float32)

    # 42:48，机器人基座到参考基座的相对朝向。
    motion_quat_wxyz = motion["body_quat_w"][
        frame,
        MOTION_ANCHOR_BODY_INDEX,
    ]

    relative_orientation_6d = compute_relative_orientation_6d(
        robot_quat_wxyz,
        motion_quat_wxyz,
    )

    # 51:72，训练环境使用相对于默认位置的关节位置。
    relative_joint_pos = (
        joint_pos_policy
        - policy_parameters["default_joint_pos"]
    )

    observation = np.concatenate(
        [
            command,                    # 42
            relative_orientation_6d,    # 6
            base_ang_vel,               # 3
            relative_joint_pos,         # 21
            joint_vel_policy,           # 21
            last_action,                # 21
        ]
    ).astype(np.float32)

    if observation.shape != (OBS_DIM,):
        raise RuntimeError(
            f"观测维度错误：期望 {(OBS_DIM,)}，实际 {observation.shape}"
        )

    if not np.all(np.isfinite(observation)):
        raise RuntimeError("观测中出现 NaN 或 Inf")

    return observation


def clip_policy_actions(actions):
    """与训练工程的sim2sim部署逻辑一致地裁剪策略action。"""
    actions = np.asarray(
        actions,
        dtype=np.float32,
    ).reshape(ACTION_DIM)

    if not np.all(np.isfinite(actions)):
        raise RuntimeError("策略动作中出现NaN或Inf")

    return np.clip(
        actions,
        -POLICY_ACTION_CLIP,
        POLICY_ACTION_CLIP,
    ).astype(np.float32)


def action_to_joint_targets(actions, policy_parameters):
    """
    策略输出转换成目标关节位置，结果保持策略关节顺序。
    action先按照sim2sim部署设置裁剪到±18。
    """
    actions = clip_policy_actions(actions)

    joint_targets_policy = (
        policy_parameters["default_joint_pos"]
        + actions * policy_parameters["action_scale"]
    ).astype(np.float32)

    if not np.all(np.isfinite(joint_targets_policy)):
        raise RuntimeError("目标关节位置中出现NaN或Inf")

    return joint_targets_policy


def load_policy():
    if not POLICY_PATH.is_file():
        raise FileNotFoundError(f"找不到策略文件：{POLICY_PATH}")

    session = ort.InferenceSession(
        str(POLICY_PATH),
        providers=["CPUExecutionProvider"],
    )

    policy_input = session.get_inputs()[0]
    policy_output = session.get_outputs()[0]

    print("策略输入：", policy_input.name, policy_input.shape, policy_input.type)
    print("策略输出：", policy_output.name, policy_output.shape, policy_output.type)

    if policy_input.shape != [1, OBS_DIM]:
        raise RuntimeError(
            f"策略输入维度错误：期望 [1, {OBS_DIM}]，实际 {policy_input.shape}"
        )

    if policy_output.shape != [1, ACTION_DIM]:
        raise RuntimeError(
            f"策略输出维度错误：期望 [1, {ACTION_DIM}]，实际 {policy_output.shape}"
        )

    metadata = session.get_modelmeta().custom_metadata_map
    policy_parameters = parse_policy_metadata(metadata)

    print("ONNX metadata：")
    for key, value in metadata.items():
        print(f"  {key}: {value}")

    return ( 
            session, 
            policy_input.name, 
            policy_output.name, 
            policy_parameters,
            )


def load_motion():
    if not MOTION_PATH.is_file():
        raise FileNotFoundError(f"找不到动作文件：{MOTION_PATH}")

    with np.load(MOTION_PATH, allow_pickle=False) as data:
        motion = {key: data[key].copy() for key in data.files}

    required_keys = {
        "fps",
        "joint_pos",
        "joint_vel",
        "body_pos_w",
        "body_quat_w",
        "body_lin_vel_w",
        "body_ang_vel_w",
    }

    missing_keys = required_keys - motion.keys()
    if missing_keys:
        raise RuntimeError(f"motion.npz 缺少字段：{sorted(missing_keys)}")

    fps = int(np.asarray(motion["fps"]).reshape(-1)[0])
    frame_count = motion["joint_pos"].shape[0]

    if fps != 50:
        raise RuntimeError(f"参考动作帧率应为 50 Hz，实际为 {fps} Hz")

    if motion["joint_pos"].shape != (frame_count, ACTION_DIM):
        raise RuntimeError(
            f"joint_pos 形状错误：{motion['joint_pos'].shape}"
        )

    if motion["joint_vel"].shape != (frame_count, ACTION_DIM):
        raise RuntimeError(
            f"joint_vel 形状错误：{motion['joint_vel'].shape}"
        )

    if motion["body_quat_w"].shape != (frame_count, 22, 4):
        raise RuntimeError(
            f"body_quat_w 形状错误：{motion['body_quat_w'].shape}"
        )

    duration = frame_count / fps

    print("参考动作帧率：", fps, "Hz")
    print("参考动作帧数：", frame_count)
    print("参考动作时长：", duration, "秒")

    return motion, fps


    
def sdk_quat_xyzw_to_wxyz(quat_xyzw):
    """SDK四元数是xyzw，训练策略使用wxyz。"""
    quat_xyzw = np.asarray(
        quat_xyzw,
        dtype=np.float32,
    ).reshape(4)

    quat_wxyz = np.array(
        [
            quat_xyzw[3],
            quat_xyzw[0],
            quat_xyzw[1],
            quat_xyzw[2],
        ],
        dtype=np.float32,
    )

    norm = float(np.linalg.norm(quat_wxyz))
    if norm < 1e-6:
        raise RuntimeError("IMU返回了无效的零四元数")

    return quat_wxyz / norm


def load_lowcontrol_module():
    """
    只在使用 --read-hardware 时加载Linux开发板上的SDK模块。
    Windows离线运行不会进入这里。
    """
    if not DDS_CONFIG_PATH.is_file():
        raise FileNotFoundError(
            f"找不到DDS配置：{DDS_CONFIG_PATH}"
        )

    if not BUILD_DIR.is_dir():
        raise FileNotFoundError(
            f"找不到SDK build目录：{BUILD_DIR}，请先运行 ./build.sh"
        )

    os.environ["CYCLONEDDS_URI"] = (
        DDS_CONFIG_PATH.resolve().as_uri()
    )

    build_path = str(BUILD_DIR.resolve())
    if build_path not in sys.path:
        sys.path.insert(0, build_path)

    try:
        import lowcontrol_py
    except ImportError as exc:
        raise RuntimeError(
            "无法导入 lowcontrol_py。"
            "请确认程序运行在机器人二次开发板上，"
            "并且已经执行 ./build.sh"
        ) from exc

    return lowcontrol_py


def validate_runtime_joint_mapping(ctrl):
    """使用SDK自身的映射再次检查电机ID。"""
    for policy_index, sdk_joint_name in enumerate(
        SDK_JOINT_NAMES_IN_POLICY_ORDER
    ):
        expected_motor_id = int(
            POLICY_TO_MOTOR_ID[policy_index]
        )

        runtime_motor_id = int(
            ctrl.getJointsIndex(sdk_joint_name)
        )

        if runtime_motor_id != expected_motor_id:
            raise RuntimeError(
                f"SDK关节映射不一致：{sdk_joint_name}，"
                f"脚本期望ID={expected_motor_id}，"
                f"SDK返回ID={runtime_motor_id}"
            )

    print("SDK运行时关节映射检查通过")


def read_robot_state_policy_order(ctrl):
    """
    读取实体状态，并从电机ID顺序转换成策略顺序。
    此函数不会发送任何电机命令。
    """
    joint_states = ctrl.get_joint_state()

    if len(joint_states) != ACTION_DIM:
        raise RuntimeError(
            f"关节状态数量错误：{len(joint_states)}"
        )

    state_by_motor_id = {}

    for state in joint_states:
        motor_id = int(state.motor_id)

        if not 0 <= motor_id < ACTION_DIM:
            raise RuntimeError(
                f"收到无效电机ID：{motor_id}"
            )

        if motor_id in state_by_motor_id:
            raise RuntimeError(
                f"收到重复电机ID：{motor_id}"
            )

        state_by_motor_id[motor_id] = state

    if len(state_by_motor_id) != ACTION_DIM:
        raise RuntimeError(
            "尚未收到完整的21个电机状态"
        )

    joint_pos_policy = np.array(
        [
            state_by_motor_id[int(motor_id)].pos
            for motor_id in POLICY_TO_MOTOR_ID
        ],
        dtype=np.float32,
    )

    joint_vel_policy = np.array(
        [
            state_by_motor_id[int(motor_id)].vel
            for motor_id in POLICY_TO_MOTOR_ID
        ],
        dtype=np.float32,
    )

    joint_tau_policy = np.array(
        [
            state_by_motor_id[int(motor_id)].tau
            for motor_id in POLICY_TO_MOTOR_ID
        ],
        dtype=np.float32,
    )

    motor_errors = np.array(
        [
            int(state_by_motor_id[motor_id].error)
            for motor_id in range(ACTION_DIM)
        ],
        dtype=np.int32,
    )

    motor_temperatures = np.array(
        [
            float(state_by_motor_id[motor_id].temperature)
            for motor_id in range(ACTION_DIM)
        ],
        dtype=np.float32,
    )

    imu_data = ctrl.get_imu_data()

    imu_quat_xyzw = np.asarray(
        imu_data.ori,
        dtype=np.float32,
    ).reshape(4)

    robot_quat_wxyz = sdk_quat_xyzw_to_wxyz(
        imu_quat_xyzw
    )

    base_ang_vel = np.asarray(
        imu_data.angular_vel,
        dtype=np.float32,
    ).reshape(3)

    arrays_to_check = {
        "joint_pos": joint_pos_policy,
        "joint_vel": joint_vel_policy,
        "joint_tau": joint_tau_policy,
        "IMU quaternion": robot_quat_wxyz,
        "angular velocity": base_ang_vel,
        "motor temperatures": motor_temperatures,
    }

    for name, values in arrays_to_check.items():
        if not np.all(np.isfinite(values)):
            raise RuntimeError(
                f"{name} 中出现 NaN 或 Inf"
            )

    return {
        "joint_pos_policy": joint_pos_policy,
        "joint_vel_policy": joint_vel_policy,
        "joint_tau_policy": joint_tau_policy,
        "imu_quat_xyzw": imu_quat_xyzw,
        "robot_quat_wxyz": robot_quat_wxyz,
        "base_ang_vel": base_ang_vel,
        "motor_errors": motor_errors,
        "motor_temperatures": motor_temperatures,
    }

def wait_for_first_valid_robot_state(
    ctrl,
    timeout_seconds=3.0,
    ignore_temperature_limit=False,
):
    """
    进入低层模式后，尽快取得第一帧完整状态。
    此处不等待机器人连续静止，避免产生过长的控制空档。
    """
    deadline = (
        time.monotonic() + timeout_seconds
    )
    last_error = None

    while time.monotonic() < deadline:
        try:
            robot_state = (
                read_robot_state_policy_order(ctrl)
            )
        except RuntimeError as exc:
            last_error = exc
            time.sleep(0.005)
            continue

        maximum_temperature = float(
            robot_state[
                "motor_temperatures"
            ].max()
        )

        if (
            maximum_temperature >= 65.0
            and not ignore_temperature_limit
        ):
            raise RuntimeError(
                "电机温度达到或超过65°C："
                f"{maximum_temperature}"
            )

        if maximum_temperature >= 65.0:
            hottest_motor_id = int(
                np.argmax(
                    robot_state[
                        "motor_temperatures"
                    ]
                )
            )
            hottest_policy_index = int(
                np.flatnonzero(
                    POLICY_TO_MOTOR_ID
                    == hottest_motor_id
                )[0]
            )
            print(
                "警告：已显式忽略电机温度限制，"
                f"最高温度={maximum_temperature:.1f}°C，"
                f"motor_id={hottest_motor_id}，"
                "joint="
                f"{POLICY_JOINT_NAMES[hottest_policy_index]}"
            )

        return robot_state

    if last_error is None:
        raise RuntimeError(
            "3秒内没有收到完整机器人状态"
        )

    raise RuntimeError(
        "3秒内没有收到完整机器人状态："
        f"{last_error}"
    )

def build_motor_commands(
    lowcontrol_py,
    target_pos_policy,
    kp_policy,
    kd_policy,
):
    target_pos_policy = np.asarray(
        target_pos_policy,
        dtype=np.float32,
    ).reshape(ACTION_DIM)

    kp_policy = np.asarray(
        kp_policy,
        dtype=np.float32,
    ).reshape(ACTION_DIM)

    kd_policy = np.asarray(
        kd_policy,
        dtype=np.float32,
    ).reshape(ACTION_DIM)

    commands = [
        lowcontrol_py.MotorCmd()
        for _ in range(ACTION_DIM)
    ]

    for policy_index in range(ACTION_DIM):
        motor_id = int(
            POLICY_TO_MOTOR_ID[policy_index]
        )

        command = commands[motor_id]

        command.pos = float(
            target_pos_policy[policy_index]
        )
        command.vel = 0.0
        command.tau = 0.0
        command.kp = float(kp_policy[policy_index])
        command.kd = float(kd_policy[policy_index])
        command.motor_id = motor_id

    return commands


def send_damping_commands(
    ctrl,
    lowcontrol_py,
):
    commands = []

    for motor_id in range(ACTION_DIM):
        command = lowcontrol_py.MotorCmd()

        command.pos = 0.0
        command.vel = 0.0
        command.tau = 0.0
        command.kp = 0.0
        command.kd = 0.1
        command.motor_id = motor_id

        commands.append(command)

    ctrl.set_joint(commands)

    # 让SDK后台线程重复发送一段时间。
    time.sleep(0.25)


class ConsoleKeyReader:
    """在Linux终端读取单键；退出时恢复终端设置。"""

    def __enter__(self):
        import termios
        import tty

        if not sys.stdin.isatty():
            raise RuntimeError("按键控制需要在交互式Linux终端运行")
        self.termios = termios
        self.fd = sys.stdin.fileno()
        self.original_settings = termios.tcgetattr(self.fd)
        try:
            tty.setcbreak(self.fd)
            self.clear_pending()
        except BaseException:
            termios.tcsetattr(
                self.fd,
                termios.TCSADRAIN,
                self.original_settings,
            )
            raise
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.termios.tcsetattr(
            self.fd,
            self.termios.TCSADRAIN,
            self.original_settings,
        )

    def clear_pending(self):
        self.termios.tcflush(self.fd, self.termios.TCIFLUSH)

    def read_key(self):
        import select

        if not select.select([self.fd], [], [], 0.0)[0]:
            return None
        key = os.read(self.fd, 1)
        if not key:
            raise RuntimeError("控制台输入已关闭")
        return key.decode("ascii", errors="ignore").lower()


def wait_for_v_while_standing(
    ctrl,
    lowcontrol_py,
    stand_kp,
    stand_kd,
    baseline_motor_status,
    key_reader,
    ignore_temperature_limit=False,
    suspended_diagnostic=False,
):
    """等待人工启动，同时以50Hz维持SDK站姿。"""
    control_period = 1.0 / 50.0
    stand_commands = build_motor_commands(
        lowcontrol_py=lowcontrol_py,
        target_pos_policy=SDK_STAND_POS_POLICY,
        kp_policy=stand_kp,
        kd_policy=stand_kd,
    )
    angular_speed_limit = 3.50 if suspended_diagnostic else 0.50
    print("\n保持SDK站姿；按 v 启动策略第0帧，Ctrl+C 停止", flush=True)
    next_tick = time.perf_counter()

    while True:
        robot_state = read_robot_state_policy_order(ctrl)
        if not np.array_equal(
            robot_state["motor_errors"], baseline_motor_status
        ):
            raise RuntimeError("等待v期间电机状态字段发生变化")
        maximum_temperature = float(robot_state["motor_temperatures"].max())
        if maximum_temperature >= 65.0 and not ignore_temperature_limit:
            raise RuntimeError(
                f"等待v期间电机温度达到或超过65°C：{maximum_temperature}"
            )
        angular_speed = float(np.linalg.norm(robot_state["base_ang_vel"]))
        if angular_speed >= angular_speed_limit:
            raise RuntimeError(
                f"等待v期间机身角速度过大：{angular_speed:.4f} rad/s"
            )

        ctrl.set_joint(stand_commands)
        if key_reader.read_key() == "v":
            key_reader.clear_pending()
            print("收到 v，启动策略第0帧", flush=True)
            return

        next_tick += control_period
        sleep_time = next_tick - time.perf_counter()
        if sleep_time > 0.0:
            time.sleep(sleep_time)

def run_policy_dry_inference(
    ctrl,
    lowcontrol_py,
    session,
    input_name,
    output_name,
    motion,
    policy_parameters,
    stand_kp,
    stand_kd,
    baseline_motor_status,
    ignore_temperature_limit=False,
    suspended_diagnostic=False,
    duration_seconds=2.0,
):
    """保持SDK站姿，只连续运行ONNX，不发送策略目标。"""
    control_frequency = 50.0
    control_period = 1.0 / control_frequency
    total_steps = int(duration_seconds * control_frequency)
    reference_frame = 0

    robot_state = read_robot_state_policy_order(ctrl)
    motion_start_quat_wxyz = motion["body_quat_w"][
        reference_frame,
        MOTION_ANCHOR_BODY_INDEX,
    ]
    _, yaw_offset = align_robot_yaw_to_motion(
        robot_state["robot_quat_wxyz"],
        motion_start_quat_wxyz,
    )
    yaw_alignment_quat = quat_from_yaw_wxyz(yaw_offset)

    stand_commands = build_motor_commands(
        lowcontrol_py=lowcontrol_py,
        target_pos_policy=SDK_STAND_POS_POLICY,
        kp_policy=stand_kp,
        kd_policy=stand_kd,
    )

    # 空跑不发送策略动作，因此每个周期都只验证“初始一步推理”。
    # last_action固定为0，不能回填未发送到电机的策略action。
    last_action = np.zeros(
        ACTION_DIM,
        dtype=np.float32,
    )
    filtered_joint_velocity = np.zeros(ACTION_DIM, dtype=np.float32)
    action_min = np.full(ACTION_DIM, np.inf, dtype=np.float32)
    action_max = np.full(ACTION_DIM, -np.inf, dtype=np.float32)
    raw_action_min = np.full(
        ACTION_DIM,
        np.inf,
        dtype=np.float32,
    )
    raw_action_max = np.full(
        ACTION_DIM,
        -np.inf,
        dtype=np.float32,
    )
    action_clip_events = 0
    target_min = np.full(ACTION_DIM, np.inf, dtype=np.float32)
    target_max = np.full(ACTION_DIM, -np.inf, dtype=np.float32)
    inference_times_ms = []
    inference_overruns = 0
    previous_policy_target = None
    maximum_target_step = 0.0
    maximum_target_state_delta = 0.0
    maximum_non_foot_target_state_delta = 0.0
    maximum_non_foot_target_state_delta_index = 0
    maximum_raw_joint_speed = 0.0
    maximum_filtered_joint_speed = 0.0
    maximum_foot_position_filter_correction = 0.0

    print("\n开始策略空跑验证")
    print("参考动作固定帧：0")
    print("空跑时间：", duration_seconds, "秒")
    print("策略动作发送到电机：否")
    print(
        "固定last_action范围：",
        float(last_action.min()),
        "到",
        float(last_action.max()),
    )
    print(f"策略action_clip：±{POLICY_ACTION_CLIP}")
    print("策略观测关节位置/速度：直接使用SDK原始反馈")
    print("启动yaw校准角：", np.degrees(yaw_offset), "度")
    dry_run_angular_speed_limit = (
        3.50 if suspended_diagnostic else 0.50
    )
    if suspended_diagnostic:
        print(
            "吊挂诊断：空跑机身角速度仅保留"
            f"{dry_run_angular_speed_limit:.1f}rad/s极端硬停机"
        )

    next_tick = time.perf_counter()

    for step in range(total_steps):
        robot_state = read_robot_state_policy_order(ctrl)

        if not np.array_equal(
            robot_state["motor_errors"],
            baseline_motor_status,
        ):
            raise RuntimeError(
                "策略空跑期间电机状态字段发生变化："
                f"{baseline_motor_status} -> "
                f"{robot_state['motor_errors']}"
            )

        maximum_temperature = float(
            robot_state["motor_temperatures"].max()
        )
        if (
            maximum_temperature >= 65.0
            and not ignore_temperature_limit
        ):
            raise RuntimeError(
                "策略空跑期间电机温度达到或超过65°C："
                f"{maximum_temperature}"
            )

        angular_speed = float(
            np.linalg.norm(robot_state["base_ang_vel"])
        )
        if angular_speed >= dry_run_angular_speed_limit:
            raise RuntimeError(
                "策略空跑期间机身角速度过大："
                f"{angular_speed:.4f} rad/s"
            )

        raw_joint_velocity = robot_state[
            "joint_vel_policy"
        ].astype(np.float32)
        filtered_joint_velocity = raw_joint_velocity

        raw_joint_position = robot_state[
            "joint_pos_policy"
        ].astype(np.float32)
        filtered_joint_position = raw_joint_position.copy()

        foot_position_filter_correction = 0.0
        maximum_foot_position_filter_correction = max(
            maximum_foot_position_filter_correction,
            foot_position_filter_correction,
        )

        maximum_raw_joint_speed = max(
            maximum_raw_joint_speed,
            float(np.max(np.abs(raw_joint_velocity))),
        )
        maximum_filtered_joint_speed = max(
            maximum_filtered_joint_speed,
            float(np.max(np.abs(filtered_joint_velocity))),
        )

        aligned_robot_quat_wxyz = quat_multiply_wxyz(
            yaw_alignment_quat,
            robot_state["robot_quat_wxyz"],
        )
        aligned_robot_quat_wxyz = (
            aligned_robot_quat_wxyz
            / np.linalg.norm(aligned_robot_quat_wxyz)
        ).astype(np.float32)
        observation = build_tracking_observation(
            frame=reference_frame,
            motion=motion,
            policy_parameters=policy_parameters,
            robot_quat_wxyz=aligned_robot_quat_wxyz,
            base_ang_vel=robot_state["base_ang_vel"],
            joint_pos_policy=filtered_joint_position,
            joint_vel_policy=filtered_joint_velocity,
            last_action=last_action,
        )

        inference_start = time.perf_counter()
        raw_actions = session.run(
            [output_name],
            {input_name: observation.reshape(1, OBS_DIM)},
        )[0].reshape(ACTION_DIM).astype(np.float32)
        inference_ms = (
            time.perf_counter() - inference_start
        ) * 1000.0
        inference_times_ms.append(inference_ms)
        if inference_ms >= control_period * 1000.0:
            inference_overruns += 1

        if not np.all(np.isfinite(raw_actions)):
            raise RuntimeError("策略空跑输出中出现NaN或Inf")

        actions = clip_policy_actions(raw_actions)
        raw_action_min = np.minimum(
            raw_action_min,
            raw_actions,
        )
        raw_action_max = np.maximum(
            raw_action_max,
            raw_actions,
        )
        if not np.array_equal(raw_actions, actions):
            action_clip_events += 1

        policy_target = action_to_joint_targets(
            actions,
            policy_parameters,
        )
        action_min = np.minimum(action_min, actions)
        action_max = np.maximum(action_max, actions)
        target_min = np.minimum(target_min, policy_target)
        target_max = np.maximum(target_max, policy_target)

        target_state_delta = np.abs(
            policy_target - robot_state["joint_pos_policy"]
        )
        worst_target_delta_index = int(
            np.argmax(target_state_delta)
        )
        maximum_target_state_delta = max(
            maximum_target_state_delta,
            float(target_state_delta[worst_target_delta_index]),
        )
        non_foot_target_state_delta = target_state_delta.copy()
        non_foot_target_state_delta[FOOT_POLICY_INDICES] = -np.inf
        worst_non_foot_target_delta_index = int(
            np.argmax(non_foot_target_state_delta)
        )
        current_non_foot_target_state_delta = float(
            target_state_delta[worst_non_foot_target_delta_index]
        )
        if (
            current_non_foot_target_state_delta
            > maximum_non_foot_target_state_delta
        ):
            maximum_non_foot_target_state_delta = (
                current_non_foot_target_state_delta
            )
            maximum_non_foot_target_state_delta_index = (
                worst_non_foot_target_delta_index
            )

        if previous_policy_target is not None:
            maximum_target_step = max(
                maximum_target_step,
                float(
                    np.max(
                        np.abs(
                            policy_target
                            - previous_policy_target
                        )
                    )
                ),
            )
        previous_policy_target = policy_target.copy()
        # 空跑期间始终发送SDK站姿，绝不发送policy_target。
        ctrl.set_joint(stand_commands)

        if step % 10 == 0:
            worst_action_index = int(
                np.argmax(np.abs(actions))
            )
            print(
                f"空跑进度：{step / control_frequency:.1f}s，"
                f"推理={inference_ms:.3f}ms，"
                f"action最大={float(actions[worst_action_index]):.4f}"
                f"({POLICY_JOINT_NAMES[worst_action_index]})，"
                f"目标与实机最大差={float(target_state_delta[worst_target_delta_index]):.4f}rad"
                f"({POLICY_JOINT_NAMES[worst_target_delta_index]})，"
                f"SDK原始速度最大="
                f"{float(np.max(np.abs(raw_joint_velocity))):.3f}rad/s，"
                f"最高温度={maximum_temperature:.1f}°C"
            )

        next_tick += control_period
        sleep_time = next_tick - time.perf_counter()
        if sleep_time > 0.0:
            time.sleep(sleep_time)

    inference_times_ms = np.asarray(
        inference_times_ms,
        dtype=np.float64,
    )
    print("\n策略空跑完成")
    print("策略电机命令发送次数：0")
    print(
        "推理耗时平均/最大：",
        f"{float(inference_times_ms.mean()):.3f}/"
        f"{float(inference_times_ms.max()):.3f} ms",
    )
    print("超过20ms次数：", inference_overruns)
    print(
        "策略原始action全局范围：",
        float(raw_action_min.min()),
        "到",
        float(raw_action_max.max()),
    )
    print(
        "策略裁剪后action全局范围：",
        float(action_min.min()),
        "到",
        float(action_max.max()),
    )
    print("action_clip触发周期数：", action_clip_events)
    print(
        "策略目标位置全局范围：",
        float(target_min.min()),
        "到",
        float(target_max.max()),
    )
    print(
        "目标与实体机最大差值：",
        maximum_target_state_delta,
        "rad",
    )
    print(
        "非脚部目标与实体机最大差值：",
        maximum_non_foot_target_state_delta,
        "rad，关节：",
        POLICY_JOINT_NAMES[
            maximum_non_foot_target_state_delta_index
        ],
    )
    print(
        "相邻策略目标最大变化：",
        maximum_target_step,
        "rad",
    )
    print(
        "SDK原始关节速度最大值：",
        maximum_raw_joint_speed,
        "/",
        maximum_filtered_joint_speed,
        "rad/s",
    )
    print("策略观测未使用速度EMA或踝关节位置中值滤波")

    return {
        "maximum_action_abs": max(
            abs(float(raw_action_min.min())),
            abs(float(raw_action_max.max())),
        ),
        "maximum_target_state_delta": (
            maximum_target_state_delta
        ),
        "maximum_non_foot_target_state_delta": (
            maximum_non_foot_target_state_delta
        ),
        "maximum_target_step": maximum_target_step,
        "maximum_inference_ms": float(
            inference_times_ms.max()
        ),
        "inference_overruns": inference_overruns,
    }


def transition_to_motion_start_pose(
    ctrl,
    lowcontrol_py,
    motion,
    policy_kp,
    policy_kd,
    baseline_motor_status,
    target_min_policy,
    target_max_policy,
    ignore_temperature_limit=False,
    ignore_foot_joint_safety=False,
    suspended_diagnostic=False,
    transition_duration=4.0,
):
    """不运行策略，平滑地把实体机对齐到参考动作第0帧。"""
    control_frequency = 50.0
    control_period = 1.0 / control_frequency
    maximum_target_step = (
        POLICY_COMMAND_SPEED_LIMIT_RAD_S * control_period
    )
    start_state = read_robot_state_policy_order(ctrl)
    start_target = start_state["joint_pos_policy"].astype(
        np.float32
    )
    motion_start_target = np.clip(
        motion["joint_pos"][0],
        target_min_policy,
        target_max_policy,
    ).astype(np.float32)
    minimum_transition_duration_for_speed_limit = 1.5 * float(
        np.max(
            np.abs(motion_start_target - start_target)
            / POLICY_COMMAND_SPEED_LIMIT_RAD_S
        )
    )
    transition_duration = max(
        float(transition_duration),
        minimum_transition_duration_for_speed_limit,
    )
    transition_steps = max(
        1,
        int(np.ceil(transition_duration * control_frequency)),
    )
    safety_mask = np.ones(ACTION_DIM, dtype=bool)
    if ignore_foot_joint_safety:
        safety_mask[FOOT_POLICY_INDICES] = False
    transition_angular_speed_limit = (
        3.50 if suspended_diagnostic else 1.50
    )
    transition_feedback_speed_limit = (
        POLICY_FEEDBACK_SPEED_HARD_STOP_RAD_S
        if suspended_diagnostic
        else POLICY_TRANSITION_FEEDBACK_SPEED_LIMIT_RAD_S
    )
    tracking_warning_issued = False

    print("\n第一阶段：策略外姿态对齐")
    print("此阶段不执行ONNX策略，只发送平滑位置目标")
    if suspended_diagnostic:
        print(
            "吊挂诊断：对齐跟踪误差和完成状态只告警；"
            f"关节速度达到{transition_feedback_speed_limit:.1f}rad/s、"
            f"机身角速度达到{transition_angular_speed_limit:.1f}rad/s仍中止"
        )
    print(
        "从实体机当前姿态对齐到参考动作第0帧，"
        f"预计{transition_duration:.2f}秒"
    )

    last_target = start_target.copy()
    next_tick = time.perf_counter()
    for step in range(transition_steps):
        robot_state = read_robot_state_policy_order(ctrl)
        if not np.array_equal(
            robot_state["motor_errors"],
            baseline_motor_status,
        ):
            raise RuntimeError(
                "第0帧对齐期间电机状态字段发生变化："
                f"{baseline_motor_status} -> "
                f"{robot_state['motor_errors']}"
            )

        maximum_temperature = float(
            robot_state["motor_temperatures"].max()
        )
        if (
            maximum_temperature >= 65.0
            and not ignore_temperature_limit
        ):
            raise RuntimeError(
                "第0帧对齐期间电机温度达到或超过65°C："
                f"{maximum_temperature}"
            )

        angular_speed = float(
            np.linalg.norm(robot_state["base_ang_vel"])
        )
        if angular_speed >= transition_angular_speed_limit:
            raise RuntimeError(
                "第0帧对齐期间机身角速度过大："
                f"{angular_speed:.4f} rad/s"
            )

        feedback_speed_abs = np.abs(
            robot_state["joint_vel_policy"]
        )
        safety_feedback_speed_abs = feedback_speed_abs.copy()
        safety_feedback_speed_abs[~safety_mask] = 0.0
        worst_speed_index = int(
            np.argmax(safety_feedback_speed_abs)
        )
        worst_speed = float(
            safety_feedback_speed_abs[worst_speed_index]
        )
        if (
            worst_speed
            >= transition_feedback_speed_limit
        ):
            raise RuntimeError(
                "第0帧对齐期间反馈关节速度过大："
                f"joint={POLICY_JOINT_NAMES[worst_speed_index]}, "
                f"velocity={worst_speed:.4f} rad/s"
            )

        current_position = robot_state[
            "joint_pos_policy"
        ].astype(np.float32)
        lower_position_excess = (
            BUMI_DOCUMENTED_JOINT_MIN - current_position
        )
        upper_position_excess = (
            current_position - BUMI_DOCUMENTED_JOINT_MAX
        )
        position_excess = np.maximum(
            lower_position_excess,
            upper_position_excess,
        )
        position_excess[~safety_mask] = -np.inf
        worst_position_index = int(np.argmax(position_excess))
        if (
            position_excess[worst_position_index]
            > POLICY_POSITION_FEEDBACK_TOLERANCE_RAD
        ):
            raise RuntimeError(
                "第0帧对齐期间实体关节位置超出文档范围："
                f"joint={POLICY_JOINT_NAMES[worst_position_index]}, "
                f"current={float(current_position[worst_position_index]):.4f}"
            )

        progress = (step + 1) / transition_steps
        smooth_progress = (
            progress * progress * (3.0 - 2.0 * progress)
        )
        desired_target = (
            start_target
            + smooth_progress
            * (motion_start_target - start_target)
        ).astype(np.float32)
        command_target = np.clip(
            desired_target,
            last_target - maximum_target_step,
            last_target + maximum_target_step,
        ).astype(np.float32)
        command_target = np.clip(
            command_target,
            target_min_policy,
            target_max_policy,
        ).astype(np.float32)

        tracking_error = np.abs(
            command_target - current_position
        )
        safety_tracking_error = tracking_error.copy()
        safety_tracking_error[~safety_mask] = 0.0
        worst_tracking_index = int(
            np.argmax(safety_tracking_error)
        )
        worst_tracking_error = float(
            safety_tracking_error[worst_tracking_index]
        )
        if worst_tracking_error >= 0.30:
            tracking_error_message = (
                "第0帧对齐期间关节未能跟随平滑目标："
                f"joint={POLICY_JOINT_NAMES[worst_tracking_index]}, "
                f"error={worst_tracking_error:.4f} rad"
            )
            if suspended_diagnostic:
                if not tracking_warning_issued:
                    print("警告（吊挂诊断不终止）：" + tracking_error_message)
                    tracking_warning_issued = True
            else:
                raise RuntimeError(tracking_error_message)

        commands = build_motor_commands(
            lowcontrol_py=lowcontrol_py,
            target_pos_policy=command_target,
            kp_policy=policy_kp,
            kd_policy=policy_kd,
        )
        ctrl.set_joint(commands)
        last_target = command_target.copy()

        if step % 10 == 0 or step == transition_steps - 1:
            print(
                f"第0帧对齐：{step / control_frequency:.1f}s，"
                f"进度={smooth_progress:.3f}，"
                f"最大跟踪误差={worst_tracking_error:.4f}rad，"
                f"最大关节速度={worst_speed:.3f}rad/s，"
                f"机身角速度={angular_speed:.3f}rad/s，"
                f"温度={maximum_temperature:.1f}°C"
            )

        next_tick += control_period
        sleep_time = next_tick - time.perf_counter()
        if sleep_time > 0.0:
            time.sleep(sleep_time)

    final_state = read_robot_state_policy_order(ctrl)
    final_error = np.abs(
        motion_start_target - final_state["joint_pos_policy"]
    )
    safety_final_error = final_error.copy()
    safety_final_error[~safety_mask] = 0.0
    worst_final_index = int(np.argmax(safety_final_error))
    worst_final_error = float(
        safety_final_error[worst_final_index]
    )
    final_speed_abs = np.abs(
        final_state["joint_vel_policy"]
    )
    final_speed_abs[~safety_mask] = 0.0
    worst_final_speed_index = int(np.argmax(final_speed_abs))
    worst_final_speed = float(
        final_speed_abs[worst_final_speed_index]
    )
    final_angular_speed = float(
        np.linalg.norm(final_state["base_ang_vel"])
    )
    if worst_final_error > 0.10:
        final_error_message = (
            "第0帧对齐完成后误差仍大于0.10rad："
            f"joint={POLICY_JOINT_NAMES[worst_final_index]}, "
            f"error={worst_final_error:.4f} rad"
        )
        if suspended_diagnostic:
            print("警告（吊挂诊断继续）：" + final_error_message)
        else:
            raise RuntimeError(final_error_message + "，拒绝启动策略")
    if worst_final_speed > 0.50:
        final_speed_message = (
            "第0帧对齐完成后关节仍未稳定："
            f"joint={POLICY_JOINT_NAMES[worst_final_speed_index]}, "
            f"velocity={worst_final_speed:.4f} rad/s"
        )
        if suspended_diagnostic:
            print("警告（吊挂诊断继续）：" + final_speed_message)
        else:
            raise RuntimeError(final_speed_message + "，拒绝启动策略")
    if final_angular_speed > 0.50:
        final_angular_speed_message = (
            "第0帧对齐完成后机身仍未稳定："
            f"{final_angular_speed:.4f} rad/s"
        )
        if suspended_diagnostic:
            print("警告（吊挂诊断继续）：" + final_angular_speed_message)
        else:
            raise RuntimeError(
                final_angular_speed_message + "，拒绝启动策略"
            )

    print(
        "第0帧对齐检查通过："
        f"最大误差={worst_final_error:.4f}rad，"
        f"最大关节速度={worst_final_speed:.4f}rad/s，"
        f"机身角速度={final_angular_speed:.4f}rad/s"
    )
    return motion_start_target, final_state


def run_policy_motion(
    ctrl,
    lowcontrol_py,
    session,
    input_name,
    output_name,
    motion,
    policy_parameters,
    stand_kp,
    stand_kd,
    policy_kp,
    policy_kd,
    baseline_motor_status,
    key_reader,
    ignore_temperature_limit=False,
    ignore_foot_joint_safety=False,
    arm_target_offset=0.0,
    limit_policy_target_rate=False,
    no_position_clip=False,
    suspended_diagnostic=False,
):
    """平滑进入策略第0帧，等待c后运行完整动作。"""
    control_frequency = 50.0
    control_period = 1.0 / control_frequency
    active_frame_count = motion["joint_pos"].shape[0]
    motion_duration = active_frame_count / control_frequency
    return_duration = 1.0
    startup_duration = 1.0
    startup_steps = max(1, int(np.ceil(startup_duration * control_frequency)))
    reference_frame = 0
    arm_target_offset = float(arm_target_offset)
    if not 0.0 <= arm_target_offset <= 1.80:
        raise ValueError(
            "arm_target_offset 必须在[0, 1.8]范围内"
        )
    maximum_target_step = (
        POLICY_COMMAND_SPEED_LIMIT_RAD_S
        * control_period
    )
    support_tracking_error_limit = 1.5
    arm_tracking_error_limit = 1.20
    maximum_action_abs_limit = 9.0
    angular_speed_warning_limit = 1.50
    angular_speed_emergency_limit = 7.0
    angular_speed_warning_issued = False
    observe_action_warning_issued = False
    support_tracking_warning_issued = False
    arm_tracking_warning_issued = False
    diagnostic_speed_warning_issued = False

    non_foot_mask = np.ones(ACTION_DIM, dtype=bool)
    non_foot_mask[FOOT_POLICY_INDICES] = False
    support_non_foot_indices = np.setdiff1d(
        STANDING_SUPPORT_POLICY_INDICES,
        FOOT_POLICY_INDICES,
        assume_unique=True,
    )
    arm_policy_indices = np.setdiff1d(
        np.arange(ACTION_DIM, dtype=np.int64),
        STANDING_SUPPORT_POLICY_INDICES,
        assume_unique=True,
    )
    target_min_policy = BUMI_DOCUMENTED_JOINT_MIN.copy()
    target_max_policy = BUMI_DOCUMENTED_JOINT_MAX.copy()
    if arm_target_offset > 0.0:
        target_min_policy[arm_policy_indices] = np.maximum(
            target_min_policy[arm_policy_indices],
            (
                SDK_STAND_POS_POLICY[arm_policy_indices]
                - arm_target_offset
            ),
        )
        target_max_policy[arm_policy_indices] = np.minimum(
            target_max_policy[arm_policy_indices],
            (
                SDK_STAND_POS_POLICY[arm_policy_indices]
                + arm_target_offset
            ),
        )

    print("\n即将进入策略第0帧")
    print(
        f"先用{startup_duration:.1f}秒从SDK站姿平滑接管，"
        "随后保持策略第0帧；按 c 后才推进完整动作"
    )
    print(
        f"完整动作共{active_frame_count}帧，按50Hz运行"
        f"约{motion_duration:.2f}秒"
    )
    if no_position_clip:
        print(
            "警告：正式策略目标的Bumi文档位置裁剪已关闭；"
            "action仍按策略设置裁剪，返回站姿仍受文档范围约束"
        )
        print("实体关节反馈位置越界检查仍启用；建议仅在可靠吊挂下验证")
    else:
        print(
            "策略目标位置硬限位："
            "Bumi使用文档第47-48页各关节MotorCmd.pos范围"
        )
    if arm_target_offset > 0.0:
        print(
            "额外手臂相对SDK站姿限幅："
            f"±{arm_target_offset:.2f} rad"
        )
    else:
        print("额外手臂相对站姿限幅：关闭")
    if limit_policy_target_rate:
        print(
            "策略目标命令限速：已启用；"
            "腿/腰/脚 14.00 rad/s，手臂 10.00 rad/s"
        )
    else:
        print(
            "策略目标命令限速：仅启动接管阶段启用；之后按训练及"
            "Booster语义发送 default_joint_pos + action * action_scale"
        )
    print(f"策略action_clip：±{POLICY_ACTION_CLIP}")
    print(
        "支撑关节/手臂跟踪误差告警阈值："
        f"{support_tracking_error_limit:.2f}/"
        f"{arm_tracking_error_limit:.2f} rad"
    )
    print("原始action绝对值达到6.0时只告警，仍执行action_clip")
    if suspended_diagnostic:
        print(
            "反馈关节速度："
            f">={POLICY_FEEDBACK_SPEED_EMERGENCY_RAD_S:.1f}rad/s只警告，"
            f">={POLICY_FEEDBACK_SPEED_HARD_STOP_RAD_S:.1f}rad/s硬停机保留"
        )
    else:
        print(
            "反馈关节速度失控兜底："
            f"{POLICY_FEEDBACK_SPEED_EMERGENCY_RAD_S:.1f}-"
            f"{POLICY_FEEDBACK_SPEED_HARD_STOP_RAD_S:.1f} rad/s需连续"
            f"{POLICY_FEEDBACK_SPEED_CONFIRM_FRAMES}帧确认，"
            f">={POLICY_FEEDBACK_SPEED_HARD_STOP_RAD_S:.1f} rad/s立即终止"
        )
    if ignore_foot_joint_safety:
        if no_position_clip:
            print("脚部反馈速度/位置终止和主动目标文档位置裁剪：关闭")
        else:
            print(
                "脚部反馈速度/位置终止：关闭；"
                "主动目标仍受Bumi文档位置范围约束"
            )
    print(
        "机身角速度仅保留极端兜底："
        f"{angular_speed_emergency_limit:.1f} rad/s"
    )
    print("动作结束后用至少1秒、同一速度限制平滑返回SDK站姿")

    # 空跑结束时仍在发送SDK站姿。以最后的实际命令为起点启动策略，
    # 避免让没有ONNX反馈的第0帧位置插值承担站立控制。
    last_command_target = SDK_STAND_POS_POLICY.copy()
    startup_anchor_target = last_command_target.copy()
    startup_rate_limit_active = True
    robot_state = read_robot_state_policy_order(ctrl)

    motion_start_quat_wxyz = motion["body_quat_w"][
        reference_frame,
        MOTION_ANCHOR_BODY_INDEX,
    ]
    _, yaw_offset = align_robot_yaw_to_motion(
        robot_state["robot_quat_wxyz"],
        motion_start_quat_wxyz,
    )
    yaw_alignment_quat = quat_from_yaw_wxyz(yaw_offset)

    # 与训练/Sim2Sim一致：策略启动后的首次观测使用全0 last_action。
    last_action = np.zeros(
        ACTION_DIM,
        dtype=np.float32,
    )
    maximum_sent_target_step = 0.0
    maximum_non_foot_tracking_error = 0.0
    maximum_inference_ms = 0.0
    limited_target_events = 0
    action_clip_events = 0
    maximum_raw_action_abs = 0.0
    maximum_feedback_joint_speed = 0.0
    feedback_speed_exceed_count = 0
    maximum_joint_tau_abs = 0.0
    minimum_gravity_similarity = 1.0

    print("\n启动ONNX策略第0帧推理和控制")
    next_tick = time.perf_counter()
    step = 0
    motion_step = None

    while True:
        in_startup = step < startup_steps
        current_reference_frame = (
            0 if motion_step is None else motion_step
        )
        if in_startup:
            phase_name = "策略接管"
            phase_step = step
        elif motion_step is None:
            phase_name = "第0帧保持"
            phase_step = step - startup_steps
        else:
            phase_name = "策略动作"
            phase_step = motion_step
        phase_time = phase_step / control_frequency

        robot_state = read_robot_state_policy_order(ctrl)
        worst_tau_index = int(
            np.argmax(np.abs(robot_state["joint_tau_policy"]))
        )
        joint_tau_abs = float(
            abs(robot_state["joint_tau_policy"][worst_tau_index])
        )
        maximum_joint_tau_abs = max(
            maximum_joint_tau_abs,
            joint_tau_abs,
        )

        if not np.array_equal(
            robot_state["motor_errors"],
            baseline_motor_status,
        ):
            raise RuntimeError(
                "策略运行期间电机状态字段发生变化："
                f"{baseline_motor_status} -> "
                f"{robot_state['motor_errors']}"
            )

        maximum_temperature = float(
            robot_state["motor_temperatures"].max()
        )
        if (
            maximum_temperature >= 65.0
            and not ignore_temperature_limit
        ):
            raise RuntimeError(
                "策略运行期间电机温度达到或超过65°C："
                f"{maximum_temperature}"
            )

        angular_speed = float(
            np.linalg.norm(robot_state["base_ang_vel"])
        )
        if angular_speed >= angular_speed_emergency_limit:
            raise RuntimeError(
                "策略主动阶段触发极端机身角速度兜底："
                f"{angular_speed:.4f} rad/s"
            )
        if (
            angular_speed >= angular_speed_warning_limit
            and not angular_speed_warning_issued
        ):
            print(
                "警告（不终止）：策略主动阶段机身角速度较大："
                f"{angular_speed:.4f} rad/s"
            )
            angular_speed_warning_issued = True

        feedback_joint_speed_abs = np.abs(
            robot_state["joint_vel_policy"]
        )
        maximum_feedback_joint_speed = max(
            maximum_feedback_joint_speed,
            float(np.max(feedback_joint_speed_abs)),
        )
        safety_feedback_joint_speed_abs = (
            feedback_joint_speed_abs.copy()
        )
        if ignore_foot_joint_safety:
            safety_feedback_joint_speed_abs[
                FOOT_POLICY_INDICES
            ] = 0.0
        worst_feedback_speed_index = int(
            np.argmax(safety_feedback_joint_speed_abs)
        )
        feedback_joint_speed = float(
            safety_feedback_joint_speed_abs[
                worst_feedback_speed_index
            ]
        )
        if feedback_joint_speed >= POLICY_FEEDBACK_SPEED_HARD_STOP_RAD_S:
            raise RuntimeError(
                "策略主动阶段触发关节速度硬兜底："
                f"joint={POLICY_JOINT_NAMES[worst_feedback_speed_index]}, "
                f"motor_id="
                f"{int(POLICY_TO_MOTOR_ID[worst_feedback_speed_index])}, "
                f"velocity={feedback_joint_speed:.4f} rad/s"
            )
        if (
            feedback_joint_speed >= POLICY_FEEDBACK_SPEED_EMERGENCY_RAD_S
            and suspended_diagnostic
        ):
            if not diagnostic_speed_warning_issued:
                print(
                    "警告（吊挂诊断不终止）：反馈关节速度超过软阈值："
                    f"joint={POLICY_JOINT_NAMES[worst_feedback_speed_index]}, "
                    f"velocity={feedback_joint_speed:.4f} rad/s"
                )
                diagnostic_speed_warning_issued = True
        elif feedback_joint_speed >= POLICY_FEEDBACK_SPEED_EMERGENCY_RAD_S:
            feedback_speed_exceed_count += 1
            if (
                feedback_speed_exceed_count
                >= POLICY_FEEDBACK_SPEED_CONFIRM_FRAMES
            ):
                raise RuntimeError(
                    "策略主动阶段触发关节速度失控兜底："
                    f"连续{feedback_speed_exceed_count}帧超限，"
                    f"joint={POLICY_JOINT_NAMES[worst_feedback_speed_index]}, "
                    f"motor_id="
                    f"{int(POLICY_TO_MOTOR_ID[worst_feedback_speed_index])}, "
                    f"velocity={feedback_joint_speed:.4f} rad/s"
                )
            print(
                "警告（等待下一帧确认）：反馈关节速度超过软阈值："
                f"joint={POLICY_JOINT_NAMES[worst_feedback_speed_index]}, "
                f"velocity={feedback_joint_speed:.4f} rad/s"
            )
        else:
            feedback_speed_exceed_count = 0

        raw_joint_velocity = robot_state[
            "joint_vel_policy"
        ].astype(np.float32)

        raw_joint_position = robot_state[
            "joint_pos_policy"
        ].astype(np.float32)
        lower_position_excess = (
            BUMI_DOCUMENTED_JOINT_MIN
            - raw_joint_position
        )
        upper_position_excess = (
            raw_joint_position
            - BUMI_DOCUMENTED_JOINT_MAX
        )
        position_excess = np.maximum(
            lower_position_excess,
            upper_position_excess,
        )
        if ignore_foot_joint_safety:
            position_excess[FOOT_POLICY_INDICES] = -np.inf
        worst_position_excess_index = int(
            np.argmax(position_excess)
        )
        if (
            position_excess[worst_position_excess_index]
            > POLICY_POSITION_FEEDBACK_TOLERANCE_RAD
        ):
            raise RuntimeError(
                "策略主动阶段实体关节位置超出Bumi文档范围："
                f"joint="
                f"{POLICY_JOINT_NAMES[worst_position_excess_index]}, "
                f"motor_id="
                f"{int(POLICY_TO_MOTOR_ID[worst_position_excess_index])}, "
                f"current="
                f"{float(raw_joint_position[worst_position_excess_index]):.4f}, "
                f"range=["
                f"{float(BUMI_DOCUMENTED_JOINT_MIN[worst_position_excess_index]):.4f}, "
                f"{float(BUMI_DOCUMENTED_JOINT_MAX[worst_position_excess_index]):.4f}]"
            )
        aligned_robot_quat_wxyz = quat_multiply_wxyz(
            yaw_alignment_quat,
            robot_state["robot_quat_wxyz"],
        )
        aligned_robot_quat_wxyz = (
            aligned_robot_quat_wxyz
            / np.linalg.norm(aligned_robot_quat_wxyz)
        ).astype(np.float32)

        reference_quat_wxyz = motion["body_quat_w"][
            current_reference_frame,
            MOTION_ANCHOR_BODY_INDEX,
        ]
        gravity_similarity = projected_gravity_similarity(
            aligned_robot_quat_wxyz,
            reference_quat_wxyz,
        )
        minimum_gravity_similarity = min(
            minimum_gravity_similarity,
            gravity_similarity,
        )
        if gravity_similarity < 0.50:
            raise RuntimeError(
                "策略主动阶段触发Booster同类姿态兜底："
                f"projected-gravity similarity={gravity_similarity:.4f}"
            )

        observation = build_tracking_observation(
            frame=current_reference_frame,
            motion=motion,
            policy_parameters=policy_parameters,
            robot_quat_wxyz=aligned_robot_quat_wxyz,
            base_ang_vel=robot_state["base_ang_vel"],
            joint_pos_policy=raw_joint_position,
            joint_vel_policy=raw_joint_velocity,
            last_action=last_action,
        )

        inference_start = time.perf_counter()
        raw_actions = session.run(
            [output_name],
            {input_name: observation.reshape(1, OBS_DIM)},
        )[0].reshape(ACTION_DIM).astype(np.float32)
        inference_ms = (
            time.perf_counter() - inference_start
        ) * 1000.0
        maximum_inference_ms = max(
            maximum_inference_ms,
            inference_ms,
        )
        if inference_ms >= control_period * 1000.0:
            raise RuntimeError(
                "策略运行推理超过20ms："
                f"{inference_ms:.3f}ms"
            )
        if not np.all(np.isfinite(raw_actions)):
            raise RuntimeError("策略运行输出中出现NaN或Inf")

        actions = clip_policy_actions(raw_actions)
        if not np.array_equal(raw_actions, actions):
            action_clip_events += 1

        worst_raw_action_index = int(
            np.argmax(np.abs(raw_actions))
        )
        maximum_raw_action_abs_current = float(
            abs(raw_actions[worst_raw_action_index])
        )
        maximum_raw_action_abs = max(
            maximum_raw_action_abs,
            maximum_raw_action_abs_current,
        )
        worst_action_index = int(
            np.argmax(np.abs(actions))
        )
        maximum_action_abs = float(
            abs(actions[worst_action_index])
        )
        if (
            maximum_raw_action_abs_current
            >= maximum_action_abs_limit
        ):
            action_message = (
                "策略主动阶段原始action绝对值过大："
                f"joint={POLICY_JOINT_NAMES[worst_raw_action_index]}, "
                f"raw_action="
                f"{float(raw_actions[worst_raw_action_index]):.4f}, "
                f"clipped_action="
                f"{float(actions[worst_raw_action_index]):.4f}, "
                f"frame={current_reference_frame}"
            )
            if not observe_action_warning_issued:
                print("警告（不终止）：" + action_message)
                observe_action_warning_issued = True

        raw_policy_target = action_to_joint_targets(
            actions,
            policy_parameters,
        )
        if no_position_clip:
            limited_policy_target = raw_policy_target
        else:
            limited_policy_target = np.clip(
                raw_policy_target,
                target_min_policy,
                target_max_policy,
            ).astype(np.float32)
            if not np.allclose(
                raw_policy_target,
                limited_policy_target,
                atol=1.0e-6,
            ):
                limited_target_events += 1

        if in_startup:
            startup_progress = (step + 1) / startup_steps
            startup_smooth = (
                startup_progress
                * startup_progress
                * (3.0 - 2.0 * startup_progress)
            )
            desired_command_target = (
                startup_anchor_target
                + startup_smooth
                * (limited_policy_target - startup_anchor_target)
            ).astype(np.float32)
            command_kp = policy_kp.copy()
            command_kd = policy_kd.copy()
            command_kp[ANKLE_PITCH_POLICY_INDICES] = (
                stand_kp[ANKLE_PITCH_POLICY_INDICES]
                + startup_smooth
                * (
                    policy_kp[ANKLE_PITCH_POLICY_INDICES]
                    - stand_kp[ANKLE_PITCH_POLICY_INDICES]
                )
            )
            command_kd[ANKLE_PITCH_POLICY_INDICES] = (
                stand_kd[ANKLE_PITCH_POLICY_INDICES]
                + startup_smooth
                * (
                    policy_kd[ANKLE_PITCH_POLICY_INDICES]
                    - stand_kd[ANKLE_PITCH_POLICY_INDICES]
                )
            )
        else:
            desired_command_target = limited_policy_target
            command_kp = policy_kp
            command_kd = policy_kd

        if limit_policy_target_rate or startup_rate_limit_active:
            command_target = np.clip(
                desired_command_target,
                last_command_target - maximum_target_step,
                last_command_target + maximum_target_step,
            ).astype(np.float32)
        else:
            command_target = desired_command_target.copy()
        if (
            not in_startup
            and np.allclose(command_target, desired_command_target, atol=1.0e-6)
        ):
            startup_rate_limit_active = False
        sent_target_step = float(
            np.max(
                np.abs(command_target - last_command_target)
            )
        )
        maximum_sent_target_step = max(
            maximum_sent_target_step,
            sent_target_step,
        )

        tracking_error = np.abs(
            command_target - raw_joint_position
        )
        non_foot_tracking_error = float(
            np.max(tracking_error[non_foot_mask])
        )
        worst_non_foot_local_index = int(
            np.argmax(tracking_error[non_foot_mask])
        )
        non_foot_indices = np.flatnonzero(non_foot_mask)
        worst_non_foot_index = int(
            non_foot_indices[worst_non_foot_local_index]
        )
        support_worst_local_index = int(
            np.argmax(tracking_error[support_non_foot_indices])
        )
        support_worst_index = int(
            support_non_foot_indices[support_worst_local_index]
        )
        support_tracking_error = float(
            tracking_error[support_worst_index]
        )
        arm_worst_local_index = int(
            np.argmax(tracking_error[arm_policy_indices])
        )
        arm_worst_index = int(
            arm_policy_indices[arm_worst_local_index]
        )
        arm_tracking_error = float(
            tracking_error[arm_worst_index]
        )
        maximum_non_foot_tracking_error = max(
            maximum_non_foot_tracking_error,
            non_foot_tracking_error,
        )
        if support_tracking_error >= support_tracking_error_limit:
            support_error_message = (
                "策略主动阶段支撑关节跟踪误差过大："
                f"joint={POLICY_JOINT_NAMES[support_worst_index]}, "
                f"motor_id={int(POLICY_TO_MOTOR_ID[support_worst_index])}, "
                f"error={support_tracking_error:.4f} rad, "
                f"target={float(command_target[support_worst_index]):.4f}, "
                f"current={float(raw_joint_position[support_worst_index]):.4f}"
            )
            if not support_tracking_warning_issued:
                print("警告（不终止）：" + support_error_message)
                support_tracking_warning_issued = True
        if arm_tracking_error >= arm_tracking_error_limit:
            arm_error_message = (
                "策略主动阶段手臂关节跟踪误差过大："
                f"joint={POLICY_JOINT_NAMES[arm_worst_index]}, "
                f"motor_id={int(POLICY_TO_MOTOR_ID[arm_worst_index])}, "
                f"error={arm_tracking_error:.4f} rad, "
                f"target={float(command_target[arm_worst_index]):.4f}, "
                f"current={float(raw_joint_position[arm_worst_index]):.4f}"
            )
            if not arm_tracking_warning_issued:
                print("警告（不终止）：" + arm_error_message)
                arm_tracking_warning_issued = True
        # 与训练和Booster一致：回填上一周期策略输出，而不是从电机目标反算。
        last_action = actions.copy()
        commands = build_motor_commands(
            lowcontrol_py=lowcontrol_py,
            target_pos_policy=command_target,
            kp_policy=command_kp,
            kd_policy=command_kd,
        )
        ctrl.set_joint(commands)

        last_command_target = command_target.copy()

        report_interval = 250 if not in_startup and motion_step is None else 10
        if step % report_interval == 0:
            print(
                f"{phase_name}：{phase_time:.1f}s，"
                f"frame={current_reference_frame}，"
                f"原始action最大="
                f"{float(raw_actions[worst_raw_action_index]):.4f}"
                f"({POLICY_JOINT_NAMES[worst_raw_action_index]})，"
                f"裁剪action最大="
                f"{float(actions[worst_action_index]):.4f}"
                f"({POLICY_JOINT_NAMES[worst_action_index]})，"
                f"发送步长={sent_target_step:.4f}rad，"
                f"非脚部跟踪误差={non_foot_tracking_error:.4f}rad"
                f"({POLICY_JOINT_NAMES[worst_non_foot_index]})，"
                f"支撑/手臂误差="
                f"{support_tracking_error:.4f}/"
                f"{arm_tracking_error:.4f}rad，"
                f"最大关节速度={feedback_joint_speed:.3f}rad/s"
                f"({POLICY_JOINT_NAMES[worst_feedback_speed_index]})，"
                f"机身角速度={angular_speed:.3f}rad/s，"
                f"姿态相似度={gravity_similarity:.3f}，"
                f"反馈力矩最大={joint_tau_abs:.2f}"
                f"({POLICY_JOINT_NAMES[worst_tau_index]})，"
                f"温度={maximum_temperature:.1f}°C"
            )

        next_tick += control_period
        sleep_time = next_tick - time.perf_counter()
        if sleep_time > 0.0:
            time.sleep(sleep_time)

        if in_startup:
            # 提前输入的c无效，必须等第0帧接管完成后再次按下。
            key_reader.read_key()
            if step + 1 == startup_steps:
                key_reader.clear_pending()
                print(
                    "策略第0帧已接管并持续保持；按 c 开始完整动作，"
                    "Ctrl+C 停止",
                    flush=True,
                )
        elif motion_step is None:
            if key_reader.read_key() == "c":
                key_reader.clear_pending()
                motion_step = 0
                print("收到 c，开始从第0帧推进完整动作", flush=True)
        else:
            motion_step += 1
            if motion_step >= active_frame_count:
                break
        step += 1

    print(
        f"\n完整动作共{active_frame_count}帧运行完成，"
        "开始返回SDK站姿"
    )
    return_start_target = last_command_target.copy()
    minimum_return_duration_for_speed_limit = 1.5 * float(
        np.max(
            np.abs(
                SDK_STAND_POS_POLICY - return_start_target
            )
            / POLICY_COMMAND_SPEED_LIMIT_RAD_S
        )
    )
    return_duration = max(
        return_duration,
        minimum_return_duration_for_speed_limit,
    )
    return_steps = max(
        1,
        int(np.ceil(return_duration * control_frequency)),
    )
    print(f"返回站姿时间：{return_duration:.2f}秒")
    next_tick = time.perf_counter()

    for step in range(return_steps):
        return_progress = (step + 1) / return_steps
        return_smooth = (
            return_progress
            * return_progress
            * (3.0 - 2.0 * return_progress)
        )
        return_target = (
            return_start_target
            + return_smooth
            * (
                SDK_STAND_POS_POLICY
                - return_start_target
            )
        ).astype(np.float32)
        return_target = np.clip(
            return_target,
            last_command_target - maximum_target_step,
            last_command_target + maximum_target_step,
        ).astype(np.float32)
        return_target = np.clip(
            return_target,
            BUMI_DOCUMENTED_JOINT_MIN,
            BUMI_DOCUMENTED_JOINT_MAX,
        ).astype(np.float32)
        return_kp = policy_kp.copy()
        return_kd = policy_kd.copy()
        return_kp[ANKLE_PITCH_POLICY_INDICES] = (
            policy_kp[ANKLE_PITCH_POLICY_INDICES]
            + return_smooth
            * (
                stand_kp[ANKLE_PITCH_POLICY_INDICES]
                - policy_kp[ANKLE_PITCH_POLICY_INDICES]
            )
        )
        return_kd[ANKLE_PITCH_POLICY_INDICES] = (
            policy_kd[ANKLE_PITCH_POLICY_INDICES]
            + return_smooth
            * (
                stand_kd[ANKLE_PITCH_POLICY_INDICES]
                - policy_kd[ANKLE_PITCH_POLICY_INDICES]
            )
        )
        commands = build_motor_commands(
            lowcontrol_py=lowcontrol_py,
            target_pos_policy=return_target,
            kp_policy=return_kp,
            kd_policy=return_kd,
        )
        ctrl.set_joint(commands)
        last_command_target = return_target.copy()

        next_tick += control_period
        sleep_time = next_tick - time.perf_counter()
        if sleep_time > 0.0:
            time.sleep(sleep_time)

    print("策略动作运行完成，已返回SDK站姿")
    print(
        f"action_clip：±{POLICY_ACTION_CLIP}，"
        f"触发周期数：{action_clip_events}"
    )
    print("原始action最大绝对值：", maximum_raw_action_abs)
    print("策略目标限幅触发周期数：", limited_target_events)
    print(
        "实际发送的相邻目标最大变化：",
        maximum_sent_target_step,
        "rad",
    )
    print(
        "非脚部关节最大跟踪误差：",
        maximum_non_foot_tracking_error,
        "rad",
    )
    print(
        "反馈关节速度最大值：",
        maximum_feedback_joint_speed,
        "rad/s",
    )
    print("反馈关节力矩绝对值最大值：", maximum_joint_tau_abs)
    print("最小projected-gravity姿态相似度：", minimum_gravity_similarity)
    print("最大推理耗时：", maximum_inference_ms, "ms")


def run_deployment(
    policy_parameters,
    ignore_temperature_limit=True,
    ignore_foot_joint_safety=True,
    gain_scale=1.0,
    arm_target_offset=0.0,
    limit_policy_target_rate=False,
    no_position_clip=True,
    suspended_diagnostic=True,
    session=None,
    input_name=None,
    output_name=None,
    motion=None,
):
    gain_scale = float(gain_scale)
    if not 0.0 < gain_scale <= 1.0:
        raise ValueError(
            "gain_scale 必须在 (0, 1] 范围内"
        )
    if not sys.stdin.isatty():
        raise RuntimeError("按v/c控制部署需要在交互式Linux终端运行")

    lowcontrol_py = load_lowcontrol_module()
    ctrl = lowcontrol_py.LowController.instance()

    validate_runtime_joint_mapping(ctrl)

    if ignore_foot_joint_safety:
        print(
            "警告：本次部署不使用脚部关节的速度和位置误差终止：",
            ", ".join(
                POLICY_JOINT_NAMES[index]
                for index in FOOT_POLICY_INDICES
            ),
        )
    if suspended_diagnostic:
        print(
            "警告：已启用最大放宽的吊挂诊断模式；"
            "普通预检、软速度和跟踪误差仅记录，硬兜底仍生效"
        )

    print("\n即将进入低层模式并过渡到SDK站姿")
    print("即将首次调用set_joint()")
    print("站姿过渡时间：4秒")
    print("结束后自动发送阻尼命令")

    initialized = False
    exit_code = 0

    try:
        if not ctrl.init():
            raise RuntimeError(
                "LowController初始化失败"
            )

        initialized = True

        print("等待第一帧完整机器人状态...")

        robot_state = wait_for_first_valid_robot_state(
            ctrl,
            timeout_seconds=3.0,
            ignore_temperature_limit=(
                ignore_temperature_limit
            ),
        )

        initial_joint_pos = robot_state[
            "joint_pos_policy"
        ].copy()

        baseline_motor_status = robot_state[
            "motor_errors"
        ].copy()

        # 使用SDK站姿过渡示例中的接管增益。
        # 初始接管时使用低增益，再过渡到策略增益。
        takeover_kp = np.full(
            ACTION_DIM,
            10.0,
            dtype=np.float32,
        )
        takeover_kp[
            STANDING_SUPPORT_POLICY_INDICES
        ] = 15.0

        takeover_kd = np.full(
            ACTION_DIM,
            0.5,
            dtype=np.float32,
        )
        takeover_kd[
            STANDING_SUPPORT_POLICY_INDICES
        ] = 0.8

        target_kp = np.maximum(
            takeover_kp,
            policy_parameters[
                "joint_stiffness"
            ] * gain_scale,
        ).astype(np.float32)

        target_kd = np.maximum(
            takeover_kd,
            policy_parameters[
                "joint_damping"
            ] * gain_scale,
        ).astype(np.float32)

        stand_kp = target_kp.copy()
        stand_kd = target_kd.copy()
        stand_kp[ANKLE_PITCH_POLICY_INDICES] = np.maximum(
            stand_kp[ANKLE_PITCH_POLICY_INDICES],
            SDK_STAND_ANKLE_PITCH_KP,
        )
        stand_kd[ANKLE_PITCH_POLICY_INDICES] = np.maximum(
            stand_kd[ANKLE_PITCH_POLICY_INDICES],
            SDK_STAND_ANKLE_PITCH_KD,
        )

        commands = build_motor_commands(
            lowcontrol_py=lowcontrol_py,
            target_pos_policy=initial_joint_pos,
            kp_policy=takeover_kp,
            kd_policy=takeover_kd,
        )

        # 第一帧有效状态一到，立即把当前位置作为目标位置。
        ctrl.set_joint(commands)

        print("已经发送第一条低层接管命令")
        print(
            "目标训练增益比例：",
            f"{gain_scale:.2f}",
        )
        print(
            "初始接管kp范围：",
            float(takeover_kp.min()),
            "到",
            float(takeover_kp.max()),
        )
        print(
            "初始接管kd范围：",
            float(takeover_kd.min()),
            "到",
            float(takeover_kd.max()),
        )
        print(
            "目标kp范围：",
            float(target_kp.min()),
            "到",
            float(target_kp.max()),
        )
        print(
            "目标kd范围：",
            float(target_kd.min()),
            "到",
            float(target_kd.max()),
        )
        print(
            "SDK站姿左右踝pitch kp/kd：",
            float(stand_kp[ANKLE_PITCH_POLICY_INDICES][0]),
            "/",
            float(stand_kd[ANKLE_PITCH_POLICY_INDICES][0]),
            "；策略阶段仍为",
            float(target_kp[ANKLE_PITCH_POLICY_INDICES][0]),
            "/",
            float(target_kd[ANKLE_PITCH_POLICY_INDICES][0]),
        )
        print(
            "初始最大温度：",
            float(
                robot_state[
                    "motor_temperatures"
                ].max()
            ),
        )
        print("开始底层接管")

        control_frequency = 50.0
        control_period = 1.0 / control_frequency
        gain_ramp_duration = 0.20
        # SDK自带test_policy.py使用1000个2ms周期完成站立过渡，
        # 即2秒。这里保持相同的过渡时长。
        stand_transition_duration = 2.00
        hold_duration = 4.0
        position_error_limit = 0.25
        joint_speed_limit = 1.0
        joint_speed_hard_limit = (
            POLICY_FEEDBACK_SPEED_HARD_STOP_RAD_S
            if suspended_diagnostic
            else 4.0
        )
        takeover_angular_speed_limit = (
            3.50 if suspended_diagnostic else 0.50
        )
        joint_speed_violation_cycles_limit = 3
        joint_speed_violation_cycles = 0
        takeover_tracking_warning_issued = False
        total_steps = int(
            hold_duration * control_frequency
        )

        print(
            "关节位置跟踪误差阈值：",
            f"{position_error_limit:.2f} rad",
        )
        print(
            "关节速度保护（基于位置差分）：",
            f">={joint_speed_limit:.1f} rad/s连续"
            f"{joint_speed_violation_cycles_limit}个周期，"
            f">={joint_speed_hard_limit:.1f} rad/s立即中止",
        )

        next_tick = time.perf_counter()
        previous_joint_pos_for_speed = None
        previous_state_time = None

        for step in range(total_steps):
            elapsed_time = step * control_period

            gain_ramp_progress = min(
                elapsed_time / gain_ramp_duration,
                1.0,
            )
            gain_smooth_progress = (
                gain_ramp_progress
                * gain_ramp_progress
                * (3.0 - 2.0 * gain_ramp_progress)
            )

            current_kp = (
                takeover_kp
                + gain_smooth_progress
                * (target_kp - takeover_kp)
            ).astype(np.float32)

            current_kd = (
                takeover_kd
                + gain_smooth_progress
                * (target_kd - takeover_kd)
            ).astype(np.float32)
            current_kp[ANKLE_PITCH_POLICY_INDICES] = (
                takeover_kp[ANKLE_PITCH_POLICY_INDICES]
                + gain_smooth_progress
                * (
                    stand_kp[ANKLE_PITCH_POLICY_INDICES]
                    - takeover_kp[ANKLE_PITCH_POLICY_INDICES]
                )
            )
            current_kd[ANKLE_PITCH_POLICY_INDICES] = (
                takeover_kd[ANKLE_PITCH_POLICY_INDICES]
                + gain_smooth_progress
                * (
                    stand_kd[ANKLE_PITCH_POLICY_INDICES]
                    - takeover_kd[ANKLE_PITCH_POLICY_INDICES]
                )
            )

            stand_transition_progress = min(
                elapsed_time
                / stand_transition_duration,
                1.0,
            )
            stand_smooth_progress = (
                stand_transition_progress
                * stand_transition_progress
                * (
                    3.0
                    - 2.0 * stand_transition_progress
                )
            )

            current_target_pos = (
                initial_joint_pos
                + stand_smooth_progress
                * (
                    SDK_STAND_POS_POLICY
                    - initial_joint_pos
                )
            ).astype(np.float32)

            current_state = (
                read_robot_state_policy_order(ctrl)
            )
            current_state_time = time.perf_counter()

            if previous_joint_pos_for_speed is None:
                position_derived_joint_velocity = np.zeros(
                    ACTION_DIM,
                    dtype=np.float32,
                )
                state_interval = 0.0
            else:
                state_interval = max(
                    current_state_time - previous_state_time,
                    1.0e-6,
                )
                position_derived_joint_velocity = (
                    (
                        current_state["joint_pos_policy"]
                        - previous_joint_pos_for_speed
                    )
                    / state_interval
                ).astype(np.float32)

            previous_joint_pos_for_speed = current_state[
                "joint_pos_policy"
            ].copy()
            previous_state_time = current_state_time

            if not np.array_equal(
                current_state["motor_errors"],
                baseline_motor_status,
            ):
                raise RuntimeError(
                    "电机状态字段发生变化："
                    f"{baseline_motor_status} -> "
                    f"{current_state['motor_errors']}"
                )

            maximum_temperature = float(
                current_state[
                    "motor_temperatures"
                ].max()
            )

            if (
                maximum_temperature >= 65.0
                and not ignore_temperature_limit
            ):
                raise RuntimeError(
                    "电机温度达到或超过65°C："
                    f"{maximum_temperature}"
                )

            angular_speed = float(
                np.linalg.norm(
                    current_state["base_ang_vel"]
                )
            )

            if angular_speed >= takeover_angular_speed_limit:
                raise RuntimeError(
                    "机身角速度过大："
                    f"{angular_speed} rad/s"
                )
            reported_joint_speed_abs = np.abs(
                current_state["joint_vel_policy"]
            )

            worst_reported_velocity_index = int(
                np.argmax(reported_joint_speed_abs)
            )
            maximum_reported_joint_speed = float(
                reported_joint_speed_abs[
                    worst_reported_velocity_index
                ]
            )

            joint_speed_abs = np.abs(
                position_derived_joint_velocity
            )

            safety_joint_speed_abs = joint_speed_abs.copy()
            if ignore_foot_joint_safety:
                safety_joint_speed_abs[
                    FOOT_POLICY_INDICES
                ] = 0.0

            worst_velocity_index = int(
                np.argmax(safety_joint_speed_abs)
            )

            maximum_joint_speed = float(
                safety_joint_speed_abs[worst_velocity_index]
            )

            if maximum_reported_joint_speed >= joint_speed_limit:
                reported_joint_position_speed = float(
                    joint_speed_abs[
                        worst_reported_velocity_index
                    ]
                )
                print(
                    "SDK速度字段诊断："
                    f"joint={POLICY_JOINT_NAMES[worst_reported_velocity_index]}, "
                    f"motor_id={int(POLICY_TO_MOTOR_ID[worst_reported_velocity_index])}, "
                    f"sdk_velocity={maximum_reported_joint_speed:.4f} rad/s, "
                    "position_derived_velocity="
                    f"{reported_joint_position_speed:.4f} rad/s, "
                    f"dt={state_interval:.4f}s, "
                    f"target={float(current_target_pos[worst_reported_velocity_index]):.4f}, "
                    f"current={float(current_state['joint_pos_policy'][worst_reported_velocity_index]):.4f}"
                )

            if maximum_joint_speed >= joint_speed_hard_limit:
                raise RuntimeError(
                    "关节速度达到硬限制："
                    f"joint={POLICY_JOINT_NAMES[worst_velocity_index]}, "
                    f"motor_id={int(POLICY_TO_MOTOR_ID[worst_velocity_index])}, "
                    "position_derived_velocity="
                    f"{maximum_joint_speed:.4f} rad/s, "
                    "sdk_velocity="
                    f"{float(reported_joint_speed_abs[worst_velocity_index]):.4f} rad/s, "
                    f"dt={state_interval:.4f}s, "
                    f"target={float(current_target_pos[worst_velocity_index]):.4f}, "
                    f"current={float(current_state['joint_pos_policy'][worst_velocity_index]):.4f}"
                )

            if maximum_joint_speed >= joint_speed_limit:
                joint_speed_violation_cycles += 1
                print(
                    "警告：关节速度超过软限制："
                    f"joint={POLICY_JOINT_NAMES[worst_velocity_index]}, "
                    f"motor_id={int(POLICY_TO_MOTOR_ID[worst_velocity_index])}, "
                    "position_derived_velocity="
                    f"{maximum_joint_speed:.4f} rad/s, "
                    "sdk_velocity="
                    f"{float(reported_joint_speed_abs[worst_velocity_index]):.4f} rad/s, "
                    f"dt={state_interval:.4f}s, "
                    f"target={float(current_target_pos[worst_velocity_index]):.4f}, "
                    f"current={float(current_state['joint_pos_policy'][worst_velocity_index]):.4f}, "
                    "连续周期="
                    f"{joint_speed_violation_cycles}/"
                    f"{joint_speed_violation_cycles_limit}"
                )

                if (
                    joint_speed_violation_cycles
                    >= joint_speed_violation_cycles_limit
                    and not suspended_diagnostic
                ):
                    raise RuntimeError(
                        "关节速度连续超过软限制："
                        f"joint={POLICY_JOINT_NAMES[worst_velocity_index]}, "
                        f"motor_id={int(POLICY_TO_MOTOR_ID[worst_velocity_index])}, "
                        "position_derived_velocity="
                        f"{maximum_joint_speed:.4f} rad/s, "
                        "sdk_velocity="
                        f"{float(reported_joint_speed_abs[worst_velocity_index]):.4f} rad/s, "
                        f"dt={state_interval:.4f}s, "
                        f"target={float(current_target_pos[worst_velocity_index]):.4f}, "
                        f"current={float(current_state['joint_pos_policy'][worst_velocity_index]):.4f}"
                    )
            else:
                joint_speed_violation_cycles = 0

            position_error = np.abs(
                current_target_pos
                - current_state["joint_pos_policy"]
            )

            worst_position_index = int(
                np.argmax(position_error)
            )

            tracking_error = float(
                position_error[worst_position_index]
            )

            safety_position_error = position_error.copy()
            if ignore_foot_joint_safety:
                safety_position_error[
                    FOOT_POLICY_INDICES
                ] = 0.0

            worst_safety_position_index = int(
                np.argmax(safety_position_error)
            )
            safety_tracking_error = float(
                safety_position_error[
                    worst_safety_position_index
                ]
            )

            if safety_tracking_error >= position_error_limit:
                tracking_error_message = (
                    "过渡到SDK站姿时关节跟踪偏差过大："
                    f"joint={POLICY_JOINT_NAMES[worst_safety_position_index]}, "
                    f"motor_id={int(POLICY_TO_MOTOR_ID[worst_safety_position_index])}, "
                    f"target={float(current_target_pos[worst_safety_position_index]):.4f}, "
                    f"current={float(current_state['joint_pos_policy'][worst_safety_position_index]):.4f}, "
                    f"error={safety_tracking_error:.4f} rad, "
                    f"limit={position_error_limit:.2f} rad, "
                    "stand_progress="
                    f"{stand_smooth_progress:.2f}"
                )
                if suspended_diagnostic:
                    if not takeover_tracking_warning_issued:
                        print(
                            "警告（吊挂诊断不终止）："
                            + tracking_error_message
                        )
                        takeover_tracking_warning_issued = True
                else:
                    raise RuntimeError(tracking_error_message)

            commands = build_motor_commands(
                lowcontrol_py=lowcontrol_py,
                target_pos_policy=current_target_pos,
                kp_policy=current_kp,
                kd_policy=current_kd,
            )

            ctrl.set_joint(commands)

            if step % 10 == 0:
                print(
                    f"接管进度：{step / control_frequency:.1f}s，"
                    f"最大位置偏差={tracking_error:.4f}rad"
                    f"({POLICY_JOINT_NAMES[worst_position_index]},"
                    f"motor={int(POLICY_TO_MOTOR_ID[worst_position_index])},"
                    f"target={float(current_target_pos[worst_position_index]):.4f},"
                    f"current={float(current_state['joint_pos_policy'][worst_position_index]):.4f})，"
                    f"最高温度={maximum_temperature:.1f}°C，"
                    f"增益爬升={gain_smooth_progress:.2f}，"
                    f"站姿过渡={stand_smooth_progress:.2f}，"
                    f"kp范围={float(current_kp.min()):.2f}"
                    f"~{float(current_kp.max()):.2f}"
                )

            next_tick += control_period
            sleep_time = (
                next_tick - time.perf_counter()
            )

            if sleep_time > 0.0:
                time.sleep(sleep_time)

        print("\n4秒底层站姿接管完成")
        print("未检测到明显关节跳变")

        dry_run_result = run_policy_dry_inference(
            ctrl=ctrl,
            lowcontrol_py=lowcontrol_py,
            session=session,
            input_name=input_name,
            output_name=output_name,
            motion=motion,
            policy_parameters=policy_parameters,
            stand_kp=stand_kp,
            stand_kd=stand_kd,
            baseline_motor_status=baseline_motor_status,
            ignore_temperature_limit=ignore_temperature_limit,
            suspended_diagnostic=suspended_diagnostic,
        )
        if dry_run_result["inference_overruns"] != 0:
            raise RuntimeError("站姿推理检查未通过：存在超过20ms的推理")

        print("\n站姿推理检查通过，等待人工启动")
        with ConsoleKeyReader() as key_reader:
            wait_for_v_while_standing(
                ctrl=ctrl,
                lowcontrol_py=lowcontrol_py,
                stand_kp=stand_kp,
                stand_kd=stand_kd,
                baseline_motor_status=baseline_motor_status,
                key_reader=key_reader,
                ignore_temperature_limit=ignore_temperature_limit,
                suspended_diagnostic=suspended_diagnostic,
            )
            run_policy_motion(
                ctrl=ctrl,
                lowcontrol_py=lowcontrol_py,
                session=session,
                input_name=input_name,
                output_name=output_name,
                motion=motion,
                policy_parameters=policy_parameters,
                stand_kp=stand_kp,
                stand_kd=stand_kd,
                policy_kp=target_kp,
                policy_kd=target_kd,
                baseline_motor_status=baseline_motor_status,
                key_reader=key_reader,
                ignore_temperature_limit=ignore_temperature_limit,
                ignore_foot_joint_safety=ignore_foot_joint_safety,
                arm_target_offset=arm_target_offset,
                limit_policy_target_rate=limit_policy_target_rate,
                no_position_clip=no_position_clip,
                suspended_diagnostic=suspended_diagnostic,
            )

    except KeyboardInterrupt:
        print("\n收到Ctrl+C，停止部署")

    except Exception as exc:
        exit_code = 1
        print(f"\n安全中止：{exc}")

    finally:
        if initialized:
            print("发送阻尼命令...")
            send_damping_commands(
                ctrl,
                lowcontrol_py,
            )

        print("部署运行结束")
        sys.stdout.flush()
        os._exit(exit_code)



def main():
    parser = argparse.ArgumentParser(
        description="运行完整动作策略；所有部署参数已设为默认值",
        allow_abbrev=False,
    )
    parser.parse_args()

    print("策略路径：", POLICY_PATH)
    print("动作路径：", MOTION_PATH)

    session, input_name, output_name, policy_parameters = load_policy()
    validate_joint_mapping()
    motion, _fps = load_motion()

    print("部署配置：吊挂诊断模式、忽略温度终止、忽略脚部软保护、")
    print("训练增益比例1.0、策略目标不做文档位置裁剪")
    run_deployment(
        policy_parameters=policy_parameters,
        session=session,
        input_name=input_name,
        output_name=output_name,
        motion=motion,
    )


if __name__ == "__main__":
    main()
