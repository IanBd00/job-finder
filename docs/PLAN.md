# Plano de Arquitetura e Implementação — `job-finder`

## Objetivo e Visão Geral

Construir do zero, no repositório `IanBd00/job-finder`, um **agente autônomo de busca de vagas, adaptação de currículo e inscrição automática** executado toda **segunda-feira** no computador pessoal (**Windows**), combinando:

1. **Arquitetura *Antigravity-First* (usando seu plano Google Pro — custo extra zero de API)**: o próprio **Antigravity** (acionado toda segunda-feira via **Antigravity Automations** ou sob demanda via skills em `.agents/skills/`) atua como cérebro de raciocínio (*Fit Scoring*, *Drafter* e *Reviewer*), eliminando a necessidade de pagar por uma API externa de LLM.
2. **Ferramentas Determinísticas em Python + Playwright (CLI modular)**: comandos locais rápidos e auditáveis (`job-finder scrape`, `job-finder build-cv`, `job-finder apply`, `job-finder report`) cuidam de scraping, SQLite, segurança (`posting_guard`), renderização PDF, automação segura de browser e envio de e-mail — mantendo a porta aberta para plugar uma API externa (`llm/client.py`) ou Windows Task Scheduler no futuro, se desejar.
3. **Foco Brasil + Alcance Global**: suporte modular a LinkedIn, Gupy, GeekHunter, Programathor, Vagas.com, ATS internacionais (Greenhouse, Lever, Ashby, Workday) e agregadores globais (Indeed, Wellfound, RemoteOK, We Work Remotely).
4. **Geração de Currículo ATS-Friendly leve (sem LaTeX)**: perfil mestre estruturado em YAML (`private/master_profile.yaml`) → adaptação controlada com validação anti-alucinação (*Drafter/Reviewer*) → renderização HTML/CSS → PDF via Playwright Chromium + checagem de leitura ATS com `pypdf`.
5. **Notificações Semanais por E-mail**: envio automático via SMTP/TLS de resumo HTML com vagas aplicadas, alertas e fila de vagas aguardando ação humana.

---

## O que aproveitamos (e onde avançamos) em relação ao `ai-job-search`

| Aspecto | Referência (`ai-job-search`) | Nosso projeto (`job-finder`) |
|---|---|---|
| **Orquestração & LLM** | Interativo via Claude Code (`/scrape`, `/rank`, `/apply`) | **Antigravity-First**: usa o próprio Antigravity (plano Google Pro, sem API paga) via `.agents/skills/` + Automations toda segunda-feira, orquestrando ferramentas CLI Python (com modo API/Task Scheduler opcional no futuro) |
| **Geração de PDF** | LaTeX (`lualatex` / `xelatex` — pesado no Windows) | **YAML → HTML/CSS → PDF (Playwright)**, leve, sem dependências externas além do Chromium já usado na automação |
| **Segurança de Vagas** | `posting_guard.py` contra *prompt injection* + validação de host | **Mantido e aprimorado** como módulo core obrigatório antes de qualquer vaga chegar ao Antigravity/LLM |
| **Qualidade do CV** | Loop *Drafter / Reviewer* + validação ATS (`pypdf`) | **Mantido** com auditoria estrita de veracidade contra `master_profile.yaml` |
| **Inscrição** | Manual (gera os PDFs para o usuário subir) | **Auto-Apply via Playwright** com perfil autenticado local e parada segura (*Human-in-the-Loop*) diante de CAPTCHA/2FA |
| **Mercado-alvo** | Portais comunitários (foco inicial Europa/Global) | **Prioridade Brasil** (Gupy, LinkedIn BR, GeekHunter, Programathor, Vagas.com) + ATS e agregadores globais |

---

## Arquitetura Geral e Fluxo de Segunda-feira (*Antigravity-First*)

