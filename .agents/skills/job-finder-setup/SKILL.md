---
name: job-finder-setup
description: Onboarding interativo do candidato no job-finder — verifica ambiente Windows, importa currículo atual (PDF/DOCX/texto), gera os arquivos locais privados em private/ e configura SMTP no .env sem nunca vazar dados pessoais ao Git.
---

# Skill: `job-finder-setup`

Use esta skill para configurar pela primeira vez (ou atualizar) o ambiente local e o perfil mestre do candidato no repositório `job-finder`.

## Regras Inegociáveis

1. **Zero vazamento de dados pessoais no Git**:
   - Escreva dados reais **apenas** em `private/` (`master_profile.yaml`, `preferences.yaml`, `answers_bank.yaml`, `portals.yaml`) e `.env`.
   - **Nunca** altere `config/*.example.yaml`, `AGENTS.md`, `docs/PLAN.md` ou código-fonte com dados reais do candidato.
2. **Modo Antigravity-First (sem API paga de LLM)**:
   - Não peça nem configure chaves de API externas de LLM (`OPENAI_API_KEY`, `GEMINI_API_KEY`, `ANTHROPIC_API_KEY`). O próprio Antigravity (plano Google Pro) atua como cérebro.
3. **Integridade factual (`master_profile.yaml`)**:
   - Transcreva apenas experiências, datas, tecnologias, formações e métricas confirmadas pelo candidato ou presentes no currículo fornecido. Se algo estiver ambíguo, pergunte antes de gravar.

## Passo a Passo

### 1. Verificar Ambiente Local (Windows)
Execute no terminal PowerShell do computador local:

```powershell
python --version
uv --version
git --version
```

- Se o ambiente virtual ainda não existir, crie e instale o pacote em modo editável:
  ```powershell
  uv venv --python 3.12
  uv pip install -e ".[dev]"
  ```

### 2. Coletar Currículo Atual e Preferências
Pergunte ao usuário:
1. O caminho local do currículo atual (PDF, DOCX ou texto colado) — ou ofereça entrevista guiada caso não tenha arquivo pronto.
2. Preferências principais para `private/preferences.yaml`:
   - Cargos-alvo e nível de senioridade.
   - Modalidades aceitas (`remote`, `hybrid`, `onsite`) e cidades/países prioritários.
   - Faixa salarial mensal (mínimo e alvo) e idiomas aceitos (`pt-BR`, `en`).
   - Empresas na blacklist (ex.: empregador atual).
   - Nota de corte inicial (sugestão: `75`) e teto conservador inicial por rodada (sugestão: `5`, `dry_run_default: true`).
3. Respostas padrão para `private/answers_bank.yaml` (autorização de trabalho no Brasil, aviso prévio, regime CLT/PJ, nível de inglês, pretensão salarial).
4. Dados da conta de e-mail **SMTP/TLS** para `.env` (ex.: Gmail com *App Password* de 16 caracteres, sem nunca exibir ou logar a senha depois de gravada).

### 3. Gerar Arquivos Privados Usando os Templates como Referência
- Leia os templates em `config/master_profile.example.yaml`, `config/preferences.example.yaml`, `config/portals.example.yaml`, `config/answers_bank.example.yaml` e `.env.example`.
- Crie os arquivos reais em `private/` e `.env` seguindo exatamente o schema Pydantic definido em `src/job_finder/config.py`.
- Mantenha datas no formato `YYYY-MM` (ou `present` para experiência atual).

### 4. Validar Tudo e Conferir Privacidade no Git
Execute:

```powershell
uv run job-finder init-db
uv run job-finder validate-config
uv run job-finder doctor
git status
```

**Checklist obrigatório antes de encerrar:**
- `job-finder validate-config` retornou **OK** para os 4 arquivos em `private/`.
- `job-finder doctor` confirmou Python 3.12+, SQLite inicializado e SMTP configurado.
- `git status` **não lista** nenhum arquivo de `private/`, `data/` ou `.env`.
