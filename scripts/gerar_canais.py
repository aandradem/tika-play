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

# Caminhos
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, ".."))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

OUTPUT_M3U = os.path.join(REPO_ROOT, "canais.m3u")
OUTPUT_AOVIVO = os.path.join(REPO_ROOT, "aovivo.m3u")
OUTPUT_VOD = os.path.join(REPO_ROOT, "vod.m3u")
OUTPUT_RESTRITOS = os.path.join(REPO_ROOT, "restritos.txt")
OUTPUT_ADULTOS = os.path.join(REPO_ROOT, "adultos.m3u")
FILMES_M3U_IN = os.path.join(REPO_ROOT, "filmes.m3u")
CACHE_CAPAS = os.path.join(REPO_ROOT, "data", "capas_cache.json")

# URLs oficiais do Catálogo Base
URL_CANAIS = "https://canais-saimo.pages.dev/catalogo.txt"
URL_DESATIVADAS = "https://saimo-tv.pages.dev/fontes-desativadas.json"
BASE_FILMES = "https://filmes-saimo.pages.dev/"
URL_FICHAS = BASE_FILMES + "fichas.txt"
URL_DESTAQUES = BASE_FILMES + "destaques.txt"
URL_DORAMAS = BASE_FILMES + "redeflix/links-doramas.txt"
URL_ANIMES = BASE_FILMES + "redeflix/links-animes.txt"

UA_BROWSER = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

ORDEM_CATEGORIAS_CANAIS = [
    "TV Aberta",
    "Filmes e Séries",
    "Esportes",
    "Jogos do Dia",
    "PPV",
    "24 Horas",
    "Infantil",
    "Documentários",
    "Notícias",
    "Religiosos",
    "Músicas",
    "Variedades",
    "Pluto TV",
]

_fontes_desativadas_cache: set[str] | None = None
_indice_fuzzy: dict[int, dict[str, list[str]]] = {}
_cache_fuzzy: dict[str, dict | None] = {}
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
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": UA_BROWSER,
                "Accept": "*/*",
                "Accept-Encoding": "gzip, identity",
            },
        )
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
            dados = json.loads(raw)
            for d in dados.get("desativados", []):
                if d and d.strip():
                    bloqueados.add(d.strip().lower())
            print(f"Lista de bloqueio carregada: {len(bloqueados)} regras.")
        except Exception as exc:
            print(f"Aviso ao carregar fontes desativadas: {exc}")
    _fontes_desativadas_cache = bloqueados
    return bloqueados


def eh_fonte_desativada(url: str) -> bool:
    if not url:
        return True
    u = url.lower()
    if "desativado.invalid" in u:
        return True
    return any(b in u for b in carregar_fontes_desativadas())


