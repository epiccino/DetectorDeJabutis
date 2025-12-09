import json
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

# ==========================================================
# CONFIGURAÇÃO BÁSICA DA PÁGINA
# ==========================================================
st.set_page_config(
    page_title="Detector de Jabutis – Análises Gemini",
    page_icon="🔍",
    layout="wide"
)

st.markdown(
    """
    <style>
    .badge {
        display: inline-block;
        padding: 0.18rem 0.55rem;
        border-radius: 999px;
        font-size: 0.75rem;
        font-weight: 600;
        margin-right: 0.25rem;
        color: white;
    }
    .badge-jabuti { background-color: #d7263d; }
    .badge-pertinente { background-color: #2b9348; }
    .badge-na { background-color: #6c757d; }
    .badge-alto { background-color: #b00020; }
    .badge-medio { background-color: #ff9f1c; }
    .badge-baixo { background-color: #2b9348; }
    </style>
    """,
    unsafe_allow_html=True,
)
# ==========================================================
# LOGO 
# ==========================================================
# Define o caminho relativo ao script app.py

LOGO_PATH = Path("img/logo_Detector de Jabutis.png")

if LOGO_PATH.exists():
    st.sidebar.image(str(LOGO_PATH), use_container_width=True)
else:
    # Fallback caso a imagem não seja encontrada no deploy
    st.sidebar.warning("Logo não encontrado.")

# ==========================================================
# CAMINHOS DOS ARQUIVOS LOCAIS
# ==========================================================
DATA_ANALISES_PATH = Path("../db/analises_gemini_jabutis_tinydb.json")
DATA_EMENDAS_PATH = Path("../db/emendas_tinydb.json")
DATA_PROJETOS_PATH = Path("../db/projetos_pai_tinydb.json")


# ==========================================================
# HELPERS PARA CARREGAR TINYDB
# ==========================================================
def _carregar_tinydb(caminho: Path) -> dict:
    """
    Carrega um arquivo TinyDB em JSON.

    Aceita dois formatos:

    1) Formato TinyDB "padrão":
       { "_default": { "1": {...}, "2": {...} } }

    2) Formato simplificado:
       { "1": {...}, "2": {...} }
    """
    if not caminho.exists():
        raise FileNotFoundError(f"Arquivo não encontrado: {caminho}")
    with open(caminho, "r", encoding="utf-8") as f:
        raw = json.load(f)

    if isinstance(raw, dict) and "_default" in raw:
        return raw["_default"]
    return raw


@st.cache_data(show_spinner="Carregando banco de emendas…")
def carregar_emendas(caminho: Path) -> dict:
    """
    Retorna um dict de emendas.

    Chaves possíveis:
      - doc_id do TinyDB ("1", "2", ...)
      - id_proposicao
      - proposicao_detalhe.id
    """
    base = _carregar_tinydb(caminho)
    emendas_map = {}

    for doc_id_str, reg in base.items():
        emendas_map[str(doc_id_str)] = reg

        id_prop = reg.get("id_proposicao")
        prop_det = reg.get("proposicao_detalhe", {}) or {}
        id_prop_det = prop_det.get("id")

        for key in (id_prop, id_prop_det):
            if key is not None:
                emendas_map[str(key)] = reg

    return emendas_map


@st.cache_data(show_spinner="Carregando banco de projetos pai…")
def carregar_projetos(caminho: Path) -> dict:
    """
    Retorna um dict de projetos pai.

    Chaves possíveis:
      - doc_id do TinyDB
      - id_proposicao
      - proposicao_detalhe.id
    """
    base = _carregar_tinydb(caminho)
    projetos_map = {}

    for doc_id_str, reg in base.items():
        projetos_map[str(doc_id_str)] = reg

        id_prop = reg.get("id_proposicao")
        prop_det = reg.get("proposicao_detalhe", {}) or {}
        id_prop_det = prop_det.get("id")

        for key in (id_prop, id_prop_det):
            if key is not None:
                projetos_map[str(key)] = reg

    return projetos_map


