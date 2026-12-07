"""
Scroll Capture - save a long page as separate screen-sized screenshots (and a PDF).

Two ways to capture:
  A) A web page from a link. The app opens the page in its own browser,
     scrolls it and takes the screenshots. Works on most sites, but some
     (like Reddit) block browsers that are controlled by a program.
  B) A window on your screen (Mac only for now). You open the page in your
     own browser, or any app, and the app scrolls that window for you, like
     your hand would. Works on sites that block (A), since it's just you browsing.

Setup (one time, inside your scroll-capture-env):
    pip install playwright pillow
    pip install pyobjc-framework-Quartz pyobjc-framework-ApplicationServices   (Mac, for B)
Then run:  python scroll_capture.py

For (B), macOS asks for two permissions the first time, for Terminal
(or whichever app you start Scroll Capture from):
    Screen Recording - to take the screenshots
    Accessibility    - to scroll the window
Turn them on in System Settings > Privacy & Security, then quit and reopen Terminal.

How the code is organized:
  - LABELS holds every piece of text the person sees, by language. The code
    never writes text directly; it asks for it by name with t("key").
    To add a language, copy the "en" block, change the key to the language
    code (like "es" or "fr"), and translate the text on the right.
  - LinkJob (way A) drives a browser using JavaScript snippets that run inside the page.
  - WindowJob (way B) uses macOS tools to screenshot a window and scroll it.
  - Both run in a background thread so the window never freezes, and send
    updates ("ready", "saved 3", "done") through a queue.
  - App is the window. It checks the queue every 100 ms and updates the text,
    the step guide and the buttons.
"""

import json
import locale
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import font as tkfont
from tkinter import ttk
from urllib.parse import urlparse


# ---------- text the person sees ----------
#
# English is here; every other language is a file in the languages folder, named
# after its language code (es.json for Spanish). See "Adding a language" in the README.
#
# Rules for translators:
#   - Keep the words in {curly braces} exactly as they are; the app fills them in.
#   - Text is written to avoid plural forms ("Screenshots saved: 5"), because
#     plurals work differently in every language.

LABELS = {
    "en": {
        "language_name": "English",          # the language's name, in that language

        # window
        "app_title": "Scroll Capture",
        "language_label": "Language:",
        "mode_question": "What do you want to capture?",
        "mode_link": "A web page from a link (opens in its own browser)",
        "mode_window": "A window on my screen (your own browser, or any app)",
        "mode_window_mac_only": "Capturing a window on your screen works on Mac only, for now.",
        "mode_window_missing": ("To capture a window on your screen, first run:\n"
                                "pip install pyobjc-framework-Quartz pyobjc-framework-ApplicationServices"),
        "step": "Step {n}:",
        "link_label": "Link:",
        "desktop_size": "Desktop size",
        "phone_size": "Phone size",
        "window_label": "Window:",
        "refresh": "Refresh",
        "save_pdf": "Also save a PDF",
        "limit_label": "Screenshot limit:",
        "open_page": "Open page",
        "capture": "Capture",
        "stop": "Stop",
        "open_folder": "Open folder",

        # step guide
        "link_step1": "Paste the link, then click Open page.",
        "link_step2": ("In the browser that opens, close any popups, sign in if needed, "
                       "and scroll to where you want to start."),
        "link_step3": "Come back here and click Capture.",
        "window_step1": ("Open what you want to capture in its own window, then click a blank "
                         "spot on the page (not the address bar or a text box). It doesn't matter "
                         "where you're scrolled to: the app goes to the top by itself."),
        "window_step2": "Choose that window below. (Click Refresh if it isn't listed.)",
        "window_step3": ("Click Capture. The app scrolls the window for you, so don't touch "
                         "the mouse. Move the mouse to stop early."),

        # status messages
        "start_hint_link": "Start with Step 1: paste a link, then click Open page.",
        "start_hint_window": ("Start with Step 1: open what you want to capture in its own window. "
                              "Then choose it in Step 2."),
        "need_link": "Paste a link first.",
        "bad_link": "That doesn't look like a web address. Try something like example.com/page.",
        "bad_limit": "The screenshot limit must be a whole number from {low} to {high}.",
        "pick_window": "Choose a window first (Step 2).",
        "no_windows": "No windows found. Open the page in its own window, then click Refresh.",
        "opening_browser": "Opening the browser...",
        "downloading_browser": "Downloading the browser (one time only, about a minute)...",
        "loading_page": "Loading the page...",
        "ready_hint": ("Page open. Get it ready in the browser (Step 2), then come back "
                       "and click Capture (Step 3)."),
        "capturing": "Capturing... (click Stop to end early)",
        "capturing_count": "Capturing... Screenshots saved: {count} of up to {limit}. (Click Stop to end early.)",
        "capturing_window": ("Capturing the window... Screenshots saved: {count} of up to {limit}. "
                             "Don't touch the mouse; move it to stop."),
        "scroll_page": "Capturing (scrolling the page)...",
        "scroll_box": "Capturing (scrolling a box inside the page)...",
        "stopping": "Stopping...",
        "making_pdf": "Making the PDF...",
        "going_to_top": "Going to the top of the page first... (move the mouse to stop)",

        # results
        "done_bottom": "Done! Reached the bottom. Screenshots saved: {count}, in {folder}.",
        "done_limit": ("Stopped at the limit of {limit} screenshots, before the bottom. "
                       "Screenshots saved: {count}, in {folder}. Raise the limit to capture more."),
        "done_wlimit": ("Stopped at the limit of {limit} screenshots. Screenshots saved: {count}, "
                        "in {folder}. If there was more, raise the limit."),
        "done_stopped": "Stopped. Screenshots saved: {count}, in {folder}.",
        "done_moved": "Stopped because the mouse moved. Screenshots saved: {count}, in {folder}.",
        "done_stalled": ("The page stopped scrolling before the bottom, so the capture may be "
                         "incomplete. Screenshots saved: {count}, in {folder}."),
        "done_interrupted": ("The page or window was closed or changed during the capture, so it "
                             "may be incomplete. Screenshots saved: {count}, in {folder}."),
        "done_unscrolled": ("The window didn't scroll, so one screenshot was saved, in {folder}. "
                            "If everything fits on one screen, that's all there is. If not, click a "
                            "blank spot on the page (not the address bar or a text box) and try again, "
                            "and check that Terminal has Accessibility permission."),
        "pdf_saved": " A PDF was saved too.",
        "gaps_note": (" Some lines may be missing between screenshots {pairs}: the page "
                      "jumped further than one screen there."),
        "pdf_failed": " (The PDF couldn't be made: {error})",
        "cancelled": "Cancelled. Start again from Step 1.",
        "stopped_before_start": ("Stopped before the first screenshot, because the mouse moved or "
                                 "Stop was clicked. Nothing was saved."),

        # errors
        "err_unreachable": "Couldn't reach that link. Check the address and your internet.",
        "err_timeout": "The page took too long to load. Try again.",
        "err_already_open": "Scroll Capture is already open in another window. Close it and try again.",
        "err_closed": "The browser window was closed.",
        "err_other": "Something went wrong: {detail}",
        "err_missing": "Missing pieces. Run:  pip install -r requirements.txt",
        "err_screen_permission": ("Scroll Capture needs Screen Recording permission to take the "
                                  "screenshots. Open System Settings > Privacy & Security > Screen "
                                  "Recording, turn on Terminal (or the app you start Scroll Capture "
                                  "from), then quit and reopen Terminal and Scroll Capture."),
        "err_access_permission": ("Scroll Capture needs Accessibility permission to scroll the window. "
                                  "Open System Settings > Privacy & Security > Accessibility, turn on "
                                  "Terminal (or the app you start Scroll Capture from), then quit and "
                                  "reopen Terminal and Scroll Capture."),
        "err_window_gone": ("That window was closed, minimized or moved to another desktop. "
                            "Click Refresh and choose it again."),
        "err_capture_failed": ("Couldn't take a screenshot of that window. Check that Terminal has "
                               "Screen Recording permission."),
    },
}

LANGUAGES_DIR = Path(__file__).resolve().parent / "languages"
SETTINGS_FILE = Path.home() / ".scroll_capture_settings.json"   # remembers the chosen language


def load_languages():
    """Add every languages/xx.json to LABELS. A file that can't be read is skipped,
    so a typo in one translation can't stop the app from starting."""
    for path in sorted(LANGUAGES_DIR.glob("*.json")):
        try:
            labels = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(labels, dict) and labels.get("language_name"):
            LABELS[path.stem] = labels


def read_settings():
    try:
        settings = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        return settings if isinstance(settings, dict) else {}
    except (OSError, ValueError):
        return {}


def save_settings(**changes):
    settings = read_settings()
    settings.update(changes)
    try:
        SETTINGS_FILE.write_text(json.dumps(settings, indent=2), encoding="utf-8")
    except OSError:
        pass                                  # not worth failing over: it just won't be remembered


