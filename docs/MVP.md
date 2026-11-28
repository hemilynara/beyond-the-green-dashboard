# Beyond the Green Dashboard — MVP

## Estado inicial e escopo

Repositório inspecionado: `hemilynara/beyond-the-green-dashboard`, branch `main`, commit inicial `553bb44`. Existia apenas `README.md`; seu conteúdo foi preservado integralmente. A implementação inicial foi adicionada localmente. Depois, somente o workflow OIDC foi publicado e testado com sucesso; a aplicação ainda não foi provisionada. Veja `BOOTSTRAP.md` para o estado atual e a preparação do bucket.

```text
app/                         common.py, customers.py, reports.py
infra/                       main.tf, .terraform.lock.hcl, backend.hcl.example
infra/tests/                 security.tftest.hcl
.github/workflows/           aws-oidc-check.yml, terraform-plan.yml, terraform-deploy.yml
scripts/                     create_demo_user.py, demo.py
tests/                       test_app.py, test_workflows.py
docs/                        MVP.md, VALIDATION.md, oidc-trust.example.json
requirements-dev.txt
.gitignore
```

```mermaid
flowchart LR
  U[Usuário fictício] -->|Login| C[Cognito]
  U -->|Access token JWT| A[HTTP API]
  C -. Validação JWT .-> A
  A -->|GET /customers e /customers/id| L[customers-service]
  A -->|POST /reports/export| R[reports-service]
  R -->|Invoke IAM: contar + correlação| L
  L -->|Query / GetItem por tenant| D[(DynamoDB)]
  A --> CW[CloudWatch Logs]
  L --> CW
  R --> CW
```

Conta fixa `290592125481`, região fixa `us-east-1`. Sem VPC, NAT, S3 de exportações, filas, interface web ou Datadog. DynamoDB sob demanda, 40 registros fictícios (20 por tenant), duas Lambdas ARM64 com 128 MB e concorrência compartilhada da conta (sem reserva por função, devido à quota da conta). Logs retidos por 7 dias; API limitada a 1 req/s com burst 5; DynamoDB limitado a 10 unidades de leitura e 5 de escrita sob demanda. Esses limites reduzem exposição a custo, mas não são teto financeiro; existem cobranças por uso e a concorrência depende da quota compartilhada disponível na conta.

## Contrato e autorização

| Endpoint | Permissão | Resposta |
|---|---|---|
| `GET /customers` | reader ou exporter | até 20 clientes fictícios do tenant |
| `GET /customers/{id}` | reader ou exporter | cliente do tenant ou 404 |
| `POST /reports/export` com `{}` | exporter | `{"simulated":true,"record_count":20}` |

Grupos administrados no Cognito: `tenant-a:reader`, `tenant-a:exporter`, `tenant-b:reader`, `tenant-b:exporter`. Usuários não podem se cadastrar ou atribuir grupos. Um usuário precisa pertencer a exatamente um tenant conhecido; múltiplos tenants ou nenhuma permissão válida produzem DENY. Exporter também pode ler. IDs se repetem nos dois tenants de propósito: a chave composta impede que um ID selecione a partição de outro tenant.

API Gateway valida assinatura, issuer, audience, expiração e escopo. As rotas exigem `aws.cognito.signin.user.admin`, presente em access tokens de `InitiateAuth`; o backend também exige `token_use=access`. Esse escopo não é uma permissão de exportação: a permissão de negócio depende dos grupos. Nenhum tenant é aceito do corpo ou query string. Remoções de grupos podem levar até a expiração do access token (15 minutos) para surtir efeito no Gateway; JWT não consulta revogação a cada chamada.

