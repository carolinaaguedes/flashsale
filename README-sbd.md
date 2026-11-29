# FlashSale — Controle de Estoque e Reservas

Projeto da avaliação prática de **Sistemas de Banco de Dados II**, referente ao **Caso 05**. A API simula uma campanha promocional com estoque limitado e múltiplos usuários disputando as mesmas unidades.

Uma reserva separa unidades por cinco minutos. Dentro desse prazo, ela pode ser confirmada ou cancelada. Quando o prazo vence, um processo em segundo plano devolve as unidades e preserva a reserva no histórico.

**Tecnologias:** Python 3.14, FastAPI, Uvicorn, MongoDB 8.0, PyMongo, Redis 7.4 e Docker Compose.

## Executar em outra máquina

**Requisitos:** Docker com Compose v2, Docker em execução e acesso à internet no primeiro build para baixar as imagens e as dependências. Se baixar pelo GitHub com `git clone`, é necessário ter Git. Também é possível baixar o ZIP do repositório e extraí-lo.

Abra o terminal na pasta que contém o `compose.yaml`:

```sh
docker compose config --quiet
docker compose up --build -d
docker compose ps -a
```

| Serviço | Estado esperado | Função |
|---|---|---|
| `mongo` | Em execução e saudável | Armazena produtos e reservas em um replica set local de um nó. |
| `mongo-init` | `Exited (0)` | Inicializa o replica set, aguarda o nó primário e cria os índices. |
| `redis` | Em execução e saudável | Armazena o cache temporário do catálogo. |
| `api` | Em execução | Expõe a API FastAPI. |
| `expiracao` | Em execução | Processa reservas vencidas e devolve unidades ao estoque. |