```mermaid
flowchart TD
    T["Gatilho: Segunda-feira 08:00 (Antigravity Automation ou Task Scheduler futuro)"] --> L["1. CLI: job-finder scrape (Lockfile + SQLite + Portais)"]
    L --> D["2. Deduplicacao Cross-Portal (job_key) + Security Gate (posting_guard + host_verifier)"]
    D -->|Flagged| FH["Quarentena / Alerta no Relatorio"]
    D -->|Clean| HF["3. Hard Filters (Blacklist, Cooldown Empresa, Remoto/Cidade, Salario)"]
    HF -->|Reprovada| SK["Status: SKIPPED"]
    HF -->|Aprovada| SC["4. Cerebro Antigravity / Plano Google Pro (Fit Score 0-100 + Analise de Gaps)"]
    SC -->|Abaixo do corte| LOW["Status: LOW_FIT"]
    SC -->|Acima do corte| DR["5. CV Drafter no Antigravity (Gera tailored_cv.yaml + Respostas)"]
    DR --> RV["6. CV Reviewer (Auditoria Anti-Alucinacao + Validacao Schema Pydantic)"]
    RV -->|Ajuste necessario| DR
    RV -->|Aprovado| PDF["7. CLI: job-finder build-cv (HTML/CSS para PDF + verify_pdf ATS)"]
    PDF --> AP["8. CLI: job-finder apply (Playwright + Sessao Persistente)"]
    AP -->|CAPTCHA / 2FA / Login / Pergunta Inedita| HITL["Status: NEEDS_HUMAN_ACTION (Screenshot + PDF pronto)"]
    AP -->|Submetida com sucesso| OK["Status: APPLIED (Comprovante + Screenshot + PDF arquivado)"]
    HITL --> REP["9. CLI: job-finder report --send-email (HTML Local + E-mail SMTP)"]
    OK --> REP
    FH --> REP
```

---

## Regras Críticas de Segurança, Privacidade e Confiabilidade

> [!CAUTION]
> **Risco de bloqueio de conta (especialmente LinkedIn e Gupy)**: Automação agressiva pode gerar suspensão temporária ou definitiva da conta. O sistema deve nascer com **limites rígidos (*rate limits*)**, atrasos aleatórios (*jitter*), limite máximo de candidaturas por execução (começar com `5` a `10` por segunda-feira) e **modo `--dry-run` obrigatório** ao testar cada portal pela primeira vez.

> [!WARNING]
> **CAPTCHA, Turnstile, 2FA e Proteções Anti-Bot**: O agente **nunca** deve tentar burlar CAPTCHAs, Cloudflare Turnstile ou verificações humanas. Sempre que um bloqueio desse tipo for detectado, o Playwright deve pausar aquela vaga com segurança, capturar um screenshot, salvar o PDF adaptado + respostas sugeridas e marcá-la como `NEEDS_HUMAN_ACTION` para finalização manual rápida via `job-finder review-blocked`.

> [!IMPORTANT]
> **Privacidade e Gestão de Credenciais (Git & Sessões)**:
> - **Nunca versione** dados pessoais, currículos reais, chaves de API, senhas SMTP, cookies ou banco SQLite (`private/`, `data/`, `.env`, `browser_profile/` estão bloqueados no `.gitignore`).
> - Evite salvar senhas de portais em texto puro: a autenticação usa um **perfil persistente do Playwright** (`%LOCALAPPDATA%\job-finder\browser_profile`), onde você faz login + 2FA manualmente uma única vez com `job-finder auth login <portal>`.
> - Credenciais SMTP (e eventuais chaves de API futuras) ficam em `.env` (ignorado pelo Git) ou no **Windows Credential Manager** via `keyring`.

> [!IMPORTANT]
> **Integridade do Currículo (Zero Alucinação)**: O *Reviewer* (além de checagens determinísticas em Python comparando empresas/datas/skills contra `private/master_profile.yaml`) deve bloquear qualquer candidatura caso o *Drafter* tente inventar tecnologias, cargos, datas, certificações ou métricas ausentes no perfil mestre. O papel da IA é **selecionar, priorizar e alinhar vocabulário real**, nunca fabricar experiência.

---

## Estrutura Proposta do Repositório

