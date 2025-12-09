import json
import networkx as nx
from pathlib import Path

# caminhos dos bancos
CAMINHO_EMENDAS = Path("../db/emendas_tinydb.json")
CAMINHO_PROJETOS = Path("../db/projetos_pai_tinydb.json")
SAIDA_GEXF = Path("data/grafo_emendas_projetos.gexf")

def normalizar_registros(raw):
    """
    Converte a estrutura do TinyDB (ou similar) em uma lista de registros.

    Suporta:
    - lista de dicts: retorna como está
    - dict com chave '_default': usa os values desse dict interno
    - dict genérico: usa os values
    """
    # se já for lista, ok
    if isinstance(raw, list):
        return raw

    # se for dict, tentar entender estrutura
    if isinstance(raw, dict):
        # caso típico do TinyDB
        if "_default" in raw and isinstance(raw["_default"], dict):
            return list(raw["_default"].values())
        # fallback: pega todos os values
        return list(raw.values())

    # se cair aqui é algo inesperado
    raise TypeError(f"Estrutura de JSON não suportada: {type(raw)}")

def carregar_json(caminho):
    with open(caminho, "r", encoding="utf-8") as f:
        return json.load(f)

def pegar_id_proposicao(obj):
    """
    Tenta pegar o campo id_proposição (com acento) ou id_proposicao (sem acento).
    """
    return (
        obj.get("id_proposição")
        or obj.get("id_proposicao")
        or obj.get("idProposicao")
    )

def pegar_projeto_pai_id(obj):
    """
    Tenta pegar o campo projeto_pai_id com variações comuns.
    """
    return (
        obj.get("projeto_pai_id")
        or obj.get("id_projeto_pai")
        or obj.get("idProposicaoPrincipal")
    )

def indexar_projetos(projetos):
    """
    Indexa projetos por id_proposição.
    """
    idx = {}
    for p in projetos:
        pid = pegar_id_proposicao(p)
        if pid is None:
            continue
        pid = str(pid)
        idx[pid] = p
    return idx

def limpar_resumo(resumo):
    """
    Trata valores 'vazios' como '/', '-' ou string em branco.
    Retorna None se for algo inútil.
    """
    if resumo is None:
        return None
    if not isinstance(resumo, str):
        resumo = str(resumo)
    resumo = resumo.strip()
    if resumo in ("", "/", "-"):
        return None
    return resumo

def construir_grafo_por_ids(emendas, projetos):
    G = nx.DiGraph()

    # 1) Indexar projetos por id_proposição
    idx_projetos = indexar_projetos(projetos)

    # 2) Criar nós de projetos (a partir do banco de projetos_pai)
    for pid, p in idx_projetos.items():
        node_id = f"proj_{pid}"

        # tentar usar resumo, mas limpando valores inúteis
        resumo_raw = p.get("resumo")
        resumo_limpo = limpar_resumo(resumo_raw)

        # montar sigla/numero/ano
        sigla = p.get("siglaTipo") or p.get("sigla") or ""
        numero = p.get("numero") or p.get("numeroProposicao") or ""
        ano = p.get("ano") or p.get("anoProposicao") or ""
        rotulo_base = f"{sigla} {numero}/{ano}".strip()

        # escolher label final
        if resumo_limpo:
            label = resumo_limpo
        elif rotulo_base not in ("", "/"):
            label = rotulo_base
        else:
            label = f"Projeto {pid}"

        ementa = p.get("ementa") or p.get("ementa_teor") or ""
        tipo_proposicao = p.get("tipo_proposicao") or sigla or "projeto"

        G.add_node(
            node_id,
            tipo="projeto",
            id_proposicao=pid,
            label=label,
            sigla=sigla,
            numero=str(numero),
            ano=str(ano),
            tipo_proposicao=tipo_proposicao,
            ementa=ementa[:500],
        )

    emendas_sem_pai = 0
    total_emendas = 0

    # 3) Criar nós de emendas e arestas emenda -> projeto_pai
    for e in emendas:
        total_emendas += 1

        emenda_id = pegar_id_proposicao(e)
        if emenda_id is None:
            # se não tiver id_proposição, ignora ou cria um id sintético
            emenda_id = f"sem_id_{total_emendas}"
        emenda_id = str(emenda_id)

        node_emenda = f"emd_{emenda_id}"

        projeto_pai_id = pegar_projeto_pai_id(e)
        if projeto_pai_id is not None:
            projeto_pai_id = str(projeto_pai_id)

        # atributos da emenda
        titulo = e.get("titulo") or e.get("ementa") or ""
        numero_emenda = e.get("numero") or e.get("numeroEmenda")
        ano_emenda = e.get("ano") or e.get("anoEmenda")
        autor = e.get("autor") or e.get("nomeAutor")
        tipo_emenda = e.get("tipo") or e.get("tipoEmenda") or "emenda"

        G.add_node(
            node_emenda,
            tipo="emenda",
            id_proposicao=emenda_id,
            label=titulo if titulo else f"Emenda {numero_emenda}/{ano_emenda}" if numero_emenda and ano_emenda else f"Emenda {emenda_id}",
            numero=str(numero_emenda) if numero_emenda is not None else "",
            ano=str(ano_emenda) if ano_emenda is not None else "",
            autor=autor or "",
            tipo_emenda=tipo_emenda,
        )

        # se não tiver projeto_pai_id, não cria aresta
        if not projeto_pai_id:
            emendas_sem_pai += 1
            continue

        # nó do projeto pai
        node_projeto = f"proj_{projeto_pai_id}"

        # se o projeto pai não estiver no banco de projetos, ainda assim cria o nó “mínimo”
        if node_projeto not in G:
            emendas_sem_pai += 1  # conta como sem metadados de pai (mas cria nó)
            G.add_node(
                node_projeto,
                tipo="projeto",
                id_proposicao=projeto_pai_id,
                label=f"Projeto {projeto_pai_id}",
                tipo_proposicao="projeto_desconhecido",
            )

        # cria aresta emenda -> projeto_pai
        G.add_edge(
            node_emenda,
            node_projeto,
            tipo="emenda_para_projeto",
        )

    print(f"Total de emendas: {total_emendas}")
    print(f"Emendas sem projeto pai (id ausente ou fora do banco): {emendas_sem_pai}")
    print(f"Nós no grafo: {G.number_of_nodes()}")
    print(f"Arestas no grafo: {G.number_of_edges()}")

    return G

def main():
    raw_emendas = carregar_json(CAMINHO_EMENDAS)
    raw_projetos = carregar_json(CAMINHO_PROJETOS)

    emendas = normalizar_registros(raw_emendas)
    projetos = normalizar_registros(raw_projetos)

    print(f"Carregadas {len(emendas)} emendas e {len(projetos)} projetos_pai.")

    G = construir_grafo_por_ids(emendas, projetos)

    nx.write_gexf(G, SAIDA_GEXF)
    print(f"Grafo salvo em: {SAIDA_GEXF}")

if __name__ == "__main__":
    main()

