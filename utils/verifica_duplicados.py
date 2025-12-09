from tinydb import TinyDB
from collections import Counter

CAMINHO_DB = "../db/emendas_tinydb.json"   # altere aqui

def contar_duplicados_id_proposicao(caminho_db):
    db = TinyDB(caminho_db)
    tabela = db.table("_default")

    # coleta apenas registros que têm a chave id_proposicao
    ids = [item.get("id_proposicao") for item in tabela.all() if "id_proposicao" in item]

    contador = Counter(ids)

    # pega apenas os ids que aparecem mais de uma vez
    duplicados = {k: v for k, v in contador.items() if v > 1}

    # total de registros duplicados (todas as ocorrências somadas)
    total_registros_duplicados = sum(duplicados.values())

    print(f"Total de registros duplicados (pela chave id_proposicao): {total_registros_duplicados}")

    if duplicados:
        print("\nLista de duplicados:")
        for valor, qtd in duplicados.items():
            print(f"  id_proposicao={valor}: {qtd} registros")
    else:
        print("\nNenhum id_proposicao duplicado encontrado.")

if __name__ == "__main__":
    contar_duplicados_id_proposicao(CAMINHO_DB)