```text
job-finder/
├── AGENTS.md                           # Thin-pointer: regras e mapa do projeto para Antigravity
├── README.md                           # Guia de instalação e uso no Windows
├── pyproject.toml                      # Dependências (uv/pip), pytest, ruff, entrypoints CLI
├── .gitignore                          # Bloqueia private/, data/, .env, browser_profile/, logs/
├── .env.example                        # Template de variáveis (SMTP e LLM API opcional)
├── docs/
│   └── PLAN.md                         # Este plano de arquitetura e implementação
│
├── .agents/
│   └── skills/
│       ├── job-finder-setup/SKILL.md       # Importa CV atual -> gera master_profile.yaml
│       ├── job-finder-run/SKILL.md         # Orquestra ciclo semanal no Antigravity (Google Pro)
│       ├── job-finder-review/SKILL.md      # Revisa fila NEEDS_HUMAN_ACTION e relatório semanal
│       ├── job-finder-add-portal/SKILL.md  # Fluxo guiado para adicionar novo portal
│       └── job-finder-interview/SKILL.md   # Prep de entrevista com base no CV exato enviado
│
├── config/                             # Templates versionados (sem dados pessoais)
│   ├── master_profile.example.yaml
│   ├── preferences.example.yaml
│   ├── portals.example.yaml
│   └── answers_bank.example.yaml       # Respostas padrão (pretensão salarial, aviso prévio, etc.)
│
├── private/                            # [GITIGNORED] Seus dados reais no PC pessoal
│   ├── master_profile.yaml             # Fonte única da verdade da sua carreira
│   ├── preferences.yaml                # Filtros, blacklist, nota de corte, limites por portal
│   └── answers_bank.yaml               # Respostas estruturadas para formulários de candidatura
│
├── templates/
│   └── cv/
│       ├── ats_clean_pt.html.j2        # Template ATS-friendly em Português
│       ├── ats_clean_en.html.j2        # Template ATS-friendly em Inglês
│       └── styles.css                  # Tipografia limpa, 1 coluna, zero tabelas complexas
│
├── src/
│   └── job_finder/
│       ├── cli.py                      # CLI (Typer): scrape, build-cv, apply, report, auth, review-blocked, doctor
│       ├── config.py                   # Pydantic Settings + carregamento seguro de YAML/.env
│       ├── orchestrator.py             # Lockfile, fila SQLite e orquestração headless opcional
│       ├── db/
│       │   ├── models.py               # Schemas Pydantic + ORM/SQLite
│       │   └── repository.py           # Deduplicação, histórico, cooldown por empresa
│       ├── security/
│       │   ├── posting_guard.py        # Defesa contra prompt injection e texto invisível
│       │   └── host_verifier.py        # Validação de domínios de ATS/portais legítimos
│       ├── llm/                        # [OPCIONAL / FUTURO] Para modo headless sem Antigravity
│       │   └── client.py               # Abstração agnóstica (Gemini API / OpenAI / Ollama)
│       ├── portals/
│       │   ├── base.py                 # Interface BasePortalAdapter + detecção de bloqueios
│       │   ├── registry.py             # Registro dinâmico de adapters habilitados
│       │   ├── linkedin.py             # Busca + Easy Apply + detecção de redirecionamento ATS
│       │   ├── gupy.py                 # Busca Gupy + candidatura assistida/automática
│       │   ├── greenhouse.py           # API pública Greenhouse + form filler padronizado
│       │   ├── lever.py                # API pública Lever + form filler padronizado
│       │   ├── ashby.py                # Boards Ashby + form filler
│       │   ├── workday.py              # Fluxo Workday (com fallback seguro para criação de conta)
│       │   ├── br_boards.py            # GeekHunter, Programathor, Vagas.com
│       │   └── global_boards.py        # RemoteOK, We Work Remotely, Indeed, Wellfound
│       ├── scoring/
│       │   ├── hard_filters.py         # Filtros determinísticos pré-LLM
│       │   └── schemas.py              # Contratos Pydantic de FitEvaluation (usados pela skill e API)
│       ├── cv/
│       │   ├── validator.py            # Validação determinística anti-alucinação contra master_profile.yaml
│       │   ├── renderer.py             # Jinja2 HTML -> Playwright PDF (A4)
│       │   └── verify_pdf.py           # Checagem ATS (pypdf) + contagem de páginas
│       ├── appliers/
│       │   ├── browser.py              # Playwright persistent context + anti-crash/timeout
│       │   ├── block_detector.py       # Detecta CAPTCHA, Cloudflare, 2FA, sessão expirada
│       │   └── runner.py               # Executa submissão, salva evidências e trata fallback
│       └── reporting/
│           ├── html_report.py          # Gera relatório semanal visual local
│           └── notifier.py             # Notificações por E-mail (SMTP/TLS)
│
├── scripts/
│   └── windows/
│       ├── register_monday_task.ps1    # Opcional: Windows Task Scheduler (modo headless futuro)
│       ├── run_monday.ps1              # Wrapper de execução com log rotacionado e venv
│       └── healthcheck.ps1             # Verifica sessão ativa, SMTP e dependências
│
├── data/                               # [GITIGNORED] Gerado em tempo de execução
│   ├── job_finder.db                   # SQLite principal
│   ├── artifacts/                      # Subpastas por vaga: tailored_cv.yaml, cv.pdf, posting.txt, screenshot.png
│   └── reports/                        # Relatórios semanais (YYYY-MM-DD.html)
│
└── tests/                              # Suíte pytest (unitários + fixtures HTML + ATS)
```

