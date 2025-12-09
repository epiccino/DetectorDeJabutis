from tinydb import TinyDB

DB_PATH = "db/analises_gemini_jabutis_tinydb.json"   # ajuste se necessário

db = TinyDB(DB_PATH)

def main():

    to_remove = []

    for doc in db.all():
        rg = doc.get("resultado_gemini")

        # Mantém apenas se for dict
        if not isinstance(rg, dict):
            to_remove.append(doc.doc_id)

    # Remover todos os inválidos
    for doc_id in to_remove:
        db.remove(doc_ids=[doc_id])

    print("\n===== LIMPEZA FINALIZADA =====")
    print(f"Registros removidos: {len(to_remove)}")
    if to_remove:
        print("IDs removidos:", to_remove)
    print("==============================\n")


if __name__ == "__main__":
    main()