# ==========================================================
# EXTRAÇÃO DE METADADOS
# ==========================================================
def extrair_info_emenda(reg: dict) -> dict:
    if not reg:
        return {
            "tipo_emenda": None,
            "numero_emenda": None,
            "autor_emenda": None,
            "partido_autor": None,
            "uf_autor": None,
            "autores_emenda_lista": None,
            "ementa_emenda": None,
            "uri_emenda": None,
            "url_tramitacao_emenda": None,
            "url_inteiro_teor_emenda": None,
            "data_apresentacao_emenda": None,
        }

    dados = reg.get("dados", {}) or {}
    prop = reg.get("proposicao_detalhe", {}) or {}
    autores = reg.get("autores") or []
    inteiro = reg.get("inteiroTeor") or {}

    tipo = prop.get("siglaTipo") or reg.get("tipo_descricao")
    numero = prop.get("numero")

    # autor
    autor_principal = dados.get("autor")
    if not autor_principal and autores:
        autor_principal = autores[0].get("nome")

    nomes_autores = [a.get("nome") for a in autores if a.get("nome")]
    autores_lista = ", ".join(nomes_autores) if nomes_autores else None

    # data de apresentação: pode vir em dois formatos diferentes
    data_apresentacao = dados.get("dataApresentacao") or prop.get("dataApresentacao")

    return {
        "tipo_emenda": tipo,
        "titulo_emenda": dados.get("titulo"),
        "numero_emenda": numero,
        "autor_emenda": autor_principal,
        "partido_autor": dados.get("partido"),
        "uf_autor": dados.get("uf"),
        "autores_emenda_lista": autores_lista,
        "ementa_emenda": prop.get("ementa") or dados.get("ementa"),
        "uri_emenda": prop.get("uri"),
        "url_tramitacao_emenda": dados.get("url"),
        "url_inteiro_teor_emenda": inteiro.get("url"),
        "data_apresentacao_emenda": data_apresentacao,
    }


def extrair_info_projeto(reg: dict) -> dict:
    if not reg:
        return {
            "sigla_projeto": None,
            "numero_projeto": None,
            "ano_projeto": None,
            "resumo_projeto": None,
            "ementa_projeto": None,
            "ementa_detalhada_projeto": None,
            "uri_projeto": None,
            "url_inteiro_teor_projeto": None,
            "autores_projeto_lista": None,
            "url_tramitacao": None,
        }

    prop = reg.get("proposicao_detalhe", {}) or {}
    autores = reg.get("autores") or []
    inteiro = reg.get("inteiroTeor") or {}

    nomes_autores = [a.get("nome") for a in autores if a.get("nome")]
    autores_lista = ", ".join(nomes_autores) if nomes_autores else None

    return {
        "sigla_projeto": prop.get("siglaTipo"),
        "numero_projeto": prop.get("numero"),
        "ano_projeto": prop.get("ano"),
        "resumo_projeto": prop.get("ementaDetalhada") or prop.get("ementa"),
        "ementa_projeto": prop.get("ementa"),
        "ementa_detalhada_projeto": prop.get("ementaDetalhada"),
        "uri_projeto": prop.get("uri"),
        "url_inteiro_teor_projeto": inteiro.get("url"),
        "autores_projeto_lista": autores_lista,
        "url_tramitacao": f"http://www.camara.leg.br/proposicoesWeb/fichadetramitacao?idProposicao={prop.get('id')}",
    }