---

## Detalhamento Técnico por Componente

### 1. Fundação, Modelos de Dados e Persistência (`db/` e `config/`)

O SQLite garante **idempotência** entre execuções de segunda-feira (nunca se candidatar duas vezes à mesma vaga, mesmo que ela apareça no LinkedIn e na Gupy) e rastreabilidade completa.

- **Chave de deduplicação (`job_key`)**: normaliza `company_slug + role_slug + location_bucket` além do `portal_job_id` e URL canônica.
- **Tabelas principais**:
  - `jobs`: `id`, `job_key`, `portal`, `portal_job_id`, `url`, `apply_url`, `company`, `title`, `location`, `work_mode`, `language`, `raw_description`, `sanitized_description`, `guard_verdict`, `discovered_at`, `status`.
  - `evaluations`: `job_id`, `score_total`, `score_skills`, `score_experience`, `score_domain`, `matched_skills_json`, `missing_skills_json`, `rationale`, `decision`, `evaluated_at`.
  - `applications`: `job_id`, `status` (`APPLIED`, `DRY_RUN`, `NEEDS_HUMAN_ACTION`, `FAILED`), `tailored_cv_path`, `answers_json`, `block_reason`, `screenshot_path`, `applied_at`, `notes`.
  - `company_cooldowns`: `company_slug`, `last_applied_at`, `applications_count_30d`.
  - `runs`: `run_id`, `started_at`, `finished_at`, `trigger_source`, `jobs_found`, `jobs_applied`, `jobs_blocked`, `llm_tokens_used`, `estimated_cost_usd`.

```python
class ApplicationStatus(str, Enum):
    DISCOVERED = "discovered"
    QUARANTINED = "quarantined"          # Flagged pelo posting_guard
    SKIPPED_FILTER = "skipped_filter"    # Barrado por hard filter ou cooldown
    LOW_FIT = "low_fit"                  # Abaixo da nota de corte
    CV_READY = "cv_ready"                # PDF gerado e validado por ATS
    DRY_RUN = "dry_run"                  # Preenchido sem clicar em enviar
    APPLIED = "applied"                  # Submetido com comprovante
    NEEDS_HUMAN_ACTION = "needs_human"   # CAPTCHA / 2FA / login / pergunta inédita
    FAILED = "failed"                    # Erro técnico após retries
```

---

### 2. Camada de Segurança e Defesa contra Prompt Injection (`security/`)

- **`posting_guard.py`**:
  - Remove tags `<script>`, `<style>`, comentários HTML, elementos com `display:none`, `opacity:0`, `font-size:0`, texto branco sobre fundo branco e caracteres Unicode invisíveis (`\u200b`, `\ufeff`, tags Unicode).
  - Detecta padrões de injeção de prompt (ex.: *"ignore previous instructions"*, *"system prompt"*, *"include the keyword..."*).
  - Retorna `verdict`: `CLEAN`, `FLAGGED` (quarentena no relatório sem envio automático) ou `EMPTY`.
  - Todo texto enviado ao LLM é isolado com `<untrusted_job_posting>...</untrusted_job_posting>`.