def mac_languages():
    """The languages chosen in the Mac's System Settings, most preferred first
    (like "es-419" or "zh-Hans-US"). Terminal's own language setting (LANG) is often
    English even when the Mac isn't, so this is the better guide."""
    if sys.platform != "darwin":
        return []
    try:
        out = subprocess.run(["defaults", "read", "-g", "AppleLanguages"],
                             capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return [part.strip().strip('",') for part in out.splitlines()
            if part.strip().strip('",') not in ("(", ")", "")]


def detect_language():
    """Which language to show: the one chosen in the app (remembered from last time),
    else the computer's language if we have it, else English."""
    candidates = [os.environ.get("SCROLL_CAPTURE_LANG"),      # manual override for one run
                  read_settings().get("language"),
                  *mac_languages(),
                  os.environ.get("LANG"),
                  locale.getlocale()[0]]
    for value in candidates:
        if value:
            code = value.split("_")[0].split("-")[0].split(".")[0].lower()
            if code in LABELS:
                return code
    return "en"


load_languages()
LANGUAGE = detect_language()


def t(key, **values):
    """Look up a label by name in the current language (falling back to English)
    and fill in any {placeholders}."""
    text = LABELS.get(LANGUAGE, {}).get(key) or LABELS["en"][key]
    return text.format(**values)


try:
    from playwright.sync_api import sync_playwright
    from PIL import Image, ImageChops, ImageStat
except ImportError:
    sys.exit(t("err_missing"))

# Mac tools for capturing a window on screen (way B). Optional: if they're missing,
# the app still works for links and explains how to turn this on.
MAC_READY = False
if sys.platform == "darwin":
    try:
        import Quartz
        from AppKit import NSRunningApplication, NSApplicationActivateIgnoringOtherApps
        from ApplicationServices import (
            AXIsProcessTrustedWithOptions, kAXTrustedCheckOptionPrompt,
            AXUIElementCreateApplication, AXUIElementCopyAttributeValue, AXUIElementPerformAction,
            AXUIElementCreateSystemWide, AXUIElementCopyElementAtPosition,
            AXUIElementSetAttributeValue, AXUIElementIsAttributeSettable,
            AXValueGetValue, kAXValueCGPointType, kAXValueCGSizeType,
            kAXWindowsAttribute, kAXPositionAttribute, kAXSizeAttribute, kAXRaiseAction)
        MAC_READY = True
    except ImportError:
        pass


# ---------- settings ----------

PROFILE_DIR = Path.home() / ".scroll_capture_profile"  # remembers logins between runs
PICTURES = Path.home() / "Pictures"
SAVE_ROOT = (PICTURES if PICTURES.is_dir() else Path.home()) / "Scroll Captures"   # same in every language
PDF_NAME = "capture.pdf"

DEFAULT_LIMIT = 100     # screenshot limit, so endless feeds can't run forever
LIMIT_RANGE = (1, 500)  # what the person can set the limit to
OVERLAP = 80            # pixels each shot repeats from the last, so text never gets cut in half
SETTLE_PAUSE = 0.4      # short pause after each scroll
SETTLE_MAX = 3.0        # longest we'll wait for a page to stop moving
BOTTOM_RETRIES = 2      # extra tries at the bottom, in case an endless feed is loading more

# Window mode (B) can't read the page, so it compares screenshots to see how far the
# content really moved, and adjusts. It aims to move 85% of the scrolling area each
# time, so every screenshot repeats a little of the last one and nothing is skipped.
# (Don't go above 0.85: past 90% the screenshots overlap too little to line them up.)
WINDOW_TARGET = 0.85
WINDOW_FIRST_TRY = 0.25 # the first scroll is small, until we've measured how this app scrolls
WINDOW_SETTLE = 0.3     # first pause after scrolling, before checking whether the window is still
# Different apps listen to different kinds of scrolling, so we try these in order
# and stick with the first one that works:
SCROLL_WAYS = ("pixels", "lines", "arrows", "page_down")

DESKTOP = {"viewport": {"width": 1280, "height": 900}, "device_scale_factor": 2}
PHONE = {
    "viewport": {"width": 390, "height": 844},  # iPhone-sized screen
    "device_scale_factor": 3,
    "is_mobile": True,
    "has_touch": True,
    "user_agent": ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                   "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
                   "Mobile/15E148 Safari/604.1"),
}


# ---------- JavaScript that runs inside the page (way A) ----------

# Decide WHAT to scroll. Most sites scroll the whole page. Some (chat apps,
# some forums) keep the page still and scroll one big box inside it instead.
#
# Rule: if the page itself can scroll a meaningful amount, always use the page.
# That way a code block or embedded box in the middle can never trick us into
# scrolling only that box. Only when the page can't scroll do we look for the
# biggest scrollable box on screen.
FIND_SCROLLER_JS = """
() => {
  const root = document.scrollingElement || document.documentElement;
  const rootRange = root.scrollHeight - root.clientHeight;
  let target = root;

  if (rootRange < innerHeight * 0.25) {
    let best = null, bestArea = 0;
    for (const el of document.querySelectorAll('*')) {
      if (!/auto|scroll|overlay/.test(getComputedStyle(el).overflowY)) continue;
      const range = el.scrollHeight - el.clientHeight;
      if (range < 10 || range <= rootRange) continue;
      const r = el.getBoundingClientRect();
      const w = Math.min(r.right, innerWidth) - Math.max(r.left, 0);
      const h = Math.min(r.bottom, innerHeight) - Math.max(r.top, 0);
      if (w < innerWidth * 0.4 || h < innerHeight * 0.35) continue;  // too small to be the main content
      if (w * h > bestArea) { best = el; bestArea = w * h; }
    }
    if (best) target = best;
  }

  window.__scrollTarget = target;
  return target === root ? 'page' : 'box';
}
"""

# Report where the chosen scroller is, and whether pictures on screen are still loading.
# Returns null if the scroller disappeared (some sites rebuild the page), so we can find it again.
STATE_JS = """
() => {
  const el = window.__scrollTarget;
  if (!el || !el.isConnected) return null;
  const loading = Array.from(document.images).filter(img => {
    const r = img.getBoundingClientRect();
    return !img.complete && r.bottom > 0 && r.top < innerHeight;
  }).length;
  return { top: el.scrollTop, height: el.scrollHeight, visible: el.clientHeight, loading };
}
"""

# Runs in every tab as it loads: remembers when the person last scrolled, clicked
# or typed there. That's how we know which tab they want captured.
# ('wheel' is the person scrolling. We don't listen for 'scroll' itself, because
# pages can scroll on their own, and an ad doing that would look like the person.)
TRACK_TOUCH_JS = """
(() => {
  const mark = () => { window.__lastTouched = Date.now(); };
  for (const type of ['pointerdown', 'keydown', 'wheel', 'touchstart'])
    addEventListener(type, mark, { capture: true, passive: true });
})();
"""

# Measure what's stuck on top of the content: headers that stay at the top while you
# scroll, and bars stuck to the bottom (cookie banners, "open in app" bars).
# Content under them is hidden in the screenshot, so each scroll must move less by that
# much, or that content would never be seen. Measured before every scroll, because
# some sites only show a sticky header after you've scrolled down a bit.
COVERED_JS = """
() => {
  const el = window.__scrollTarget;
  const root = document.scrollingElement || document.documentElement;
  const area = el === root ? { top: 0, bottom: innerHeight, width: innerWidth }
                           : el.getBoundingClientRect();
  const height = area.bottom - area.top;
  let top = 0, bottom = 0;
  for (const item of document.querySelectorAll('*')) {
    const style = getComputedStyle(item);
    if (style.position !== 'fixed' && style.position !== 'sticky') continue;
    if (style.visibility === 'hidden' || Number(style.opacity) < 0.1) continue;
    const r = item.getBoundingClientRect();
    if (r.width < area.width * 0.5 || r.height <= 0) continue;   // only wide bars count
    if (r.top <= area.top + 5 && r.bottom < area.top + height * 0.4)
      top = Math.max(top, r.bottom - area.top);                  // stuck at the top
    else if (r.bottom >= area.bottom - 5 && r.top > area.top + height * 0.6)
      bottom = Math.max(bottom, area.bottom - r.top);            // stuck at the bottom
  }
  return { top, bottom };
}
"""

# Scroll the chosen scroller down by a set number of pixels, instantly.
SCROLL_JS = """
(step) => {
  const el = window.__scrollTarget;
  el.scrollTo({ top: el.scrollTop + step, behavior: 'instant' });
}
"""


# ---------- shared by both ways of capturing ----------

class Job(threading.Thread):
    """What both capture jobs share: talking to the window, Stop, and finishing up."""

    def __init__(self, make_pdf, limit, messages):
        super().__init__(daemon=True)
        self.make_pdf = make_pdf
        self.limit = limit
        self.messages = messages              # queue the window reads from
        self.capture_clicked = threading.Event()
        self.stop_clicked = threading.Event()

    def say(self, kind, *details):
        self.messages.put((kind, *details))

    def finish(self, shots, folder, reason, note=""):
        """Make the PDF (if asked) and report the result."""
        if self.make_pdf and shots:
            self.say("status", t("making_pdf"))
            try:
                save_pdf(shots, folder / PDF_NAME)
                note += t("pdf_saved")
            except Exception as e:
                note += t("pdf_failed", error=e)
        self.say("done", reason, len(shots), self.limit, folder, note)


# ---------- way A: a web page from a link ----------