Referências: [JWT authorizer da AWS](https://docs.aws.amazon.com/apigateway/latest/developerguide/http-api-jwt-authorizer.html) e [escopos do Cognito](https://docs.aws.amazon.com/cognito/latest/developerguide/cognito-user-pools-define-resource-servers.html).

O reports-service não acessa o DynamoDB: só invoca a Lambda customers. Ela revalida a permissão e usa `Select=COUNT`. Nenhum arquivo, URL de download ou destino externo é criado. A consulta é limitada a 100 registros; crescimento inesperado retorna erro, sem contagem parcial silenciosa.

A função interna aceita claims somente na invocação direta, protegida por IAM. Requisições do API Gateway possuem `requestContext` e não entram nessa operação. A aplicação confia no authorizer do Gateway e na role reports; não revalida assinatura JWT na Lambda. Não conceder `lambda:InvokeFunction` dessas funções a usuários finais ou roles não confiáveis. O isolamento entre tenants é aplicado no backend; a role customers pode consultar ambas as partições e não é uma barreira IAM por usuário.

IAM de runtime: customers tem apenas Query/GetItem na tabela exata; reports tem InvokeFunction na função customers exata; cada uma escreve apenas no próprio log group. API Gateway recebe permissão por rota e conta. Sem Scan, escrita em tabela ou acesso de reports aos dados.

## Logs e correlação

`x-correlation-id` aceita apenas UUID válido, ou um UUID é gerado. O ID volta na resposta e acompanha a chamada reports → customers. Logs JSON incluem `service`, `event`, `correlation_id`, `decision`, `action`, `tenant` e `record_count` quando aplicáveis. Nenhum dump de event, token, senha, claims completos, corpo, nome de cliente ou mensagem de exceção é registrado. Claims mínimos circulam em memória entre as Lambdas, sem JWT.

Decisões de backend geram `authorization` com ALLOW ou DENY. JWT inválido/ausente é rejeitado antes da Lambda: veja status 401/403 no log de acesso do Gateway, não um evento de backend. O log de acesso usa o request ID do Gateway; a correlação entre serviços usa o UUID da aplicação. Chamadas que falham antes do backend não recebem seu cabeçalho de correlação.

## Validação local, sem AWS

Python 3.12 é a versão alvo das Lambdas e do CI. Os testes usam mocks de boto3; não precisam de credenciais.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m unittest discover -s tests -v
terraform -chdir=infra init -backend=false -input=false -lockfile=readonly
terraform -chdir=infra fmt -check -recursive
terraform -chdir=infra validate
terraform -chdir=infra test -no-color
```

Terraform 1.11.4 no CI; provedores fixados no lock file com checksums para macOS ARM64 e Linux AMD64. O teste Terraform usa `command=plan` e provider AWS simulado: não chama AWS, apply ou destroy. A mensagem `tearing down` do test runner não corresponde a remoção de recursos AWS nesse teste. boto3 é fornecido pelo runtime Lambda; requirements-dev serve para testes e scripts locais. Não instalar dependências de testes no pacote Lambda.

## Pré-requisitos para um deploy futuro autorizado

1. Confirmar publicação do código antes de qualquer commit/push. Nenhuma alteração remota foi feita nesta etapa.
2. Ter bucket S3 **existente**, privado, com criptografia, versionamento, bloqueio de acesso público e TLS obrigatório para o estado. Definir a variável GitHub `TF_STATE_BUCKET`. O bucket não é criado pelo módulo da aplicação para evitar bootstrap circular. Há agora um root separado `infra/bootstrap/`, preparado mas ainda não aplicado; veja `BOOTSTRAP.md`. Ver `infra/backend.hcl.example`; não guardar credenciais no arquivo.
3. Configurar o provedor OIDC GitHub e a role existente `arn:aws:iam::290592125481:role/beyond-green-github-deploy`. Exemplo de trust policy em `oidc-trust.example.json`: audience `sts.amazonaws.com` e subject restrito aos environments deste repositório, nunca `repo:*`.
4. Criar environments GitHub `aws-plan` e `aws-deploy`, restritos à branch `main`. Configurar required reviewers (você), impedir autoaprovação quando disponível e proteger `main`/workflows. Se o plano GitHub não permitir reviewers, não habilitar deploy até definir o processo de aprovação. A confirmação manual `APPLY` e o SHA completo continuam obrigatórios no workflow.
5. Revisar as permissões da role existente. Não usar AdministratorAccess. Ela precisa gerenciar apenas recursos `beyond-green*` do módulo, passar exclusivamente as duas roles Lambda com `iam:PassedToService=lambda.amazonaws.com`, e ler/escrever somente a chave do estado e seu lock. O plan usa a mesma role solicitada, portanto não equivale a uma role somente leitura. Restringir quem pode disparar ambos os environments. A política existente não foi consultada nem alterada. A preparação atual contém somente a política para plan em `infra/bootstrap/plan-policy.json`; permissões de escrita para deploy ainda não estão concedidas.
6. Revisar o `terraform plan` antes de autorizar a criação. Alguns recursos geram IDs (API Gateway/Cognito) e exigem permissões de criação/listagem com Resource `*` conforme a ação; limitar região, ações e tags aplicáveis, sem conceder `iam:*`. Não fornecer políticas amplas copiadas de exemplos genéricos.

Estado remoto usa [lock nativo do backend S3](https://developer.hashicorp.com/terraform/language/backend/s3). Além de `ListBucket` limitado ao prefixo, a role precisa de GetObject/PutObject no estado e GetObject/PutObject/DeleteObject no `.tflock`. Não publicar estado ou planos como artifacts públicos: eles podem conter informações de infraestrutura.

### Workflows

- `aws-oidc-check.yml`: manual, main, environment `aws-plan`; assume a role via OIDC e confere a conta com STS. Nenhuma alteração de infraestrutura.
- `terraform-plan.yml`: PR executa testes e validação offline, sem OIDC. Disparo manual em main também executa plan AWS sob aprovação de `aws-plan`. Código de PR não recebe a role de deploy. Nenhum `pull_request_target`.
- `terraform-deploy.yml`: somente manual em main, exige `APPLY` e `approved_sha` exatamente igual ao commit da execução, environment `aws-deploy`. Faz plan atualizado e aplica o arquivo produzido na mesma execução, serializada com outros planos/deploys. O plan anterior não é reaproveitado; revisar main e drift antes da autorização. Não há workflow destroy.

As actions estão fixadas por SHA. Credenciais temporárias via OIDC; nenhum access key permanente ou segredo AWS no repositório. Somente o workflow OIDC foi publicado e executado com sucesso. Os workflows de plan/deploy ainda não foram publicados ou disparados. A existência do arquivo deploy não representa autorização para executá-lo.

## Preparação e roteiro da palestra (somente após autorização e deploy)

Criar três usuários fictícios: `demo-a-exporter`, `demo-a-reader`, `demo-b-exporter`. Executar manualmente, com sessão administrativa temporária (por exemplo AWS SSO), substituindo o pool ID pelo output Terraform:

```bash
python scripts/create_demo_user.py --pool-id POOL_ID --username demo-a-exporter --group tenant-a:exporter --confirm-create
python scripts/create_demo_user.py --pool-id POOL_ID --username demo-a-reader --group tenant-a:reader --confirm-create
python scripts/create_demo_user.py --pool-id POOL_ID --username demo-b-exporter --group tenant-b:exporter --confirm-create
```

O script pede a senha com getpass, não grava nem imprime senha/token. Essas operações escrevem no Cognito e não foram executadas. Em falha parcial, revisar o usuário antes de tentar novamente; o script não altera usuários preexistentes. Não guardar senhas em Terraform, histórico shell ou arquivos versionados.

Executar com `API_URL`/`CLIENT_ID` dos outputs (identificadores públicos), primeiro uma exportação normal e depois 20 exportações sequenciais:

```bash
python scripts/demo.py --api-url API_URL --client-id CLIENT_ID --username demo-a-exporter --exports 1
python scripts/demo.py --api-url API_URL --client-id CLIENT_ID --username demo-a-exporter --exports 20
python scripts/demo.py --api-url API_URL --client-id CLIENT_ID --username demo-a-reader --exports 1
python scripts/demo.py --api-url API_URL --client-id CLIENT_ID --username demo-b-exporter --exports 1
```

O script faz login com senha digitada, mantém JWT apenas em memória e imprime status/latência/correlação/contagem; não segue redirects e não imprime registros. Máximo de 20 exportações, pausa de 0,5 segundo entre chamadas; não é teste de carga.

1. Mostrar GETs e uma exportação com status 200, Lambda Errors em zero e duração normal nas métricas nativas AWS.
2. Repetir exportação com usuário autorizado: várias respostas 200 e ALLOW, cada uma com 20 registros fictícios contados. Saúde operacional pode continuar normal enquanto o padrão de uso merece investigação.
3. Comparar reader: leitura 200, exportação 403 com DENY. Trocar para tenant-b: somente sua partição. Tentativas de selecionar tenant no corpo/query retornam 400.
4. Mostrar logs de negócio. `sum(record_count)` mede volume de exportações simulado, **não registros únicos nem exfiltração**. Vinte chamadas representam 400 contagens sobre os mesmos 20 registros.

CloudWatch Logs Insights, selecionando os dois log groups Lambda:

```sql
fields @timestamp, service, event, decision, tenant, record_count, correlation_id
| filter event = "export_completed"
| stats count(*) as exports, sum(record_count) as simulated_records by tenant, bin(1m)
```

```sql
fields @timestamp, service, event, decision, action, tenant, correlation_id
| filter event = "authorization"
| stats count(*) as decisions by service, decision, action, tenant, bin(1m)
```

```sql
fields @timestamp, service, event, decision, record_count, correlation_id
| filter correlation_id = "SUBSTITUA_PELO_UUID_DA_RESPOSTA"
| sort @timestamp asc
```

O MVP detecta visualmente o padrão, sem quotas de negócio por usuário, antifraude ou alertas automáticos. Isso é intencional para a palestra; controles de negócio e Datadog ficam para a segunda etapa. Cleanup também exige autorização explícita; não há TTL de infraestrutura nem destruição automática.
