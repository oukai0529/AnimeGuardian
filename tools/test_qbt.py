import qbittorrentapi
import json
import os

# 1. 读取配置
with open("config.json", "r", encoding="utf-8") as f:
    config = json.load(f)

# 2. 连接 qBittorrent
print("🔌 正在连接 qBittorrent...")
qbt = qbittorrentapi.Client(
    host=config["qbittorrent"]["host"],
    port=config["qbittorrent"]["port"],
    username=config["qbittorrent"]["username"],
    password=config["qbittorrent"]["password"]
)

try:
    qbt.auth_log_in()
    print(f"✅ 连接成功！qBittorrent 版本: {qbt.app.version}")
    print(f"📂 默认保存路径: {qbt.app.default_save_path}")

    # 3. 试着通过代码添加一个下载任务 (测试用)
    # 这是一个只有几KB的测试磁力链 (Ubuntu 种子)
    magnet_link = "magnet:?xt=urn:btih:3b245504cf56117dcf85b98f2b74ac2335197f88&dn=ubuntu-24.04-desktop-amd64.iso"
    
    print("⬇️ 正在发送下载指令...")
    qbt.torrents_add(urls=magnet_link, save_path=config["paths"]["download_dir"])
    print("🚀 指令已发送！请去 Windows 看看 qBittorrent 有没有动静？")

except Exception as e:
    print(f"❌ 连接失败: {e}")
    print("💡 请检查：")
    print("1. qBittorrent 软件开着吗？")
    print("2. Web UI 开启了吗？密码填对了吗？")