"""Acesso ao esquema public extraído do backup Olist."""
from contextlib import ExitStack, contextmanager
from datetime import datetime
import math
import re
from tempfile import NamedTemporaryFile

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

CAMPOS = {
    "clientes": "cliente_id cliente_unico_id cep_prefixo:i cidade uf",
    "pedidos": "pedido_id cliente_id status comprado_em:d aprovado_em:d entregue_transportadora_em:d entregue_cliente_em:d entrega_prevista_em:d",
    "itens_pedido": "pedido_id numero_item:i produto_id vendedor_id limite_envio_em:d preco:r frete:r",
    "produtos": "produto_id categoria comprimento_nome:i comprimento_descricao:i quantidade_fotos:i peso_g:i comprimento_cm:i altura_cm:i largura_cm:i",
    "vendedores": "vendedor_id cep_prefixo:i cidade uf",
}
TABELAS = {
    tabela: dict((item.split(":") + ["t"])[:2] for item in campos.split())
    for tabela, campos in CAMPOS.items()
}
PK = {t: tuple(c)[:1] for t, c in TABELAS.items()}
PK["itens_pedido"] = ("pedido_id", "numero_item")
FK = {
    ("pedidos", "cliente_id"): "clientes",
    ("itens_pedido", "pedido_id"): "pedidos",
    ("itens_pedido", "produto_id"): "produtos",
    ("itens_pedido", "vendedor_id"): "vendedores",
}
PAGINA = 25


@contextmanager
def conectar(config, escrita=False):
    campos = ("host", "port", "dbname", "user", "password")
    if not all(config.get(c) for c in campos):
        raise ValueError("Configure host, port, dbname, user e password.")
    pem = config.get("sslrootcert_pem")
    certificado = config.get("sslrootcert")
    if not (pem or certificado):
        raise ValueError("Configure o certificado CA em sslrootcert ou sslrootcert_pem.")

    with ExitStack() as recursos:
        if pem:
            if "-----BEGIN CERTIFICATE-----" not in pem or "-----END CERTIFICATE-----" not in pem:
                raise ValueError("sslrootcert_pem precisa conter o certificado CA em formato PEM.")
            arquivo = recursos.enter_context(NamedTemporaryFile(mode="w", encoding="ascii"))
            arquivo.write(pem)
            arquivo.flush()
            certificado = arquivo.name
        conn = recursos.enter_context(psycopg.connect(
            **{c: config[c] for c in campos}, sslrootcert=certificado, sslmode="verify-full",
            connect_timeout=8, row_factory=dict_row,
        ))
        conn.read_only = not escrita
        conn.execute("SET LOCAL statement_timeout = '12s'")
        conn.execute("SET LOCAL lock_timeout = '4s'")
        yield conn


def esquema(conn):
    colunas = conn.execute("""
        SELECT table_name, column_name, data_type, character_maximum_length, is_nullable
        FROM information_schema.columns WHERE table_schema = 'public'
        ORDER BY table_name, ordinal_position
    """).fetchall()
    restricoes = conn.execute("""
        SELECT n.nspname AS esquema, t.relname AS tabela, k.contype AS tipo,
               ARRAY(SELECT a.attname FROM unnest(k.conkey) WITH ORDINALITY c(num, pos)
                     JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = c.num
                     ORDER BY c.pos) AS colunas,
               nr.nspname AS destino_esquema, r.relname AS destino,
               ARRAY(SELECT a.attname FROM unnest(k.confkey) WITH ORDINALITY c(num, pos)
                     JOIN pg_attribute a ON a.attrelid = r.oid AND a.attnum = c.num
                     ORDER BY c.pos) AS destino_colunas,
               k.confdeltype AS exclusao, pg_get_constraintdef(k.oid) AS definicao
        FROM pg_constraint k JOIN pg_class t ON t.oid = k.conrelid
        JOIN pg_namespace n ON n.oid = t.relnamespace
        LEFT JOIN pg_class r ON r.oid = k.confrelid
        LEFT JOIN pg_namespace nr ON nr.oid = r.relnamespace
        WHERE n.nspname = 'public' OR nr.nspname = 'public'
        ORDER BY t.relname, k.conname
    """).fetchall()
    return colunas, restricoes


