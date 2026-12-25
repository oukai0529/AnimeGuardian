"""qBittorrent completion hook: delegates directly to AnimeGuardianEngine.archive_file."""

from __future__ import annotations

import json
import sys

from anime_guardian.engine import AnimeGuardianEngine


def main() -> int:
    if len(sys.argv) < 2:
        print("用法: python3 post_process.py <下载完成的视频或文件夹路径>")
        return 1
    engine = AnimeGuardianEngine()
    res = engine.archive_file(sys.argv[1])
    print(json.dumps(res, ensure_ascii=False))
    return 0 if res.get("success") else 1


if __name__ == "__main__":
    sys.exit(main())
