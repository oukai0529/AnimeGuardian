import feedparser
import requests
import json

# 1. 关键词
keyword = "葬送的芙莉莲"
print(f"🔍 正在去 Mikan 搜索: {keyword} ...")

# 2. RSS 地址
rss_url = f"https://mikanani.me/RSS/Search?searchstr={keyword}"

# 3. 【关键】伪装成浏览器
# Mikan 的防火墙非常讨厌 Python 默认的 User-Agent，必须伪装
headers = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
}

try:
    print("⏳ 正在发送请求 (设置了 10秒 超时)...")
    
    # 使用 requests 下载，设置 10秒 超时，防止死等
    # 如果你是直连，这里就会直接走你的系统网络
    resp = requests.get(rss_url, headers=headers, timeout=10)
    
    if resp.status_code == 200:
        print("✅ 下载成功！正在解析...")
        
        # 把下载到的内容喂给 feedparser
        feed = feedparser.parse(resp.content)
        
        if len(feed.entries) > 0:
            print(f"\n🎉 成功！共搜到 {len(feed.entries)} 个结果。")
            print("前 3 个结果：")
            print("-" * 30)
            for entry in feed.entries[:3]:
                print(f"📄 标题: {entry.title}")
                print(f"🔗 链接: {entry.link}")
                print("-" * 30)
        else:
            print("❌ 搜到了内容，但是结果为空 (可能是关键词没对)。")
    else:
        print(f"❌ 网站拒绝了访问。状态码: {resp.status_code}")

except requests.exceptions.Timeout:
    print("\n❌ 超时了！(Time Out)")
    print("原因分析：虽然你浏览器能开，但 WSL 里的 Python 脚本连接 Mikan 响应太慢。")
    print("建议：虽然你不想开代理，但如果这一步一直超时，开启 Clash 的 TUN 模式通常能秒解。")

except Exception as e:
    print(f"\n❌ 报错: {e}")
