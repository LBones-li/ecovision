#!/usr/bin/env python3
"""创建 Gitee Pull Request（dev -> master）。

用法：
    python scripts/create_pr.py "标题" [描述文件路径] [源分支] [目标分支]

说明：
- 令牌从 ~/.gitee_token 读取（需先保存），不入库、不进脚本。
- 描述默认使用 scripts/pr-body.md 模板，或指定一个 UTF-8 描述文件。
- 中文编码安全：描述从文件读取，请求体经 ensure_ascii 转义，避免 Windows 控制台乱码。
"""
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

REPO = "LBones-li/waste-classification"
API = f"https://gitee.com/api/v5/repos/{REPO}/pulls"
SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_BODY = SCRIPT_DIR / "pr-body.md"


def read_token() -> str:
    token_path = Path.home() / ".gitee_token"
    if not token_path.is_file():
        sys.exit("错误：未找到 ~/.gitee_token，请先保存 Gitee 令牌。")
    return token_path.read_text(encoding="utf-8").strip()


def read_body(arg: str | None) -> str:
    if arg:
        path = Path(arg)
        if path.is_file():
            return path.read_text(encoding="utf-8")
        sys.exit(f"错误：描述文件不存在：{arg}")
    if DEFAULT_BODY.is_file():
        return DEFAULT_BODY.read_text(encoding="utf-8")
    return ""


def create_pr(token: str, title: str, body: str, head: str, base: str) -> None:
    payload = json.dumps(
        {
            "access_token": token,
            "title": title,
            "head": head,
            "base": base,
            "body": body,
        },
        ensure_ascii=True,
    ).encode("utf-8")
    req = urllib.request.Request(
        API, data=payload, headers={"Content-Type": "application/json;charset=UTF-8"}
    )
    try:
        with urllib.request.urlopen(req) as resp:
            result = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        sys.exit(f"HTTP {exc.code}：{detail}")
    print(f"PR #{result['number']} 已创建：{result['html_url']}")


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    title = sys.argv[1]
    body_arg = sys.argv[2] if len(sys.argv) > 2 else None
    head = sys.argv[3] if len(sys.argv) > 3 else "dev"
    base = sys.argv[4] if len(sys.argv) > 4 else "master"
    token = read_token()
    body = read_body(body_arg)
    create_pr(token, title, body, head, base)


if __name__ == "__main__":
    main()