# ==========================================================
# CARREGAR E NORMALIZAR DADOS PRINCIPAIS (ANÁLISES GEMINI)
# ==========================================================
@st.cache_data(show_spinner="Carregando dados de análises do Gemini…")
def carregar_dados_analises(
    caminho_analises: Path,
    caminho_emendas: Path,
    caminho_projetos: Path,
) -> pd.DataFrame:
    emendas_map = carregar_emendas(caminho_emendas)
    projetos_map = carregar_projetos(caminho_projetos)

    base = _carregar_tinydb(caminho_analises)

    registros = []
    for doc_id_str, reg in base.items():
        resultado = reg.get("resultado_gemini", {}) or {}

        risco = resultado.get("risco_qualitativo")
        risco_normalizado = "MÉDIO" if risco == "MEDIO" else risco

        # NOVO: pega risco_quantitativo cru
        risco_quantitativo = resultado.get("risco_quantitativo")

        id_emenda = (
            reg.get("id_emenda")
            or reg.get("idEmenda")
            or reg.get("id_proposicao")
        )
        id_emenda_str = str(id_emenda) if id_emenda is not None else str(doc_id_str)

        id_projeto_pai = reg.get("id_projeto_pai")

        info_emenda = extrair_info_emenda(emendas_map.get(id_emenda_str))
        info_projeto = extrair_info_projeto(
            projetos_map.get(str(id_projeto_pai)) if id_projeto_pai is not None else None
        )

        registros.append(
            {
                "doc_id": int(doc_id_str),
                "id_emenda": id_emenda_str,
                "id_projeto_pai": id_projeto_pai,
                "parecer": resultado.get("parecer"),
                "categoria_jabuti": resultado.get("categoria_jabuti"),
                "titulo_materia": resultado.get("titulo_materia"),
                "explicacao_detalhada": resultado.get("explicacao_detalhada"),
                "risco_qualitativo": risco,
                "risco_normalizado": risco_normalizado,
                "risco_quantitativo": risco_quantitativo,  # NOVO
                "texto_emenda_limpo": reg.get("texto_emenda_limpo") or "",
                "justificativa_emenda": reg.get("justificativa_emenda") or "",
                "texto_projeto_limpo": reg.get("texto_projeto_limpo") or "",
                "justificativa_projeto": reg.get("justificativa_projeto") or "",
                **info_emenda,
                **info_projeto,
            }
        )

    df_local = pd.DataFrame(registros)

    if not df_local.empty:
        # normaliza data de apresentação da emenda
        if "data_apresentacao_emenda" in df_local.columns:
            df_local["data_apresentacao_emenda"] = pd.to_datetime(
                df_local["data_apresentacao_emenda"], errors="coerce"
            )

        # NOVO: normaliza risco_quantitativo como número
        if "risco_quantitativo" in df_local.columns:
            df_local["risco_quantitativo"] = pd.to_numeric(
                df_local["risco_quantitativo"], errors="coerce"
            )

        df_local["is_jabuti"] = df_local["parecer"] == "JABUTI"
        df_local = df_local.sort_values(
            ["is_jabuti", "risco_normalizado"],
            ascending=[False, False]
        )
        df_local = df_local.drop(columns=["is_jabuti"])

    return df_local


# ==========================================================
# BOTÃO PARA RECARREGAR BANCOS (LIMPA CACHE)
# ==========================================================
st.sidebar.markdown("### Atualização dos dados")

if st.sidebar.button("🔄 Recarregar bancos de dados"):
    # limpa os caches das funções com @st.cache_data
    carregar_emendas.clear()
    carregar_projetos.clear()
    carregar_dados_analises.clear()

    st.toast("Bancos recarregados a partir dos arquivos JSON.", icon="🔄")
    st.rerun()

# ==========================================================
# TENTA CARREGAR TUDO
# ==========================================================
try:
    df = carregar_dados_analises(
        DATA_ANALISES_PATH,
        DATA_EMENDAS_PATH,
        DATA_PROJETOS_PATH,
    )
except FileNotFoundError as e:
    st.error(
        f"❌ Arquivo não encontrado.\n\n"
        f"Verifique os caminhos em `DATA_ANALISES_PATH`, "
        f"`DATA_EMENDAS_PATH` e `DATA_PROJETOS_PATH` no app.\n\n{e}"
    )
    st.stop()
except Exception as e:
    st.error(f"❌ Erro ao carregar arquivos JSON:\n\n{e}")
    st.stop()


# ==========================================================
# SIDEBAR – FILTROS
# ==========================================================
st.sidebar.title("Filtros")

opcoes_parecer = sorted(df["parecer"].dropna().unique().tolist()) if not df.empty else []
filtro_parecer = st.sidebar.multiselect(
    "Parecer",
    options=opcoes_parecer,
    default=opcoes_parecer,
)

opcoes_cat = sorted(df["categoria_jabuti"].dropna().unique().tolist()) if not df.empty else []
filtro_categoria = st.sidebar.multiselect(
    "Categoria de jabuti",
    options=opcoes_cat,
    default=opcoes_cat,
)

opcoes_risco = sorted(df["risco_normalizado"].dropna().unique().tolist()) if not df.empty else []
filtro_risco = st.sidebar.multiselect(
    "Risco qualitativo",
    options=opcoes_risco,
    default=opcoes_risco,
)

