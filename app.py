"""Sistema de Venda Olist em Streamlit."""

from datetime import datetime
import hashlib
import hmac

import psycopg
import streamlit as st

import banco as db

TITULO = "Sistema de Venda Olist: Projeto de Banco de Dados"
ROTULOS = {"clientes": "Clientes", "pedidos": "Pedidos", "itens_pedido": "Itens de pedido",
           "produtos": "Produtos", "vendedores": "Vendedores"}
FILTROS = {"clientes": "uf", "pedidos": "status", "itens_pedido": "numero_item",
           "produtos": "categoria", "vendedores": "uf"}


def rotulo(c):
    nomes = {"uf": "UF", "cep_prefixo": "Prefixo do CEP", "numero_item": "Número do item",
             "preco": "Preço", "comprimento_nome": "Comprimento do nome",
             "comprimento_descricao": "Comprimento da descrição", "quantidade_fotos": "Quantidade de fotos"}
    return nomes.get(c, c.replace("_", " ").capitalize().replace(" id", " ID"))


def moeda(valor):
    if valor is None:
        return "Sem valor"
    numero = format(valor, ",.2f").translate(str.maketrans(",.", ".,"))
    return f"R$ {numero}"


def formatar(campo, valor):
    if valor is None:
        return None
    if campo in ("preco", "frete"):
        return moeda(valor)
    if campo == "cep_prefixo":
        return str(valor).zfill(5)
    if campo.endswith("_em"):
        try:
            data = datetime.fromisoformat(valor)
            return data.strftime("%d/%m/%Y %H:%M:%S" if len(valor) > 10 else "%d/%m/%Y")
        except ValueError:
            return valor
    return valor


def grade(linhas):
    if linhas:
        st.dataframe([{rotulo(c): formatar(c, v) for c, v in linha.items() if c != "revisao"}
                      for linha in linhas], hide_index=True, width="stretch")
    else:
        st.info("Nenhum registro nesta página.")


def pagina(chave):
    return st.number_input("Página", min_value=1, max_value=100000, step=1, key=f"pag-{chave}")


def paginar(linhas, atual):
    grade(linhas[:db.PAGINA])
    final = "Há mais registros na próxima página." if len(linhas) > db.PAGINA else "Fim dos resultados."
    st.caption(f"Página {atual} · {final}")


def visao(conn):
    dados = db.indicadores(conn)
    colunas = st.columns(4)
    colunas[0].metric("Pedidos", f"{dados['pedidos']:,}".replace(",", "."))
    colunas[1].metric("Itens", f"{dados['itens']:,}".replace(",", "."))
    colunas[2].metric("Valor dos produtos", moeda(dados["produtos"]))
    colunas[3].metric("Frete registrado", moeda(dados["frete"]))
    st.caption(f"Todos os status. Preço informado em {dados['itens_com_preco']} itens e frete "
               f"em {dados['itens_com_frete']} itens. As somas incluem apenas valores preenchidos.")


def editor(conn, nome, chave, original=None, ignorar=()):
    valores = {}
    for campo, tipo in db.TABELAS[nome].items():
        if campo in ignorar or (original is not None and campo in db.PK[nome]):
            continue
        atual = original[campo] if original else None
        destino = db.FK.get((nome, campo))
        label = rotulo(campo) + (" *" if campo in db.PK[nome] else "")
        if destino:
            with st.expander(label, expanded=True):
                prefixo = st.text_input("Prefixo do ID relacionado", key=f"{chave}-{campo}-prefixo")
                opcoes = db.opcoes(conn, destino, db.PK[destino][0], prefixo)
                if atual is not None and atual not in opcoes:
                    opcoes.insert(0, atual)
                selecionada = st.selectbox(
                    label, [None, *opcoes],
                    index=0 if atual is None else opcoes.index(atual) + 1,
                    format_func=lambda x: "Sem vínculo" if x is None else x,
                    key=f"{chave}-{campo}-{prefixo}",
                )
                valores[campo] = db.exibir_editavel(selecionada)
        else:
            ajuda = "AAAA-MM-DD ou AAAA-MM-DD HH:MM:SS" if tipo == "d" else None
            valores[campo] = st.text_input(label, db.exibir_editavel(atual),
                                           help=ajuda, key=f"{chave}-{campo}")
    return valores


