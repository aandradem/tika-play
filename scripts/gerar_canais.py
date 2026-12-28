#!/usr/bin/env python3
from __future__ import annotations

import collections
import concurrent.futures
import gzip
import hashlib
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, ".."))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

OUTPUT_M3U = os.path.join(REPO_ROOT, "canais.m3u")
OUTPUT_AOVIVO = os.path.join(REPO_ROOT, "aovivo.m3u")
OUTPUT_VOD = os.path.join(REPO_ROOT, "vod.m3u")
OUTPUT_RESTRITOS = os.path.join(REPO_ROOT, "restritos.txt")
OUTPUT_ADULTOS = os.path.join(REPO_ROOT, "adultos.m3u")
CACHE_CAPAS = os.path.join(REPO_ROOT, "data", "capas_cache.json")

URL_CANAIS = "https://canais-saimo.pages.dev/catalogo.txt"
URL_DESATIVADAS = "https://saimo-tv.pages.dev/fontes-desativadas.json"
UA_BROWSER = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"

ORDEM_CATEGORIAS_CANAIS = [
    "TV Aberta", "Filmes e Séries", "Esportes", "Jogos do Dia", "PPV",
    "24 Horas", "Infantil", "Documentários", "Notícias", "Religiosos",
    "Músicas", "Variedades", "Pluto TV",
]

_fontes_desativadas_cache: set[str] | None = None
_cache_capas: dict[str, str] | None = None
TMDB_API_KEY = os.environ.get("TMDB_API_KEY", "").strip() or "15d2ea6d0dc1d476efbca3eba2b9bbfb"


def _ler_resposta_texto(resp, max_bytes: int | None = None) -> str:
    raw = resp.read(max_bytes) if max_bytes else resp.read()
    enc = (resp.headers.get("Content-Encoding") or "").lower()
    if "gzip" in enc or raw[:2] == b"\x1f\x8b":
        try:
            raw = gzip.decompress(raw)
        except Exception:
            pass
    return raw.decode("utf-8", errors="ignore")


def baixar_texto(url: str) -> str:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA_BROWSER, "Accept": "*/*", "Accept-Encoding": "gzip, identity"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            return _ler_resposta_texto(resp)
    except Exception as exc:
        print(f"Aviso ao baixar {url}: {exc}")
        return ""


def carregar_fontes_desativadas() -> set[str]:
    global _fontes_desativadas_cache
    if _fontes_desativadas_cache is not None:
        return _fontes_desativadas_cache
    bloqueados = {"desativado.invalid"}
    raw = baixar_texto(URL_DESATIVADAS)
    if raw:
        try:
            for d in json.loads(raw).get("desativados", []):
                if d and d.strip():
                    bloqueados.add(d.strip().lower())
        except Exception:
            pass
    _fontes_desativadas_cache = bloqueados
    return bloqueados


def eh_fonte_desativada(url: str) -> bool:
    if not url:
        return True
    u = url.lower()
    return "desativado.invalid" in u or any(b in u for b in carregar_fontes_desativadas())


def normalizar_texto(texto: str) -> str:
    t = unicodedata.normalize("NFD", (texto or "").strip().lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9()]+", " ", t)).strip()


def eh_fonte_legendada(nome: str) -> bool:
    return bool(re.search(r"\[leg\]|\(leg\)|\b(?:leg|legendado|eng|english|sap|original)\b", (nome or "").lower()))


def eh_canal_portugal(nome: str, categoria: str = "") -> bool:
    nl = (nome or "").strip().lower()
    c = (categoria or "").strip().lower()
    return bool(
        re.match(r"^\s*(?:\[\s*pt\s*\]|\(\s*pt\s*\)|pt\s*[-:|/]|pt\s+)", nl)
        or "portugal" in nl
        or "portugal" in c
        or re.search(r"\b(?:rtp\s*[123]|sporttv\s*\d|benfica\s*tv|porto\s*canal|sic\s+not[ií]cias)\b", nl)
    )


def eh_conteudo_adulto(nome: str, categoria: str = "") -> bool:
    texto = f"{nome} {categoria}".lower().replace("adult swim", "")
    return bool(re.search(r"(?:^|[^a-z0-9])(?:adult|adulto|xxx|porn|sexo|sex|hentai|playboy|venus)(?:[^a-z0-9]|$)|\+18|18\+", texto))


def eh_conteudo_gay_ou_trans(nome: str) -> bool:
    return bool(re.search(r"(?:^|[^a-z0-9])(?:trans|travesti|shemale|gay|lgbt|twink|bear)(?:[^a-z0-9]|$)", (nome or "").lower()))


