#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
批量图片内容识别 + AI 重命名脚本
==================================

用途：
    读取指定文件夹中的图片，调用多模态 AI API 识别图片内容，
    根据内容自动生成简短的中文文件名，并批量重命名图片。

环境变量配置：
    AI_API_KEY   - API 密钥（必填）
    AI_MODEL     - 多模态模型名称（必填），例如 gpt-4o、qwen-vl-max、claude-3-opus 等
    AI_BASE_URL  - API Base URL（必填），例如 https://api.openai.com/v1

命令行使用方式：
    # 预览模式（默认，不修改文件）
    python batch_rename_images.py --folder ./photos

    # 正式执行模式（真正重命名文件）
    python batch_rename_images.py --folder ./photos --execute

    # 带可选参数
    python batch_rename_images.py --folder ./photos --execute --recursive --limit 10 --retries 3 --timeout 60

预览模式与正式执行模式的区别：
    - 预览模式（默认）：只输出重命名计划，不修改任何文件。
    - 正式执行模式（--execute）：确认计划后实际执行文件重命名。
"""

import os
import sys
import re
import argparse
import base64
import json
import time
import urllib.request
import urllib.error
import ssl
from pathlib import Path


# ============================================================
# 配置常量
# ============================================================

# 支持的图片格式（小写）
SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}

# MIME Type 映射
MIME_TYPE_MAP = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}

# 文件名非法字符正则
INVALID_CHARS_PATTERN = re.compile(r'[/\\:*?"<>|]')

# 需要删除的引号字符
QUOTE_CHARS = '"\'"''""''「」『』【】'

# 多余的标点符号（保留字母数字和中文字符、空格、下划线、短横线）
EXTRA_PUNCTUATION_PATTERN = re.compile(r'[,\.!;:，。！；：、…—【】《》（）\(\)\[\]{}#@%&*+=~`]')

# 多空格正则
MULTI_SPACE_PATTERN = re.compile(r'\s{2,}')

# 文件名最大中文长度
MAX_FILENAME_LENGTH = 20

# 备用文件名
FALLBACK_FILENAME = "未识别图片"

# 默认 API 超时（秒）
DEFAULT_TIMEOUT = 60

# 默认重试次数
DEFAULT_RETRIES = 2

# 序号格式
INDEX_FORMAT = "_{:03d}"


# ============================================================
# 命令行参数解析
# ============================================================

def parse_args() -> argparse.Namespace:
    """解析命令行参数。"""
    parser = argparse.ArgumentParser(
        description="批量图片内容识别 + AI 重命名脚本",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
    python batch_rename_images.py --folder ./photos
    python batch_rename_images.py --folder ./photos --execute
    python batch_rename_images.py --folder ./photos --execute --recursive --limit 10
        """,
    )
    parser.add_argument(
        "--folder",
        required=True,
        help="要处理的图片文件夹路径",
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        default=False,
        help="正式执行重命名（不传则仅预览）",
    )
    parser.add_argument(
        "--recursive",
        action="store_true",
        default=False,
        help="递归扫描子文件夹",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="限制最多处理的图片数量，方便测试",
    )
    parser.add_argument(
        "--retries",
        type=int,
        default=DEFAULT_RETRIES,
        help=f"API 调用失败重试次数（默认：{DEFAULT_RETRIES}）",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=DEFAULT_TIMEOUT,
        help=f"API 请求超时时间，单位秒（默认：{DEFAULT_TIMEOUT}）",
    )
    return parser.parse_args()


# ============================================================
# 环境变量检查与配置读取
# ============================================================

def _read_env(key: str) -> str:
    """读取环境变量，先进程，再从 Windows 注册表"""
    val = os.environ.get(key, "")
    if val:
        return val
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as reg:
            val = winreg.QueryValueEx(reg, key)[0]
    except Exception:
        pass
    return val or ""


def get_api_config() -> dict:
    """从环境变量读取 API 配置，缺少必要变量时给出错误提示并退出。"""
    api_key = _read_env("AI_API_KEY").strip()
    model = _read_env("AI_MODEL").strip()
    base_url = _read_env("AI_BASE_URL").strip()

    missing = []
    if not api_key:
        missing.append("AI_API_KEY")
    if not model:
        missing.append("AI_MODEL")
    if not base_url:
        missing.append("AI_BASE_URL")

    if missing:
        print(f"错误：缺少以下环境变量：{', '.join(missing)}")
        print()
        print("请设置以下环境变量后重试：")
        print("  AI_API_KEY=你的 API Key")
        print("  AI_MODEL=你的多模态模型名称")
        print("  AI_BASE_URL=https://api.example.com/v1")
        print()
        print("示例（PowerShell）：")
        print('  $env:AI_API_KEY="sk-xxxx"')
        print('  $env:AI_MODEL="gpt-4o"')
        print('  $env:AI_BASE_URL="https://api.openai.com/v1"')
        sys.exit(1)

    # 确保 base_url 末尾没有多余的斜杠
    base_url = base_url.rstrip("/")

    return {
        "api_key": api_key,
        "model": model,
        "base_url": base_url,
    }


