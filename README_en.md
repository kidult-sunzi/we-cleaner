# WE Cleaner

English · [中文](README.md)

Once someone else's Steam account has been used on this PC — a friend borrowing it, a boosting service — Steam will also download **every Workshop item that account is subscribed to**, straight onto your drive. Wallpaper Engine only ever lists the subscriptions of the account currently logged in, so nothing looks wrong inside the app. All you notice is tens of gigabytes quietly missing from your drive.

Deleting the folders by hand doesn't help either: the subscription records are still sitting in `appworkshop_431960.acf`, so the next time Steam verifies the files it decides they're missing and downloads them all over again. This tool reads `subscribedby` and **removes only other people's records, leaving every one of yours untouched**.

It touches local files only: it edits one config file. The 431960 download cache is **deleted by you** — the tool just opens the folder for you. **It never deletes wallpaper files, never changes your cloud subscriptions, never goes online, never modifies Steam itself.**

## How to use

1. Download `we-cleaner.exe` and **double-click it**. No Python, no unzipping, no installer.
2. If Steam is running, click **Quit Steam**; clicking **Clean now** directly will also close Steam for you first.
3. **Click your own account** in the list (it shows nickname, wallpaper count and the last digits of the account ID — no numbers to memorize).
4. Click the big blue **Clean now** button and confirm once. That's it.

Click **Start Steam** when you're done.

### What the buttons do