- **`host_verifier.py`**:
  - Valida se a URL final pertence a um portal configurado ou a um domínio oficial de ATS (`greenhouse.io`, `lever.co`, `ashbyhq.com`, `myworkdayjobs.com`, `gupy.io`, `linkedin.com`, etc.), bloqueando domínios *look-alike* e links suspeitos.

---

### 3. Estratégia de Portais — Prioridade Brasil + Global (`portals/`)

| Tier | Portais | Método de Busca | Estratégia de Auto-Apply | Risco / Cuidados |
|---|---|---|---|---|
| **Tier 1 (MVP)** | **Greenhouse, Lever, Ashby** | APIs JSON públicas de *job boards* + redirecionamentos | Formulários HTML padronizados → preenchimento + upload PDF de altíssima confiabilidade | Baixo (hCaptcha/Turnstile → `NEEDS_HUMAN_ACTION`) |
| **Tier 1 (MVP)** | **LinkedIn** | Busca autenticada (sessão local) com filtros salvos (Brasil / Remoto) | **Easy Apply** nativo via Playwright; vaga externa → extrai link real e delega ao adapter do ATS | **Alto risco de ban**: limite baixo (5–8/execução), *jitter* humano, zero raspagem em massa |
| **Tier 1 (MVP)** | **RemoteOK, We Work Remotely** | API JSON / RSS oficiais | Extrai link da empresa e delega para adapter ATS ou fila assistida | Muito baixo |
| **Tier 2 (Brasil)** | **Gupy** | API pública de busca (`portal.api.gupy.io`) + filtros BR | Sessão persistente na conta Gupy; aproveita perfil preenchido, sobe PDF adaptado e responde perguntas do `answers_bank.yaml` | Médio: testes comportamentais/lógicos → `NEEDS_HUMAN_ACTION` |
| **Tier 2 (Brasil)** | **Programathor, GeekHunter, Vagas.com** | Scraping estruturado + sessão persistente | Candidatura em 1 clique / formulário simples usando perfil autenticado + PDF adaptado | Médio (validar parsers com snapshots HTML) |
| **Tier 3 (Expansão)** | **Indeed, Wellfound, Workday** | Busca via Playwright / feeds | **Workday**: preenche campos e pausa em `NEEDS_HUMAN_ACTION` se exigir criação de conta/verificação de e-mail; **Indeed/Wellfound**: pausa segura diante de Cloudflare | Alto em proteções anti-bot |

```python
class BasePortalAdapter(ABC):
    name: str
    requires_auth: bool = False

    @abstractmethod
    async def search(self, query: SearchQuery, limit: int) -> list[RawJobSummary]:
        """Busca novas vagas respeitando rate-limits."""

    @abstractmethod
    async def fetch_details(self, summary: RawJobSummary) -> RawJobDetail:
        """Obtém descrição completa e URL real de candidatura."""

    @abstractmethod
    async def apply(
        self,
        job: JobPosting,
        cv_pdf_path: Path,
        answers: dict[str, str],
        dry_run: bool = False,
    ) -> ApplyResult:
        """Preenche e submete candidatura, parando com segurança se detectar bloqueio."""
```

---

### 4. Avaliação de Fit e Adaptação de Currículo (`scoring/` e `cv/`)

