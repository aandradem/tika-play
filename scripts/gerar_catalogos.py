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


def env_int(name: str, default: int) -> int:
    raw = (os.environ.get(name) or "").strip()
    if not raw:
        return default
    try:
        return max(1, int(raw))
    except ValueError:
        print(f"[AVISO] {name}={raw!r} inválido; usando padrão {default}.")
        return default


def env_bool(name: str, default: bool = False) -> bool:
    raw = (os.environ.get(name) or "").strip().lower()
    if not raw:
        return default
    return raw in {"1", "true", "yes", "sim", "on"}


MAX_CANAIS = env_int("MAX_CANAIS", 8000)
MAX_FILMES = env_int("MAX_FILMES", 12000)
MAX_SERIES = env_int("MAX_SERIES", 6000)
MAX_EPISODES_PER_SERIES = env_int("MAX_EPISODES_PER_SERIES", 200)
MAX_FILE_BYTES = env_int("MAX_FILE_BYTES", 45 * 1024 * 1024)
ALLOW_ADULT_EXPORT = env_bool("ALLOW_ADULT_EXPORT", False)

SERIES_EP_RE = re.compile(
    r"^(.*?)\s*(?:[-–:|]\s*)?(?:S(\d{1,2})E(\d{1,3})|T(\d{1,2})E(\d{1,3})|\d{1,2}x\d{1,3})",
    re.I,
)
SERIES_GRP_RE = re.compile(
    r"\b(serie|series|série|séries|anime|animes|dorama|doramas|novela|novelas|temporada|temporadas)\b",
    re.I,
)
VOD_GRP_RE = re.compile(r"\b(filme|filmes|movie|movies|vod|cinema|lancamento|lançamentos)\b", re.I)
VOD_EXT_RE = re.compile(r"\.(mp4|mkv|avi|mov|m4v)(\?.*)?$", re.I)
ADULT_RE = re.compile(
    r"\b(xxx|porn|porno|pornô|adult|adulto|hentai|sexo|sex|erotic|erotico|erótico|cam4|chaturbate|\+18|18\+|nsfw|onlyfans)\b",
    re.I,
)


def baixar_com_retry(url: str, tentativas: int = 3) -> str:
    for i in range(tentativas):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode("utf-8", errors="ignore")
        except Exception as exc:
            print(f"[AVISO] tentativa {i + 1}/{tentativas} falhou: {exc}")
            time.sleep(2 * (i + 1))
    return ""


