import os
import json
from pathlib import Path
import re
import time
import argparse

import vertexai
from vertexai.generative_models import GenerativeModel
from tinydb import TinyDB

# ==============================
# CONFIGURAÇÃO VERTEX AI
# ==============================
PROJECT_ID = os.environ.get("VERTEX_PROJECT_ID", "jabuti-475918")
LOCATION = os.environ.get("VERTEX_LOCATION", "us-central1")
KEY_PATH = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS", "jabuti-475918-29897a6b511e.json")

_VERTEX_INITIALIZED = False
MODEL = None  # modelo global, reaproveitado

MAX_RETRIES = 3
RETRY_SLEEP_SECONDS = 2

# Caminhos dos bancos
CAMINHO_EMENDAS = Path("db/emendas_tinydb.json")
CAMINHO_PROJETOS_PAI = Path("db/projetos_pai_tinydb.json")
CAMINHO_ANALISES_PRINCIPAL = Path("db/analises_gemini_jabutis_tinydb.json")  # só leitura


# ==============================
# FUNÇÕES AUXILIARES
# ==============================
def init_vertex_ai():
    """Inicializa o Vertex AI uma única vez."""
    global _VERTEX_INITIALIZED, MODEL

    if _VERTEX_INITIALIZED:
        return

    if KEY_PATH and os.path.exists(KEY_PATH):
        os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = KEY_PATH

    vertexai.init(project=PROJECT_ID, location=LOCATION)
    MODEL = GenerativeModel("gemini-2.5-flash")

    _VERTEX_INITIALIZED = True


def separar_emenda_e_justificativa(texto: str):
    """
    Separa automaticamente o texto da emenda (conteúdo normativo)
    da justificativa do autor. Retorna (texto_emenda, justificativa).
    """
    if not isinstance(texto, str):
        return "", ""

    padrao = r"""
        ^\s*
        (JUSTIFICA(Ç|C)A(O|Õ) | JUSTIFICATIVA)
        [\s:]*$
    """

    partes = re.split(
        padrao,
        texto,
        maxsplit=1,
        flags=re.IGNORECASE | re.MULTILINE | re.VERBOSE
    )

    if len(partes) <= 1:
        return texto.strip(), ""

    texto_emenda = partes[0].strip()
    texto_justificativa = partes[-1].strip()

    return texto_emenda, texto_justificativa


def separar_projeto_e_justificativa(texto: str):
    """
    Separa o texto do projeto original da sua justificativa / exposição de motivos.
    Retorna (texto_projeto, justificativa_projeto).
    """
    if not isinstance(texto, str):
        return "", ""

    padrao = r"""
        ^\s*(
            EXPOSI(C|Ç)A(O|Õ)\s+DE\s+MOTIVOS? |
            MENSAGEM\s+N[ºO]\s*.*             |
            JUSTIFICA(Ç|C)A(O|Õ)             |
            JUSTIFICATIVA
        )[\s:]*$
    """

    partes = re.split(
        padrao,
        texto,
        maxsplit=1,
        flags=re.IGNORECASE | re.MULTILINE | re.VERBOSE
    )

    if len(partes) <= 1:
        return texto.strip(), ""

    texto_projeto = partes[0].strip()
    texto_justificativa = partes[-1].strip()

    return texto_projeto, texto_justificativa


def analisar_jabuti_gemini(
    texto_referencia: str,
    texto_emenda_limpo: str,
    justificativa_emenda: str,
    justificativa_projeto: str
) -> dict:
    """Chama o Gemini no Vertex AI e retorna o JSON de análise."""

    prompt = f"""
    Você é um consultor legislativo técnico, equilibrado e criterioso, especializado em auditoria de emendas parlamentares.
    Sua função é identificar jabutis e avaliar o risco real que representam, SEM ALARMISMO, mas sem suavizar casos realmente graves.

    IMPORTANTE:
    - A classificação de ALTO RISCO é menos comum, mas deve ser usada SEM HESITAÇÃO sempre que os critérios de gravidade forem atendidos.
    - Se estiver em dúvida entre duas categorias de risco, escolha a mais baixa, EXCETO quando houver um critério claramente muito grave (9 ou 10 em 10).
    - "Jabuti" não implica automaticamente risco elevado; muitos jabutis são de baixo impacto.
    - Perverso = subversão temática, mas o grau de risco depende do impacto concreto.
    - Não presuma má-fé ou dolo, mas leve a sério efeitos orçamentários, ambientais, penais e de captura regulatória.

    --- DADOS DA ANÁLISE ---
    1. Projeto Original (Texto Normativo):
       "{texto_referencia}"

    2. Justificativa do Projeto Original:
       "{justificativa_projeto}"

    3. Emenda Parlamentar:
       "{texto_emenda_limpo}"

    4. Justificativa do Autor da Emenda:
       "{justificativa_emenda}"

    --- CRITÉRIOS DE TIPIFICAÇÃO (CATEGORIA) ---
    Se for um Jabuti, classifique como:
    - CORPO ESTRANHO
    - PERVERSO
    - OPORTUNISTA
    Caso a emenda seja pertinente, use "N/A".

    --- MATRIZ DE CÁLCULO DE RISCO (REVISADA) ---

    ⚪ RISCO NULO (0)
    🟢 RISCO BAIXO (10 a 30)
    🟡 RISCO MÉDIO (31 a 69)
    🔴 RISCO ALTO (70 a 100)

    Atribua mentalmente:
    - Impacto orçamentário: 0 a 10
    - Impacto sobre a finalidade do projeto: 0 a 10
    - Potencial de distorção jurídica/social/ambiental: 0 a 10

    Some, multiplique por 3 (0 a 90) e ajuste levemente se necessário. Use 95–100 apenas para casos extremamente graves.

    --- FORMATO DE SAÍDA (JSON VÁLIDO) ---
    Responda estritamente um JSON válido:
    {{
        "parecer": "JABUTI" ou "PERTINENTE",
        "categoria_jabuti": "CORPO ESTRANHO", "PERVERSO", "OPORTUNISTA" ou "N/A",
        "titulo_materia": "Manchete jornalística curta e objetiva",
        "explicacao_detalhada": "3 frases...",
        "risco_qualitativo": "ALTO", "MEDIO", "BAIXO" ou "NULO",
        "risco_quantitativo": (inteiro de 0 a 100)
    }}
    """

    init_vertex_ai()
    global MODEL
    resposta = MODEL.generate_content(prompt)
    texto = resposta.text.strip()

    try:
        resultado_json = json.loads(texto)
    except json.JSONDecodeError:
        inicio = texto.find("{")
        fim = texto.rfind("}") + 1
        reparado = texto[inicio:fim]
        resultado_json = json.loads(reparado)

    return resultado_json