def normalizar_texto(texto: str) -> str:
    t = unicodedata.normalize("NFD", (texto or "").strip().lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    t = re.sub(r"[^a-z0-9()]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def extrair_ano(texto: str) -> int | None:
    m = re.search(r"\((\d{4})\)", texto or "")
    return int(m.group(1)) if m else None


def candidatos_busca(titulo: str) -> list[str]:
    base = re.sub(r"\s*\((?:Dublado|Legendado|Opção|Nacional)[^)]*\)", "", titulo, flags=re.IGNORECASE).strip()
    cands = [base]
    sem_ano = re.sub(r"\s*\(\d{4}\)\s*$", "", base).strip()
    sem_prefixo = re.sub(r"^\s*\d{1,2}\s*[-–—.]\s*", "", sem_ano).strip()
    sem_sufixo = re.sub(r"\s+(?:\d{1,2}|0000)$", "", sem_prefixo).strip()
    for c in (sem_ano, sem_prefixo, sem_sufixo):
        if c and c not in cands:
            cands.append(c)
    return cands


def _buscar_fuzzy(fichas: dict, titulo: str) -> dict | None:
    import difflib

    if id(fichas) not in _indice_fuzzy:
        idx = collections.defaultdict(list)
        for k in fichas:
            idx[k.split(" ")[0]].append(k)
        _indice_fuzzy.clear()
        _indice_fuzzy[id(fichas)] = idx
    chave = normalizar_texto(titulo)
    if chave in _cache_fuzzy:
        return _cache_fuzzy[chave]
    achado = None
    if len(chave) >= 8:
        pool = _indice_fuzzy[id(fichas)].get(chave.split(" ")[0], [])
        m = difflib.get_close_matches(chave, pool, n=1, cutoff=0.9)
        if m:
            achado = fichas[m[0]]
    _cache_fuzzy[chave] = achado
    return achado


def buscar_ficha(fichas: dict, titulo: str) -> dict | None:
    cands = candidatos_busca(titulo)
    for c in cands:
        info = fichas.get(normalizar_texto(c))
        if info:
            return info
    return _buscar_fuzzy(fichas, cands[-1])


def capa_padrao(titulo: str) -> str:
    return ""


def _carregar_cache_capas() -> dict[str, str]:
    global _cache_capas
    if _cache_capas is None:
        try:
            with open(CACHE_CAPAS, "r", encoding="utf-8") as f:
                _cache_capas = json.load(f)
        except Exception:
            _cache_capas = {}
    return _cache_capas


def salvar_cache_capas() -> None:
    if _cache_capas is not None and TMDB_API_KEY:
        os.makedirs(os.path.dirname(CACHE_CAPAS), exist_ok=True)
        with open(CACHE_CAPAS, "w", encoding="utf-8") as f:
            json.dump(_cache_capas, f, ensure_ascii=False, indent=0, sort_keys=True)


def capa_tmdb(titulo: str) -> str:
    if not TMDB_API_KEY:
        return ""
    cache = _carregar_cache_capas()
    base = re.sub(
        r"\s*[([]\s*(?:leg|dub|dublado|legendado|dual|national|pt-br|pt-pt|eng|legendada|opção\s*\d*)\s*[)\]]",
        "",
        titulo,
        flags=re.IGNORECASE,
    ).strip()
    base = re.sub(
        r"\b(?:4K|UHD|HD|FHD|SD|BluRay|BDRip|WEB-DL|WEBRip|HDTV|DVDRip|CAM|HDR|SDR|Dublado|Legendado|Nacional|Opção\s*\d*)\b",
        "",
        base,
        flags=re.IGNORECASE,
    ).strip()
    ano = extrair_ano(base)
    nome = re.sub(r"\s*[([]\d{4}[)\]]\s*$", "", base).strip()
    nome = re.sub(r"^\s*\d{1,2}\s*[-–—.]\s*", "", nome).strip()
    chave = normalizar_texto(nome) + (f"|{ano}" if ano else "")
    if chave in cache:
        return cache[chave]
    poster = ""
    try:
        url = (
            "https://api.themoviedb.org/3/search/multi?include_adult=false&language=pt-BR&query="
            + urllib.parse.quote(nome)
            + "&api_key="
            + TMDB_API_KEY
        )
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=8) as r:
            resultados = json.loads(r.read().decode("utf-8")).get("results", [])
        validos = [
            x
            for x in resultados
            if x.get("media_type") in ("movie", "tv") and x.get("poster_path") and not x.get("adult")
        ]
        if ano:
            com_ano = [x for x in validos if str(x.get("release_date") or x.get("first_air_date") or "").startswith(str(ano))]
            validos = com_ano or validos
        if validos:
            poster = "https://image.tmdb.org/t/p/w342" + validos[0]["poster_path"]
        else:
            for x in resultados:
                if x.get("poster_path"):
                    poster = "https://image.tmdb.org/t/p/w342" + x["poster_path"]
                    break
    except Exception as exc:
        print(f"Aviso TMDB ({nome}): {exc}")
        return ""
    cache[chave] = poster
    return poster


def eh_fonte_legendada(nome: str) -> bool:
    nl = (nome or "").lower()
    return bool(re.search(r"\[leg\]|\(leg\)|\b(?:leg|legendado|eng|english|sap|original)\b", nl))


def eh_canal_portugal(nome: str, categoria: str = "") -> bool:
    n = (nome or "").strip()
    c = (categoria or "").strip().lower()
    nl = n.lower()
    if re.match(r"^\s*(?:\[\s*pt\s*\]|\(\s*pt\s*\)|pt\s*[-:|/]|pt\s+)", nl):
        return True
    if "portugal" in nl or "portugal" in c or re.search(r"\bcanais\s+pt\b", c):
        return True
    if re.search(
        r"\b(?:rtp\s*[123]|sporttv\s*\d|benfica\s*tv|porto\s*canal|a\s*bola\s*tv|canal\s*11|sic\s+not[ií]cias|tvi\s+reality)\b",
        nl,
    ):
        return True
    return False


def eh_conteudo_adulto(nome: str, categoria: str = "") -> bool:
    texto = f"{nome} {categoria}".lower().replace("adult swim", "")
    padrao = (
        r"(?:^|[^a-z0-9])(?:adult|adulto|adultos|xxx|porn|porno|sexo|sex|erotic|erotico|hentai|"
        r"playboy|sexy\s*hot|venus|sextreme|hustler|redlight|brazzers|private|for\s*man|penthouse|babes|dorcel)"
        r"(?:[^a-z0-9]|$)|\+18|18\+"
    )
    return bool(re.search(padrao, texto))


def eh_conteudo_gay_ou_trans(nome: str) -> bool:
    texto = (nome or "").lower()
    padrao = (
        r"(?:^|[^a-z0-9])(?:trans|travesti|shemale|ladyboy|crossdresser|homossexual|gay|glbt|lgbt|"
        r"twink|bear|garotos|boys|for\s*man|men)(?:[^a-z0-9]|$)"
    )
    return bool(re.search(padrao, texto))


def detectar_qualidade(texto_nome: str, url: str = "") -> str:
    t = f"{texto_nome} {url}".lower()
    if re.search(r"\b(?:4k|uhd|2160p?)\b", t):
        return "4K"
    if re.search(r"\b(?:fhd|full\s*hd|1080p?|1080i)\b", t):
        return "FHD"
    if re.search(r"\b(?:hd|720p?)\b", t):
        return "HD"
    if re.search(r"\b(?:sd|480p?|360p?|576p?|576i|lq|low)\b", t):
        return "SD"
    return ""


def tier_qualidade(f: dict) -> int:
    q = (f.get("qualidade") or "").upper().strip()
    if not q:
        q = detectar_qualidade(f.get("nome_original", ""), f.get("url", ""))
        if q:
            f["qualidade"] = q
    if any(k in q for k in ["4K", "2160", "UHD", "FHD", "1080", "HD", "720"]):
        return 0
    if any(k in q for k in ["SD", "480", "360", "576", "LQ", "LOW"]):
        return 2
    return 1


def limpar_nome_canal(nome_bruto: str) -> str:
    n = (nome_bruto or "").strip()
    eh_24h = "[24h]" in n.lower() or "24 horas" in n.lower()
    if eh_24h:
        nome_sem_tag = re.sub(r"\[24h\]|\(24h\)", "", n, flags=re.IGNORECASE).strip()
        nome_sem_tag = re.sub(r"\s*\b(4k|uhd|fhd|hd|sd|h265|hevc|raw|plus)\b.*", "", nome_sem_tag, flags=re.IGNORECASE).strip()
        return f"[24H] {nome_sem_tag}"
    n_limpo = re.sub(r"\s*\b(4k|uhd|fhd|hd|sd|h265|hevc|raw|plus)\b.*", "", n, flags=re.IGNORECASE).strip()
    return n_limpo if n_limpo else n


def normalizar_nome_canal(nome: str) -> str:
    if not nome:
        return ""
    n = unicodedata.normalize("NFD", nome.lower())
    n = "".join(c for c in n if unicodedata.category(c) != "Mn")
    tags_unicas = []
    for t in re.findall(r"\b(?:s|t|temporada|season)\s*(\d+)\b", n):
        tags_unicas.append(f"s{int(t):02d}")
    for p in re.findall(r"\bpack\s*(\d+)\b", n):
        tags_unicas.append(f"pack{int(p):02d}")
    for p in re.findall(r"\b(?:parte|vol|volume|pt)\s*(\d+)\b", n):
        tags_unicas.append(f"pt{int(p):02d}")
    n = re.sub(r"\[.*?\]|\(.*?\)", " ", n)
    n = re.sub(r"^\s*\d+[\s\-\.]+", "", n)
    n = re.sub(r"\b(4k|uhd|fhd|hd|sd|h265|hevc|raw|plus|\+|br|brazil|brasil|aovivo|ao vivo)\b", " ", n)
    n = re.sub(r"[^a-z0-9]+", " ", n).strip()
    if tags_unicas:
        n = f"{n} {' '.join(tags_unicas)}".strip()
    return n


def normalizar_categoria(cat: str, nome_canal: str = "") -> str:
    cat_str = (cat or "").strip()
    nome_str = (nome_canal or "").strip()
    c_low = cat_str.lower()
    n_low = nome_str.lower()

    if any(k in c_low for k in ["adult", "xxx", "porn", "porno", "sex", "+18", "18+"]) or any(
        k in n_low for k in ["+18", "18+", "playboy", "venus", "sextreme", "hustler"]
    ):
        return "Adulto"
    if "[24h]" in n_low or re.search(r"\b24\s*h(?:oras)?\b|\b24/7\b|\[24h\]", n_low) or "24h" in c_low or "24 horas" in c_low:
        return "24 Horas"
    if "jogos do dia" in c_low or re.match(r"^\[\d{2}:\d{2}\]", nome_str):
        return "Jogos do Dia"
    if any(k in c_low for k in ["ppv", "pay-per-view", "reality", "combate", "ufc", "bjj"]) or any(
        k in n_low for k in ["fazenda", "bbb", "big brother", "reality", "combate", "ufc", "bjj stars", "furacao live", "onefootball"]
    ):
        return "PPV"
    if not ("universal premiere" in n_low or "universal+" in n_low):
        if any(k in c_low for k in ["esporte", "sport", "futebol", "espn", "sportv", "dazn", "nba", "premiere"]) or any(
            k in n_low for k in ["premiere", "sportv", "espn", "dazn", "band sports", "bandsports", "tnt sports", "canal goat", "cazetv"]
        ):
            return "Esportes"
    if any(k in c_low for k in ["religio", "gospel", "catolico", "evangelico"]) or any(
        k in n_low for k in ["aparecida", "pai eterno", "cancao nova", "canção nova", "evangelizar", "rede vida", "novo tempo"]
    ):
        return "Religiosos"
    if any(k in c_low for k in ["noticia", "news", "jornal", "cnn", "bandnews", "globonews"]) or any(
        k in n_low for k in ["globonews", "globo news", "cnn brasil", "bandnews", "jovem pan news", "record news", "sbt news"]
    ):
        return "Notícias"
    if any(k in c_low for k in ["infantil", "kids", "desenho", "animacao", "anime"]) or any(
        k in n_low for k in ["cartoon", "gloob", "nickelodeon", "discovery kids", "tooncast", "boomerang"]
    ):
        return "Infantil"
    if any(k in c_low for k in ["doc", "discovery", "history", "animal", "geographic"]) or any(
        k in n_low for k in ["discovery channel", "history", "animal planet", "nat geo", "curta"]
    ):
        return "Documentários"
    if any(k in c_low for k in ["musica", "music", "mtv", "multishow", "bis"]) or any(
        k in n_low for k in ["multishow", "bis", "mtv", "trace", "music box brazil"]
    ):
        return "Músicas"
    if any(k in c_low for k in ["filme", "serie", "cinema", "telecine", "hbo", "paramount", "disney"]) or any(
        k in n_low for k in ["telecine", "hbo", "megapix", "tnt", "space", "axn", "warner", "universal tv", "sony"]
    ):
        return "Filmes e Séries"
    if any(k in c_low for k in ["aberto", "aberta", "globo", "record", "sbt", "band"]) or any(
        k in n_low for k in ["globo", "record", "sbt", "bandeirantes", "cultura", "redetv", "tv brasil", "futura"]
    ):
        return "TV Aberta"
    if "pluto" in c_low:
        return "Pluto TV"
    limpo = re.sub(r"^canais\s*\|\s*", "", cat_str, flags=re.IGNORECASE).strip()
    return limpo if limpo else "Variedades"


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


def mascarar_url_log(url: str) -> str:
    try:
        parsed = urllib.parse.urlparse(url)
        host = parsed.netloc or url
        return f"{parsed.scheme}://{host}{parsed.path}" if parsed.scheme else host
    except Exception:
        return "servidor"


def testar_servidor_lista(url: str) -> tuple[bool, str, float]:
    url = url.strip()
    if not url.startswith(("http://", "https://")):
        return (False, "URL inválida", 99999.0)
    t0 = time.perf_counter()
    xtream = extrair_credenciais_xtream(url)
    if xtream:
        api_url = (
            f"{xtream['base']}/player_api.php?username={urllib.parse.quote(xtream['user'])}"
            f"&password={urllib.parse.quote(xtream['pwd'])}"
        )
        try:
            req = urllib.request.Request(api_url, headers={"User-Agent": UA_BROWSER, "Accept": "application/json,*/*"})
            with urllib.request.urlopen(req, timeout=10.0) as r:
                raw = _ler_resposta_texto(r, 32768).strip()
            elapsed = (time.perf_counter() - t0) * 1000.0
            if raw and not raw.startswith("<"):
                uinfo = json.loads(raw).get("user_info", {})
                if str(uinfo.get("auth", "0")) == "1" and str(uinfo.get("status", "")).lower() == "active":
                    return (True, f"Xtream ativo ({round(elapsed)}ms)", elapsed)
        except Exception:
            pass
    try:
        t1 = time.perf_counter()
        req = urllib.request.Request(url, headers={"User-Agent": UA_BROWSER, "Accept": "*/*"})
        with urllib.request.urlopen(req, timeout=12.0) as r:
            amostra = _ler_resposta_texto(r, 65536).strip()
        elapsed = (time.perf_counter() - t1) * 1000.0
        if "#EXTINF" in amostra or "#EXTM3U" in amostra:
            return (True, f"Lista M3U ativa ({round(elapsed)}ms)", elapsed)
        return (False, "Resposta não é M3U válida", elapsed)
    except Exception as exc:
        return (False, f"Inacessível ({type(exc).__name__})", 99999.0)


def processar_listas_recebidas_painel() -> None:
    bruto = os.environ.get("NOVAS_LISTAS_PAINEL", "").strip()
    if not bruto:
        return
    candidatas = [u.strip() for u in re.split(r"[\r\n,]+", bruto) if u.strip()]
    caminho_extras = os.path.join(REPO_ROOT, "data", "listas_extras.txt")
    existentes = set()
    if os.path.exists(caminho_extras):
        with open(caminho_extras, "r", encoding="utf-8", errors="ignore") as f:
            existentes = {l.strip() for l in f if l.strip() and not l.strip().startswith("#")}
    adicionadas = []
    detalhes = []
    for url in candidatas:
        label = mascarar_url_log(url)
        if url in existentes:
            detalhes.append({"servidor": label, "status": "duplicada"})
            continue
        ok, motivo, lat_ms = testar_servidor_lista(url)
        if ok:
            existentes.add(url)
            adicionadas.append(url)
            detalhes.append({"servidor": label, "status": "adicionada", "detalhe": motivo, "latencia_ms": round(lat_ms, 1)})
        else:
            detalhes.append({"servidor": label, "status": "offline", "detalhe": motivo})
    if adicionadas:
        os.makedirs(os.path.dirname(caminho_extras), exist_ok=True)
        with open(caminho_extras, "a", encoding="utf-8") as f:
            for u in adicionadas:
                f.write(u + "\n")
    resumo_path = os.path.join(REPO_ROOT, "data", "ultimo_envio_painel.json")
    with open(resumo_path, "w", encoding="utf-8") as f:
        json.dump({"data": datetime.now(timezone.utc).isoformat(), "adicionadas": len(adicionadas), "detalhes": detalhes}, f, indent=2, ensure_ascii=False)


def _obter_fontes_extras() -> list[str]:
    urls: list[str] = []
    caminho_arquivo = os.path.join(REPO_ROOT, "data", "listas_extras.txt")
    if os.path.exists(caminho_arquivo):
        with open(caminho_arquivo, "r", encoding="utf-8", errors="ignore") as f:
            for linha in f:
                l = linha.strip()
                if l and not l.startswith("#") and l not in urls:
                    urls.append(l)

    raw_json = os.environ.get("XTREAM_ACCOUNTS_JSON", "").strip()
    if raw_json:
        try:
            for item in json.loads(raw_json):
                base = str(item.get("base", "")).rstrip("/")
                user = str(item.get("user", ""))
                pwd = str(item.get("pass", ""))
                if base and user and pwd:
                    u = f"{base}/get.php?username={urllib.parse.quote(user)}&password={urllib.parse.quote(pwd)}&type=m3u_plus&output=m3u8"
                    if u not in urls:
                        urls.append(u)
        except Exception as exc:
            print(f"Aviso ao ler XTREAM_ACCOUNTS_JSON: {exc}")

    env_url = os.environ.get("M3U_EXTRA_URL", "").strip()
    if env_url:
        for u in env_url.split(","):
            u_clean = u.strip()
            if u_clean and u_clean not in urls:
                urls.append(u_clean)
    return urls


def carregar_e_fundir_listas_extras(canais_por_cat: dict, canais_adultos: list | None = None):
    if canais_adultos is None:
        canais_adultos = []
    urls_para_processar = _obter_fontes_extras()
    if not urls_para_processar:
        return canais_por_cat, canais_adultos

    mapa_canais = {normalizar_nome_canal(ch["nome"]): ch for lista in canais_por_cat.values() for ch in lista if normalizar_nome_canal(ch["nome"])}
    mapa_adultos = {normalizar_nome_canal(ch["nome"]): ch for ch in canais_adultos if normalizar_nome_canal(ch["nome"])}
    ordem_global = 9000
    ordem_global_adulto = 9500
    total_adicionados = 0
    total_adultos = 0

    for item in urls_para_processar:
        xtream_info = extrair_credenciais_xtream(item)
        if not xtream_info:
            continue
        base, user, pwd = xtream_info["base"], xtream_info["user"], xtream_info["pwd"]
        cache_key = hashlib.md5(f"{base}|{user}".encode("utf-8")).hexdigest()[:10]
        cache_file = os.path.join(REPO_ROOT, "data", f"xtream_cache_{cache_key}.json")
        cat_map, streams = {}, []
        if os.path.exists(cache_file):
            try:
                with open(cache_file, "r", encoding="utf-8") as cf:
                    cache_data = json.load(cf)
                    cat_map = cache_data.get("categories", {})
                    streams = cache_data.get("streams", [])
            except Exception:
                pass
        if not streams:
            txt_live = baixar_texto(f"{base}/player_api.php?username={urllib.parse.quote(user)}&password={urllib.parse.quote(pwd)}&action=get_live_streams")
            if txt_live:
                try:
                    streams = json.loads(txt_live)
                    os.makedirs(os.path.dirname(cache_file), exist_ok=True)
                    with open(cache_file, "w", encoding="utf-8") as cf:
                        json.dump({"categories": cat_map, "streams": streams}, cf, ensure_ascii=False)
                except Exception:
                    pass
        for s in streams:
            nome_canal = (s.get("name") or "").strip()
            sid = s.get("stream_id")
            if not nome_canal or not sid:
                continue
            logo_canal = (s.get("stream_icon") or "").strip()
            cat_id = str(s.get("category_id", ""))
            cat_bruta = cat_map.get(cat_id, "") or "Variedades"
            url_canal = f"{base}/live/{user}/{pwd}/{sid}.m3u8"
            is_adult = (cat_id == "12") or ("adult" in cat_bruta.lower()) or eh_conteudo_adulto(nome_canal, cat_bruta)
            qual = detectar_qualidade(nome_canal, url_canal)
            if is_adult:
                if eh_conteudo_gay_ou_trans(nome_canal):
                    continue
                norm = normalizar_nome_canal(nome_canal)
                if norm not in mapa_adultos:
                    novo = {
                        "nome": nome_canal,
                        "categoria": "Adulto",
                        "logo": logo_canal,
                        "fontes": [{"url": url_canal, "referer": "", "agente": "Mozilla/5.0", "qualidade": qual, "nome_original": nome_canal, "ativo": True, "latencia_ms": 110.0}],
                        "ordem": ordem_global_adulto,
                    }
                    ordem_global_adulto += 1
                    canais_adultos.append(novo)
                    mapa_adultos[norm] = novo
                    total_adultos += 1
                continue
            if (cat_id == "294") or eh_fonte_legendada(nome_canal) or eh_canal_portugal(nome_canal, cat_bruta):
                continue
            eh_24h_desenho = (cat_id in {"3997", "3996"}) or (
                ("24h" in cat_bruta.lower() or "[24h]" in nome_canal.lower())
                and any(k in cat_bruta.lower() or k in nome_canal.lower() for k in ("desenho", "anime", "animacao"))
            )
            if not eh_24h_desenho:
                continue
            norm = normalizar_nome_canal(nome_canal)
            if norm in mapa_canais:
                continue
            novo = {
                "nome": limpar_nome_canal(nome_canal),
                "categoria": "24 Horas",
                "logo": logo_canal,
                "fontes": [{"url": url_canal, "referer": "", "agente": "Mozilla/5.0", "qualidade": qual, "legendado": False, "nome_original": nome_canal, "ativo": False, "latencia_ms": 110.0}],
                "ordem": ordem_global,
                "origem_usuario": True,
            }
            ordem_global += 1
            canais_por_cat["24 Horas"].append(novo)
            mapa_canais[norm] = novo
            total_adicionados += 1

    print(f"Fusão de listas extras concluída: +{total_adicionados} canais 24h, +{total_adultos} adultos.")
    return canais_por_cat, canais_adultos


def processar_canais():
    texto_bruto = baixar_texto(URL_CANAIS)
    canais_por_cat = collections.defaultdict(list)
    canais_adultos = []
    canal_atual = None
    categoria_atual = "Geral"
    logo_atual = ""
    fontes = []
    fonte_atual = None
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
        item = {
            "nome": canal_atual,
            "categoria": cat_final,
            "logo": logo_atual,
            "fontes": fontes_validas,
            "ordem": ordem_global,
            "origem_saimo": True,
        }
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
            fonte_atual = None
        elif chave == "categoria":
            categoria_atual = valor
        elif chave == "logo":
            logo_atual = valor
        elif chave == "fonte":
            fonte_atual = {"url": valor, "referer": "", "agente": "", "qualidade": detectar_qualidade(canal_atual or "", valor), "nome_original": canal_atual or ""}
            fontes.append(fonte_atual)
        elif chave == "referer" and fonte_atual:
            fonte_atual["referer"] = valor
        elif chave == "agente" and fonte_atual:
            fonte_atual["agente"] = valor
        elif chave == "qualidade" and fonte_atual and valor:
            fonte_atual["qualidade"] = valor

    salvar_canal()
    return carregar_e_fundir_listas_extras(canais_por_cat, canais_adultos)


def testar_fonte(f: dict) -> tuple[bool, float]:
    url = f.get("url", "").strip()
    ref = f.get("referer", "").strip()
    ag = f.get("agente", "").strip() or "VLC/3.0.18 LibVLC/3.0.18"
    headers = {"User-Agent": ag, "Accept": "*/*", "Connection": "close"}
    if ref:
        headers["Referer"] = ref
    t0 = time.perf_counter()
    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=4.5) as r:
            ct = (r.headers.get("Content-Type") or "").lower()
            chunk = r.read(1024)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            txt = chunk.decode("utf-8", errors="ignore").lower()
            if r.status >= 400 or not chunk or "text/html" in ct or "<html" in txt or "<!doctype" in txt:
                return (False, 99999.0)
            return (True, elapsed_ms)
    except Exception:
        return (False, 99999.0)