1. **Hard Filters Determinísticos (`scoring/hard_filters.py`)**: blacklist de empresas, cooldown por empresa, modelo de trabalho incompatível, senioridade fora da faixa, idioma (executados dentro de `job-finder scrape`, antes de enviar qualquer vaga ao Antigravity).
2. **Fit Scorer (*Antigravity / Plano Google Pro* + `scoring/schemas.py`)**: o Antigravity avalia as vagas sanitizadas retornadas por `job-finder scrape` seguindo o contrato Pydantic de `FitEvaluation` (0–100 ponderado por Hard Skills 45%, Experiência/Senioridade 30%, Domínio/Contexto 15% e Condições/Localização/Idioma 10%) e grava o resultado via CLI (`job-finder save-eval`).
3. **Drafter (*Antigravity*)**: para cada vaga acima da nota de corte, gera `data/artifacts/<job_id>/tailored_cv.yaml` no idioma da vaga (PT-BR ou EN), priorizando projetos/experiências reais aderentes de `private/master_profile.yaml` e respostas curtas a partir de `private/answers_bank.yaml`.
4. **Reviewer (*Antigravity* + `cv/validator.py`)**: dupla camada anti-alucinação — auditoria semântica (*Reviewer* evitando *echo traps*) somada ao validador determinístico `cv/validator.py` que garante em código que todas as empresas, datas, formações e skills do `tailored_cv.yaml` existem no `private/master_profile.yaml`.
5. **Renderer + Verificação ATS (`cv/renderer.py` + `cv/verify_pdf.py`)**:
   - Acionado via `job-finder build-cv <job_id>` (que roda `validator.py` → `renderer.py` → `verify_pdf.py`).
   - **Decisão confirmada: YAML → Jinja2 HTML/CSS → PDF via Playwright Chromium** (`page.pdf(format="A4", print_background=True)`), evitando falhas de compilação de LaTeX (`MiKTeX`/`TinyTeX`) em execuções autônomas no Windows e mantendo a arquitetura extensível caso deseje plugar outro renderer no futuro.
   - `verify_pdf.py` valida com `pypdf` a extração limpa de texto (legibilidade ATS) e o limite de páginas (`<= 2`).

---

### 5. Motor de Auto-Apply Seguro (`appliers/`)

- **Perfil persistente local**: `%LOCALAPPDATA%\job-finder\browser_profile`.
- **Login inicial sem senhas no código**: `job-finder auth login <portal>` abre navegador visível para login + 2FA uma única vez.
- **Detector de bloqueios (`block_detector.py`)**: identifica reCAPTCHA, hCaptcha, Cloudflare Turnstile, Arkose Labs, sessão expirada, 2FA, perguntas abertas desconhecidas ou testes externos → pausa com segurança, salva screenshot + PDF pronto, registra `NEEDS_HUMAN_ACTION` e segue para a próxima vaga.
- **Revisão rápida**: `job-finder review-blocked` apresenta URL, motivo, caminho do PDF e respostas sugeridas.

---

### 6. Agendamento de Segunda-feira no Windows (`Antigravity Automations` + `scripts/windows/`)

- **Modo Padrão (*Antigravity-First*, sem API paga)**: configure uma **Automation no Antigravity** toda segunda-feira às 08:00 invocando a skill `job-finder-run`. Assim, o próprio Antigravity (usando seu plano Google Pro) executa o fluxo completo chamando os comandos determinísticos da CLI Python (`scrape` → avalia/adapta → `build-cv` → `apply` → `report --send-email`).
- **Modo Headless Opcional (evolução futura)**: se um dia quiser rodar sem o Antigravity aberto (ou migrar para mini-PC/VPS/Docker), basta ativar `llm/client.py` com uma chave de API ou Ollama local e registrar a tarefa no **Windows Task Scheduler** (`scripts/windows/register_monday_task.ps1` com `-StartWhenAvailable`, lockfile anti-duplicação e logs rotacionados):

```powershell
$Action = New-ScheduledTaskAction `
    -Execute "powershell.exe" `
    -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$PSScriptRoot\run_monday.ps1`""

$Trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday -At 08:00AM

$Settings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Hours 2) `
    -MultipleInstances IgnoreNew

Register-ScheduledTask `
    -TaskName "JobFinder-Weekly-Monday" `
    -Action $Action `
    -Trigger $Trigger `
    -Settings $Settings `
    -Description "Executa busca semanal de vagas, adaptacao de CV e candidaturas automaticas (modo headless opcional)."