class LinkJob(Job):
    """Opens the page in its own browser, waits for the Capture click, then scrolls and saves shots."""

    def __init__(self, url, phone, make_pdf, limit, messages):
        super().__init__(make_pdf, limit, messages)
        self.url = url
        self.settings = PHONE if phone else DESKTOP

    def run(self):
        try:
            with sync_playwright() as pw:
                context = self.launch_browser(pw)
                try:
                    result = self.open_and_capture(context)
                finally:
                    try:
                        context.close()
                    except Exception:
                        pass
            if result is None:
                self.say("cancelled")
            else:
                self.finish(*result)
        except Exception as e:
            self.say("error", friendly_error(e))

    def launch_browser(self, pw):
        def launch():
            return pw.chromium.launch_persistent_context(
                str(PROFILE_DIR), headless=False, **self.settings)
        try:
            return launch()
        except Exception as e:
            if "Executable doesn't exist" not in str(e):
                raise
            # First run: the browser isn't downloaded yet, so get it.
            self.say("status", t("downloading_browser"))
            subprocess.run([sys.executable, "-m", "playwright", "install", "chromium"], check=True)
            return launch()

    def open_and_capture(self, context):
        context.add_init_script(TRACK_TOUCH_JS)   # every tab notes when the person last used it
        page = context.pages[0] if context.pages else context.new_page()
        self.say("status", t("loading_page"))
        # goto can't be interrupted, so it only waits for the site to answer (usually
        # quick). The slow part, the page loading, we wait for ourselves, so Stop works.
        page.goto(self.url, wait_until="commit", timeout=60_000)
        deadline = time.monotonic() + 60
        while self.still_loading(page) and time.monotonic() < deadline:
            if self.stop_clicked.wait(0.2):
                return None
            if page.is_closed():
                raise RuntimeError("closed")
        if self.stop_clicked.is_set():
            return None
        self.say("ready")

        # Wait until the person clicks Capture (or Stop, or closes the browser).
        while not self.capture_clicked.wait(0.2):
            if self.stop_clicked.is_set():
                return None
            if not any(not p.is_closed() for p in context.pages):
                raise RuntimeError("closed")

        # Capture the tab the person was using (signing in or an ad may have opened others).
        page = chosen_tab(context, original=page)

        kind = page.evaluate(FIND_SCROLLER_JS)
        self.say("status", t("scroll_page" if kind == "page" else "scroll_box"))

        folder = new_folder(urlparse(page.url).hostname or "page")
        shots = []
        try:
            reason = self.take_shots(page, folder, shots)
        except Exception:
            # The tab was closed or went to another page mid-capture. If we already
            # have screenshots, keep them (and still make the PDF) instead of failing.
            if not shots:
                raise
            reason = "interrupted"
        return shots, folder, reason

    def take_shots(self, page, folder, shots):
        """Screenshot, scroll, repeat. Adds each screenshot to shots and returns why
        it stopped: "bottom", "limit", "stopped" or "stalled"."""
        while True:
            if self.stop_clicked.is_set():
                return "stopped"
            self.wait_until_settled(page)

            path = folder / f"{len(shots) + 1:03d}.png"
            path.write_bytes(page.screenshot(animations="disabled", caret="hide"))
            shots.append(path)
            self.say("saved", len(shots), self.limit)

            if len(shots) >= self.limit:
                # Only call it "the limit" if there was more page left to capture.
                return "bottom" if self.at_bottom(page) else "limit"
            if not self.scroll_down(page):
                # It couldn't scroll further. Check WHY before calling it a success:
                # a frozen page or a site blocking scrolling is not "the bottom".
                if self.stop_clicked.is_set():
                    return "stopped"
                return "bottom" if self.at_bottom(page) else "stalled"

    def still_loading(self, page):
        """True until the page has loaded enough to be looked at."""
        try:
            return page.evaluate("document.readyState") == "loading"
        except Exception:
            return True                       # mid-redirect: the page is being replaced, so keep waiting

    def where(self, page):
        """Current scroll state; finds the scroller again if the site rebuilt the page."""
        state = page.evaluate(STATE_JS)
        if state is None:
            page.evaluate(FIND_SCROLLER_JS)
            state = page.evaluate(STATE_JS)
        return state

    def at_bottom(self, page):
        state = self.where(page)
        return state["top"] + state["visible"] >= state["height"] - 3

    def scroll_down(self, page):
        """Scroll one screen (minus the overlap). Returns False at the bottom."""
        before = self.where(page)
        covered = page.evaluate(COVERED_JS)   # sticky headers and bottom bars
        step = before["visible"] - OVERLAP - covered["top"] - covered["bottom"]
        step = max(int(before["visible"] * 0.3), step)   # always make real progress
        for attempt in range(1 + BOTTOM_RETRIES):
            if self.stop_clicked.is_set():
                return False
            page.evaluate(SCROLL_JS, step)
            self.wait_until_settled(page)
            if self.where(page)["top"] > before["top"] + 1:
                return True                   # it moved
            # Didn't move. Maybe an endless feed is still loading more, so wait and try again.
            # (Waiting on the Stop signal instead of sleeping means Stop works instantly.)
            if self.stop_clicked.wait(0.7 * (attempt + 1)):
                return False
        return False

    def wait_until_settled(self, page):
        """Wait until the page stops moving and on-screen pictures have loaded (max 3 s)."""
        if self.stop_clicked.wait(SETTLE_PAUSE):
            return
        deadline = time.monotonic() + SETTLE_MAX
        previous = None
        while time.monotonic() < deadline:
            state = self.where(page)
            current = (state["top"], state["height"])
            if current == previous and state["loading"] == 0:
                return
            previous = current
            if self.stop_clicked.wait(0.15):
                return


def chosen_tab(context, original):
    """The tab the person last scrolled, clicked or typed in (TRACK_TOUCH_JS records it).
    If they never touched any tab, use the one we opened, not the newest:
    a tab that popped up on its own is more likely an ad than what they want."""
    best, best_time = None, 0
    for tab in context.pages:
        if tab.is_closed():
            continue
        try:
            touched = tab.evaluate("window.__lastTouched || 0")
        except Exception:
            continue                           # tab closed or busy; skip it
        if touched > best_time:
            best, best_time = tab, touched
    if best:
        return best
    if not original.is_closed():
        return original
    tabs = [p for p in context.pages if not p.is_closed()]
    if not tabs:
        raise RuntimeError("closed")
    return tabs[-1]


# ---------- way B: a window on the screen (Mac) ----------