def eh_24h_desenho_ou_animacao(nome: str, desenhos_ativos_set: set | None = None) -> bool:
    n = (nome or "").strip()
    if desenhos_ativos_set and n in desenhos_ativos_set:
        return True
    nl = normalizar_texto(n)
    bloqueados = ("game of thrones", "harry potter", "vikings", "masterchef", "chaves", "friends", "novela", "fazenda", "bbb")
    if any(b in nl for b in bloqueados):
        return False
    permitidos = ("anime", "desenho", "animacao", "cartoon", "kids", "infantil", "dragon ball", "naruto", "one piece", "simpsons", "bob esponja", "ben 10", "disney")
    return any(p in nl for p in permitidos)


def validar_canais(canais_por_cat: dict, canais_adultos: list | None = None):
    if canais_adultos is None:
        canais_adultos = []
    for cat in list(canais_por_cat.keys()):
        canais_por_cat[cat] = [ch for ch in canais_por_cat[cat] if not eh_canal_portugal(ch.get("nome", ""), cat)]
    if "24 Horas" in canais_por_cat:
        canais_por_cat["24 Horas"] = [ch for ch in canais_por_cat["24 Horas"] if eh_24h_desenho_ou_animacao(ch.get("nome", ""))]
    canais_adultos = [
        ch for ch in canais_adultos
        if not eh_conteudo_gay_ou_trans(ch.get("nome", "")) and not eh_canal_portugal(ch.get("nome", ""), "Adulto")
    ]
    todos = [f for lista in canais_por_cat.values() for ch in lista for f in ch["fontes"]] + [f for ch in canais_adultos for f in ch["fontes"]]
    if not todos:
        return canais_por_cat, canais_adultos
    fontes_unicas = {(f["url"], f.get("referer", "")): f for f in todos}
    chaves = list(fontes_unicas.keys())
    with concurrent.futures.ThreadPoolExecutor(max_workers=30) as ex:
        resultados_lista = list(ex.map(testar_fonte, [fontes_unicas[k] for k in chaves]))
    resultado = dict(zip(chaves, resultados_lista))
    vivos = sum(1 for v in resultado.values() if v[0])
    taxa = vivos / len(chaves) if chaves else 0

    def ordenar_lista(lista_canais):
        for ch in lista_canais:
            ch["fontes"].sort(
                key=lambda f: (
                    0 if resultado.get((f["url"], f.get("referer", "")), (False, 99999.0))[0] else 1,
                    tier_qualidade(f),
                    1 if f.get("legendado") else 0,
                    resultado.get((f["url"], f.get("referer", "")), (False, 99999.0))[1],
                )
            )
            for f in ch["fontes"]:
                ok, ms = resultado.get((f["url"], f.get("referer", "")), (False, 99999.0))
                f["ativo"] = ok
                f["latencia_ms"] = round(ms, 1)
            if vivos > 0 and taxa >= 0.30:
                ativas = [f for f in ch["fontes"] if f.get("ativo")]
                if ativas:
                    ch["fontes"] = ativas

    for lista in canais_por_cat.values():
        ordenar_lista(lista)
    ordenar_lista(canais_adultos)

    removidos_mortos = 0
    if vivos > 0 and taxa >= 0.30:
        for cat in list(canais_por_cat.keys()):
            antes = len(canais_por_cat[cat])
            canais_por_cat[cat] = [ch for ch in canais_por_cat[cat] if any(f.get("ativo") for f in ch.get("fontes", []))]
            removidos_mortos += antes - len(canais_por_cat[cat])
        antes_ad = len(canais_adultos)
        canais_adultos = [ch for ch in canais_adultos if any(f.get("ativo") for f in ch.get("fontes", []))]
        removidos_mortos += antes_ad - len(canais_adultos)

    saude_path = os.path.join(REPO_ROOT, "data", "saude_links.json")
    os.makedirs(os.path.dirname(saude_path), exist_ok=True)
    with open(saude_path, "w", encoding="utf-8") as fp:
        json.dump(
            {
                "data": datetime.now(timezone.utc).isoformat(),
                "links_testados": len(resultado),
                "links_ativos": vivos,
                "links_caidos": max(0, len(resultado) - vivos),
                "canais_removidos": removidos_mortos,
            },
            fp,
            ensure_ascii=False,
            indent=2,
        )
    return canais_por_cat, canais_adultos


