import time
import re
from io import BytesIO
from pathlib import Path
from collections import Counter

import requests
from tinydb import TinyDB
from PyPDF2 import PdfReader
from PyPDF2.errors import PdfReadError


# -------------------------------------------------------------------
# Caminhos / URLs base
# -------------------------------------------------------------------
DB_DIR = Path("db")
DB_PATH = DB_DIR / "emendas_tinydb.json"

BASE_API = "https://dadosabertos.camara.leg.br/api/v2"
BASE_URL_PROPOSICAO = f"{BASE_API}/proposicoes/{{id_proposicao}}"
BASE_URL_PROPOSICAO_LISTA = f"{BASE_API}/proposicoes"
BASE_URL_PROPOSICAO_AUTORES = f"{BASE_API}/proposicoes/{{id_proposicao}}/autores"  # NOVO
BASE_URL_INTEIRO_TEOR = (
    "https://www.camara.leg.br/proposicoesWeb/prop_mostrarintegra?codteor={codteor}"
)

HEADERS_API = {
    "Accept": "application/json",
    "User-Agent": "DetectorJabutis/0.1 (contato-exemplo@seudominio.org)",
}

HEADERS_PDF = {
    "User-Agent": "DetectorJabutis/0.1 (contato-exemplo@seudominio.org)",
}


# -------------------------------------------------------------------
# 1) Obter detalhes da proposição (API dados abertos)
# -------------------------------------------------------------------
def obter_proposicao(id_proposicao: str) -> dict | None:
    """
    Chama a API de dados abertos da Câmara para uma proposição específica
    e retorna o JSON de 'dados' (se der certo), ou None em caso de erro.
    """
    url = BASE_URL_PROPOSICAO.format(id_proposicao=id_proposicao)
    resp = requests.get(url, headers=HEADERS_API)

    if resp.status_code != 200:
        print(f"  [ERRO {resp.status_code}] ao baixar proposicao {id_proposicao} ({url})")
        return None

    try:
        payload = resp.json()
    except Exception as e:
        print(f"  [ERRO json] ao parsear resposta de {id_proposicao}: {e}")
        return None

    dados = payload.get("dados")
    if dados is None:
        print(f"  [AVISO] resposta sem campo 'dados' para {id_proposicao}")
    return dados


# -------------------------------------------------------------------
# 1b) Obter autores da proposição (API dados abertos)  # NOVO
# -------------------------------------------------------------------
def obter_autores(id_proposicao: str) -> list | None:
    """
    Chama a API /proposicoes/{id}/autores e retorna a lista em 'dados',
    ou None em caso de erro.
    """
    url = BASE_URL_PROPOSICAO_AUTORES.format(id_proposicao=id_proposicao)
    resp = requests.get(url, headers=HEADERS_API)

    if resp.status_code != 200:
        print(f"  [ERRO {resp.status_code}] ao baixar autores de {id_proposicao} ({url})")
        return None

    try:
        payload = resp.json()
    except Exception as e:
        print(f"  [ERRO json] ao parsear autores de {id_proposicao}: {e}")
        return None

    dados = payload.get("dados")
    if dados is None:
        print(f"  [AVISO] resposta de autores sem campo 'dados' para {id_proposicao}")
    return dados


# -------------------------------------------------------------------
# 2) Inteiro Teor: extrair texto de PDF
# -------------------------------------------------------------------
def extrair_texto_pdf_bytes(pdf_bytes: bytes) -> str:
    """
    Extrai o texto do PDF página a página e remove, de forma razoavelmente
    inteligente, cabeçalhos e rodapés que se repetem.
    """
    reader = PdfReader(BytesIO(pdf_bytes))
    paginas_linhas: list[list[str]] = []

    for page in reader.pages:
        raw = page.extract_text() or ""
        linhas = [l.strip() for l in raw.splitlines() if l.strip()]
        paginas_linhas.append(linhas)

    freq = Counter()
    for linhas in paginas_linhas:
        for linha in set(linhas):
            freq[linha] += 1

    padroes_substring = [
        "Assinado eletronicamente pelo(a)",
        "Para verificar as assinaturas, acesse",
        "infoleg-autenticidade-assinatura.camara.leg.br",
        "CÂMARA DOS DEPUTADOS",
        "Infoleg - Autenticador",
        "Deputado Federal",
    ]

    num_paginas = len(paginas_linhas)

    def eh_header_ou_footer(linha: str) -> bool:
        if any(substr in linha for substr in padroes_substring):
            return True
        if freq[linha] >= 2 and num_paginas > 1:
            return True
        return False

    paginas_texto_limpo: list[str] = []

    for linhas in paginas_linhas:
        linhas_filtradas = []
        for linha in linhas:
            if eh_header_ou_footer(linha):
                continue
            linhas_filtradas.append(linha)
        paginas_texto_limpo.append("\n".join(linhas_filtradas))

    return "\n\n".join(paginas_texto_limpo).strip()


