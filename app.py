# -*- coding: utf-8 -*-
"""
小红车清理工具 · 图形界面主程序（pywebview）

双击打开 → 点选自己的账号 → 点按钮。工具只改本地 acf；
431960 下载缓存由用户在资源管理器里自己删除，工具只负责打开文件夹。
不删壁纸文件、不改云端订阅、不联网、不改 Steam 程序文件。

打包（build.py 会生成图标/版本信息并调用 PyInstaller，勿手敲命令漏 DLL）：
  python build.py
自检（不弹窗）：
  python app.py --selftest
"""
import os
import sys
import re
import glob
import time
import shutil
import ctypes
import subprocess
import threading
import datetime
import tempfile
import json

# 只记方法名与耗时，不记路径、账号、ID。窗口未响应时用它定位卡在哪一步。
DIAG_PATH = os.path.join(tempfile.gettempdir(), 'we-cleaner.log')
# 首次使用注意事项只在第一次打开时弹；标记放在用户目录，别写进工具目录（可能是只读的）
_NOTICE_BASE = (os.environ.get('LOCALAPPDATA') or os.environ.get('APPDATA')
                or tempfile.gettempdir())
NOTICE_FLAG = os.path.join(_NOTICE_BASE, 'we-cleaner-notice-seen')
MEI_LIST = os.path.join(_NOTICE_BASE, 'we-cleaner-mei.txt')
LAST_EXIT = os.path.join(_NOTICE_BASE, 'we-cleaner-last-exit.txt')
LANG_FLAG = os.path.join(_NOTICE_BASE, 'we-cleaner-lang.txt')
BOOT_READY = threading.Event()


def _note_abnormal_exit(reason):
    """异常自退时留个原因，下次打开用中文告诉用户，不让工具无声消失。"""
    try:
        with open(LAST_EXIT, 'w', encoding='utf-8') as f:
            f.write(reason)
    except Exception:
        pass


def _take_abnormal_hint():
    if not os.path.isfile(LAST_EXIT):
        return ''
    try:
        with open(LAST_EXIT, encoding='utf-8') as f:
            reason = f.read().strip()
        os.remove(LAST_EXIT)
        return reason
    except Exception:
        return ''


def diag(msg):
    try:
        with open(DIAG_PATH, 'a', encoding='utf-8') as f:
            f.write('%s %s\n' % (datetime.datetime.now().strftime('%m-%d %H:%M:%S'), msg))
    except Exception:
        pass

# PyInstaller --windowed 打包后 sys.stdout / sys.stderr 可能是 None，
# clean_acf.py 里大量 print() 会被我们接走，但兜底输出对象必须可写。
_REAL_STDOUT = sys.stdout or open(os.devnull, 'w', encoding='utf-8')
if sys.stderr is None:
    sys.stderr = open(os.devnull, 'w', encoding='utf-8')


class LogWriter:
    """接住 clean_acf 的 print，并自动给真实账号 ID 打码。"""
    def __init__(self):
        self.lines = []
        self.ids = []

    def clear(self):
        self.lines = []

    def write(self, s):
        if s and s.strip():
            self.lines.append(s.rstrip())

    def flush(self):
        pass

    def drain(self):
        out = []
        for line in self.lines:
            for a in self.ids:
                if a in line:
                    line = line.replace(a, a[:4] + '*' * max(1, len(a) - 8) + a[-4:])
                try:
                    sid = str(76561197960265728 + int(a))
                    if sid in line:
                        line = line.replace(sid, sid[:7] + '*' * 6 + sid[-4:])
                except ValueError:
                    pass
            out.append([line, ''])
        self.lines = []
        return out


LOG = LogWriter()
sys.stdout = LOG
sys.stderr = LOG

import webview  # noqa: E402
import clean_acf as core  # noqa: E402

def _load_lang():
    """启动时读上次选择的语言，让前端加载前的弹窗也能说对语言。"""
    try:
        with open(LANG_FLAG, encoding='utf-8') as f:
            return 'en' if f.read().strip() == 'en' else 'zh'
    except Exception:
        return 'zh'


LANG = _load_lang()   # 前端切换时通过 set_lang 同步并写回标记文件


def T(zh, en):
    """用户可见文案。内部日志、诊断输出不走这里。"""
    return en if LANG == 'en' else zh


APP_TITLE = '小红车清理工具'


def resource_path(name):
    if getattr(sys, 'frozen', False):
        return os.path.join(sys._MEIPASS, name)
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), name)


def human(n):
    return '%.2f GB' % (n / 1024 ** 3) if n >= 1024 ** 3 else '%.1f MB' % (n / 1024 ** 2)


def size_of(path):
    if os.path.isfile(path):
        try:
            return os.path.getsize(path)
        except OSError:
            return 0
    total = 0
    for dp, dn, fn in os.walk(path):
        for f in fn:
            try:
                total += os.path.getsize(os.path.join(dp, f))
            except OSError:
                pass
    return total


def _webview2_exe(roots=None):
    """只读找 WebView2 运行时的实际可执行文件，找到返回路径，否则 None。

    2026-11-21 加：原来的检测只读注册表 pv，卸载 Edge / 残留注册表项时
    会误判成「已安装」，跳过提示直接开窗口 → 白屏。这里必须看到
    `msedgewebview2.exe` 真实存在（且不是空文件）才算可用。
    实测 `msedgewebview2.exe --version` 在 GUI 子系统下不输出、返回 13，
    不能当版本判据，所以只做文件级探测，不执行它。
    """
    if roots is None:
        roots = [
            r'C:\Program Files (x86)\Microsoft\EdgeWebView\Application',
            r'C:\Program Files\Microsoft\EdgeWebView\Application',
        ]
        la = os.environ.get('LOCALAPPDATA')
        if la:
            roots.append(os.path.join(la, 'Microsoft', 'EdgeWebView', 'Application'))
    for root in roots:
        try:
            if not root or not os.path.isdir(root):
                continue
            for name in os.listdir(root):
                if not re.match(r'^\d+\.', name):
                    continue
                exe = os.path.join(root, name, 'msedgewebview2.exe')
                if os.path.isfile(exe) and os.path.getsize(exe) > 1024:
                    return exe
        except OSError:
            continue
    return None


