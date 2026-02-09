import requests
import json

# 1. 读取配置
try:
    with open("config.json", "r", encoding="utf-8") as f:
        config = json.load(f)
except FileNotFoundError:
    print("❌ 找不到 config.json，请先创建配置文件。")
    exit()

access_token = config["bangumi"]["access_token"]

if not access_token:
    print("❌ config.json 里还没有 Access Token，请先运行 get_token_guide.py 获取。")
    exit()

# 2. 准备请求
# 注意：API 地址必须是 api.bgm.tv，不能是 chii.in
url = "https://api.bgm.tv/v0/me"
headers = {
    "Authorization": f"Bearer {access_token}",
    "User-Agent": "WSL_Auto_Downloader/1.0",
    "Accept": "application/json"
}

print("🕵️‍♂️ 正在验证 Token 有效性...")

try:
    # 3. 发送请求 (不做任何代理设置，依赖系统网络环境)
    resp = requests.get(url, headers=headers, timeout=10)

    if resp.status_code == 200:
        data = resp.json()
        print("\n✅ 验证成功！")
        print(f"👋 你好，{data.get('nickname')} (ID: {data.get('id')})")
        print("🎉 Token 有效，可以读取用户信息。")
    else:
        print(f"\n❌ 验证失败。状态码: {resp.status_code}")
        print(f"错误信息: {resp.text}")

except Exception as e:
    print(f"\n❌ 请求出错: {e}")
    print("💡 提示：请确保你的网络环境能访问 api.bgm.tv (可能需要开启 TUN 模式或系统代理)。")