# NOVO: filtro por risco quantitativo (range slider)
filtro_risco_quantitativo = None
if not df.empty and "risco_quantitativo" in df.columns:
    valores_rq = df["risco_quantitativo"].dropna()
    if not valores_rq.empty:
        min_rq = float(valores_rq.min())
        max_rq = float(valores_rq.max())
        if min_rq != max_rq:
            filtro_risco_quantitativo = st.sidebar.slider(
                "Risco quantitativo",
                min_value=min_rq,
                max_value=max_rq,
                value=(min_rq, max_rq),
            )

# --- filtro por intervalo de data de apresentação da emenda ---
data_range = None
if not df.empty and "data_apresentacao_emenda" in df.columns:
    datas_validas = df["data_apresentacao_emenda"].dropna()
    if not datas_validas.empty:
        min_data = datas_validas.min().date()
        max_data = datas_validas.max().date()
        data_range = st.sidebar.date_input(
            "Período de apresentação da emenda",
            value=(min_data, max_data),
            min_value=min_data,
            max_value=max_data,
        )

termo_busca = st.sidebar.text_input(
    "Buscar por texto (emenda, projeto, explicação, título)",
    value="",
    placeholder="energia limpa, jabuti, programa, etc.",
)

st.sidebar.markdown("---")
st.sidebar.caption(
    "Os filtros são aplicados em todas as abas.\n"
    "A busca textual procura no texto da emenda, do projeto, na explicação e no título."
)

# ==========================================================
# APLICAÇÃO DOS FILTROS
# ==========================================================
df_filtrado = df.copy()

if not df_filtrado.empty:
    if filtro_parecer:
        df_filtrado = df_filtrado[df_filtrado["parecer"].isin(filtro_parecer)]

    if filtro_categoria:
        df_filtrado = df_filtrado[df_filtrado["categoria_jabuti"].isin(filtro_categoria)]

    if filtro_risco:
        df_filtrado = df_filtrado[df_filtrado["risco_normalizado"].isin(filtro_risco)]

    # NOVO: aplica filtro de risco quantitativo
    if (
        filtro_risco_quantitativo
        and "risco_quantitativo" in df_filtrado.columns
    ):
        min_rq, max_rq = filtro_risco_quantitativo
        df_filtrado = df_filtrado[
            df_filtrado["risco_quantitativo"].between(min_rq, max_rq)
        ]

    # aplica filtro de data se existir
    if (
        data_range
        and isinstance(data_range, (list, tuple))
        and len(data_range) == 2
        and "data_apresentacao_emenda" in df_filtrado.columns
    ):
        inicio, fim = data_range
        mask_data = df_filtrado["data_apresentacao_emenda"].dt.date.between(inicio, fim)
        df_filtrado = df_filtrado[mask_data]

    if termo_busca.strip():
        termo = termo_busca.strip().lower()

        def contem_termo(row):
            campos = [
                row.get("texto_emenda_limpo", ""),
                row.get("texto_projeto_limpo", ""),
                row.get("explicacao_detalhada", ""),
                row.get("titulo_materia", ""),
            ]
            return any(termo in (str(c).lower()) for c in campos)

        df_filtrado = df_filtrado[df_filtrado.apply(contem_termo, axis=1)]

# ==========================================================
# LAYOUT PRINCIPAL (ABAS)
# ==========================================================
st.title("🔍 Detector de Jabutis - Monitoramento Legislativo")

abas = st.tabs(["Visão geral", "Tabela de emendas", "Detalhe da emenda"])