def webview2_ok():
    """返回 (是否可用, 版本号)。

    WebView2 可能装在 Program Files、Program Files (x86) 或用户目录（按用户安装），
    只认一个固定路径会把「明明装了」误判成「没装」，工具直接不启动。
    注册表只用来取版本号；**是否可用必须以 _webview2_exe() 找到真实文件为准**，
    否则卸载 Edge 后的残留 pv 会骗过检测，跳过提示直接白屏。
    """
    exe = _webview2_exe()
    pv_found = ''
    try:
        import winreg
        guid = r'Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}'
        for root, sub in (
            (winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate' + '\\' + guid),
            (winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\Microsoft\EdgeUpdate' + '\\' + guid),
            (winreg.HKEY_CURRENT_USER, r'Software\Microsoft\EdgeUpdate' + '\\' + guid),
        ):
            try:
                with winreg.OpenKey(root, sub) as k:
                    pv = str(winreg.QueryValueEx(k, 'pv')[0] or '').strip()
                if pv and pv != '0.0.0.0' and not pv_found:
                    pv_found = pv
            except Exception:
                continue
    except Exception:
        pass
    if exe:
        return True, pv_found
    return False, pv_found



def fit_window(want_w=800, want_h=740):
    """按屏幕工作区收缩窗口。

    固定 740 高在 1366×768 笔记本、或 150% 缩放的 1080p 上会超出屏幕，
    底部那排按钮（清缓存/还原）点不到。
    """
    try:
        class RECT(ctypes.Structure):
            _fields_ = [('left', ctypes.c_long), ('top', ctypes.c_long),
                        ('right', ctypes.c_long), ('bottom', ctypes.c_long)]
        r = RECT()
        if ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(r), 0):
            aw = int(r.right - r.left)
            ah = int(r.bottom - r.top)
            if aw > 200 and ah > 200:
                return min(want_w, aw - 40), max(480, min(want_h, ah - 60))
    except Exception as e:
        diag('fit_window failed: %r' % e)
    return want_w, want_h


def alert(text):
    try:
        ctypes.windll.user32.MessageBoxW(0, text, T(APP_TITLE, 'WE Cleaner'), 0x10)
    except Exception:
        _REAL_STDOUT.write(text + '\n') if _REAL_STDOUT else None


def steam_exe():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Valve\Steam') as k:
            v, _ = winreg.QueryValueEx(k, 'SteamExe')
            if v and os.path.isfile(v):
                return v
    except Exception:
        pass
    root = core.reg_steam_path()
    if root:
        p = os.path.join(root, 'steam.exe')
        if os.path.isfile(p):
            return p
    return None



def safe(fn):
    """任何接口抛异常都要给界面一个明确结果，绝不让 JS 的 await 永远挂起。"""
    def wrap(self, *a, **kw):
        t0 = time.perf_counter()
        diag('BEGIN %s' % fn.__name__)
        try:
            r = fn(self, *a, **kw)
            diag('END   %s  %.2fs' % (fn.__name__, time.perf_counter() - t0))
            return r
        except Exception as e:
            diag('ERROR %s  %.2fs  %r' % (fn.__name__, time.perf_counter() - t0, e))
            LOG.clear()
            try:
                state = self._state()
            except Exception:
                state = None
            return {'ok': False,
                    'lines': [[T('操作出错：%s', 'Error: %s') % e, 'tip'],
                              [T('没有改动任何文件。', 'No files were changed.'), 'dim']],
                    'state': state, 'done': None,
                    'error': T('出错了：%s\n\n没有改动任何文件。', 'Error: %s\n\nNo files were changed.') % e}
    wrap.__name__ = fn.__name__
    return wrap


# 拒写原因的英文版。core.WriteRefused 带 code 和已格式化好的中文 msg，
# 按 code 查表；表里没有的 code 退回中文原文，宁可显示中文也不糊成"校验失败"。
REFUSE_EN = {
    'steam_running': 'Steam is still running — the tool cannot edit this file.\n\n'
                     'No files were changed. Right-click the Steam tray icon and choose Exit, then try again.',
    'corrupt': 'This subscription file is structurally damaged (%s).\n\n'
               'The tool will not modify a file it cannot verify.\n'
               'Use "Restore acf backup", or send the file to the developer.\n\n'
               'No files were changed.',
    'unknown_shape': 'The config contains %d records in a format the tool does not recognise.\n\n'
                     'No files were changed. Please send the config file to the developer.',
    'count_mismatch': 'Expected to remove %d records but only matched %d — stopped.\n\n'
                      'No files were changed.',
    'cannot_read_id': 'Could not read the wallpaper IDs to remove — stopped.\n\n'
                      'No files were changed.',
    'parse_after': 'The edited content is not valid (%s) — stopped.\n\n'
                   'No files were changed.',
    'details_changed': 'The subscription details changed unexpectedly (expected %d fewer, got %d) — stopped.\n\n'
                       'No files were changed.',
    'installed_changed': 'The installed list changed unexpectedly (expected %d fewer, got %d) — stopped.\n\n'
                         'No files were changed.',
    'residue': 'Records from other accounts remain after the edit — stopped.\n\n'
               'This usually means the file uses a format the tool does not recognise. '
               'Please send the config file to the developer.\n\n'
               'No files were changed.',
}


def rebuild_en(msg):
    """core.rebuild_installed 返回的中文说明按开头特征换成英文。"""
    import re
    pairs = [
        ('Steam 还在运行，不能改这个文件。',
         'Steam is still running — the tool cannot edit this file.\n\n'
         'Right-click the tray icon and choose Exit, make sure steam.exe and '
         'steamwebhelper.exe are gone, then try again.\n\nNo files were changed.'),
        ('这个文件里没有订阅明细',
         'No subscription details (WorkshopItemDetails) in this file — nothing to fix.\n\n'
         'No files were changed.'),
        ('这个文件现在是正常的',
         'This file looks fine (installed list has %s entries and no download is needed).\n\n'
         'No fix is needed; using it on a healthy file can make things worse.\n'
         'Only use this when wallpaper files are on disk but Steam keeps re-downloading them.\n\n'
         'No files were changed.'),
        ('订阅记录里有条目，但硬盘上找不到',
         'There are subscription entries, but the wallpaper folders are missing on disk.\n\n'
         'This fix cannot help — it only tells Steam "the files are already here". '
         'If the files are genuinely missing, Steam will download them again anyway.\n\n'
         'This is a normal first download; let Steam finish.\n\nNo files were changed.'),
        ('找不到「已装清单」区块',
         'The installed-list section is missing; the file format may have changed.\n\n'
         'No files were changed.'),
        ('已重建已装清单',
         'Rebuilt the installed list with %s entries; NeedsDownload reset to zero.\nBackup: %s\n'),
        ('这个文件结构有问题',
         'This file has a structural problem; the tool will not edit it (%s).\n\n'
         'No files were changed.'),
        ('修复失败',
         'Fix failed (%s).\n\nNo files were changed.'),
    ]
    for zh, en in pairs:
        if msg.startswith(zh):
            if zh == '这个文件现在是正常的':
                m = re.search(r'已装清单 (\d+) 条', msg)
                return en % (m.group(1) if m else '?')
            if zh == '已重建已装清单':
                head = msg.split('\n备份: ', 1)
                m = re.search(r'已重建已装清单 (\d+) 条', head[0])
                backup = head[1].split('\n', 1)[0] if len(head) > 1 else ''
                out = en % (m.group(1) if m else '?', backup)
                rest = '\n'.join(head[1].split('\n')[1:]) if len(head) > 1 else ''
                k = re.search(r'跳过 (\d+) 条', rest)
                if k:
                    out += 'Skipped %s entries.\n' % k.group(1)
                out += ('\nStart Steam and check the download list — the wallpapers should be gone.\n'
                        'To undo: click Restore acf backup and pick this backup.')
                return out
            if zh in ('这个文件结构有问题', '修复失败'):
                m = re.search(r'（([^（）]*)）|\(([^()]*)\)', msg)
                detail = (m.group(1) or m.group(2)) if m else ''
                # 括号内是 Python 异常详情，英文环境常见；中文的说明翻成英文，原文保留
                return en % detail
            return en
    return msg


def refuse_en(e):
    """把 core.WriteRefused 的中文原因换成英文；按 code 从中文原文里取实参。"""
    import re
    tpl = REFUSE_EN.get(e.code)
    if not tpl:
        return e.msg
    if '%' not in tpl:
        return tpl
    if e.code in ('corrupt', 'parse_after'):
        m = re.search(r'（([^（）]*)）|\(([^()]*)\)', e.msg)
        vals = [m.group(1) or m.group(2)] if m else []
    else:
        vals = [int(x) for x in re.findall(r'\d+', e.msg)]
    if len(vals) >= tpl.count('%'):
        return tpl % tuple(vals[:tpl.count('%')])
    return tpl


class Api:
    def __init__(self):
        # 必须以下划线开头：pywebview 生成前端接口时会 dir(js_api) 并递归遍历
        # 所有非下划线属性。若把 Window 对象挂在公开属性上，后台线程 getattr
        # 窗口属性会要求切回 UI 线程，与 create_window 互等 → 整个界面死锁未响应。
        self._window = None
        self.acf = None
        self.groups = {}
        self.order = []
        self.meta = {}
        self.cache_targets = []
        self._cache_size = 0
        self.downloading = False
        self._libs = 0
        self.overview = {'ok': False}
        self.orphans = []
        self.backups = []

    # ---------- 扫描 ----------
    def _scan(self):
        found = core.find_acf()
        self.acf = found[0] if found else None
        self.groups, self.order = {}, []
        self.downloading = False
        if self.acf:
            try:
                text, _, _ = core.read_text(self.acf)
                _, _, g = core.analyse(text)
                self.groups = g
                self.order = sorted(g, key=lambda a: -len(g[a])) if g else []
                self.meta = core.account_meta()
                # NeedsDownload 非 0 = Steam 认为有东西还没下完。
                # 用它和下面的下载缓存目录一起判断"现在可能正在下"，
                # 好在界面顶部提示用户先去暂停，而不是等它下完。
                self.downloading = bool(re.search(r'"NeedsDownload"\s+"[1-9]', text))
            except Exception:
                pass
        LOG.ids = list(self.groups.keys())

        steamapps = os.path.dirname(os.path.dirname(self.acf)) if self.acf else None
        self.cache_targets = []
        if steamapps:
            dl = os.path.join(steamapps, 'workshop', 'downloads')
            folder = os.path.join(dl, '431960')
            if os.path.isdir(folder):
                self.cache_targets.append(folder)
            # 刻意不碰 state_431960_431960_*.patch：那是 Steam 的下载状态记录，
            # 订阅记录还在时删掉它们可能让 Steam 重新校验、重新下载。
            # 这些文件一共才几 KB，删了也没有任何收益。
        # 遍历缓存目录 + 全盘找库都很慢，只在扫描时算一次，别让每次点按钮都重来
        self._cache_size = sum(size_of(p) for p in self.cache_targets)
        if self._cache_size > 0:
            # downloads\431960 里还有东西 = 上一次下载没走完（下完 Steam 会清空）
            self.downloading = True
        self._libs = len(found) if found else 0

        # 每账号订阅清单（userdata）：纯读、不写、失败就静默降级成空
        try:
            self.overview = core.read_user_subscriptions(self.acf, self.groups)
        except Exception:
            self.overview = {'ok': False}

        # 孤儿目录（磁盘有、acf 没有）：纯读，实测只花 6 毫秒，开机就算
        try:
            self.orphans = core.find_orphans(self.acf)
        except Exception:
            self.orphans = []

        # 旧备份（含账号痕迹）：只读统计，供界面提示与手动清理
        try:
            self.backups = core.find_backups(self.acf)
        except Exception:
            self.backups = []
        return self

    @staticmethod
    def _tail(a):
        return a[-4:] if len(a) >= 4 else '****'

    def _current_account_id(self):
        """当前登录账号（accountid）。认不出返回 None，绝不猜。

        只信 read_user_subscriptions() 交叉核对过的结果：它要求
        loginusers.vdf 的 MostRecent 号确实存在于 userdata 账号目录，
        否则 known=False。界面与后端共用这一个判断，别另起一套。
        """
        ov = self.overview or {}
        if not ov.get('ok') or not ov.get('known'):
            return None
        for a in ov.get('accounts', []):
            if a.get('mine'):
                return str(a['id'])
        return None

    def _state(self):
        accounts = []
        cur = self._current_account_id()
        for a in self.order:
            name, when = self.meta.get(a, ('', ''))
            accounts.append({
                'name': name or (T('账号 ', 'Account ') + self._tail(a)),
                'count': len(self.groups[a]),
                'last': when or T('未知', 'unknown'),
                'tail': self._tail(a),
                'mine': bool(cur and a == cur),
            })
        cur_name = ''
        if cur:
            cur_name = self.meta.get(cur, ('', ''))[0] or (T('账号尾号 ', 'Account ending ') + self._tail(cur))
        cache = self._cache_size
        return {
            'acf': self.acf or '',
            'acf_ok': bool(self.acf),
            'steam': 'running' if core.steam_running() else 'stopped',
            'downloading': bool(self.downloading),
            'cache': human(cache) if cache else T('0 GB（已清理）', '0 GB (cleaned)'),
            'accounts': accounts,
            'known': bool(cur),
            'current_in_list': bool(cur and cur in self.groups),
            'current_name': cur_name,
            'webview2': webview2_ok(),
            'libs': self._libs,
            'overview': self.overview,
            'orphans': {
                'count': len(self.orphans),
                'size': human(sum(o['size'] for o in self.orphans)) if self.orphans else '',
                'items': [{'id': o['id'], 'size': human(o['size'])} for o in self.orphans],
            },
            'backups': {
                'count': len(self.backups),
                'size': human(sum(b['size'] for b in self.backups)) if self.backups else '',
                'items': [{'name': b['name'], 'size': human(b['size'])}
                          for b in self.backups[:8]],
            },
        }

    @staticmethod
    def _result(ok, lines, state, done=None, error=None):
        return {'ok': ok, 'lines': lines, 'state': state, 'done': done, 'error': error}

    @safe
    def refresh(self):
        LOG.clear()
        self._scan()
        state = self._state()
        lines = []
        if state['acf_ok']:
            lines.append([T('已找到配置文件', 'Config file found'), 'ok'])
            lines.append([T('配置文件里有 %d 个账号的订阅记录，共 %d 条',
                          'The config file has subscriptions for %d accounts, %d items in total') %
                          (len(state['accounts']), sum(a['count'] for a in state['accounts'])), ''])
        else:
            lines.append([T('没找到 appworkshop_431960.acf，请确认已安装 Wallpaper Engine',
                         'appworkshop_431960.acf not found — check that Wallpaper Engine is installed'), 'tip'])
        if not state['webview2']:
            lines.append([T('警告：本机缺少 WebView2 运行库，界面可能无法显示',
                         'Warning: WebView2 runtime is missing — the interface may not display'), 'tip'])
        if state['libs'] > 1:
            lines.append([T('检测到多个游戏库，当前只处理第一个',
                         'Multiple Steam libraries found; only the first one is handled'), 'tip'])
        ov = state.get('overview') or {}
        if ov.get('ok') and ov.get('known') and ov.get('others'):
            lines.append([T('这台电脑登过 %d 个 Steam 账号，其中 %d 个不是你的，累计订过 %d 张壁纸',
                          '%d Steam accounts have been used on this PC, %d of them are not yours, with %d wallpapers subscribed in total') %
                          (ov['logged'], ov['others'], ov['other_sum']), 'tip'])
        if ov.get('ok') and ov.get('other_in_acf'):
            lines.append([T('⚠ 还有 %d 条别人的订阅记录留在配置里（配置被还原成旧版本、或那个账号再登录一次，这些壁纸会被整批下回来）',
                          '⚠ %d records from other accounts remain in the config. If the config is restored to an older copy, or that account logs in again, all of these wallpapers come back') %
                          ov['other_in_acf'], 'warn'])
        return {'ok': True, 'lines': lines, 'state': state}

    # ---------- Steam ----------
    def _exit_steam(self, lines):
        if not core.steam_running():
            lines.append([T('Steam 已退出，可以安全操作', 'Steam is closed. Safe to proceed'), 'ok'])
            return True
        lines.append([T('正在请求 Steam 正常退出（不会强杀、不会丢下载）…',
                         'Asking Steam to quit gracefully (no force-kill, no lost downloads)…'), 'tip'])
        try:
            os.startfile('steam://exit')
        except Exception as e:
            lines.append([T('steam://exit 不可用，改用关闭窗口消息',
                         'steam://exit unavailable; using window close messages instead'), 'dim'])
            diag('steam://exit failed: %r' % e)
        for i in range(14):
            if not core.steam_running():
                lines.append([T('Steam 已退出', 'Steam has exited'), 'ok'])
                return True
            if i == 3:      # 约 1.6 秒后仍没退，走第二条路
                n = core.close_steam_windows()
                lines.append([T('已向 Steam 主窗口发送关闭消息（%d 个窗口，正常退出）',
                             'Sent close messages to %d Steam windows (graceful exit)') % n, 'dim'])
                diag('WM_CLOSE sent to %d steam windows' % n)
            time.sleep(0.4)
        lines.append([T('仍未能自动退出，请在 Steam 窗口点 X 或从托盘右键退出后重试',
                         'Steam did not exit. Close its window or right-click the tray icon to quit, then try again'), 'tip'])
        return False

    @safe
    def exit_steam(self):
        LOG.clear()
        lines = []
        ok = self._exit_steam(lines)
        lines += LOG.drain()
        return self._result(ok, lines, self._state(),
                            done=T('Steam 已退出。', 'Steam has exited.') if ok else None,
                            error=(T('没能自动退出 Steam。\n请在 Steam 窗口右上角点 X，'
                                     '或托盘图标右键 → 退出，然后重试。\n\n没有改动任何文件。',
                                     'Could not quit Steam automatically.\nClose the Steam window, or right-click the tray icon and choose Exit, then try again.\n\nNo files were changed.'))
                            if not ok else None)

    @safe
    def start_steam(self):
        LOG.clear()
        lines = []
        if core.steam_running():
            lines.append([T('Steam 已经在运行了', 'Steam is already running'), ''])
            return self._result(True, lines, self._state(), done=T('Steam 已经在运行。', 'Steam is already running.'))
        exe = steam_exe()
        if not exe:
            return self._result(False, [[T('没找到 steam.exe', 'steam.exe not found'), 'tip']], self._state(),
                                error=T('没找到 Steam 主程序，请手动启动。', 'steam.exe not found — please start Steam manually.'))
        try:
            subprocess.Popen([exe], close_fds=True)
            lines.append([T('正在启动 Steam…', 'Starting Steam…'), 'ok'])
            return self._result(True, lines, self._state(), done=T('Steam 已启动。', 'Steam started.'))
        except Exception as e:
            return self._result(False, [[T('启动失败：%s', 'Failed to start: %s') % e, 'tip']], self._state(),
                                error=T('启动失败：%s', 'Failed to start: %s') % e)

    # ---------- 主流程 ----------
    @safe
    def clean(self, idx):
        LOG.clear()
        lines = []
        if not self.acf or not self.order:
            return self._result(False, [[T('没找到配置文件或订阅记录', 'Config or subscription records not found'), 'tip']], self._state(),
                                error=T('没找到配置文件或订阅记录。', 'Config or subscription records not found.'))
        # idx 可以是单个序号（单选），也可以是序号数组（多选，保留多个账号）
        try:
            if isinstance(idx, (list, tuple)):
                keep_accounts = [self.order[int(i) - 1] for i in idx]
            else:
                keep_accounts = [self.order[int(idx) - 1]]
        except (ValueError, IndexError, TypeError):
            return self._result(False, [[T('请先选择账号', 'Select an account first'), 'tip']], self._state(),
                                error=T('请先在上面点选「你自己的账号」。', 'Select your own account above first.'))

        # 认得出「最近登录的账号」也绝不替用户决定保留谁（约定 3.7）。
        # 那条信息只用于界面展示和确认框提醒，后端不拦截、不改写用户的选择。

        # 先读文件确认「工具能认全」，再动 Steam。
        # 以前这道检查在写盘前最后一步，失败时用户的 Steam 已经被关掉了，
        # 却只收到一句看不懂的「残留别的账号的条目」。见约定文档 3.6。
        try:
            text, nl, bom = core.read_text(self.acf)
        except OSError:
            return self._result(False, [[T('配置文件读取失败', 'Failed to read config'), 'warn']], self._state(),
                                error=T('配置文件读不出来，已停止。\n\n没有任何文件被改动。',
                                        'The config file could not be read; stopped.\n\nNo files were changed.'))
        # unmatched_details 的 mine 支持集合：多保留账号时，全属于保留账号的畸形记录不算读不懂
        bad = [x for x in core.unmatched_details(text, mine=None)
               if not set(core.split_ids(x[0])) <= set(keep_accounts)]
        if bad:
            # 运行日志要能当"诊断报告"截图发人：写清楚几条、长什么样、可能是什么原因。
            # 片段已由 core 打码，不含原样账号 ID。
            lines.append([T('配置里有 %d 条记录工具读不懂，已停止',
                             '%d records in the config could not be read; stopped') % len(bad), 'warn'])
            lines.append([T('下面是它们的写法（数字已打码），把这一屏截图发给开发者就能定位：',
                             'Their raw form is shown below (numbers masked). Screenshot this screen for the developer:'), 'dim'])
            for i, (_, frag) in enumerate(bad[:6], 1):
                lines.append([T('  第 %d 条：%s', '  #%d: %s') % (i, frag), 'dim'])
            if len(bad) > 6:
                lines.append([T('  ……还有 %d 条，写法类似', '  ... and %d more with a similar form') % (len(bad) - 6), 'dim'])
            lines.append([T('常见原因：记录里多了一层小括号 / 文件末尾少了换行 / 一格写了多个账号。',
                             'Common causes: an extra pair of parentheses, a missing final newline, or multiple accounts in one slot.'), 'dim'])
            lines.append([T('没有改动任何文件，Steam 也没有被关闭。',
                             'No files were changed, and Steam was not closed.'), 'dim'])
            return self._result(False, lines, self._state(),
                                error=core.unknown_shape_message(len(bad), self.acf))
        if not self._exit_steam(lines):
            lines += LOG.drain()
            return self._result(False, lines, self._state(),
                                error=T('没能自动退出 Steam。\n请在 Steam 窗口右上角点 X，或托盘图标右键 → 退出，然后重试。\n\n没有改动任何文件。',
                                       'Could not quit Steam automatically.\nClose the Steam window, or right-click the tray icon and choose Exit, then try again.\n\nNo files were changed.'))
        _, _, g = core.analyse(text)
        # 条数要用 plan_ops 去重：一条共享记录会同时算进多个账号，
        # 把各账号列表长度相加会多算、导致和实际匹配数对不上而拒写。
        n, n_shared = core.plan_ops(text, keep_accounts)
        keep_count = sum(len(g.get(a, [])) for a in keep_accounts)
        if n == 0 and n_shared == 0:
            lines.append([T('没有别的账号记录，已经是干净的', 'No records from other accounts — already clean'), 'ok'])
            return self._result(True, lines, self._state(), done=T('没有别的账号记录，不用清理。', 'No records from other accounts — nothing to clean.'))
        msg = T('将删除其他账号 %d 条', 'Removing %d records from other accounts') % n
        if n_shared:
            msg += T('，另有 %d 条共享记录改成只留你选的号',
                     '; %d shared records will be changed to keep only your account') % n_shared
        lines.append([msg + T('，保留你的 %d 条', '; keeping %d of yours') % keep_count, 'tip'])
        try:
            ok = core.apply_changes(self.acf, text, nl, bom, keep_accounts, n, ask=False)
        except core.WriteRefused as e:
            # 拒写必须原样告诉用户，不能糊成"校验没通过"，更不能当成功。
            # 以前日志只留第一行，用户截图帮不上忙；现在整段原因都进运行日志。
            lines += LOG.drain()
            msg = refuse_en(e) if LANG == 'en' else e.msg
            for ln in msg.split('\n'):
                if ln.strip():
                    lines.append([ln, 'warn'])
            return self._result(False, lines, self._state(), error=msg)
        lines += LOG.drain()
        if ok:
            self._scan()
            res = self._result(
                True, lines, self._state(),
                done=T('清理完成：删除 %d 条%s，保留 %d 条。\n已装清单里对应的记录也一并删掉了，Steam 不会再认定它们该下载。\n备份已保存在配置文件旁边。',
                     'Cleaned: removed %d records%s, kept %d.\nThe matching entries in the installed list were removed too, so Steam no longer considers them needed.\nA backup was saved next to the config file.')
                     % (n, (T('、共享记录改成只留你选的号 %d 条',
                              '; %d shared records changed to keep only your account') % n_shared) if n_shared else '', keep_count))
            # 前端见到 rules 就弹「清理后要注意什么」，而不是普通完成框
            res['rules'] = True
            return res
        return self._result(False, lines, self._state(),
                            error=T('已取消，文件没有改动。', 'Cancelled — no files were changed.'))

    # ---------- 打开缓存文件夹（由用户自己删） ----------
    @safe
    def open_cache_folder(self):
        """打开下载缓存所在目录并选中 431960 文件夹，删除交给用户手动完成。

        360 的反勒索／文档保护规则盯的是「陌生进程删图片类文件」——缓存里
        159 个文件有 106 个是 jpg/mp4/gif。换任何删除接口都绕不开：实测
        SHFileOperationW 与系统外壳的 delete verb 都会被弹窗询问。
        所以工具不再删除任何缓存文件，只把文件夹打开；删除由资源管理器
        发起，用户看得见、也不会被安全软件拦。
        """
        LOG.clear()
        lines = []
        steamapps = os.path.dirname(os.path.dirname(self.acf)) if self.acf else None
        dl = os.path.join(steamapps, 'workshop', 'downloads') if steamapps else None
        folder = os.path.join(dl, '431960') if dl else None
        if not dl or not os.path.isdir(dl):
            return self._result(False, [[T('没找到下载缓存所在的文件夹', 'Download cache folder not found'), 'tip']],
                                self._state(),
                                error=T('没找到下载缓存目录，请检查 Steam 库路径。',
                                        'Download cache folder not found — check the Steam library path.'))
        target = folder if os.path.isdir(folder) else dl
        opened = False
        try:
            # /select, 会打开父目录并选中该文件夹，用户直接按 Delete 即可
            subprocess.Popen(['explorer.exe', '/select,' + os.path.normpath(target)])
            opened = True
        except Exception:
            try:
                os.startfile(dl)
                opened = True
            except Exception as e:
                diag('OPEN_FOLDER failed: %r' % e)
        if not opened:
            return self._result(False, [[T('打开文件夹失败', 'Failed to open folder'), 'tip']], self._state(),
                                error=T('没能打开文件夹。请自己到 Steam 库的 workshop\\downloads 里删除 431960。',
                                        'Could not open the folder. Go to workshop\\downloads in your Steam library and delete 431960 yourself.'))
        if os.path.isdir(folder):
            lines.append([T('已打开文件夹并选中 431960，按 Delete 删掉它即可',
                            'Opened the folder with 431960 selected — press Delete to remove it'), 'ok'])
            lines.append([T('只删 431960 这个文件夹；旁边的配置文件和 state_*.patch 不要动',
                            'Delete only the 431960 folder; leave the config file and state_*.patch files alone'), 'tip'])
        else:
            lines.append([T('已打开 downloads 文件夹，目前没有 431960 下载缓存',
                            'Opened the downloads folder — no 431960 cache at the moment'), 'ok'])
        lines += LOG.drain()
        # 不返回 done：打开文件夹就是终点，不再弹「完成」窗口
        return self._result(True, lines, self._state())

    def cache_status(self):
        """前端轮询用：只重算 431960 缓存大小，不碰 acf、不写日志、不弹窗。

        删除是在资源管理器里由用户手动完成的，工具感知不到那一刻，
        所以点「点击前往」之后由前端每隔两秒问一次，删完即更新界面。
        """
        steamapps = os.path.dirname(os.path.dirname(self.acf)) if self.acf else None
        dl = os.path.join(steamapps, 'workshop', 'downloads') if steamapps else None
        folder = os.path.join(dl, '431960') if dl else None
        self.cache_targets = [folder] if folder and os.path.isdir(folder) else []
        self._cache_size = sum(size_of(p) for p in self.cache_targets)
        return {'cache': human(self._cache_size) if self._cache_size
                else T('0 GB（已清理）', '0 GB (cleaned)')}

    # ---------- 孤儿目录（只打开，绝不代删） ----------
    @safe
    def open_orphan(self, idx):
        """打开某个孤儿目录并在资源管理器里选中它，删除交给用户按 Delete。

        和下载缓存同理：孤儿里装的也是 jpg/mp4，360 反勒索按"哪个进程在删
        图片"判定，程序代删必被弹窗。所以这里只打开，不删。
        实验 001（2026-11-07）已实证：这类目录 Steam 不认识，删了不会重下。
        """
        LOG.clear()
        lines = []
        try:
            i = int(idx)
        except (TypeError, ValueError):
            i = 0
        if not self.orphans:
            return self._result(False, [[T('没有发现无主残留', 'No orphaned folders found'), 'ok']], self._state(),
                                error=T('现在没有可清理的无主残留。', 'No orphaned folders to clean.'))
        if i < 1 or i > len(self.orphans):
            return self._result(False, [[T('编号超出范围', 'Out of range'), 'tip']], self._state(),
                                error=T('请重新点一次「前往删除」。', 'Click Go to folder again.'))
        o = self.orphans[i - 1]
        path = o['path']
        if not os.path.isdir(path):
            self._scan()
            return self._result(False, [[T('这个目录已经不在磁盘上了', 'This folder is no longer on disk'), 'ok']], self._state(),
                                error=T('这个目录已经不在了，界面已按最新状态刷新。',
                                        'The folder is gone; the interface has been refreshed.'))
        opened = False
        try:
            subprocess.Popen(['explorer.exe', '/select,' + os.path.normpath(path)])
            opened = True
        except Exception:
            try:
                os.startfile(path)
                opened = True
            except Exception as e:
                diag('OPEN_ORPHAN failed: %r' % e)
        if not opened:
            return self._result(
                False, [[T('打开文件夹失败', 'Failed to open folder'), 'tip']], self._state(),
                error=T('没能打开文件夹。请自己到 Steam 库的 workshop\\content\\431960 里删掉 %s。',
                       'Could not open the folder. Go to workshop\\content\\431960 in your Steam library and delete %s yourself.')
                       % o['id'])
        lines.append([T('已打开并选中 %s，按 Delete 删掉它即可',
                        'Opened the folder with %s selected — press Delete to remove it') % o['id'], 'ok'])
        lines.append([T('这个目录 Steam 完全不认识，删了不会重新下载',
                        'Steam does not track this folder — deleting it will not trigger a re-download'), 'tip'])
        lines += LOG.drain()
        return self._result(True, lines, self._state())

    def orphans_status(self):
        """前端轮询用：只重算孤儿列表，不写日志、不弹窗。

        删除是用户在资源管理器里手动完成的，工具感知不到那一刻，
        所以点完之后由前端定时问一次，删完即更新界面。
        """
        try:
            self.orphans = core.find_orphans(self.acf)
        except Exception:
            pass
        total = sum(o['size'] for o in self.orphans)
        return {'count': len(self.orphans),
                'size': human(total) if total else '',
                'items': [{'id': o['id'], 'size': human(o['size'])} for o in self.orphans]}

    # ---------- 旧备份（只打开文件夹，绝不代删，约定 3.9） ----------
    @safe
    def open_backups(self):
        """只打开备份所在文件夹，删除完全交给用户（约定 3.9）。

        2026-11-08 修：原实现是 `explorer.exe /select,<某个备份文件>`，
        360 主动防御报「可疑程序试图利用系统资源管理器入侵」。
        「清缓存」也用 /select，但它选中**文件夹**不会被拦；这里选中
        **具体的配置文件备份**才会触发。现在改成 os.startfile(文件夹)：
        既不创建 explorer 子进程，也不定位到单个配置文件。
        """
        LOG.clear()
        lines = []
        if not self.backups:
            return self._result(False, [[T('没有旧备份', 'No old backups'), 'ok']], self._state(),
                                error=T('现在没有旧备份，不用清理。', 'No old backups to clean.'))
        folder = os.path.dirname(self.backups[0]['path'])
        opened = False
        try:
            os.startfile(folder)
            opened = True
        except Exception as e:
            diag('OPEN_BACKUPS startfile failed: %r' % e)
            try:
                subprocess.Popen(['explorer.exe', os.path.normpath(folder)])
                opened = True
            except Exception as e2:
                diag('OPEN_BACKUPS explorer failed: %r' % e2)
        if not opened:
            return self._result(
                False, [[T('打开文件夹失败', 'Failed to open folder'), 'tip']], self._state(),
                error=T('没能打开文件夹。请自己打开这个位置：\n%s\n\n删掉里面文件名带 .bak- 的备份，别动没有后缀的配置文件本体。',
                       'Could not open the folder. Open this location yourself://n%s//n//nDelete the backups with .bak- in their names; leave the config file itself (no suffix).')
                       % folder)
        lines.append([T('已打开备份所在文件夹：%s', 'Opened the backup folder: %s') % folder, 'ok'])
        lines.append([T('把文件名带 .bak- 或 .before-restore- 的备份选中按 Delete 即可',
                        'Select the backups with .bak- or .before-restore- in their names and press Delete'), 'tip'])
        lines.append([T('只删这些备份，别动没有后缀的那个配置文件本体',
                        'Delete only those backups — leave the config file itself (no suffix)'), 'tip'])
        lines += LOG.drain()
        return self._result(True, lines, self._state())

    def backups_status(self):
        """前端轮询用：只重算备份列表，不写日志、不弹窗。"""
        try:
            self.backups = core.find_backups(self.acf)
        except Exception:
            pass
        total = sum(b['size'] for b in self.backups)
        return {'count': len(self.backups),
                'size': human(total) if total else '',
                'items': [{'name': b['name'], 'size': human(b['size'])}
                          for b in self.backups[:8]]}

    # ---------- 还原 ----------
    @safe
    def restore(self):
        LOG.clear()
        lines = []
        if not self.acf:
            return self._result(False, [[T('没找到配置文件', 'Config file not found'), 'tip']], self._state(),
                                error=T('没找到配置文件。', 'Config file not found.'))
        if core.steam_running():
            return self._result(False, [[T('Steam 正在运行，请先退出', 'Steam is running — quit it first'), 'tip']], self._state(),
                                error=T('请先退出 Steam 再还原配置文件。',
                                        'Quit Steam before restoring the config file.'))
        ok = core.do_restore(self.acf)
        lines += LOG.drain()
        if not ok:
            return self._result(False, lines, self._state(),
                                error=T('还原没有成功，具体原因写在下面的运行日志里。\n\n没有改动任何文件。',
                                'Restore failed — see the run log below for details.\n\nNo files were changed.'))
        self._scan()
        return self._result(True, lines, self._state(), done=T('已还原上一次的配置文件备份。',
                                                               'Restored the most recent config backup.'))

    @safe
    def rebuild_installed(self, idx):
        """修「文件还在、Steam 却反复重下」：重建已装清单。

        账号由用户明确选（和 clean 一样），绝不自动取当前登录号——
        正在重复下载的很可能就是别人号，自动选会帮倒忙（约定 3.12）。
        """
        LOG.clear()
        lines = []
        if not self.acf or not self.order:
            return self._result(False, [[T('没找到配置文件或订阅记录', 'Config or subscription records not found'), 'tip']], self._state(),
                                error=T('没找到配置文件或订阅记录。', 'Config or subscription records not found.'))
        try:
            mine = self.order[int(idx) - 1]
        except (ValueError, IndexError, TypeError):
            return self._result(False, [[T('请先选择账号', 'Select an account first'), 'tip']], self._state(),
                                error=T('请先在上面点选「要修哪个账号」，再点这个按钮。',
                                        'Select the account to fix above, then click this button.'))
        lines.append([T('这个修复只处理「壁纸文件还在、却一直重复下载」的情况',
                         'This fix only handles one case: wallpaper files are on disk but Steam keeps re-downloading them'), 'tip'])
        lines.append([T('按你选的账号（尾号 %s）重建，不动别人的记录、不删壁纸',
                         'Rebuilding for the account you selected (ending %s); other accounts and wallpaper files are untouched')
                      % self._tail(mine), 'dim'])
        # 只提醒、不替用户决定：当前登录的是谁 ≠ 该修谁（约定 3.7 同源）
        cur = self._current_account_id()
        if cur and cur != mine:
            lines.append([T('提醒：本机最近登录的是另一个账号，你选的不是它',
                            'Note: the account last used here is a different one — you did not pick it'), 'warn'])
            lines.append([T('如果正在下载的是那个号的壁纸，点错了；这功能不清理别人账号',
                            'If the account being downloaded is that one, you picked the wrong one; this function does not clean other accounts'), 'tip'])
        ok, msg = core.rebuild_installed(self.acf, mine)
        if LANG == 'en':
            msg = rebuild_en(msg)
        lines += LOG.drain()
        lines.append([msg, 'ok' if ok else 'warn'])
        if not ok:
            return self._result(False, lines, self._state(), error=msg)
        self._scan()
        return self._result(True, lines, self._state(), done=msg)

    # ---------- 语言 ----------
    @safe
    def set_lang(self, lang):
        """前端切换语言时同步后端；返回新 state，让账号名/时间等也跟着变。"""
        global LANG
        LANG = 'en' if lang == 'en' else 'zh'
        try:
            with open(LANG_FLAG, 'w', encoding='utf-8') as f:
                f.write(LANG)
        except Exception as e:
            diag('lang flag failed: %r' % e)
        return {'ok': True, 'state': self._state()}

    # ---------- 启动握手 ----------
    @safe
    def ready(self):
        """前端真正握上手才调到这里；成功后界面才放行按钮。"""
        BOOT_READY.set()
        diag('HANDSHAKE ok, buttons enabled')
        return {'ok': True}

    # ---------- 首次使用注意事项 ----------
    @safe
    def notice_seen(self):
        """用户读过注意事项后写标记，之后启动不再弹。"""
        try:
            with open(NOTICE_FLAG, 'w', encoding='utf-8') as f:
                f.write('seen')
        except Exception as e:
            diag('notice flag failed: %r' % e)
        return {'ok': True}

def selftest():
    api = Api()
    st = api.refresh()['state']
    out = _REAL_STDOUT
    out.write('selftest: acf=%s\n' % (st['acf'] or 'NOT FOUND'))
    out.write('selftest: acf_ok=%s steam=%s cache=%s webview2=%s libs=%d\n' %
              (st['acf_ok'], st['steam'], st['cache'], st['webview2'], st['libs']))
    out.write('selftest: accounts=%s\n' %
              [(a['name'][:2] + '***', a['count'], a['tail']) for a in st['accounts']])
    ov = st.get('overview') or {}
    out.write('selftest: overview ok=%s 登过=%s 别人的号=%s 累计=%s 配置里还剩=%s\n' %
              (ov.get('ok'), ov.get('logged'), ov.get('others'),
               ov.get('other_sum'), ov.get('other_in_acf')))
    orp = st.get('orphans') or {}
    out.write('selftest: orphans count=%s size=%s ids=%s\n' %
              (orp.get('count'), orp.get('size'),
               [i['id'] for i in (orp.get('items') or [])]))
    methods = ['refresh', 'exit_steam', 'start_steam', 'clean', 'open_cache_folder',
               'cache_status', 'open_orphan', 'orphans_status',
               'open_backups', 'backups_status',
               'restore', 'notice_seen', 'ready', 'set_lang']
    for m in methods:
        assert callable(getattr(api, m)), m
    out.write('selftest: api 方法齐全（%d 个）\n' % len(methods))
    out.write('selftest: OK\n')


def _arm_force_exit(delay=3):
    """用户点关闭后，若 WebView2 卡在 COM 清理，3 秒后强制结束进程。"""
    def force():
        time.sleep(delay)
        diag('WATCHDOG force exit (close stuck)')
        os._exit(0)

    threading.Thread(target=force, daemon=True).start()


def _working_set_bytes():
    """读本进程工作集，用于内存失控时自保。"""
    from ctypes import wintypes

    class PMC(ctypes.Structure):
        _fields_ = [('cb', wintypes.DWORD), ('PageFaultCount', wintypes.DWORD),
                    ('PeakWorkingSetSize', ctypes.c_size_t), ('WorkingSetSize', ctypes.c_size_t),
                    ('QuotaPeakPagedPoolUsage', ctypes.c_size_t), ('QuotaPagedPoolUsage', ctypes.c_size_t),
                    ('QuotaPeakNonPagedPoolUsage', ctypes.c_size_t), ('QuotaNonPagedPoolUsage', ctypes.c_size_t),
                    ('PagefileUsage', ctypes.c_size_t), ('PeakPagefileUsage', ctypes.c_size_t)]

    try:
        pmc = PMC()
        pmc.cb = ctypes.sizeof(PMC)
        k32 = ctypes.windll.kernel32
        fn = getattr(k32, 'K32GetProcessMemoryInfo', None) or ctypes.windll.psapi.GetProcessMemoryInfo
        fn.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
        fn.restype = wintypes.BOOL
        if fn(k32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb):
            return int(pmc.WorkingSetSize)
    except Exception:
        pass
    return 0


def _rmtree_force(path):
    """删目录，遇到只读/被占用时去掉只读再试一次。不同 Python 版本回调名不同。"""
    import stat as _stat

    def _onexc(func, p, exc):
        try:
            os.chmod(p, _stat.S_IWRITE)
            func(p)
        except Exception:
            pass

    try:
        shutil.rmtree(path, onexc=_onexc)
    except TypeError:
        shutil.rmtree(path, onerror=lambda f, p, e: _onexc(f, p, e))


def cleanup_stale_mei():
    """onefile 每次启动解压到 %TEMP%\\_MEI*，被强退时不清会越堆越多。

    2026-11-07 改（原先有 bug，实测积了 26 个目录 / 0.42 GB）：
      原实现每次启动把清单**覆盖**成"当前这一个"路径，只记得上一次；
      而且删除失败被 `ignore_errors=True` 全部吞掉。
      于是只要有一次删不掉（比如 WebView2 子进程还占着其中的 DLL），
      那个目录就永远不会再被想起，越积越多。

    现在的做法：
      - 清单**累积**，最多保留 40 条
      - 删不掉的**留在清单里**，下次启动再试
      - 删之前先清只读属性（_rmtree_force）
      - 失败写 diag，便于以后排查
    仍然只动清单里记过的路径，绝不通配扫描，避免误伤别的 PyInstaller 程序。
    """
    if not getattr(sys, 'frozen', False):
        return
    cur = os.path.normcase(os.path.abspath(getattr(sys, '_MEIPASS', '')))
    old = []
    try:
        if os.path.isfile(MEI_LIST):
            with open(MEI_LIST, encoding='utf-8') as f:
                old = [x.strip() for x in f if x.strip()]
    except Exception:
        pass

    keep = []
    removed = 0
    for p in old:
        try:
            if os.path.normcase(os.path.abspath(p)) == cur or not os.path.isdir(p):
                continue
            _rmtree_force(p)
        except Exception as e:
            diag('cleanup _MEI failed: %r (%r)' % (p, e))
        if os.path.exists(p):
            keep.append(p)      # 这次没删掉，留着下回再试
        else:
            removed += 1

    keep.append(cur)
    try:
        with open(MEI_LIST, 'w', encoding='utf-8') as f:
            f.write('\n'.join(keep[-40:]) + '\n')
    except Exception:
        pass
    if removed:
        diag('cleaned %d own _MEI dirs' % removed)


def _visible_hwnd():
    """找到本工具的可见主窗口；最小化时仍算可见，不会误判。"""
    try:
        u = ctypes.windll.user32
        u.FindWindowW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p]
        u.FindWindowW.restype = ctypes.c_void_p
        u.IsWindowVisible.argtypes = [ctypes.c_void_p]
        h = u.FindWindowW(None, APP_TITLE)
        return h if h and u.IsWindowVisible(h) else None
    except Exception:
        return None


