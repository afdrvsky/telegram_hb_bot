#!/usr/bin/env python3
"""Чистит SQL-дамп от Supabase для импорта в локальный PostgreSQL 16.

Убирает:
  - SET transaction_timeout (параметр PG 17+)
  - \restrict (команда psql 17+)
  - Прочие проблемные SET, зависящие от версии/окружения

Приводит:
  - COPY public.tablename → COPY tablename (без схемы public)
  - Удаляет пустые строки и комментарии

Использование:
  python3 scripts/clean_dump.py input.sql > clean.sql
  docker exec -i hb-postgres psql -U hb_bot -d hb_bot < clean.sql
"""

from __future__ import annotations

import re
import sys


def clean(lines: list[str]) -> list[str]:
    out: list[str] = []
    skip_block_until_dot = False

    for line in lines:
        stripped = line.strip()

        # Пропускаем строки с неподдерживаемыми параметрами PG 17+
        if "transaction_timeout" in stripped:
            continue
        # Пропускаем \restrict (psql 17+)
        if stripped.startswith("\\restrict"):
            continue
        # backslash commands are restricted — пропускаем
        if stripped.startswith("\\") and "restrict" in stripped:
            continue

        # Пропускаем SET с параметрами, которые могут не поддерживаться
        # (но оставляем стандартные — client_encoding, search_path, etc.)
        skip_sets = {
            "row_security",
            "check_function_bodies",
            "xmloption",
            "client_min_messages",
            "idle_in_transaction_session_timeout",
            "lock_timeout",
            "statement_timeout",
            "standard_conforming_strings",
        }
        m = re.match(r"^SET\s+(\w+)\s*=", stripped)
        if m and m.group(1) in skip_sets:
            continue

        # SELECT pg_catalog.set_config — оставляем (это search_path)
        # COPY public.tablename → COPY tablename
        line = re.sub(r"\bCOPY\s+public\.", "COPY ", line)
        # ALTER TABLE ONLY public. → пропускаем
        if stripped.startswith("ALTER TABLE ONLY"):
            continue

        out.append(line)

    return out


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: clean_dump.py <input.sql>", file=sys.stderr)
        sys.exit(1)

    with open(sys.argv[1], encoding="utf-8") as f:
        lines = f.readlines()

    cleaned = clean(lines)
    sys.stdout.writelines(cleaned)


if __name__ == "__main__":
    main()