def analisar_jabuti_com_retentativas(
    texto_referencia: str,
    texto_emenda_limpo: str,
    justificativa_emenda: str,
    justificativa_projeto: str
) -> dict | None:
    """Wrapper com retentativas."""
    for tentativa in range(1, MAX_RETRIES + 1):
        try:
            return analisar_jabuti_gemini(
                texto_referencia=texto_referencia,
                texto_emenda_limpo=texto_emenda_limpo,
                justificativa_emenda=justificativa_emenda,
                justificativa_projeto=justificativa_projeto,
            )
        except Exception as e:
            print(
                f"\n[ERRO] Falha ao chamar o Gemini/Vertex. "
                f"Tentativa {tentativa}/{MAX_RETRIES}."
            )
            print("Detalhes do erro:")
            print(repr(e))

            if tentativa < MAX_RETRIES:
                print(f"[INFO] Aguardando {RETRY_SLEEP_SECONDS}s antes de tentar novamente...\n")
                time.sleep(RETRY_SLEEP_SECONDS)
            else:
                print("[AVISO] Número máximo de tentativas atingido. Pulando esta emenda.\n")
                return None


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


def pegar_inteiro_teor_emenda(emenda: dict) -> str | None:
    try:
        return emenda["inteiroTeor"]["texto"]
    except (KeyError, TypeError):
        return None


def pegar_inteiro_teor_projeto_pai(projeto: dict) -> str | None:
    try:
        return projeto["inteiroTeor"]["texto"]
    except (KeyError, TypeError):
        return None


def pegar_id_projeto_pai_da_emenda(emenda: dict):
    """ID do projeto pai na emenda."""
    valor = emenda.get("projeto_pai_id")
    if valor in (None, ""):
        return None
    return valor


def indexar_projetos_pai(lista_projetos: list[dict]) -> dict:
    """Cria índice {id_proposicao: registro_projeto_pai}."""
    indice = {}
    for proj in lista_projetos:
        if "id_proposicao" in proj and proj["id_proposicao"] not in (None, ""):
            chave = str(proj["id_proposicao"])
            indice[chave] = proj
    return indice


def parse_args():
    """
    Parâmetros para sharding entre workers:

    --worker-id   : índice deste worker (0, 1, 2, ...)
    --num-workers : número total de workers em paralelo
    """
    parser = argparse.ArgumentParser(
        description="Analisador de emendas com Gemini / Vertex AI (multi-worker)."
    )
    parser.add_argument(
        "--worker-id",
        type=int,
        default=0,
        help="Índice deste worker (0-based). Ex: 0, 1, 2..."
    )
    parser.add_argument(
        "--num-workers",
        type=int,
        default=1,
        help="Número total de workers rodando em paralelo. Ex: 3"
    )
    args = parser.parse_args()

    if args.num_workers < 1:
        raise ValueError("num-workers deve ser >= 1")
    if not (0 <= args.worker_id < args.num_workers):
        raise ValueError("worker-id deve estar no intervalo [0, num-workers-1]")

    return args.worker_id, args.num_workers


