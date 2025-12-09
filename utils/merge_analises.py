import json
from pathlib import Path
from tinydb import TinyDB


CAMINHO_ANALISES_PRINCIPAL = Path("db/analises_gemini_jabutis_tinydb.json")
PADRAO_WORKERS = "../db/analises_gemini_worker_*.json"


def carregar_tinydb_json(caminho: Path):
    """
    Carrega um arquivo JSON no formato TinyDB (ou lista simples) e devolve uma lista de registros.
    Se o arquivo não existir, retorna lista vazia.
    """
    if not caminho.exists():
        return []

    with caminho.open("r", encoding="utf-8") as f:
        data = json.load(f)

    if isinstance(data, dict) and "_default" in data:
        return list(data["_default"].values())
    elif isinstance(data, list):
        return data
    else:
        raise ValueError(f"Formato inesperado em {caminho}")


def main():
    # 1) Carregar banco principal (se existir)
    analises_principais = carregar_tinydb_json(CAMINHO_ANALISES_PRINCIPAL)
    mapa_por_id = {}

    for reg in analises_principais:
        id_emenda = reg.get("id_emenda")
        if id_emenda is not None:
            mapa_por_id[id_emenda] = reg

    print(f"[INFO] Banco principal: {len(analises_principais)} registros.")
    print(f"[INFO] IDs únicos no mapa inicial: {len(mapa_por_id)}")

    # 2) Percorrer todos os bancos dos workers
    worker_paths = sorted(Path(".").glob(PADRAO_WORKERS))
    print(f"[INFO] Encontrados {len(worker_paths)} bancos de workers.")

    total_workers_reg = 0
    inseridos_do_worker = 0
    ignorados_ja_existiam = 0

    for caminho in worker_paths:
        registros = carregar_tinydb_json(caminho)
        total_workers_reg += len(registros)
        print(f"  - {caminho}: {len(registros)} registros")

        for reg in registros:
            id_emenda = reg.get("id_emenda")
            if id_emenda is None:
                continue

            if id_emenda in mapa_por_id:
                # prioridade para o banco principal: já existe, não sobrescreve
                ignorados_ja_existiam += 1
                continue

            mapa_por_id[id_emenda] = reg
            inseridos_do_worker += 1

    print(f"\n[INFO] Total de registros nos workers: {total_workers_reg}")
    print(f"[INFO] Novos registros incorporados dos workers: {inseridos_do_worker}")
    print(f"[INFO] Registros de workers ignorados (já existiam no principal): {ignorados_ja_existiam}")
    print(f"[INFO] Total final de registros únicos: {len(mapa_por_id)}")

    # 3) Gravar resultado consolidado no banco principal via TinyDB
    CAMINHO_ANALISES_PRINCIPAL.parent.mkdir(parents=True, exist_ok=True)

    db_principal = TinyDB(CAMINHO_ANALISES_PRINCIPAL)
    table = db_principal.table("_default")
    table.truncate()  # limpa tudo
    table.insert_multiple(mapa_por_id.values())

    print(f"[OK] Banco principal atualizado em: {CAMINHO_ANALISES_PRINCIPAL}")


if __name__ == "__main__":
    main()

