# Datadog: métricas e logs das duas Lambdas

Destino US1 (`datadoghq.com`). A integração usa a extensão oficial ARM versão 104, fixada no Terraform, diretamente nas Lambdas. Não cria Forwarder, stack CloudFormation, role de leitura de toda a conta ou custom KMS key. Não é a integração de inventário AWS do Datadog: métricas/logs de API Gateway, Cognito e DynamoDB continuam na AWS nesta etapa.

## Segredo e permissões

A API Key foi criada e armazenada pelo proprietário em Secrets Manager. Terraform recebe somente o ARN `arn:aws:secretsmanager:us-east-1:290592125481:secret:beyond-green/datadog/api-key-UQuyPO`.

- O valor não é lido por Terraform, CI ou scripts de teste e não entra no state.
- Cada uma das duas roles de execução recebe somente `secretsmanager:GetSecretValue` nesse ARN exato.
- O deploy não recebe leitura do segredo. Recebe `lambda:GetLayerVersion` somente na versão oficial ARM 104 em us-east-1.
- A chave AWS gerenciada `aws/secretsmanager` dispensa uma chave KMS própria. Se o segredo usar outra chave, não ampliar acesso indiscriminadamente: revisar sua key policy.

## Coleta

A extensão coleta métricas de execução Lambda (`aws.lambda.enhanced.*`) e logs da aplicação. APM/traces, profiling, AppSec e captura de payloads ficam desativados. Não há wrapper Python nem alteração do handler.

Os únicos logs encaminhados são eventos JSON com `event` igual a `authorization`, `count_completed`, `export_completed` ou `request_failed`. Os logs originais continuam no CloudWatch por 7 dias. Não há subscrição de logs adicional que duplique envio. A aplicação continua usando allowlist de campos e não registra tokens, senhas, cabeçalhos ou corpos de requisição.

Tags: `env:demo`, `project:beyond-green`, `service:beyond-green-customers` e `service:beyond-green-reports`. O campo JSON `service` já existente conserva o nome lógico do serviço. Filtre pelo projeto e ambiente ao investigar ambos. `correlation_id` permanece nos logs e não vira tag de métrica de alta cardinalidade.

A estratégia de flush `end` envia a telemetria ao terminar cada invocação: adequada para uma palestra com poucas chamadas. Pode aumentar duração faturável. O segredo é cacheado pela extensão, com recarga de até uma vez por hora por ambiente ativo.

## Validação e uso

1. Executar o workflow de deploy, após o CI e a aprovação do environment GitHub.
2. O smoke test existente gera ALLOW/DENY, export fictício e correlação, sem imprimir tokens/senhas.
3. Em Logs Explorer: `env:demo project:beyond-green`, janela últimos 15 minutos.
4. Eventos: `@event:authorization @decision:DENY`, `@event:export_completed` ou `@correlation_id:<UUID>`.
5. Métricas: `aws.lambda.enhanced.invocations`, `aws.lambda.enhanced.errors` e `aws.lambda.enhanced.duration`, filtradas por projeto/ambiente. Erros Lambda representam falhas de execução, não decisões de autorização — esse contraste é parte da palestra.

Nenhum monitor envia mensagens automaticamente e nenhum teste de carga é agendado. O smoke test valida a aplicação na AWS; a ingestão no Datadog deve ser conferida separadamente na interface.

## Custo e reversão

Secrets Manager acrescenta cerca de US$ 0,40/segredo-mês, mais chamadas, antes de créditos/impostos. A extensão adiciona tempo/memória usados às invocações existentes. Não há Lambda extra, NAT, EC2 ou capacidade provisionada. A cobrança Datadog é separada e controlada pelo proprietário.

Para desativar, mudar `datadog_enabled` para `false` e aplicar o plano pelo fluxo normal. Isso remove layers, variáveis DD e permissões do segredo; mantém aplicação e CloudWatch. O segredo, criado fora do Terraform, não é apagado automaticamente.

Fontes: [extensão](https://docs.datadoghq.com/serverless/libraries_integrations/extension/), [configuração](https://docs.datadoghq.com/serverless/guide/agent_configuration/), [métricas](https://docs.datadoghq.com/serverless/aws_lambda/metrics/).
