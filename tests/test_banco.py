"""Testes de integração com banco descartável, populado apenas por este arquivo."""

import hashlib
import os
import unittest

import psycopg
from streamlit.testing.v1 import AppTest

import banco as db


class BancoLocal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        porta = os.environ.get("OLIST_TEST_PORT")
        cert = os.environ.get("OLIST_TEST_CA")
        if not porta or not cert:
            raise unittest.SkipTest("Defina OLIST_TEST_PORT e OLIST_TEST_CA para o banco local.")
        cls.config = dict(host="localhost", port=int(porta), dbname="olist_teste",
                          user=os.environ.get("OLIST_TEST_USER", os.environ.get("USER")),
                          password=os.environ.get("OLIST_TEST_PASSWORD", "teste-local"),
                          sslrootcert=cert)
        with db.conectar(cls.config) as conn:
            if not db.compativel(db.esquema(conn)):
                raise RuntimeError("Restaure somente o esquema no banco descartável.")
            if any(db.listar(conn, t) for t in db.TABELAS):
                raise RuntimeError("O banco de teste precisa começar vazio.")

    def tearDown(self):
        # A conexão é sempre com o banco olist_teste na máquina local.
        with db.conectar(self.config, escrita=True) as conn:
            for nome in ("itens_pedido", "pedidos", "clientes", "produtos", "vendedores"):
                conn.execute(psycopg.sql.SQL("DELETE FROM {}").format(db.tabela(nome)))

    def semear(self):
        with db.conectar(self.config, escrita=True) as conn:
            db.inserir(conn, "clientes", {"cliente_id": "c-teste", "cidade": "D'Água", "uf": "PB"})
            db.inserir(conn, "produtos", {"produto_id": "p-teste", "categoria": "teste"})
            db.inserir(conn, "vendedores", {"vendedor_id": "v-teste", "uf": "PB"})
            db.criar_pedido(conn, {"pedido_id": "o-teste", "cliente_id": "c-teste"}, [
                {"numero_item": "1", "produto_id": "p-teste", "vendedor_id": "v-teste",
                 "preco": "10,10"},
                {"numero_item": "2", "frete": "1.05"},
            ])

    def test_consultas_indicadores_e_tls(self):
        self.semear()
        with db.conectar(self.config) as conn:
            self.assertTrue(conn.pgconn.ssl_in_use)
            self.assertEqual(len(db.listar(conn, "clientes", "D'ÁG", ("uf", "PB"))), 1)
            self.assertFalse(db.listar(conn, "clientes", "' OR 1=1 --"))
            pedido, cliente, itens = db.detalhes(conn, "o-teste", 1)
            self.assertEqual(pedido["cliente_id"], cliente["cliente_id"])
            self.assertEqual(itens[0]["categoria_produto"], "teste")
            self.assertEqual(itens[0]["uf_vendedor"], "PB")
            self.assertIsNone(itens[1]["produto_id"])
            totais = db.indicadores(conn)
            self.assertEqual((totais["pedidos"], totais["itens"]), (1, 2))
            self.assertEqual(str(totais["produtos"]), "10.10")
            self.assertEqual(str(totais["frete"]), "1.05")
            self.assertEqual(totais["itens_com_preco"], 1)
        with self.assertRaises(psycopg.errors.ReadOnlySqlTransaction):
            with db.conectar(self.config) as conn:
                db.inserir(conn, "produtos", {"produto_id": "proibido"})

    def test_indicadores_incluem_cancelados_sem_multiplicar_pedidos(self):
        with db.conectar(self.config, escrita=True) as conn:
            db.criar_pedido(conn, {"pedido_id": "com-itens"}, [
                {"numero_item": 1, "preco": "10,124"},
                {"numero_item": 2, "preco": "20,124", "frete": "1,234"},
                {"numero_item": 3, "frete": "2,344"},
            ])
            db.criar_pedido(conn, {"pedido_id": "cancelado", "status": "canceled"}, [
                {"numero_item": 1, "preco": "5,00", "frete": "0,00"},
            ])
            db.criar_pedido(conn, {"pedido_id": "sem-itens"}, [])
        with db.conectar(self.config) as conn:
            totais = db.indicadores(conn)
            self.assertEqual((totais["pedidos"], totais["itens"]), (3, 4))
            self.assertEqual(str(totais["produtos"]), "35.24")
            self.assertEqual(str(totais["frete"]), "3.57")
            self.assertEqual(totais["itens_com_preco"], 3)
            self.assertEqual(totais["itens_com_frete"], 3)

    def test_rollback_com_item_invalido(self):
        with self.assertRaises(psycopg.errors.ForeignKeyViolation):
            with db.conectar(self.config, escrita=True) as conn:
                db.criar_pedido(conn, {"pedido_id": "reverter"}, [
                    {"numero_item": 1}, {"numero_item": 2, "produto_id": "inexistente"},
                ])
        with db.conectar(self.config) as conn:
            self.assertIsNone(db.registro(conn, "pedidos", ("reverter",)))
            self.assertFalse(db.listar(conn, "itens_pedido"))

    def test_edicao_chave_composta_concorrencia_e_exclusao(self):
        self.semear()
        with db.conectar(self.config, escrita=True) as conn:
            antes = db.registro(conn, "itens_pedido", ("o-teste", 1))
            dados = {c: db.exibir_editavel(antes[c]) for c in db.TABELAS["itens_pedido"]}
            dados["preco"] = "20.25"
            self.assertTrue(db.atualizar(conn, "itens_pedido", antes, dados))
        with self.assertRaisesRegex(ValueError, "mudou"):
            with db.conectar(self.config, escrita=True) as conn:
                db.excluir(conn, "itens_pedido", antes)
        with self.assertRaises(psycopg.errors.ForeignKeyViolation):
            with db.conectar(self.config, escrita=True) as conn:
                db.excluir(conn, "pedidos", db.registro(conn, "pedidos", ("o-teste",)))
        with db.conectar(self.config, escrita=True) as conn:
            item = db.registro(conn, "itens_pedido", ("o-teste", 1))
            self.assertEqual(item["preco"], 20.25)
            db.excluir(conn, "itens_pedido", item)
            self.assertIsNone(db.registro(conn, "itens_pedido", ("o-teste", 1)))
            self.assertIsNotNone(db.registro(conn, "itens_pedido", ("o-teste", 2)))

    def test_ui_modo_consulta_e_autorizacao(self):
        self.semear()
        at = AppTest.from_file("../app.py", default_timeout=15)
        at.secrets["postgres"] = self.config
        at.secrets["postgres_edicao"] = {"user": self.config["user"],
                                        "password": self.config["password"]}
        at.secrets["edicao"] = {"token_sha256": hashlib.sha256(b"token-de-teste").hexdigest()}
        at.run()
        self.assertFalse(at.exception or at.error)
        self.assertEqual(at.metric[0].value, "1")
        at.sidebar.radio[0].set_value("Pedidos").run()
        self.assertNotIn("Criar", at.radio(key="modo-pedidos").options)
        at.selectbox(key="abrir-pedidos").select(("o-teste",)).run()
        self.assertFalse(at.exception or at.error)
        at.sidebar.text_input[0].set_value("incorreto")
        at.sidebar.button[0].click().run()
        self.assertTrue(at.error)
        at.sidebar.text_input[0].set_value("token-de-teste")
        at.sidebar.button[0].click().run()
        self.assertFalse(at.exception or at.error)
        at.radio(key="modo-pedidos").set_value("Criar").run()
        self.assertFalse(at.exception or at.error)
        at.text_input(key="criar-pedidos-pedido_id").set_value("pedido-ui")
        at.number_input[0].set_value(1).run()
        at.text_input(key="novo-pedido-item-1-numero_item").set_value("1")
        next(b for b in at.button if b.label == "Criar registro").click().run()
        self.assertTrue(at.success)
        with db.conectar(self.config) as conn:
            self.assertIsNotNone(db.registro(conn, "itens_pedido", ("pedido-ui", 1)))


class Validacao(unittest.TestCase):
    def test_tipos_e_nulos(self):
        self.assertEqual(db.converter("valor", "r", "2,25", False), 2.25)
        self.assertIsNone(db.converter("opc", "i", "", False))
        for tipo, valor in (("i", "2.5"), ("r", "infinity"), ("d", "2026-02-30"), ("t", "x" * 51)):
            with self.subTest(tipo=tipo), self.assertRaises(ValueError):
                db.converter("campo", tipo, valor, True)
        with self.assertRaises(ValueError):
            db.converter("chave", "t", " ", True)
