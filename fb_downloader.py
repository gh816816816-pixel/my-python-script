#!/usr/bin/env python3
"""臉書影片下載器:yt-dlp 的圖形介面外殼(僅本機執行)。

需求:Python 3.8+、yt-dlp、ffmpeg(合併影音用)
安裝:pip install -U yt-dlp
執行:python fb_downloader.py
"""
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

FROZEN = getattr(sys, "frozen", False)  # 是否為 PyInstaller 打包後的 exe


def app_dir():
    if FROZEN:
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


# 讓程式所在資料夾優先:旁邊的 yt-dlp.exe、ffmpeg.exe、ffprobe.exe 都能被找到
os.environ["PATH"] = app_dir() + os.pathsep + os.environ.get("PATH", "")

FB_PATTERN = re.compile(r"https?://([\w-]+\.)?(facebook\.com|fb\.watch|fb\.com|instagram\.com|instagr\.am|threads\.net|threads\.com)/", re.I)

QUALITY = {
    "最佳畫質": ["-f", "bv*+ba/b", "--merge-output-format", "mp4"],
    "1080p 以內": ["-f", "bv*[height<=1080]+ba/b[height<=1080]", "--merge-output-format", "mp4"],
    "720p 以內": ["-f", "bv*[height<=720]+ba/b[height<=720]", "--merge-output-format", "mp4"],
    "僅音訊 (mp3)": ["-x", "--audio-format", "mp3"],
}
BROWSERS = ["chrome", "firefox", "edge", "brave", "safari", "opera"]
COOKIE_MODES = ["不使用(公開影片)", "從瀏覽器讀取", "使用 cookies.txt", "程式專用登入(Firefox,推薦)"]
HELP_TEXT = """【基本使用:公開的臉書影片(不用登入)】
1. 把影片網址貼到上方網址欄(可一次貼多個,一行一個)。
2. 「登入狀態」保持「不使用(公開影片)」。
3. 按「開始下載」。
4. 完成後按儲存位置旁的「開啟」,就能看到影片。

【什麼時候需要登入?】
・公開的臉書影片:不需要登入,「登入狀態」選「不使用」即可。
・臉書社團、僅限朋友的影片,以及大部分 Instagram 內容(Reels、限時動態等):
  必須用「有觀看權限的帳號」登入後才能下載。
・程式本身不會幫您登入,也不會接觸您的密碼;它只是借用瀏覽器裡「已經登入」的狀態。

【重要:下載 IG 影片建議使用 Firefox】
・新版 Chrome 與 Edge 為了安全,加密了登入資料,yt-dlp 目前讀取不到,
  所以即使您在 Chrome / Edge 已登入 IG,程式也多半無法借用該登入狀態。
・Firefox 沒有這個限制,因此用 Firefox 登入,下載 IG 與社團影片最順利。
・平常照樣用 Chrome 或 Edge 即可,Firefox 只需在「第一次登入」時使用。
・不想安裝 Firefox?把「免安裝版 Firefox」資料夾(命名為 Firefox)放在本程式旁邊,
  程式會自動使用,不必安裝。
・完全沒有 Firefox 的電腦:公開的臉書影片仍可正常下載;
  IG / 社團影片則需準備 Firefox,或改用 cookies.txt(較麻煩)。

【最簡單的做法:程式專用登入(推薦)】
1. 「登入狀態」選「程式專用登入(Firefox,推薦)」。
2. 按「開啟登入視窗」,會開啟一個專用的 Firefox 視窗。
   ※ 請務必用這個按鈕開啟,不要自己去點 Firefox 資料夾裡的程式,
     否則登入狀態會存到別處,下載時讀不到。
3. 在該視窗登入您自己的帳號:
   ・Instagram:預設就開在登入頁。
   ・臉書(社團影片):另開分頁前往 facebook.com 登入。
   ・Threads:可直接用 IG 帳號登入。
4. 登入完成後,關閉該 Firefox 視窗。
5. 回到本程式貼上網址,按「開始下載」。之後登入狀態還在,就不用重複登入。
※ 電腦需先安裝 Firefox。

【其他登入方式】
・從瀏覽器讀取:使用您平常的瀏覽器(需已登入該網站)。選 Firefox 最可靠;
  Chrome / Edge 在新版 Windows 上多半讀不到,不建議使用。
・使用 cookies.txt:從瀏覽器匯出的登入檔,等同帳號憑證,用完請刪除,切勿轉交他人。

【注意事項】
・請用您自己的帳號,不要共用帳號或密碼。
・程式旁的 browser_profile 資料夾保存了登入狀態,請勿複製給別人。
・Instagram 對大量下載較敏感,請少量、分散使用,避免被要求驗證或暫時限制。
・Threads:yt-dlp 目前沒有正式支援,登入後仍可能顯示「Unsupported URL」。
・只下載您有權保存的內容,轉傳或公開前請先取得原作者同意。

【登入之後,每次下載】
1. 「登入狀態」選「程式專用登入(Firefox,推薦)」。
2. 貼上網址。
3. 按「開始下載」。

【遇到問題時】
・提示「尚未登入」:請依上面的登入步驟重新登入一次。
・下載失敗或沒有聲音:先按右上角「更新 yt-dlp」,再試一次。
・IG 突然要求驗證或暫時限制:請停止下載一陣子,並減少下載量。
・記錄區的文字可以複製,回報問題時一併提供會更快找到原因。
"""
PROFILE_DIR = os.path.join(app_dir(), "browser_profile")  # 專用登入資料夾,內含登入狀態,勿複製給別人