def _on_closing():
    """点 X 立刻隐藏窗口：不等 WebView2 的 COM 清理，避免看起来像「关不掉/未响应」。"""
    _arm_force_exit(3)
    try:
        h = _visible_hwnd()
        if h:
            ctypes.windll.user32.ShowWindow(h, 0)      # SW_HIDE
    except Exception:
        pass
    return True


def acquire_single_instance():
    """小白双击没反应会一直双击，开出一堆进程吃内存。已有实例时只把它拉到前台。"""
    k32 = ctypes.windll.kernel32
    u = ctypes.windll.user32
    try:
        k32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
        k32.CreateMutexW.restype = ctypes.c_void_p
        handle = k32.CreateMutexW(None, False, 'WE-Cleaner-SingleInstance')
        if k32.GetLastError() == 183:      # ERROR_ALREADY_EXISTS
            h = u.FindWindowW(None, APP_TITLE)
            if h:
                u.ShowWindow(h, 9)         # SW_RESTORE
                u.SetForegroundWindow(h)
                return handle, True
            # 上个实例正在收尾、窗口已没了：若直接挡回，用户会以为「双击没反应」
            diag('existing instance has no window, allow new one')
        return handle, False
    except Exception as e:
        diag('single-instance check failed: %r' % e)
        return None, False