| Button | What it does |
|---|---|
| Quit / Start Steam | Quits Steam gracefully (no force-kill, no lost downloads) / launches `steam.exe` found via the registry |
| Clean download cache | Explains the steps first; **Go there** opens `downloads` with the `431960` folder selected, and **you press Delete yourself**. The tool never deletes files for you |
| Restore acf backup | Overwrites `appworkshop_431960.acf` with the most recent **parseable** automatic backup; corrupted backups are skipped |
| Open old backups | Shows how many old backups have piled up and how much space they take; opens the folder so **you can delete them in Explorer** (they go to the Recycle Bin, so it's reversible). Don't delete the config file itself — the one without a suffix |

Every write creates `appworkshop_431960.acf.bak-<timestamp>` next to the original. Picked the wrong account? Hit **Restore acf backup** and start over.

> **Note:** that button restores the config file only. It does **not** touch the download cache — the tool has no cache restore feature.

## Clearing the download cache

Click **Clean download cache** → **Go there** in the dialog → the tool opens `workshop\downloads` with `431960` selected → **press Delete yourself**.

The tool **never deletes cache files**. Reason: 106 of the 159 files in that cache are images and videos, and anti-ransomware rules in security suites such as 360 Total Security treat "an unknown program deleting pictures" as ransomware and block it. Switching to the shell's own delete call was tested and still triggers it. Handing the deletion to Explorer keeps you out of trouble and makes it obvious what is being removed.

- **Delete only the `431960` folder.**
- Leave `state_431960_*.patch` alone — those are Steam's download state files, only a few KB. Deleting them while subscription records still exist can make Steam re-verify and re-download.
- **Do not delete** `appworkshop_431960.acf` (the config this tool reads) or `workshop\content\431960` (wallpapers already installed).
- If the folder went to the Recycle Bin, **empty it** before the space is actually freed.

## Steam has a built-in toggle too — when to use it

At the end of 2023 Steam added a "don't install locally" checkbox for Workshop items (Valve announcement *New Quality of Life Workshop Features*):
**Library → right-click Wallpaper Engine → Properties → Workshop → Advanced options**, then untick the items you don't want on disk.
Effect: the subscription stays, the wallpaper is hidden from Wallpaper Engine, and deleting the local files won't bring it back. You can untick a whole batch at once.

The split of duties is simple:

| Your situation | Use | Why |
|---|---|---|
| **Your own account**, you just want to save disk space | **Steam's built-in toggle** | Officially supported, one click, no files edited |
| **Leftovers from someone else's account** (they logged in, their wallpapers landed on your disk) | **This tool** | The built-in list only shows subscriptions of the **currently logged-in** account (it does support ticking a batch, to be fair). It doesn't delete files already downloaded, doesn't touch the local records, and doesn't give back the space already used |
| **Their wallpapers already landed on your disk** | **This tool** | Clear the records so Steam stops downloading them, then open the folder as the app tells you and delete the files yourself — that is the only way to get the space back. The built-in toggle only stops loading and downloading; it never frees space already used |

In one line: **the built-in toggle is for your own account, this tool is for other people's** — which is exactly why it exists.

Note that "unsubscribe" and this checkbox are different things: unsubscribing removes the item from the account, the checkbox only keeps it off this machine.

## Logging in with someone else's account? Throttle first

The first time an account is used on a PC, Steam starts downloading **everything that account is subscribed to within 13 seconds**. Measured on this machine: login at `11:54:30`, downloading by `11:54:43`. Nobody can click anything in that window, and Steam has **no** "don't download Workshop items on login" setting (the "only update when I launch a game" option covers game updates, not Workshop).

So the best you can do is limit the damage, in three steps:

1. **Before logging in**: Steam → Settings → Downloads → drag the bandwidth limit to the minimum (e.g. 128 KB/s)
2. **Within 30 seconds of logging in**: check the Downloads page and pause any Workshop items you see
3. **Afterwards**: run this tool to clear the records, then delete the files yourself

**The tool does not run in the background and does not intercept downloads.** The reason is practical: editing the config requires Steam to be fully closed, but downloads only happen while Steam is running. And an unsigned program permanently watching Steam's config file is exactly what antivirus behaviour rules — and users — should treat with suspicion.

What it does do is **warn you when you open it**: if `downloads\431960` still holds data, or the config still lists unfinished items, the top of the window tells you to pause in Steam first, then clean.

## First launch may be blocked

The exe is unsigned, so Windows may show the blue "Windows protected your PC" dialog, and antivirus tools may flag it.
It is not malware: the tool has no network access, never reads passwords, never modifies Steam's own files. Click **More info → Run anyway**.

To verify the binary, compare it against `we-cleaner.exe.sha256.txt` in the same folder. All source code is public.

**When you run Clean now**, the active-protection module of 360 Total Security, Tencent PC Manager or similar may pop up, because it sees "an unknown unsigned program editing Steam's config file". That is behavior-based blocking, not a malware detection. Choose **Allow** in the dialog, or add `we-cleaner.exe` to your security software's trust list.

The cache-cleaning step **deletes nothing**, it only opens a folder, so it does not trigger the "deleting pictures" alert.

## Requirements

- Windows 10 / 11 (Steam dropped Windows 7 / 8 / 8.1 support on 2024-01-01).
- WebView2 Runtime: included with Windows 11 and most Windows 10 installs. A few machines (stripped-down images, Edge removed) don't have it, and the window will be **blank**. Install the [WebView2 Evergreen Runtime](https://developer.microsoft.com/microsoft-edge/webview2/) and reopen the tool.
- Steam must be fully closed before the config can be edited. The tool checks this itself and refuses to write if the process state can't be determined.

## How to confirm it worked

No logs, no command line — just two checks:

1. **Reopen the tool**: the account list should contain only your own account.
2. **Use Steam for a while**: disk usage stops dropping and no wallpapers start downloading again.

If someone logs into their account on this machine again, the items will come back — run **Clean now** again. This is not a one-time fix.

Steam client updates may change the acf structure. When that happens the tool checks first, explains why, and stops instead of deleting the wrong thing. Note that Steam's own acf has one extra `}` at the top level, so the check compares bracket deltas before and after, rather than requiring a perfectly balanced file.

## Things not to do

- **Don't manually delete wallpaper files inside `content\431960`** — while the subscription records remain, Steam sees them as missing and downloads them again, so you would just be deleting them twice.
- This is an unsupported local-cache operation; the backup stays, so you can always roll back.

## Source and build

- `app.py` GUI entry point, `gui.html` the interface, `clean_acf.py` the core logic (also runs standalone from the command line).
- `python build.py` rebuilds the exe; output lands in `dist/` together with the SHA256.
- `we-cleaner.exe --smoke` is an unattended self-test: opens the window, closes it after 2 seconds, exit code 0 means healthy.
- Diagnostic log at `%TEMP%\we-cleaner.log`: method names, timings and startup state, **no account IDs**. On error it writes a stack trace including file paths for troubleshooting.

Advanced usage (command line):

```
python clean_acf.py --list                     # list account groups, read-only
python clean_acf.py --mine <9-digit account ID> --apply   # skip the prompts
python clean_acf.py --restore                 # restore from the latest backup
```

Unofficial third-party tool, not affiliated with Valve or Wallpaper Engine. MIT licensed.

**This tool is free forever.** The only official download locations are this repository's Releases page and the fixed Lanzou Cloud folder linked from the [download page](https://kidult-sunzi.github.io/we-cleaner/) (passcode `hifz`).
Any paid version, paid group, paid download service or mirror on another site is not this tool. Verify the file against the SHA256 published on the download page.
