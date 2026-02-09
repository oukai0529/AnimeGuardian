import requests
import json
import webbrowser
import os
import sys

# ==========================================
# 🕵️‍♂️ 伪装大师模式：模拟浏览器 + 直连镜像站
# ==========================================

# 1. 清除代理干扰
os.environ.pop("http_proxy", None)
os.environ.pop("https_proxy", None)

config_path = "config.json"
if not os.path.exists(config_path):
    print("❌ 错误：找不到 config.json")
    sys.exit()

with open(config_path, "r", encoding="utf-8") as f:
    config = json.load(f)

APP_ID = config["bangumi"]["app_id"]
APP_SECRET = config["bangumi"]["app_secret"]
CALLBACK_URL = "http://localhost"

# 【关键点】伪装成 Windows 上的 Edge 浏览器，防止被 520 拦截
FAKE_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Referer": "https://chii.in/"
}

# 2. 生成授权链接
# 注意：这里继续用 chii.in，它在国内能直连
auth_url = f"https://chii.in/oauth/authorize?client_id={APP_ID}&response_type=code&redirect_uri={CALLBACK_URL}"

print(f"\n🚀 正在打开浏览器...")
print(f"请在弹出的网页中登录并点击【授权】。")
print(f"如果没弹出，请手动复制这个链接去浏览器打开：\n{auth_url}")
webbrowser.open(auth_url)

# 3. 获取 code
print("\n👇 授权成功后，浏览器地址栏会变成 http://localhost/?code=xxxxxx")
print("⚠️ 请一定要重新去浏览器点一次授权！不要用旧的 code！")
print("⚠️ 只复制 code= 后面的内容！")
code = input("请粘贴新 code: ").strip()

# 4. 换取 Token
token_url = "https://chii.in/oauth/access_token"
data = {
    "grant_type": "authorization_code",
    "client_id": APP_ID,
    "client_secret": APP_SECRET,
    "code": code,
    "redirect_uri": CALLBACK_URL
}

print("\n🔄 正在连接 chii.in 换取令牌...")

try:
    # 【关键】加上 headers=FAKE_HEADERS，服务器就会以为是浏览器发出的请求
    resp = requests.post(token_url, data=data, headers=FAKE_HEADERS, timeout=30)
    
    if resp.status_code == 200:
        token_data = resp.json()
        config["bangumi"]["access_token"] = token_data["access_token"]
        config["bangumi"]["refresh_token"] = token_data["refresh_token"]
        
        with open("config.json", "w", encoding="utf-8") as f:
            json.dump(config, f, indent=4, ensure_ascii=False)
        
        print("\n✅ 成功啦！Token 已保存！")
        print("🎉 恭喜你，最艰难的一步彻底结束了！")
    else:
        print(f"\n❌ 失败：{resp.status_code}")
        print(f"服务器返回：{resp.text}")

except Exception as e:
    print(f"\n❌ 报错：{e}")