#!/usr/bin/env python3
"""Ellenőrzi, hogy a fordítási fájlok kulcskészlete megegyezik-e az `en` alappal.

Kilépési kód 0, ha minden rendben; 1, ha valahol kulcs hiányzik vagy felesleges.
Futtatás: ``python3 frontend/i18n/check_keys.py``
"""

import json
import pathlib
import sys

LOCALES_DIR = pathlib.Path(__file__).parent / "locales"
BASE = "en"


def flatten(d, prefix=""):
    keys = set()
    for k, v in d.items():
        path = f"{prefix}{k}"
        if isinstance(v, dict):
            keys |= flatten(v, path + ".")
        else:
            keys.add(path)
    return keys


def load(code):
    return json.loads((LOCALES_DIR / f"{code}.json").read_text(encoding="utf-8"))


def main() -> int:
    base_keys = flatten(load(BASE))
    ok = True
    for path in sorted(LOCALES_DIR.glob("*.json")):
        code = path.stem
        if code == BASE:
            continue
        keys = flatten(load(code))
        missing = base_keys - keys
        extra = keys - base_keys
        if missing or extra:
            ok = False
            print(f"[{code}] eltérés az 'en' alaphoz képest:")
            for k in sorted(missing):
                print(f"  - hiányzik: {k}")
            for k in sorted(extra):
                print(f"  + felesleges: {k}")
        else:
            print(f"[{code}] OK ({len(keys)} kulcs)")
    if ok:
        print("Minden fordítás kulcskészlete egyezik az 'en' alappal.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