def formatar_canais_m3u(canais_por_cat: dict) -> list[str]:
    resultado = []
    ordem_final = [c for c in ORDEM_CATEGORIAS_CANAIS if c in canais_por_cat] + [
        c for c in sorted(canais_por_cat.keys()) if c not in ORDEM_CATEGORIAS_CANAIS
    ]
    numero_canal = 1
    for cat in ordem_final:
        for ch in sorted(canais_por_cat[cat], key=lambda x: x.get("ordem", 0)):
            num_fontes = len(ch["fontes"])
            for idx, f in enumerate(ch["fontes"]):
                sufixo = f" (Opção {idx + 1})" if num_fontes > 1 else ""
                logo_attr = f' tvg-logo="{ch["logo"]}"' if ch.get("logo") else ""
                resultado.append(f'#EXTINF:-1 tvg-chno="{numero_canal}" tvg-name="{ch["nome"]}" tvg-type="live"{logo_attr} group-title="{cat}",{ch["nome"]}{sufixo}')
                resultado.append(f["url"])
            numero_canal += 1
    return resultado


def formatar_adultos_m3u(canais_adultos: list) -> list[str]:
    resultado = []
    numero_canal = 1
    for ch in sorted(canais_adultos, key=lambda x: x.get("ordem", 0)):
        if eh_conteudo_gay_ou_trans(ch.get("nome", "")):
            continue
        for idx, f in enumerate(ch["fontes"]):
            sufixo = f" (Opção {idx + 1})" if len(ch["fontes"]) > 1 else ""
            logo_attr = f' tvg-logo="{ch["logo"]}"' if ch.get("logo") else ""
            resultado.append(f'#EXTINF:-1 tvg-chno="{numero_canal}" tvg-name="{ch["nome"]}" tvg-type="live"{logo_attr} group-title="Adulto",{ch["nome"]}{sufixo}')
            resultado.append(f["url"])
        numero_canal += 1
    return resultado