# ==========================================================
# ABA 1 – VISÃO GERAL
# ==========================================================
with abas[0]:
    st.subheader("Visão geral das análises filtradas")

    col1, col2, col3, _ = st.columns(4)

    total_emendas = len(df_filtrado)
    total_jabutis = (df_filtrado["parecer"] == "JABUTI").sum() if not df_filtrado.empty else 0
    total_pertinentes = (df_filtrado["parecer"] == "PERTINENTE").sum() if not df_filtrado.empty else 0

    perc_jabuti = (total_jabutis / total_emendas * 100) if total_emendas else 0
    perc_pert = (total_pertinentes / total_emendas * 100) if total_emendas else 0

    col1.metric("Total de emendas (filtradas)", f"{total_emendas}")
    col2.metric("Jabutis detectados", f"{total_jabutis}", f"{perc_jabuti:.1f}%")
    col3.metric("Emendas pertinentes", f"{total_pertinentes}", f"{perc_pert:.1f}%")

    st.markdown("### Distribuição por parecer")
    if not df_filtrado.empty:
        dist_parecer = (
            df_filtrado["parecer"]
            .value_counts(dropna=False)
            .reset_index()
        )
        dist_parecer.columns = ["parecer", "quantidade"]

        fig_parecer = px.pie(
            dist_parecer,
            names="parecer",
            values="quantidade",
            hole=0.4,
        )
        st.plotly_chart(fig_parecer, use_container_width=True)
    else:
        st.info("Nenhuma emenda encontrada com os filtros atuais.")

    col_a, col_b = st.columns(2)

    with col_a:
        st.markdown("### Categorias de jabuti")
        if not df_filtrado.empty:
            dist_cat = (
                df_filtrado["categoria_jabuti"]
                .value_counts(dropna=False)
                .reset_index()
            )
            dist_cat.columns = ["categoria_jabuti", "quantidade"]

            fig_cat = px.bar(
                dist_cat,
                x="categoria_jabuti",
                y="quantidade",
            )
            st.plotly_chart(fig_cat, use_container_width=True)
        else:
            st.info("Sem dados para categorias com os filtros atuais.")

    with col_b:
        st.markdown("### Nível de risco qualitativo")
        if not df_filtrado.empty:
            dist_risco = (
                df_filtrado["risco_normalizado"]
                .value_counts(dropna=False)
                .reset_index()
            )
            dist_risco.columns = ["risco_normalizado", "quantidade"]

            fig_risco = px.bar(
                dist_risco,
                x="risco_normalizado",
                y="quantidade",
            )
            st.plotly_chart(fig_risco, use_container_width=True)
        else:
            st.info("Sem dados para risco qualitativo com os filtros atuais.")

    # VISUALIZAÇÕES DO RISCO QUANTITATIVO
    st.markdown("### Risco quantitativo (visualizações)")

    if not df_filtrado.empty and "risco_quantitativo" in df_filtrado.columns:
        dados_rq = df_filtrado["risco_quantitativo"].dropna()
        if dados_rq.empty:
            st.info("Sem valores numéricos de risco quantitativo para os filtros atuais.")
        else:
            aba_hist, aba_box_risco, aba_box_cat, aba_disp = st.tabs(
                ["Histograma", "Boxplot por risco qualitativo", "Boxplot por categoria", "Dispersão"]
            )

            with aba_hist:
                fig_rq = px.histogram(
                    df_filtrado,
                    x="risco_quantitativo",
                    nbins=20,
                )
                fig_rq.update_layout(xaxis_title="Risco quantitativo")
                st.plotly_chart(fig_rq, use_container_width=True)

            with aba_box_risco:
                df_box = df_filtrado.dropna(subset=["risco_quantitativo", "risco_normalizado"])
                if df_box.empty:
                    st.info("Não há dados suficientes para este boxplot.")
                else:
                    fig_box_risco = px.box(
                        df_box,
                        x="risco_normalizado",
                        y="risco_quantitativo",
                    )
                    fig_box_risco.update_layout(
                        xaxis_title="Risco qualitativo",
                        yaxis_title="Risco quantitativo",
                    )
                    st.plotly_chart(fig_box_risco, use_container_width=True)

            with aba_box_cat:
                df_box_cat = df_filtrado.dropna(subset=["risco_quantitativo", "categoria_jabuti"])
                if df_box_cat.empty:
                    st.info("Não há dados suficientes para este boxplot por categoria.")
                else:
                    fig_box_cat = px.box(
                        df_box_cat,
                        x="categoria_jabuti",
                        y="risco_quantitativo",
                    )
                    fig_box_cat.update_layout(
                        xaxis_title="Categoria de jabuti",
                        yaxis_title="Risco quantitativo",
                    )
                    st.plotly_chart(fig_box_cat, use_container_width=True)

            with aba_disp:
                df_disp = df_filtrado.dropna(subset=["risco_quantitativo"])
                if df_disp.empty:
                    st.info("Não há dados suficientes para o gráfico de dispersão.")
                else:
                    fig_disp = px.scatter(
                        df_disp,
                        x="risco_quantitativo",
                        y="numero_emenda",
                        color="parecer",
                        hover_data=["id_emenda", "categoria_jabuti", "titulo_materia"],
                    )
                    fig_disp.update_layout(
                        xaxis_title="Risco quantitativo",
                        yaxis_title="Nº da emenda",
                    )
                    st.plotly_chart(fig_disp, use_container_width=True)
    else:
        st.info("Campo de risco quantitativo não disponível.")


