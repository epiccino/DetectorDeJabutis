import os
import json
from pathlib import Path
import re
import time  # para o sleep entre tentativas

import vertexai
from vertexai.generative_models import GenerativeModel
from tinydb import TinyDB


# ==============================
# CONFIGURAÇÃO VERTEX AI
# ==============================
# Você pode sobrescrever estes valores via variáveis de ambiente:
#   export VERTEX_PROJECT_ID="seu_projeto"
#   export VERTEX_LOCATION="us-central1"
#   export GOOGLE_APPLICATION_CREDENTIALS="/caminho/para/sua-chave.json"

PROJECT_ID = os.environ.get("VERTEX_PROJECT_ID", "jabuti-475918")
LOCATION = os.environ.get("VERTEX_LOCATION", "us-central1")
KEY_PATH = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS", "jabuti-475918-29897a6b511e.json")

_VERTEX_INITIALIZED = False
MODEL = None  # modelo global, reaproveitado

MAX_RETRIES = 3          # número máximo de tentativas por emenda
RETRY_SLEEP_SECONDS = 2  # pausa entre tentativas


def init_vertex_ai():
    """Inicializa o Vertex AI uma única vez usando as credenciais informadas.

    Mantém compatibilidade com execução local:
    - Se KEY_PATH existir, força GOOGLE_APPLICATION_CREDENTIALS para ele.
    - Se já foi inicializado, não faz nada.
    """
    global _VERTEX_INITIALIZED, MODEL

    if _VERTEX_INITIALIZED:
        return

    if KEY_PATH and os.path.exists(KEY_PATH):
        os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = KEY_PATH

    # Se não houver KEY_PATH válido, o cliente tentará usar o
    # provedor padrão de credenciais do Google (gcloud, etc.).
    vertexai.init(project=PROJECT_ID, location=LOCATION)

    # cria o modelo UMA única vez e reaproveita em todas as chamadas
    MODEL = GenerativeModel("gemini-2.5-flash")

    _VERTEX_INITIALIZED = True


# Caminhos dos bancos
CAMINHO_EMENDAS = Path("db/emendas_tinydb.json")
CAMINHO_PROJETOS_PAI = Path("db/projetos_pai_tinydb.json")
CAMINHO_ANALISES = Path("db/analises_gemini_jabutis_tinydb.json")  # banco TinyDB real de análises


