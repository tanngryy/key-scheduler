#!/usr/bin/env python3
"""
定时按键工具 - 可自定义多个按键任务，按时间间隔自动执行。
使用 pyautogui 模拟按键，macOS 需在 系统设置 > 隐私与安全性 > 辅助功能 中授权终端。
"""

import json
import threading
import tkinter as tk
from tkinter import ttk, messagebox
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Literal

import pyautogui

CONFIG_FILE = Path.home() / ".key_scheduler_tasks.json"

IntervalUnit = Literal['seconds', 'minutes', 'hours']

UNITS: dict[IntervalUnit, tuple[str, int]] = {
    'seconds': ('秒', 1),
    'minutes': ('分钟', 60),
    'hours':   ('小时', 3600),
}

UI_REFRESH_MS = 500
THREAD_JOIN_TIMEOUT = 2.0
MAX_CONSECUTIVE_ERRORS = 5


@dataclass
class KeyTask:
    name: str
    key: str
    interval_value: int = 1
    interval_unit: IntervalUnit = 'seconds'
    execution_count: int = 0

    thread: Optional[threading.Thread] = field(default=None, repr=False)
    stop_event: Optional[threading.Event] = field(default=None, repr=False)

    def is_running(self) -> bool:
        return self.thread is not None and self.thread.is_alive()

    def get_interval_seconds(self) -> float:
        return self.interval_value * UNITS[self.interval_unit][1]

    def get_interval_display(self) -> str:
        label, _ = UNITS[self.interval_unit]
        return f"每 {self.interval_value} {label}"

    def to_dict(self) -> dict:
        return {
            'name': self.name,
            'key': self.key,
            'interval_value': self.interval_value,
            'interval_unit': self.interval_unit,
        }

    @classmethod
    def from_dict(cls, d: dict) -> 'KeyTask':
        return cls(
            name=d['name'],
            key=d['key'],
            interval_value=d['interval_value'],
            interval_unit=d['interval_unit'],
        )


class KeySchedulerApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("定时按键工具")
        self.root.geometry("700x500")
        self.root.resizable(True, True)

        self.tasks: list[KeyTask] = []
        self._update_job_id: Optional[str] = None
        self._dirty = False

        self._setup_ui()
        self._load_tasks()
        self._start_ui_update()

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _setup_ui(self):
        title_frame = ttk.Frame(self.root, padding=10)
        title_frame.pack(fill=tk.X)
        ttk.Label(title_frame, text="定时按键工具", font=("", 16, "bold")).pack()

        list_frame = ttk.LabelFrame(self.root, text="任务列表", padding=5)
        list_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

        columns = ('name', 'key', 'interval', 'count', 'status')
        self.tree = ttk.Treeview(list_frame, columns=columns, show='headings',
                                  selectmode='browse')
        self.tree.heading('name', text='任务名称')
        self.tree.heading('key', text='按键')
        self.tree.heading('interval', text='间隔')
        self.tree.heading('count', text='执行次数')
        self.tree.heading('status', text='状态')

        self.tree.column('name', width=120)
        self.tree.column('key', width=80)
        self.tree.column('interval', width=120)
        self.tree.column('count', width=80)
        self.tree.column('status', width=60)

        scrollbar = ttk.Scrollbar(list_frame, orient=tk.VERTICAL,
                                  command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)

        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        btn_frame = ttk.Frame(self.root, padding=10)
        btn_frame.pack(fill=tk.X, padx=10)

        row1 = ttk.Frame(btn_frame)
        row1.pack(fill=tk.X, pady=2)
        ttk.Button(row1, text="添加任务", command=self._add_task).pack(side=tk.LEFT, padx=2)
        ttk.Button(row1, text="编辑任务", command=self._edit_task).pack(side=tk.LEFT, padx=2)
        ttk.Button(row1, text="删除任务", command=self._delete_task).pack(side=tk.LEFT, padx=2)

        row2 = ttk.Frame(btn_frame)
        row2.pack(fill=tk.X, pady=2)
        ttk.Button(row2, text="启动选中", command=self._start_selected).pack(side=tk.LEFT, padx=2)
        ttk.Button(row2, text="停止选中", command=self._stop_selected).pack(side=tk.LEFT, padx=2)
        ttk.Button(row2, text="全部启动", command=self._start_all).pack(side=tk.LEFT, padx=2)
        ttk.Button(row2, text="全部停止", command=self._stop_all).pack(side=tk.LEFT, padx=2)

        row3 = ttk.Frame(btn_frame)
        row3.pack(fill=tk.X, pady=2)
        ttk.Button(row3, text="手动执行一次", command=self._execute_once).pack(side=tk.LEFT, padx=2)
        ttk.Button(row3, text="重置计数", command=self._reset_count).pack(side=tk.LEFT, padx=2)

        self.status_var = tk.StringVar(value="就绪")
        status_bar = ttk.Label(self.root, textvariable=self.status_var,
                               relief=tk.SUNKEN, anchor=tk.W, padding=5)
        status_bar.pack(side=tk.BOTTOM, fill=tk.X)

    def _start_ui_update(self):
        if self._dirty:
            self._refresh_tree()
            self._dirty = False
        self._update_job_id = self.root.after(UI_REFRESH_MS, self._start_ui_update)

    def _refresh_tree(self):
        selected_iid = self.tree.selection()
        selected_idx = None
        if selected_iid:
            try:
                selected_idx = self.tree.index(selected_iid[0])
            except tk.TclError:
                pass

        for item in self.tree.get_children():
            self.tree.delete(item)

        for task in self.tasks:
            status = "运行中" if task.is_running() else "已停止"
            self.tree.insert('', tk.END, values=(
                task.name,
                task.key,
                task.get_interval_display(),
                task.execution_count,
                status,
            ))

        if selected_idx is not None and selected_idx < len(self.tasks):
            children = self.tree.get_children()
            if selected_idx < len(children):
                self.tree.selection_set(children[selected_idx])

    def _get_selected_task(self) -> Optional[KeyTask]:
        selected = self.tree.selection()
        if not selected:
            return None
        idx = self.tree.index(selected[0])
        if 0 <= idx < len(self.tasks):
            return self.tasks[idx]
        return None

    def _require_selected(self, *, must_be_stopped: bool = False) -> Optional[KeyTask]:
        task = self._get_selected_task()
        if not task:
            messagebox.showwarning("提示", "请先选择一个任务")
            return None
        if must_be_stopped and task.is_running():
            messagebox.showwarning("提示", "请先停止任务再操作")
            return None
        return task

    def _mark_dirty(self):
        self._dirty = True

    def _add_task(self):
        dialog = TaskDialog(self.root, "添加任务")
        result = dialog.show()
        if result:
            task = KeyTask.from_dict(result)
            self.tasks.append(task)
            self._save_tasks()
            self._mark_dirty()
            self.status_var.set(f"已添加任务：{task.name}")

    def _edit_task(self):
        task = self._require_selected(must_be_stopped=True)
        if not task:
            return

        dialog = TaskDialog(self.root, "编辑任务", task.to_dict())
        result = dialog.show()
        if result:
            task.name = result['name']
            task.key = result['key']
            task.interval_value = result['interval_value']
            task.interval_unit = result['interval_unit']
            self._save_tasks()
            self._mark_dirty()
            self.status_var.set(f"已更新任务：{task.name}")

    def _delete_task(self):
        task = self._require_selected(must_be_stopped=True)
        if not task:
            return

        if messagebox.askyesno("确认", f"确定要删除任务「{task.name}」吗？"):
            self.tasks.remove(task)
            self._save_tasks()
            self._mark_dirty()
            self.status_var.set(f"已删除任务：{task.name}")

    def _start_selected(self):
        task = self._get_selected_task()
        if not task:
            messagebox.showwarning("提示", "请先选择一个任务")
            return
        if task.is_running():
            return
        self._start_task(task)

    def _stop_selected(self):
        task = self._get_selected_task()
        if not task:
            messagebox.showwarning("提示", "请先选择一个任务")
            return
        if not task.is_running():
            return
        self._stop_task(task)

    def _for_all_tasks(self, action, condition, verb: str):
        count = 0
        for task in self.tasks:
            if condition(task):
                action(task)
                count += 1
        self.status_var.set(f"已{verb} {count} 个任务")

    def _start_all(self):
        self._for_all_tasks(self._start_task, lambda t: not t.is_running(), "启动")

    def _stop_all(self):
        self._for_all_tasks(self._stop_task, lambda t: t.is_running(), "停止")

    def _execute_once(self):
        task = self._require_selected()
        if not task:
            return
        try:
            pyautogui.press(task.key)
            task.execution_count += 1
            self._mark_dirty()
            self.status_var.set(f"手动执行一次：{task.name} -> {task.key}")
        except Exception as e:
            self.status_var.set(f"执行失败：{e}")

    def _reset_count(self):
        task = self._require_selected()
        if not task:
            return
        task.execution_count = 0
        self._mark_dirty()
        self.status_var.set(f"已重置计数：{task.name}")

    def _start_task(self, task: KeyTask):
        if task.is_running():
            return

        task.stop_event = threading.Event()
        consecutive_errors = 0

        def run_loop():
            nonlocal consecutive_errors
            while True:
                interval = task.get_interval_seconds()
                if task.stop_event.wait(timeout=interval):
                    return

                try:
                    pyautogui.press(task.key)
                except Exception:
                    consecutive_errors += 1
                    if consecutive_errors >= MAX_CONSECUTIVE_ERRORS:
                        self.root.after(0, lambda t=task: self._on_task_error(t))
                        return
                    continue

                consecutive_errors = 0
                self.root.after(0, lambda t=task: self._on_key_pressed(t))

        task.thread = threading.Thread(target=run_loop, daemon=True)
        task.thread.start()
        self._mark_dirty()
        self.status_var.set(f"已启动：{task.name}")

    def _stop_task(self, task: KeyTask):
        if not task.is_running():
            return
        if task.stop_event:
            task.stop_event.set()
        if task.thread:
            task.thread.join(timeout=THREAD_JOIN_TIMEOUT)
        task.thread = None
        task.stop_event = None
        self._mark_dirty()
        self.status_var.set(f"已停止：{task.name}")

    def _on_key_pressed(self, task: KeyTask):
        task.execution_count += 1
        self._mark_dirty()

    def _on_task_error(self, task: KeyTask):
        self.status_var.set(f"任务「{task.name}」连续出错 {MAX_CONSECUTIVE_ERRORS} 次，已停止")
        if task.stop_event:
            task.stop_event.set()
        task.thread = None
        task.stop_event = None
        self._mark_dirty()

    def _load_tasks(self):
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding='utf-8'))
            self.tasks = [KeyTask.from_dict(d) for d in data]
            self.status_var.set(f"已加载 {len(self.tasks)} 个任务配置")
        except FileNotFoundError:
            pass
        except Exception as e:
            self.status_var.set(f"加载配置失败：{e}")

    def _save_tasks(self):
        try:
            data = [t.to_dict() for t in self.tasks]
            CONFIG_FILE.write_text(
                json.dumps(data, ensure_ascii=False, indent=2),
                encoding='utf-8',
            )
        except Exception as e:
            self.status_var.set(f"保存配置失败：{e}")

    def _on_close(self):
        threads = []
        for task in self.tasks:
            if task.is_running() and task.stop_event:
                task.stop_event.set()
                if task.thread:
                    threads.append(task.thread)
        for t in threads:
            t.join(timeout=THREAD_JOIN_TIMEOUT)
        if self._update_job_id:
            self.root.after_cancel(self._update_job_id)
        self.root.destroy()