# ==============================
# MAIN
# ==============================
def main():
    worker_id, num_workers = parse_args()
    print(f"[INFO] Iniciando worker {worker_id}/{num_workers - 1} (num_workers={num_workers})\n")

    # Caminho do banco ESPECÍFICO deste worker
    CAMINHO_ANALISES_WORKER = Path(f"db/analises_gemini_worker_{worker_id}.json")
    CAMINHO_ANALISES_WORKER.parent.mkdir(parents=True, exist_ok=True)

    # 0. Carregar IDs já processados no banco principal (apenas leitura)
    analises_principais = carregar_tinydb_json(CAMINHO_ANALISES_PRINCIPAL)
    ids_principal = {
        registro.get("id_emenda")
        for registro in analises_principais
        if registro.get("id_emenda") is not None
    }

    print(f"[INFO] Banco principal: {len(analises_principais)} análises.")
    print(f"[INFO] IDs já presentes no banco principal: {len(ids_principal)}")

    # 1. Abrir banco TinyDB do worker (leitura + escrita)
    db_worker = TinyDB(CAMINHO_ANALISES_WORKER)
    table_worker = db_worker.table("_default")

    analises_worker_existentes = table_worker.all()
    ids_worker = {
        registro.get("id_emenda")
        for registro in analises_worker_existentes
        if registro.get("id_emenda") is not None
    }

    print(f"[INFO] Banco do worker {worker_id}: {len(analises_worker_existentes)} análises.")
    print(f"[INFO] IDs já presentes no banco do worker: {len(ids_worker)}\n")

    ids_ja_processados = ids_principal | ids_worker

    # 2. Carregar bancos de emendas e projetos pai (JSON tipo TinyDB)
    emendas = carregar_tinydb_json(CAMINHO_EMENDAS)
    projetos_pai = carregar_tinydb_json(CAMINHO_PROJETOS_PAI)

    # 3. Indexar projetos pai
    indice_projetos = indexar_projetos_pai(projetos_pai)

    print(f"Total de emendas carregadas: {len(emendas)}")
    print(f"Total de projetos_pai carregados: {len(projetos_pai)}\n")

    # 4. Loop principal com sharding por índice
    for idx, emenda in enumerate(emendas):
        # shard: este worker só pega índices onde idx % num_workers == worker_id
        if (idx % num_workers) != worker_id:
            continue

        i = idx + 1
        id_emenda = emenda.get("id_proposicao")

        print("=" * 80)
        print(f"[WORKER {worker_id}] EMENDA #{i} - Id: {id_emenda}")

        # Pular se já estiver no banco principal OU no banco deste worker
        if id_emenda in ids_ja_processados:
            print("[INFO] Emenda já analisada em algum banco. Pulando.\n")
            continue

        # ----------------------------------------------
        # EMENDA
        # ----------------------------------------------
        texto_bruto_emenda = pegar_inteiro_teor_emenda(emenda)
        if not texto_bruto_emenda:
            print("\n[AVISO] Inteiro teor da emenda não encontrado ou vazio. Pulando.\n")
            continue

        texto_emenda_limpo, justificativa_emenda = separar_emenda_e_justificativa(texto_bruto_emenda)

        # ----------------------------------------------
        # PROJETO PAI
        # ----------------------------------------------
        projeto_pai_id = pegar_id_projeto_pai_da_emenda(emenda)
        if projeto_pai_id is None:
            print("\n[AVISO] 'projeto_pai_id' não encontrado ou vazio na emenda. Pulando.\n")
            continue

        projeto_pai = indice_projetos.get(str(projeto_pai_id))
        if not projeto_pai:
            print(
                f"\n[AVISO] Projeto pai com id_proposicao '{projeto_pai_id}' "
                f"não encontrado no banco projetos_pai. Pulando.\n"
            )
            continue

        inteiro_teor_projeto = pegar_inteiro_teor_projeto_pai(projeto_pai)
        if not inteiro_teor_projeto:
            print("\n[AVISO] Inteiro teor do projeto pai não encontrado ou vazio. Pulando.\n")
            continue

        texto_projeto_limpo, justificativa_projeto = separar_projeto_e_justificativa(inteiro_teor_projeto)

        # ----------------------------------------------
        # ANÁLISE GEMINI (com retries)
        # ----------------------------------------------
        resultado = analisar_jabuti_com_retentativas(
            texto_referencia=texto_projeto_limpo,
            texto_emenda_limpo=texto_emenda_limpo,
            justificativa_emenda=justificativa_emenda,
            justificativa_projeto=justificativa_projeto,
        )

        if resultado is None:
            continue

        registro = {
            "id_emenda": id_emenda,
            "id_projeto_pai": projeto_pai_id,
            "resultado_gemini": resultado,
            "texto_emenda_limpo": texto_emenda_limpo,
            "justificativa_emenda": justificativa_emenda,
            "texto_projeto_limpo": texto_projeto_limpo,
            "justificativa_projeto": justificativa_projeto,
        }

        table_worker.insert(registro)
        ids_ja_processados.add(id_emenda)

        print("\n=== PARECER GEMINI ===")
        print(json.dumps(resultado, indent=4, ensure_ascii=False))
        print(f"[OK] [WORKER {worker_id}] Registro salvo no TinyDB do worker para emenda {id_emenda}\n")

    print(f"\n[INFO] Worker {worker_id} concluiu o processamento de suas emendas.\n")


if __name__ == "__main__":
    main()

