import requests
import json
import time
import os

# 1. 读取配置
config_path = "config.json"
with open(config_path, "r", encoding="utf-8") as f:
    config = json.load(f)

print("⏳ 准备测试 Token 刷新机制...")

# 记录旧的 Token (为了对比)
old_token = config["bangumi"]["access_token"]
print(f"📄 当前旧 Token (前10位): {old_token[:10]}...")

# 2. 准备刷新请求
# 注意：这里必须伪装成浏览器 (User-Agent)，否则会被 bgm.tv 的防火墙拦截 (520错误)
refresh_url = "https://bgm.tv/oauth/access_token"
headers = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Content-Type": "application/x-www-form-urlencoded"
}
data = {
    "grant_type": "refresh_token",
    "client_id": config["bangumi"]["app_id"],
    "client_secret": config["bangumi"]["app_secret"],
    "refresh_token": config["bangumi"]["refresh_token"],
    "redirect_uri": "http://localhost"
}

try:
    print("🔄 正在向 Bangumi 发送刷新请求...")
    # 这里依靠你的 WSL 镜像网络直连或走系统梯子
    resp = requests.post(refresh_url, headers=headers, data=data, timeout=15)

    if resp.status_code == 200:
        new_data = resp.json()
        new_access_token = new_data.get("access_token")
        new_refresh_token = new_data.get("refresh_token")

        if new_access_token:
            # 3. 更新并保存到 config.json
            config["bangumi"]["access_token"] = new_access_token
            config["bangumi"]["refresh_token"] = new_refresh_token
            
            with open(config_path, "w", encoding="utf-8") as f:
                json.dump(config, f, indent=4, ensure_ascii=False)
            
            print("\n✅ 刷新成功！")
            print(f"🆕 新 Token (前10位): {new_access_token[:10]}...")
            if new_access_token != old_token:
                print("✨ 确认：Token 已经改变，config.json 已更新。")
            else:
                print("⚠️ 注意：Token 没有变 (可能是因为旧的还没过期)，但请求是成功的。")
        else:
            print("❌ 响应里没有 access_token，可能出错了。")
            print(new_data)
    else:
        print(f"\n❌ 刷新失败。状态码: {resp.status_code}")
        print(f"错误信息: {resp.text}")

except Exception as e:
    print(f"\n❌ 请求发生错误: {e}")