# ==========================================================
# ABA 2 – TABELA DE EMENDAS
# ==========================================================
with abas[1]:
    st.subheader("Tabela de emendas analisadas")

    st.caption(
        f"{len(df_filtrado)} emendas exibidas (de {len(df)} no total, antes dos filtros)."
    )

    if df_filtrado.empty:
        st.warning("Nenhuma emenda encontrada com os filtros atuais.")
    else:
        colunas_tabela = [
            "id_emenda",
            "data_apresentacao_emenda",
            "tipo_emenda",
            "numero_emenda",
            "autor_emenda",
            "autores_emenda_lista",
            "partido_autor",
            "uf_autor",
            "id_projeto_pai",
            "sigla_projeto",
            "numero_projeto",
            "ano_projeto",
            "parecer",
            "categoria_jabuti",
            "risco_normalizado",
            "risco_quantitativo",  # NOVO
            "titulo_materia",
        ]

        colunas_existentes = [c for c in colunas_tabela if c in df_filtrado.columns]

        # cópia só para exibição na tabela
        df_tabela = df_filtrado[colunas_existentes].copy()

        # 👉 aqui formatamos a data para ficar só AAAA-MM-DD
        if "data_apresentacao_emenda" in df_tabela.columns:
            df_tabela["data_apresentacao_emenda"] = (
                df_tabela["data_apresentacao_emenda"]
                .dt.date  # vira datetime.date
            )

        df_tabela = df_tabela.rename(
            columns={
                "id_emenda": "ID emenda",
                "data_apresentacao_emenda": "Data apresentação",
                "tipo_emenda": "Tipo emenda",
                "numero_emenda": "Nº emenda",
                "autor_emenda": "Autor principal",
                "autores_emenda_lista": "Autores (emenda)",
                "partido_autor": "Partido",
                "uf_autor": "UF",
                "id_projeto_pai": "ID projeto pai",
                "sigla_projeto": "Sigla proj.",
                "numero_projeto": "Nº proj.",
                "ano_projeto": "Ano proj.",
                "categoria_jabuti": "Categoria jabuti",
                "risco_normalizado": "Risco qualitativo",
                "risco_quantitativo": "Risco quantitativo",  # NOVO
                "titulo_materia": "Título da matéria",
            }
        )

        st.dataframe(
            df_tabela,
            use_container_width=True,
            hide_index=True,
            height=550,
        )


