#pragma once

#include <optional>
#include <string>

#include "core/config.h"
#include "core/decision_core.h"
#include "synthetic/synthetic_depth.h"

// 多個測試檔共用的小工具
namespace test_support {

// 預設設定檔，但相機在機身正中央。給期望值照 t_cam = 0 手算的測試用（像素對到哪一格、多高看得到四個角），
// 這樣換機型、改設定檔的 t_cam 時不用重算。預設設定檔本身的 t_cam 由 test_config、test_synthetic_scenes
// 和 test_drop_check、test_suggest 的「shipped camera」測
inline dev_board::Config centred_camera_config() {
    dev_board::Config config = dev_board::load_config("config/dev_board.json");
    config.camera.t_cam = {0.0, 0.0, 0.0};
    return config;
}

// 水平停在離平地 height_m 的地方
inline dev_board::synthetic::Pose hover(double height_m) {
    dev_board::synthetic::Pose pose;
    pose.down_m = -height_m;
    return pose;
}

// 原因轉成 spec 的字串，合格（空的）是 "ok"。對應用核心的 to_string（G-3），這裡不再寫一份
inline std::string name(const std::optional<dev_board::SuggestReason>& reason) {
    return reason ? std::string(dev_board::to_string(*reason)) : "ok";
}

inline std::string name(const std::optional<dev_board::CheckReason>& reason) {
    return reason ? std::string(dev_board::to_string(*reason)) : "ok";
}

inline std::string name(dev_board::DataState state) { return std::string(dev_board::to_string(state)); }

}  // namespace test_support