def separar_emenda_e_justificativa(texto: str):
    """
    Separa automaticamente o texto da emenda (conteúdo normativo)
    da justificativa do autor. Retorna (texto_emenda, justificativa).

    Caso não encontre justificativa, retorna o texto inteiro como emenda
    e justificativa = "".
    """

    if not isinstance(texto, str):
        return "", ""

    padrao = r"""
        ^\s*                                # início da linha com espaços opcionais
        (JUSTIFICA(Ç|C)A(O|Õ)    |          # JUSTIFICAÇÃO, JUSTIFICACAO, JUSTIFICACAÕ
         JUSTIFICATIVA          )           # JUSTIFICATIVA
        [\s:]*$                             # pode terminar com espaços ou dois pontos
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

    Caso não encontre um marcador claro de justificativa, retorna o texto inteiro
    como projeto e justificativa = "".
    """

    if not isinstance(texto, str):
        return "", ""

    padrao = r"""
        ^\s*(
            EXPOSI(C|Ç)A(O|Õ)\s+DE\s+MOTIVOS? |  # EXPOSIÇÃO DE MOTIVOS
            MENSAGEM\s+N[ºO]\s*.*               |  # MENSAGEM Nº ...
            JUSTIFICA(Ç|C)A(O|Õ)               |  # JUSTIFICAÇÃO / JUSTIFICACAO
            JUSTIFICATIVA                         # JUSTIFICATIVA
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
    """
    Envia Projeto Pai + Emenda + Justificativa da Emenda + Justificativa do Projeto
    ao modelo Gemini hospedado no Vertex AI e retorna o parecer em formato JSON.

    A assinatura e o nome da função são mantidos para não quebrar nenhum fluxo
    que já utilize este script.
    """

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
       (Contexto: público-alvo, finalidade central, escopo jurídico e justificativa.)

    2. Emenda Parlamentar:
       "{texto_emenda_limpo}"
       (Análise: o que está sendo inserido ou alterado?)

    --- CRITÉRIOS DE TIPIFICAÇÃO (CATEGORIA) ---
    Se for um Jabuti, classifique como:
    - CORPO ESTRANHO: Tema sem relação com o objeto original.
    - PERVERSO: Altera de forma relevante a finalidade central, reduz a eficácia ou cria contradição importante.
    - OPORTUNISTA: Benefício restrito a grupo/lobby específico, sem nexo temático forte.
    Caso a emenda seja pertinente, use "N/A".

    --- MATRIZ DE CÁLCULO DE RISCO (REVISADA) ---

    ⚪ RISCO NULO (0)
    - A emenda é pertinente ao tema jurídico principal do projeto.
    - Mesmo com ajustes laterais, há coerência temática.

    🟢 RISCO BAIXO (10 a 30) — CASO MAIS FREQUENTE
    - Jabuti de impacto leve.
    - Benefício setorial pequeno ou ajuste técnico.
    - Matéria lateral ao projeto, mas sem consequência grave.
    - Use BAIXO sempre que o impacto potencial for limitado, mesmo havendo jabuti.

    🟡 RISCO MÉDIO (31 a 69)
    - Matéria estranha com impacto concreto, mas ainda controlado.
    - Oportunismo com efeitos práticos relevantes, porém não destrutivos.
    - Pode afetar grupos ou receitas, mas sem comprometer o núcleo do projeto.
    - Use MÉDIO quando o jabuti cria distorção perceptível, mas não chega a subverter o projeto.

    🔴 RISCO ALTO (70 a 100) — CASOS GRAVES
    Use ALTO quando houver, ao menos:
    - Subversão clara da finalidade do projeto OU
    - Criação de impacto orçamentário, ambiental, penal ou regulatório muito significativo
    E, adicionalmente, risco concreto de distorção séria se aprovado.

    Exemplos típicos:
    - Perverso que neutraliza o objetivo central do projeto.
    - Anistias amplas, perdões de dívida vultosos, flexibilização forte de normas ambientais/penais em projeto de outro tema.
    - Captura regulatória evidente em benefício de poucos, com forte impacto sobre políticas públicas.

    Se TODOS os aspectos forem moderados, prefira MÉDIO; se forem leves, BAIXO.

    --- SISTEMA DE PONTUAÇÃO NUMÉRICA (OBRIGATÓRIO) ---
    Antes de gerar o risco_quantitativo, atribua mentalmente (sem mostrar ao usuário):
    - Impacto orçamentário: 0 a 10
    - Impacto sobre a finalidade do projeto: 0 a 10
    - Potencial de distorção jurídica/social/ambiental: 0 a 10

    Some os três valores e multiplique por 3 para obter uma base de 0 a 90.
    Use como referência:
    - 0 = NULO (sempre que a emenda for pertinente).
    - 10 a 30 ≈ BAIXO.
    - 31 a 69 ≈ MÉDIO.
    - 70 a 90 ≈ ALTO.

    Você pode:
    - Aumentar ligeiramente a nota se algum critério estiver muito alto (9 ou 10) mesmo que outro seja moderado.
    - Usar 95–100 apenas para casos extremamente graves (captura regulatória ou sabotagem explícita da política pública).

    --- DIRETRIZES DE RACIOCÍNIO ---
    1. Pertinência: Se a emenda mantém vínculo razoável com o objeto jurídico, marque como PERTINENTE (risco NULO).
    2. Jabuti ≠ risco alto: A categoria (CORPO ESTRANHO, PERVERSO, OPORTUNISTA) é temática; o risco depende do impacto.
    3. Seja equilibrado: não banalize o ALTO RISCO, mas não hesite em usá-lo quando a distorção for realmente grave.
    4. Evite conclusões infladas sem base concreta; descreva o impacto de forma objetiva.

    --- FORMATO DE SAÍDA (JSON VÁLIDO) ---
    Responda estritamente um JSON válido (sem texto adicional):
    {{
        "parecer": "JABUTI" ou "PERTINENTE",
        "categoria_jabuti": "CORPO ESTRANHO", "PERVERSO", "OPORTUNISTA" ou "N/A",
        "titulo_materia": "Manchete jornalística curta e objetiva (ex: 'Emenda inclui regra ambiental em projeto de educação')",
        "explicacao_detalhada": "3 frases: (1) Contraste entre projeto e emenda; (2) Análise da justificativa; (3) Justificativa da nota de risco.",
        "risco_qualitativo": "ALTO", "MEDIO", "BAIXO" ou "NULO",
        "risco_quantitativo": (Inteiro de 0 a 100 conforme a matriz revisada)
    }}
    """
    
    # Garante que o Vertex AI foi inicializado (credenciais + projeto + região)
    init_vertex_ai()

    # Usa o MESMO modelo global criado em init_vertex_ai()
    global MODEL
    model = MODEL

    resposta = model.generate_content(prompt)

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
    """
    Envolve analisar_jabuti_gemini com tentativas de retry.
    Retorna o dict em caso de sucesso ou None se esgotar as tentativas.
    """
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
                f"\n[ERRO] Falha ao chamar o Gemini (Vertex AI) "
                f"ou interpretar a resposta. Tentativa {tentativa}/{MAX_RETRIES}."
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
    Usado para os bancos de EMENDAS e PROJETOS_PAI já existentes.
    """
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


def pegar_id_projeto_pai_da_emenda(emenda: dict) -> int | str | None:
    """
    No banco de emendas, o ID do projeto pai está em 'projeto_pai_id'.
    """
    valor = emenda.get("projeto_pai_id")
    if valor in (None, ""):
        return None
    return valor


def indexar_projetos_pai(lista_projetos: list[dict]) -> dict:
    """
    Cria um índice {id_proposicao: registro_projeto_pai}
    usando o campo 'id_proposicao' do banco projetos_pai.
    """
    indice = {}
    for proj in lista_projetos:
        if "id_proposicao" in proj and proj["id_proposicao"] not in (None, ""):
            chave = str(proj["id_proposicao"])
            indice[chave] = proj
    return indice


def main():
    # Garante que a pasta do banco de análises existe
    CAMINHO_ANALISES.parent.mkdir(parents=True, exist_ok=True)

    # 0. Abrir banco TinyDB REAL de análises
    db = TinyDB(CAMINHO_ANALISES)
    table = db.table("_default")

    analises_existentes = table.all()
    ids_ja_processados = {registro.get("id_emenda") for registro in analises_existentes if registro.get("id_emenda") is not None}

    print(f"[INFO] Análises já existentes no TinyDB: {len(analises_existentes)} registros.")
    print(f"[INFO] IDs de emenda já processados: {len(ids_ja_processados)}\n")

    # 1. Carregar bancos de emendas e projetos pai (JSON tipo TinyDB)
    emendas = carregar_tinydb_json(CAMINHO_EMENDAS)
    projetos_pai = carregar_tinydb_json(CAMINHO_PROJETOS_PAI)

    # 2. Indexar projetos pai por id_proposicao
    indice_projetos = indexar_projetos_pai(projetos_pai)

    print(f"Total de emendas carregadas: {len(emendas)}")
    print(f"Total de projetos_pai carregados: {len(projetos_pai)}\n")

    # 3. Varrer TODAS as emendas (sem intervalo fixo)
    for i, emenda in enumerate(emendas, start=1):
        id_emenda = emenda.get("id_proposicao")
        print("=" * 80)
        print(f"EMENDA #{i} - Id: {id_emenda}")

        # Pular se já foi processada (garantia de não duplicar)
        if id_emenda in ids_ja_processados:
            print("[INFO] Emenda já analisada anteriormente. Pulando.\n")
            continue

        # --- EMENDA ---
        texto_bruto_emenda = pegar_inteiro_teor_emenda(emenda)
        if not texto_bruto_emenda:
            print("\n[AVISO] Inteiro teor da emenda não encontrado ou vazio. Pulando esta emenda.\n")
            continue

        texto_emenda_limpo, justificativa_emenda = separar_emenda_e_justificativa(texto_bruto_emenda)

        # --- PROJETO PAI ---
        projeto_pai_id = pegar_id_projeto_pai_da_emenda(emenda)
        if projeto_pai_id is None:
            print("\n[AVISO] Campo 'projeto_pai_id' não encontrado ou vazio na emenda.\n")
            continue

        projeto_pai = indice_projetos.get(str(projeto_pai_id))
        if not projeto_pai:
            print(
                f"\n[AVISO] Projeto pai com id_proposicao '{projeto_pai_id}' "
                f"não encontrado no banco projetos_pai.\n"
            )
            continue

        inteiro_teor_projeto = pegar_inteiro_teor_projeto_pai(projeto_pai)
        if not inteiro_teor_projeto:
            print("\n[AVISO] Inteiro teor do projeto pai não encontrado ou vazio.\n")
            continue

        texto_projeto_limpo, justificativa_projeto = separar_projeto_e_justificativa(inteiro_teor_projeto)

        # --- ANÁLISE GEMINI (via Vertex AI) COM RETENTATIVAS ---
        resultado = analisar_jabuti_com_retentativas(
            texto_referencia=texto_projeto_limpo,
            texto_emenda_limpo=texto_emenda_limpo,
            justificativa_emenda=justificativa_emenda,
            justificativa_projeto=justificativa_projeto,
        )

        if resultado is None:
            # Já logamos dentro de analisar_jabuti_com_retentativas; só pular esta emenda.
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

        # Inserir diretamente no TinyDB (sem recriar JSON)
        table.insert(registro)
        ids_ja_processados.add(id_emenda)

        print("\n=== PARECER GEMINI ===")
        print(json.dumps(resultado, indent=4, ensure_ascii=False))
        print(f"[OK] Registro salvo no TinyDB para emenda {id_emenda}\n")

    print("\n[INFO] Processamento concluído para todas as emendas.\n")


if __name__ == "__main__":
    main()