def baixar_inteiro_teor_texto(url_pdf: str) -> str | None:
    """
    Baixa o arquivo apontado por urlInteiroTeor (normalmente PDF)
    e retorna o texto extraído, já sem cabeçalho/rodapé.

    Se o conteúdo não for PDF ou der erro de leitura, retorna None.
    """
    resp = requests.get(url_pdf, headers=HEADERS_PDF)
    resp.raise_for_status()

    content_type = resp.headers.get("Content-Type", "").lower()
    if "pdf" not in content_type:
        print(f"  Conteúdo não é PDF (Content-Type={content_type}) em {url_pdf}")
        return None

    pdf_bytes = resp.content

    try:
        texto = extrair_texto_pdf_bytes(pdf_bytes)
    except PdfReadError as e:
        print(f"  Erro PdfReadError ao ler PDF em {url_pdf}: {e}")
        return None

    return texto or ""


# -------------------------------------------------------------------
# 3) Extração do codteor a partir de proposicao_detalhe
# -------------------------------------------------------------------
_RE_CODTEOR_URL = re.compile(r"[?&]codteor=(\d+)")


def extrair_codteor_de_url(url: str) -> str | None:
    m = _RE_CODTEOR_URL.search(url)
    if m:
        return m.group(1)
    return None


def obter_codteor_de_proposicao(dados: dict) -> str | None:
    """
    A partir do dict 'proposicao_detalhe' retornado pela API da Câmara,
    tenta extrair o codteor a partir de urlInteiroTeor ou URLs correlatas.
    """
    if not isinstance(dados, dict):
        return None

    for chave in ["urlInteiroTeor", "urlInteiroTeorOutrosFormatos", "inteiroTeor"]:
        url = dados.get(chave)
        if isinstance(url, str) and "codteor=" in url:
            cod = extrair_codteor_de_url(url)
            if cod:
                return cod

    for v in dados.values():
        if isinstance(v, str) and "codteor=" in v:
            cod = extrair_codteor_de_url(v)
            if cod:
                return cod

    return None


# -------------------------------------------------------------------
# 4) Id do projeto pai usando campos já existentes em projeto_pai
# -------------------------------------------------------------------
def buscar_id_proposicao(sigla: str, numero: int, ano: int) -> int | None:
    """
    Usa a API de dados abertos pra encontrar o id da proposição pai.
    """
    params = {
        "siglaTipo": sigla,
        "numero": numero,
        "ano": ano,
        "ordem": "ASC",
        "ordenarPor": "id",
    }
    resp = requests.get(BASE_URL_PROPOSICAO_LISTA, params=params, headers=HEADERS_API)
    resp.raise_for_status()
    payload = resp.json()
    dados = payload.get("dados", [])
    if not dados:
        return None
    return dados[0]["id"]


def obter_id_projeto_pai_para_doc(doc: dict) -> int | None:
    """
    Usa o campo 'projeto_pai' já presente no documento:

    "projeto_pai": {
        "sigla":  "PL",
        "numero": "1953",
        "ano":    "2024",
        "resumo": "PL 1953/2024"
    }

    para buscar o id do projeto pai na API.
    """
    projeto_pai = doc.get("projeto_pai")
    if not isinstance(projeto_pai, dict):
        return None

    sigla = projeto_pai.get("sigla")
    numero = projeto_pai.get("numero")
    ano = projeto_pai.get("ano")

    if not (sigla and numero and ano):
        return None

    try:
        numero_int = int(numero)
        ano_int = int(ano)
    except (TypeError, ValueError):
        return None

    return buscar_id_proposicao(sigla, numero_int, ano_int)


