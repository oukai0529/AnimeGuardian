import json
import os

# 1. 读取配置
with open("config.json", "r", encoding="utf-8") as f:
    config = json.load(f)

APP_ID = config["bangumi"]["app_id"]
APP_SECRET = config["bangumi"]["app_secret"]

# 2. 生成授权链接
auth_url = f"https://bgm.tv/oauth/authorize?client_id={APP_ID}&response_type=code&redirect_uri=http://localhost"

print("\n" + "="*60)
print("🔑 Bangumi Token 获取助手 (手动版)")
print("="*60)

print("\n第一步：获取授权 Code")
print("-" * 30)
print("请在浏览器（需登录 Bangumi）打开以下链接，点击【授权】：")
print(f"\n{auth_url}\n")
print("授权后，网页会跳转到无法访问的页面，请复制地址栏中 code= 后面的那一串字符。")

print("\n" + "="*60)
print("第二步：获取 Access Token")
print("-" * 30)
print("请按 F12 打开浏览器控制台 (Console)，粘贴并运行以下代码：")
print("⚠️ 注意：请将代码中的 '你的_新_Code' 替换为你刚才复制的字符！")
print("-" * 30)

# 生成方便复制的 JS 代码
js_code = f"""
const CODE = "你的_新_Code";  // <--- 记得改这里！！

fetch("https://bgm.tv/oauth/access_token", {{
  method: "POST",
  headers: {{
    "Content-Type": "application/x-www-form-urlencoded"
  }},
  body: new URLSearchParams({{
    "grant_type": "authorization_code",
    "client_id": "{APP_ID}",
    "client_secret": "{APP_SECRET}",
    "code": CODE,
    "redirect_uri": "http://localhost"
  }})
}})
.then(response => response.json())
.then(data => console.log(JSON.stringify(data, null, 4)))
.catch(error => console.error("Error:", error));
"""

print(js_code)
print("="*60)
print("第三步：更新配置")
print("-" * 30)
print("将控制台输出的 access_token 和 refresh_token 手动填入 config.json 并保存。")