class WindowJob(Job):
    """Scrolls a window on screen the way a hand would, screenshotting it as it goes.
    It can't read the page, so it knows it's at the bottom when scrolling no longer
    changes what's in the window."""

    def __init__(self, window, make_pdf, limit, messages):
        super().__init__(make_pdf, limit, messages)
        self.window = window                  # one entry from list_windows()

    def run(self):
        try:
            if not has_screen_permission():
                self.say("error", t("err_screen_permission"))
                return
            if not has_scroll_permission():
                self.say("error", t("err_access_permission"))
                return

            window = find_window(self.window["id"])
            if window is None:
                self.say("error", t("err_window_gone"))
                return
            bring_to_front(window["pid"])
            raise_window(window)              # the app may have other windows in front of this one
            if self.stop_clicked.wait(0.8):   # give the window a moment to come forward
                self.say("cancelled")
                return
            window = find_window(self.window["id"]) or window
            x, y, width, height = window["bounds"]
            self.point = (x + width / 2, y + height / 2)   # middle of the window
            move_mouse(*self.point)

            # How much to scroll, for each way of scrolling. Starts small, then gets
            # adjusted after each scroll based on how far the content really moved.
            self.amount = {"pixels": height * WINDOW_FIRST_TRY,
                           "lines": max(2, round(height * WINDOW_FIRST_TRY / 40)),
                           "arrows": max(2, round(height * WINDOW_FIRST_TRY / 40)),
                           "page_down": 1}
            self.gaps = []                    # places where the page jumped too far to line up
            self.way = None                   # the way of scrolling that works in this app
            # Screenshot pixels moved per unit sent, for the last few scrolls of each way.
            self.rates = {way: [] for way in self.amount}
            # Mouse-wheel scrolling can run backwards ("natural scrolling" on Macs), so we check
            # which way the page really moved and flip the direction if needed (once per way).
            self.flip = {"pixels": 1, "lines": 1}
            self.flipped = set()
            # (top, bottom) of the part of the window that scrolls, learned as we go.
            self.frame = None
            # Once the scroll wheel works in this app, we stop using the arrow keys. In many
            # apps they don't scroll: in Finder they change which file is selected, and in
            # apps like Keynote they move whatever is selected, which changes the document.
            self.wheel_works = False
            # If the app tells macOS exactly where it's scrolled to, use that instead of
            # comparing screenshots: no guessing, no repeats, and a sure bottom.
            self.exact = ExactScroll.under(*self.point)
            self.exact_checked = False        # has a screenshot confirmed the exact way works?
            self.last_move = None             # (moved, area) of the last screenshot comparison
            self.moves = {}                   # screenshot -> (moved, area) since the one before it

            folder = new_folder(window["app"])
            self.say("status", t("going_to_top"))
            if self.exact:
                self.exact.go_to(0)
                if self.stop_clicked.wait(WINDOW_SETTLE):
                    started = False
                else:
                    started = True
                    if not self.exact.at_top():         # it didn't go to the top after all
                        self.exact = None
                        started = self.go_to_top(window["id"], folder)
            else:
                started = self.go_to_top(window["id"], folder)
            if not started:
                try:
                    folder.rmdir()            # nothing was saved, so don't leave an empty folder
                except OSError:
                    pass
                self.say("cancelled", t("stopped_before_start"))
                return
            self.say("status", t("capturing_window", count=0, limit=self.limit))
            first = folder / "001.png"
            if not grab_window(window["id"], first):
                raise RuntimeError("capture_failed")
            shots = [first]
            self.say("saved", 1, self.limit)

            while True:
                if len(shots) >= self.limit:
                    reason = "wlimit"
                    break
                path = folder / f"{len(shots) + 1:03d}.png"
                try:
                    if self.exact:
                        moved = self.exact_step(window["id"], shots[-1], path)
                    else:
                        moved = self.scroll_and_grab(window["id"], shots[-1], path)
                except RuntimeError:
                    # The screenshot failed: the window was probably closed. Keep the
                    # screenshots we have (and still make the PDF) instead of failing.
                    path.unlink(missing_ok=True)
                    reason = "interrupted"
                    break
                if moved:
                    shots.append(path)
                    if not self.exact:
                        self.moves[path] = self.last_move
                        self.drop_repeat(shots)
                    self.say("saved", len(shots), self.limit)
                    continue
                # The content didn't move. Work out why.
                path.unlink(missing_ok=True)
                if self.stop_clicked.is_set():
                    reason = "stopped"
                elif self.mouse_moved():
                    reason = "moved"
                elif self.way is None and self.exact is None and not self.exact_checked:
                    reason = "unscrolled"     # no way of scrolling worked at all
                else:
                    reason = "bottom"
                break
            note = ""
            if self.gaps:
                note = t("gaps_note", pairs=", ".join(f"{n}–{n + 1}" for n in self.gaps))
            self.finish(shots, folder, reason, note)
        except Exception as e:
            self.say("error", friendly_error(e))

    def scroll_and_grab(self, window_id, last, path, depth=0):
        """Scroll once and screenshot. True if the content moved.

        Until we know how this app scrolls, try each way once. Once one has worked,
        a failure probably means the bottom, so try that way again with a longer
        wait (an endless feed may still be loading more), then give up."""
        tries = [self.way, self.way] if self.way else list(SCROLL_WAYS)
        if self.wheel_works:
            tries = [way for way in tries if way != "arrows"]
        for attempt, way in enumerate(tries):
            if self.stop_clicked.is_set() or self.mouse_moved():
                return False
            sent = self.amount[way]
            self.send(way, sent)
            if self.way and attempt and self.stop_clicked.wait(1.0):   # retry: let a feed load more
                return False
            if not self.grab_when_still(window_id, path):
                return False

            moved, area = self.measure(last, path)
            if moved in (0, None) and self.way is None and way in self.flip \
                    and way not in self.flipped and content_shift(path, last)[0] not in (0, None):
                # It scrolled UP instead of down: this wheel runs backwards. Flip it, and
                # send twice as much the other way (undo that, then go down).
                # (Scrolling up can look like "didn't move" or like a jump, so check both.)
                # Only on the first scroll: once a way has scrolled down, it doesn't
                # turn around, and a blank stretch can look like it went up when it didn't.
                self.flip[way] *= -1
                self.flipped.add(way)
                self.send(way, sent * 2)
                if not self.grab_when_still(window_id, path):
                    return False
                moved, area = self.measure(last, path)
            if moved == 0:
                continue                      # didn't move: try again or try the next way
            self.way = way
            if way in ("pixels", "lines"):
                self.wheel_works = True
            if moved is None:
                # The content changed but doesn't line up with the last shot: it jumped
                # more than a screen, so something was skipped. Back up a little at a time
                # until it lines up again, then scroll less from now on.
                moved, area = self.back_up_until_it_lines_up(window_id, last, path)
                if way != "page_down":
                    self.amount[way] = max(1, self.amount[way] / 2)
                if moved is None:
                    self.gaps.append(int(last.stem))   # couldn't recover: tell the person
                    return True
                if moved == 0:
                    # Backed up to about where we started (or can't tell, on a blank
                    # stretch). That's not the bottom: it just went further. Try again,
                    # with the smaller scroll.
                    if depth < 3:
                        return self.scroll_and_grab(window_id, last, path, depth + 1)
                    return False
                if way == "page_down":
                    self.way = "arrows"                # the arrow keys work here, and they take smaller steps
                return True
            elif way != "page_down":
                # Learn how far this app scrolls per unit we send, then size the next scroll
                # to move about WINDOW_TARGET of the scrolling area. We go by the FASTEST of
                # the last few scrolls: a scroll that hits the bottom moves less than asked,
                # and believing that would make the next scroll overshoot and skip content.
                # Only the last few, because a blank stretch can now and then make a scroll
                # look much bigger than it was, and remembering that forever would keep
                # every scroll after it tiny.
                recent = self.rates[way]
                recent.append(moved / sent)
                del recent[:-3]
                # Grow at most to double the last scroll: some apps scroll further per unit
                # on bigger scrolls, so a jump straight from a small first scroll to a full
                # one can go past a whole screen.
                self.amount[way] = max(1, min(WINDOW_TARGET * area / max(recent), sent * 2))
            return True
        return False

    def measure(self, last, path):
        """content_shift, remembering how tall the scrolling part is from earlier shots.
        Returns (moved, area)."""
        moved, area, region = content_shift(last, path, self.frame)
        if region:
            self.frame = region if self.frame is None else \
                (min(self.frame[0], region[0]), max(self.frame[1], region[1]))
        self.last_move = (moved, area)
        return moved, area

    def exact_step(self, window_id, last, path):
        """Scroll down most of a screen using the position the app reports, then screenshot.
        True if it moved; False at the bottom or when stopped. If the app stops reporting
        its position, or the window doesn't follow, carry on by comparing screenshots."""
        if self.stop_clicked.is_set() or self.mouse_moved():
            return False
        if self.exact.at_bottom():
            # At the bottom. Wait once in case the app is loading more, then look again.
            if self.stop_clicked.wait(1.0) or self.exact.at_bottom():
                return False
        state = self.exact.read()
        if state is None:
            self.exact = None
            return self.scroll_and_grab(window_id, last, path)
        offset, visible, length = state
        target = min(length - visible, offset + visible * WINDOW_TARGET)
        after = None
        for _ in range(3):
            if not self.exact.go_to(target):
                break
            if not self.grab_when_still(window_id, path):
                return False
            after = self.exact.read()
            if after is None or after[0] - offset <= visible * 0.95:
                break
            # The bar's numbers and the content's don't quite agree in this app, so it went
            # further than a screen. Aim shorter, by how far off it was.
            target = offset + (target - offset) * (visible * WINDOW_TARGET) / (after[0] - offset)
        if after is None or after[0] <= offset + 0.5:
            # The number didn't change, or the app stopped answering: go on the old way.
            self.exact = None
            return self.scroll_and_grab(window_id, last, path)
        if not self.exact_checked:
            # Make sure the window really moved, not just the number.
            if content_shift(last, path)[0] == 0:
                self.exact.go_to(offset)
                self.exact = None
                return self.scroll_and_grab(window_id, last, path)
            self.exact_checked = True
        return True

    def drop_repeat(self, shots):
        """Some apps scroll in uneven steps, so now and then a screenshot moves on only a
        little from the one before. If the newest screenshot still lines up with the one
        two back, the one in between adds nothing: remove it, so the capture has no
        near-repeats. The newest takes its place and number."""
        if len(shots) < 3:
            return
        first, middle, newest = shots[-3:]
        step = self.moves.get(middle)
        if not step or step[0] is None or step[0] >= 0.4 * step[1]:
            return                            # the middle one moved on enough to keep
        if int(first.stem) in self.gaps or int(middle.stem) in self.gaps:
            return                            # something was skipped around here: keep everything
        moved, area, _ = content_shift(first, newest, self.frame)
        if moved in (0, None):
            return                            # the newest doesn't line up with the first: keep it
        middle.unlink(missing_ok=True)
        newest.replace(middle)
        self.moves.pop(newest, None)
        self.moves[middle] = (moved, area)
        shots[-2:] = [middle]

    def send(self, way, amount):
        """send_scroll, with the direction flipped for wheels that run backwards."""
        send_scroll(way, amount * self.flip.get(way, 1))

    @staticmethod
    def which_way(before, after):
        """Did the content move up (we scrolled down), down (we scrolled up), jump more than
        a screen (can't tell which way), or not move?"""
        down = content_shift(before, after)[0]   # content moved up: we scrolled DOWN
        if down not in (0, None):
            return "scrolled_down"
        up = content_shift(after, before)[0]     # content moved down: we scrolled UP
        if up not in (0, None):
            return "scrolled_up"
        return "jumped" if (up is None or down is None) else "none"

    def go_to_top(self, window_id, folder):
        """Scroll all the way up before capturing, so the capture always covers the whole
        page no matter where the person left it. Tries the Home key first (one jump in most
        browsers), then the other ways up. When none of them changes the window any more,
        we're at the top. Returns False if the person stopped it."""
        before, after = folder / "top-check-1.png", folder / "top-check-2.png"
        ways_up = [("home", 1), ("pixels", -400), ("lines", -8), ("arrows_up", 10)]
        useless = set()                               # ways that don't take us up in this app
        moved_up = False                              # has anything taken us up yet?
        deadline = time.monotonic() + 60              # never spend more than a minute on this
        try:
            if not grab_window(window_id, before):
                raise RuntimeError("capture_failed")
            while time.monotonic() < deadline:
                went_up = False
                for way, amount in list(ways_up):
                    if way in useless:
                        continue
                    if way == "arrows_up" and (self.wheel_works or moved_up):
                        continue                      # only if nothing else works (see wheel_works in run())
                    if self.stop_clicked.is_set() or self.mouse_moved():
                        return False
                    self.send(way, amount)
                    if not self.grab_when_still(window_id, after):
                        return False
                    result = self.which_way(before, after)
                    if way == "home" and result == "none" and mostly_changed(before, after):
                        result = "jumped"             # moved too far to line up (Home only goes up)
                    if result == "scrolled_up" or (result == "jumped" and way == "home"):
                        went_up = True                # (Home only ever goes up)
                        if way in ("pixels", "lines"):
                            self.wheel_works = True
                    elif result == "scrolled_down" and way in self.flip and way not in self.flipped:
                        self.flip[way] *= -1          # this wheel runs backwards: flip it, use it again
                        self.flipped.add(way)
                        went_up = True                # we moved, so keep going
                        self.wheel_works = True
                    elif result != "none":
                        useless.add(way)              # moved the wrong way, or too far to tell: stop using it
                    if result != "none":
                        after.replace(before)
                    if went_up:
                        moved_up = True
                        ways_up.remove((way, amount))  # try the way that worked first next time
                        ways_up.insert(0, (way, amount))
                        break
                if not went_up:
                    return True                       # nothing takes it further up: at the top
            return True                               # took too long: capture from here
        finally:
            before.unlink(missing_ok=True)
            after.unlink(missing_ok=True)

    def back_up_until_it_lines_up(self, window_id, last, path):
        """After a jump that went too far, go back up a little at a time until the new
        screenshot overlaps the last one again: with the scroll wheel if that's what
        scrolls this app, else with the Up arrow."""
        moved, area = None, 0
        for _ in range(8):
            if self.stop_clicked.is_set() or self.mouse_moved():
                break
            if self.way in ("pixels", "lines"):
                self.send(self.way, -max(1, self.amount[self.way] / 6))   # about 1/7 of a screen
            else:
                self.send("arrows_up", 3)
            if not self.grab_when_still(window_id, path):
                break
            moved, area = self.measure(last, path)
            if moved is not None:
                break
        return moved, area

    def grab_when_still(self, window_id, path):
        """Screenshot the window once it has stopped moving. Many apps scroll smoothly,
        gliding for a moment after the scroll; measuring mid-glide would make us think
        the scroll was shorter than it was, and the next one would overshoot."""
        if self.stop_clicked.wait(WINDOW_SETTLE):
            return False
        if not grab_window(window_id, path):
            raise RuntimeError("capture_failed")
        check = path.with_name(path.stem + "-check.png")
        deadline = time.monotonic() + 4
        try:
            while time.monotonic() < deadline:
                if self.stop_clicked.wait(0.25):
                    return False
                if not grab_window(window_id, check):
                    raise RuntimeError("capture_failed")
                still = content_shift(path, check)[0] == 0
                check.replace(path)           # keep the newest picture either way
                if still:
                    return True
            return True                       # still changing after 4 seconds (a video?): use the last shot
        finally:
            check.unlink(missing_ok=True)

    def mouse_moved(self):
        """True if the person moved the mouse away from where we put it: that means stop."""
        x, y = mouse_position()
        return abs(x - self.point[0]) > 4 or abs(y - self.point[1]) > 4