def compativel(modelo):
    colunas, restricoes = modelo
    tipos = {"t": "character varying", "d": "character varying", "i": "integer", "r": "real"}
    esperado = {(t, c, tipos[tipo], 50 if tipo in "td" else None, "NO" if c in PK[t] else "YES")
                for t, campos in TABELAS.items() for c, tipo in campos.items()}
    atual = {tuple(r.values()) for r in colunas if r["table_name"] in TABELAS}
    pks = {r["tabela"]: tuple(r["colunas"]) for r in restricoes
           if r["esquema"] == "public" and r["tipo"] == "p" and r["tabela"] in TABELAS}
    fks = {(r["tabela"], tuple(r["colunas"]), r["destino_esquema"], r["destino"],
            tuple(r["destino_colunas"]), r["exclusao"]) for r in restricoes
           if r["esquema"] == "public" and r["tipo"] == "f" and r["tabela"] in TABELAS}
    esperadas_fk = {(t, (c,), "public", d, PK[d], "a") for (t, c), d in FK.items()}
    cascata = any(r["tipo"] == "f" and r["destino_esquema"] == "public"
                  and r["destino"] in TABELAS and r["exclusao"] not in ("a", "r")
                  for r in restricoes)
    return atual == esperado and pks == PK and fks == esperadas_fk and not cascata


def tabela(nome):
    if nome not in TABELAS:
        raise ValueError("Tabela indisponível.")
    return sql.Identifier("public", nome)


def nomes(campos):
    return sql.SQL(", ").join(map(sql.Identifier, campos))


def chave_where(nome):
    return sql.SQL(" AND ").join(sql.SQL("{} = %s").format(sql.Identifier(c)) for c in PK[nome])


def listar(conn, nome, busca="", filtro=None, pagina=1):
    condicoes, params = [], []
    if busca:
        expr = sql.SQL("strpos(lower({}::text), lower(%s)) > 0")
        condicoes.append(sql.SQL("({})").format(sql.SQL(" OR ").join(
            expr.format(sql.Identifier(c)) for c in TABELAS[nome]
        )))
        params.extend([busca] * len(TABELAS[nome]))
    if filtro:
        campo, valor = filtro
        if campo not in TABELAS[nome]:
            raise ValueError("Filtro indisponível.")
        condicoes.append(sql.SQL("{} = %s").format(sql.Identifier(campo)))
        params.append(valor)
    where = sql.SQL(" WHERE ") + sql.SQL(" AND ").join(condicoes) if condicoes else sql.SQL("")
    query = sql.SQL("SELECT *, xmin::text AS revisao FROM {}{} ORDER BY {} LIMIT %s OFFSET %s")
    return conn.execute(query.format(tabela(nome), where, nomes(PK[nome])),
                        [*params, PAGINA + 1, (pagina - 1) * PAGINA]).fetchall()


def opcoes(conn, nome, campo, prefixo=""):
    if campo not in TABELAS[nome]:
        raise ValueError("Campo indisponível.")
    query = sql.SQL("""
        SELECT DISTINCT {c} FROM {t} WHERE starts_with({c}::text, %s) ORDER BY {c} LIMIT 100
    """)
    return [r[campo] for r in conn.execute(query.format(c=sql.Identifier(campo), t=tabela(nome)),
                                           (prefixo,))]


def registro(conn, nome, chave):
    query = sql.SQL("SELECT *, xmin::text AS revisao FROM {} WHERE {}")
    return conn.execute(query.format(tabela(nome), chave_where(nome)), chave).fetchone()


def indicadores(conn):
    return conn.execute("""
        SELECT (SELECT count(*) FROM public.pedidos) AS pedidos, count(*) AS itens,
               count(preco) AS itens_com_preco, count(frete) AS itens_com_frete,
               sum(round(preco::numeric, 2)) AS produtos, sum(round(frete::numeric, 2)) AS frete
        FROM public.itens_pedido
    """).fetchone()