# ============================================================
# 图片文件扫描
# ============================================================

def scan_images(folder: str, recursive: bool = False, limit: int = None) -> list:
    """扫描文件夹中的图片文件。

    Args:
        folder: 文件夹路径
        recursive: 是否递归扫描子文件夹
        limit: 最多返回的图片数量

    Returns:
        图片文件的 Path 对象列表
    """
    folder_path = Path(folder)

    if not folder_path.exists():
        print(f"错误：文件夹不存在 —— {folder}")
        sys.exit(1)

    if not folder_path.is_dir():
        print(f"错误：路径不是文件夹 —— {folder}")
        sys.exit(1)

    # 如果是递归模式，使用 rglob；否则使用 glob
    if recursive:
        pattern = "**/*"
        files = folder_path.rglob(pattern)
    else:
        pattern = "*"
        files = folder_path.glob(pattern)

    # 筛选图片文件
    image_files = [
        f for f in files
        if f.is_file() and f.suffix.lower() in SUPPORTED_EXTENSIONS
    ]

    # 按文件名排序
    image_files.sort(key=lambda f: f.name)

    # 应用数量限制
    if limit is not None and limit > 0:
        image_files = image_files[:limit]

    return image_files


# ============================================================
# 图片 Base64 编码
# ============================================================

def encode_image_to_base64(image_path: Path) -> tuple:
    """将图片文件编码为 base64 字符串。

    Args:
        image_path: 图片文件路径

    Returns:
        (base64_string, mime_type) 元组
    """
    suffix = image_path.suffix.lower()
    mime_type = MIME_TYPE_MAP.get(suffix, "application/octet-stream")

    with open(image_path, "rb") as f:
        image_data = f.read()

    b64_string = base64.b64encode(image_data).decode("utf-8")
    return b64_string, mime_type


# ============================================================
# AI API 调用
# ============================================================

SYSTEM_PROMPT = """你是一个专业的中文图片内容描述工具。你的任务是查看图片内容，生成一个简短的中文文件名。

请根据图片内容，生成一个简短、准确、中文的文件名。
要求：
1. 只返回文件名主体，不要带扩展名。
2. 不要解释。
3. 不要使用标点符号。
4. 不要超过 20 个中文字符。
5. 文件名要概括图片主要内容、场景或事件。
6. 不要出现 / \\ : * ? " < > | 等文件名非法字符。
7. 如果图片中有人物，不要猜测真实姓名，只描述场景。

示例：
商场入口客流情况
夜晚街道路灯
会议室白板讨论
餐厅桌面菜品
户外草地合影"""


def call_ai_api(image_path: Path, api_config: dict, timeout: int, max_retries: int) -> str:
    """调用多模态 AI API 识别图片内容，返回建议的文件名。

    Args:
        image_path: 图片文件路径
        api_config: API 配置字典（api_key, model, base_url）
        timeout: 请求超时时间（秒）
        max_retries: 最大重试次数

    Returns:
        AI 建议的文件名主体（不含扩展名），失败时返回空字符串
    """
    b64_string, mime_type = encode_image_to_base64(image_path)
    data_url = f"data:{mime_type};base64,{b64_string}"

    # 构造 OpenAI-compatible 请求体
    request_body = {
        "model": api_config["model"],
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": [
                    {
                        "type": "image_url",
                        "image_url": {"url": data_url},
                    }
                ],
            },
        ],
        "max_tokens": 100,
        "temperature": 0.1,
    }

    json_data = json.dumps(request_body).encode("utf-8")

    # 构建请求 URL
    api_url = f"{api_config['base_url']}/chat/completions"

    last_error = None

    for attempt in range(max_retries + 1):
        try:
            req = urllib.request.Request(
                api_url,
                data=json_data,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {api_config['api_key']}",
                },
            )

            # 创建 SSL 上下文（允许自签名证书，提高兼容性）
            ctx = ssl.create_default_context()

            with urllib.request.urlopen(req, timeout=timeout, context=ctx) as response:
                response_data = json.loads(response.read().decode("utf-8"))

            # 提取 AI 返回的文本内容
            content = response_data["choices"][0]["message"]["content"]
            # 去除首尾空白和可能的换行
            filename = content.strip()
            return filename

        except urllib.error.HTTPError as e:
            last_error = f"HTTP {e.code}: {e.reason}"
            # 尝试读取响应体获取更多信息
            try:
                error_body = e.read().decode("utf-8")[:500]
                last_error += f" —— {error_body}"
            except Exception:
                pass
        except urllib.error.URLError as e:
            last_error = f"网络错误：{e.reason}"
        except (TimeoutError, OSError) as e:
            last_error = f"请求超时：{e}"
        except (KeyError, json.JSONDecodeError) as e:
            last_error = f"API 返回格式异常：{e}"
        except Exception as e:
            last_error = f"未知错误：{e}"

        # 如果不是最后一次尝试，等待后重试
        if attempt < max_retries:
            wait_seconds = (attempt + 1) * 2
            print(f"  重试 {attempt + 1}/{max_retries}，等待 {wait_seconds} 秒...")
            time.sleep(wait_seconds)

    # 所有重试都失败了
    print(f"  API 调用失败：{last_error}")
    return ""


