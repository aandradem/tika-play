#!/usr/bin/env python3
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"


def validar_prateleiras(path: Path, opcional: bool = False) -> bool:
    if not path.exists():
        if opcional:
            print(f"[INFO] {path.name} opcional não existe.")
            return True
        print(f"[ERRO] {path} não existe.")
        return False
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"[ERRO JSON] {path}:{exc.lineno}:{exc.colno} -> {exc.msg}")
        return False
    if not isinstance(data.get("prateleiras"), list):
        print(f"[ERRO SCHEMA] {path} sem lista 'prateleiras'.")
        return False
    total = sum(len(p.get("itens", [])) for p in data["prateleiras"])
    print(f"[OK] {path.name}: {len(data['prateleiras'])} prateleiras, {total} itens.")
    return True


def main() -> None:
    ok = all([
        validar_prateleiras(DATA_DIR / "canais.json"),
        validar_prateleiras(DATA_DIR / "filmes.json"),
        validar_prateleiras(DATA_DIR / "series.json"),
        validar_prateleiras(DATA_DIR / "restritos.json", opcional=True),
    ])
    if not ok:
        sys.exit(1)


if __name__ == "__main__":
    main()
