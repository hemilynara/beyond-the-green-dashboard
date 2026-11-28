# MVP provisionado — 28/11/2026

Conta `290592125481`, região `us-east-1`.

| Item | Valor |
|---|---|
| API | https://uhagpbz9ni.execute-api.us-east-1.amazonaws.com/ |
| Cognito pool | `us-east-1_2zj0N7wW5` |
| Cognito client público (sem segredo) | `7e9tu553pn0cn0sqgphersv5jl` |
| DynamoDB | `beyond-green-customers` |
| Lambdas | `beyond-green-customers`, `beyond-green-reports` |
| Estado S3 | `s3://beyond-green-tfstate-290592125481-us-east-1/beyond-green/demo.tfstate` |
| Commit da aplicação implantada | `50ae1da6ef309e075767f187004e4a96b66aeb1a` |

A raiz da API não tem página web. Os endpoints `GET /customers`, `GET /customers/{id}` e `POST /reports/export` exigem access token Cognito. Uma chamada sem autenticação a `/customers` retorna 401.

## Evidência de execução

- [Plan inicial](https://github.com/hemilynara/beyond-the-green-dashboard/actions/runs/46104663645): 69 recursos Terraform, incluindo 40 itens fictícios. Zero alterações ou exclusões nesse plano inicial.
- [Deploy concluído](https://github.com/hemilynara/beyond-the-green-dashboard/actions/runs/46105515145): sucesso. Última execução adicionou o estágio restante; os demais recursos foram criados nas execuções anteriores e mantidos no estado remoto.
- Duas tentativas anteriores revelaram permissões auxiliares e limitação de quota. O pool e as Lambdas marcados pelo Terraform como criação incompleta foram substituídos durante a correção; o pool temporário inicial foi excluído. Nenhum dado real foi usado.
- [Plan após deploy](https://github.com/hemilynara/beyond-the-green-dashboard/actions/runs/46105652802): **No changes**; infraestrutura corresponde à configuração, usando sessão limitada de plan.
- 37 testes unitários passaram no CI e localmente. Terraform com mocks: 8 assertions da aplicação e 6 do bootstrap.
- 12 verificações reais passaram: autenticação obrigatória, rejeição de ID token, isolamento e consulta individual nos dois tenants, reader sem export, usuário sem grupo negado, tenant injetado rejeitado, export fictício com contagem 20, correlação da resposta e ALLOW/DENY correlacionados entre as duas Lambdas.
- Os quatro usuários temporários do smoke test foram removidos. Senhas e tokens existiram apenas em memória; não foram publicados ou guardados no estado Terraform.

## Operação e segurança

- OIDC em todos os workflows AWS; nenhuma access key permanente.
- Plan usa session policy STS para não herdar as permissões de escrita da role compartilhada. Pode escrever apenas estado/lock dentro do escopo definido.
- Environments `aws-plan` e `aws-deploy` restritos a `main`, com revisão obrigatória por `hemilynara`, sem bypass administrativo. Autoaprovação pelo próprio usuário é permitida por ser projeto individual. Próximas execuções AWS aguardam aprovação no GitHub.
- `main` protegida: mudanças por PR, check `validate` obrigatório, histórico linear, conversas resolvidas, sem force push/exclusão, inclusive para administradores. Não exige aprovação de terceiro no PR (projeto individual).
- Deploy manual exige `APPLY` e SHA completo de `main`. Usuário autorizou este provisionamento explicitamente no chat.
- Runtime: customers lê somente a tabela do projeto; reports invoca somente customers; logs restritos aos respectivos grupos.
- Cognito Lite com cadastro administrativo, quatro grupos tenant/permissão, sem SMS/e-mails no teste.
- Estado S3 privado, versionado, SSE-S3, HTTPS obrigatório.
- Logs retidos por 7 dias; nenhum Datadog.
- API 1 req/s por rota, burst 5; DynamoDB máximo 10 unidades de leitura e 5 de escrita sob demanda; Lambda 128 MB, concorrência compartilhada por limitação da quota da conta.
- Estágio sem tags para contornar a inconsistência de autorização de TagResource; API principal mantém tags do projeto.

## Uso na palestra

Crie um usuário fictício permanente com `scripts/create_demo_user.py` em uma sessão administrativa temporária. A senha é solicitada interativamente e não é persistida pelo script. Grupos de exemplo: `tenant-a:reader` e `tenant-a:exporter`. Nenhum usuário de demonstração permanente foi criado automaticamente.

Use `scripts/demo.py` com API/client acima e username; informe a senha no prompt. A opção `--exports` aceita 1 a 20 e nunca cria arquivos ou envia dados para um destino externo.

## Limites e manutenção

Veja `COSTS.md`: cenário de 10.000 chamadas mensais tem estimativa abaixo de US$ 1/mês; não é um teto nem medição da fatura. Não há alerta financeiro ou desligamento automático.

O estado da aplicação está no S3. O bootstrap foi criado pelo console e ainda não foi importado no estado administrativo separado do Terraform; os comandos de importação estão em `BOOTSTRAP.md`. Não executar apply daquele root sobre recursos existentes sem importação. As políticas de deploy foram anexadas pelo console; seu JSON está versionado.

Não há interface gráfica nem testes de carga contínuos. Os testes reais confirmam o cenário da demo; não constituem auditoria de segurança completa.