def salvar_canais_json(canais_por_cat: dict) -> None:
    total = sum(len(v) for v in canais_por_cat.values())
    if total < 180:
        print(f"PROTEÇÃO ATIVADA: {total} canais (< 180).")
        return
    caminho = os.path.join(REPO_ROOT, "data", "canais.json")
    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    lista_saida = []
    ordem_final = [c for c in ORDEM_CATEGORIAS_CANAIS if c in canais_por_cat] + [
        c for c in sorted(canais_por_cat.keys()) if c not in ORDEM_CATEGORIAS_CANAIS
    ]
    for cat in ordem_final:
        for ch in sorted(canais_por_cat[cat], key=lambda x: x.get("ordem", 0)):
            lista_saida.append(
                {
                    "id": normalizar_texto(ch["nome"]).replace(" ", "_"),
                    "nome": ch["nome"],
                    "logo": ch["logo"],
                    "categoria": cat,
                    "fontes": [
                        {
                            "url": f["url"],
                            "nome": f.get("qualidade") or (f"Fonte {idx+1}" if len(ch["fontes"]) > 1 else "Principal"),
                            "referer": f.get("referer", ""),
                            "agente": f.get("agente", ""),
                            "latencia_ms": f.get("latencia_ms"),
                            "ativo": f.get("ativo", True),
                        }
                        for idx, f in enumerate(ch["fontes"])
                    ],
                }
            )
    with open(caminho, "w", encoding="utf-8") as f:
        json.dump(lista_saida, f, ensure_ascii=False, indent=2)
    print(f"data/canais.json atualizado: {len(lista_saida)} canais.")