def hash_token(token):
    return hashlib.sha256(token.encode()).hexdigest()


def acesso(writer, auth):
    esperado = auth.get("token_sha256", "")
    if not writer or len(esperado) != 64:
        st.sidebar.caption("Modo consulta. Configure os segredos de edição para liberar o CRUD.")
        return False
    if st.session_state.get("edicao") == esperado:
        if st.sidebar.button("Bloquear edição"):
            st.session_state.pop("edicao", None)
            st.rerun()
        return True
    with st.sidebar.form("acesso", clear_on_submit=True):
        token = st.text_input("Token de edição", type="password")
        if st.form_submit_button("Liberar edição"):
            if token and hmac.compare_digest(hash_token(token), esperado):
                st.session_state["edicao"] = esperado
                st.rerun()
            st.error("Token inválido.")
    return False


def gravar(writer, acao):
    try:
        with db.conectar(writer, escrita=True) as conn:
            if not db.compativel(db.esquema(conn)):
                raise ValueError("A conexão de edição aponta para um esquema incompatível.")
            alterado = acao(conn)
        st.session_state["aviso"] = ("Nenhuma alteração para salvar." if alterado is False
                                     else "Operação concluída.")
        st.rerun()
    except psycopg.errors.ForeignKeyViolation:
        st.error("A operação viola um relacionamento. Confira os vínculos e os registros dependentes.")
    except psycopg.errors.UniqueViolation:
        st.error("Já existe um registro com essa chave.")
    except psycopg.errors.CheckViolation:
        st.error("Um valor não atende a uma restrição do banco.")
    except psycopg.errors.InsufficientPrivilege:
        st.error("A conta PostgreSQL não tem permissão para esta operação.")
    except psycopg.Error:
        st.error("Não foi possível confirmar a operação. Consulte o registro antes de tentar novamente.")
    except ValueError as erro:
        st.error(str(erro))


def criar(conn, nome, writer):
    dados = editor(conn, nome, f"criar-{nome}")
    itens = []
    if nome == "pedidos":
        quantidade = st.number_input("Itens a incluir no mesmo registro", min_value=0, max_value=20)
        for numero in range(1, quantidade + 1):
            st.markdown(f"**Item {numero}**")
            itens.append(editor(conn, "itens_pedido", f"novo-pedido-item-{numero}",
                                ignorar=("pedido_id",)))
    if st.button("Criar registro", type="primary"):
        if nome == "pedidos":
            gravar(writer, lambda c: db.criar_pedido(c, dados, itens))
        else:
            gravar(writer, lambda c: db.inserir(c, nome, dados))


def gerenciar(conn, nome, linha, writer):
    versao = repr((nome, *(linha[c] for c in db.PK[nome]), linha["revisao"]))
    with st.expander("Editar registro"):
        dados = editor(conn, nome, versao, linha)
        if st.button("Salvar alterações", key=f"salvar-{versao}"):
            gravar(writer, lambda c: db.atualizar(c, nome, linha, dados))
    with st.expander("Excluir registro"):
        st.write("A exclusão é definitiva. Registros dependentes podem bloquear a operação.")
        confirmou = st.checkbox("Confirmo a exclusão do registro selecionado", key=f"sim-{versao}")
        if st.button("Excluir registro", key=f"excluir-{versao}", disabled=not confirmou):
            gravar(writer, lambda c: db.excluir(c, nome, linha))


