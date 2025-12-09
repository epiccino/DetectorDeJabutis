import json
import re
from pathlib import Path

import requests
import xmltodict
from tinydb import TinyDB
from requests.exceptions import HTTPError

# ============================================
# CONFIGURAÇÃO BÁSICA
# ============================================
URL = "https://www.camara.leg.br/busca-download/api/v1/arquivo/proposicoes"

HEADERS_BASE = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64; rv:145.0) Gecko/20100101 Firefox/145.0",
    "Accept": "application/json, text/plain, */*",
    "Content-Type": "application/json",
    "Origin": "https://www.camara.leg.br",
}

# Tipos de emenda
TIPOS_EMENDA = [
    "EAG", "EMA", "EMC", "EMC-A", "EMD", "EML", "EMO", "EMP",
    "EMR", "EMS", "EPP", "ERD", "ERD-A", "ESB", "ESP", "RPLE",
    "SAP", "SBE", "SBE-A", "SBR", "SRL", "SSP",
]

ANO = 2025

# Pastas de saída
BASE_DIR = Path("downloads_emendas")
BASE_DIR.mkdir(exist_ok=True)

OUT_DIR = BASE_DIR / str(ANO)
OUT_DIR.mkdir(parents=True, exist_ok=True)

JSON_PATH = OUT_DIR / f"emendas_{ANO}.json"

DB_DIR = Path("db")
DB_DIR.mkdir(exist_ok=True)
DB_PATH = DB_DIR / "emendas_tinydb.json"


# ============================================
# FUNÇÕES AUXILIARES
# ============================================
def slugify(texto: str) -> str:
    s = texto.strip().lower()
    s = (
        s.replace("ã", "a")
         .replace("á", "a")
         .replace("â", "a")
         .replace("é", "e")
         .replace("ê", "e")
         .replace("í", "i")
         .replace("ó", "o")
         .replace("ô", "o")
         .replace("õ", "o")
         .replace("ú", "u")
         .replace("ç", "c")
    )
    s = s.replace("/", "_")
    s = "_".join(s.split())
    return s


def baixar_emendas_por_tipo(codigo_tipo: str, ano: int):
    """
    Faz o POST na API de download da Câmara.
    Trata HTTP 500 como "sem resultados" (retorna None).
    """
    ano_str = str(ano)

    data_payload = {
        "order": "data",
        "pagina": 1,
        "q": "",
        "ano": ano_str,
        "tiposDeProposicao": codigo_tipo,
    }

    payload = {
        "data": data_payload,
        "formato": "xml",
    }

    referer = (
        "https://www.camara.leg.br/busca-portal"
        "?contextoBusca=BuscaProposicoes"
        "&pagina=1"
        "&order=relevancia"
        "&abaEspecifica=true"
        f"&filtros=%5B%7B%22ano%22%3A%22{ano_str}%22%7D%5D"
        f"&tipos={codigo_tipo}"
    )

    headers = HEADERS_BASE.copy()
    headers["Referer"] = referer

    print(f"Baixando: ano={ano_str}, tipo='{codigo_tipo}' ...", end=" ", flush=True)
    resp = requests.post(URL, headers=headers, json=payload)

    # 500 = "sem resultados" na prática
    if resp.status_code == 500:
        print("sem resultados (HTTP 500 da API).")
        return None

    # Outros erros HTTP ainda são tratados como erro
    resp.raise_for_status()

    data_dict = xmltodict.parse(resp.content)
    print("ok")
    return data_dict


def extrair_proposicoes(data_dict):
    if not data_dict:
        return []

    if "proposicoes" in data_dict:
        props = data_dict["proposicoes"].get("proposicao", [])
    elif "proposicao" in data_dict:
        props = data_dict["proposicao"]
    else:
        return []

    if isinstance(props, list):
        return props
    else:
        return [props]


# regex para pegar algo tipo "PL 1953/2024"
_RE_PROJETO_PAI = re.compile(
    r"(?P<sigla>[A-ZÀ-Ü]{1,5})\s+(?P<numero>\d+)\s*/\s*(?P<ano>\d{4})$"
)


def extrair_projeto_pai_de_titulo(prop: dict) -> dict:
    titulo = (
        prop.get("titulo")
        or prop.get("tituloProposicao")
        or prop.get("titulo_proposicao")
    )

    if not titulo:
        return {"sigla": None, "numero": None, "ano": None, "resumo": None}

    parte_pai = titulo.split("=>")[-1].strip()

    m = _RE_PROJETO_PAI.search(parte_pai)

    if not m:
        return {
            "sigla": None,
            "numero": None,
            "ano": None,
            "resumo": parte_pai,
        }

    sigla = m.group("sigla")
    numero = m.group("numero")
    ano = m.group("ano")

    return {
        "sigla": sigla,
        "numero": numero,
        "ano": ano,
        "resumo": parte_pai,
    }