def salvar_catalogo_txt(canais_por_cat: dict) -> None:
    total = sum(len(v) for v in canais_por_cat.values())
    if total < 180:
        return
    caminho = os.path.join(REPO_ROOT, "catalogo.txt")
    linhas = []
    ordem_final = [c for c in ORDEM_CATEGORIAS_CANAIS if c in canais_por_cat] + [
        c for c in sorted(canais_por_cat.keys()) if c not in ORDEM_CATEGORIAS_CANAIS
    ]
    for cat in ordem_final:
        for ch in sorted(canais_por_cat[cat], key=lambda x: x.get("ordem", 0)):
            linhas.append(f"canal: {ch['nome']}")
            linhas.append(f"categoria: {cat}")
            if ch.get("logo"):
                linhas.append(f"logo: {ch['logo']}")
            for f in ch["fontes"]:
                linhas.append(f"fonte: {f['url']}")
            linhas.append("")
    with open(caminho, "w", encoding="utf-8") as f:
        f.write("\n".join(linhas))


def salvar_restritos_txt(canais_adultos: list) -> None:
    linhas = []
    for ch in sorted(canais_adultos, key=lambda x: x.get("ordem", 0)):
        if eh_conteudo_gay_ou_trans(ch.get("nome", "")):
            continue
        linhas.append(f"canal: {ch['nome']}")
        linhas.append("categoria: Adulto")
        if ch.get("logo"):
            linhas.append(f"logo: {ch['logo']}")
        for f in ch.get("fontes", []):
            linhas.append(f"fonte: {f['url']}")
        linhas.append("")
    with open(OUTPUT_RESTRITOS, "w", encoding="utf-8") as f:
        f.write("\n".join(linhas))


