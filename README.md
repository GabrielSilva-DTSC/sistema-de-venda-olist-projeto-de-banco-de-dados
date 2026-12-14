# Sistema de Venda Olist: Projeto de Banco de Dados

Aplicativo Streamlit em português para explorar pedidos e gerenciar as cinco tabelas de vendas restauradas no esquema `public` do PostgreSQL.

## Executar no linux

Com Python e pip instalados, abra o terminal na pasta do projeto e rode:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
install -m 600 .streamlit/secrets.example.toml .streamlit/secrets.toml
```

No projeto Supabase, abra **Connect → Session pooler**. Copie o host, a porta, o banco e o usuário completo para `.streamlit/secrets.toml`. Preencha a senha do PostgreSQL localmente e indique em `sslrootcert` o caminho absoluto do certificado CA baixado na configuração do banco. O aplicativo verifica o certificado e o endereço do servidor. [Conexão PostgreSQL no Supabase](https://supabase.com/docs/guides/database/psql)

```bash
python -m streamlit run app.py
```

Acesse `http://127.0.0.1:8501`. Abra **Esquema** para conferir as colunas e restrições do banco conectado e depois **Visão geral** para validar as consultas. O aplicativo começa em modo consulta. O guia explica como habilitar a edição local.

## Funcionalidades

- Indicadores de pedidos, itens, valores de produtos e frete.
- Consulta paginada com busca e filtros de clientes, pedidos, itens, produtos e vendedores.
- Detalhes de pedidos com cliente, itens e vínculos com produto e vendedor.
- CRUD com liberação de edição por sessão, confirmação de exclusões e criação atômica de pedido e itens.
- Inspeção de colunas e restrições do esquema `public` em leitura.

[Guia de estudo e operação](docs/guia.md)

## Deploy privado no Streamlit Community Cloud

Conecte a conta GitHub ao [Streamlit Community Cloud](https://share.streamlit.io/) com acesso a repositórios privados. Em **Create app**, selecione este repositório, a branch `main` e o arquivo `app.py`. Mantenha a opção **Only specific people can view this app** em **Sharing**.

Em **Advanced settings → Secrets**, cole a configuração TOML de `.streamlit/secrets.example.toml` preenchida com a conta de leitura. Substitua a linha `sslrootcert` por `sslrootcert_pem = """`, cole o conteúdo do certificado CA em PEM a partir da próxima linha e feche com `"""` em outra linha. O certificado fica disponível para a verificação TLS mesmo sem um arquivo no servidor. Comece em modo consulta e confira **Esquema** e **Visão geral**. [Segredos no Community Cloud](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management)
