import json
import os
import sys

# 配置文件路径
CONFIG_FILE = "config.json"

# 默认配置
DEFAULT_CONFIG = {
    "seven_zip_path": "7z",  # Linux 下直接用命令
    "github_token": "",
    "gist_id": ""
}

def load_config():
    """读取配置（无弹窗版）"""
    config = {}
    
    # 1. 尝试读取文件
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
            try:
                config = json.load(f)
            except:
                config = DEFAULT_CONFIG.copy()
    else:
        # 如果文件不存在，自动创建一个模板并报错提示
        save_config(DEFAULT_CONFIG)
        print(f"❌ 配置文件 {CONFIG_FILE} 不存在，已生成模板。请手动填入 Token！")
        raise ValueError(f"请先配置 {CONFIG_FILE}")

    # 2. 强制检查关键信息
    # 在后台运行时，如果不填 Token，直接报错，不要弹窗
    if not config.get("github_token") or not config.get("gist_id"):
        error_msg = f"❌ 错误：{CONFIG_FILE} 中缺少 github_token 或 gist_id！"
        print(error_msg)
        # 抛出异常，这样外面的日志能捕获到
        raise ValueError(error_msg)
    
    return config

def save_config(config):
    with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
        json.dump(config, f, indent=4)

def get_7z_path():
    # 优先读取配置，如果没有则默认 "7z"
    try:
        return load_config().get("seven_zip_path", "7z")
    except:
        return "7z"

def get_token():
    return load_config().get("github_token")

def get_gist_id():
    return load_config().get("gist_id")