"""Builds locale/uk/LC_MESSAGES/django.{po,mo} without GNU gettext.

Usage:  python locale/build_translations.py
Scans *.py and *.html for _("..."), gettext(_lazy)("...") and {% trans "..." %}, merges with the
UK dictionary below and compiles the .mo with polib. Missing translations are reported and fail
the script, so the catalogue can never silently drift from the code.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import polib

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "locale" / "uk" / "LC_MESSAGES"

UK = {
    "Warehouse": "Склад",
    "Dashboard": "Панель",
    "Stock": "Залишки",
    "Reservations": "Резервації",
    "Language": "Мова",
    "Log out": "Вийти",
    "Log in": "Увійти",
    "Username": "Логін",
    "Password": "Пароль",
    "Items": "Позиції",
    "Units on hand": "Одиниць на складі",
    "Units reserved": "Одиниць у резерві",
    "Units available": "Одиниць доступно",
    "Low stock": "Закінчується",
    "Nothing to re-order.": "Дозамовляти нічого.",
    "Add item": "Додати позицію",
    "Edit item": "Редагувати позицію",
    "Search by title, location or book id": "Пошук за назвою, місцем або ID книги",
    "Low stock only": "Лише ті, що закінчуються",
    "Filter": "Фільтрувати",
    "Title": "Назва",
    "Location": "Місце",
    "On hand": "На складі",
    "on hand": "на складі",
    "Reserved": "У резерві",
    "reserved": "у резерві",
    "Available": "Доступно",
    "No items found.": "Позицій не знайдено.",
    "Receive stock": "Прийняти товар",
    "Receive": "Прийняти",
    "Edit": "Редагувати",
    "Save": "Зберегти",
    "Movements": "Рухи по складу",
    "When": "Коли",
    "Kind": "Тип",
    "Reference": "Посилання",
    "By": "Хто",
    "No movements yet.": "Рухів ще немає.",
    "All": "Усі",
    "Order": "Замовлення",
    "Status": "Статус",
    "Lines": "Рядки",
    "Expires": "Спливає",
    "No reservations.": "Резервацій немає.",
    "Quantity": "Кількість",
    "Note": "Примітка",
    "Stock item saved.": "Позицію збережено.",
    "Stock received.": "Товар прийнято.",
    "Phone": "Телефон",
    "Service account": "Сервісний акаунт",
    "Machine-to-machine account used by another service via JWT.": "Службовий акаунт для інших сервісів (JWT).",
    "User": "Користувач",
    "Users": "Користувачі",
    "Book ID (ProjectA)": "ID книги (ProjectA)",
    "Shelf / location": "Полиця / місце",
    "Reorder level": "Рівень дозамовлення",
    "Stock item": "Позиція складу",
    "Stock items": "Позиції складу",
    "Order ID (ProjectA)": "ID замовлення (ProjectA)",
    "Expires at": "Спливає о",
    "Active": "Активна",
    "Committed (shipped)": "Підтверджена (відправлено)",
    "Released": "Знята",
    "Expired": "Прострочена",
    "Reservation": "Резервація",
    "Receipt": "Надходження",
    "Reserve": "Резерв",
    "Release": "Зняття резерву",
    "Commit (ship)": "Відвантаження",
    "Adjustment": "Коригування",
    "Stock movement": "Рух по складу",
    "Stock movements": "Рухи по складу",
}

PATTERNS = [
    re.compile(r"""\b(?:_|gettext|gettext_lazy|ugettext)\(\s*(?P<q>["'])(?P<s>.+?)(?P=q)\s*[,)]""", re.S),
    re.compile(r"""\{%\s*trans\s+(?P<q>["'])(?P<s>.+?)(?P=q)\s*%\}"""),
]
SKIP_DIRS = {"tests", "migrations", "locale", "venv", "staticfiles"}


def extract() -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for path in sorted(ROOT.rglob("*")):
        if path.suffix not in {".py", ".html"} or SKIP_DIRS & set(path.relative_to(ROOT).parts):
            continue
        text = path.read_text(encoding="utf-8")
        for pattern in PATTERNS:
            for match in pattern.finditer(text):
                found.setdefault(match.group("s"), []).append(str(path.relative_to(ROOT)))
    return found


def main() -> int:
    found = extract()
    missing = sorted(set(found) - set(UK))
    if missing:
        print("Missing UK translations:", *missing, sep="\n  ")
        return 1
    po = polib.POFile()
    po.metadata = {
        "Project-Id-Version": "warehouse 1.0", "Language": "uk", "MIME-Version": "1.0",
        "Content-Type": "text/plain; charset=UTF-8", "Content-Transfer-Encoding": "8bit",
        "Plural-Forms": "nplurals=3; plural=(n%10==1 && n%100!=11 ? 0 : n%10>=2 && n%10<=4 && (n%100<10 || n%100>=20) ? 1 : 2);",
    }
    for msgid in sorted(found):
        po.append(polib.POEntry(msgid=msgid, msgstr=UK[msgid], occurrences=[(f, "") for f in sorted(set(found[msgid]))]))
    OUT.mkdir(parents=True, exist_ok=True)
    po.save(str(OUT / "django.po"))
    po.save_as_mofile(str(OUT / "django.mo"))
    print(f"{len(po)} messages written to {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