class TaskDialog:
    def __init__(self, parent: tk.Tk, title: str, initial: Optional[dict] = None):
        self.result = None
        initial = initial or {}

        self.dialog = tk.Toplevel(parent)
        self.dialog.title(title)
        self.dialog.geometry("370x250")
        self.dialog.resizable(False, False)
        self.dialog.transient(parent)
        self.dialog.grab_set()

        frame = ttk.Frame(self.dialog, padding=15)
        frame.pack(fill=tk.BOTH, expand=True)

        ttk.Label(frame, text="任务名称：").grid(row=0, column=0, sticky=tk.W, pady=5)
        self.name_var = tk.StringVar(value=initial.get('name', ''))
        ttk.Entry(frame, textvariable=self.name_var, width=28).grid(row=0, column=1, pady=5, padx=5)

        ttk.Label(frame, text="按键：").grid(row=1, column=0, sticky=tk.W, pady=5)
        self.key_var = tk.StringVar(value=initial.get('key', ''))
        key_frame = ttk.Frame(frame)
        key_frame.grid(row=1, column=1, sticky=tk.W, pady=5, padx=5)
        ttk.Entry(key_frame, textvariable=self.key_var, width=12).pack(side=tk.LEFT)
        ttk.Label(key_frame, text="  如 a, enter, f1", foreground='gray').pack(side=tk.LEFT)

        ttk.Label(frame, text="间隔数值：").grid(row=2, column=0, sticky=tk.W, pady=5)
        self.interval_var = tk.StringVar(value=str(initial.get('interval_value', 1)))
        ttk.Spinbox(frame, textvariable=self.interval_var, from_=1, to=99999,
                    width=10).grid(row=2, column=1, sticky=tk.W, pady=5, padx=5)

        ttk.Label(frame, text="时间单位：").grid(row=3, column=0, sticky=tk.W, pady=5)
        self.unit_var = tk.StringVar(value=initial.get('interval_unit', 'seconds'))
        unit_frame = ttk.Frame(frame)
        unit_frame.grid(row=3, column=1, sticky=tk.W, pady=5, padx=5)
        ttk.Radiobutton(unit_frame, text='秒', value='seconds',
                        variable=self.unit_var).pack(side=tk.LEFT, padx=3)
        ttk.Radiobutton(unit_frame, text='分钟', value='minutes',
                        variable=self.unit_var).pack(side=tk.LEFT, padx=3)
        ttk.Radiobutton(unit_frame, text='小时', value='hours',
                        variable=self.unit_var).pack(side=tk.LEFT, padx=3)

        btn_frame = ttk.Frame(frame)
        btn_frame.grid(row=4, column=0, columnspan=2, pady=20)
        ttk.Button(btn_frame, text="确定", command=self._on_ok, width=12).pack(side=tk.LEFT, padx=5)
        ttk.Button(btn_frame, text="取消", command=self._on_cancel, width=12).pack(side=tk.LEFT, padx=5)

        self.dialog.bind('<Return>', lambda e: self._on_ok())
        self.dialog.bind('<Escape>', lambda e: self._on_cancel())
        self.dialog.protocol("WM_DELETE_WINDOW", self._on_cancel)

    def _on_ok(self):
        name = self.name_var.get().strip()
        key = self.key_var.get().strip()

        if not name:
            messagebox.showwarning("提示", "请输入任务名称", parent=self.dialog)
            return
        if not key:
            messagebox.showwarning("提示", "请输入按键", parent=self.dialog)
            return

        try:
            interval_value = int(self.interval_var.get())
            if interval_value < 1:
                raise ValueError
        except ValueError:
            messagebox.showwarning("提示", "间隔数值必须是正整数", parent=self.dialog)
            return

        self.result = {
            'name': name,
            'key': key,
            'interval_value': interval_value,
            'interval_unit': self.unit_var.get(),
        }
        self.dialog.destroy()

    def _on_cancel(self):
        self.result = None
        self.dialog.destroy()

    def show(self) -> Optional[dict]:
        self.dialog.wait_window()
        return self.result


def main():
    root = tk.Tk()
    KeySchedulerApp(root)
    root.mainloop()


if __name__ == '__main__':
    main()
