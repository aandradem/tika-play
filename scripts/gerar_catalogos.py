#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import json
import os
import re
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
SOURCE_URL = os.environ.get("CATALOGO_M3U_URL", "").strip()

MAX_CANAIS = int(os.environ.get("MAX_CANAIS", "2500"))
MAX_FILMES = int(os.environ.get("MAX_FILMES", "4000"))
MAX_SERIES = int(os.environ.get("MAX_SERIES", "1500"))
MAX_RESTRITOS = int(os.environ.get("MAX_RESTRITOS", "1500"))
MAX_FILE_BYTES = int(os.environ.get("MAX_FILE_BYTES", str(25 * 1024 * 1024)))

SERIES_EP_RE = re.compile(r"^(.*?)\s*(?:[-–:|]\s*)?(?:S(\d{1,2})E(\d{1,3})|T(\d{1,2})E(\d{1,3}))", re.I)
SERIES_GRP_RE = re.compile(r"\b(serie|series|série|séries|anime|animes|dorama|doramas|novela|novelas)\b", re.I)
VOD_GRP_RE = re.compile(r"\b(filme|filmes|movie|movies|vod|cinema)\b", re.I)
VOD_EXT_RE = re.compile(r"\.(mp4|mkv|avi|mov|m4v)(\?.*)?$", re.I)
ADULT_RE = re.compile(
    r"\b(xxx|porn|porno|adult|adulto|hentai|sexo|sex|erotic|erotico|erótico|cam4|chaturbate|\+18|18\+|nsfw)\b",
    re.I,
)


def baixar_com_retry(url: str, tentativas: int = 3) -> str:
    for i in range(tentativas):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=25) as r:
                return r.read().decode("utf-8", errors="ignore")
        except Exception as exc:
            print(f"[AVISO] tentativa {i + 1}/{tentativas} falhou: {exc}")
            time.sleep(2 * (i + 1))
    return ""


def make_id(prefix: str, nome: str, url: str = "") -> str:
    digest = hashlib.md5(f"{nome}|{url}".encode("utf-8")).hexdigest()[:8]
    return f"{prefix}-{digest}"


def escrever_json_seguro(path: Path, payload: dict) -> bool:
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(raw) > MAX_FILE_BYTES:
        print(f"[BLOQUEADO] {path.name} teria {len(raw) / (1024 * 1024):.2f} MB; mantendo atual.")
        return False
    path.write_bytes(raw + b"\n")
    print(f"[OK] {path.name} gravado ({len(raw) / (1024 * 1024):.2f} MB).")
    return True


