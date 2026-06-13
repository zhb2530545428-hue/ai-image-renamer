#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
图片 AI 重命名工具 — 桌面版
双击运行，选文件夹就行，不用敲命令。
"""

import os
import sys
import re
import json
import base64
import time
import ssl
import threading
import urllib.request
import urllib.error
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from pathlib import Path

# ── 常量 ──────────────────────────────────────────
SCRIPT_DIR = Path(__file__).parent
CONFIG_FILE = SCRIPT_DIR / "config.json"

SUPPORTED_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
MIME_MAP = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}

SYSTEM_PROMPT = """你是一个专业的中文图片内容描述工具。请根据图片内容，生成一个简短的中文文件名。
要求：
1. 只返回文件名主体，不要带扩展名，不要解释。
2. 不要使用标点符号，不要超过20个中文字符。
3. 不要出现 / \\ : * ? " < > | 等文件名非法字符。
4. 如果图片中有人物，不要猜测真实姓名，只描述场景。

示例：商场入口客流情况、夜晚街道路灯、会议室白板讨论"""


# ── 配置读写 ────────────────────────────────────────
def load_config():
    """加载配置：优先本地文件，其次环境变量/注册表"""
    if CONFIG_FILE.exists():
        try:
            return json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass

    # 兜底：从环境变量或注册表读取
    cfg = {}
    for key in ("AI_API_KEY", "AI_MODEL", "AI_BASE_URL"):
        val = os.environ.get(key, "")
        if not val:
            try:
                import winreg
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as reg:
                    val = winreg.QueryValueEx(reg, key)[0]
            except Exception:
                val = ""
        cfg[key] = val
    return cfg


def save_config(cfg):
    """保存配置到本地文件"""
    CONFIG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


# ── 工具函数 ────────────────────────────────────────
def sanitize(name):
    """清洗文件名"""
    if not name:
        return "未识别图片"
    name = name.strip().replace("\n", "").replace("\r", "")
    name = re.sub(r'[/\\:*?"<>|]', '', name)
    name = re.sub(r'["\'""''""「」『』【】]', '', name)
    name = re.sub(r'[,\.!;:，。！；：、…—【】《》（）\(\)\[\]{}#@%&*+=~`]', '', name)
    name = re.sub(r'\s{2,}', ' ', name).strip()
    if not name:
        return "未识别图片"
    n, cnt = [], 0
    for ch in name:
        cnt += 1 if '一' <= ch <= '鿿' else 0.5
        n.append(ch)
        if cnt >= 20:
            break
    result = "".join(n).strip()
    return result if result else "未识别图片"


def call_ai(image_path, api_key, model, base_url):
    """调用 AI API 获取文件名"""
    base_url = base_url.rstrip("/")
    with open(image_path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode()
    ext = Path(image_path).suffix.lower()
    mime = MIME_MAP.get(ext, "application/octet-stream")

    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": [{"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}}]},
        ],
        "max_tokens": 100,
        "temperature": 0.1,
    }

    for attempt in range(3):
        try:
            req = urllib.request.Request(
                f"{base_url}/chat/completions",
                data=json.dumps(body).encode("utf-8"),
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
            )
            with urllib.request.urlopen(req, timeout=60, context=ssl.create_default_context()) as resp:
                return json.loads(resp.read().decode())["choices"][0]["message"]["content"].strip()
        except Exception:
            if attempt < 2:
                time.sleep(2)
            else:
                raise


# ── 主窗口 ──────────────────────────────────────────
class App:
    def __init__(self):
        self.config = load_config()

        self.root = tk.Tk()
        self.root.title("图片 AI 重命名工具")
        self.root.geometry("950x680")
        self.root.minsize(750, 500)

        # ── API 配置区 ──
        cfg_frame = tk.LabelFrame(self.root, text="API 设置", padx=10, pady=6)
        cfg_frame.pack(fill="x", padx=12, pady=(10, 0))

        row1 = tk.Frame(cfg_frame)
        row1.pack(fill="x")
        tk.Label(row1, text="Key", width=8).pack(side="left")
        self.key_var = tk.StringVar(value=self.config.get("AI_API_KEY", ""))
        self.key_entry = tk.Entry(row1, textvariable=self.key_var, show="*", width=50)
        self.key_entry.pack(side="left", fill="x", expand=True)
        self.show_key = tk.BooleanVar()
        tk.Checkbutton(row1, text="显示", variable=self.show_key, command=self._toggle_key).pack(side="left", padx=4)
        tk.Button(row1, text="保存配置", command=self.save, width=10, bg="#2196F3", fg="white").pack(side="right")

        row2 = tk.Frame(cfg_frame)
        row2.pack(fill="x", pady=(4, 0))
        tk.Label(row2, text="模型", width=8).pack(side="left")
        self.model_var = tk.StringVar(value=self.config.get("AI_MODEL", ""))
        tk.Entry(row2, textvariable=self.model_var, width=30).pack(side="left")
        tk.Label(row2, text="  接口").pack(side="left", padx=(20, 0))
        self.url_var = tk.StringVar(value=self.config.get("AI_BASE_URL", ""))
        tk.Entry(row2, textvariable=self.url_var, width=35).pack(side="left", padx=4)

        # ── 工具栏 ──
        bar = tk.Frame(self.root)
        bar.pack(fill="x", padx=12, pady=(10, 0))
        tk.Button(bar, text="选择文件夹", command=self.pick_folder, width=12).pack(side="left")
        self.folder_label = tk.Label(bar, text="未选择文件夹", fg="gray")
        self.folder_label.pack(side="left", padx=10)
        tk.Button(bar, text="全部识别", command=self.start_ai, width=12).pack(side="right")
        self.progress = ttk.Progressbar(bar, length=200)
        self.progress.pack(side="right", padx=10)

        # ── 主列表 ──
        columns = ("序号", "原文件名", "AI 建议文件名", "状态")
        self.tree = ttk.Treeview(self.root, columns=columns, show="headings", selectmode="extended")
        self.tree.heading("序号", text="#")
        self.tree.heading("原文件名", text="原文件名")
        self.tree.heading("AI 建议文件名", text="AI 建议文件名")
        self.tree.heading("状态", text="状态")
        self.tree.column("序号", width=40, anchor="center")
        self.tree.column("原文件名", width=280)
        self.tree.column("AI 建议文件名", width=320)
        self.tree.column("状态", width=120, anchor="center")
        self.tree.pack(fill="both", expand=True, padx=12, pady=8)

        # ── 右键菜单 ──
        self.menu = tk.Menu(self.root, tearoff=0)
        self.menu.add_command(label="重新识别", command=self.retry_single)
        self.menu.add_command(label="手动编辑文件名", command=self.manual_edit)
        self.tree.bind("<Button-3>", self._on_right_click)

        # ── 底部 ──
        bottom = tk.Frame(self.root)
        bottom.pack(fill="x", padx=12, pady=(0, 12))
        self.info_label = tk.Label(bottom, text="就绪", fg="gray")
        self.info_label.pack(side="left")
        tk.Button(bottom, text="执行重命名", command=self.do_rename, width=14, bg="#4CAF50", fg="white").pack(side="right")

        self.folder = None
        self.images = []  # [(path, original_name, new_name, status)]

        # 提示保存状态
        loaded_from = "本地配置文件" if CONFIG_FILE.exists() else ("环境变量" if self.config.get("AI_API_KEY") else "未配置")
        self.info_label.config(text=f"API 配置来源: {loaded_from}")

    def _toggle_key(self):
        self.key_entry.config(show="" if self.show_key.get() else "*")

    def save(self):
        cfg = {
            "AI_API_KEY": self.key_var.get().strip(),
            "AI_MODEL": self.model_var.get().strip(),
            "AI_BASE_URL": self.url_var.get().strip(),
        }
        save_config(cfg)
        self.config = cfg
        self.info_label.config(text="API 配置已保存到本地 ✓")
        # 同时写到注册表，让命令行版也能用
        try:
            import winreg
            for k, v in cfg.items():
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_SET_VALUE) as reg:
                    winreg.SetValueEx(reg, k, 0, winreg.REG_SZ, v)
        except Exception:
            pass

    # ── 选择文件夹 ──
    def pick_folder(self):
        path = filedialog.askdirectory(title="选择图片文件夹")
        if not path:
            return
        self.folder = Path(path)
        self.folder_label.config(text=str(self.folder))
        self.images = []
        files = sorted([f for f in self.folder.iterdir() if f.is_file() and f.suffix.lower() in SUPPORTED_EXTS],
                       key=lambda f: f.name)
        for f in files:
            self.images.append([f, f.name, "", "待识别"])
        self.refresh_list()
        self.info_label.config(text=f"已加载 {len(self.images)} 张图片")

    def refresh_list(self):
        self.tree.delete(*self.tree.get_children())
        for i, (path, orig, new, status) in enumerate(self.images, 1):
            self.tree.insert("", "end", iid=str(i), values=(i, orig, new, status))

    # ── AI 识别 ──
    def start_ai(self):
        if not self.images:
            messagebox.showwarning("提示", "请先选择文件夹")
            return
        if not all([self.key_var.get().strip(), self.model_var.get().strip(), self.url_var.get().strip()]):
            messagebox.showwarning("提示", "请先在顶部填写 API Key / 模型 / 接口地址，并点击【保存配置】")
            return
        self.info_label.config(text="正在识别...")
        self.progress["maximum"] = len(self.images)
        self.progress["value"] = 0
        threading.Thread(target=self._ai_worker, daemon=True).start()

    def _ai_worker(self):
        key = self.key_var.get().strip()
        model = self.model_var.get().strip()
        url = self.url_var.get().strip()
        pending = [(i, item) for i, item in enumerate(self.images) if item[2] == "" or item[3] == "识别失败"]
        for idx, (orig_idx, item) in enumerate(pending):
            path, orig, _, _ = item
            self._update_tree(idx + 1, "", "识别中...")
            try:
                ai_name = call_ai(path, key, model, url)
                clean = sanitize(ai_name)
                new_filename = clean + path.suffix.lower()
                item[2] = new_filename
                item[3] = "已识别"
                self._update_tree(idx + 1 if idx + 1 <= len(self.images) else 1, new_filename, "已识别")
            except Exception as e:
                item[2] = ""
                item[3] = "识别失败"
                self._update_tree(idx + 1 if idx + 1 <= len(self.images) else 1, "", f"失败: {str(e)[:30]}")
            self.root.after(0, lambda v=idx + 1: self.progress.configure(value=v))
        self.root.after(0, self._ai_done)

    def _update_tree(self, row, new_name, status):
        def _do():
            if self.tree.exists(str(row)):
                self.tree.set(str(row), "AI 建议文件名", new_name)
                self.tree.set(str(row), "状态", status)
        self.root.after(0, _do)

    def _ai_done(self):
        success = sum(1 for _, _, _, s in self.images if s == "已识别")
        fail = sum(1 for _, _, _, s in self.images if s == "识别失败")
        self.info_label.config(text=f"完成：成功 {success}，失败 {fail}")
        self.refresh_list()

    # ── 右键菜单控制 ──
    def _on_right_click(self, event):
        """右键时选中行并弹出动态菜单"""
        row = self.tree.identify_row(event.y)
        if row:
            self.tree.selection_set(row)
            # 根据状态控制"重新识别"是否可用
            item = self.images[int(row) - 1]
            if item[3] == "识别失败":
                self.menu.entryconfig("重新识别", state="normal")
            else:
                self.menu.entryconfig("重新识别", state="disabled")
            self.menu.post(event.x_root, event.y_root)

    # ── 单张重新识别 ──
    def retry_single(self):
        sel = self.tree.selection()
        if not sel:
            return
        row = int(sel[0])
        item = self.images[row - 1]
        if item[3] != "识别失败":
            return
        item[3] = "识别中..."
        self.refresh_list()
        threading.Thread(target=self._retry_worker, args=(row, item), daemon=True).start()

    def _retry_worker(self, row, item):
        key = self.key_var.get().strip()
        model = self.model_var.get().strip()
        url = self.url_var.get().strip()
        path = item[0]
        try:
            ai_name = call_ai(path, key, model, url)
            clean = sanitize(ai_name)
            new_filename = clean + path.suffix.lower()
            item[2] = new_filename
            item[3] = "已识别"
        except Exception as e:
            item[2] = ""
            item[3] = "识别失败"
        self.root.after(0, self.refresh_list)

    # ── 手动编辑 ──
    def manual_edit(self):
        sel = self.tree.selection()
        if not sel:
            return
        row = int(sel[0])
        item = self.images[row - 1]
        dlg = tk.Toplevel(self.root)
        dlg.title("编辑文件名")
        dlg.geometry("500x150")
        dlg.transient(self.root)
        dlg.grab_set()
        tk.Label(dlg, text=f"原文件：{item[1]}").pack(pady=5)
        tk.Label(dlg, text="新文件名（不含后缀，可自己修改）：").pack()
        var = tk.StringVar(value=item[2].rsplit(".", 1)[0] if item[2] else "")
        entry = tk.Entry(dlg, textvariable=var, width=50)
        entry.pack(pady=5)
        entry.select_range(0, "end")
        entry.focus()

        def save():
            new_base = var.get().strip()
            if new_base:
                item[2] = new_base + item[0].suffix.lower()
                item[3] = "已编辑"
            dlg.destroy()
            self.refresh_list()

        tk.Button(dlg, text="确定", command=save, width=10).pack(pady=5)
        dlg.bind("<Return>", lambda e: save())

    # ── 执行重命名 ──
    def do_rename(self):
        ready = [(path, new) for path, _, new, s in self.images if new and s in ("已识别", "已编辑", "已重命名")]
        if not ready:
            messagebox.showwarning("提示", "没有可执行的重命名项，请先识别或手动编辑")
            return
        if not messagebox.askyesno("确认", f"确认重命名 {len(ready)} 个文件？\n此操作不可撤销。"):
            return

        done, skip = 0, 0
        seen = set()
        for path, new_name in ready:
            final = new_name
            idx = 1
            while (path.parent / final).exists() or final.lower() in seen:
                stem, ext = os.path.splitext(new_name)
                final = f"{stem}_{idx:03d}{ext}"
                idx += 1
            seen.add(final.lower())
            try:
                path.rename(path.parent / final)
                done += 1
            except Exception:
                skip += 1

        self.info_label.config(text=f"完成：重命名 {done} 个，跳过 {skip} 个")
        for item in self.images:
            if item[2]:
                item[3] = "已重命名"
        self.refresh_list()
        messagebox.showinfo("完成", f"重命名 {done} 个文件\n跳过 {skip} 个")

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    App().run()