```

---

### 7. Integração com Skills do Antigravity (`.agents/skills/` + `AGENTS.md`)

1. **`job-finder-setup`**: lê seu currículo atual (PDF/DOCX) e gera `private/master_profile.yaml`, `private/preferences.yaml` e `private/answers_bank.yaml`.
2. **`job-finder-run`**: **coração do modo Antigravity-First** — dispara `job-finder scrape`, avalia fit e gera/audita `tailored_cv.yaml` usando o próprio modelo do Antigravity (plano Google Pro), chama `build-cv`, `apply` (com suporte a `--dry-run`) e `report --send-email`.
3. **`job-finder-review`**: revisa o relatório semanal, vagas em `NEEDS_HUMAN_ACTION` e atualiza status de retornos (*entrevista*, *rejeitado*, *oferta*).
4. **`job-finder-add-portal`**: fluxo padronizado para implementar e testar novos adapters de portais.
5. **`job-finder-interview`**: preparação para entrevista usando a descrição arquivada + o PDF/YAML exato enviado naquela candidatura.

---

### 8. Relatório Semanal e Notificações por E-mail (`reporting/`)

- Ao final de cada execução, gera `data/reports/YYYY-MM-DD.html` e envia um **e-mail resumo via SMTP/TLS** (`smtplib` + `EmailMessage`).
- Credenciais SMTP (`SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `EMAIL_TO` e *App Password*) ficam exclusivamente no `.env` (gitignored) ou no **Windows Credential Manager** (`keyring`).
- Conteúdo do e-mail: resumo executivo + tabela de vagas `APPLIED` + fila `NEEDS_HUMAN_ACTION` (com motivo, link e caminho do PDF pronto) + alertas do `posting_guard` + anexo opcional do relatório HTML.

---

## Roadmap de Implementação por Fases

### Fase 0 — Fundação do Repositório e Perfil Mestre
- Inicializar projeto Python (`uv` + `pyproject.toml`), templates `config/*.example.yaml`, `.env.example` e estrutura `src/job_finder/`.
- Implementar schemas Pydantic e camada SQLite (`db/models.py`, `db/repository.py`).
- Criar a skill `.agents/skills/job-finder-setup/SKILL.md` para gerar `private/master_profile.yaml` a partir do currículo atual.

### Fase 1 — Segurança, Validação Anti-Alucinação e Geração de PDF (Offline / Sem Auto-Apply)
- Implementar `security/posting_guard.py` e `security/host_verifier.py`.
- Implementar `scoring/hard_filters.py`, `scoring/schemas.py`, `cv/validator.py`, `cv/renderer.py` (YAML → HTML/CSS → PDF via Playwright) e `cv/verify_pdf.py`.
- Criar a primeira versão da skill `.agents/skills/job-finder-run/SKILL.md` para o Antigravity (plano Google Pro) avaliar e adaptar 5–10 vagas reais coladas manualmente e gerar os PDFs via `job-finder build-cv`.

### Fase 2 — Portais Tier 1 + Modo `--dry-run`
- Implementar `BasePortalAdapter`, `appliers/browser.py` (`job-finder auth login`) e `appliers/block_detector.py`.
- Implementar adapters: **Greenhouse**, **Lever**, **Ashby**, **RemoteOK/WWR** e **LinkedIn (busca + Easy Apply + roteador de ATS)**.
- Rodar em `--dry-run` (captura screenshot antes do botão final sem submeter) para validar seletores e preenchimento.

### Fase 3 — Auto-Apply Controlado, Gupy, E-mail Semanal e Agendamento
- Implementar adapter **Gupy** e **Programathor / GeekHunter / Vagas.com** (Tier 2).
- Habilitar submissão real com teto inicial conservador (`5–10` vagas/semana).
- Implementar `reporting/html_report.py`, `reporting/notifier.py` (SMTP/TLS) e `job-finder review-blocked`.
- Configurar a **Automation de segunda-feira no Antigravity** (usando a skill `job-finder-run`) e criar as skills restantes em `.agents/skills/`.

### Fase 4 — Expansão & Evoluções Futuras
- Adicionar adapters Tier 3 (**Indeed**, **Wellfound**, **Workday** com fallback assistido).
- Evoluções opcionais: módulo `llm/client.py` + `scripts/windows/register_monday_task.ps1` (caso queira rodar headless fora do Antigravity), leitura de e-mails (Gmail/IMAP) para rastrear convites de entrevista automaticamente, métricas de conversão por portal/template e empacotamento Docker para eventual migração para servidor/VPS.

---

## Estratégia de Verificação

