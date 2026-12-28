#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import re
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
SOURCE_URL = os.environ.get("CATALOGO_M3U_URL", "").strip()


def baixar_com_retry(url: str, tentativas: int = 3) -> str:
    for i in range(tentativas):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=15) as r:
                return r.read().decode("utf-8", errors="ignore")
        except Exception as exc:
            print(f"[AVISO] tentativa {i + 1}/{tentativas} falhou: {exc}")
            time.sleep(2 * (i + 1))
    return ""


def converter_m3u(texto: str) -> dict:
    grupos: dict[str, list[dict]] = {}
    atual = None
    for linha in texto.splitlines():
        s = linha.strip()
        if not s:
            continue
        if s.startswith("#EXTINF"):
            m_grupo = re.search(r'group-title="([^"]*)"', s)
            m_logo = re.search(r'tvg-logo="([^"]*)"', s)
            nome = s.split(",", 1)[1].strip() if "," in s else "Sem título"
            atual = {
                "nome": nome,
                "grupo": (m_grupo.group(1) if m_grupo else "Geral").strip() or "Geral",
                "logo": (m_logo.group(1) if m_logo else "").strip(),
            }
        elif not s.startswith("#") and atual:
            if s.startswith(("http://", "https://")):
                item = {
                    "id": re.sub(r"[^a-z0-9]+", "-", atual["nome"].lower()).strip("-") or "item",
                    "tipo": "canal",
                    "nome": atual["nome"],
                    "logo": atual["logo"],
                    "fontes": [{"nome": "Principal", "url": s}],
                }
                grupos.setdefault(atual["grupo"], []).append(item)
            atual = None
    return {
        "nome": "Canais",
        "icone": "📺",
        "prateleiras": [{"titulo": g, "itens": itens} for g, itens in grupos.items()],
    }


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not SOURCE_URL:
        print("[INFO] CATALOGO_M3U_URL não definida; mantendo data/canais.json atual.")
        return
    texto = baixar_com_retry(SOURCE_URL)
    if not texto:
        print("[AVISO] Fonte externa indisponível; mantendo data/canais.json atual.")
        return
    payload = converter_m3u(texto)
    total = sum(len(p["itens"]) for p in payload["prateleiras"])
    if total < 10:
        print(f"[PROTEÇÃO] Apenas {total} itens; mantendo data/canais.json atual.")
        return
    (DATA_DIR / "canais.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[OK] data/canais.json atualizado com {total} itens.")


if __name__ == "__main__":
    main()