# Mac helpers. Each one is small so it's easy to see what it asks macOS to do.

def list_windows():
    """Normal app windows on screen right now, biggest-first is not needed: macOS lists
    them front to back, which is the order people expect."""
    if not MAC_READY:
        return []
    found = Quartz.CGWindowListCopyWindowInfo(
        Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements,
        Quartz.kCGNullWindowID) or []
    windows = []
    for info in found:
        info = dict(info)
        bounds = dict(info.get("kCGWindowBounds", {}))
        if info.get("kCGWindowLayer", 0) != 0:              # menus, the Dock, overlays
            continue
        if info.get("kCGWindowOwnerPID") == os.getpid():     # our own window
            continue
        if bounds.get("Width", 0) < 200 or bounds.get("Height", 0) < 200:
            continue
        windows.append({
            "id": int(info["kCGWindowNumber"]),
            "pid": int(info["kCGWindowOwnerPID"]),
            "app": str(info.get("kCGWindowOwnerName", "") or "Window"),
            "title": str(info.get("kCGWindowName", "") or ""),  # empty without Screen Recording permission
            "bounds": (bounds["X"], bounds["Y"], bounds["Width"], bounds["Height"]),
        })
    return windows


def find_window(window_id):
    """Fresh details for one window (it may have moved), or None if it's gone."""
    return next((w for w in list_windows() if w["id"] == window_id), None)


def has_screen_permission():
    if not hasattr(Quartz, "CGPreflightScreenCaptureAccess"):
        return True                           # older macOS: no such permission
    if Quartz.CGPreflightScreenCaptureAccess():
        return True
    Quartz.CGRequestScreenCaptureAccess()     # adds Terminal to the list in System Settings
    return False


def has_scroll_permission():
    # Asking with the "prompt" option makes macOS show its own permission dialog.
    return bool(AXIsProcessTrustedWithOptions({kAXTrustedCheckOptionPrompt: True}))


def bring_to_front(pid):
    app = NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
    if app:
        app.activateWithOptions_(NSApplicationActivateIgnoringOtherApps)


def raise_window(window):
    """Put one window in front of the app's other windows. bring_to_front only brings
    forward the window the app used last, so without this, an app with two windows
    could get the wrong one scrolled. macOS names windows differently here than in
    list_windows(), so we find ours by its position and size."""
    try:
        app = AXUIElementCreateApplication(window["pid"])
        _, candidates = AXUIElementCopyAttributeValue(app, kAXWindowsAttribute, None)
        for candidate in candidates or []:
            _, position = AXUIElementCopyAttributeValue(candidate, kAXPositionAttribute, None)
            _, size = AXUIElementCopyAttributeValue(candidate, kAXSizeAttribute, None)
            _, position = AXValueGetValue(position, kAXValueCGPointType, None)
            _, size = AXValueGetValue(size, kAXValueCGSizeType, None)
            bounds = (position.x, position.y, size.width, size.height)
            if all(abs(a - b) <= 2 for a, b in zip(bounds, window["bounds"])):
                AXUIElementPerformAction(candidate, kAXRaiseAction)
                return
    except Exception:
        pass  # couldn't raise it: carry on, which still works when it's the app's front window


def ax_get(element, attribute):
    """One Accessibility attribute, or None if the app doesn't report it."""
    try:
        err, value = AXUIElementCopyAttributeValue(element, attribute, None)
        return value if err == 0 else None
    except Exception:
        return None


def ax_frame(element):
    """(left, top, width, height) of an Accessibility element in screen points, or None."""
    try:
        ok_p, position = AXValueGetValue(ax_get(element, kAXPositionAttribute), kAXValueCGPointType, None)
        ok_s, size = AXValueGetValue(ax_get(element, kAXSizeAttribute), kAXValueCGSizeType, None)
    except Exception:
        return None
    return (position.x, position.y, size.width, size.height) if ok_p and ok_s else None


class ExactScroll:
    """A scrolling part of a window that tells macOS exactly where it's scrolled to and how
    long its content is, and lets us move it to an exact spot. Most standard Mac apps (Notes,
    Finder, the App Store) do; many others (Messages, Chrome, ChatGPT) don't, and for those
    we compare screenshots instead. This is the same information VoiceOver uses."""

    def __init__(self, area, bar):
        self.area, self.bar = area, bar

    @classmethod
    def under(cls, x, y):
        """The usable scrolling part under the point (x, y), or None. Walks up from whatever
        is at that point, so a sideways-scrolling row inside a page is passed over."""
        try:
            err, element = AXUIElementCopyElementAtPosition(AXUIElementCreateSystemWide(), x, y, None)
        except Exception:
            return None
        for _ in range(40):
            if err != 0 or element is None:
                return None
            bar = ax_get(element, "AXVerticalScrollBar")
            if bar is not None:
                found = cls(element, bar)
                if found.usable():
                    return found
            element = ax_get(element, "AXParent")
        return None

    def usable(self):
        try:
            err, settable = AXUIElementIsAttributeSettable(self.bar, "AXValue", None)
        except Exception:
            return False
        state = self.read()
        return err == 0 and bool(settable) and state is not None and state[2] > state[1] + 1

    def position(self):
        """How far down the scroll bar is, from 0 (top) to 1 (bottom), or None."""
        try:
            return float(ax_get(self.bar, "AXValue"))
        except (TypeError, ValueError):
            return None

    def read(self):
        """(scrolled down by, visible height, full content height) in points, or None.
        The content is the biggest thing inside the scrolling part: its height is the full
        length, and how far its top is above the visible part is how far down we are."""
        frame, position = ax_frame(self.area), self.position()
        if frame is None or position is None:
            return None
        content = None
        for child in ax_get(self.area, "AXContents") or ax_get(self.area, "AXChildren") or []:
            child_frame = ax_frame(child)
            if child_frame and (content is None or child_frame[3] > content[3]):
                content = child_frame
        if content is None or content[3] <= 0:
            return None
        visible, length = frame[3], content[3]
        offset = frame[1] - content[1]
        if not -1 <= offset <= length - visible + 1:
            offset = position * max(0, length - visible)   # an odd answer: go by the bar instead
        return offset, visible, length

    def at_top(self):
        state, position = self.read(), self.position()
        return state is not None and (state[0] <= 1 or (position is not None and position <= 0.001))

    def at_bottom(self):
        """True at the bottom. The scroll bar counts too: some apps pad the content, so its
        top never quite reaches the last spot while the bar is all the way down."""
        state, position = self.read(), self.position()
        return state is not None and (state[0] >= state[2] - state[1] - 1
                                      or (position is not None and position >= 0.999))

    def go_to(self, offset):
        """Scroll so the content is `offset` points down. True if the app accepted it."""
        state = self.read()
        if state is None:
            return False
        room = state[2] - state[1]
        value = 0.0 if room <= 0 else min(1.0, max(0.0, offset / room))
        try:
            return AXUIElementSetAttributeValue(self.bar, "AXValue", value) == 0
        except Exception:
            return False


def bring_self_to_front():
    if MAC_READY:
        NSRunningApplication.currentApplication().activateWithOptions_(
            NSApplicationActivateIgnoringOtherApps)


def move_mouse(x, y):
    Quartz.CGWarpMouseCursorPosition((x, y))
    moved = Quartz.CGEventCreateMouseEvent(None, Quartz.kCGEventMouseMoved, (x, y), Quartz.kCGMouseButtonLeft)
    Quartz.CGEventPost(Quartz.kCGHIDEventTap, moved)


def mouse_position():
    where = Quartz.CGEventGetLocation(Quartz.CGEventCreate(None))
    return where.x, where.y


