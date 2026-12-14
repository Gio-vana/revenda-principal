# Revenda de Veículos - Software Principal

Trabalho substitutivo do Tech Challenge da Fase 4 (FIAP PósTech - Software Architecture).
Giovana de Fatima Moraes - RM 366418

A plataforma está dividida em dois microsserviços, cada um com seu repositório, seu banco e seu pipeline:

- **revenda-principal** (este): cadastro e edição de veículos, o API Gateway e o restante da publicação no Kubernetes.
- [**revenda-vendas**](https://github.com/Gio-vana/revenda-vendas): listagens de veículos à venda e vendidos, venda de veículos e webhook de pagamento.

Ambiente publicado (até 31/01/2027), tudo pelo API Gateway:

- Swagger do software principal: http://34.202.251.69/principal/docs
- Swagger do serviço de vendas: http://34.202.251.69/vendas/docs
- Veículos cadastrados: http://34.202.251.69/api/v1/veiculos
- Veículos à venda: http://34.202.251.69/api/v1/veiculos/a-venda
- Veículos vendidos: http://34.202.251.69/api/v1/veiculos/vendidos

## O que é

Uma revenda de veículos quer vender pela internet, e o front-end vai ser feito por outro time. Esta é a API que ele vai consumir, por um endereço único (o gateway):

| Funcionalidade | Endpoint | Serviço |
|---|---|---|
| Cadastrar veículo (marca, modelo, ano, cor, preço) | `POST /api/v1/veiculos` | principal |
| Editar dados do veículo | `PATCH /api/v1/veiculos/{id}` | principal |
| Consultar e listar veículos cadastrados | `GET /api/v1/veiculos/{id}`, `GET /api/v1/veiculos?status=` | principal |
| Veículos à venda, do mais barato ao mais caro | `GET /api/v1/veiculos/a-venda` | vendas |
| Veículos vendidos, do mais barato ao mais caro | `GET /api/v1/veiculos/vendidos` | vendas |
| Efetuar a venda (CPF de quem comprou e data) | `POST /api/v1/vendas` | vendas |
| Webhook de pagamento (efetuado ou cancelado) | `POST /api/v1/pagamentos/webhook` | vendas |

Campos e regras que a modelagem acrescentou:

- **Status do veículo**: `A_VENDA`, `RESERVADO` (venda feita, aguardando pagamento) e `VENDIDO`. O status é informado pelo serviço de vendas; aqui ele só é exibido.
- **Edição**: só é permitida enquanto o veículo está à venda. Um veículo reservado ou vendido não muda de preço.
- **Versão**: cada edição incrementa a versão do veículo. O serviço de vendas usa esse número para ignorar mensagens repetidas ou fora de ordem.
- **Venda vinculada**: o principal guarda o `venda_id` da última venda informada.

## Como foi implementado

### Arquitetura

```mermaid
flowchart LR
  front(["Front-end"])
  pag(["Entidade de<br/>pagamento"])
  subgraph k8s["Kubernetes (k3s) - namespace revenda"]
    kong["Kong<br/>API Gateway"]
    subgraph principal["revenda-principal"]
      p["Deployment<br/>revenda-principal"]
      pdb[("PostgreSQL<br/>principal")]
    end
    subgraph vendas["revenda-vendas"]
      v["Deployment<br/>revenda-vendas<br/>(HPA 1 a 3)"]
      vdb[("PostgreSQL<br/>vendas")]
    end
  end
  front --> kong
  pag -->|webhook| kong
  kong -->|/api/v1/veiculos| p
  kong -->|listagens, vendas,<br/>pagamentos| v
  p --> pdb
  v --> vdb
  p <-->|HTTP interno| v
```

- **Dois microsserviços**: Python 3.12, FastAPI, SQLAlchemy 2 e PostgreSQL 16.
- **Banco por serviço**: cada serviço tem o seu PostgreSQL. Uma NetworkPolicy impede que um serviço chegue ao banco do outro.
- **Comunicação**: só por HTTP.
- **API Gateway**: Kong 3.9 em modo DB-less, configurado em [`k8s/kong.yml`](k8s/kong.yml):
  - encaminha cada rota ao serviço responsável; para `/api/v1/veiculos/...` vence o caminho mais longo, então as listagens vão para o serviço de vendas;
  - aplica rate limiting por IP, com limite menor na compra;
  - limita o tamanho do payload;
  - adiciona `X-Request-ID` em cada resposta;
  - bloqueia as rotas `/internal`;
  - nos prefixos `/principal` e `/vendas` publica só a documentação e o `/health`. A API responde pela raiz (`/api/v1/...`), então ninguém escapa do limite de compras usando o prefixo. O Swagger também chama a API pela raiz.
- **Infraestrutura**: k3s (Kubernetes de um nó) numa EC2 t3.small da AWS.

```
app/
  services.py    regras de cadastro, edição e recebimento de status
  outbox.py      entrega dos eventos ao serviço de vendas
  resiliencia.py circuit breaker e espera exponencial
  models.py      Veiculo, EventoSaida
  routers/       endpoints públicos e internos
contratos/       contratos HTTP entre os dois serviços
k8s/             manifestos (namespace, banco, Deployment, Service, ConfigMap, Kong, NetworkPolicy)
infra/           preparação do servidor (k3s)
scripts/         teste ponta a ponta
tests/
```

### Comunicação entre os serviços

```mermaid
sequenceDiagram
  autonumber
  participant F as Front-end
  participant P as Software principal
  participant V as Serviço de vendas
  participant G as Entidade de pagamento
  F->>P: POST /veiculos
  P->>P: grava o veículo e o evento (mesma transação)
  P-)V: PUT /internal/veiculos/{id} (outbox)
  F->>V: GET /veiculos/a-venda
  F->>V: POST /vendas (CPF, data)
  V-)P: PUT /internal/veiculos/{id}/status RESERVADO
  G->>V: webhook EFETUADO
  V-)P: PUT /internal/veiculos/{id}/status VENDIDO
```

- **Cópia local (CQRS)**: o serviço de vendas guarda uma cópia dos veículos e responde às listagens sem consultar o principal. Um pico de acessos fica isolado nele.
- **Saga orquestrada**: a venda é coordenada pelo serviço de vendas. O status `RESERVADO` funciona como trava semântica, e o cancelamento do pagamento compensa a venda, devolvendo o veículo à lista. Detalhes no [README do serviço de vendas](https://github.com/Gio-vana/revenda-vendas#venda-como-saga).
- **Transactional Outbox**: o aviso ao outro serviço é gravado na mesma transação da mudança e entregue depois. Se o outro serviço cair, nada se perde.
- **Resiliência**:
  - timeout de 3 segundos;
  - novas tentativas com espera exponencial, mantendo a ordem dos eventos;
  - circuit breaker, que abre depois de 3 falhas seguidas e testa de novo após 30 segundos.
  - `GET /health` mostra os eventos pendentes e o estado do circuito.
- **Segurança**: as rotas `/internal` exigem o header `X-Token-Servico`, que fica num Secret do Kubernetes.
- **Contratos**: estão em [`contratos/`](contratos) e são iguais nos dois repositórios. Os testes de cada lado conferem o que ele envia e o que ele aceita.

### Kubernetes

Manifestos deste repositório, em [`k8s/`](k8s), aplicados com `kubectl apply -k`:

| Recurso | Para quê |
|---|---|
| `Namespace` revenda | agrupa a plataforma |
| `StatefulSet` + `Service` postgres-principal | banco do principal, com volume persistente |
| `NetworkPolicy` | só o principal acessa o banco do principal |
| `Deployment` revenda-principal | a API, com readiness e liveness probes, requests e limits |
| `Service` revenda-principal | endereço interno usado pelo Kong e pelo serviço de vendas |
| `ConfigMap` revenda-principal-config | URLs e parâmetros; as senhas ficam no Secret criado pelo pipeline |
| `Deployment` + `Service` LoadBalancer kong | o API Gateway, publicado na porta 80 |
| `ConfigMap` kong-config | gerado a partir do `kong.yml`; o nome leva o hash do conteúdo, então mudar uma rota reinicia o Kong |

O serviço de vendas tem os próprios manifestos, incluindo o HPA, no repositório dele.

## Como usar localmente

Precisa do Docker e dos dois repositórios clonados lado a lado:

```bash
git clone https://github.com/Gio-vana/revenda-principal
git clone https://github.com/Gio-vana/revenda-vendas
cd revenda-principal
docker compose up -d --build
```

O `docker-compose.yml` sobe os dois serviços, um banco para cada um e o Kong com a mesma configuração do Kubernetes. Depois disso:

- Swagger do principal: http://localhost:8080/principal/docs
- Swagger de vendas: http://localhost:8080/vendas/docs

Para efetivar uma venda pelo Swagger, chame o webhook com o `codigo_pagamento` da venda, `"status": "EFETUADO"` e o header `X-Webhook-Secret: webhook-local`.

Para rodar só este serviço, sem Docker:

```bash
python -m venv .venv
source .venv/bin/activate        # no Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
TOKEN_SERVICO=local VENDAS_URL=http://localhost:8002 uvicorn app.main:create_app --factory --port 8001
```

## Como testar

Testes automatizados:

```bash
pytest
```

Rodam com SQLite por padrão e mostram a cobertura no final. O mínimo é 80%: abaixo disso o `pytest` falha (configurado no `pyproject.toml`). Hoje a cobertura passa de 95%.

O que está coberto:

- **Regras**: cadastro, validações, edição, bloqueio de edição de veículo reservado ou vendido, e recebimento de status fora de ordem.
- **Comunicação**: outbox, novas tentativas, circuit breaker e contratos. O serviço de vendas é simulado com `httpx.MockTransport`.

Para rodar contra PostgreSQL, como no CI:

```bash
TEST_DATABASE_URL=postgresql+psycopg://usuario:senha@localhost:5432/teste pytest
```

Teste ponta a ponta, com a plataforma no ar:

```bash
pip install httpx
python scripts/demo_e2e.py --url http://localhost:8080 --webhook-secret webhook-local
```

O script cadastra e edita veículos e confere que eles chegam ao serviço de vendas. Depois:
1. faz uma venda e confere que o principal vê o veículo reservado;
2. tenta comprar o mesmo carro de novo (409) e editar o carro reservado (409);
3. efetiva a venda pelo webhook;
4. testa a compensação com um pagamento cancelado;
5. mostra as listagens finais.

## CI/CD

A `main` é protegida: toda mudança entra por Pull Request e só é mergeada com o CI verde.

- [`ci.yml`](.github/workflows/ci.yml) roda em todo PR:
  - lint (ruff);
  - testes com PostgreSQL e cobertura mínima de 80%, com o relatório no resumo da execução e como artefato;
  - build da imagem;
  - validação dos manifestos (kubeconform) e da configuração do Kong.
- [`cd.yml`](.github/workflows/cd.yml) roda a cada merge na `main`:
  1. executa o CI;
  2. gera a imagem com a tag do commit e importa no k3s do servidor;
  3. atualiza o Secret;
  4. aplica os manifestos e espera o rollout do principal e do Kong;
  5. testa pelo gateway.

O servidor foi preparado uma vez com [`infra/preparar-servidor.sh`](infra/preparar-servidor.sh). Secrets do environment `producao`: `SSH_HOST`, `SSH_USER`, `SSH_PRIVATE_KEY`, `TOKEN_SERVICO` e `PRINCIPAL_DB_PASSWORD`.

## Decisões

| Decisão | Motivo |
|---|---|
| Serviço de vendas com cópia local dos veículos | As listagens aguentam picos sem depender do principal (CQRS) |
| Saga orquestrada pelo serviço de vendas | A venda tem dois passos e um só dono; a compensação fica num lugar só |
| Outbox em vez de chamada direta | O aviso ao outro serviço não se perde se ele estiver fora do ar |
| Kong como gateway | Um endereço só para o front-end e regras de borda centralizadas |
| k3s numa EC2 em vez de EKS | Os mesmos manifestos Kubernetes, sem o custo fixo do plano de controle do EKS |
| Imagem enviada por SSH em vez de registry | Evita manter um registry e credenciais de pull para um único nó |
