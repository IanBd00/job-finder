# job-finder

Agente autônomo pessoal para **buscar vagas de emprego**, **avaliar aderência (fit)**, **adaptar o currículo para cada vaga (PDF ATS-friendly)** e **realizar inscrições automáticas com segurança** toda **segunda-feira** no Windows — integrado com **Skills do Antigravity**.

> **Status atual**: Planejamento arquitetural concluído. Nenhum código de aplicação foi implementado ainda; pronto para iniciar a **Fase 0** no computador pessoal.

## Arquitetura Resumida

- **Motor de IA (*Antigravity-First*)**: usa o próprio **Antigravity** (plano Google Pro, sem API paga) via `.agents/skills/` e **Antigravity Automations** como cérebro de avaliação e adaptação, orquestrando ferramentas CLI determinísticas em Python (com modo API/Task Scheduler opcional para evoluções futuras).
- **Stack**: Python 3.12+, Playwright, Pydantic, SQLite, Jinja2 + `pypdf`.
- **Currículo**: perfil mestre estruturado em YAML (`private/master_profile.yaml`) → adaptação validada (*Drafter → Reviewer* + validador determinístico anti-alucinação) → HTML/CSS → PDF A4 via Playwright Chromium.
- **Portais-alvo** *(prioridade Brasil + alcance global)*:
  - **Tier 1**: Greenhouse, Lever, Ashby, RemoteOK, We Work Remotely, LinkedIn (Easy Apply + roteamento para ATS).
  - **Tier 2**: Gupy, Programathor, GeekHunter, Vagas.com.
  - **Tier 3**: Indeed, Wellfound, Workday.
- **Segurança**: defesa contra *prompt injection* (`posting_guard.py`), validação de domínios ATS (`host_verifier.py`), sessões persistentes locais sem senhas no código e pausa segura (*Human-in-the-Loop*) diante de CAPTCHA/2FA.
- **Agendamento**: **Antigravity Automations** toda segunda-feira (padrão) ou **Windows Task Scheduler** no modo headless futuro.
- **Notificações**: relatório HTML local + resumo semanal enviado por **E-mail (SMTP/TLS)**.

## Documentação

- Plano técnico completo, diagramas e roadmap em fases: [docs/PLAN.md](docs/PLAN.md)
- Regras e instruções para agentes de IA (Antigravity): [AGENTS.md](AGENTS.md)

## Como iniciar no seu PC Windows em casa

1. Clone o repositório:
   ```powershell
   git clone https://github.com/IanBd00/job-finder.git
   cd job-finder
   ```
2. Garanta os pré-requisitos básicos instalados: **Python 3.12+**, **uv** (ou `pip`) e **Git**.
3. Abra a pasta no **Antigravity** e inicie a **Fase 0** seguindo [docs/PLAN.md](docs/PLAN.md).