# ==========================================================
# ABA 3 – DETALHE DA EMENDA
# ==========================================================
with abas[2]:
    st.subheader("Detalhe da emenda")

    if df_filtrado.empty:
        st.warning("Nenhuma emenda disponível para detalhamento com os filtros atuais.")
    else:
        df_opcoes = df_filtrado.copy()
        df_opcoes["label"] = df_opcoes.apply(
            lambda r: f"{r['id_emenda']} | {r['parecer']} | {str(r['titulo_materia'])[:90]}",
            axis=1,
        )

        escolha_label = st.selectbox(
            "Selecione a emenda para ver os detalhes",
            options=df_opcoes["label"].tolist(),
        )

        registro = df_opcoes[df_opcoes["label"] == escolha_label].iloc[0]

        sigla_proj = registro.get("sigla_projeto")
        num_proj = registro.get("numero_projeto")
        ano_proj = registro.get("ano_projeto")

        st.markdown(
            f"#### {registro['titulo_emenda']}"
        )

        parecer = registro["parecer"] or ""
        cat = registro["categoria_jabuti"] or "N/A"
        risco = registro["risco_normalizado"] or ""

        badge_parecer_class = "badge-pertinente" if parecer == "PERTINENTE" else "badge-jabuti"
        badge_cat_class = "badge-na" if cat == "N/A" else "badge-jabuti"

        if risco == "ALTO":
            badge_risco_class = "badge-alto"
        elif risco == "MÉDIO":
            badge_risco_class = "badge-medio"
        elif risco == "BAIXO":
            badge_risco_class = "badge-baixo"
        else:
            badge_risco_class = "badge-na"

        st.markdown(
            f"""
            <div>
                <span class="badge {badge_parecer_class}">Parecer: {parecer}</span>
                <span class="badge {badge_cat_class}">Categoria: {cat}</span>
                <span class="badge {badge_risco_class}">Risco: {risco}</span>
            </div>
            """,
            unsafe_allow_html=True,
        )

        st.markdown("---")

        with st.expander("**Análise**", expanded=True):
            st.markdown(f"**Resumo:** {registro['titulo_materia']}")
            st.markdown(f"**Parecer:** {registro['parecer']}")
            st.markdown(f"**Categoria:** {registro['categoria_jabuti']}")
            st.markdown(f"**Risco (qualitativo):** {registro['risco_qualitativo']}")
            # NOVO: exibe risco quantitativo
            rq = registro.get("risco_quantitativo")
            rq_str = "—" if pd.isna(rq) else str(rq)
            st.markdown(f"**Risco (quantitativo):** {rq_str}")
            st.markdown("**Explicação detalhada:**")
            st.write(registro["explicacao_detalhada"])

        with st.expander("**Metadados da emenda**", expanded=True):
            data_ap = registro.get("data_apresentacao_emenda")
            data_ap_str = str(data_ap.date()) if pd.notnull(data_ap) else "—"
            st.markdown(f"""
            - **Data de apresentação:** {data_ap_str}
            - **Tipo:** {registro.get('tipo_emenda') or '—'}
            - **Número:** {registro.get('numero_emenda') or '—'}
            - **Autor principal:** {registro.get('autor_emenda') or '—'}
            - **Partido:** {registro.get('partido_autor') or '—'}
            - **UF:** {registro.get('uf_autor') or '—'}
            - **Autores (lista completa):** {registro.get('autores_emenda_lista') or '—'}

            - **Ementa:**  
              {registro.get('ementa_emenda') or '—'}

            - **URI da proposição:**  
              {registro.get('uri_emenda') or '—'}

            - **URL da tramitação:**  
              {registro.get('url_tramitacao_emenda') or '—'}

            - **Inteiro teor (URL):**  
              {registro.get('url_inteiro_teor_emenda') or '—'}
            """)

        with st.expander("**Metadados do projeto pai**", expanded=True):
            st.markdown(f"""
            - **Sigla:** {registro.get('sigla_projeto') or '—'}
            - **Número:** {registro.get('numero_projeto') or '—'}
            - **Ano:** {registro.get('ano_projeto') or '—'}
            - **Autores:** {registro.get('autores_projeto_lista') or '—'}

            - **Ementa:**  
              {registro.get('ementa_projeto') or '—'}

            - **URI do projeto:**  
              {registro.get('uri_projeto') or '—'}

            - **URL da tramitação:**  
              {registro.get('url_tramitacao') or '—'}

            - **Inteiro teor (URL):**  
              {registro.get('url_inteiro_teor_projeto') or '—'}
            """)

        with st.expander("Texto da emenda"):
            st.text_area(
                "Texto da emenda (limpo)",
                registro["texto_emenda_limpo"],
                height=300,
                label_visibility="collapsed",
            )

        if (registro["justificativa_emenda"] or "").strip():
            with st.expander("Justificativa da emenda"):
                st.text_area(
                    "Justificativa da emenda",
                    registro["justificativa_emenda"],
                    height=200,
                    label_visibility="collapsed",
                )

        with st.expander("Texto do projeto pai"):
            st.text_area(
                "Texto do projeto (limpo)",
                registro["texto_projeto_limpo"],
                height=300,
                label_visibility="collapsed",
            )

        if (registro["justificativa_projeto"] or "").strip():
            with st.expander("Justificativa do projeto pai"):
                st.text_area(
                    "Justificativa do projeto pai",
                    registro["justificativa_projeto"],
                    height=200,
                    label_visibility="collapsed",
                )