# -------------------------------------------------------------------
# 5) Script principal: varrer banco, obter proposicao, autores,
#    projeto pai e inteiro teor
# -------------------------------------------------------------------
def main():
    db = TinyDB(DB_PATH)

    total_docs = len(db)
    processados = 0

    # stats proposicao_detalhe
    ja_tinham_detalhe = 0
    sem_id_prop = 0
    detalhes_baixados = 0
    erros_detalhe = 0

    # stats autores (NOVO)
    ja_tinham_autores = 0
    autores_atualizados = 0
    erros_autores = 0

    # stats projeto pai
    ja_tinham_projeto_pai_id = 0
    projeto_pai_id_atualizados = 0
    projeto_pai_sem_campos = 0
    projeto_pai_erros_api = 0

    # stats inteiroTeor
    ja_tinham_inteiro = 0
    sem_codteor = 0
    inteiros_atualizados = 0
    inteiros_falha = 0

    for doc in db:
        processados += 1
        doc_id = doc.doc_id

        id_prop = doc.get("id_proposicao")
        if not id_prop:
            sem_id_prop += 1
            continue

        # ---------------------------------------------------------
        # 1) garantir que proposicao_detalhe exista
        # ---------------------------------------------------------
        detalhe = doc.get("proposicao_detalhe")

        if detalhe is not None:
            ja_tinham_detalhe += 1
        else:
            print(f"[{processados}/{total_docs}] Baixando detalhes da proposicao {id_prop} (doc_id={doc_id})...")
            detalhe = obter_proposicao(str(id_prop))
            if detalhe is None:
                erros_detalhe += 1
            else:
                db.update({"proposicao_detalhe": detalhe}, doc_ids=[doc_id])
                detalhes_baixados += 1

            time.sleep(0.1)

        # ---------------------------------------------------------
        # 2) garantir que autores existam (NOVO)
        # ---------------------------------------------------------
        if "autores" in doc and doc["autores"] is not None:
            ja_tinham_autores += 1
        else:
            print(f"    Baixando autores da proposicao {id_prop}...")
            autores = obter_autores(str(id_prop))
            if autores is None:
                erros_autores += 1
            else:
                db.update({"autores": autores}, doc_ids=[doc_id])
                autores_atualizados += 1

            time.sleep(0.05)

        # ---------------------------------------------------------
        # 3) garantir que projeto_pai_id exista (usando projeto_pai.*)
        # ---------------------------------------------------------
        if "projeto_pai_id" in doc and doc["projeto_pai_id"] is not None:
            ja_tinham_projeto_pai_id += 1
        else:
            try:
                projeto_pai_id = obter_id_projeto_pai_para_doc(doc)
            except Exception as e:
                print(f"    [ERRO projeto pai] doc_id={doc_id}: {e}")
                projeto_pai_erros_api += 1
                projeto_pai_id = None

            if projeto_pai_id is None:
                projeto_pai_sem_campos += 1
            else:
                updates = {"projeto_pai_id": projeto_pai_id}
                projeto_pai = doc.get("projeto_pai")
                if isinstance(projeto_pai, dict):
                    projeto_pai = {**projeto_pai, "id": projeto_pai_id}
                    updates["projeto_pai"] = projeto_pai

                db.update(updates, doc_ids=[doc_id])
                projeto_pai_id_atualizados += 1

            time.sleep(0.05)

        # ---------------------------------------------------------
        # 4) garantir que inteiroTeor exista
        # ---------------------------------------------------------
        if "inteiroTeor" in doc and doc["inteiroTeor"] is not None:
            ja_tinham_inteiro += 1
            continue

        detalhe_atual = detalhe if detalhe is not None else doc.get("proposicao_detalhe")
        if detalhe_atual is None:
            inteiros_falha += 1
            continue

        codteor = obter_codteor_de_proposicao(detalhe_atual)
        if not codteor:
            sem_codteor += 1
            continue

        url_pdf = BASE_URL_INTEIRO_TEOR.format(codteor=codteor)
        print(f"    Baixando Inteiro Teor (codteor={codteor})...")

        try:
            texto = baixar_inteiro_teor_texto(url_pdf)
        except Exception as e:
            print(f"    [ERRO geral] ao baixar Inteiro Teor (codteor={codteor}): {e}")
            inteiros_falha += 1
            continue

        if texto is None:
            inteiros_falha += 1
            continue

        inteiro_teor_info = {
            "codteor": codteor,
            "url": url_pdf,
            "texto": texto,
        }

        db.update({"inteiroTeor": inteiro_teor_info}, doc_ids=[doc_id])
        inteiros_atualizados += 1

        time.sleep(0.1)

    print("----- RESUMO GERAL -----")
    print(f"Total de documentos no banco: {total_docs}")
    print(f"Processados no loop: {processados}")
    print()
    print("Proposicao_detalhe:")
    print(f"  Já existia: {ja_tinham_detalhe}")
    print(f"  Baixados agora: {detalhes_baixados}")
    print(f"  Sem id_proposicao (ignorados): {sem_id_prop}")
    print(f"  Erros ao baixar/parsear proposicao_detalhe: {erros_detalhe}")
    print()
    print("Autores:")
    print(f"  Já tinham autores: {ja_tinham_autores}")
    print(f"  Atualizados agora: {autores_atualizados}")
    print(f"  Erros ao obter autores: {erros_autores}")
    print()
    print("Projeto pai (id do PL/PEC principal):")
    print(f"  Já tinham projeto_pai_id: {ja_tinham_projeto_pai_id}")
    print(f"  Atualizados agora (projeto_pai_id): {projeto_pai_id_atualizados}")
    print(f"  Sem campos sigla/numero/ano ou sem resultado: {projeto_pai_sem_campos}")
    print(f"  Erros na API de busca do projeto pai: {projeto_pai_erros_api}")
    print()
    print("Inteiro Teor:")
    print(f"  Já existia: {ja_tinham_inteiro}")
    print(f"  Atualizados agora: {inteiros_atualizados}")
    print(f"  Sem codteor (não foi possível montar URL): {sem_codteor}")
    print(f"  Falhas ao obter Inteiro Teor (não-PDF / erro leitura / outros): {inteiros_falha}")


if __name__ == "__main__":
    main()

