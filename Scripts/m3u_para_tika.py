import hashlib
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

EXTINF_RE = re.compile(r'#EXTINF:-1\s*(.*),(.*)')
ATTR_RE = re.compile(r'([\w-]+)="([^"]*)"')
VOD_GROUP_RE = re.compile(r'\b(filme|filmes|movie|movies|vod|cinema)\b', re.I)
VOD_EXT_RE = re.compile(r'\.(mp4|mkv|avi|mov|m4v)(\?.*)?$', re.I)


def slug_id(prefix: str, nome: str, url: str) -> str:
    digest = hashlib.md5(f"{nome}|{url}".encode("utf-8")).hexdigest()[:8]
    return f"{prefix}-{digest}"


def converter_m3u(m3u_path: Path, out_dir: Path) -> None:
    linhas = m3u_path.read_text(encoding="utf-8", errors="ignore").splitlines()

    canais_grupos = defaultdict(list)
    filmes_grupos = defaultdict(list)
    vistos = set()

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
            logo = (attrs.get("tvg-logo") or "").strip()
            meta_atual = {"nome": nome, "grupo": grupo, "logo": logo}
            continue

        if linha.startswith("#"):
            continue

        url = linha
        if meta_atual is None:
            continue

        chave = (meta_atual["nome"].lower(), url)
        if chave in vistas:
            meta_atual = None
            continue
        vistas.add(chave)

        eh_filme = bool(
            VOD_GROUP_RE.search(meta_atual["grupo"]) or VOD_EXT_RE.search(url)
        )

        item = {
            "id": slug_id("mov" if eh_filme else "ch", meta_atual["nome"], url),
            "nome": meta_atual["nome"],
            "logo": meta_atual["logo"],
            "fontes": [{"nome": "Fonte 1 (Principal)", "url": url}],
        }

        if eh_filme:
            filmes_grupos[meta_atual["grupo"]].append(item)
        else:
            canais_grupos[meta_atual["grupo"]].append(item)

        meta_atual = None

    out_dir.mkdir(parents=True, exist_ok=True)

    canais_json = {
        "nome": "Canais",
        "icone": "📺",
        "prateleiras": [
            {"titulo": grupo, "itens": itens}
            for grupo, itens in canais_grupos.items()
        ],
    }

    filmes_json = {
        "nome": "Filmes",
        "icone": "🎬",
        "prateleiras": [
            {"titulo": grupo, "itens": itens}
            for grupo, itens in filmes_grupos.items()
        ],
    }

    (out_dir / "canais.json").write_text(
        json.dumps(canais_json, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (out_dir / "filmes.json").write_text(
        json.dumps(filmes_json, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print(
        f"Pronto! Canais: {sum(len(v) for v in canais_grupos.values())} | "
        f"Filmes: {sum(len(v) for v in filmes_grupos.values())}"
    )


if __name__ == "__main__":
    origem = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("data/canais.m3u")
    destino = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("data")
    converter_m3u(origem, destino)
