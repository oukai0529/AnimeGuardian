import requests
import json
import time
import feedparser
import os
from openai import OpenAI
import qbittorrentapi

# ================= 工具函数：画分割线 =================
def print_separator(title=""):
    width = 60
    if title:
        print(f"\n{'='*10} {title} {'='*10}")
    else:
        print(f"{'-'*width}")

class AnimeGuardian:
    def __init__(self):
        self.config_path = "config.json"
        self.load_config()
        self.setup_clients()

    def load_config(self):
        with open(self.config_path, "r", encoding="utf-8") as f:
            self.config = json.load(f)

    def save_config(self):
        with open(self.config_path, "w", encoding="utf-8") as f:
            json.dump(self.config, f, indent=4, ensure_ascii=False)

    def setup_clients(self):
        print_separator("系统初始化")
        print("🧠 [System] 正在连接 DeepSeek AI...")
        self.ai_client = OpenAI(
            api_key=self.config["deepseek"]["api_key"],
            base_url="https://api.deepseek.com"
        )

        print("🔌 [System] 正在连接 qBittorrent...")
        self.qbt = qbittorrentapi.Client(
            host=self.config["qbittorrent"]["host"],
            port=self.config["qbittorrent"]["port"],
            username=self.config["qbittorrent"]["username"],
            password=self.config["qbittorrent"]["password"]
        )
        try:
            self.qbt.auth_log_in()
            print(f"✅ qBittorrent 连接成功 (版本: {self.qbt.app.version})")
        except Exception as e:
            print(f"❌ qBittorrent 连接失败: {e}")
            exit()

    def _get_headers(self):
        return {
            "Authorization": f"Bearer {self.config['bangumi']['access_token']}",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "application/json"
        }

    def get_watching_list(self):
        print_separator("Bangumi 同步")
        print("📥 [Bangumi] 正在获取在看列表...")
        try:
            me_url = "https://api.bgm.tv/v0/me"
            me_resp = requests.get(me_url, headers=self._get_headers(), timeout=10)
            user_id = me_resp.json().get("id")
            if not user_id:
                print("❌ Token 可能失效，请检查。")
                return []
        except Exception as e:
            print(f"❌ 网络请求失败: {e}")
            return []

        url = f"https://api.bgm.tv/v0/users/{user_id}/collections"
        params = {"subject_type": 2, "type": 3, "limit": 20} 
        
        try:
            resp = requests.get(url, params=params, headers=self._get_headers(), timeout=10)
            data = resp.json().get("data", [])
            print(f"📋 [Bangumi] 获取成功，在追番剧数量: {len(data)}")
            return data
        except Exception as e:
            print(f"❌ 获取列表报错: {e}")
            return []

    def search_mikan(self, keyword):
        print_separator("Mikan 搜索阶段")
        rss_url = f"https://mikanani.me/RSS/Search?searchstr={keyword}"
        print(f"🔍 [Search] 正在请求 RSS: {rss_url}")
        
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        }
        
        try:
            resp = requests.get(rss_url, headers=headers, timeout=15)
            if resp.status_code == 200:
                feed = feedparser.parse(resp.content)
                print(f"📦 [Mikan] 返回结果数量: {len(feed.entries)} 条")
                if len(feed.entries) > 0:
                    print(f"   -> 最新一条: {feed.entries[0].title}")
                return feed.entries
            else:
                print(f"⚠️ [Mikan] 请求失败，状态码: {resp.status_code}")
        except Exception as e:
            print(f"❌ [Mikan] 连接报错: {e}")
        return []

    def ask_ai_filter(self, anime_name, next_ep, torrent_list):
        if not torrent_list: return None
        
        print_separator("AI 智能筛选阶段")
        
        # === 关键：扩大候选范围 ===
        # 取前 30 个，防止第1集被挤出列表
        candidates = torrent_list[:30]
        
        print(f"📜 [AI] 正在构建候选列表 (共 {len(candidates)} 个候选):")
        candidate_text = ""
        for i, t in enumerate(candidates):
            line = f"{i}. {t.title}"
            candidate_text += line + "\n"
            # 打印前5个和最后1个给用户看看，防止刷屏
            if i < 3 or i == len(candidates)-1:
                print(f"   [{i}] {t.title}")
            elif i == 3:
                print(f"   ... (中间省略 {len(candidates)-4} 条) ...")

        target_ep_str = f"{next_ep:02d}" # "01"

        # === 构建 Prompt ===
        prompt = f"""
        你是一个专业的番剧资源筛选员。
        目标：下载动画《{anime_name}》的第 {next_ep} 集。
        
        要求：
        1. 必须是第 {next_ep} 集（通常文件名包含 {target_ep_str} 或 [{next_ep}]）。
        2. 如果是合集（01-12）或全集，请忽略，我只要单集。
        3. 画质优先选 1080p 或 4K。
        4. 字幕组不限。
        
        候选资源列表：
        {candidate_text}
        
        请分析以上列表。
        - 如果找到符合的资源，仅返回该资源的【编号数字】（例如 0）。
        - 如果找不到，返回 -1。
        - 不要输出任何解释，只要数字。
        """

        print(f"\n📤 [AI] 发送给 DeepSeek 的完整指令:\n{'-'*20}\n{prompt.strip()[:200]}...\n(后略)\n{'-'*20}")
        
        try:
            print("🤔 [AI] 思考中...")
            start_time = time.time()
            resp = self.ai_client.chat.completions.create(
                model="deepseek-chat",
                messages=[{"role": "user", "content": prompt}],
                temperature=0.1
            )
            duration = time.time() - start_time
            answer = resp.choices[0].message.content.strip()
            
            print(f"📥 [AI] 收到回复 (耗时 {duration:.2f}s): [{answer}]")
            
            if answer.replace("-", "").isdigit(): # 允许负号
                idx = int(answer)
                if idx == -1:
                    print("⚠️ [AI] 结论：当前列表中没有这一集。")
                    return None
                if 0 <= idx < len(candidates):
                    selected = candidates[idx]
                    print(f"✅ [AI] 选中资源: [{idx}] {selected.title}")
                    return selected
            else:
                print(f"⚠️ [AI] 回复格式异常，不是数字。")

        except Exception as e:
            print(f"❌ [AI] 调用报错: {e}")
        
        return None

    def run(self):
        watching = self.get_watching_list()
        
        for item in watching:
            subject = item["subject"]
            title = subject["name_cn"] if subject["name_cn"] else subject["name"]
            
            watched_ep = item.get("ep_status", 0)
            next_ep = watched_ep + 1
            
            print_separator(f"处理任务: {title}")
            print(f"📊 [Status] 当前进度: {watched_ep} -> 目标: 第 {next_ep} 集")
            
            # === 策略 1: 精确搜索 (番名 + 01) ===
            search_key_precise = f"{title} {next_ep:02d}"
            print(f"🔎 [Strategy] 尝试精确搜索: '{search_key_precise}'")
            results = self.search_mikan(search_key_precise)
            
            # === 策略 2: 泛搜索 (只搜番名) ===
            if not results:
                print(f"⚠️ [Strategy] 精确搜索无结果，尝试泛搜索: '{title}'")
                results = self.search_mikan(title)
            
            if not results:
                print("❌ [Result] 两次搜索均未找到任何资源，跳过此番。")
                continue
            
            # AI 筛选
            best_torrent = self.ask_ai_filter(title, next_ep, results)
            
            if best_torrent:
                print_separator("下载执行")
                print(f"⬇️ [Download] 准备下载种子: {best_torrent.title}")
                
                try:
                    dl_headers = {
                        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
                    }
                    download_url = best_torrent.link
                    # 尝试处理 enclosures (有些 RSS 格式不同)
                    if hasattr(best_torrent, "enclosures") and len(best_torrent.enclosures) > 0:
                        download_url = best_torrent.enclosures[0].href
                        print(f"🔗 [Link] 使用 Enclosure 链接: {download_url}")
                    else:
                        print(f"🔗 [Link] 使用原始 Link: {download_url}")
                    
                    file_resp = requests.get(download_url, headers=dl_headers, timeout=20)

                    if file_resp.status_code == 200:
                        self.qbt.torrents_add(
                            torrent_files=file_resp.content, 
                            save_path=self.config["paths"]["download_dir"],
                            tags=f"AnimeGuardian,{title}"
                        )
                        print(f"🚀 [Success] 种子已推送至 qBittorrent！下载即将开始。")
                    else:
                        print(f"❌ [Error] 种子文件下载失败 HTTP {file_resp.status_code}")
                        
                except Exception as e:
                    print(f"❌ [Error] 下载流程报错: {e}")
            else:
                print("⏭️ [Skip] 没有选出合适的资源，跳过。")
        
        print_separator("所有任务结束")

if __name__ == "__main__":
    app = AnimeGuardian()
    app.run()