def converter_m3u(texto: str) -> tuple[dict, dict, dict, dict]:
    canais_grp: dict[str, list[dict]] = {}
    filmes_grp: dict[str, list[dict]] = {}
    restritos_grp: dict[str, list[dict]] = {}
    series_map: dict[str, dict] = {}
    vistos_url: set[str] = set()

    total_canais = total_filmes = total_restritos = 0
    atual = None

    for linha in texto.splitlines():
        s = linha.strip()
        if not s:
            continue
        if s.startswith("#EXTINF"):
            m_grupo = re.search(r'group-title="([^"]*)"', s)
            m_logo = re.search(r'tvg-logo="([^"]*)"', s)
            nome = s.split(",", 1)[1].strip() if "," in s else "Sem título"
            grupo = (m_grupo.group(1) if m_grupo else "Geral").strip() or "Geral"
            logo = (m_logo.group(1) if m_logo else "").strip()
            if logo.startswith((".http://", ".https://")):
                logo = logo[1:]
            atual = {"nome": nome, "grupo": grupo, "logo": logo}
            continue

        if s.startswith("#") or not atual:
            continue

        url = s
        atual_copy = atual
        atual = None

        if not url.startswith(("http://", "https://")) or url in vistos_url:
            continue
        vistos_url.add(url)

        nome = atual_copy["nome"]
        grupo = atual_copy["grupo"]
        logo = atual_copy["logo"]

        if ADULT_RE.search(f"{grupo} {nome}"):
            if total_restritos < MAX_RESTRITOS:
                total_restritos += 1
                restritos_grp.setdefault(grupo, []).append({
                    "id": make_id("adult", nome, url),
                    "tipo": "restrito",
                    "restrito": True,
                    "nome": nome,
                    "logo": logo,
                    "banner": logo,
                    "fontes": [{"nome": "Principal", "url": url}],
                })
            continue

        m_ep = SERIES_EP_RE.match(nome)
        if SERIES_GRP_RE.search(grupo) or m_ep:
            if len(series_map) >= MAX_SERIES and nome.lower() not in series_map:
                continue
            base = (m_ep.group(1).strip() if m_ep else nome) or nome
            key = base.lower()
            serie = series_map.setdefault(
                key,
                {
                    "id": make_id("ser", base, key),
                    "tipo": "serie",
                    "nome": base,
                    "logo": logo,
                    "banner": logo,
                    "episodios": [],
                },
            )
            if len(serie["episodios"]) < 60:
                serie["episodios"].append({"titulo": nome, "fontes": [{"nome": "Principal", "url": url}]})
        elif VOD_GRP_RE.search(grupo) or VOD_EXT_RE.search(url):
            if total_filmes < MAX_FILMES:
                total_filmes += 1
                filmes_grp.setdefault(grupo, []).append({
                    "id": make_id("mov", nome, url),
                    "tipo": "filme",
                    "nome": nome,
                    "logo": logo,
                    "banner": logo,
                    "fontes": [{"nome": "Principal", "url": url}],
                })
        else:
            if total_canais < MAX_CANAIS:
                total_canais += 1
                canais_grp.setdefault(grupo, []).append({
                    "id": make_id("ch", nome, url),
                    "tipo": "canal",
                    "nome": nome,
                    "logo": logo,
                    "banner": logo,
                    "fontes": [{"nome": "Principal", "url": url}],
                })

    return (
        {"nome": "Canais", "icone": "📺", "prateleiras": [{"titulo": g, "itens": it} for g, it in canais_grp.items()]},
        {"nome": "Filmes", "icone": "🎬", "prateleiras": [{"titulo": g, "itens": it} for g, it in filmes_grp.items()]},
        {"nome": "Séries", "icone": "🎞️", "prateleiras": [{"titulo": "Séries", "itens": list(series_map.values())}]},
        {"nome": "Restritos", "icone": "🔒", "prateleiras": [{"titulo": g, "itens": it} for g, it in restritos_grp.items()]},
    )


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not SOURCE_URL:
        print("[INFO] CATALOGO_M3U_URL não definida; mantendo arquivos atuais.")
        return

    texto = baixar_com_retry(SOURCE_URL)
    if not texto:
        print("[AVISO] Fonte externa indisponível; mantendo arquivos atuais.")
        return

    canais, filmes, series, restritos = converter_m3u(texto)
    total_c = sum(len(p["itens"]) for p in canais["prateleiras"])
    total_f = sum(len(p["itens"]) for p in filmes["prateleiras"])
    total_s = sum(len(p["itens"]) for p in series["prateleiras"])
    total_r = sum(len(p["itens"]) for p in restritos["prateleiras"])
    print(f"[RESUMO] canais={total_c}, filmes={total_f}, series={total_s}, restritos={total_r}")

    if total_c >= 10:
        escrever_json_seguro(DATA_DIR / "canais.json", canais)
    if total_f > 0:
        escrever_json_seguro(DATA_DIR / "filmes.json", filmes)
    if total_s > 0:
        escrever_json_seguro(DATA_DIR / "series.json", series)
    escrever_json_seguro(DATA_DIR / "restritos.json", restritos)


if __name__ == "__main__":
    main()