def _memory_guard():
    """独立于窗口、从启动第一秒就生效，不需要用户做任何操作。"""
    over = 0
    while True:
        time.sleep(1)
        ws = _working_set_bytes()
        if ws > 800 * 1024 ** 2:
            over += 1
            if over >= 3:
                diag('MEMORY GUARD force exit: %.0f MB' % (ws / 1024 ** 2))
                _note_abnormal_exit(T('内存占用异常', 'Memory usage too high'))
                os._exit(0)
        else:
            over = 0


def _boot_guard():
    """启动守卫，两种失败分开处理（2026-11-21）。

    1. 窗口一直没出现 → 60 秒超时，强制退出（原有逻辑）。
    2. 窗口出现了但页面 15 秒还没触发 loaded → 判白屏，弹中文指引。
       这里**只提示、不强退**：万一某些环境 loaded 事件不触发但界面其实正常，
       强退会打断用户操作（曾发生过一次）。用户看完提示可自行关闭。

    不能用 JS 握手当唯一判据：js_api 注入慢一点、前端某步抛异常，
    界面明明已经正常可用，也会被误杀。
    """
    first_seen = None
    for _ in range(120):                   # 最多 60 秒
        if BOOT_READY.is_set():
            return                         # 页面已加载，正常
        if _visible_hwnd():
            if first_seen is None:
                first_seen = time.monotonic()
                diag('WINDOW visible, waiting for page')
            elif time.monotonic() - first_seen >= 15:
                diag('BOOT BLANK: window visible but page never loaded')
                alert(T('界面显示不出来（白屏）。\n\n按 Ctrl+Shift+Esc 打开任务管理器，看有没有「Microsoft Edge WebView2」进程：\n• 没有 → 电脑缺 WebView2 运行库，到微软官网安装「WebView2 Runtime 常青版」，装完重开。\n• 有 → 把 we-cleaner.exe 加入 360 / 腾讯管家等安全软件的白名单，再重开。\n\n下载页也有图文说明。',
                  'The interface will not display (blank screen).\n\nPress Ctrl+Shift+Esc to open Task Manager and look for a Microsoft Edge WebView2 process://n• Not there → WebView2 runtime is missing. Install WebView2 Runtime (Evergreen) from Microsoft and reopen.\n• There → add we-cleaner.exe to the whitelist of 360 / Tencent PC Manager and reopen.\n\nThe download page also has illustrated instructions.'))
                return                     # 不 os._exit，避免误报时打断正常界面
        time.sleep(0.5)
    diag('BOOT TIMEOUT: no window appeared, force exit')
    _note_abnormal_exit(T('上次没启动成功', 'The tool did not start last time'))
    os._exit(0)