def norm_key(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", (text or "").lower())).strip()


def make_unique_id(prefix: str, key: str, used_ids: set[str]) -> str:
    base = hashlib.md5(key.encode("utf-8")).hexdigest()[:8]
    candidate = f"{prefix}-{base}"
    n = 2
    while candidate in used_ids:
        candidate = f"{prefix}-{base}-{n}"
        n += 1
    used_ids.add(candidate)
    return candidate


def escrever_json_seguro(path: Path, payload: dict) -> bool:
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(raw) > MAX_FILE_BYTES:
        print(f"[BLOQUEADO] {path.name} teria {len(raw) / (1024 * 1024):.2f} MB (> limite); mantendo atual.")
        return False
    path.write_bytes(raw + b"\n")
    print(f"[OK] {path.name} gravado ({len(raw) / (1024 * 1024):.2f} MB).")
    return True


def build_home_payload(canais: dict, filmes: dict, series: dict) -> dict:
    prateleiras: list[dict] = []
    for origem, payload in (("Filmes", filmes), ("Séries", series), ("Canais", canais)):
        for shelf in (payload.get("prateleiras") or [])[:2]:
            itens = (shelf.get("itens") or [])[:12]
            if itens:
                prateleiras.append({
                    "titulo": f"{origem} • {shelf.get('titulo', 'Destaques')}",
                    "itens": itens,
                })
    return {"nome": "Início", "icone": "🏠", "prateleiras": prateleiras}


def converter_m3u(texto: str) -> tuple[dict, dict, dict, int]:
    canais_grp: dict[str, list[dict]] = {}
    filmes_grp: dict[str, list[dict]] = {}
    series_grp: dict[str, dict[str, dict]] = {}

    vistos_url: set[str] = set()
    vistos_canal: set[str] = set()
    vistos_filme: set[str] = set()
    used_ids: set[str] = set()

    total_canais = total_filmes = total_series = bloqueados_adulto = 0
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
        meta = atual
        atual = None

        if not url.startswith(("http://", "https://")) or url in vistos_url:
            continue

        nome = meta["nome"]
        grupo = meta["grupo"]
        logo = meta["logo"]

        if ADULT_RE.search(f"{grupo} {nome}"):
            bloqueados_adulto += 1
            if not ALLOW_ADULT_EXPORT:
                continue

        vistos_url.add(url)
        nome_key = norm_key(nome)
        grupo_key = norm_key(grupo)

        m_ep = SERIES_EP_RE.match(nome)
        if SERIES_GRP_RE.search(grupo) or m_ep:
            base = (m_ep.group(1).strip() if m_ep else nome) or nome
            serie_key = f"{grupo_key}::{norm_key(base)}"
            grupo_map = series_grp.setdefault(grupo, {})
            if serie_key not in grupo_map:
                if total_series >= MAX_SERIES:
                    continue
                total_series += 1
                grupo_map[serie_key] = {
                    "id": make_unique_id("ser", serie_key, used_ids),
                    "tipo": "serie",
                    "nome": base,
                    "logo": logo,
                    "banner": logo,
                    "episodios": [],
                    "_ep_urls": set(),
                }
            serie = grupo_map[serie_key]
            if url not in serie["_ep_urls"] and len(serie["episodios"]) < MAX_EPISODES_PER_SERIES:
                serie["_ep_urls"].add(url)
                serie["episodios"].append(
                    {"titulo": nome, "fontes": [{"nome": "Principal", "url": url}]}
                )
        elif VOD_GRP_RE.search(grupo) or VOD_EXT_RE.search(url):
            dedup_key = f"{grupo_key}::{nome_key}"
            if dedup_key in vistos_filme or total_filmes >= MAX_FILMES:
                continue
            vistos_filme.add(dedup_key)
            total_filmes += 1
            filmes_grp.setdefault(grupo, []).append(
                {
                    "id": make_unique_id("mov", f"{dedup_key}::{url}", used_ids),
                    "tipo": "filme",
                    "nome": nome,
                    "logo": logo,
                    "banner": logo,
                    "fontes": [{"nome": "Principal", "url": url}],
                }
            )
        else:
            dedup_key = f"{grupo_key}::{nome_key}"
            if dedup_key in vistos_canal or total_canais >= MAX_CANAIS:
                continue
            vistos_canal.add(dedup_key)
            total_canais += 1
            canais_grp.setdefault(grupo, []).append(
                {
                    "id": make_unique_id("ch", f"{dedup_key}::{url}", used_ids),
                    "tipo": "canal",
                    "nome": nome,
                    "logo": logo,
                    "banner": logo,
                    "fontes": [{"nome": "Principal", "url": url}],
                }
            )

    series_prateleiras = []
    for grupo, series_map in series_grp.items():
        itens = []
        for s_item in series_map.values():
            s_item.pop("_ep_urls", None)
            itens.append(s_item)
        if itens:
            series_prateleiras.append({"titulo": grupo, "itens": itens})

    return (
        {"nome": "Canais", "icone": "📺", "prateleiras": [{"titulo": g, "itens": it} for g, it in canais_grp.items()]},
        {"nome": "Filmes", "icone": "🎬", "prateleiras": [{"titulo": g, "itens": it} for g, it in filmes_grp.items()]},
        {"nome": "Séries", "icone": "🎞️", "prateleiras": series_prateleiras},
        bloqueados_adulto,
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

    canais, filmes, series, bloqueados_adulto = converter_m3u(texto)
    total_c = sum(len(p["itens"]) for p in canais["prateleiras"])
    total_f = sum(len(p["itens"]) for p in filmes["prateleiras"])
    total_s = sum(len(p["itens"]) for p in series["prateleiras"])
    print(
        f"[RESUMO] canais={total_c}, filmes={total_f}, series={total_s}, "
        f"adultos_bloqueados={bloqueados_adulto}"
    )

    if total_c >= 10:
        escrever_json_seguro(DATA_DIR / "canais.json", canais)
    if total_f > 0:
        escrever_json_seguro(DATA_DIR / "filmes.json", filmes)
    if total_s > 0:
        escrever_json_seguro(DATA_DIR / "series.json", series)

    home_payload = build_home_payload(canais, filmes, series)
    if home_payload["prateleiras"]:
        escrever_json_seguro(DATA_DIR / "home.json", home_payload)


if __name__ == "__main__":
    main()
