# Preparação do estado e permissões de plan

## Situação verificada em 28/11/2026

- OIDC validado na [execução 46102908214](https://github.com/hemilynara/beyond-the-green-dashboard/actions/runs/46102908214): GitHub assumiu `beyond-green-github-deploy` e confirmou a conta `290592125481`.
- O repositório usa subjects imutáveis. O exemplo de trust foi corrigido com owner ID `109034626` e repository ID `1475111332`. Não substituir pela versão antiga sem IDs.
- Variável do repositório `TF_STATE_BUCKET` configurada com `beyond-green-tfstate-290592125481-us-east-1`.
- `aws-plan` e `aws-deploy` aceitam somente a branch `main`, mas não possuem required reviewers.
- `main` não tem branch protection nem regras efetivas retornadas pela API de rulesets.
- Não há credenciais AWS locais. O acesso validado existe dentro do runner GitHub, não nesta máquina. Nenhum segredo deve ser enviado ao chat.
- Bucket criado pelo console, após autorização, com nome `beyond-green-tfstate-290592125481-us-east-1`, SSE-S3, versionamento, ACLs desativadas e os quatro bloqueios públicos. Política de negação de HTTP salva e confirmada. Tags: Project=beyond-green, Environment=demo, ManagedBy=terraform.
- A role tinha zero políticas de permissões. Após confirmação final do usuário, a política inline `beyond-green-terraform-plan` foi criada e anexada pelo console. A AWS confirmou sucesso e a função passou a exibir uma política de permissões.
- Os recursos criados pelo console ainda não foram importados no estado Terraform do bootstrap. Não executar apply sobre eles antes de importar e revisar.

## Mudanças preparadas para aprovação

Root Terraform separado: `infra/bootstrap/`.

| Mudança | Configuração |
|---|---|
| Bucket | `beyond-green-tfstate-290592125481-us-east-1`, conta `290592125481`, região `us-east-1` |
| Acesso público | Todos os quatro bloqueios ligados |
| Propriedade | BucketOwnerEnforced; ACLs desativadas |
| Criptografia | SSE-S3 AES256, sem criar chave KMS |
| Versionamento | Habilitado; nenhuma expiração automática de versões |
| Transporte | Política nega HTTP |
| Exclusão | `force_destroy=false`, `prevent_destroy=true` no Terraform |
| IAM | Política inline `beyond-green-terraform-plan` na role GitHub já existente |

São sete recursos Terraform: o bucket, suas cinco configurações e uma política inline. Não há Lambda, Cognito, API ou dados de clientes nesse bootstrap. A role e seu provedor OIDC não são recriados. `prevent_destroy` protege operações Terraform enquanto a configuração existir; não impede um administrador de apagar o bucket fora do Terraform.

O bucket guarda somente estado e lock. A aplicação continua sem S3 para relatórios. Há custos S3 de armazenamento e requisições, incluindo versões anteriores do estado.

## Escopo da política

O arquivo `infra/bootstrap/plan-policy.json` é o conteúdo exato aplicado pelo Terraform e pode ser revisado independentemente.

- Permite GetObject/PutObject apenas em `beyond-green/demo.tfstate`.
- Permite GetObject/PutObject/DeleteObject apenas em `beyond-green/demo.tfstate.tflock`.
- ListBucket restrito ao prefixo `beyond-green/`; backend configurado para descobrir workspaces dentro de `beyond-green/workspaces/`. Apenas workspace `default` é suportado: não há acesso a outros arquivos de estado.
- Não permite DeleteObject no estado, DeleteObjectVersion, alterações da configuração do bucket, criação de recursos da aplicação, InvokeFunction, PassRole ou alterações IAM.
- Lê configurações das duas Lambdas, duas roles e tabela exatas. GetItem na tabela é necessário para ler os 40 itens fictícios gerenciados pelo Terraform.
- Cognito: leitura de configurações de pools na conta/região, com ID variável. API Gateway: leitura de `/apis`, `/apis/*` e `/tags/*` na região. Esses escopos incluem configurações de outros pools/APIs da região; estreitar para IDs concretos após criação quando possível.
- `logs:DescribeLogGroups` exige Resource `*`; limitado a `us-east-1`. Não concede leitura do conteúdo dos logs.

A política é de leitura da **aplicação**, mas escreve no estado e no lock. Acesso ao estado é sensível e exige proteção dos workflows. Políticas já anexadas à role podem ampliar essas permissões: revisar todas antes de anexar esta. Esta proposta não remove permissões existentes e não é uma permissions boundary. Após autorização explícita, a política de escrita `deploy-policy.json` também foi anexada. O job plan agora usa uma session policy STS para limitar essa sessão a leitura da aplicação e acesso ao estado, mesmo compartilhando a role de deploy.

Fontes: [backend S3 do Terraform](https://developer.hashicorp.com/terraform/language/backend/s3), [TLS no S3](https://docs.aws.amazon.com/AmazonS3/latest/userguide/UsingEncryptionInTransit.html), [permissões CloudWatch Logs](https://docs.aws.amazon.com/service-authorization/latest/reference/list_logs.html), [subjects OIDC GitHub](https://docs.github.com/en/actions/reference/security/oidc).

## Caminho recomendado: Terraform com sessão administrativa temporária

Executar a partir da raiz do checkout, com Terraform 1.11.4 e credenciais temporárias de um administrador autorizado (AWS SSO/CloudShell). Não usar a própria role de plan para conceder permissões a si mesma. Nenhum desses comandos conectados à AWS foi executado nesta preparação.

Antes de criar: conferir no S3 se já existe um bucket apropriado. Se o nome proposto estiver em uso por outra conta, escolher um nome e atualizar conjuntamente bootstrap, política e backend antes da aprovação. Se o bucket já existir nesta conta, importar e revisar o plano, sem recriá-lo ou substituir sua configuração às cegas.

```bash
terraform -chdir=infra/bootstrap init -input=false -lockfile=readonly
terraform -chdir=infra/bootstrap plan -input=false -out=bootstrap.tfplan
```

Revisar o plano conectado à AWS, incluindo qualquer recurso preexistente. Somente após autorização explícita para criar o bucket e anexar a política:

```bash
terraform -chdir=infra/bootstrap apply -input=false bootstrap.tfplan
```

O bootstrap usa estado local, ignorado no Git. Guardá-lo em armazenamento privado e durável, especialmente se usar CloudShell. Não enviá-lo ao chat, versioná-lo ou misturá-lo com `beyond-green/demo.tfstate`. A migração futura do bootstrap exige backend próprio e permissões administrativas separadas; o GitHub não deve poder escrever nesse estado.

## Alternativa pelo console AWS

Utilizar este caminho apenas após autorização e se não houver sessão Terraform administrativa disponível. Não executar também o apply do bootstrap sobre os recursos criados manualmente: primeiro importar e revisar.

1. Conferir a conta `290592125481`. Em **S3 → Criar bucket**, escolher bucket de uso geral em **us-east-1** e nome `beyond-green-tfstate-290592125481-us-east-1`.
2. Manter **ACLs desabilitadas / Bucket owner enforced** e **Bloquear todo o acesso público**.
3. Habilitar **Versionamento** e manter **Criptografia SSE-S3**. Não habilitar Object Lock: o locking do Terraform é um objeto `.tflock`, não a retenção WORM do S3.
4. Criar o bucket. Em **Permissões → Política do bucket**, salvar:

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Sid": "DenyInsecureTransport",
    "Effect": "Deny",
    "Principal": "*",
    "Action": "s3:*",
    "Resource": [
      "arn:aws:s3:::beyond-green-tfstate-290592125481-us-east-1",
      "arn:aws:s3:::beyond-green-tfstate-290592125481-us-east-1/*"
    ],
    "Condition": {"Bool": {"aws:SecureTransport": "false"}}
  }]
}
```

Aqui `Principal: "*"` faz parte de uma **negação de HTTP a todos**; não concede acesso público e não é o subject OIDC da trust policy.

5. Em **IAM → Funções → beyond-green-github-deploy → Permissões**, revisar as políticas existentes. Em **Adicionar permissões → Criar política em linha → JSON**, colar o conteúdo completo de `infra/bootstrap/plan-policy.json`. Nome: `beyond-green-terraform-plan`. Nesta etapa é uma política de permissões, não a aba Relações de confiança; não contém Principal.
6. Conferir bucket, região, versionamento, criptografia, bloqueio público e política salvos.

Para adotar no Terraform recursos criados manualmente, com sessão administrativa:

```bash
terraform -chdir=infra/bootstrap init -input=false -lockfile=readonly
terraform -chdir=infra/bootstrap import aws_s3_bucket.state beyond-green-tfstate-290592125481-us-east-1
terraform -chdir=infra/bootstrap import aws_s3_bucket_public_access_block.state beyond-green-tfstate-290592125481-us-east-1
terraform -chdir=infra/bootstrap import aws_s3_bucket_ownership_controls.state beyond-green-tfstate-290592125481-us-east-1
terraform -chdir=infra/bootstrap import aws_s3_bucket_versioning.state beyond-green-tfstate-290592125481-us-east-1
terraform -chdir=infra/bootstrap import aws_s3_bucket_server_side_encryption_configuration.state beyond-green-tfstate-290592125481-us-east-1
terraform -chdir=infra/bootstrap import aws_s3_bucket_policy.https_only beyond-green-tfstate-290592125481-us-east-1
terraform -chdir=infra/bootstrap import aws_iam_role_policy.terraform_plan beyond-green-github-deploy:beyond-green-terraform-plan
terraform -chdir=infra/bootstrap plan -input=false
```

Import escreve no estado local; não faz apply dos recursos. Revisar eventuais diferenças, inclusive tags, antes de autorizar ajustes.

## Depois do bootstrap

1. Proteger `main` e configurar reviewers para os environments conforme os recursos disponíveis e o fluxo do repositório. Não conceder acesso ao estado a código de PR não revisado. Não aprovar automaticamente deployments pelo agente.
2. Definir variável de repositório GitHub `TF_STATE_BUCKET=beyond-green-tfstate-290592125481-us-east-1` (não é segredo).
3. Após autorização de publicação, publicar aplicação, Terraform, lock files e workflow plan. O arquivo `aws-oidc-check.yml` é o único workflow publicado até aqui. O workflow de deploy permanece sem execução.
4. Disparar `Terraform plan` manualmente em `main`, aprovar o environment quando solicitado e revisar o resultado. Esse plan não cria a aplicação, mas utiliza um objeto de lock temporário no S3.
5. Se houver AccessDenied, identificar a ação e o recurso exatos antes de ajustar a política; não substituir por AdministratorAccess.
6. Preparar permissões de escrita e revisar o plan para um deploy futuro, mediante aprovação separada.

## Validação nesta etapa

33 testes Python aprovados (7 novos cobrindo limites da política, prefixos, regiões e trust imutável). Terraform validate/fmt e testes com provider AWS simulado aprovados para os dois roots. Bootstrap: um cenário com 6 assertions; aplicação: um cenário com 7 assertions. Nenhum apply/destroy foi executado. O bucket foi criado pelo console com autorização. O editor de política IAM não apresentou erros, avisos ou sugestões após carregar o JSON; a tela de resumo mostrou um aviso genérico sobre combinações sem efeito de ações/recursos/condições, ainda sem confirmação de permissões efetivas. A criação da política foi confirmada pela AWS; suas permissões efetivas ainda precisam ser exercitadas pelo plan. O plan AWS ainda depende da variável de bucket, publicação e autenticação adequadas.

## Estimativa de custo do bootstrap

Preços consultados em 28/11/2026, S3 Standard us-east-1: US$ 0,023/GB-mês, US$ 0,005/1.000 PUT/COPY/POST/LIST e US$ 0,0004/1.000 GET. Exemplo com 0,1 GB somando todas as versões, 1.000 operações de escrita/listagem e 1.000 leituras: US$ 0,0077/mês, antes de impostos e eventual transferência. IAM não tem cobrança adicional. Não depende de Free Tier.

É uma estimativa apenas deste bootstrap, não um limite de gasto nem uma estimativa da conta inteira. Versões antigas acumulam armazenamento; não configuramos expiração automática para preservar recuperação do estado. Aplicação ainda sem deploy.

Fontes: [S3 pricing](https://aws.amazon.com/s3/pricing/), [catálogo público S3 us-east-1](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonS3/current/us-east-1/index.json), [IAM FAQs](https://aws.amazon.com/iam/faqs/).

## Ajustes constatados na integração AWS

- O provider exige `cognito-idp:GetUserPoolMfaConfig` ao ler o pool; incluído na política de plan.
- A conta exige manter ao menos 10 execuções Lambda não reservadas e recusou a reserva de 5 por função. A aplicação usa concorrência compartilhada, com limites explícitos na API e DynamoDB. Não foi solicitada ampliação de quota.
- CreateStage com tags exigiu `apigateway:TagResource`, mas o validador IAM não reconheceu essa ação. Apenas o estágio usa provider sem default_tags; a API permanece marcada.
- A ativação de logs exige as permissões de log delivery documentadas pela AWS, inclusive PutResourcePolicy com Resource `*`, limitadas a us-east-1. O destino continua sendo o log group do projeto.
- Bootstrap criado via console ainda precisa de importação administrativa no seu estado próprio. Não executar apply do bootstrap antes dessa importação. O estado da aplicação está no S3 e é independente.