def detalhes(conn, pedido_id, pagina):
    pedido = registro(conn, "pedidos", (pedido_id,))
    if pedido is None:
        return None, None, []
    cliente = registro(conn, "clientes", (pedido["cliente_id"],)) if pedido["cliente_id"] else None
    itens = conn.execute("""
        SELECT i.*, p.categoria AS categoria_produto, v.cidade AS cidade_vendedor, v.uf AS uf_vendedor
        FROM public.itens_pedido i LEFT JOIN public.produtos p USING (produto_id)
        LEFT JOIN public.vendedores v USING (vendedor_id)
        WHERE i.pedido_id = %s ORDER BY i.numero_item LIMIT %s OFFSET %s
    """, (pedido_id, PAGINA + 1, (pagina - 1) * PAGINA)).fetchall()
    return pedido, cliente, itens


def converter(campo, tipo, bruto, obrigatorio):
    if bruto is None or not str(bruto).strip():
        if obrigatorio:
            raise ValueError(f"Preencha {campo}.")
        return None
    texto = str(bruto)
    try:
        if tipo == "i":
            valor = int(texto)
            if not -(2 ** 31) <= valor < 2 ** 31:
                raise ValueError
            return valor
        if tipo == "r":
            valor = float(texto.replace(",", "."))
            if not math.isfinite(valor) or abs(valor) > 3.4028234663852886e38:
                raise ValueError
            return valor
        if tipo == "d":
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?)?", texto):
                raise ValueError
            datetime.fromisoformat(texto)
        if len(texto) > 50 or chr(0) in texto:
            raise ValueError
    except ValueError:
        formatos = {"i": "um inteiro de 32 bits", "r": "um decimal finito",
                    "d": "uma data ISO (AAAA-MM-DD ou AAAA-MM-DD HH:MM:SS)",
                    "t": "até 50 caracteres válidos"}
        raise ValueError(f"{campo} deve conter {formatos[tipo]}.") from None
    return texto


def inserir(conn, nome, bruto):
    campos = TABELAS[nome]
    valores = [converter(c, tipo, bruto.get(c), c in PK[nome]) for c, tipo in campos.items()]
    params = sql.SQL(", ").join(sql.Placeholder() for _ in campos)
    query = sql.SQL("INSERT INTO {} ({}) VALUES ({})")
    conn.execute(query.format(tabela(nome), nomes(campos), params), valores)


def criar_pedido(conn, pedido, itens):
    inserir(conn, "pedidos", pedido)
    for item in itens:
        inserir(conn, "itens_pedido", {**item, "pedido_id": pedido["pedido_id"]})


def atualizar(conn, nome, original, bruto):
    campos = [c for c in TABELAS[nome] if c not in PK[nome]
              and bruto[c] != exibir_editavel(original[c])]
    if not campos:
        return False
    valores = [converter(c, TABELAS[nome][c], bruto[c], False) for c in campos]
    colunas = sql.SQL(", ").join(sql.SQL("{} = %s").format(sql.Identifier(c)) for c in campos)
    query = sql.SQL("UPDATE {} SET {} WHERE {} AND xmin::text = %s")
    params = [*valores, *(original[c] for c in PK[nome]), original["revisao"]]
    conferir(conn.execute(query.format(tabela(nome), colunas, chave_where(nome)), params))
    return True


def exibir_editavel(valor):
    return "" if valor is None else str(valor)


def excluir(conn, nome, original):
    query = sql.SQL("DELETE FROM {} WHERE {} AND xmin::text = %s")
    params = [*(original[c] for c in PK[nome]), original["revisao"]]
    conferir(conn.execute(query.format(tabela(nome), chave_where(nome)), params))


def conferir(resultado):
    if resultado.rowcount != 1:
        raise ValueError("O registro mudou ou ficou indisponível. Reabra-o e tente novamente.")