def send_scroll(way, amount):
    """Scroll the window under the mouse.
    pixels:     smooth scrolling, like a trackpad (amount in points)
    lines:      mouse-wheel clicks (amount in lines)
    arrows:     the Down arrow key (amount = presses); arrows_up goes back up
    page_down:  the Page Down key, which jumps about a screen
    home:       the Home key, which jumps to the top in most browsers
    A negative amount scrolls up (for pixels and lines)."""
    if way in ("arrows", "arrows_up", "page_down", "home"):
        key = {"arrows": 125, "arrows_up": 126, "page_down": 121, "home": 115}[way]   # macOS key codes
        presses = 1 if way in ("page_down", "home") else max(1, int(round(amount)))
        for _ in range(presses):
            for key_down in (True, False):
                Quartz.CGEventPost(Quartz.kCGHIDEventTap,
                                   Quartz.CGEventCreateKeyboardEvent(None, key, key_down))
            time.sleep(0.03)
        return
    pixels = way == "pixels"
    unit = Quartz.kCGScrollEventUnitPixel if pixels else Quartz.kCGScrollEventUnitLine
    chunk = 40 if pixels else 3                   # send it in small pieces, like a real wheel
    direction = -1 if amount >= 0 else 1          # macOS counts scrolling down as negative
    left = abs(int(round(amount)))
    while left > 0:
        piece = min(chunk, left)
        left -= piece
        delta = direction * piece
        if hasattr(Quartz, "CGEventCreateScrollWheelEvent2"):
            wheel = Quartz.CGEventCreateScrollWheelEvent2(None, unit, 1, delta, 0, 0)
        else:
            wheel = Quartz.CGEventCreateScrollWheelEvent(None, unit, 1, delta)
        # Also write the distance into the event directly. The function above takes a
        # variable number of values, and that doesn't always survive the trip from
        # Python on Apple-chip Macs, which can leave a scroll of zero.
        if pixels:
            Quartz.CGEventSetIntegerValueField(wheel, Quartz.kCGScrollWheelEventIsContinuous, 1)
            Quartz.CGEventSetIntegerValueField(wheel, Quartz.kCGScrollWheelEventPointDeltaAxis1, delta)
        else:
            Quartz.CGEventSetIntegerValueField(wheel, Quartz.kCGScrollWheelEventDeltaAxis1, delta)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, wheel)
        time.sleep(0.01)


def grab_window(window_id, path):
    """Screenshot just that window with macOS's own screencapture tool
    (-x no sound, -o no shadow, -l which window)."""
    path.unlink(missing_ok=True)   # so an older picture at this path can't pass for a new one
    subprocess.run(["screencapture", "-x", "-o", "-l", str(window_id), str(path)],
                   capture_output=True)
    return path.exists() and path.stat().st_size > 0


