"""AnimeGuardian v2.0 CLI & Web Dashboard entrypoint."""

from __future__ import annotations

import argparse
import json
import sys
import time

import uvicorn

from anime_guardian.engine import AnimeGuardianEngine
from anime_guardian.sources.bangumi import BangumiSource
from anime_guardian.web.server import create_app


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="AnimeGuardian v2.0 — 全自动追番、AI 筛选、加密归档与通用冷备系统"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--web",
        action="store_true",
        help="启动 Web 控制台 + 后台定时调度（默认模式）",
    )
    mode.add_argument(
        "--once",
        action="store_true",
        help="执行单次同步（下载 + 已看归档 + TTL 清理）后退出",
    )
    mode.add_argument(
        "--daemon",
        action="store_true",
        help="无界面后台守护轮询模式",
    )
    mode.add_argument(
        "--archive",
        metavar="PATH",
        help="立即加密归档并上传指定文件或目录",
    )
    mode.add_argument(
        "--health-check",
        action="store_true",
        help="检查所有组件（追番源/qBt/AI/Gist/存储）连通性",
    )
    mode.add_argument(
        "--bangumi-auth",
        action="store_true",
        help="交互式获取 Bangumi OAuth Token 并写入 config.json",
    )
    parser.add_argument("--interval", type=int, help="覆盖配置文件中的调度间隔（分钟）")
    parser.add_argument("--host", help="覆盖 Web 控制台监听地址")
    parser.add_argument("--port", type=int, help="覆盖 Web 控制台端口")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    engine = AnimeGuardianEngine()

    if args.interval:
        engine.config["scheduler"]["interval_minutes"] = max(5, args.interval)

    if args.health_check:
        results = engine.check_health()
        print(json.dumps(results, indent=2, ensure_ascii=False))
        return 0 if all(v["ok"] for v in results.values()) else 1

    if args.bangumi_auth:
        bgm = BangumiSource(engine.config, on_token_refresh=engine._on_bangumi_token_refresh)
        bgm.run_oauth_wizard()
        print("✅ Bangumi OAuth Token 已保存至 config.json！")
        return 0

    if args.archive:
        res = engine.archive_file(args.archive)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0 if res.get("success") else 1

    if args.once:
        res = engine.run_cycle()
        print(json.dumps(res, indent=2, ensure_ascii=False))
        errs = (res.get("downloads") or {}).get("errors") or []
        return 0 if not errs else 1

    if args.daemon:
        engine.check_health()
        engine.start_scheduler()
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            engine.stop_scheduler()
            return 0

    # Default: --web (Dashboard + optional auto-start scheduler)
    host = args.host or str((engine.config.get("web") or {}).get("host") or "0.0.0.0")
    port = args.port or int((engine.config.get("web") or {}).get("port") or 8765)
    if (engine.config.get("scheduler") or {}).get("auto_start", True):
        engine.start_scheduler()
    app = create_app(engine)
    print(f"🛡️ AnimeGuardian v2.0 Web 控制台已启动: http://localhost:{port}")
    uvicorn.run(app, host=host, port=port, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
