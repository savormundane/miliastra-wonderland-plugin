"""Show a local screen session and relay desktop pointer events to it."""
import io
import json
import queue
import subprocess
import tempfile
import threading
import time
from pathlib import Path


class PlayWindowError(ValueError):
    """Keep a user-selected destination available to the caller if the live worker exits."""

    def __init__(self, message, record):
        super().__init__(message)
        self.record = record


def play_window(command, env, *, record=None):
    try:
        import tkinter as tk
        from tkinter import filedialog, ttk
        from PIL import Image, ImageTk
    except ImportError as exc:
        raise ValueError('鼠标试玩需要带 Tcl/Tk 的 Python。可用 Windows Python 安装器添加 Tcl/Tk，或用 simulate preview 回放。') from exc
    try:
        window = tk.Tk()
    except tk.TclError as exc:
        raise ValueError(f'无法打开本地试玩窗口：{exc}') from exc
    window.title('千星奇域 · 软件试玩')
    window.resizable(False, False)
    canvas = tk.Canvas(window, width=480, height=270, background='#20242b', highlightthickness=0)
    canvas.pack()
    limit = (min(1100, max(200, window.winfo_screenwidth() - 100)),
             min(700, max(150, window.winfo_screenheight() - 215)))
    frames = queue.Queue()
    events = []
    image = None
    size = None
    problem = None
    starting = waiting_for_start = saving = saved = cancelled = open_review = False
    pending_poll = None
    note = None
    marks = 0
    bar = ttk.Frame(window, padding=(10, 8))
    bar.pack(fill='x')
    status = tk.StringVar(value='仅本地试玩，未记录')
    ttk.Label(bar, textvariable=status).pack(side='left', padx=(0, 12))

    def mark(_event=None):
        nonlocal note, marks
        if record is None or saving or starting or waiting_for_start or note is not None:
            return
        note = memo.get().strip()[:240]
        memo.delete(0, 'end')
        marks += 1
        status.set(f'记录中 · {marks} 处标记')
        canvas.focus_set()

    def destroy():
        if pending_poll is not None:
            window.after_cancel(pending_poll)
        window.destroy()

    def close(*, review=False):
        nonlocal saving, open_review
        if record is None:
            destroy()
        elif not saving:
            saving = True
            open_review = review
            status.set('正在保存…')
            for button in (save_button, discard_button, mark_button):
                button.configure(state='disabled')

    def discard():
        nonlocal cancelled
        cancelled = True
        destroy()

    def begin():
        nonlocal record, starting
        if record is None:
            parent = filedialog.askdirectory(parent=window, title='选择保存位置。将重新开始并记录新的一局')
            if not parent:
                return
            record = Path(parent) / time.strftime('playtest-%Y%m%d-%H%M%S')
        events.clear()
        starting = True
        status.set('记录中 · 0 处标记')
        start_button.pack_forget()
        save_button.pack(side='right')
        discard_button.pack(side='right', padx=6)
        mark_button.pack(side='right')
        memo.pack(side='right', fill='x', expand=True, padx=6)
        ttk.Label(bar, text='备注').pack(side='right')

    start_button = ttk.Button(bar, text='从头录一局…', command=begin)
    start_button.pack(side='right')
    memo = ttk.Entry(bar, width=16)
    mark_button = ttk.Button(bar, text='标记问题  F8', command=mark)
    save_button = ttk.Button(bar, text='保存并复盘', command=lambda: close(review=True))
    discard_button = ttk.Button(bar, text='放弃记录', command=discard)
    window.bind('<F8>', mark)
    memo.bind('<Return>', mark)
    window.protocol('WM_DELETE_WINDOW', close)
    if record is not None:
        begin()

    def pointer(event, kind):
        if size and not starting and not waiting_for_start and not saving:
            position = [kind, event.x * size[0] / image.width(), (1 - event.y / image.height()) * size[1]]
            if kind == 'move' and events and events[-1][0] == 'move':
                events[-1] = position
            else:
                events.append(position)

    for event_name, kind in (('<ButtonPress-1>', 'down'), ('<ButtonRelease-1>', 'up'), ('<Motion>', 'move')):
        canvas.bind(event_name, lambda event, kind=kind: pointer(event, kind))
    item = canvas.create_image(0, 0, anchor='nw')
    with tempfile.TemporaryFile() as errors:
        try:
            worker = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errors,
                                      env=env, text=True, encoding='utf-8')
        except OSError:
            window.destroy()
            raise

        def receive():
            for line in worker.stdout:
                frames.put(line)
            frames.put(None)

        reader = threading.Thread(target=receive, daemon=True)
        reader.start()
        deadline = time.monotonic() + 45

        def request():
            nonlocal deadline, starting, waiting_for_start, note
            payload = {'events': events, 'start': starting, 'note': note, 'save': saving}
            worker.stdin.write(json.dumps(payload) + '\n')
            worker.stdin.flush()
            events.clear()
            waiting_for_start, starting = starting, False
            note = None
            if saving:
                worker.stdin.close()
            deadline = time.monotonic() + 45

        def poll():
            nonlocal image, size, problem, saved, pending_poll
            pending_poll = None
            try:
                line = frames.get_nowait()
            except queue.Empty:
                if time.monotonic() < deadline:
                    pending_poll = window.after(15, poll)
                    return
                problem = '试玩脚本或绘制超过 45 秒没有返回画面。'
            else:
                try:
                    if line is None:
                        errors.seek(0)
                        raise ValueError(errors.read().decode('utf-8', errors='replace')[-2000:] or '试玩进程已退出。')
                    frame = json.loads(line)
                    if frame.get('saved'):
                        if not saving or worker.wait(timeout=10) != 0:
                            raise ValueError('试玩进程未正常结束，记录未保存。')
                        saved = True
                        window.destroy()
                        return
                    if frame:
                        size = (frame['width'], frame['height'])
                        from miliastra.client.draw import render
                        png, _ = render(frame['paint'], *size, background=(24, 26, 31, 255))
                        with Image.open(io.BytesIO(png)) as raster:
                            raster.thumbnail(limit, Image.Resampling.LANCZOS)
                            image = ImageTk.PhotoImage(raster, master=window)
                        canvas.configure(width=image.width(), height=image.height())
                        canvas.itemconfigure(item, image=image)
                    request()
                    pending_poll = window.after(25, poll)
                    return
                except (ValueError, OSError, tk.TclError, subprocess.TimeoutExpired) as exc:
                    problem = str(exc)
            window.destroy()

        try:
            request()
            pending_poll = window.after(15, poll)
            window.mainloop()
        finally:
            if worker.poll() is None:
                worker.kill()
            worker.wait()
            reader.join()
            worker.stdin.close()
            worker.stdout.close()
        if problem:
            raise PlayWindowError('界面试玩失败。' + problem, record if not cancelled else None)
        if record is not None and not cancelled and not saved:
            raise PlayWindowError('试玩窗口意外关闭，录制不完整。', record)
        return (record, open_review) if saved else None
