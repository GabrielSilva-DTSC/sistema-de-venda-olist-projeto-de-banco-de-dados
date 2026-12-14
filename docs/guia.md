# Sistema de Venda Olist: Projeto de Banco de Dados

## 1. Objetivo

O aplicativo oferece uma visão geral das vendas Olist, consulta paginada e um editor para clientes, pedidos, itens, produtos e vendedores. A página **Esquema** consulta metadados reais da conexão e exibe as colunas e restrições visíveis do esquema `public`.

## 2. Instalação no Arch Linux

Se precisar instalar o Python e o pip do Arch, use `sudo pacman -Syu python python-pip`. Na raiz do projeto, crie um ambiente virtual para separar as bibliotecas do aplicativo das bibliotecas do sistema.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
install -m 600 .streamlit/secrets.example.toml .streamlit/secrets.toml
```

O comando `install` deve ser usado na configuração inicial. Nas próximas execuções, preserve e edite o arquivo de segredos existente.

```bash
python -m streamlit run app.py
```

Abra `http://127.0.0.1:8501`. O Streamlit está configurado para aceitar conexões na interface local.

## 3. Conexão, certificado e edição

1. No Supabase, acesse o projeto atual e selecione **Connect → Session pooler**. Copie host, port, dbname e user nos campos correspondentes de `.streamlit/secrets.toml`. Preserve o sufixo do projeto no usuário exatamente como aparece no painel.
2. Preencha `password` com a senha da conta PostgreSQL. A senha pertence ao arquivo local com permissão `600`.
3. Baixe o certificado CA nas configurações do banco do Supabase e indique seu caminho absoluto em `sslrootcert`. O modo `verify-full` exige TLS e verifica a identidade do servidor. [Guia de conexão do Supabase](https://supabase.com/docs/guides/database/psql)
4. Reinicie o Streamlit depois de criar ou editar os segredos. Abra **Esquema** e **Visão geral** para confirmar a conexão e a compatibilidade. Se falhar, confira a rede, os campos do Session Pooler e a validade do certificado antes de ajustar qualquer permissão. [Gerenciamento de segredos do Streamlit](https://docs.streamlit.io/develop/concepts/connections/secrets-management)

Para liberar o CRUD local, preencha `[postgres_edicao]` com o usuário completo e a senha da conta de escrita. Ela usa o mesmo host, porta, banco e certificado da conta de leitura. Prefira `SELECT` na conta de consulta e `SELECT`, `INSERT`, `UPDATE` e `DELETE` nas cinco tabelas na conta de edição, conforme as permissões aprovadas no seu projeto. A configuração do aplicativo não cria papéis ou muda políticas do Supabase.

Gere um token local aleatório e seu hash uma vez. Guarde o token num gerenciador de senhas e copie o hash para `[edicao].token_sha256`.

```bash
python - <<'PY'
from hashlib import sha256
from secrets import token_urlsafe

token = token_urlsafe(32)
print("Token:", token)
print("Hash:", sha256(token.encode()).hexdigest())
PY
```

Use o token na barra lateral para liberar a edição na sessão atual. **Bloquear edição** encerra essa liberação. Esse controle é adequado ao aplicativo local de um operador. Um ambiente compartilhado exigiria autenticação individual e uma estratégia de autorização por usuário.

## 4. Como os dados chegam à tela

```text
Navegador local → Streamlit (app.py) → Psycopg (banco.py)
                                          ↓ TLS verificado
                               Session Pooler → PostgreSQL
```

O navegador envia as interações para o processo Python. O Streamlit renderiza as tabelas com os resultados recebidos pelo Psycopg. As credenciais do PostgreSQL ficam no servidor Streamlit. Cada contexto de conexão abre uma transação e fecha a conexão ao concluir. Consultas usam transações somente leitura e operações administrativas usam a credencial de edição em uma transação própria.

## 5. Tabelas e relacionamentos

O backup de `projeto_sgbd` forneceu o esquema de referência, com cinco tabelas. A modelagem anterior de dez tabelas no esquema `olist` é outro conjunto de definições. A tela Esquema permite confirmar a estrutura atual do Supabase e detectar divergências antes de usar as operações.

| Tabela | Chave primária | Campos além da chave | Relacionamentos |
|---|---|---|---|
| `clientes` | `cliente_id` | `cliente_unico_id`, `cep_prefixo`, `cidade`, `uf` | Um cadastro pode vincular vários pedidos |
| `pedidos` | `pedido_id` | `cliente_id`, `status`, cinco campos de data e hora | `cliente_id` referencia clientes |
| `itens_pedido` | `pedido_id`, `numero_item` | `produto_id`, `vendedor_id`, `limite_envio_em`, `preco`, `frete` | Referencia pedidos, produtos e vendedores |
| `produtos` | `produto_id` | `categoria`, comprimentos de nome e descrição, quantidade de fotos, peso e dimensões | Um produto pode aparecer em vários itens |
| `vendedores` | `vendedor_id` | `cep_prefixo`, `cidade`, `uf` | Um vendedor pode aparecer em vários itens |

As chaves primárias são os campos obrigatórios do backup. A sequência do item, o CEP e as medidas são `integer`. Preço e frete são `real`. Identificadores, campos descritivos e datas são `varchar(50)`. As quatro FKs do backup usam a regra padrão `NO ACTION` para exclusões. Uma exclusão falha enquanto existirem dependências.

## 6. Consultas e CRUD

- **Consultar.** A busca procura um trecho literal nas colunas, sem distinguir maiúsculas de minúsculas. Há filtros por UF, status, sequência do item ou categoria. A listagem ordena pela chave e carrega até 25 linhas por página, mais uma para descobrir se há próxima página.
- **Abrir pedido.** O aplicativo busca o pedido, o cliente e a página de itens. Os itens usam `LEFT JOIN` com produtos e vendedores, preservando linhas com vínculos opcionais vazios.
- **Interpretar indicadores.** Pedidos são contados em `pedidos` e itens em `itens_pedido`, evitando multiplicar pedidos que têm mais de um item. Somam-se separadamente os preços e os fretes preenchidos, arredondados a dois decimais por item. Os totais cobrem todos os status e representam valores registrados nos itens. O backup não inclui pagamentos.
- **Criar.** Campos com asterisco são obrigatórios. Vínculos usam seletores com busca pelo prefixo do ID. Para criar um pedido, inclua até 20 itens na mesma operação, com a sequência de cada item. Itens adicionais podem ser incluídos pelo CRUD de itens.
- **Atualizar.** Abra um resultado e altere os campos desejados. As chaves identificam o registro e ficam fixas na edição. Um campo opcional esvaziado é gravado como `NULL`. Datas novas são validadas em formato ISO. Valores legados em texto continuam disponíveis para consulta.
- **Excluir.** Selecione o registro e marque a confirmação. Se houver uma FK que impeça a exclusão, a interface explica a falha e a transação é revertida.

## 7. Trechos de código e decisões

Em `banco.py`, `listar` usa `%s` e envia os valores em separado. Uma busca com aspas continua sendo uma busca por texto. Os nomes das tabelas e colunas são fixados pelo aplicativo e formatados com `sql.Identifier`.

`criar_pedido` chama `inserir` para o pedido e para cada item usando a mesma conexão. O contexto em `conectar` confirma todos os comandos ao terminar com sucesso. Se a validação de um item ou uma chave estrangeira falhar, reverte a operação inteira.

`atualizar` e `excluir` usam todos os componentes da chave primária e a revisão `xmin` lida com a linha. Se outra transação já gravou uma versão nova, a operação informa que o registro precisa ser reaberto. A tabela de itens usa os dois componentes da chave, permitindo editar um item sem atingir os demais do pedido.

`compativel` compara colunas, tipos, nulabilidade, PKs e FKs reais com o esquema de referência. A inspeção continua disponível se houver divergências. O executor de escrita repete a verificação antes da alteração, incluindo dependências com efeitos de exclusão em outras tabelas.

## 8. Testes e limites

A suíte em `tests/test_banco.py` usa dados sintéticos e uma base local descartável chamada `olist_teste`. Para reproduzir, inicie um PostgreSQL isolado com TLS, localmente, e restaure somente a estrutura com `pg_restore --schema-only --no-owner --no-privileges`. O certificado local precisa corresponder a `localhost`. Rode a partir da raiz do projeto:

```bash
OLIST_TEST_PORT=55482 OLIST_TEST_CA=/caminho/ca-local.crt \
  python -m unittest discover -s tests -v
```

Se o PostgreSQL de teste exigir outra conta, configure `OLIST_TEST_USER` e `OLIST_TEST_PASSWORD` no ambiente local. O teste integrado exige base vazia, usa apenas `localhost` e limpa suas linhas sintéticas entre os casos.

**Resultado da validação local.** Seis testes passaram no PostgreSQL 18.4 com Streamlit 1.68.0 e Psycopg 3.3.10. A suíte verificou TLS, transação somente leitura, busca literal, detalhe com vínculos opcionais, agregações com nulos e cancelamentos, autenticação e criação pela interface, reversão de pedido com item inválido, chave composta, conflito de revisão e bloqueio de exclusão por FK. Alessio revisou a interpretação dos indicadores e propôs o cenário com um pedido cancelado e outro sem itens.

A leitura do Supabase depende de preencher o usuário e a senha PostgreSQL, além do caminho para o certificado CA, nos segredos locais. A estrutura que fundamentou a implementação veio do backup. Nenhum teste gravou dados no Supabase.

O projeto mantém os tipos restaurados, incluindo datas em texto e valores em ponto flutuante. Em uma futura revisão de esquema, seria possível discutir tipos nativos de data e `numeric` para dinheiro. Os filtros e a paginação por deslocamento atendem a consulta local. Em volumes maiores, avalie índices com planos de consulta e paginação por chave antes de combinar qualquer mudança no banco.

## 9. Glossário

| Termo | Significado |
|---|---|
| CRUD | Criar, consultar, atualizar e excluir registros |
| Chave primária ou PK | Coluna ou conjunto de colunas que identifica uma linha |
| Chave estrangeira ou FK | Regra que vincula um valor a uma linha de outra tabela |
| Esquema | Agrupamento de objetos dentro do banco, como `public` |
| Transação | Conjunto de operações que confirma ou reverte em bloco |
| TLS | Proteção do tráfego entre cliente e servidor |
| Session Pooler | Intermediário do Supabase que mantém uma conexão de banco associada à sessão |
| Nulo ou `NULL` | Campo sem valor registrado |
