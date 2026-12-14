-- Sistema de Venda Olist: Projeto de Banco de Dados
-- Execute no PostgreSQL com acesso de leitura às tabelas do esquema public.
BEGIN READ ONLY;
SET LOCAL search_path = public;

-- 1. Pedidos com a cidade e o estado do cliente (JOIN)
SELECT p.pedido_id, p.status, c.cidade, c.uf
FROM pedidos p
JOIN clientes c ON c.cliente_id = p.cliente_id;

-- 2. Itens vendidos com a categoria do produto (JOIN)
SELECT i.pedido_id, i.numero_item, pr.categoria, i.preco
FROM itens_pedido i
JOIN produtos pr ON pr.produto_id = i.produto_id;

-- 3. Valor dos itens por estado do vendedor (JOIN + Agregação)
SELECT v.uf, SUM(i.preco) AS total_vendido
FROM itens_pedido i
JOIN vendedores v ON v.vendedor_id = i.vendedor_id
GROUP BY v.uf
ORDER BY total_vendido DESC;

-- 4. Valor registrado e quantidade de itens por categoria (JOIN + Agregação)
SELECT pr.categoria, COUNT(*) AS qtd_itens, SUM(i.preco) AS valor_itens
FROM itens_pedido i
JOIN produtos pr ON pr.produto_id = i.produto_id
GROUP BY pr.categoria
ORDER BY valor_itens DESC;

-- 5. Pedidos entregues com cliente, produto e vendedor (JOIN em 5 tabelas)
SELECT p.pedido_id, c.cidade AS cidade_cliente, pr.categoria,
v.cidade AS cidade_vendedor, i.preco, i.frete
FROM pedidos p
JOIN clientes c ON c.cliente_id = p.cliente_id
JOIN itens_pedido i ON i.pedido_id = p.pedido_id
JOIN produtos pr ON pr.produto_id = i.produto_id
JOIN vendedores v ON v.vendedor_id = i.vendedor_id
WHERE p.status = 'delivered';

-- 6. Produtos que nunca foram vendidos (LEFT JOIN)
SELECT pr.produto_id, pr.categoria
FROM produtos pr
LEFT JOIN itens_pedido i ON i.produto_id = pr.produto_id
WHERE i.produto_id IS NULL;

-- 7. Vendedores sem nenhuma venda (LEFT JOIN)
SELECT v.vendedor_id, v.cidade, v.uf
FROM vendedores v
LEFT JOIN itens_pedido i ON i.vendedor_id = v.vendedor_id
WHERE i.vendedor_id IS NULL;

-- 8. Pedidos que não têm itens cadastrados (LEFT JOIN)
SELECT p.pedido_id, p.status, p.comprado_em
FROM pedidos p
LEFT JOIN itens_pedido i ON i.pedido_id = p.pedido_id
WHERE i.pedido_id IS NULL;

-- 9. Clientes sem pedidos (LEFT JOIN)
SELECT c.cliente_id, c.cidade, c.uf
FROM clientes c
LEFT JOIN pedidos p ON p.cliente_id = c.cliente_id
WHERE p.cliente_id IS NULL;

-- 10. Quantidade de pedidos por cliente, incluindo quem tem zero (LEFT JOIN)
SELECT c.cliente_unico_id, COUNT(p.pedido_id) AS qtd_pedidos
FROM clientes c
LEFT JOIN pedidos p ON p.cliente_id = c.cliente_id
GROUP BY c.cliente_unico_id
ORDER BY qtd_pedidos DESC;

COMMIT;
