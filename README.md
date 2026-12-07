# Scroll Capture

Save a long page as separate screen-sized screenshots, and optionally as one PDF.

Scroll Capture is a small desktop app, written in Python, that scrolls a page for you and takes a screenshot of each screen as it goes.

## Two ways to capture

**A web page from a link.** Paste a link and the app opens the page in its own browser, scrolls it and takes the screenshots. You can close popups, sign in and scroll to where you want to start before capturing. This works on most sites, but some (like Reddit) block browsers that are controlled by a program.

**A window on your screen (Mac only for now).** Open the page in your own browser, or open any other app, and Scroll Capture scrolls that window for you, like your hand would. This works on sites that block the first way, since it's just you browsing.

## Setup

You need Python 3.9 or newer. Do these steps once, in Terminal, in this order.

Go to the folder that has `scroll_capture.py` in it (change the path if yours is somewhere else):

```bash
cd "/path/to/Scroll Capture"
```

Create an environment, a private place for the pieces this app needs:

```bash
python3 -m venv scroll-capture-env
```

Turn the environment on. Your Terminal line then starts with `(scroll-capture-env)`:

```bash
source scroll-capture-env/bin/activate
```

With the environment on, install the pieces. On a Mac this also installs the tools for capturing a window on your screen:

```bash
pip install -r requirements.txt
```

The first time you open a link, the app downloads its browser. That happens once and takes about a minute.

## Run it

Every time you open a new Terminal window, go to the folder and turn the environment on again before starting the app.

```bash
cd "/path/to/Scroll Capture"
```

```bash
source scroll-capture-env/bin/activate
```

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
- **Language** at the top right switches the app's language. See [Languages](#languages).

## Where the screenshots go

Each capture gets its own folder inside `Pictures/Scroll Captures`, named after the site or app plus the date and time. The screenshots are numbered `001.png`, `002.png` and so on. The folder opens when the capture finishes.

Logins from the app's own browser are remembered between runs in `~/.scroll_capture_profile`.

## If something goes wrong

- **`zsh: command not found: pip`**: the environment isn't on. Run `source scroll-capture-env/bin/activate` from the app's folder, then `pip install -r requirements.txt` again.
- **`Missing pieces. Run: pip install -r requirements.txt`**: the environment isn't on, or the install step was skipped. Turn the environment on and try again. If it still says this, run `pip install -r requirements.txt`.
- **`No such file or directory`** when turning the environment on or starting the app: you're not in the app's folder. Run the `cd` line first.

## Known limits

- Capturing a window works on Mac only.
- Some sites block the app's own browser. Use the window way for those.
- In window mode, apps that tell macOS where they're scrolled to (most standard Mac apps, like Notes, Finder and the App Store) are scrolled exactly, one screen at a time. Other apps (like Messages, ChatGPT and Chrome) don't say, so the app compares screenshots to see how far the window moved instead. A page made of identical repeating rows, like an empty table, can fool that way.

## Languages

Scroll Capture speaks English, Español, Français, Deutsch, Português, Italiano, 简体中文, 日本語 and हिन्दी.

It starts in your Mac's language (the one set in System Settings > General > Language & Region) if it has it, and in English otherwise. To switch, pick another one from the **Language** menu at the top right of the window. The app remembers your choice for next time. To use a language for one run only, start the app like this:

```bash
SCROLL_CAPTURE_LANG=fr python scroll_capture.py
```

Your captures always go in `Pictures/Scroll Captures` and the PDF is always called `capture.pdf`, whatever the language, so they stay together if you switch.

### Adding a language

English is in `LABELS` at the top of `scroll_capture.py`. Every other language is a file in the `languages` folder, named after its language code: `es.json` is Spanish.

To add one, copy an existing file to a new name (like `languages/nl.json` for Dutch), set `language_name` to the language's own name (like `Nederlands`), and translate the text on the right of each line. Keep the words in `{curly braces}` exactly as they are. Then check it:

```bash
python check_languages.py
```

It reports any line that's missing, extra, or has a changed `{word}`. A file with a mistake in it is skipped when the app starts, rather than stopping the app.

## License

MIT. See [LICENSE](LICENSE).