def content_shift(first, second, frame=None):
    """How far the content moved up between two screenshots of the same window.

    Returns (moved, area, region), in screenshot pixels:
      moved = 0     nothing scrolled
      moved = N     the content moved up N pixels
      moved = None  the content changed, but it didn't line up with the last shot
      area          the height of the part that scrolls (without toolbars and
                    sticky headers, which stay put)
      region        (top, bottom) of that part, when the content lined up; else None

    How: rows that are identical in both shots at the top and bottom are the parts that
    don't scroll. In the part between them, we slide the new shot against the old one
    and find where they match. First roughly, on small copies (fast), then exactly, at
    full size, for the best few guesses. The exact check matters: lines of text look
    alike, and on small copies a wrong position can look like a match.

    Things that stay put on top of the scrolling part (a see-through menu bar, a floating
    banner) never line up; for those we count the lines of content that do.

    Blank stretches fool the first step: if both shots happen to be blank at the bottom,
    those rows look like they don't scroll, the part that scrolls looks smaller than it
    is, and a normal scroll looks too big to line up. So when it doesn't line up, and
    frame (the (top, bottom) of the scrolling part, from earlier shots) is bigger, we
    try again with that."""
    scale = 4
    with Image.open(first) as a, Image.open(second) as b:
        # Shots of the same window can differ by a pixel or two in size; compare the shared part.
        width, height = min(a.width, b.width), min(a.height, b.height)
        old_full = a.convert("L").crop((0, 0, width, height))
        new_full = b.convert("L").crop((0, 0, width, height))
    # Many apps scroll only one pane (Notes, Mail, a chat), while side panels stay put.
    # Compare only the columns that changed, or still panels would spoil every match.
    left, right = changed_columns(old_full, new_full)
    if right > left:
        old_full = old_full.crop((left, 0, right, height))
        new_full = new_full.crop((left, 0, right, height))
        width = right - left
    size = (max(1, width // scale), max(1, height // scale))
    old, new = old_full.resize(size), new_full.resize(size)

    # Find the part that scrolls: skip rows that are the same in both shots,
    # from the top (toolbars, sticky headers) and from the bottom.
    rows = list(ImageChops.difference(old_full, new_full).resize((1, height), Image.BOX).getdata())
    top = 0
    while top < height and rows[top] < 1.0:
        top += 1
    bottom = height
    while bottom > top and rows[bottom - 1] < 1.0:
        bottom -= 1
    if bottom - top < height * 0.05:
        return 0, height, None               # (almost) nothing changed: it didn't scroll

    # How much each row of the new shot has in it: 0 for a blank row, more for text.
    nudged = new_full.crop((1, 0, width, height))
    detail = list(ImageChops.difference(new_full.crop((0, 0, width - 1, height)), nudged)
                  .convert("F").resize((1, height), Image.BOX).getdata())
    small_w = new.width
    detail_small = list(ImageChops.difference(new.crop((0, 0, small_w - 1, new.height)),
                                              new.crop((1, 0, small_w, new.height)))
                        .convert("F").resize((1, new.height), Image.BOX).getdata())

    def mismatch(old_img, new_img, t, btm, shift):
        part_old = old_img.crop((0, t + shift, old_img.width, btm))
        part_new = new_img.crop((0, t, new_img.width, btm - shift))
        return ImageStat.Stat(ImageChops.difference(part_old, part_new)).mean[0]

    def line_up(top, bottom):
        area = bottom - top
        # 1) Rough search on the small copies.
        t, btm = top // scale, -(-bottom // scale)
        rough, by_lines = [], []
        for shift in range(1, int((btm - t) * 0.9)):     # keep at least 10% overlapping
            rough.append((mismatch(old, new, t, btm, shift), shift))
            by_lines.append((-rough_lines(t, btm, shift), shift))
        rough.sort()
        by_lines.sort()

        # 2) Exact check at full size around the best few rough guesses.
        unmoved = mismatch(old_full, new_full, top, bottom, 0)
        good_enough = min(2.5, max(0.8, unmoved * 0.25))
        best_shift, best = 0, unmoved
        checked = {}
        for _, guess in rough[:6]:
            for shift in range(guess * scale - scale, guess * scale + scale + 1):
                if shift < 1 or shift >= area * 0.95 or shift in checked:
                    continue
                score = checked[shift] = mismatch(old_full, new_full, top, bottom, shift)
                if score < best:
                    best_shift, best = shift, score
        # A true match is nearly perfect, because scrolled content is drawn the same way
        # again. A best guess that is merely "close" means there was no real overlap.
        if best_shift and best <= good_enough:
            return best_shift, area, (top, bottom)
        # Maybe it's close only because something stays put on top of the scrolling part:
        # a see-through menu bar, a floating banner or button, a chat's message box. Those
        # never line up. So count the lines of real content (rows that aren't blank) that
        # match exactly: at the right shift most of them do, at a wrong one almost none.
        found = None                         # (lines matched, shift, uncovered part)
        guesses = [g for _, g in rough[:12]] + [g for _, g in by_lines[:12]]
        for shift in full_size_shifts(guesses):
            if shift < area * 0.95:
                matched, clean = matching_rows(top, bottom, shift)
                if clean and (found is None or matched > found[0]):
                    found = (matched, shift, clean)
        if found:
            _, shift, clean = found
            return shift, clean[1] - clean[0], clean
        if best_shift == 0:
            return 0, area, None             # changed in place (a video, an ad), but didn't scroll
        return None, area, None              # changed, but nothing lines up: it jumped too far

    def rough_lines(t, btm, shift):
        """On the small copies: how many lines of content match at this shift."""
        diff = ImageChops.difference(old.crop((0, t + shift, old.width, btm)),
                                     new.crop((0, t, new.width, btm - shift)))
        per_row = diff.convert("F").resize((1, diff.height), Image.BOX).getdata()
        return sum(1 for i, d in enumerate(per_row)
                   if detail_small[t + i] > 2.0 and d < max(1.5, 0.35 * detail_small[t + i]))

    def full_size_shifts(guesses):
        """Full-size shifts around these rough guesses."""
        shifts = []
        for guess in guesses:
            shifts += [s for s in range(guess * scale - scale, guess * scale + scale + 1) if s >= 1]
        return list(dict.fromkeys(shifts))

    def matching_rows(top, bottom, shift):
        """How many lines of content match exactly at this shift, and, if at least half
        of them do, the (top, bottom) of the part of the window that nothing covers:
        without the bands at the top and bottom where content doesn't match. Otherwise
        (count, None)."""
        diff = ImageChops.difference(old_full.crop((0, top + shift, width, bottom)),
                                     new_full.crop((0, top, width, bottom - shift)))
        per_row = list(diff.convert("F").resize((1, diff.height), Image.BOX).getdata())
        content = [i for i in range(len(per_row)) if detail[top + i] > 2.0]
        # (A little leeway: some pages have a faint background shading that stays put.)
        ok = [per_row[i] < max(1.5, 0.35 * detail[top + i]) for i in content]
        matched = sum(ok)
        if matched < max(15, len(content) * 0.5):
            return matched, None
        first, last = ok.index(True), len(ok) - 1 - ok[::-1].index(True)
        clean_top = top + (content[first - 1] + 1 if first > 0 else 0)
        clean_bottom = top + shift + content[last + 1] if last + 1 < len(ok) else bottom
        return matched, (clean_top, clean_bottom)

    result = line_up(top, bottom)
    if result[0] in (0, None) and frame:
        wider = (min(top, frame[0]), max(bottom, min(height, frame[1])))
        if wider != (top, bottom):
            retry = line_up(*wider)
            if retry[0]:
                return retry
    if result[0] in (0, None) and (top, bottom) != (0, height):
        # Blank rows at the edges look like they don't scroll, so the part that scrolls can
        # look much smaller than it is, mostly on the first scroll, before we've learned the
        # frame. Try the whole window: bars that really stay put just count as lines that
        # don't match.
        retry = line_up(0, height)
        if retry[0]:
            return retry
    if result[0] == 0 and frame and bottom - top >= 0.9 * (frame[1] - frame[0]):
        # Nearly the whole scrolling part changed and nothing lines up: that's a scroll
        # that went too far, not a video or an ad changing in place.
        return None, result[1], None
    return result


def mostly_changed(first, second):
    """True if most rows of the window look different in the two screenshots."""
    with Image.open(first) as a, Image.open(second) as b:
        width, height = min(a.width, b.width), min(a.height, b.height)
        diff = ImageChops.difference(a.convert("L").crop((0, 0, width, height)),
                                     b.convert("L").crop((0, 0, width, height)))
    rows = diff.convert("F").resize((1, height), Image.BOX).getdata()
    return sum(1 for r in rows if r >= 1.0) > height * 0.5


def changed_columns(old, new):
    """The (left, right) of the part of the window whose columns changed between two
    shots. Columns that are the same in both, or nearly, are still panels. If changes are
    in more than one place (a pane that scrolled, plus a clock in a side panel), it's
    the widest band of changed columns; small gaps, like a pane's margins, don't split
    a band. Returns (0, 0) if nothing changed."""
    width = old.width
    # For each column, the share of its rows that changed. Scrolling changes most rows;
    # a highlight under the mouse or a scroll bar in a side panel changes only a few.
    any_change = ImageChops.difference(old, new).point(lambda v: 255 if v else 0)
    columns = list(any_change.convert("F").resize((width, 1), Image.BOX).getdata())
    most = max(columns)
    if not most:
        return 0, 0
    changed = [x for x in range(width) if columns[x] >= most * 0.2]
    allowed_gap = max(8, int(width * 0.03))
    bands, start, end = [], changed[0], changed[0]
    for x in changed[1:]:
        if x - end > allowed_gap:
            bands.append((start, end + 1))
            start = x
        end = x
    bands.append((start, end + 1))
    return max(bands, key=lambda band: band[1] - band[0])


# ---------- other helpers ----------

def is_web_address(url):
    """True for http(s) links with a real-looking site name and no spaces."""
    if any(ch.isspace() for ch in url):
        return False
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    return parsed.scheme in ("http", "https") and bool(parsed.hostname)


def save_pdf(shots, destination):
    """Add one screenshot per page. Only one image is in memory at a time,
    so even hundreds of screenshots won't use much memory."""
    for i, shot in enumerate(shots):
        with Image.open(shot) as img:
            img.convert("RGB").save(destination, "PDF", resolution=144, append=(i > 0))


def new_folder(name):
    """A new folder named after the site or app, plus the date and time."""
    safe = "".join(ch for ch in name if ch.isalnum() or ch in " .-_").strip()
    safe = (safe or "capture").removeprefix("www.")
    folder = SAVE_ROOT / f"{safe} {datetime.now():%Y-%m-%d %H-%M-%S}"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def friendly_error(e):
    text = str(e)
    if "capture_failed" in text:
        return t("err_capture_failed")
    if "ERR_NAME_NOT_RESOLVED" in text or "ERR_INTERNET_DISCONNECTED" in text:
        return t("err_unreachable")
    if "Timeout" in text:
        return t("err_timeout")
    if "SingletonLock" in text or "ProcessSingleton" in text:
        return t("err_already_open")
    if "closed" in text.lower():
        return t("err_closed")
    return t("err_other", detail=text.splitlines()[0] if text else type(e).__name__)


def open_folder(path):
    try:
        if sys.platform == "darwin":
            subprocess.run(["open", str(path)])
        elif sys.platform.startswith("win"):
            os.startfile(path)
        else:
            subprocess.run(["xdg-open", str(path)])
    except Exception:
        pass  # opening the folder is a nice extra; the path is shown in the window anyway


# ---------- the window ----------

class App:
    def __init__(self, root):
        self.root = root
        self.job = None
        self.closing = False                  # True once the person has closed the window
        self.last_folder = None
        self.windows = []
        self.messages = queue.Queue()
        self.state = "idle"

        root.resizable(False, False)
        style = ttk.Style()
        self.bold = tkfont.nametofont("TkDefaultFont").copy()
        self.bold.configure(weight="bold")
        style.configure("Current.TLabel", font=self.bold)     # the step you're on
        style.configure("Muted.TLabel", foreground="gray50")  # steps already done, and notes

        self.page = None
        self.build()
        root.protocol("WM_DELETE_WINDOW", self.quit)
        root.after(100, self.check_messages)

    def build(self):
        """Make everything in the window, in the current language. Called again, after
        clearing the window, when the person picks another language."""
        root = self.root
        root.title(t("app_title"))
        self.page = ttk.Frame(root, padding=16)
        self.page.grid()
        frame = self.page
        frame.columnconfigure(0, weight=1)

        # Language menu, top right. Each language is listed by its own name.
        top = ttk.Frame(frame)
        top.grid(row=0, column=0, sticky="e", pady=(0, 6))
        ttk.Label(top, text=t("language_label")).pack(side="left", padx=(0, 6))
        self.language_codes = sorted(LABELS, key=lambda code: (code != "en", LABELS[code]["language_name"]))
        self.language_menu = ttk.Combobox(top, state="readonly", width=12,
                                          values=[LABELS[code]["language_name"] for code in self.language_codes])
        self.language_menu.current(self.language_codes.index(LANGUAGE))
        self.language_menu.pack(side="left")
        self.language_menu.bind("<<ComboboxSelected>>", lambda _: self.change_language())
        frame = ttk.Frame(frame)
        frame.grid(row=1, column=0, sticky="we")
        frame.columnconfigure(0, weight=1)

        # Which way to capture
        ttk.Label(frame, text=t("mode_question"), style="Current.TLabel").grid(row=0, column=0, sticky="w")
        self.mode = tk.StringVar(value="link")
        link_choice = ttk.Radiobutton(frame, text=t("mode_link"), variable=self.mode, value="link",
                                      command=self.mode_changed)
        link_choice.grid(row=1, column=0, sticky="w")
        window_choice = ttk.Radiobutton(frame, text=t("mode_window"), variable=self.mode, value="window",
                                        command=self.mode_changed)
        window_choice.grid(row=2, column=0, sticky="w")
        # Which choices can be switched (not while a capture is running).
        self.mode_choices = [link_choice] + ([window_choice] if MAC_READY else [])
        if not MAC_READY:
            window_choice.state(["disabled"])
            note = t("mode_window_missing") if sys.platform == "darwin" else t("mode_window_mac_only")
            ttk.Label(frame, text=note, style="Muted.TLabel", wraplength=440).grid(
                row=3, column=0, sticky="w", padx=(22, 0))

        ttk.Separator(frame).grid(row=4, column=0, sticky="we", pady=10)

        # The step guide and inputs for each way. Only one is shown at a time.
        self.link_panel = self.build_link_panel(frame)
        self.window_panel = self.build_window_panel(frame)
        self.link_panel.grid(row=5, column=0, sticky="we")
        self.window_panel.grid(row=5, column=0, sticky="we")

        ttk.Separator(frame).grid(row=6, column=0, sticky="we", pady=10)

        # Options shared by both
        options = ttk.Frame(frame)
        options.grid(row=7, column=0, sticky="w")
        self.pdf = tk.BooleanVar(value=True)
        ttk.Checkbutton(options, text=t("save_pdf"), variable=self.pdf).pack(side="left", padx=(0, 16))
        ttk.Label(options, text=t("limit_label")).pack(side="left")
        self.limit = tk.StringVar(value=str(DEFAULT_LIMIT))
        ttk.Spinbox(options, from_=LIMIT_RANGE[0], to=LIMIT_RANGE[1], increment=10,
                    textvariable=self.limit, width=6).pack(side="left", padx=(6, 0))

        # Capture and Stop
        buttons = ttk.Frame(frame)
        buttons.grid(row=8, column=0, sticky="we", pady=(12, 0))
        buttons.columnconfigure((0, 1), weight=1)
        self.capture_btn = ttk.Button(buttons, text=t("capture"), command=self.capture)
        self.stop_btn = ttk.Button(buttons, text=t("stop"), command=self.stop)
        self.capture_btn.grid(row=0, column=0, sticky="we", padx=(0, 6))
        self.stop_btn.grid(row=0, column=1, sticky="we")

        self.status = ttk.Label(frame, wraplength=440)
        self.status.grid(row=9, column=0, sticky="w", pady=(12, 0))
        self.folder_btn = ttk.Button(frame, text=t("open_folder"), command=lambda: open_folder(self.last_folder))
        self.folder_btn.grid(row=10, column=0, sticky="we", pady=(8, 0))

        self.mode_changed()

    def change_language(self):
        """Switch to the language picked in the menu, remember it, and redraw the window,
        keeping what the person already filled in."""
        global LANGUAGE
        code = self.language_codes[self.language_menu.current()]
        if code == LANGUAGE or self.state != "idle":
            return
        LANGUAGE = code
        save_settings(language=code)
        kept = {"mode": self.mode.get(), "link": self.link.get(), "phone": self.phone.get(),
                "pdf": self.pdf.get(), "limit": self.limit.get()}
        index = self.window_choice.current()
        chosen = self.windows[index]["id"] if 0 <= index < len(self.windows) else None
        self.page.destroy()
        self.build()
        self.mode.set(kept["mode"])
        self.link.insert(0, kept["link"])
        self.phone.set(kept["phone"])
        self.pdf.set(kept["pdf"])
        self.limit.set(kept["limit"])
        self.mode_changed()
        ids = [w["id"] for w in self.windows]
        if chosen in ids:
            self.window_choice.current(ids.index(chosen))
            self.refresh_buttons()

    # --- building the two panels ---

    def make_steps(self, panel, keys):
        """Numbered step labels; returns them so they can be highlighted later."""
        steps = []
        for n, key in enumerate(keys, start=1):
            label = ttk.Label(panel, text=f"{t('step', n=n)} {t(key)}", wraplength=440)
            steps.append(label)
        return steps

    def build_link_panel(self, parent):
        panel = ttk.Frame(parent)
        self.link_steps = self.make_steps(panel, ["link_step1", "link_step2", "link_step3"])
        self.link_steps[0].grid(row=0, column=0, columnspan=3, sticky="w")

        row = ttk.Frame(panel)
        row.grid(row=1, column=0, columnspan=3, sticky="we", pady=(4, 0), padx=(22, 0))
        ttk.Label(row, text=t("link_label")).pack(side="left")
        self.link = ttk.Entry(row, width=40)
        self.link.pack(side="left", padx=(6, 6), fill="x", expand=True)
        self.link.bind("<Return>", lambda _: self.open_page())
        self.open_btn = ttk.Button(row, text=t("open_page"), command=self.open_page)
        self.open_btn.pack(side="left")

        sizes = ttk.Frame(panel)
        sizes.grid(row=2, column=0, columnspan=3, sticky="w", pady=(4, 8), padx=(22, 0))
        self.phone = tk.BooleanVar(value=False)
        ttk.Radiobutton(sizes, text=t("desktop_size"), variable=self.phone, value=False).pack(side="left")
        ttk.Radiobutton(sizes, text=t("phone_size"), variable=self.phone, value=True).pack(side="left", padx=(12, 0))

        self.link_steps[1].grid(row=3, column=0, columnspan=3, sticky="w", pady=(0, 8))
        self.link_steps[2].grid(row=4, column=0, columnspan=3, sticky="w")
        return panel

    def build_window_panel(self, parent):
        panel = ttk.Frame(parent)
        self.window_steps = self.make_steps(panel, ["window_step1", "window_step2", "window_step3"])
        self.window_steps[0].grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 8))
        self.window_steps[1].grid(row=1, column=0, columnspan=3, sticky="w")

        row = ttk.Frame(panel)
        row.grid(row=2, column=0, columnspan=3, sticky="we", pady=(4, 8), padx=(22, 0))
        ttk.Label(row, text=t("window_label")).pack(side="left")
        self.window_choice = ttk.Combobox(row, state="readonly", width=38)
        self.window_choice.pack(side="left", padx=(6, 6), fill="x", expand=True)
        self.window_choice.bind("<<ComboboxSelected>>", lambda _: self.refresh_buttons())
        ttk.Button(row, text=t("refresh"), command=self.refresh_windows).pack(side="left")

        self.window_steps[2].grid(row=3, column=0, columnspan=3, sticky="w")
        return panel

    # --- keeping the window in sync ---

    def mode_changed(self):
        if self.mode.get() == "link":
            self.window_panel.grid_remove()
            self.link_panel.grid()
            self.status.config(text=t("start_hint_link"))
        else:
            self.link_panel.grid_remove()
            self.window_panel.grid()
            self.status.config(text=t("start_hint_window"))
            self.refresh_windows()
        self.refresh_buttons()

    def current_step(self):
        """Which step the person is on, so we can highlight it."""
        if self.mode.get() == "link":
            return {"idle": 1, "loading": 1, "ready": 2, "capturing": 3}[self.state]
        if self.state == "capturing":
            return 3
        return 3 if self.window_choice.current() >= 0 else 2 if self.windows else 1

    def refresh_buttons(self):
        busy = self.state in ("loading", "ready", "capturing")
        link_mode = self.mode.get() == "link"
        if link_mode:
            can_capture = self.state == "ready"
        else:
            can_capture = self.state == "idle" and self.window_choice.current() >= 0
        self.capture_btn.state(["!disabled"] if can_capture else ["disabled"])
        self.open_btn.state(["!disabled"] if self.state == "idle" else ["disabled"])
        self.stop_btn.state(["!disabled"] if busy else ["disabled"])
        self.folder_btn.state(["!disabled"] if self.last_folder else ["disabled"])
        for choice in self.mode_choices:
            choice.state(["disabled"] if busy else ["!disabled"])
        self.language_menu.state(["disabled"] if busy else ["!disabled"])

        # Highlight the current step in bold; steps before it look finished (grey).
        steps = self.link_steps if link_mode else self.window_steps
        current = self.current_step()
        for n, label in enumerate(steps, start=1):
            label.configure(style="Current.TLabel" if n == current else "Muted.TLabel" if n < current else "TLabel")

    def set_state(self, state):
        self.state = state
        self.refresh_buttons()

    def refresh_windows(self):
        self.windows = list_windows()
        names = [f"{w['app']} — {w['title']}" if w["title"] else w["app"] for w in self.windows]
        self.window_choice.configure(values=names)
        self.window_choice.set("")
        if not self.windows and MAC_READY:
            self.status.config(text=t("no_windows"))
        self.refresh_buttons()

    # --- button actions ---

    def read_limit(self):
        """The limit from the box, or None if it isn't a valid number."""
        try:
            value = int(self.limit.get())
        except ValueError:
            return None
        return value if LIMIT_RANGE[0] <= value <= LIMIT_RANGE[1] else None

    def open_page(self):
        if self.state != "idle" or (self.job and self.job.is_alive()):
            return
        url = self.link.get().strip()
        if not url:
            self.status.config(text=t("need_link"))
            return
        limit = self.read_limit()
        if limit is None:
            self.status.config(text=t("bad_limit", low=LIMIT_RANGE[0], high=LIMIT_RANGE[1]))
            return
        if "://" not in url:
            url = "https://" + url
        if not is_web_address(url):
            self.status.config(text=t("bad_link"))
            return
        self.job = LinkJob(url, self.phone.get(), self.pdf.get(), limit, self.messages)
        self.job.start()
        self.set_state("loading")
        self.status.config(text=t("opening_browser"))

    def capture(self):
        if self.mode.get() == "link":
            if self.state != "ready":
                return
            # Use the limit and PDF choice as they are NOW: the person may have changed
            # them after seeing how long the page is.
            limit = self.read_limit()
            if limit is None:
                self.status.config(text=t("bad_limit", low=LIMIT_RANGE[0], high=LIMIT_RANGE[1]))
                return
            self.job.limit = limit
            self.job.make_pdf = self.pdf.get()
            self.job.capture_clicked.set()
            self.set_state("capturing")
            self.status.config(text=t("capturing"))
            return

        # Window mode: start a new job for the chosen window.
        if self.state != "idle" or (self.job and self.job.is_alive()):
            return
        index = self.window_choice.current()
        if index < 0:
            self.status.config(text=t("pick_window"))
            return
        limit = self.read_limit()
        if limit is None:
            self.status.config(text=t("bad_limit", low=LIMIT_RANGE[0], high=LIMIT_RANGE[1]))
            return
        self.job = WindowJob(self.windows[index], self.pdf.get(), limit, self.messages)
        self.job.start()
        self.set_state("capturing")
        self.status.config(text=t("going_to_top"))

    def stop(self):
        if self.job:
            self.job.stop_clicked.set()
            self.status.config(text=t("stopping"))

    def check_messages(self):
        while not self.messages.empty():
            kind, *details = self.messages.get()
            if kind == "status":
                self.status.config(text=details[0])
            elif kind == "ready":
                self.set_state("ready")
                self.status.config(text=t("ready_hint"))
            elif kind == "saved":
                count, limit = details
                key = "capturing_count" if self.mode.get() == "link" else "capturing_window"
                self.status.config(text=t(key, count=count, limit=limit))
            elif kind == "done":
                reason, count, limit, folder, note = details
                self.last_folder = folder
                self.set_state("idle")
                message = t("done_" + reason, count=count, limit=limit, folder=folder)
                self.status.config(text=message + note)
                if self.closing:
                    continue                   # the person quit: don't pop anything up
                if self.mode.get() == "window":
                    bring_self_to_front()      # come back so the person sees the result
                if count:
                    open_folder(folder)
            elif kind == "cancelled":
                self.set_state("idle")
                self.status.config(text=details[0] if details else t("cancelled"))
            elif kind == "error":
                self.set_state("idle")
                self.status.config(text=details[0])
                if self.mode.get() == "window":
                    bring_self_to_front()
        self.root.after(100, self.check_messages)

    def quit(self):
        """Close right away for the person, but let the browser shut down properly
        in the background. Killing it mid-capture can leave the browser running,
        which makes the next launch fail with 'already open'."""
        self.stop()
        self.closing = True
        self.root.withdraw()                      # hide the window immediately
        self.close_deadline = time.monotonic() + 90   # don't wait forever
        self.finish_closing()

    def finish_closing(self):
        if self.job and self.job.is_alive() and time.monotonic() < self.close_deadline:
            self.root.after(100, self.finish_closing)
        else:
            self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    App(root)
    root.mainloop()
