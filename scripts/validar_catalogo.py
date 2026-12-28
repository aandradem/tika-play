import json
import re
import sys
import unicodedata
from pathlib import Path


def slug_base(nome: str) -> str:
    txt = unicodedata.normalize("NFKD", nome or "").encode("ascii", "ignore").decode("ascii").lower()
    txt = re.sub(r"\b(hd|fhd|4k|1080p|720p|dublado|legendado)\b", "", txt)
    return re.sub(r"[^a-z0-9]+", "-", txt).strip("-")


def validar_arquivo(path: Path) -> bool:
    if not path.exists():
        print(f"[SKIP] {path} não encontrado")
        return True
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        print(f"[ERRO] {path}: linha {e.lineno}, coluna {e.colno} -> {e.msg}")
        return False

    vistos_id = set()
    total = 0
    for shelf in data.get("prateleiras", []):
        for item in shelf.get("itens", []):
            total += 1
            iid = item.get("id") or slug_base(item.get("nome", ""))
            if iid in vistos_id:
                print(f"[DUP ID] {path.name}: {iid}")
            vistos_id.add(iid)
            fontes = [f for f in item.get("fontes", []) if f.get("url")]
            if not fontes and not item.get("episodios") and not item.get("temporadas"):
                print(f"[SEM FONTE] {path.name}: {item.get('nome')}")
    print(f"[OK] {path}: {total} itens, {len(vistos_id)} IDs únicos")
    return True


if __name__ == "__main__":
    ok = all(validar_arquivo(Path(arq)) for arq in ["data/canais.json", "data/filmes.json", "data/series.json"])
    if not ok:
        sys.exit(1)