def find_firefox():
    # 優先找放在程式旁邊的免安裝版(資料夾名稱 Firefox,或 PortableApps 的 FirefoxPortable)
    here = app_dir()
    cands = [os.path.join(here, *p, "firefox.exe") for p in (
        ("Firefox",), ("Firefox", "core"),
        ("FirefoxPortable", "App", "Firefox64"), ("FirefoxPortable", "App", "Firefox"))]
    cands.append(shutil.which("firefox"))
    for env in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        base = os.environ.get(env)
        if base:
            cands.append(os.path.join(base, "Mozilla Firefox", "firefox.exe"))
    cands.append("/Applications/Firefox.app/Contents/MacOS/firefox")
    return next((c for c in cands if c and os.path.isfile(c)), None)
DEFAULT_TEMPLATE = "%(uploader)s - %(title).60s - %(timestamp>%Y%m%d_%H%M%S)s.%(ext)s"
# 清掉標題開頭的「765K views · 8.8K reactions |」之類統計文字;清完若是空的就改叫「影片」
CLEAN_ARGS = [
    "--replace-in-metadata", "title",
    r"(?i)^\s*[\d.,]+\s*[KMB萬万]?\s*(views?|次觀看|次观看)[^|]*\|?\s*", "",
    "--replace-in-metadata", "title", r"^[\s|·\-]*$", "影片",
]


