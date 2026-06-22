#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PDF 合同盖章工具
支持加载 PDF、导入公章、可视化拖拽定位、缩放、多页盖章、撤销、导出保存

依赖: PyMuPDF, Pillow, tkinter (内置)
运行: python pdf_stamp_tool.py
"""

import sys
import os
import copy
import tempfile
import shutil
import fitz  # PyMuPDF
from PIL import Image, ImageTk
import tkinter as tk
from tkinter import ttk, filedialog, messagebox


# ─── 数据模型 ──────────────────────────────────────────────

class StampInfo:
    """单个盖章记录"""
    def __init__(self, page_index, x, y, width, height, image_path):
        self.page_index = page_index   # 0-based
        self.x = x                     # PDF 坐标 x (点)
        self.y = y                     # PDF 坐标 y (点)
        self.width = width             # 宽度 (点)
        self.height = height           # 高度 (点)
        self.image_path = image_path

    def clone(self):
        return StampInfo(self.page_index, self.x, self.y,
                         self.width, self.height, self.image_path)


class HistoryManager:
    """撤销 / 重做管理器"""
    def __init__(self):
        self.undo_stack = []
        self.redo_stack = []

    def save(self, state):
        self.undo_stack.append(copy.deepcopy(state))
        self.redo_stack.clear()
        # 限制历史深度
        if len(self.undo_stack) > 50:
            self.undo_stack.pop(0)

    def undo(self, current_state):
        if not self.undo_stack:
            return None
        self.redo_stack.append(copy.deepcopy(current_state))
        return self.undo_stack.pop()

    def redo(self, current_state):
        if not self.redo_stack:
            return None
        self.undo_stack.append(copy.deepcopy(current_state))
        return self.redo_stack.pop()

    def can_undo(self):
        return len(self.undo_stack) > 0

    def can_redo(self):
        return len(self.redo_stack) > 0


# ─── 主应用 ──────────────────────────────────────────────

class PDFStampApp:
    # 默认公章占页面宽度比
    DEFAULT_STAMP_RATIO = 0.18

    def __init__(self, root):
        self.root = root
        self.root.title("PDF 合同盖章工具")
        self.root.geometry("1280x860")
        self.root.minsize(960, 640)

        # 数据
        self.pdf_path = None
        self.doc = None
        self.page_count = 0
        self.current_page = 0
        self.stamp_image_path = None
        self.stamp_pil_image = None     # PIL.Image 原始公章
        self.stamps = []                # List[StampInfo]
        self.history = HistoryManager()

        # 拖拽状态
        self.dragging = False
        self.drag_stamp = None
        self.drag_offset_x = 0
        self.drag_offset_y = 0
        self.drag_moved = False        # 是否实际移动过

        # 显示缩放
        self.zoom = 1.0

        # 图片引用 (防止 GC)
        self._stamp_photos = []

        # 公章图片缓存 (避免每次渲染重新读取)
        self._stamp_image_cache = {}

        # 构建界面
        self._build_ui()
        self._update_buttons()

    # ─── 公章图片缓存 ─────────────────────────────────────

    def _get_stamp_image(self, path):
        """获取公章图片 (带缓存)"""
        if path not in self._stamp_image_cache:
            try:
                img = Image.open(path)
                if img.mode != "RGBA":
                    img = img.convert("RGBA")
                self._stamp_image_cache[path] = img
            except Exception:
                return None
        return self._stamp_image_cache[path]

    # ─── UI 构建 ─────────────────────────────────────────

    def _build_ui(self):
        style = ttk.Style()
        style.configure("Toolbar.TButton", padding=4)

        # ── 顶部工具栏 ──
        toolbar = ttk.Frame(self.root, padding=(5, 3))
        toolbar.pack(side=tk.TOP, fill=tk.X)

        ttk.Button(toolbar, text="📂 打开 PDF", command=self.open_pdf,
                   style="Toolbar.TButton").pack(side=tk.LEFT, padx=2)
        ttk.Button(toolbar, text="🔲 导入公章", command=self.import_stamp,
                   style="Toolbar.TButton").pack(side=tk.LEFT, padx=2)

        ttk.Separator(toolbar, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=8, pady=2)

        self.btn_undo = ttk.Button(toolbar, text="↩ 撤销", command=self.undo,
                                    style="Toolbar.TButton")
        self.btn_undo.pack(side=tk.LEFT, padx=2)
        self.btn_redo = ttk.Button(toolbar, text="↪ 重做", command=self.redo,
                                    style="Toolbar.TButton")
        self.btn_redo.pack(side=tk.LEFT, padx=2)

        ttk.Separator(toolbar, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=8, pady=2)

        ttk.Button(toolbar, text="🗑 删除选中", command=self.delete_selected,
                   style="Toolbar.TButton").pack(side=tk.LEFT, padx=2)
        ttk.Button(toolbar, text="🧹 清空本页", command=self.clear_page_stamps,
                   style="Toolbar.TButton").pack(side=tk.LEFT, padx=2)

        ttk.Separator(toolbar, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=8, pady=2)

        ttk.Button(toolbar, text="📋 盖章到其他页", command=self.stamp_to_pages,
                   style="Toolbar.TButton").pack(side=tk.LEFT, padx=2)

        ttk.Separator(toolbar, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=8, pady=2)

        ttk.Button(toolbar, text="💾 导出 PDF", command=self.export_pdf,
                   style="Toolbar.TButton").pack(side=tk.LEFT, padx=2)

        # 公章缩放控制
        ttk.Separator(toolbar, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=8, pady=2)
        ttk.Label(toolbar, text="公章大小:").pack(side=tk.LEFT, padx=(4, 2))
        self.scale_var = tk.DoubleVar(value=100)
        self.scale_slider = ttk.Scale(toolbar, from_=20, to=300,
                                       variable=self.scale_var,
                                       orient=tk.HORIZONTAL,
                                       length=150,
                                       command=self._on_scale_change)
        self.scale_slider.pack(side=tk.LEFT, padx=2)
        self.scale_label = ttk.Label(toolbar, text="100%", width=5)
        self.scale_label.pack(side=tk.LEFT, padx=2)

        # 页面缩放
        ttk.Separator(toolbar, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=8, pady=2)
        ttk.Label(toolbar, text="页面缩放:").pack(side=tk.LEFT, padx=(4, 2))
        self.zoom_var = tk.DoubleVar(value=100)
        self.zoom_slider = ttk.Scale(toolbar, from_=30, to=250,
                                      variable=self.zoom_var,
                                      orient=tk.HORIZONTAL,
                                      length=120,
                                      command=self._on_zoom_change)
        self.zoom_slider.pack(side=tk.LEFT, padx=2)
        self.zoom_label = ttk.Label(toolbar, text="100%", width=5)
        self.zoom_label.pack(side=tk.LEFT, padx=2)

        # ── 中间主体 ──
        body = ttk.PanedWindow(self.root, orient=tk.HORIZONTAL)
        body.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=2, pady=2)

        # 左侧: PDF 预览
        canvas_frame = ttk.Frame(body)
        body.add(canvas_frame, weight=5)

        self.canvas = tk.Canvas(canvas_frame, bg="#525252", highlightthickness=0)
        self.h_scroll = ttk.Scrollbar(canvas_frame, orient=tk.HORIZONTAL,
                                       command=self.canvas.xview)
        self.v_scroll = ttk.Scrollbar(canvas_frame, orient=tk.VERTICAL,
                                       command=self.canvas.yview)
        self.canvas.configure(xscrollcommand=self.h_scroll.set,
                              yscrollcommand=self.v_scroll.set)
        self.v_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.h_scroll.pack(side=tk.BOTTOM, fill=tk.X)
        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        # Canvas 事件
        self.canvas.bind("<ButtonPress-1>", self._on_mouse_down)
        self.canvas.bind("<B1-Motion>", self._on_mouse_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_mouse_up)
        self.canvas.bind("<MouseWheel>", self._on_mouse_wheel)
        self.canvas.bind("<Button-4>", self._on_mouse_wheel)
        self.canvas.bind("<Button-5>", self._on_mouse_wheel)

        # 右侧面板
        right_panel = ttk.Frame(body, padding=5)
        body.add(right_panel, weight=1)

        # 页面列表
        ttk.Label(right_panel, text="📄 页面列表",
                  font=("", 10, "bold")).pack(anchor=tk.W, pady=(0, 4))
        list_frame = ttk.Frame(right_panel)
        list_frame.pack(fill=tk.BOTH, expand=True, pady=(0, 8))

        self.page_listbox = tk.Listbox(list_frame, height=8,
                                        exportselection=False,
                                        font=("", 10))
        lb_scroll = ttk.Scrollbar(list_frame, orient=tk.VERTICAL,
                                   command=self.page_listbox.yview)
        self.page_listbox.configure(yscrollcommand=lb_scroll.set)
        lb_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.page_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.page_listbox.bind("<<ListboxSelect>>", self._on_page_select)

        # 当前页信息
        info_frame = ttk.LabelFrame(right_panel, text="📄 当前页信息", padding=6)
        info_frame.pack(fill=tk.X, pady=4)
        self.info_label = ttk.Label(info_frame, text="未加载 PDF", wraplength=220,
                                     justify=tk.LEFT)
        self.info_label.pack(anchor=tk.W)

        # 公章信息
        stamp_frame = ttk.LabelFrame(right_panel, text="🔲 公章信息", padding=6)
        stamp_frame.pack(fill=tk.X, pady=4)
        self.stamp_info_label = ttk.Label(stamp_frame, text="未导入公章",
                                           wraplength=220, justify=tk.LEFT)
        self.stamp_info_label.pack(anchor=tk.W)
        self.selected_stamp_label = ttk.Label(stamp_frame, text="",
                                               wraplength=220, justify=tk.LEFT)
        self.selected_stamp_label.pack(anchor=tk.W, pady=(5, 0))

        # 操作提示
        tip_frame = ttk.LabelFrame(right_panel, text="💡 操作提示", padding=6)
        tip_frame.pack(fill=tk.X, pady=4)
        ttk.Label(tip_frame, wraplength=220, justify=tk.LEFT,
                  text="1. 先打开 PDF，再导入公章\n"
                       "2. 点击页面空白处添加公章\n"
                       "3. 拖拽公章调整位置\n"
                       "4. 选中公章后拖动滑块调大小\n"
                       "5. 鼠标滚轮缩放页面视图\n"
                       "6. Ctrl+Z 撤销 / Ctrl+Y 重做").pack(anchor=tk.W)

        # ── 底部状态栏 ──
        self.status_bar = ttk.Label(self.root, text="就绪 — 请打开 PDF 文件",
                                     relief=tk.SUNKEN, anchor=tk.W, padding=(5, 2))
        self.status_bar.pack(side=tk.BOTTOM, fill=tk.X)

        # 键盘快捷键
        self.root.bind("<Control-z>", lambda e: self.undo())
        self.root.bind("<Control-y>", lambda e: self.redo())
        self.root.bind("<Delete>", lambda e: self.delete_selected())
        self.root.bind("<Left>", lambda e: self._navigate_page(-1))
        self.root.bind("<Right>", lambda e: self._navigate_page(1))

    # ─── PDF 操作 ─────────────────────────────────────────

    def open_pdf(self):
        path = filedialog.askopenfilename(
            title="选择 PDF 文件",
            filetypes=[("PDF 文件", "*.pdf"), ("所有文件", "*.*")]
        )
        if not path:
            return
        try:
            self.doc = fitz.open(path)
            self.pdf_path = path
            self.page_count = len(self.doc)
            self.current_page = 0
            self.stamps.clear()
            self.history = HistoryManager()
            self._stamp_image_cache.clear()
        except Exception as e:
            messagebox.showerror("打开失败", f"无法打开 PDF:\n{e}")
            return

        self.page_listbox.delete(0, tk.END)
        for i in range(self.page_count):
            self.page_listbox.insert(tk.END, f"  第 {i+1} 页")
        self.page_listbox.selection_set(0)
        self.page_listbox.see(0)

        # 自动调整缩放使页面适合显示
        self._auto_fit_zoom()
        self._render_current_page()
        self._update_info()
        self._update_buttons()
        self.status_bar.config(
            text=f"已加载: {os.path.basename(path)}  ({self.page_count} 页)")

    def import_stamp(self):
        path = filedialog.askopenfilename(
            title="选择公章图片",
            filetypes=[("图片文件", "*.png *.jpg *.jpeg *.bmp *.tiff *.webp"),
                       ("PNG (推荐透明背景)", "*.png"),
                       ("所有文件", "*.*")]
        )
        if not path:
            return
        try:
            img = Image.open(path)
            if img.mode != "RGBA":
                img = img.convert("RGBA")
            self.stamp_pil_image = img
            self.stamp_image_path = path
            # 更新缓存
            self._stamp_image_cache[path] = img
        except Exception as e:
            messagebox.showerror("导入失败", f"无法读取公章图片:\n{e}")
            return

        self.stamp_info_label.config(
            text=f"文件: {os.path.basename(path)}\n"
                 f"尺寸: {img.width} x {img.height} px"
        )

        if self.doc:
            self._add_default_stamp()
        self._update_buttons()
        self.status_bar.config(text=f"已导入公章: {os.path.basename(path)}")

    # ─── 盖章操作 ─────────────────────────────────────────

    def _get_page_size(self, page_index):
        page = self.doc[page_index]
        return page.rect.width, page.rect.height

    def _add_default_stamp(self):
        if not self.doc or not self.stamp_pil_image:
            return
        self._save_history()

        pw, ph = self._get_page_size(self.current_page)
        img = self.stamp_pil_image
        aspect = img.height / img.width

        stamp_w = pw * self.DEFAULT_STAMP_RATIO
        stamp_h = stamp_w * aspect

        # 放在页面右下区域（模拟常见盖章位置）
        x = pw - stamp_w - pw * 0.08
        y = ph - stamp_h - ph * 0.08

        stamp = StampInfo(self.current_page, x, y, stamp_w, stamp_h,
                          self.stamp_image_path)
        self.stamps.append(stamp)
        self.drag_stamp = stamp

        self.scale_var.set(100)
        self.scale_label.config(text="100%")

        self._render_current_page()
        self._update_info()

    def _add_stamp_at(self, page_index, x, y, width, height):
        self._save_history()
        stamp = StampInfo(page_index, x, y, width, height, self.stamp_image_path)
        self.stamps.append(stamp)
        self.drag_stamp = stamp
        self._render_current_page()
        self._update_info()

    def delete_selected(self):
        if self.drag_stamp and self.drag_stamp in self.stamps:
            self._save_history()
            self.stamps.remove(self.drag_stamp)
            self.drag_stamp = None
            self._render_current_page()
            self._update_info()
            self._update_buttons()

    def clear_page_stamps(self):
        page_stamps = [s for s in self.stamps if s.page_index == self.current_page]
        if not page_stamps:
            return
        self._save_history()
        for s in page_stamps:
            self.stamps.remove(s)
        self.drag_stamp = None
        self._render_current_page()
        self._update_info()
        self._update_buttons()

    def stamp_to_pages(self):
        if not self.doc:
            messagebox.showwarning("提示", "请先打开 PDF")
            return
        page_stamps = [s for s in self.stamps if s.page_index == self.current_page]
        if not page_stamps:
            messagebox.showwarning("提示", "当前页没有公章，请先添加")
            return
        if self.page_count <= 1:
            messagebox.showinfo("提示", "PDF 只有一页，无需复制")
            return

        dialog = tk.Toplevel(self.root)
        dialog.title("选择目标页面")
        dialog.geometry("280x420")
        dialog.transient(self.root)
        dialog.grab_set()

        ttk.Label(dialog, text="选择要盖章的页面（可多选）:",
                  font=("", 10)).pack(padx=10, pady=8, anchor=tk.W)

        list_frame = ttk.Frame(dialog)
        list_frame.pack(fill=tk.BOTH, expand=True, padx=10)

        lb = tk.Listbox(list_frame, selectmode=tk.MULTIPLE,
                        exportselection=False, font=("", 10))
        sb = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=lb.yview)
        lb.configure(yscrollcommand=sb.set)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        lb.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        for i in range(self.page_count):
            lb.insert(tk.END, f"  第 {i+1} 页")
            if i == self.current_page:
                lb.itemconfig(i, fg="gray")

        # 全选 / 取消全选
        sel_frame = ttk.Frame(dialog)
        sel_frame.pack(fill=tk.X, padx=10, pady=4)

        def select_all():
            lb.select_set(0, tk.END)

        def deselect_all():
            lb.select_clear(0, tk.END)

        ttk.Button(sel_frame, text="全选", command=select_all).pack(side=tk.LEFT, padx=4)
        ttk.Button(sel_frame, text="取消全选", command=deselect_all).pack(side=tk.LEFT, padx=4)

        def do_apply():
            selected = lb.curselection()
            if not selected:
                messagebox.showwarning("提示", "请至少选择一页", parent=dialog)
                return
            self._save_history()
            added = 0
            for pi in selected:
                if pi == self.current_page:
                    continue
                for s in page_stamps:
                    new_stamp = StampInfo(pi, s.x, s.y, s.width, s.height, s.image_path)
                    self.stamps.append(new_stamp)
                    added += 1
            dialog.destroy()
            self._render_current_page()
            self._update_info()
            self._update_buttons()
            self.status_bar.config(text=f"已将公章复制到 {added} 个页面")

        btn_frame = ttk.Frame(dialog)
        btn_frame.pack(fill=tk.X, padx=10, pady=10)
        ttk.Button(btn_frame, text="确定盖章", command=do_apply).pack(side=tk.LEFT, padx=5)
        ttk.Button(btn_frame, text="取消", command=dialog.destroy).pack(side=tk.LEFT, padx=5)

    # ─── 撤销 / 重做 ─────────────────────────────────────

    def _save_history(self):
        self.history.save(self.stamps)

    def undo(self):
        result = self.history.undo(self.stamps)
        if result is not None:
            self.stamps = result
            self.drag_stamp = None
            self._render_current_page()
            self._update_info()
            self._update_buttons()

    def redo(self):
        result = self.history.redo(self.stamps)
        if result is not None:
            self.stamps = result
            self.drag_stamp = None
            self._render_current_page()
            self._update_info()
            self._update_buttons()

    # ─── 渲染 ─────────────────────────────────────────────

    def _auto_fit_zoom(self):
        """根据窗口大小自动调整缩放"""
        if not self.doc:
            return
        pw, ph = self._get_page_size(self.current_page)
        # 获取 canvas 可用区域（近似）
        cw = self.canvas.winfo_width() or 800
        ch = self.canvas.winfo_height() or 600
        # 留边距
        margin = 40
        scale_w = (cw - margin) / pw
        scale_h = (ch - margin) / ph
        self.zoom = min(scale_w, scale_h, 1.5)
        self.zoom = max(0.3, self.zoom)
        pct = int(self.zoom * 100)
        self.zoom_var.set(pct)
        self.zoom_label.config(text=f"{pct}%")

    def _render_current_page(self):
        """渲染当前 PDF 页面 + 所有公章"""
        if not self.doc:
            return

        self._stamp_photos.clear()

        page = self.doc[self.current_page]
        mat = fitz.Matrix(self.zoom, self.zoom)
        pix = page.get_pixmap(matrix=mat, alpha=False)
        img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
        self._page_photo = ImageTk.PhotoImage(img)

        self.canvas.delete("all")

        cw = pix.width
        ch = pix.height
        self.canvas.configure(scrollregion=(0, 0, cw, ch))

        # 绘制白色底 + 阴影 + PDF 页面
        shadow_offset = 6
        self.canvas.create_rectangle(
            shadow_offset, shadow_offset,
            cw + shadow_offset, ch + shadow_offset,
            fill="#3a3a3a", outline=""
        )
        self.canvas.create_image(0, 0, anchor=tk.NW, image=self._page_photo,
                                  tags="pdf_page")

        # 绘制公章
        page_stamps = [s for s in self.stamps if s.page_index == self.current_page]
        for stamp in page_stamps:
            self._draw_stamp(stamp)

    def _draw_stamp(self, stamp):
        """在 Canvas 上绘制一个公章"""
        cx = stamp.x * self.zoom
        cy = stamp.y * self.zoom
        cw = stamp.width * self.zoom
        ch = stamp.height * self.zoom

        stamp_img = self._get_stamp_image(stamp.image_path)
        if stamp_img is None:
            # 加载失败，画占位框
            self.canvas.create_rectangle(
                cx, cy, cx + cw, cy + ch,
                outline="#e74c3c", width=2, dash=(4, 4), tags="stamp"
            )
            self.canvas.create_text(cx + cw/2, cy + ch/2, text="[公章]",
                                     fill="#e74c3c", font=("", 10), tags="stamp")
            return

        # 缩放公章图片
        px_w = max(1, int(cw))
        px_h = max(1, int(ch))
        resized = stamp_img.resize((px_w, px_h), Image.LANCZOS)

        # tkinter Canvas 支持 RGBA 的 PhotoImage
        photo = ImageTk.PhotoImage(resized)

        self._stamp_photos.append(photo)

        is_selected = (stamp is self.drag_stamp)
        # 如果选中，先画一个浅蓝底色
        if is_selected:
            self.canvas.create_rectangle(
                cx - 3, cy - 3, cx + cw + 3, cy + ch + 3,
                fill="", outline="#2980b9", width=2, dash=(6, 3),
                tags="selection"
            )
            # 四角手柄
            handle_size = 6
            for (hx, hy) in [(cx, cy), (cx + cw, cy),
                              (cx, cy + ch), (cx + cw, cy + ch)]:
                self.canvas.create_rectangle(
                    hx - handle_size, hy - handle_size,
                    hx + handle_size, hy + handle_size,
                    fill="#2980b9", outline="white", width=1,
                    tags="selection"
                )

        # 绘制公章图片
        self.canvas.create_image(cx, cy, anchor=tk.NW, image=photo, tags="stamp")

    def _stamp_hit_test(self, canvas_x, canvas_y):
        """检测点击是否命中某个公章"""
        page_stamps = [s for s in self.stamps if s.page_index == self.current_page]
        for stamp in reversed(page_stamps):
            cx = stamp.x * self.zoom
            cy = stamp.y * self.zoom
            cw = stamp.width * self.zoom
            ch = stamp.height * self.zoom
            if cx <= canvas_x <= cx + cw and cy <= canvas_y <= cy + ch:
                return stamp
        return None

    # ─── 鼠标事件 ─────────────────────────────────────────

    def _canvas_coords(self, event):
        return self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)

    def _on_mouse_down(self, event):
        cx, cy = self._canvas_coords(event)
        hit = self._stamp_hit_test(cx, cy)
        if hit:
            self.dragging = True
            self.drag_moved = False
            self.drag_stamp = hit
            self.drag_offset_x = cx - hit.x * self.zoom
            self.drag_offset_y = cy - hit.y * self.zoom
            self._update_scale_for_stamp(hit)
            self._render_current_page()
            self._update_info()
        else:
            if self.stamp_pil_image and self.doc:
                self._add_stamp_at_canvas_pos(cx, cy)
            else:
                if self.drag_stamp:
                    self.drag_stamp = None
                    self._render_current_page()
                    self._update_info()

    def _add_stamp_at_canvas_pos(self, cx, cy):
        pw, ph = self._get_page_size(self.current_page)
        img = self.stamp_pil_image
        aspect = img.height / img.width

        scale_pct = self.scale_var.get() / 100.0
        base_w = pw * self.DEFAULT_STAMP_RATIO
        stamp_w = base_w * scale_pct
        stamp_h = stamp_w * aspect

        # 点击位置居中
        pdf_x = (cx - stamp_w * self.zoom / 2) / self.zoom
        pdf_y = (cy - stamp_h * self.zoom / 2) / self.zoom

        # 限制在页面范围内
        pdf_x = max(0, min(pdf_x, pw - stamp_w))
        pdf_y = max(0, min(pdf_y, ph - stamp_h))

        self._add_stamp_at(self.current_page, pdf_x, pdf_y, stamp_w, stamp_h)
        self._render_current_page()
        self._update_info()
        self._update_buttons()

    def _on_mouse_drag(self, event):
        if not self.dragging or not self.drag_stamp:
            return
        cx, cy = self._canvas_coords(event)
        new_x = (cx - self.drag_offset_x) / self.zoom
        new_y = (cy - self.drag_offset_y) / self.zoom
        self.drag_stamp.x = new_x
        self.drag_stamp.y = new_y
        self.drag_moved = True
        self._render_current_page()

    def _on_mouse_up(self, event):
        if self.dragging and self.drag_stamp and self.drag_moved:
            self._save_history()
        self.dragging = False
        self.drag_moved = False
        self._update_info()

    def _on_mouse_wheel(self, event):
        """鼠标滚轮缩放页面"""
        if event.num == 4 or (hasattr(event, 'delta') and event.delta > 0):
            factor = 1.1
        elif event.num == 5 or (hasattr(event, 'delta') and event.delta < 0):
            factor = 1 / 1.1
        else:
            return

        new_zoom = self.zoom * factor
        new_zoom = max(0.3, min(2.5, new_zoom))
        self.zoom = new_zoom
        pct = int(self.zoom * 100)
        self.zoom_var.set(pct)
        self.zoom_label.config(text=f"{pct}%")
        self._render_current_page()
        self._update_info()

    # ─── 缩放控件 ─────────────────────────────────────────

    def _on_scale_change(self, value):
        pct = float(value)
        self.scale_label.config(text=f"{int(pct)}%")

        if self.drag_stamp and self.stamp_pil_image:
            pw, _ = self._get_page_size(self.current_page)
            img = self.stamp_pil_image
            aspect = img.height / img.width
            base_w = pw * self.DEFAULT_STAMP_RATIO
            scale = pct / 100.0
            new_w = base_w * scale
            new_h = new_w * aspect
            # 保持中心不变
            center_x = self.drag_stamp.x + self.drag_stamp.width / 2
            center_y = self.drag_stamp.y + self.drag_stamp.height / 2
            self.drag_stamp.width = new_w
            self.drag_stamp.height = new_h
            self.drag_stamp.x = center_x - new_w / 2
            self.drag_stamp.y = center_y - new_h / 2
            self._render_current_page()
            self._update_info()

    def _on_zoom_change(self, value):
        pct = float(value)
        self.zoom = pct / 100.0
        self.zoom_label.config(text=f"{int(pct)}%")
        self._render_current_page()
        self._update_info()

    def _update_scale_for_stamp(self, stamp):
        if not self.doc or not self.stamp_pil_image:
            return
        pw, _ = self._get_page_size(stamp.page_index)
        base_w = pw * self.DEFAULT_STAMP_RATIO
        pct = (stamp.width / base_w) * 100
        self.scale_var.set(pct)
        self.scale_label.config(text=f"{int(pct)}%")

    # ─── 页面导航 ─────────────────────────────────────────

    def _on_page_select(self, event):
        sel = self.page_listbox.curselection()
        if not sel:
            return
        new_page = sel[0]
        if new_page != self.current_page:
            self.current_page = new_page
            self.drag_stamp = None
            self._render_current_page()
            self._update_info()

    def _navigate_page(self, delta):
        """翻页 delta: +1 下一页, -1 上一页"""
        new_page = self.current_page + delta
        if 0 <= new_page < self.page_count:
            self.current_page = new_page
            self.page_listbox.selection_clear(0, tk.END)
            self.page_listbox.selection_set(new_page)
            self.page_listbox.see(new_page)
            self.drag_stamp = None
            self._render_current_page()
            self._update_info()

    # ─── 导出 ─────────────────────────────────────────────

    @staticmethod
    def _safe_fitz_open(path):
        """安全打开 PDF，处理中文路径问题"""
        try:
            return fitz.open(path)
        except Exception:
            # PyMuPDF 有时无法处理含非 ASCII 字符的路径
            # 先复制到临时 ASCII 路径再打开
            tmp_dir = tempfile.mkdtemp()
            tmp_path = os.path.join(tmp_dir, "source.pdf")
            shutil.copy2(path, tmp_path)
            return fitz.open(tmp_path), tmp_dir  # 返回额外信息用于清理

    def export_pdf(self):
        if not self.doc:
            messagebox.showwarning("提示", "请先打开 PDF")
            return
        if not self.stamps:
            messagebox.showwarning("提示", "还没有添加公章")
            return

        # 生成安全的默认文件名（避免中文导致对话框报错）
        safe_name = self._default_export_name()
        # 初始目录设为原 PDF 所在目录
        init_dir = ""
        if self.pdf_path:
            init_dir = os.path.dirname(self.pdf_path)

        save_path = filedialog.asksaveasfilename(
            title="导出盖章后的 PDF",
            defaultextension=".pdf",
            filetypes=[("PDF files", "*.pdf"), ("All files", "*.*")],
            initialdir=init_dir if init_dir else None,
            initialfile=safe_name
        )
        if not save_path:
            return

        tmp_source_dir = None
        tmp_save_path = None
        try:
            # 安全打开原始 PDF（处理中文路径）
            open_result = self._safe_fitz_open(self.pdf_path)
            if isinstance(open_result, tuple):
                new_doc, tmp_source_dir = open_result
            else:
                new_doc = open_result

            for stamp in self.stamps:
                page = new_doc[stamp.page_index]
                stamp_img = self._get_stamp_image(stamp.image_path)
                if stamp_img is None:
                    continue

                # 高质量渲染
                dpi = 200
                px_w = max(1, int(stamp.width / 72 * dpi))
                px_h = max(1, int(stamp.height / 72 * dpi))
                img = stamp_img.resize((px_w, px_h), Image.LANCZOS)

                # 使用 tempfile 安全处理
                with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
                    temp_path = tmp.name
                    img.save(temp_path, "PNG")

                try:
                    rect = fitz.Rect(stamp.x, stamp.y,
                                      stamp.x + stamp.width,
                                      stamp.y + stamp.height)
                    page.insert_image(rect, filename=temp_path, overlay=True)
                finally:
                    try:
                        os.remove(temp_path)
                    except OSError:
                        pass

            # 先保存到临时 ASCII 路径，再移到目标路径（避免中文路径问题）
            tmp_save_dir = tempfile.mkdtemp()
            tmp_save_path = os.path.join(tmp_save_dir, "output.pdf")
            new_doc.save(tmp_save_path, deflate=True, garbage=3)
            new_doc.close()

            # 移动到用户指定的路径
            shutil.move(tmp_save_path, save_path)

            messagebox.showinfo("导出成功",
                                f"盖章后的 PDF 已保存到:\n{save_path}")
            self.status_bar.config(text=f"已导出: {os.path.basename(save_path)}")
        except Exception as e:
            messagebox.showerror("导出失败", f"保存 PDF 时出错:\n{e}")
        finally:
            # 清理临时文件
            if tmp_source_dir:
                shutil.rmtree(tmp_source_dir, ignore_errors=True)
            if tmp_save_path and os.path.exists(tmp_save_dir if tmp_save_path else ""):
                shutil.rmtree(os.path.dirname(tmp_save_path), ignore_errors=True)

    def _default_export_name(self):
        """生成导出文件名，清理 Windows 不允许的字符"""
        if self.pdf_path:
            base = os.path.splitext(os.path.basename(self.pdf_path))[0]
            # 替换 Windows 文件名中的非法字符
            for ch in r'\/:*?"<>|':
                base = base.replace(ch, "_")
            return f"{base}_stamped.pdf"
        return "stamped.pdf"

    # ─── UI 更新 ─────────────────────────────────────────

    def _update_buttons(self):
        self.btn_undo.config(state=tk.NORMAL if self.history.can_undo() else tk.DISABLED)
        self.btn_redo.config(state=tk.NORMAL if self.history.can_redo() else tk.DISABLED)

    def _update_info(self):
        if self.doc:
            pw, ph = self._get_page_size(self.current_page)
            self.info_label.config(
                text=f"页码: {self.current_page + 1} / {self.page_count}\n"
                     f"页面: {pw:.0f} x {ph:.0f} pt\n"
                     f"      ({pw/72*25.4:.0f} x {ph/72*25.4:.0f} mm)\n"
                     f"缩放: {int(self.zoom * 100)}%"
            )
        else:
            self.info_label.config(text="未加载 PDF")

        if self.drag_stamp:
            s = self.drag_stamp
            self.selected_stamp_label.config(
                text=f"✅ 选中公章:\n"
                     f"位置: ({s.x:.1f}, {s.y:.1f}) pt\n"
                     f"大小: {s.width:.1f} x {s.height:.1f} pt\n"
                     f"      ({s.width/72*25.4:.1f} x {s.height/72*25.4:.1f} mm)"
            )
        else:
            page_stamps = [s for s in self.stamps if s.page_index == self.current_page]
            total = len(self.stamps)
            self.selected_stamp_label.config(
                text=f"本页公章: {len(page_stamps)} 个\n"
                     f"全部公章: {total} 个"
            )

    # ─── 启动 ─────────────────────────────────────────────

    def run(self):
        self.root.mainloop()


# ─── 入口 ──────────────────────────────────────────────

def main():
    root = tk.Tk()

    # Windows DPI 感知
    try:
        from ctypes import windll
        windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass

    app = PDFStampApp(root)
    app.run()


if __name__ == "__main__":
    main()
