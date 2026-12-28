import hashlib
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

EXTINF_RE = re.compile(r'#EXTINF:-1\s*(.*),(.*)')
ATTR_RE = re.compile(r'([\w-]+)="([^"]*)"')
SERIES_RE = re.compile(r'^(.*?)\s*(?:[-–:|]\s*)?(?:S(\d{1,2})E(\d{1,3})|T(\d{1,2})E(\d{1,3}))', re.I)
VOD_GROUP_RE = re.compile(r'\b(filme|filmes|movie|movies|vod|cinema)\b', re.I)
SERIES_GROUP_RE = re.compile(r'\b(serie|series|série|séries|anime|animes|dorama|doramas|novela|novelas)\b', re.I)
VOD_EXT_RE = re.compile(r'\.(mp4|mkv|avi|mov|m4v)(\?.*)?$', re.I)


def slug_id(prefix: str, nome: str, extra: str = "") -> str:
    digest = hashlib.md5(f"{nome}|{extra}".encode("utf-8")).hexdigest()[:8]
    return f"{prefix}-{digest}"


def limpar_logo(logo: str) -> str:
    logo = (logo or "").strip()
    if logo.startswith(".http://"):
        return logo[1:]
    if logo.startswith(".https://"):
        return logo[1:]
    return logo


def converter_m3u(m3u_path: Path, out_dir: Path) -> None:
    if not m3u_path.exists():
        print(f"[SKIP] {m3u_path} não encontrado")
        return

    linhas = m3u_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    canais_grupos = defaultdict(dict)
    filmes_grupos = defaultdict(dict)
    series_mapa = defaultdict(lambda: {"grupo": "Séries", "logo": "", "episodios": []})
    meta_atual = None

    for linha in linhas:
        linha = linha.strip()
        if not linha:
            continue
        if linha.startswith("#EXTINF"):
            m = EXTINF_RE.match(linha)
            attrs = dict(ATTR_RE.findall(m.group(1))) if m else {}
            nome = (m.group(2) if m else "Sem título").strip()
            grupo = (attrs.get("group-title") or "Outros").strip()
            logo = limpar_logo(attrs.get("tvg-logo") or "")
            meta_atual = {"nome": nome, "grupo": grupo, "logo": logo}
            continue
        if linha.startswith("#") or meta_atual is None:
            continue

        url = linha
        nome = meta_atual["nome"]
        grupo = meta_atual["grupo"]
        logo = meta_atual["logo"]

        m_ep = SERIES_RE.match(nome)
        eh_serie = bool(SERIES_GROUP_RE.search(grupo) or m_ep)
        eh_filme = not eh_serie and bool(VOD_GROUP_RE.search(grupo) or VOD_EXT_RE.search(url))

        if eh_serie:
            base_nome = (m_ep.group(1).strip() if m_ep else nome)
            temp = m_ep.group(2) or m_ep.group(4) or "1" if m_ep else "1"
            ep = m_ep.group(3) or m_ep.group(5) or "1" if m_ep else "1"
            serie = series_mapa[base_nome.lower()]
            serie["nome"] = base_nome
            serie["grupo"] = grupo
            serie["logo"] = serie["logo"] or logo
            serie["episodios"].append({
                "titulo": f"T{int(temp):02d}E{int(ep):02d} — {nome}",
                "temporada": int(temp),
                "fontes": [{"nome": "Fonte 1 (Principal)", "url": url}],
            })
        elif eh_filme:
            chave = nome.lower()
            item = filmes_grupos[grupo].setdefault(chave, {
                "id": slug_id("mov", nome),
                "tipo": "filme",
                "nome": nome,
                "logo": logo,
                "banner": logo,
                "sinopse": "",
                "fontes": [],
            })
            if not any(f["url"] == url for f in item["fontes"]):
                item["fontes"].append({"nome": f"Fonte {len(item['fontes']) + 1}", "url": url})
        else:
            chave = nome.lower()
            item = canais_grupos[grupo].setdefault(chave, {
                "id": slug_id("ch", nome),
                "tipo": "canal",
                "nome": nome,
                "logo": logo,
                "banner": logo,
                "sinopse": "",
                "fontes": [],
            })
            if not any(f["url"] == url for f in item["fontes"]):
                item["fontes"].append({"nome": f"Fonte {len(item['fontes']) + 1}", "url": url})

        meta_atual = None

    out_dir.mkdir(parents=True, exist_ok=True)

    canais_payload = {
        "nome": "Canais",
        "icone": "📺",
        "prateleiras": [{"titulo": g, "itens": list(v.values())} for g, v in canais_grupos.items()],
    }
    filmes_payload = {
        "nome": "Filmes",
        "icone": "🎬",
        "prateleiras": [{"titulo": g, "itens": list(v.values())} for g, v in filmes_grupos.items()],
    }

    series_grupos = defaultdict(list)
    for key, s in series_mapa.items():
        series_grupos[s["grupo"]].append({
            "id": slug_id("ser", s["nome"], key),
            "tipo": "serie",
            "nome": s["nome"],
            "logo": s["logo"],
            "banner": s["logo"],
            "sinopse": "",
            "episodios": s["episodios"],
        })
    series_payload = {
        "nome": "Séries",
        "icone": "🎞️",
        "prateleiras": [{"titulo": g, "itens": itens} for g, itens in series_grupos.items()],
    }

    (out_dir / "canais.json").write_text(json.dumps(canais_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "filmes.json").write_text(json.dumps(filmes_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "series.json").write_text(json.dumps(series_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"OK: {len(canais_payload['prateleiras'])} grupos canais, {len(filmes_payload['prateleiras'])} grupos filmes, {len(series_mapa)} séries.")


if __name__ == "__main__":
    origem = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("data/canais.m3u")
    destino = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("data")
    converter_m3u(origem, destino)
