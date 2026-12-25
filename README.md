# AnimeGuardian v2.0 🛡️

> **自动化追番 · 字幕组优先级 / DeepSeek AI 筛选 · AES-256 加密归档 · 通用云冷备 · Web 控制台**

![Python](https://img.shields.io/badge/Python-3.12-blue)
![Docker](https://img.shields.io/badge/Docker-ghcr.io-2496ED)
![License](https://img.shields.io/badge/License-MIT-green)
![CI](https://github.com/oukai0529/AnimeGuardian/actions/workflows/ci.yml/badge.svg)

---

## 🏗️ 架构总览

```mermaid
flowchart LR
    T["追番源\nBangumi (自动续期) / 本地清单"] --> E["AnimeGuardian 引擎\n去重状态库 + 定时调度"]
    R["Mikan / 自定义 RSS"] --> M["混合筛选器\n规则评分 + 字幕组优先级 + DeepSeek AI"]
    M --> E
    E --> Q["qBittorrent WebUI\n进度监控 + 文件过滤"]
    Q --> A["加密归档器\n7-Zip AES-256 + 文件锁"]
    A --> K["密钥保险库\n本地原子备份 + GitHub Gist 防清空同步"]
    A --> S["通用冷备存储\nLocal / WebDAV / rclone"]
    E --> W["FastAPI Web 控制台\n:8765 实时监控 / 日志 / 设置"]
```

---

## ✨ v2.0 核心升级

* **统一的单一配置**：合并为根 `config.json`（配套 `config.json.example` 与环境变量覆盖），不再维护两套重复配置。
* **Bangumi 自动续期 + 可切换追番源**：内置 `refresh_token` 自动续期与 `bgm.tv` / `chii.in` 双域容错；同时提供 `tracker.provider = "local"` 本地追番清单作为零依赖备选。
* **严格去重 & 混合智能筛选**：
  * `data/state.json` 状态库 + qBittorrent 在途任务检测，彻底杜绝重复推种。
  * 本地正则与**字幕组 / 分辨率 / 语言优先级评分** + 可选 **DeepSeek AI JSON 优选**（AI 异常时自动回退至本地规则）。
  * 支持从 GitHub Raw / Gist 拉取 `remote_preferences_url` 远程偏好配置。
* **通用可插拔冷备存储（摆脱单一网盘绑定）**：
  * `local`：本地目录 / NAS 挂载盘 / Windows D 盘。
  * `webdav`：支持 Alist、Nextcloud、坚果云、InfiniCLOUD 等，流式 `PUT` + `HEAD` 校验。
  * `rclone`：支持 Google Drive、OneDrive、Cloudflare R2、AWS S3 等 40+ 网盘/对象存储，带 `lsjson` 校验。
* **防清空密钥保险库（与 Windows [AutoArchive](https://github.com/oukai0529/AutoArchive) 完全互通）**：
  * 先原子写入 `data/local_keys_db.json`（带 `flock` 并发锁），再拉取并合并同步至 GitHub Gist（拉取失败立即中止，绝不覆盖清空云端）。
  * 归档模式支持 `on_download`（下完即归档）、`on_watched`（Bangumi 标看过再归档）与 `both`，并支持可选 TTL 原视频清理（**必须远端备份校验存在后才会清理**）。
* **内置轻量 Web 控制台**：浏览器打开 `http://localhost:8765` 实时查看各组件健康状态、红色错误告警、下载进度条、归档历史、密钥一键复制、日志流及策略热更新。

---

## 🚀 快速开始

### 方式一：Docker Compose（推荐 NAS / 服务器）

```bash
git clone https://github.com/oukai0529/AnimeGuardian.git
cd AnimeGuardian
cp config.json.example config.json
# 编辑 config.json 填入你的配置
docker compose up -d
```

打开 `http://localhost:8765` 即可访问控制台。

### 方式二：WSL / Linux 源码运行

```bash
git clone https://github.com/oukai0529/AnimeGuardian.git
cd AnimeGuardian
sudo apt update && sudo apt install -y p7zip-full
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp config.json.example config.json
```

常用运行命令：

```bash
python main.py --web             # 启动 Web 控制台 + 后台定时调度（默认）
python main.py --once            # 单次同步（适合 Windows 任务计划程序 / cron）
python main.py --daemon          # 无界面后台轮询
python main.py --health-check    # 检测追番源 / qBt / AI / Gist / 存储连通性
python main.py --bangumi-auth    # 交互式获取 Bangumi OAuth Token
python main.py --archive <path>  # 手动加密归档并上传指定文件/目录
```

---

## 🧩 qBittorrent 完成自动归档（可选）

在 qBittorrent **[设置] -> [下载完成后运行外部程序]** 中填入：

* **WSL 环境**：`wsl -d Ubuntu -e /你的路径/venv/bin/python /你的路径/AnimeGuardian/post_process.py "%F"`
* **Docker / Linux 环境**：`python3 /app/post_process.py "%F"`

---

## 🔓 如何解密恢复？

1. **推荐**：使用配套的 [**AutoArchive v2.0**](https://github.com/oukai0529/AutoArchive) 桌面工具，配置同一个 GitHub Gist，直接拖入 `.7z` 或 `.7z.001` 一键还原。
2. **手动**：在 Web 控制台 **密钥保险库** 标签页搜索对应文件名并点击 **复制密码**，用 7-Zip 解压。

---

## 🧪 运行测试

```bash
pip install pytest
pytest -v
```

---

## 📄 开源协议

本项目基于 [MIT License](LICENSE) 开源。
