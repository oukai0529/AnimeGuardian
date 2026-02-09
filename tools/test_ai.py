import json
import os
from openai import OpenAI

# 1. 读取配置 (为了拿 API Key)
try:
    with open("config.json", "r", encoding="utf-8") as f:
        config = json.load(f)
    api_key = config["deepseek"]["api_key"]
except Exception as e:
    print(f"❌ 读取 config.json 失败: {e}")
    exit()

print("🧠 正在唤醒 DeepSeek AI...")

# 2. 初始化客户端
# DeepSeek 兼容 OpenAI 的库，所以用法一样
client = OpenAI(
    api_key=api_key,
    base_url="https://api.deepseek.com"
)

# 3. 模拟一堆从 Mikan 搜到的真实种子数据
# 假设我们要找 "第 12 集"
target_ep = 12
anime_name = "孤独摇滚!"

candidates = [
    "0. [Nekomoe kissaten] Bocchi the Rock! - 11 [1080p][JSCN].mp4", # 错误集数
    "1. [Nekomoe kissaten] Bocchi the Rock! - 12 [1080p][JSCN].mp4", # ✅ 正确目标
    "2. [Nekomoe kissaten] Bocchi the Rock! - 13 [1080p][JSCN].mp4", # 错误集数
    "3. [LoliHouse] Bocchi the Rock! - 01-12 [WebRip 1080p] [Fin]",  # 合集(通常不选)
    "4. [Bocchi] The Rock - Volume 12.pdf"                           # 干扰项
]

print(f"\n📝 模拟场景：正在为《{anime_name}》寻找第 {target_ep} 集...")
print("候选列表：")
for c in candidates:
    print(c)

# 4. 构建提示词 (Prompt)
prompt = f"""
我要下载动画《{anime_name}》的第 {target_ep} 集。
请从下面的种子列表中，找出一个肯定包含且仅包含第 {target_ep} 集的种子。
如果都不匹配，返回 -1。

种子列表：
{chr(10).join(candidates)}

请只回答最匹配的那个种子的【编号数字】（例如 0, 1, 2...）。
不要回答任何其他文字！
"""

try:
    print("\n🤔 AI 正在思考中...")
    
    # 5. 发送请求
    response = client.chat.completions.create(
        model="deepseek-chat",
        messages=[{"role": "user", "content": prompt}],
        temperature=0.1 # 温度低一点，让它理性一点
    )
    
    # 6. 获取回答
    answer = response.choices[0].message.content.strip()
    print(f"🤖 DeepSeek 回答: {answer}")

    # 验证结果
    if answer == "1":
        print("✅ 测试通过！AI 准确选中了第 12 集。")
    else:
        print(f"⚠️ 结果有点意外，它选了 {answer} (预期是 1)。")

except Exception as e:
    print(f"❌ AI 调用失败: {e}")
    print("💡 检查一下 config.json 里的 api_key 填对了吗？余额够吗？")
