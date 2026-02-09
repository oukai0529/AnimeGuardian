import sys
import os
import shutil
import json
import time
import subprocess

# ================= 配置区域 =================
# 1. 压缩包存放的目标位置 (你的“冷宫”)
# 建议填 Windows 路径，脚本会自动处理
TARGET_DIR = "/mnt/d/Anime_Archive" 

# 2. 是否删除原始视频文件？
DELETE_ORIGINAL = False
# ===========================================

# 确定项目根目录 (绝对路径)
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
LOG_FILE = os.path.join(PROJECT_ROOT, "archive_log.txt")

def log(msg):
    """写日志 (强制写在项目根目录下)"""
    timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
    log_msg = f"[{timestamp}] {msg}"
    # 同时打印到控制台和文件
    print(log_msg)
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(log_msg + "\n")
    except Exception as e:
        print(f"❌ 日志写入失败: {e}")

def convert_win_path_to_wsl(win_path):
    """【关键修复】调用 wslpath 把 Windows 路径转为 Linux 路径"""
    # 如果已经是 /mnt 开头，说明是 Linux 路径，直接返回
    if win_path.startswith("/mnt/"):
        return win_path
    
    # 否则调用系统命令 wslpath -u 进行转换
    try:
        # wslpath 是 WSL 自带的神器
        result = subprocess.run(['wslpath', '-u', win_path], capture_output=True, text=True)
        if result.returncode == 0:
            wsl_path = result.stdout.strip()
            log(f"🔄 路径转换: '{win_path}' -> '{wsl_path}'")
            return wsl_path
        else:
            log(f"⚠️ 路径转换失败: {result.stderr}")
            return win_path
    except Exception as e:
        log(f"❌ 调用 wslpath 报错: {e}")
        return win_path

def run_process(raw_path):
    log("-" * 50)
    log(f"🚀 收到 qBittorrent 触发信号，原始参数: {raw_path}")

    # 1. 路径转换 (解决 D:\ vs /mnt/d/ 的问题)
    video_file_path = convert_win_path_to_wsl(raw_path)

    # 2. 再次检查文件是否存在
    if not os.path.exists(video_file_path):
        log(f"❌ 严重错误：在 WSL 里找不到文件: {video_file_path}")
        log("💡 可能原因：文件名有特殊字符，或者路径转换失败。")
        return

    file_name = os.path.basename(video_file_path)
    log(f"🎬 开始处理文件: {file_name}")

    # === 关键步骤：切换到 AutoArchive 目录 ===
    auto_archive_dir = os.path.join(PROJECT_ROOT, "AutoArchive")
    
    if not os.path.exists(auto_archive_dir):
        log(f"❌ 找不到 AutoArchive 目录: {auto_archive_dir}")
        return

    original_cwd = os.getcwd()
    
    try:
        os.chdir(auto_archive_dir)
        sys.path.append(os.getcwd()) 

        # 动态导入打包模块
        import packer
        
        # === 阶段 1: 调用 AutoArchive 加密 & 上传密码 ===
        log("🔒 正在调用 AutoArchive 进行加密打包...")
        try:
            packer.archive_folder(video_file_path)
            log("✅ AutoArchive 打包完成。")
        except Exception as e:
            log(f"❌ AutoArchive 内部报错: {e}")
            return

        # === 阶段 2: 查找生成的压缩包 ===
        db_file = "local_keys_db.json"
        archive_name = None
        
        if os.path.exists(db_file):
            with open(db_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                if data:
                    last_record = data[-1]
                    # 简单校验
                    if last_record["original_name"] == file_name:
                        archive_name = last_record["archive_name"]
                        log(f"🔍 锁定生成的压缩包: {archive_name}")
                    else:
                        log(f"⚠️ 警告：数据库最新记录 ({last_record['original_name']}) 与当前文件 ({file_name}) 不符，可能并发冲突。")
                        archive_name = last_record["archive_name"] # 强行尝试
        
        if not archive_name:
            log("❌ 无法获取压缩包文件名，操作中止。")
            return

        # 压缩包路径
        archive_src_path = os.path.join("output_archives", archive_name)
        if not os.path.exists(archive_src_path):
            log(f"❌ 找不到生成的压缩包文件: {archive_src_path}")
            return

        # === 阶段 3: 移动到指定位置 ===
        # 处理目标路径 (防止 target_dir 是 Windows 格式)
        final_target_dir = convert_win_path_to_wsl(TARGET_DIR)
        
        if not os.path.exists(final_target_dir):
            try:
                os.makedirs(final_target_dir)
                log(f"📁 已创建目标目录: {final_target_dir}")
            except Exception as e:
                log(f"❌ 创建目标目录失败: {e}")
                return

        archive_dst_path = os.path.join(final_target_dir, archive_name)
        
        log(f"🚚 正在移动压缩包到: {final_target_dir}")
        shutil.move(archive_src_path, archive_dst_path)
        log(f"✅ 归档成功！文件已保存至: {archive_dst_path}")

        # === 阶段 4: 清理源文件 (可选) ===
        if DELETE_ORIGINAL:
            try:
                if os.path.isfile(video_file_path):
                    os.remove(video_file_path)
                elif os.path.isdir(video_file_path):
                    shutil.rmtree(video_file_path)
                log(f"🧹 已删除原始文件: {file_name}")
            except Exception as e:
                log(f"⚠️ 删除源文件失败: {e}")
        else:
            log("ℹ️ 已保留原始文件。")

    except Exception as e:
        log(f"❌ 全局异常捕获: {e}")
    finally:
        os.chdir(original_cwd)

if __name__ == "__main__":
    if len(sys.argv) > 1:
        # qBittorrent 传来的可能是 Windows 路径，交给 run_process 处理
        run_process(sys.argv[1])
    else:
        print("❌ 请提供文件路径作为参数")