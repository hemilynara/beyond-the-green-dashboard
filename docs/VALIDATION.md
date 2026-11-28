# Validação real concluída em 28/11/2026

- Deploy: https://github.com/hemilynara/beyond-the-green-dashboard/actions/runs/46105515145 — sucesso.
- 37 testes Python passaram no runner Python 3.12; Terraform validate e planos com mocks também passaram.
- 12 verificações reais de integração passaram: JWT obrigatório, ID token rejeitado, isolamento e consulta de cliente para ambos os tenants, exportação negada para reader, ausência de grupos negada, tentativa de informar tenant rejeitada, exportação fictícia com contagem 20, correlação na resposta e eventos ALLOW/DENY correlacionados entre serviços.
- Os 4 usuários de teste foram excluídos ao final; nenhum token ou senha foi gravado em logs, arquivos ou estado.
- Estado remoto S3 e locking usados pelo deploy; aplicação provisionada em us-east-1 na conta esperada.
- Detalhes atuais em `DEPLOYMENT.md`. As notas abaixo registram a validação local inicial, anterior ao provisionamento.

---

# Atualização após validação OIDC e preparação do bootstrap

OIDC validado na execução [46102908214](https://github.com/hemilynara/beyond-the-green-dashboard/actions/runs/46102908214). Somente esse workflow foi publicado; não houve provisionamento da aplicação.

Preparação local posterior: `infra/bootstrap/main.tf`, `infra/bootstrap/plan-policy.json`, `infra/bootstrap/.terraform.lock.hcl`, `infra/bootstrap/tests/state.tftest.hcl`, `tests/test_bootstrap.py` e `docs/BOOTSTRAP.md`. Atualizados backend da aplicação, exemplo de backend, exemplo de trust imutável, workflow plan e documentação. 33 testes Python e 2 cenários Terraform com mocks aprovados. A etapa não fez novas publicações, alterações IAM ou criação de bucket. Detalhes e pendências em `BOOTSTRAP.md`.

O registro abaixo descreve a primeira entrega e deve ser lido como histórico, anterior à publicação do workflow OIDC.

# Validação local — registro da implementação inicial

- Repositório base: `main`, commit `553bb44` (`Initial commit`).
- `README.md` preservado: `git diff --exit-code -- README.md` sem alterações.
- 26 testes Python aprovados (23 da aplicação e 3 dos workflows).
- Terraform 1.11.4: `fmt -check -recursive`, `validate` e `test` aprovados; 1 cenário de infraestrutura com 7 assertions, provider AWS simulado e `command=plan`.
- Checksum SHA256 do binário Terraform conferido com o manifesto HashiCorp. Provedores verificados pelo instalador Terraform e lock file gerado para `darwin_arm64` e `linux_amd64`.
- SHAs das quatro actions conferidos com suas tags nos repositórios oficiais.
- Compilação Python de `app/` e `scripts/` aprovada. O cache foi direcionado para a pasta temporária do trabalho após o sandbox impedir gravação no cache global do macOS.
- CLIs dos dois scripts verificadas com `--help`; sem autenticação ou chamadas AWS.
- Testes locais executados com Python 3.9.6, disponível nesta máquina. Runtime e CI configurados para Python 3.12; execução real nessa versão e no GitHub Actions ainda pendente.

## Cobertura relevante

Tenant autenticado nas consultas e chaves; impossibilidade de selecionar outro tenant via parâmetros; múltiplos tenants negados; token de identidade e claims ausentes negados; reader impedido de exportar; reautorização no serviço customers; correlação propagada; exportação só com contagem; entradas e erros sanitizados; limite de fixtures; logs ALLOW/DENY sem token/senha; deploy manual ligado ao SHA; PR sem credenciais AWS; actions fixadas por SHA; rotas JWT e permissões de runtime.

## Não executado e pré-requisitos

Nenhum commit, push, workflow remoto, STS real, plan conectado à AWS, apply, destroy, criação de usuário ou outro provisionamento foi executado. Nenhuma alteração de IAM, GitHub environments ou trust policy foi feita.

Antes da validação integrada: confirmar bucket S3 de estado e `TF_STATE_BUCKET`; verificar existência, trust e políticas da role `beyond-green-github-deploy`; configurar environments `aws-plan`/`aws-deploy` com proteção da main e reviewers; autorizar publicação e deploy. O teste simulado não prova integração JWT/IAM nem disponibilidade de quotas na conta.

## Arquivos adicionados

```text
.github/workflows/aws-oidc-check.yml
.github/workflows/terraform-plan.yml
.github/workflows/terraform-deploy.yml
.gitignore
app/common.py
app/customers.py
app/reports.py
docs/MVP.md
docs/VALIDATION.md
docs/oidc-trust.example.json
infra/main.tf
infra/.terraform.lock.hcl
infra/backend.hcl.example
infra/tests/security.tftest.hcl
requirements-dev.txt
scripts/create_demo_user.py
scripts/demo.py
tests/test_app.py
tests/test_workflows.py
```

Os 19 arquivos são novos e permanecem não versionados no checkout local. Arquivos gerados (`.terraform/`, `.build/`, caches) são ignorados pelo Git. Não há Datadog nesta etapa.