# ============================================================
# 文件名清洗
# ============================================================

def sanitize_filename(name: str) -> str:
    """清洗 AI 返回的文件名主体。

    规则：
    1. 去掉首尾空格
    2. 去掉换行符
    3. 去掉中文或英文引号
    4. 删除文件名非法字符：/ \\ : * ? " < > |
    5. 删除多余标点符号
    6. 将多个连续空格压缩为一个空格
    7. 文件名长度限制在 20 个中文字符左右
    8. 如果清洗后为空，使用备用名称

    Args:
        name: AI 返回的原始文件名主体

    Returns:
        清洗后的有效文件名主体
    """
    if not name:
        return FALLBACK_FILENAME

    # 1. 去掉首尾空格
    name = name.strip()

    # 2. 去掉换行符
    name = name.replace("\n", "").replace("\r", "")

    # 3. 去掉中文和英文引号
    for ch in QUOTE_CHARS:
        name = name.replace(ch, "")

    # 4. 删除文件名非法字符
    name = INVALID_CHARS_PATTERN.sub("", name)

    # 5. 删除多余标点符号
    name = EXTRA_PUNCTUATION_PATTERN.sub("", name)

    # 6. 将多个连续空格压缩为一个空格
    name = MULTI_SPACE_PATTERN.sub(" ", name)

    # 7. 再次去首尾空格
    name = name.strip()

    # 8. 长度限制处理
    # 中文字符按 1 个算，英文字符按 0.5 个算
    effective_length = 0
    truncated = []
    for ch in name:
        # 判断是否为 CJK 字符或全角字符
        if '一' <= ch <= '鿿' or '　' <= ch <= '〿' or '＀' <= ch <= '￯':
            effective_length += 1
        else:
            effective_length += 0.5
        truncated.append(ch)
        if effective_length >= MAX_FILENAME_LENGTH:
            break

    name = "".join(truncated).strip()

    # 再次检查非法字符（截断可能产生不完整字符）
    name = INVALID_CHARS_PATTERN.sub("", name).strip()

    # 9. 如果清洗后为空，使用备用名称
    if not name:
        return FALLBACK_FILENAME

    return name


# ============================================================
# 重名处理
# ============================================================

def resolve_filename_collision(
    base_name: str,
    extension: str,
    target_dir: Path,
    planned_names: set,
) -> str:
    """解决文件名冲突：检查目标文件夹中已有文件和本次已计划的文件名。

    Args:
        base_name: 清洗后的文件名主体
        extension: 原始文件扩展名（如 .jpg）
        target_dir: 目标文件夹路径
        planned_names: 本次批量任务中已经计划使用的完整文件名集合

    Returns:
        不冲突的完整文件名
    """
    candidate = f"{base_name}{extension}"

    # 收集所有已占用的文件名（文件夹已有 + 本次计划）
    occupied = set()
    # 目标文件夹中已有的文件名
    if target_dir.exists():
        for f in target_dir.iterdir():
            if f.is_file():
                occupied.add(f.name.lower())  # Windows 不区分大小写
    # 本次已经计划的文件名
    for pn in planned_names:
        occupied.add(pn.lower())

    # 如果没有冲突，直接返回
    if candidate.lower() not in occupied:
        return candidate

    # 有冲突，追加序号
    index = 1
    while True:
        candidate = f"{base_name}{INDEX_FORMAT.format(index)}{extension}"
        if candidate.lower() not in occupied:
            return candidate
        index += 1
        # 安全保护：最多尝试 999 次
        if index > 999:
            # 极端情况下使用时间戳
            candidate = f"{base_name}_{int(time.time())}{extension}"
            return candidate