### Testes Automatizados (`pytest`)
- `test_posting_guard.py` (HTML oculto, Unicode invisível, *prompt injection*)
- `test_host_verifier.py` (ATS oficiais vs. domínios *look-alike*)
- `test_deduplication.py` (`job_key` cross-portal + cooldown por empresa)
- `test_cv_pipeline.py` (validador determinístico anti-alucinação `cv/validator.py` + extração ATS com `pypdf` + contagem de páginas)
- `test_portals_parsing.py` (parsers com snapshots HTML locais)
- `test_email_notifier.py` (montagem HTML/texto + resiliência a falhas de SMTP)

### Verificação Manual no Windows
1. `job-finder doctor` (Python, Playwright Chromium, teste SMTP `job-finder notify test`, YAMLs em `private/`, sessões ativas).
2. Inspeção visual de 3 PDFs gerados (PT-BR e EN) a partir da skill `job-finder-run`.
3. Execução ponta a ponta em `--dry-run` (limite 3 vagas) + conferência dos screenshots e e-mail de teste.
4. Validação de parada segura (`NEEDS_HUMAN_ACTION`) diante de CAPTCHA/pergunta desconhecida.
5. Disparo teste da **Antigravity Automation** de segunda-feira verificando logs, relatório HTML em `data/reports/` e recebimento do e-mail.

---

## Evolução Futura e Metas de Longo Prazo (App PWA + Servidor OCI)

> [!NOTE]
> Esta seção registra metas futuras de produto após a consolidação das Fases 0–4 no computador pessoal, **sem alterar** o escopo nem a ordem das fases estruturadas acima.

### Visão da Evolução
Transformar o `job-finder` em um **App PWA** acessível pelo celular e desktop, hospedado em servidor próprio na **Oracle Cloud Infrastructure (OCI)**, permitindo acompanhar candidaturas, baixar PDFs adaptados, receber alertas e destravar vagas em `NEEDS_HUMAN_ACTION` de qualquer lugar.

### Arquitetura-Alvo para o PWA na OCI
- **API Backend (`FastAPI`)**: camada HTTP/WebSocket sobre os mesmos serviços e repositório de dados do `src/job_finder/`, sem duplicar regra de negócio da CLI.
- **Frontend PWA**: interface web instalável (`manifest.json` + Service Worker + Web Push opcional) servida com **HTTPS** via Nginx/Caddy.
- **Boas práticas que facilitam essa transição desde o início**: manter a lógica de negócio desacoplada da CLI (`cli.py` apenas como camada fina chamando funções/serviços puros).

### Considerações Técnicas na OCI
1. **IP de Datacenter vs. Portais Restritivos (Arquitetura Híbrida)**:
   - LinkedIn, Gupy e Indeed costumam acionar mais CAPTCHAs/bloqueios em IPs de nuvem (OCI) do que em IPs residenciais.
   - **Estratégia recomendada**: manter na **OCI (24/7)** o PWA, API, banco de dados, geração de PDFs e coleta via APIs públicas (Greenhouse, Lever, Ashby, RemoteOK, API pública da Gupy), podendo conectar um **worker local residencial** (ex.: via Tailscale) apenas para execuções autenticadas do Playwright nos portais mais sensíveis.
2. **Recursos da Instância OCI (ARM64 / RAM)**:
   - Em instâncias **Ampere A1 (`linux/arm64`)**, o stack completo (FastAPI + PWA + Playwright Chromium em Docker) roda com folga de memória.
   - Em instâncias com 1 GB de RAM (`E2.1.Micro`), priorizar rodar na OCI apenas API + PWA + banco, mantendo o Chromium fora da VM ou migrando para Ampere.
3. **Motor de IA em Modo Servidor**:
   - Para execuções autônomas 100% na OCI sem o Antigravity aberto, ativar o módulo opcional `llm/client.py` (ex.: Gemini API ou modelo local compatível com a memória disponível).
4. **Segurança e Proteção de Dados Pessoais**:
   - Expor o PWA apenas sob **HTTPS** com autenticação forte (ou acesso restrito via **Cloudflare Access / Tailscale**), mantendo SQLite em volume persistente (ou migrando para PostgreSQL caso evolua para multiusuário).