def detectar_qualidade(texto_nome: str, url: str = "") -> str:
    t = f"{texto_nome} {url}".lower()
    if re.search(r"\b(?:4k|uhd|2160p?)\b", t):
        return "4K"
    if re.search(r"\b(?:fhd|full\s*hd|1080p?)\b", t):
        return "FHD"
    if re.search(r"\b(?:hd|720p?)\b", t):
        return "HD"
    if re.search(r"\b(?:sd|480p?)\b", t):
        return "SD"
    return ""


def normalizar_categoria(cat: str, nome_canal: str = "") -> str:
    c_low = (cat or "").strip().lower()
    n_low = (nome_canal or "").strip().lower()
    if any(k in c_low for k in ["adult", "xxx", "+18"]) or any(k in n_low for k in ["+18", "playboy", "venus"]):
        return "Adulto"
    if "[24h]" in n_low or "24h" in c_low or "24 horas" in c_low:
        return "24 Horas"
    if "jogos do dia" in c_low or re.match(r"^\[\d{2}:\d{2}\]", nome_canal or ""):
        return "Jogos do Dia"
    if any(k in c_low for k in ["ppv", "reality", "combate", "ufc"]):
        return "PPV"
    if any(k in c_low for k in ["esporte", "sport", "futebol", "espn", "sportv", "premiere"]):
        return "Esportes"
    if any(k in c_low for k in ["religio", "gospel", "catolico"]):
        return "Religiosos"
    if any(k in c_low for k in ["noticia", "news", "jornal", "cnn"]):
        return "Notícias"
    if any(k in c_low for k in ["infantil", "kids", "desenho", "anime"]):
        return "Infantil"
    if any(k in c_low for k in ["doc", "discovery", "history"]):
        return "Documentários"
    if any(k in c_low for k in ["musica", "music", "mtv"]):
        return "Músicas"
    if any(k in c_low for k in ["filme", "serie", "cinema", "telecine", "hbo"]):
        return "Filmes e Séries"
    if any(k in c_low for k in ["aberto", "globo", "record", "sbt", "band"]):
        return "TV Aberta"
    if "pluto" in c_low:
        return "Pluto TV"
    return (cat or "Variedades").strip() or "Variedades"


def extrair_credenciais_xtream(url: str) -> dict | None:
    try:
        p = urllib.parse.urlparse(url)
        qs = urllib.parse.parse_qs(p.query)
        user = qs.get("username", [""])[0]
        pwd = qs.get("password", [""])[0]
        if user and pwd:
            return {"base": f"{p.scheme}://{p.netloc}", "user": user, "pwd": pwd}
    except Exception:
        pass
    return None


def processar_canais():
    texto_bruto = baixar_texto(URL_CANAIS)
    canais_por_cat = collections.defaultdict(list)
    canais_adultos = []
    canal_atual = None
    categoria_atual = "Geral"
    logo_atual = ""
    fontes = []
    ordem_global = 0

    def salvar_canal():
        nonlocal ordem_global
        if not canal_atual or not fontes:
            return
        fontes_validas = [f for f in fontes if not eh_fonte_desativada(f["url"])]
        if not fontes_validas:
            return
        is_adult = eh_conteudo_adulto(canal_atual, categoria_atual)
        cat_final = "Adulto" if is_adult else normalizar_categoria(categoria_atual, canal_atual)
        item = {"nome": canal_atual, "categoria": cat_final, "logo": logo_atual, "fontes": fontes_validas, "ordem": ordem_global}
        ordem_global += 1
        if is_adult:
            if not eh_conteudo_gay_ou_trans(canal_atual):
                canais_adultos.append(item)
        else:
            canais_por_cat[cat_final].append(item)

    for linha in texto_bruto.splitlines():
        l = linha.strip()
        if not l or l.startswith("#") or ":" not in l:
            continue
        chave, valor = [x.strip() for x in l.split(":", 1)]
        chave = chave.lower()
        if chave == "canal":
            salvar_canal()
            canal_atual = re.sub(r"(?i)\bsaimo\b", "", valor).strip()
            categoria_atual = "Geral"
            logo_atual = ""
            fontes = []
        elif chave == "categoria":
            categoria_atual = valor
        elif chave == "logo":
            logo_atual = valor
        elif chave == "fonte":
            fontes.append({"url": valor, "qualidade": detectar_qualidade(canal_atual or "", valor)})

    salvar_canal()
    return canais_por_cat, canais_adultos


