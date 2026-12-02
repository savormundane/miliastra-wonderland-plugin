"""Show a local Lua/Canvas session and relay desktop pointer events to it."""
import base64
import io
import json
import queue
import subprocess
import tempfile
import threading
import time


def play_window(command, env):
    try:
        import tkinter as tk
        from PIL import Image, ImageTk
    except ImportError as exc:
        raise ValueError('鼠标试玩需要带 Tcl/Tk 的 Python。可用 Windows Python 安装器添加 Tcl/Tk，或用 simulate preview 回放。') from exc
    try:
        window = tk.Tk()
    except tk.TclError as exc:
        raise ValueError(f'无法打开本地试玩窗口：{exc}') from exc
    window.title('千星奇域 · 本地试玩')
    window.resizable(False, False)
    canvas = tk.Canvas(window, width=480, height=270, background='#20242b', highlightthickness=0)
    canvas.pack()
    limit = (min(1100, max(200, window.winfo_screenwidth() - 100)),
             min(700, max(150, window.winfo_screenheight() - 150)))
    frames = queue.Queue()
    events = []
    image = None
    size = None
    problem = None

    def pointer(event, kind):
        if size:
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
            nonlocal deadline
            worker.stdin.write(json.dumps({'events': events}) + '\n')
            worker.stdin.flush()
            events.clear()
            deadline = time.monotonic() + 45

        def poll():
            nonlocal image, size, problem
            try:
                line = frames.get_nowait()
            except queue.Empty:
                if time.monotonic() < deadline:
                    window.after(15, poll)
                    return
                problem = '试玩脚本或绘制超过 45 秒没有返回画面。'
            else:
                try:
                    if line is None:
                        errors.seek(0)
                        raise ValueError(errors.read().decode('utf-8', errors='replace')[-2000:] or '试玩进程已退出。')
                    frame = json.loads(line)
                    if frame:
                        size = (frame['width'], frame['height'])
                        with Image.open(io.BytesIO(base64.b64decode(frame['png']))) as raster:
                            raster.thumbnail(limit, Image.Resampling.LANCZOS)
                            image = ImageTk.PhotoImage(raster, master=window)
                        canvas.configure(width=image.width(), height=image.height())
                        canvas.itemconfigure(item, image=image)
                    request()
                    window.after(25, poll)
                    return
                except (ValueError, OSError, tk.TclError) as exc:
                    problem = str(exc)
            window.destroy()

        try:
            request()
            window.after(15, poll)
            window.mainloop()
        finally:
            worker.kill()
            worker.wait()
            reader.join()
            worker.stdin.close()
            worker.stdout.close()
        if problem:
            raise ValueError('界面试玩失败：' + problem)
