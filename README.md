# Scroll Capture

Save a long page as separate screen-sized screenshots, and optionally as one PDF.

Scroll Capture is a small desktop app, written in Python, that scrolls a page for you and takes a screenshot of each screen as it goes.

## Two ways to capture

**A web page from a link.** Paste a link and the app opens the page in its own browser, scrolls it and takes the screenshots. You can close popups, sign in and scroll to where you want to start before capturing. This works on most sites, but some (like Reddit) block browsers that are controlled by a program.

**A window on your screen (Mac only for now).** Open the page in your own browser, or open any other app, and Scroll Capture scrolls that window for you, like your hand would. This works on sites that block the first way, since it's just you browsing.

## Setup

You need Python 3.9 or newer.

Create an environment and install the pieces (one time):

```bash
python3 -m venv scroll-capture-env
source scroll-capture-env/bin/activate
pip install playwright pillow
```

On a Mac, also install the tools for capturing a window on your screen:

```bash
pip install pyobjc-framework-Quartz pyobjc-framework-ApplicationServices
```

The first time you open a link, the app downloads its browser. That happens once and takes about a minute.

## Run it

```bash
python scroll_capture.py
```

Then follow the three steps shown in the window.

### Capturing a link

1. Paste the link and click **Open page**.
2. In the browser that opens, close any popups, sign in if needed, and scroll to where you want to start.
3. Come back to Scroll Capture and click **Capture**.

You can choose desktop size or phone size before opening the page.

### Capturing a window (Mac)

1. Open what you want to capture in its own window, then click a blank spot on the page (not the address bar or a text box).
2. Choose that window in Scroll Capture. Click **Refresh** if it isn't listed.
3. Click **Capture**. The app goes to the top of the page by itself, then scrolls down, so don't touch the mouse. Move the mouse to stop early.

## Mac permissions

For capturing a window, macOS asks for two permissions the first time. They are for Terminal, or whichever app you start Scroll Capture from:

- **Screen Recording**, to take the screenshots
- **Accessibility**, to scroll the window

Turn them on in System Settings > Privacy & Security, then quit and reopen Terminal.

## Options

- **Also save a PDF** puts every screenshot into one `capture.pdf`, one screenshot per page.
- **Screenshot limit** stops endless feeds from running forever. It starts at 100 and can be set from 1 to 500.

## Where the screenshots go

Each capture gets its own folder inside `Pictures/Scroll Captures`, named after the site or app plus the date and time. The screenshots are numbered `001.png`, `002.png` and so on. The folder opens when the capture finishes.

Logins from the app's own browser are remembered between runs in `~/.scroll_capture_profile`.

## Known limits

- Capturing a window works on Mac only.
- Some sites block the app's own browser. Use the window way for those.
- In window mode the app can't read the page, so it compares screenshots to see how far the page moved. A page made of identical repeating rows, like an empty table, can fool it.

## Adding a language

Every piece of text the person sees is in `LABELS` at the top of `scroll_capture.py`. To add a language, copy the `"en"` block, change the key to the language code (like `"es"` or `"fr"`), and translate the text on the right. Keep the words in `{curly braces}` exactly as they are.

The app uses the computer's language when it has labels for it. To choose one yourself, set `SCROLL_CAPTURE_LANG`, for example `SCROLL_CAPTURE_LANG=es python scroll_capture.py`.
