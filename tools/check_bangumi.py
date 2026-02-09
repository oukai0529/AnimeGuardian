import requests
import json
import os
import time

# =================配置区域=================
# 如果你的 Clash 端口不是 7890，请在这里修改
PROXY_PORT = 7890
# =========================================

# 1. 读取配置
with open("config.json", "r", encoding="utf-8") as f:
    config = json.load(f)

access_token = config["bangumi"]["access_token"]

# 2. 准备请求头
headers = {
    "Authorization": f"Bearer {access_token}",
    "User-Agent": "WSL_Auto_Downloader/1.0 (contact: your_email@example.com)",
    "Accept": "application/json"
}

# 3. 目标：官方 API (这次我们找对人了)
url = "https://api.bgm.tv/v0/me"

print("🕵️‍♂️ 正在尝试连接 Bangumi 官方 API...")

# 定义代理配置
proxies = {
    "http": f"http://127.0.0.1:{PROXY_PORT}",
    "https": f"http://127.0.0.1:{PROXY_PORT}"
}

try:
    # 优先尝试：走代理访问 (最稳妥的方式)
    print(f"🔄 尝试通过代理 (127.0.0.1:{PROXY_PORT}) 连接...")
    resp = requests.get(url, headers=headers, proxies=proxies, timeout=10)
    
    # 如果代理不通，代码会跳到 except，如果通了但返回错，走下面逻辑
    if resp.status_code == 200:
        data = resp.json()
        print("\n" + "="*40)
        print(f"🎉 成功连通！API 响应正常！")
        print(f"👤 昵称: {data.get('nickname')}")
        print(f"🆔 用户ID: {data.get('id')}")
        print(f"📝 签名: {data.get('sign')}")
        print("="*40)
        print("\n✅ Token 验证通过！你的【大脑】现在非常清醒！")
        
    else:
        print(f"\n❌ 连接通了，但 Token 可能有问题。状态码: {resp.status_code}")
        print(f"错误信息: {resp.text}")

except Exception as e_proxy:
    print(f"\n⚠️ 代理连接失败: {e_proxy}")
    print("🔄 正在尝试直连 (最后的一试)...")
    
    try:
        # 备选方案：尝试直连 (万一你的网络环境特别好)
        resp = requests.get(url, headers=headers, timeout=10)
        if resp.status_code == 200:
            print("\n🎉 直连居然成功了！(神奇)")
            print(resp.json())
        else:
            print(f"❌ 直连也失败了。状态码: {resp.status_code}")
    except Exception as e_direct:
        print(f"❌ 直连失败: {e_direct}")
        print("\n💡 总结：")
        print("1. 必须开启 Clash。")
        print(f"2. 确保 Clash 端口是 {PROXY_PORT} (如果不是，请改代码第8行)。")