# padrões para extrair id de URLs
_PATTERNS_ID = [
    re.compile(r"[?&](?:idProposicao|idproposicao|id)=(\d+)"),
    re.compile(r"/proposicoes/(\d+)"),
    re.compile(r"/(\d+)(?:/)?$"),
]


def _tentar_extrair_id_de_url(url: str) -> str | None:
    for pat in _PATTERNS_ID:
        m = pat.search(url)
        if m:
            return m.group(1)
    return None


def extrair_id_proposicao(prop: dict) -> str | None:
    candidatos = []

    val = prop.get("url")
    if isinstance(val, str) and val.startswith("http"):
        candidatos.append(val)

    for chave in ["urlInteiroTeor", "urlProposicao", "inteiroTeor", "linkInteiroTeor"]:
        v = prop.get(chave)
        if isinstance(v, str) and v.startswith("http"):
            candidatos.append(v)

    if not candidatos:
        for v in prop.values():
            if isinstance(v, str) and "http" in v:
                candidatos.append(v)

    for url in candidatos:
        _id = _tentar_extrair_id_de_url(url)
        if _id is not None:
            return _id

    return None


# ============================================
# MAIN
# ============================================
def main():
    todas_emendas = []

    # 1) Baixa e estrutura todas as emendas
    for codigo_tipo in TIPOS_EMENDA:
        tipo_slug = slugify(codigo_tipo)

        try:
            data_dict = baixar_emendas_por_tipo(codigo_tipo, ANO)

            # None = sem resultados (HTTP 500 tratado)
            if data_dict is None:
                continue

            proposicoes = extrair_proposicoes(data_dict)

            if not proposicoes:
                print(f"  Nenhuma proposição encontrada para tipo '{codigo_tipo}'.")
                continue

            for prop in proposicoes:
                projeto_pai = extrair_projeto_pai_de_titulo(prop)
                id_prop = extrair_id_proposicao(prop)

                todas_emendas.append(
                    {
                        "tipo_emenda": codigo_tipo,
                        "tipo_slug": tipo_slug,
                        "ano": ANO,
                        "id_proposicao": id_prop,
                        "projeto_pai": projeto_pai,
                        "dados": prop,
                    }
                )

        except HTTPError as e:
            status = e.response.status_code if e.response is not None else None
            print(f"\n  ERRO HTTP ao baixar tipo '{codigo_tipo}' (status {status}): {e}")
        except Exception as e:
            print(f"\n  ERRO inesperado ao baixar tipo '{codigo_tipo}': {e}")

    # 2) Salva JSON consolidado (backup)
    conteudo_final = {
        "ano": ANO,
        "total_emendas": len(todas_emendas),
        "tipos_emenda": TIPOS_EMENDA,
        "emendas": todas_emendas,
    }

    with open(JSON_PATH, "w", encoding="utf-8") as f_json:
        json.dump(conteudo_final, f_json, ensure_ascii=False, indent=2)

    print(f"\nArquivo único gerado: {JSON_PATH}")
    print(f"Total de emendas coletadas nesta execução: {len(todas_emendas)}")

    # 3) Insere no TinyDB apenas o que ainda não existe
    db = TinyDB(DB_PATH)

    existing_ids = {
        doc.get("id_proposicao")
        for doc in db
        if doc.get("id_proposicao") is not None
    }

    inseridos = 0
    ja_existiam = 0
    sem_id = 0
    novos_docs = []

    for emenda in todas_emendas:
        id_prop = emenda.get("id_proposicao")

        if not id_prop:
            sem_id += 1
            continue

        if id_prop in existing_ids:
            ja_existiam += 1
            continue

        existing_ids.add(id_prop)
        novos_docs.append(emenda)
        inseridos += 1

    if novos_docs:
        db.insert_multiple(novos_docs)

    print(f"\nNovas emendas inseridas: {inseridos}")
    print(f"Emendas que já existiam no banco: {ja_existiam}")
    print(f"Emendas sem id_proposicao (ignoradas): {sem_id}")
    print(f"Total de documentos no banco agora: {len(db)}")


if __name__ == "__main__":
    main()