def salvar_restritos_json(canais_adultos: list) -> None:
    caminho = os.path.join(REPO_ROOT, "data", "restritos.json")
    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    lista_saida = [
        {
            "id": normalizar_texto(ch["nome"]).replace(" ", "_"),
            "nome": ch["nome"],
            "logo": ch["logo"],
            "categoria": "Adulto",
            "fontes": [{"url": f["url"], "ativo": f.get("ativo", True)} for f in ch.get("fontes", [])],
        }
        for ch in sorted(canais_adultos, key=lambda x: x.get("ordem", 0))
        if not eh_conteudo_gay_ou_trans(ch.get("nome", ""))
    ]
    with open(caminho, "w", encoding="utf-8") as f:
        json.dump(lista_saida, f, ensure_ascii=False, indent=2)


def main_aovivo() -> None:
    processar_listas_recebidas_painel()
    epg_urls = "https://iptv-epg.org/files/epg-br.xml,https://www.open-epg.com/files/brazil3.xml,https://raw.githubusercontent.com/matthuisman/i.mjh.nz/master/PlutoTV/br.xml"
    canais_por_cat, canais_adultos = processar_canais()
    if sum(len(v) for v in canais_por_cat.values()) < 180:
        return
    canais_por_cat, canais_adultos = validar_canais(canais_por_cat, canais_adultos)
    salvar_canais_json(canais_por_cat)
    salvar_catalogo_txt(canais_por_cat)
    linhas_canais = formatar_canais_m3u(canais_por_cat)
    with open(OUTPUT_AOVIVO, "w", encoding="utf-8") as f:
        f.write("\n".join([f'#EXTM3U url-tvg="{epg_urls}" x-tvg-url="{epg_urls}" name="Canais Ao Vivo Play"', ""] + linhas_canais))
    if canais_adultos:
        salvar_restritos_txt(canais_adultos)
        salvar_restritos_json(canais_adultos)
        with open(OUTPUT_ADULTOS, "w", encoding="utf-8") as f:
            f.write("\n".join(['#EXTM3U name="Canais Adultos +18 (Restrito)"', ""] + formatar_adultos_m3u(canais_adultos)))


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