def pedido_detalhado(conn, pedido_id):
    with st.expander("Detalhes do pedido", expanded=True):
        atual = pagina(f"detalhes-{pedido_id}")
        pedido, cliente, itens = db.detalhes(conn, pedido_id, atual)
        if pedido is None:
            st.info("Pedido indisponível.")
            return
        grade([pedido])
        st.subheader("Cliente")
        grade([cliente] if cliente else [])
        st.subheader("Itens e seus vínculos")
        paginar(itens, atual)


def entidade(conn, nome, writer):
    modos = ["Consultar", "Criar"] if writer else ["Consultar"]
    modo = st.radio("Operação", modos, horizontal=True, key=f"modo-{nome}")
    if modo == "Criar":
        criar(conn, nome, writer)
        return
    busca = st.text_input("Buscar nas colunas", max_chars=100, key=f"busca-{nome}")
    campo = FILTROS[nome]
    filtro = st.selectbox(rotulo(campo), [None, *db.opcoes(conn, nome, campo)],
                          format_func=lambda x: "Todos" if x is None else str(x), key=f"filtro-{nome}")
    atual = pagina(f"{nome}-{busca}-{filtro}")
    linhas = db.listar(conn, nome, busca.strip(), (campo, filtro) if filtro is not None else None, atual)
    paginar(linhas, atual)
    if linhas and (nome in ("pedidos", "itens_pedido") or writer):
        por_chave = {tuple(linha[c] for c in db.PK[nome]): linha for linha in linhas[:db.PAGINA]}
        selecionado = st.selectbox("Abrir registro", list(por_chave), index=None,
                                   format_func=lambda k: " / ".join(map(str, k)), key=f"abrir-{nome}")
        if selecionado is not None:
            linha = por_chave[selecionado]
            if nome in ("pedidos", "itens_pedido"):
                pedido_detalhado(conn, linha["pedido_id"])
            if writer:
                gerenciar(conn, nome, linha, writer)


def main():
    st.set_page_config(page_title=TITULO, layout="wide")
    st.title(TITULO)
    try:
        reader = st.secrets.get("postgres", {})
        writer = st.secrets.get("postgres_edicao", {})
        auth = st.secrets.get("edicao", {})
    except FileNotFoundError:
        st.info("Crie .streamlit/secrets.toml com base no arquivo de exemplo e reinicie o aplicativo.")
        return
    except Exception:
        st.error("Não foi possível ler os segredos. Confira a sintaxe do arquivo TOML.")
        return

    # A edição usa o mesmo destino da leitura e pode usar outra conta PostgreSQL.
    edicao = {**reader, "user": writer.get("user"), "password": writer.get("password")}
    autorizado = acesso(edicao if edicao["user"] and edicao["password"] else None, auth)
    selecao = st.sidebar.radio("Navegação", ["Visão geral", *ROTULOS.values(), "Esquema"])
    if aviso := st.session_state.pop("aviso", None):
        st.success(aviso)
    try:
        with db.conectar(reader) as conn:
            modelo = db.esquema(conn)
            if selecao == "Esquema":
                st.subheader("Colunas visíveis em public")
                st.dataframe(modelo[0], hide_index=True)
                st.subheader("Restrições e relacionamentos")
                st.dataframe(modelo[1], hide_index=True)
                st.caption("Esquema compatível com o CRUD." if db.compativel(modelo)
                           else "O esquema diverge da versão do backup.")
            elif not db.compativel(modelo):
                st.error("O esquema diverge do backup. Compare as colunas e restrições na página Esquema.")
            elif selecao == "Visão geral":
                visao(conn)
            else:
                nome = next(t for t, titulo in ROTULOS.items() if titulo == selecao)
                st.subheader(ROTULOS[nome])
                entidade(conn, nome, edicao if autorizado else None)
    except ValueError as erro:
        st.error(str(erro))
    except psycopg.Error:
        st.error("A consulta falhou. Confira a rede, o Session Pooler, as credenciais, o certificado e as permissões de leitura.")


if __name__ == "__main__":
    main()
