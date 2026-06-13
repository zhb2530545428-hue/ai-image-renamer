# 批量图片 AI 重命名工具

调用多模态 AI API 识别图片内容，根据内容自动生成中文文件名并批量重命名。

## 文件说明

| 文件 | 说明 |
|------|------|
| `batch_rename_images.py` | 命令行版，支持预览/执行模式 |
| `DianZheLi.py` | 桌面 GUI 版（Tkinter），双击运行，选文件夹即可 |
| `BATCH_AI_IMAGE_RENAME_PROMPT.md` | AI 提示词参考 |

## 环境变量

| 变量 | 说明 |
|------|------|
| `AI_API_KEY` | API 密钥（必填） |
| `AI_MODEL` | 多模态模型名称，如 `gpt-4o`、`qwen-vl-max` |
| `AI_BASE_URL` | API Base URL，如 `https://api.openai.com/v1` |

## 命令行使用

```bash
# 预览模式（不修改文件）
python batch_rename_images.py --folder ./photos

# 正式执行
python batch_rename_images.py --folder ./photos --execute

# 递归子目录 + 限制数量
python batch_rename_images.py --folder ./photos --execute --recursive --limit 10
```

## 桌面版

双击 `DianZheLi.py`，或：

```bash
python DianZheLi.py
```