def find_ytdlp():
    exe = shutil.which("yt-dlp")
    if exe:
        return [exe]
    if FROZEN:  # 打包後 sys.executable 是程式自己,不能拿來跑 -m yt_dlp
        return None
    try:
        import yt_dlp  # noqa: F401
        return [sys.executable, "-m", "yt_dlp"]
    except ImportError:
        return None


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("臉書 / IG / Threads 影片下載器 (yt-dlp)")
        self.geometry("760x720")
        self.minsize(640, 600)
        self.proc = None
        self.q = queue.Queue()
        self.ytdlp = find_ytdlp()
        self._build()
        self.after(100, self._drain)
        self._startup_check()

    # ---------- UI ----------
    def _build(self):
        pad = {"padx": 10, "pady": 4}
        root = ttk.Frame(self)
        root.pack(fill="both", expand=True, padx=6, pady=6)

        ttk.Label(root, text="影片網址(一行一個,可批次):").pack(anchor="w", **pad)
        self.urls = tk.Text(root, height=6, wrap="none")
        self.urls.pack(fill="x", **pad)

        opt = ttk.LabelFrame(root, text="選項")
        opt.pack(fill="x", **pad)
        opt.columnconfigure(1, weight=1)

        ttk.Label(opt, text="畫質").grid(row=0, column=0, sticky="w", padx=8, pady=4)
        self.quality = ttk.Combobox(opt, values=list(QUALITY), state="readonly")
        self.quality.current(0)
        self.quality.grid(row=0, column=1, sticky="ew", padx=8, pady=4)

        ttk.Label(opt, text="儲存位置").grid(row=1, column=0, sticky="w", padx=8, pady=4)
        self.outdir = tk.StringVar(value=os.path.join(os.path.expanduser("~"), "Videos"))
        ttk.Entry(opt, textvariable=self.outdir).grid(row=1, column=1, sticky="ew", padx=8, pady=4)
        dirbtns = ttk.Frame(opt)
        dirbtns.grid(row=1, column=2, padx=8)
        ttk.Button(dirbtns, text="瀏覽…", command=self._pick_dir).pack(side="left")
        ttk.Button(dirbtns, text="開啟", command=self._open_dir).pack(side="left", padx=(4, 0))

        ttk.Label(opt, text="登入狀態").grid(row=2, column=0, sticky="w", padx=8, pady=4)
        self.cookie_mode = ttk.Combobox(opt, values=COOKIE_MODES, state="readonly")
        self.cookie_mode.current(0)
        self.cookie_mode.grid(row=2, column=1, sticky="ew", padx=8, pady=4)
        self.cookie_mode.bind("<<ComboboxSelected>>", self._cookie_changed)
        help_link = tk.Label(opt, text="使用說明 / 為什麼要登入?", fg="#0645ad", cursor="hand2",
                             font=("TkDefaultFont", 9, "underline"))
        help_link.grid(row=2, column=2, padx=8)
        help_link.bind("<Button-1>", lambda _e: self._show_login_help())

        self.cookie_extra = ttk.Frame(opt)
        self.cookie_extra.grid(row=3, column=1, columnspan=2, sticky="ew", padx=8)
        self.browser = ttk.Combobox(self.cookie_extra, values=BROWSERS, state="readonly", width=12)
        self.browser.current(0)
        self.cookie_file = tk.StringVar()
        self.cookie_entry = ttk.Entry(self.cookie_extra, textvariable=self.cookie_file)
        self.cookie_btn = ttk.Button(self.cookie_extra, text="選擇檔案…", command=self._pick_cookie)
        self.login_btn = ttk.Button(self.cookie_extra, text="開啟登入視窗(登入 IG / 臉書 / Threads)", command=self._login_browser)

        ttk.Label(opt, text="檔名範本").grid(row=4, column=0, sticky="w", padx=8, pady=4)
        self.template = tk.StringVar(value=DEFAULT_TEMPLATE)
        ttk.Entry(opt, textvariable=self.template).grid(row=4, column=1, columnspan=2, sticky="ew", padx=8, pady=4)

        btns = ttk.Frame(root)
        btns.pack(fill="x", **pad)
        self.btn_dl = ttk.Button(btns, text="開始下載", command=self.start_download)
        self.btn_dl.pack(side="left")
        self.btn_fmt = ttk.Button(btns, text="查看格式 (-F)", command=self.list_formats)
        self.btn_fmt.pack(side="left", padx=6)
        self.btn_stop = ttk.Button(btns, text="停止", command=self.stop, state="disabled")
        self.btn_stop.pack(side="left")
        self.btn_upd = ttk.Button(btns, text="更新 yt-dlp", command=self.update_ytdlp)
        self.btn_upd.pack(side="right")

        self.bar = ttk.Progressbar(root, maximum=100)
        self.bar.pack(fill="x", **pad)
        self.status = tk.StringVar(value="就緒")
        ttk.Label(root, textvariable=self.status).pack(anchor="w", padx=10)

        logf = ttk.Frame(root)
        logf.pack(fill="both", expand=True, **pad)
        self.log = tk.Text(logf, height=12, state="disabled", wrap="word")
        sb = ttk.Scrollbar(logf, command=self.log.yview)
        self.log.configure(yscrollcommand=sb.set)
        self.log.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

    def _cookie_changed(self, _=None):
        for w in (self.browser, self.cookie_entry, self.cookie_btn, self.login_btn):
            w.pack_forget()
        mode = self.cookie_mode.current()
        if mode == 1:
            self.browser.pack(side="left")
        elif mode == 2:
            self.cookie_entry.pack(side="left", fill="x", expand=True)
            self.cookie_btn.pack(side="left", padx=6)
        elif mode == 3:
            self.login_btn.pack(side="left")

    def _pick_dir(self):
        d = filedialog.askdirectory(initialdir=self.outdir.get())
        if d:
            self.outdir.set(d)

    def _open_dir(self):
        d = self.outdir.get()
        os.makedirs(d, exist_ok=True)
        if os.name == "nt":
            os.startfile(d)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", d])
        else:
            subprocess.Popen(["xdg-open", d])

    def _show_login_help(self):
        win = tk.Toplevel(self)
        win.title("使用說明")
        win.geometry("560x520")
        txt = tk.Text(win, wrap="word", padx=12, pady=10)
        sb = ttk.Scrollbar(win, command=txt.yview)
        txt.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        txt.pack(fill="both", expand=True)
        txt.insert("1.0", HELP_TEXT)
        txt.configure(state="disabled")

    def _login_browser(self):
        ff = find_firefox()
        if not ff:
            messagebox.showwarning("找不到 Firefox", "此功能需要 Firefox:請安裝(https://www.mozilla.org/firefox/),\n"
                                   "或把免安裝版 Firefox 資料夾(命名為 Firefox)放在本程式旁邊。\n"
                                   "或改用「從瀏覽器讀取」使用您現有的瀏覽器。")
            return
        os.makedirs(PROFILE_DIR, exist_ok=True)
        subprocess.Popen([ff, "-no-remote", "-profile", PROFILE_DIR, "https://www.instagram.com/accounts/login/"])
        messagebox.showinfo("登入說明", "已開啟專用瀏覽器視窗。\n\n1. 登入您自己的 IG(要下載臉書社團影片,請另開分頁登入臉書;"
                            "Threads 可用 IG 帳號登入)\n2. 登入完成後,關閉該瀏覽器視窗\n3. 回到本程式即可下載\n\n"
                            "登入狀態只保存在本程式旁的 browser_profile 資料夾,只有程式的下載功能會讀取,不會上傳。")

    def _pick_cookie(self):
        f = filedialog.askopenfilename(filetypes=[("cookies.txt", "*.txt"), ("所有檔案", "*.*")])
        if f:
            self.cookie_file.set(f)

    # ---------- 工具 ----------
    def _startup_check(self):
        if not self.ytdlp:
            tip = "請把 yt-dlp.exe 放在本程式的同一個資料夾" if FROZEN else "請先執行:pip install -U yt-dlp"
            self._log(f"找不到 yt-dlp。{tip}\n")
            messagebox.showwarning("缺少 yt-dlp", f"找不到 yt-dlp。\n{tip}")
        if not shutil.which("ffmpeg"):
            self._log("提醒:找不到 ffmpeg,高畫質影音無法合併(可能只有影像或沒有聲音)。\n")

    def _log(self, text):
        self.log.configure(state="normal")
        self.log.insert("end", text)
        self.log.see("end")
        self.log.configure(state="disabled")

    def _get_urls(self):
        urls = [u.strip() for u in self.urls.get("1.0", "end").splitlines() if u.strip()]
        bad = [u for u in urls if not FB_PATTERN.match(u)]
        if not urls:
            messagebox.showinfo("提示", "請先貼上影片網址。")
            return None
        if bad:
            if not messagebox.askyesno("網址檢查", "以下網址看起來不是臉書 / IG / Threads 連結:\n\n" + "\n".join(bad[:5]) + "\n\n仍要繼續嗎?"):
                return None
        return urls

    def _cookie_args(self):
        mode = self.cookie_mode.current()
        if mode == 1:
            return ["--cookies-from-browser", self.browser.get()]
        if mode == 2:
            if not os.path.isfile(self.cookie_file.get()):
                messagebox.showinfo("提示", "請選擇有效的 cookies.txt 檔案。")
                return None
            return ["--cookies", self.cookie_file.get()]
        if mode == 3:
            if not os.path.isdir(PROFILE_DIR) or not os.listdir(PROFILE_DIR):
                messagebox.showinfo("提示", "尚未登入。請先按「開啟登入視窗」,登入後關閉該視窗再下載。")
                return None
            return ["--cookies-from-browser", f"firefox:{PROFILE_DIR}"]
        return []

    def _set_busy(self, busy):
        st = "disabled" if busy else "normal"
        for b in (self.btn_dl, self.btn_fmt, self.btn_upd):
            b.configure(state=st)
        self.btn_stop.configure(state="normal" if busy else "disabled")

    # ---------- 動作 ----------
    def start_download(self):
        if not self.ytdlp:
            return self._startup_check()
        urls = self._get_urls()
        cookies = self._cookie_args()
        if urls is None or cookies is None:
            return
        outdir = self.outdir.get()
        os.makedirs(outdir, exist_ok=True)
        cmd = (self.ytdlp + ["--encoding", "utf-8", "--newline", "--no-colors", "--ignore-errors"]
               + QUALITY[self.quality.get()] + CLEAN_ARGS + cookies
               + ["-o", os.path.join(outdir, self.template.get() or DEFAULT_TEMPLATE)] + urls)
        self._run(cmd, progress=True)

    def list_formats(self):
        if not self.ytdlp:
            return self._startup_check()
        urls = self._get_urls()
        cookies = self._cookie_args()
        if urls is None or cookies is None:
            return
        self._run(self.ytdlp + ["--encoding", "utf-8", "-F", "--no-colors"] + cookies + urls[:1], progress=False)

    def update_ytdlp(self):
        if shutil.which("yt-dlp"):
            cmd = [shutil.which("yt-dlp"), "-U"]
        else:
            cmd = [sys.executable, "-m", "pip", "install", "-U", "yt-dlp"]
        self._run(cmd, progress=False)

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            self._log("\n[已要求停止]\n")

    def _run(self, cmd, progress):
        self._set_busy(True)
        self.bar["value"] = 0
        self.status.set("執行中…")
        self._log("\n$ " + " ".join(f'"{c}"' if " " in c else c for c in cmd) + "\n")
        threading.Thread(target=self._worker, args=(cmd, progress), daemon=True).start()

    def _worker(self, cmd, progress):
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        try:
            self.proc = subprocess.Popen(
                cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace", creationflags=flags)
            for line in self.proc.stdout:
                self.q.put(("line", line, progress))
            code = self.proc.wait()
            self.q.put(("done", code, None))
        except Exception as e:  # noqa: BLE001
            self.q.put(("line", f"執行失敗:{e}\n", False))
            self.q.put(("done", -1, None))

    def _drain(self):
        try:
            while True:
                kind, a, b = self.q.get_nowait()
                if kind == "line":
                    self._log(a)
                    m = re.search(r"\[download\]\s+([\d.]+)%", a)
                    if b and m:
                        self.bar["value"] = float(m.group(1))
                        self.status.set(a.strip()[:100])
                else:
                    self._set_busy(False)
                    ok = a == 0
                    self.status.set("完成" if ok else "結束(可能有錯誤,請看記錄)")
                    if ok:
                        self.bar["value"] = 100
        except queue.Empty:
            pass
        self.after(100, self._drain)


if __name__ == "__main__":
    App().mainloop()
