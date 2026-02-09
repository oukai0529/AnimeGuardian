# AnimeGuardian 🛡️

> **全自动追番、AI 筛选、下载、加密归档流水线。**
>
> *DeepSeek AI + Bangumi + qBittorrent + AutoArchive*

![Python](https://img.shields.io/badge/Python-3.10%2B-blue)
![Docker](https://img.shields.io/badge/Docker-ghcr.io-blue)
![License](https://img.shields.io/badge/License-MIT-green)

## 📖 简介

**AnimeGuardian** 是一个“睡后收入级”的自动化追番工具。它连接你的 Bangumi 账号获取观看进度，从 Mikan Project 抓取最新资源，并利用 **DeepSeek AI** 进行智能筛选（精准匹配集数、画质，剔除合集）。

下载完成后，它会自动调用本地加密模块，将视频打包为 `.7z` 压缩包，生成随机强密码并同步到你的 GitHub Gist（云端钥匙串），实现**本地无明文、云端存密码**的安全归档。

## ✨ 核心功能

* **🧠 AI 智能筛选**：接入 DeepSeek V3 API，像人类一样理解标题（识别 `01` vs `1`，过滤生肉/合集）。
* **📅 进度自动同步**：实时读取 Bangumi “在看”列表，自动计算下一集。
* **📥 自动化下载**：通过 API 自动推送种子至 qBittorrent，无需人工干预。
* **🔒 加密归档流水线**：
    * 监控 qBittorrent 下载完成事件。
    * 自动调用 7-Zip 进行高强度加密压缩。
    * 生成 16 位随机密码，自动上传至 GitHub Gist。
    * 本地仅保留加密后的 `.7z` 文件，保护隐私。

---

## 🚀 快速开始

### 方式一：Docker 部署 (推荐 NAS / 服务器)

无需配置 Python 环境，直接拉取镜像运行：

```bash
docker run -d \
  --name anime-guardian \
  -e TZ=Asia/Shanghai \
  -v /你的路径/config.json:/app/config.json \
  -v /你的路径/local_keys_db.json:/app/local_keys_db.json \
  -v /你的下载路径:/downloads \
  ghcr.io/oukai0529/animeguardian:latest

```

### 方式二：本地源码运行 (开发调试)

1. **克隆仓库**
```bash
git clone [https://github.com/oukai0529/AnimeGuardian.git](https://github.com/oukai0529/AnimeGuardian.git)
cd AnimeGuardian

```


2. **安装依赖**
```bash
# 建立虚拟环境 (可选)
python -m venv venv
source venv/bin/activate

# 安装 Python 库
pip install -r requirements.txt

# Linux 用户需手动安装 7z
sudo apt install p7zip-full

```


3. **配置**
复制 `config.json.example` 为 `config.json`，并填入你的 API Key 和配置信息。
4. **运行**
```bash
python main.py

```



---

## ⚙️ 配置说明 (config.json)

| 字段 | 说明 |
| --- | --- |
| `bangumi` | 填入 Bangumi 开发者平台的 App ID 和 Access Token。 |
| `deepseek` | 填入 DeepSeek API Key (用于 AI 筛选)。 |
| `qbittorrent` | Web UI 地址 (通常是 `localhost:8080`)、用户名、密码。 |
| `github` | `token`: 需勾选 `gist` 权限；`gist_id`: 你的 Gist ID。 |
| `paths` | `download_dir`: 视频下载保存的路径。 |

---

## 🧩 qBittorrent 自动归档设置

为了实现“下载完自动加密”，请在 qBittorrent 的 **[设置] -> [下载完成后运行外部程序]** 中填入：

**Linux / Docker 环境:**

```bash
python3 /app/post_process.py "%F"

```

**Windows 环境:**

```bash
python "D:\你的路径\AnimeGuardian\post_process.py" "%F"

```

---

## 🔓 如何恢复/观看视频？

由于文件被加密，你需要密码才能解压。

1. **自动解密 (推荐)**：使用配套的 **Windows 版 AutoArchive** 工具，配置相同的 Gist ID，拖入 `.7z` 文件即可自动获取密码并解压。
2. **手动解密**：
* 登录 GitHub Gist。
* 打开 `anime_password_db.json`。
* 搜索文件名，复制对应的 `password`。
* 使用 7-Zip 解压。



---

## ⚠️ 免责声明

本项目仅供技术学习与交流使用。请支持正版番剧。使用本项目产生的任何数据安全问题或版权纠纷由用户自行承担。