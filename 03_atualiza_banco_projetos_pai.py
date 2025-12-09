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
DB_DIR.mkdir(exist_ok=True)

EMENDAS_DB_PATH = DB_DIR / "emendas_tinydb.json"
PROJETOS_PAI_DB_PATH = DB_DIR / "projetos_pai_tinydb.json"

BASE_API = "https://dadosabertos.camara.leg.br/api/v2"
BASE_URL_PROPOSICAO = f"{BASE_API}/proposicoes/{{id_proposicao}}"
BASE_URL_PROPOSICAO_AUTORES = f"{BASE_API}/proposicoes/{{id_proposicao}}/autores"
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
def obter_proposicao(id_proposicao: str):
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
# 1b) Obter autores da proposição
# -------------------------------------------------------------------
def obter_autores(id_proposicao: str):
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


def baixar_inteiro_teor_texto(url_pdf: str):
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


def extrair_codteor_de_url(url: str):
    m = _RE_CODTEOR_URL.search(url)
    if m:
        return m.group(1)
    return None


def obter_codteor_de_proposicao(dados: dict):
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
# 4) Script principal: construir banco de proposicoes_pai
# -------------------------------------------------------------------
def main():
    # banco de emendas (origem dos ids de projetos pai)
    emendas_db = TinyDB(EMENDAS_DB_PATH)

    # banco de proposições pai (novo / incremental)
    projetos_db = TinyDB(PROJETOS_PAI_DB_PATH)

    # ids já existentes no banco de projetos pai (para ser incremental)
    existing_ids = {
        str(doc.get("id_proposicao"))
        for doc in projetos_db.all()
        if doc.get("id_proposicao") is not None
    }

    print(f"Projetos pai já existentes no banco: {len(existing_ids)}")

    # 1) coletar ids de projetos pai a partir do banco de emendas
    parent_ids = set()

    for doc in emendas_db.all():
        projeto_pai_id = doc.get("projeto_pai_id")

        # fallback: se não tiver projeto_pai_id, tenta dentro de projeto_pai.id
        if projeto_pai_id is None:
            projeto_pai = doc.get("projeto_pai")
            if isinstance(projeto_pai, dict):
                projeto_pai_id = projeto_pai.get("id")

        if projeto_pai_id is None:
            continue

        projeto_pai_id_str = str(projeto_pai_id)

        # >>> AQUI garantimos que só ids ainda não existentes serão processados
        if projeto_pai_id_str in existing_ids:
            continue

        parent_ids.add(projeto_pai_id_str)

    print(f"Total de ids de projetos pai novos encontrados: {len(parent_ids)}")

    # 2) para cada id de projeto pai novo, baixar dados + autores + inteiro teor e salvar no banco
    baixados_ok = 0
    falha_proposicao = 0
    sem_codteor = 0
    falha_inteiro = 0
    falha_autores = 0

    for idx, id_pai in enumerate(sorted(parent_ids), start=1):
        print(f"[{idx}/{len(parent_ids)}] Projeto pai id={id_pai}: baixando dados da proposição...")
        dados = obter_proposicao(id_pai)
        if dados is None:
            falha_proposicao += 1
            continue

        # autores
        print(f"    Baixando autores de {id_pai}...")
        autores = obter_autores(id_pai)
        if autores is None:
            falha_autores += 1

        # inteiro teor
        codteor = obter_codteor_de_proposicao(dados)
        inteiro_teor_info = None

        if codteor:
            url_pdf = BASE_URL_INTEIRO_TEOR.format(codteor=codteor)
            print(f"    Baixando Inteiro Teor (codteor={codteor})...")

            try:
                texto = baixar_inteiro_teor_texto(url_pdf)
            except Exception as e:
                print(f"    [ERRO geral] ao baixar Inteiro Teor (codteor={codteor}): {e}")
                falha_inteiro += 1
                texto = None

            if texto is not None:
                inteiro_teor_info = {
                    "codteor": codteor,
                    "url": url_pdf,
                    "texto": texto,
                }
            else:
                falha_inteiro += 1
        else:
            print("    Não foi possível encontrar codteor para essa proposição pai.")
            sem_codteor += 1

        # monta documento do projeto pai
        doc_projeto = {
            "id_proposicao": id_pai,
            "proposicao_detalhe": dados,
        }
        if autores is not None:
            doc_projeto["autores"] = autores
        if inteiro_teor_info is not None:
            doc_projeto["inteiroTeor"] = inteiro_teor_info

        projetos_db.insert(doc_projeto)
        existing_ids.add(id_pai)
        baixados_ok += 1

        time.sleep(0.1)

    print("----- RESUMO PROJETOS PAI -----")
    print(f"Novos projetos pai processados: {baixados_ok}")
    print(f"Falhas ao obter proposicao_detalhe (API principal): {falha_proposicao}")
    print(f"Falhas ao obter autores: {falha_autores}")
    print(f"Projetos pai sem codteor encontrado: {sem_codteor}")
    print(f"Falhas ao baixar/ler Inteiro Teor: {falha_inteiro}")
    print(f"Total de documentos no banco de projetos pai: {len(projetos_db)}")



if __name__ == "__main__":
    main()