# ============================================================
# 主处理流程
# ============================================================

def main():
    """主函数。"""
    # 1. 解析命令行参数
    args = parse_args()
    folder = args.folder
    execute = args.execute
    recursive = args.recursive
    limit = args.limit
    max_retries = args.retries
    timeout = args.timeout

    # 2. 读取 API 配置
    api_config = get_api_config()

    # 3. 检查并扫描文件夹
    folder_path = Path(folder).resolve()
    print(f"扫描文件夹：{folder_path}")
    print(f"发现图片：{len(scan_images(str(folder_path), recursive, limit))} 张")
    print()

    # 正式扫描
    image_files = scan_images(str(folder_path), recursive, limit)

    if not image_files:
        print("没有找到支持的图片文件，退出。")
        return

    # 4. 输出模式提示
    if execute:
        print("当前模式：【正式执行】，将重命名文件")
    else:
        print("当前模式：【预览模式】，不会修改文件")
    print()
    print(f"共 {len(image_files)} 张图片待处理")
    print("-" * 60)

    # 5. 统计变量
    total = len(image_files)
    success_identified = 0
    success_renamed = 0
    failed = 0
    skipped = 0

    # 已计划的文件名集合（用于重名避免）
    planned_names: set = set()

    # 重命名计划列表（用于预览和执行）
    rename_plan: list = []

    # 6. 逐张处理图片
    for idx, image_path in enumerate(image_files, start=1):
        print(f"\n[{idx}/{total}] 正在识别：{image_path.name}")

        try:
            # 调用 AI API 获取建议文件名
            ai_name = call_ai_api(image_path, api_config, timeout, max_retries)

            if not ai_name:
                print(f"  跳过：{image_path.name}（AI 识别失败）")
                failed += 1
                continue

            print(f"  AI 建议文件名：{ai_name}")

            # 清洗文件名
            clean_name = sanitize_filename(ai_name)
            print(f"  清洗后文件名：{clean_name}")

            # 保留原扩展名
            extension = image_path.suffix.lower()

            # 解决重名冲突
            final_name = resolve_filename_collision(
                clean_name, extension, folder_path, planned_names
            )

            # 记录到计划
            planned_names.add(final_name)
            rename_plan.append((image_path, final_name))

            # 输出
            if final_name != f"{clean_name}{extension}":
                print(f"  （因重名调整为：{final_name}）")

            success_identified += 1

            # 预览模式下的输出
            if execute:
                print(f"  预览：{image_path.name} -> {final_name}")
            else:
                print(f"  预览：{image_path.name} -> {final_name}")

        except Exception as e:
            print(f"  处理失败：{image_path.name} —— {e}")
            failed += 1
            continue

    print()
    print("-" * 60)

    # 7. 如果没有 --execute，只预览，不执行
    if not execute:
        print()
        if rename_plan:
            print("以上为预览模式输出，文件未被修改。")
            print(f"如需正式执行，请添加 --execute 参数。")
        print()

        # 输出统计
        print("=" * 40)
        print("处理完成")
        print(f"总图片数：{total}")
        print(f"成功识别：{success_identified}")
        print(f"计划重命名：{len(rename_plan)}")
        print(f"失败：{failed}")
        print(f"跳过：{skipped}")
        return

    # 8. 有 --execute，执行重命名
    if not rename_plan:
        print("没有需要重命名的文件。")
        return

    print()
    print("正在执行重命名...")
    print()

    success_renamed = 0
    for image_path, final_name in rename_plan:
        try:
            target_path = folder_path / final_name
            # 双重检查：确保目标文件不存在
            if target_path.exists():
                print(f"  错误：目标文件已存在，跳过 —— {final_name}")
                skipped += 1
                continue

            image_path.rename(target_path)
            print(f"  已重命名：{image_path.name} -> {final_name}")
            success_renamed += 1
        except PermissionError as e:
            print(f"  权限错误，跳过：{image_path.name} —— {e}")
            skipped += 1
        except OSError as e:
            print(f"  系统错误，跳过：{image_path.name} —— {e}")
            skipped += 1
        except Exception as e:
            print(f"  未知错误，跳过：{image_path.name} —— {e}")
            skipped += 1

    # 9. 最终统计
    print()
    print("=" * 40)
    print("处理完成")
    print(f"总图片数：{total}")
    print(f"成功识别：{success_identified}")
    print(f"成功重命名：{success_renamed}")
    print(f"失败：{failed}")
    print(f"跳过：{skipped}")


if __name__ == "__main__":
    main()
