# Custos da demonstração

Estimativa para us-east-1 consultada em 28/11/2026. Não é orçamento, teto de cobrança nem medição da conta inteira.

## Cenário pequeno: 10.000 chamadas HTTP por mês

Hipóteses: até 20.000 invocações Lambda (export chama duas funções), 128 MB, média de 1 segundo por invocação, 50 MB de logs, até 20.000 unidades de leitura DynamoDB, 40 registros pequenos, 100 MB de versões do estado, 1.000 PUT/LIST e 1.000 GET do estado. Poucos usuários Cognito locais, sem envio de mensagens.

| Componente | Estimativa USD/mês |
|---|---:|
| HTTP API, US$ 1/milhão | 0,01 |
| Lambda ARM, computação e invocações | 0,038 |
| CloudWatch ingestão de 50 MB, US$ 0,50/GB | 0,025 |
| DynamoDB leituras e carga inicial | 0,003 |
| S3 estado e requisições | 0,008 |
| Cognito Lite, 4 usuários se franquia já esgotada | 0,022 |

Subtotal ilustrativo ~US$ 0,11, antes de impostos, transferência, armazenamento de logs e outras operações. Com essas hipóteses, uma margem de US$ 1/mês é confortável; não há garantia de limite de US$ 1. Free Tier/créditos podem reduzir a cobrança, mas não são necessários para essa estimativa. 10.000 chamadas/mês é muito menos que manter a API ocupada continuamente. Requisições externas, inclusive rejeitadas, podem gerar custos.

## Controles implementados

- Nenhum NAT Gateway, EC2, RDS, balanceador, VPC endpoint, domínio pago, KMS próprio ou Datadog.
- Lambda sem provisioned concurrency; memória de 128 MB; timeout de 5s/15s.
- HTTP API: 1 requisição/s por rota, burst 5. Throttling é best effort, não limite financeiro.
- DynamoDB sob demanda: máximo 10 unidades de leitura e 5 de escrita por segundo, sem backups PITR/streams/global tables.
- Retenção de logs de 7 dias; sem métricas detalhadas, Insights ou tracing pagos habilitados.
- Cognito Lite, cadastro somente administrativo; testes não enviam SMS/e-mail.
- Exports fictícios: somente contagem; não há arquivos S3 de exportação.
- Smoke test limitado; quatro usuários temporários removidos em finally. Não há teste de carga agendado.
- Estado S3 privado SSE-S3, sem KMS próprio ou replicação. Versões antigas são mantidas para recuperação e acumulam armazenamento.

A aplicação ociosa não reserva capacidade de computação faturável. Continuam existindo pequenos custos de armazenamento e operações. Não foi criado alerta financeiro automático nem mecanismo de desligamento por gasto. Revise Billing após o atraso normal de contabilização. A exclusão futura da aplicação deve ser autorizada; preservar o bucket de estado até concluir a remoção e guardar o histórico necessário.

Fontes oficiais: [API Gateway](https://aws.amazon.com/api-gateway/pricing/), [Lambda](https://aws.amazon.com/lambda/pricing/), [DynamoDB](https://aws.amazon.com/dynamodb/pricing/), [CloudWatch](https://aws.amazon.com/cloudwatch/pricing/), [Cognito](https://aws.amazon.com/cognito/pricing/), [S3](https://aws.amazon.com/s3/pricing/).

## Etapa Datadog

A integração direta nas duas Lambdas acrescenta o segredo existente no Secrets Manager (~US$ 0,40/mês mais leituras, antes de créditos/impostos) e a duração/memória consumidas pela extensão. A memória configurada continua 128 MB, sem provisioned concurrency. Não cria Forwarder, NAT ou outra função. A estimativa anterior descreve o MVP sem essa extensão; o overhead real deve ser medido. O custo Datadog é separado e administrado pelo proprietário. API Key não é lida pelo Terraform nem armazenada no state. Detalhes e reversão em `DATADOG.md`.