def _exit_watchdog():
    """窗口消失 4 秒后主循环仍在就退出。

    刻意不做「最小化太久自动关闭」：用户最小化工具去干别的很正常，
    十分钟后工具莫名其妙没了只会吓到人。内存失控由 _memory_guard 兜底。
    """
    for _ in range(60):                    # 最多等 30 秒让窗口出现
        if _visible_hwnd():
            break
        time.sleep(0.5)
    else:
        return
    missing = 0
    while True:
        time.sleep(1)
        if _visible_hwnd():
            missing = 0
        else:
            missing += 1
            if missing >= 4:               # 窗口不可见持续 4 秒
                diag('WATCHDOG force exit (window gone, loop stuck)')
                os._exit(0)


def main():
    diag('START app frozen=%s' % getattr(sys, 'frozen', False))
    cleanup_stale_mei()
    smoke = '--smoke' in sys.argv
    if not smoke:
        _mutex, running = acquire_single_instance()
        if running:
            diag('START aborted: activated existing instance')
            return
    if '--selftest' in sys.argv:
        selftest()
        return
    wv_ok, wv_ver = webview2_ok()
    diag('WebView2 ok=%s version=%s' % (wv_ok, wv_ver or '未知'))
    if not wv_ok:
        diag('STOP  no WebView2')
        alert(T('缺少 WebView2 运行库，界面无法显示。\n\n请到微软官网搜索「WebView2 Runtime 常青版」安装（约 2 MB），然后重新打开本工具。',
              'WebView2 runtime is missing — the interface cannot display.\n\nSearch for WebView2 Runtime (Evergreen) on the Microsoft website, install it (about 2 MB), then reopen this tool.'))
        return
    try:
        if wv_ver and int(wv_ver.split('.')[0]) < 100:
            alert(T('检测到 WebView2 版本较旧（%s），界面可能白屏或显示异常。\n\n建议到微软官网安装最新的「WebView2 Runtime 常青版」后重试。\n\n如果现在能正常显示，关掉这个提示继续用即可。',
                  'An older WebView2 version was detected (%s); the interface may be blank or behave oddly.\n\nInstall the latest WebView2 Runtime (Evergreen) from Microsoft and try again.\n\nIf it displays fine now, just close this message and keep using the tool.') % wv_ver)
    except Exception:
        pass
    api = Api()
    try:
        with open(resource_path('gui.html'), encoding='utf-8') as f:
            html = f.read()
        # 首屏数据直接嵌进 HTML：不依赖 pywebview 的注入握手，窗口一出现就有内容。
        # 握手偶尔不触发，若靠 JS 主动调 refresh，界面会永远停在「正在检测…」＝看起来未响应。
        boot_obj = api.refresh()
        boot_obj['show_notice'] = not os.path.exists(NOTICE_FLAG)
        boot_obj['hint'] = _take_abnormal_hint() if not smoke else ''
        boot = json.dumps(boot_obj, ensure_ascii=False).replace('</', '<\\/')
        diag('BOOT steam=%s accounts=%d' %
             (boot_obj['state']['steam'], len(boot_obj['state']['accounts'])))
        inject = ('<script>window.__WE_NATIVE__=1;window.__WE_BOOT__=%s;</script>' % boot)
        html = html.replace('</head>', inject + '</head>', 1)
    except Exception as e:
        diag('BOOT inject failed: %r' % e)
        alert(T('界面文件缺失：%s', 'Interface file missing: %s') % e)
        return
    win_w, win_h = fit_window(800, 740)
    diag('WINDOW size %dx%d' % (win_w, win_h))
    window = webview.create_window(APP_TITLE, html=html, js_api=api,
                                   width=win_w, height=win_h, resizable=False)
    api._window = window
    window.events.closing += _on_closing
    # 页面加载完成由 pywebview 自己触发，比依赖 JS 调 api.ready() 可靠得多。
    # 注意：这里只记「页面加载了」，不负责放行按钮。按钮是否可用由前端
    # 真正握手成功（api.ready() 返回）决定，避免页面事件没触发就卡在灰按钮状态。
    def _on_loaded():
        BOOT_READY.set()
        diag('PAGE loaded')
    window.events.loaded += _on_loaded
    threading.Thread(target=_memory_guard, daemon=True).start()
    threading.Thread(target=_exit_watchdog, daemon=True).start()
    if not smoke:
        threading.Thread(target=_boot_guard, daemon=True).start()
    diag('WINDOW created, entering loop')
    if smoke:
        # 无人值守验证打包产物：开窗 2 秒自动关，绕过 WebView2 偶发的 COM 清理卡死。
        def _smoke_close():
            time.sleep(4)      # 留够 JS 握手时间，冒烟日志里要能看到 HANDSHAKE ok
            diag('SMOKE closing')
            try:
                window.destroy()
            except Exception as e:
                diag('SMOKE destroy err %r' % e)
        webview.start(_smoke_close)
        diag('WINDOW closed (smoke)')
        os._exit(0)
    webview.start()
    diag('WINDOW closed')


if __name__ == '__main__':
    try:
        main()
    except Exception:
        # --windowed 下没有控制台，崩溃时把堆栈落到诊断日志，便于排查打包产物
        try:
            import traceback
            diag('FATAL\n' + traceback.format_exc())
        except Exception:
            pass
        raise