Abra o [Swagger na porta 8000](http://127.0.0.1:8000/docs). Se o Compose publicar a porta `8001`, abra o [Swagger na porta 8001](http://127.0.0.1:8001/docs). O número antes do último `:8000` na configuração de `ports` da API é a porta usada pelo navegador. Execute `GET /health/mongo` e `GET /health/redis`. Ambos devem retornar `200`.

Para investigar uma falha de inicialização:

```sh
docker compose logs --tail=100 mongo-init api expiracao
```

Se a porta estiver ocupada, encerre o servidor local que estiver usando a porta ou configure a publicação como `127.0.0.1:8001:8000` e rode `docker compose up -d` novamente. Use o mesmo nome de projeto se iniciou o ambiente com `-p`.

Para encerrar a demonstração:

```sh
docker compose down
```

O volume nomeado do MongoDB preserva os dados após esse comando. Para ensaiar com um volume separado, encerre primeiro a execução atual para liberar a porta e suba com `docker compose -p flashsale-ensaio up --build -d`. Use `-p flashsale-ensaio` também nos comandos de logs, status e encerramento desse ambiente.

## Estrutura do projeto

| Arquivo | Responsabilidade |
|---|---|
| `main.py` | Cria a aplicação FastAPI e registra os roteadores. |
| `database.py` | Configura os clientes MongoDB e Redis com `MONGO_URI` e `REDIS_URL`. |
| `routes/health.py` | Verifica a API e a conexão com cada banco. |
| `routes/produtos.py` | Cadastra, consulta e lista produtos, com filtro de disponibilidade e cache de catálogo. |
| `routes/reservas.py` | Cria, confirma e cancela reservas e expõe as consultas de histórico. |
| `expirar_reservas.py` | Executa a liberação de reservas vencidas em segundo plano. |
| `mongo-init.js` | Prepara o replica set e cria os índices da aplicação. |
| `compose.yaml` | Define os serviços, a rede, a porta publicada e o volume do MongoDB. |
| `Dockerfile` e `requirements.txt` | Definem a imagem Python e as dependências da API e do processo de expiração. |
| `teste_concorrencia.py` | Envia duas requisições concorrentes para disputar uma unidade. |

## Rotas da API

| Método | Rota | Resultado de sucesso |
|---|---|---|
| GET | `/health` | `200` com o status da API |
| GET | `/health/mongo` | `200` se o MongoDB responde |
| GET | `/health/redis` | `200` se o Redis responde |
| POST | `/produtos` | `201` com o produto cadastrado |
| GET | `/produtos/{produto_id}` | `200` com o produto e o estoque disponível |
| GET | `/produtos` | `200` com uma página de produtos. Use `somente_disponiveis=true` para filtrar estoque positivo. |
| POST | `/reservas` | `201` com a reserva pendente e seu horário de expiração |
| POST | `/reservas/{reserva_id}/confirmar` | `200` com a situação `confirmada` |
| POST | `/reservas/{reserva_id}/cancelar` | `200` com a situação `cancelada` |
| GET | `/reservas/usuario/{usuario_id}` | `200` com as reservas do usuário |
| GET | `/reservas/produto/{produto_id}` | `200` com o histórico do produto |

IDs de produto e de reserva são `ObjectId` no MongoDB e texto na API. Um ID malformado retorna `400`, um recurso inexistente retorna `404` quando a rota exige sua existência e um corpo inválido retorna `422`. Estoque insuficiente e transições de uma reserva vencida ou já processada retornam `409`. As rotas de diagnóstico dos bancos retornam `503` quando a conexão falha.

### Exemplos de requisição

**`POST /produtos`**

```json
{
  "nome": "Fone Bluetooth",
  "estoque_total": 1
}
```

**`POST /reservas`**

Use o `id` retornado pelo cadastro do produto no campo `produto_id`.

```json
{
  "usuario_id": "usuario-01",
  "produto_id": "COLE_O_ID_DO_PRODUTO",
  "quantidade": 1
}
```

As rotas de confirmação e cancelamento recebem o **ID da reserva** na URL. As listagens retornam `itens` e `proximo_cursor`. Use `limite` entre 1 e 100 (padrão 20) e passe o cursor retornado no parâmetro `apos` da chamada seguinte. Mantenha o mesmo filtro entre páginas. Um cursor `null` indica que a página consultada é a última.

## MongoDB — Modelagem e índices

| Coleção | Estrutura do documento | Justificativa |
|---|---|---|
| `produtos` | `_id`, `nome`, `estoque_total`, `estoque_disponivel` | O saldo fica no próprio produto. A API consegue filtrar por estoque e diminuir o saldo com uma condição na própria escrita. |
| `reservas` | `_id`, `usuario_id`, `produto_id`, `quantidade`, `situacao`, `criada_em`, `expira_em` | Cada tentativa aceita gera um documento independente. O histórico cresce por novos documentos. A referência `produto_id` permite consultar o histórico sem acumular um array no produto. O `usuario_id` é um identificador textual neste projeto acadêmico. |

| Coleção | Índice | Consulta atendida |
|---|---|---|
| `produtos` | `_id_` | Busca pelo ID e listagem geral em ordem crescente de ID. |
| `produtos` | `produtos_disponiveis_por_id` em `{ _id: 1, estoque_disponivel: 1 }` | Listagem paginada de disponíveis. O índice parcial inclui documentos com `estoque_disponivel > 0`. |
| `reservas` | `_id_` | Busca e transições de situação pelo ID. |
| `reservas` | `reservas_por_usuario` em `{ usuario_id: 1, _id: -1 }` | Histórico por usuário com ordenação decrescente de ID. |
| `reservas` | `reservas_por_produto` em `{ produto_id: 1, _id: -1 }` | Histórico por produto com ordenação decrescente de ID. |
| `reservas` | `reservas_por_situacao_e_expiracao` em `{ situacao: 1, expira_em: 1, _id: 1 }` | Busca de reservas pendentes vencidas, ordenadas pelo prazo e pelo ID. |

Os filtros e a ordenação são executados pelo MongoDB. Cada consulta paginada busca até `limite + 1` documentos para identificar se existe outra página. Nas consultas de histórico, os índices compostos combinam o filtro de igualdade com a ordenação usada na paginação.

### Consistência sob concorrência

1. **Reserva.** A operação de atualização exige `estoque_disponivel >= quantidade` e decrementa o saldo com `$inc`. A redução e a inserção da reserva ocorrem na mesma transação. Se a inserção falhar, a redução é revertida.
2. **Confirmação.** Uma atualização condicional exige situação `pendente` e prazo vigente. O estoque já foi separado no momento da reserva.
3. **Cancelamento.** Dentro do prazo, a transação muda a situação de `pendente` para `cancelada` e devolve a quantidade ao estoque.
4. **Expiração.** O processo consulta reservas pendentes vencidas em lotes de até 100, com uma pausa de cinco segundos entre passagens. Cada transação verifica novamente a situação e o prazo antes de marcar a reserva como `expirada` e devolver a quantidade. A condição de situação impede a devolução em duplicidade.
5. **Histórico.** Confirmadas, canceladas e expiradas continuam armazenadas. O prazo é gravado em UTC. A confirmação já é rejeitada após o vencimento, e a unidade volta ao estoque quando o processo conclui a transação de expiração.

## Redis — Cache de catálogo

| Decisão | Implementação |
|---|---|
| Finalidade | Guardar dados de catálogo consultados com frequência em `GET /produtos/{produto_id}`. |
| Chave | `flashsale:produto:catalogo:<id>` |
| Estrutura | String JSON com `nome` e `estoque_total`. |
| TTL | 60 segundos. Uma leitura mantém o prazo original. |
| Chave ausente ou Redis indisponível | A API consulta o documento no MongoDB. Quando o Redis responde, uma consulta com chave ausente pode preencher o cache. |
| Chave presente | A API reaproveita os dados de catálogo e consulta o estoque disponível diretamente no MongoDB. |

O MongoDB decide se uma reserva pode consumir estoque. O TTL do Redis controla a validade do cache. Como o documento de produto tem poucos campos e o estoque ainda exige uma leitura do MongoDB, o ganho de desempenho desse cache precisa ser medido com uma carga representativa.

## Roteiro para a apresentação

| Passo | Ação | Resultado esperado |
|---|---|---|
| 1 | Subir a aplicação de uma cópia limpa e conferir as rotas de diagnóstico. | MongoDB e Redis retornam `200`. |
| 2 | Criar um produto com uma unidade e consultar a lista de disponíveis. | O produto aparece com estoque `1`. |
| 3 | Reservar a unidade e consultar novamente. | A reserva retorna `201`, o estoque fica em `0` e o produto sai da lista de disponíveis. |
| 4 | Cancelar a reserva dentro do prazo e repetir o cancelamento. | O primeiro retorna `200` e devolve a unidade. O segundo retorna `409` e o saldo continua em `1`. |
| 5 | Criar outra reserva, esperar o prazo e consultar o histórico do produto. | A reserva aparece como `expirada`, a confirmação retorna `409` e o saldo volta para `1` após o processamento. |
| 6 | Criar uma reserva para outro produto e confirmá-la no prazo. | A confirmação retorna `200` e o saldo disponível permanece com o valor após a reserva. |
| 7 | Consultar um histórico com pelo menos duas reservas usando `limite=1`. | A primeira página fornece o cursor. A segunda, com `apos`, traz outro ID. |

### Testar a disputa da última unidade

Cadastre um produto **novo** com estoque disponível igual a 1. Com Python instalado na máquina, execute o script de teste, que usa a biblioteca padrão:

```sh
python teste_concorrencia.py ID_DO_PRODUTO
```

O script usa a porta `8000`. Se a API estiver publicada na porta `8001`, ajuste a URL no script antes de executá-lo. O resultado esperado é um `201` e um `409`, em qualquer ordem. Depois, confira se o estoque disponível ficou em `0`.

### Inspecionar o cache

Consulte um produto por ID no Swagger para preencher o cache. Nos próximos 60 segundos, substitua `ID_DO_PRODUTO` e execute:

```sh
docker compose exec redis redis-cli GET flashsale:produto:catalogo:ID_DO_PRODUTO
docker compose exec redis redis-cli TTL flashsale:produto:catalogo:ID_DO_PRODUTO
```

O primeiro comando exibe o catálogo em JSON. O segundo mostra o tempo restante. Após o prazo, repita o `TTL` antes de fazer outra consulta da API. O resultado esperado é `-2`, que indica chave ausente.

### Inspecionar o plano de consulta

Abra o `mongosh` interativo:

```sh
docker compose exec mongo mongosh --quiet flashsale
```

Use um usuário que tenha reservas registradas:

```javascript
db.reservas
  .find({ usuario_id: "usuario-02" })
  .sort({ _id: -1 })
  .limit(21)
  .explain("executionStats")
```

Confira `winningPlan`, `indexName`, `totalKeysExamined` e `totalDocsExamined`. Para conferir o histórico por produto, use `{ produto_id: ObjectId("ID_DO_PRODUTO") }` no filtro e procure o índice `reservas_por_produto`.

### Resultados já observados no desenvolvimento

- Duas requisições disputaram uma unidade. O `usuario-02` recebeu `201` e o `usuario-01` recebeu `409`.
- Uma reserva vencida permaneceu na coleção com a situação `expirada`.
- Na consulta por `usuario-02`, o plano vencedor mostrou `IXSCAN` em `reservas_por_usuario`, com uma chave examinada, um documento examinado e uma reserva retornada.

## Escopo da demonstração

A API usa um identificador de usuário informado na requisição, sem autenticação. O ambiente Compose foi configurado para demonstração local, com a API publicada no endereço de loopback e os bancos na rede interna do Compose. O teste de concorrência demonstra a regra de estoque em um cenário de duas requisições.
