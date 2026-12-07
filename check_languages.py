"""Check the translations in the languages folder against the English text.

Run:  python check_languages.py

For each languages/xx.json it reports lines that are missing, extra, or whose
{words in curly braces} don't match the English. Exits with an error if anything
needs fixing.
"""

import json
import re
import sys
from pathlib import Path

sys.argv = sys.argv[:1]
import scroll_capture  # noqa: E402  (the English text lives there)

PLACEHOLDER = re.compile(r"{[^{}]*}")


def check(path, english):
    problems = []
    try:
        labels = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as e:
        return [f"isn't valid JSON: {e}"]
    for key in english.keys() - labels.keys():
        problems.append(f"missing: {key}")
    for key in labels.keys() - english.keys():
        problems.append(f"not in English (typo?): {key}")
    for key in english.keys() & labels.keys():
        if not isinstance(labels[key], str) or not labels[key].strip():
            problems.append(f"empty: {key}")
        elif sorted(PLACEHOLDER.findall(labels[key])) != sorted(PLACEHOLDER.findall(english[key])):
            problems.append(f"{{words}} differ from English: {key}")
    return problems


def main():
    english = scroll_capture.LABELS["en"]
    files = sorted(scroll_capture.LANGUAGES_DIR.glob("*.json"))
    failed = False
    for path in files:
        problems = check(path, english)
        print(f"{path.name}: {'OK' if not problems else ''}")
        for problem in sorted(problems):
            print(f"  {problem}")
        failed = failed or bool(problems)
    if not files:
        print("No language files found in", scroll_capture.LANGUAGES_DIR)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