def testar_fonte(f: dict) -> tuple[bool, float]:
    url = f.get("url", "").strip()
    t0 = time.perf_counter()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA_BROWSER, "Accept": "*/*", "Connection": "close"})
        with urllib.request.urlopen(req, timeout=4.5) as r:
            chunk = r.read(1024)
            ms = (time.perf_counter() - t0) * 1000.0
            if r.status >= 400 or not chunk:
                return (False, 99999.0)
            return (True, ms)
    except Exception:
        return (False, 99999.0)


def validar_canais(canais_por_cat: dict, canais_adultos: list | None = None):
    if canais_adultos is None:
        canais_adultos = []
    for cat in list(canais_por_cat.keys()):
        canais_por_cat[cat] = [ch for ch in canais_por_cat[cat] if not eh_canal_portugal(ch.get("nome", ""), cat)]
    todos = [f for lista in canais_por_cat.values() for ch in lista for f in ch["fontes"]]
    if not todos:
        return canais_por_cat, canais_adultos
    unicas = list({f["url"]: f for f in todos}.values())
    with concurrent.futures.ThreadPoolExecutor(max_workers=25) as ex:
        res_list = list(ex.map(testar_fonte, unicas))
    res_map = {f["url"]: r for f, r in zip(unicas, res_list)}
    vivos = sum(1 for ok, _ in res_map.values() if ok)
    for lista in canais_por_cat.values():
        for ch in lista:
            ch["fontes"].sort(key=lambda f: (0 if res_map.get(f["url"], (False, 99999.0))[0] else 1, res_map.get(f["url"], (False, 99999.0))[1]))
    saude_path = os.path.join(REPO_ROOT, "data", "saude_links.json")
    os.makedirs(os.path.dirname(saude_path), exist_ok=True)
    with open(saude_path, "w", encoding="utf-8") as fp:
        json.dump({"data": datetime.now(timezone.utc).isoformat(), "links_testados": len(res_map), "links_ativos": vivos}, fp, indent=2)
    return canais_por_cat, canais_adultos


def formatar_canais_m3u(canais_por_cat: dict) -> list[str]:
    linhas = []
    ordem = [c for c in ORDEM_CATEGORIAS_CANAIS if c in canais_por_cat] + [c for c in sorted(canais_por_cat) if c not in ORDEM_CATEGORIAS_CANAIS]
    n = 1
    for cat in ordem:
        for ch in sorted(canais_por_cat[cat], key=lambda x: x.get("ordem", 0)):
            for idx, f in enumerate(ch["fontes"]):
                suf = f" (Opção {idx + 1})" if len(ch["fontes"]) > 1 else ""
                logo = f' tvg-logo="{ch["logo"]}"' if ch.get("logo") else ""
                linhas.append(f'#EXTINF:-1 tvg-chno="{n}" tvg-name="{ch["nome"]}" tvg-type="live"{logo} group-title="{cat}",{ch["nome"]}{suf}')
                linhas.append(f["url"])
            n += 1
    return linhas


def main_aovivo() -> None:
    canais_por_cat, canais_adultos = processar_canais()
    if sum(len(v) for v in canais_por_cat.values()) < 180:
        print("Proteção ativada: poucos canais.")
        return
    canais_por_cat, canais_adultos = validar_canais(canais_por_cat, canais_adultos)
    linhas = formatar_canais_m3u(canais_por_cat)
    with open(OUTPUT_AOVIVO, "w", encoding="utf-8") as f:
        f.write("\n".join(["#EXTM3U", ""] + linhas))
    if canais_adultos:
        with open(OUTPUT_RESTRITOS, "w", encoding="utf-8") as f:
            for ch in canais_adultos:
                f.write(f"canal: {ch['nome']}\n")
                for src in ch["fontes"]:
                    f.write(f"fonte: {src['url']}\n")
                f.write("\n")


def salvar_cache_capas() -> None:
    global _cache_capas
    if _cache_capas is not None and TMDB_API_KEY:
        os.makedirs(os.path.dirname(CACHE_CAPAS), exist_ok=True)
        with open(CACHE_CAPAS, "w", encoding="utf-8") as f:
            json.dump(_cache_capas, f, ensure_ascii=False, indent=2)


def main() -> None:
    main_aovivo()
    salvar_cache_capas()
    try:
        import gerar_vod
        gerar_vod.gerar_vod_fatiado(OUTPUT_VOD)
    except Exception as exc:
        print(f"Aviso ao gerar catálogo VOD fatiado: {exc}")


if __name__ == "__main__":
    if "--aovivo" in sys.argv:
        main_aovivo()
    else:
        main()
