# Contexto do Projeto: Attest.ai (Backend & AI)

## Resumo do Projeto
O `Attest.ai` é uma prova de conceito (PoC) para certificação técnica baseada em evidências. O candidato escolhe uma trilha técnica, resolve um desafio prático gerado por IA, executa a solução em ambiente isolado (Sandbox) e defende suas decisões técnicas em uma entrevista dual-AI.

## Objetivo
Garantir uma avaliação técnica imparcial, segura e infalsificável. O servidor Backend (API em FastAPI) é a autoridade máxima que gera desafios, executa soluções, calcula pontuações (scores inteiros de 0 a 100 via `ROUND_HALF_UP`) e emite certificações.

## Stack Técnica (Backend & AI)
- **Linguagem & Runtime:** Python 3.14
- **Framework Web:** FastAPI + Pydantic v2
- **Banco de Dados Relacional:** PostgreSQL + SQLAlchemy (Async) + Alembic
- **Cache & Sessões:** Redis + ioredis / redis-py
- **Sandbox de Execução SQL:** DuckDB em memória (processo isolado / sem acesso externo)
- **Integração IA:** `httpx.AsyncClient` conectando-se diretamente aos provedores Gemini (`gemini-3.5-flash-lite`) e Groq (`llama-3.3-70b-versatile`), sem SDKs pesados
- **Trilhas Suportadas (Enum `Track`):** `data_engineer`, `ai_engineer`, `full_stack_engineer`

## Regras de Código & Arquitetura
1. **Arquitetura em Camadas (ADR 0003):** Dependências apontam apenas para dentro: `presentation` -> `application` -> `domain` <- `infrastructure`.
2. **Separação de Instrução e Dados (BR-007):** Código do candidato é isolado em tags (`<candidate_code>`) no prompt da IA. Falhas na IA resultam em recusa/erro explícito, sem simulação ou nota inventada.
3. **Padrões de Dados & Tipagem:**
   - Identificadores em **UUID v4**.
   - Pontuações em números inteiros (0 a 100 com `ROUND_HALF_UP`).
   - Enum estrito `Track` em `src/domain/value_objects/track.py`.
   - Mypy em modo estrito (`mypy src`) e linting via `ruff check` + `ruff format`.
4. **Consultas de Referência Obrigatórias:**
   - Sempre consultar repositório e docs oficiais (`AGENTS.md`, `docs/PRD.md`, `CONTEXT.md`, `PRODUCT.md`, `docs/adr/`).
   - Foco de trabalho exclusivo no escopo de **Backend & AI Engine** (`apps/api/`).
5. **Regra de Atualização Deste Arquivo:**
   - Ao concluir uma etapa, atualizar **apenas as duas últimas linhas** deste arquivo (`01-context.md`) indicando o que ficou pronto e qual a próxima tarefa.

## Status do Projeto
- **Pronto (Step 2 Data Engineer Track):** Endpoints de geração de desafios (`/api/v1/challenge/generate`) e submissão autoritativa via Sandbox DuckDB (`/api/v1/challenge/submit`) validados e integrados.
- **Em andamento:** Preparação para a Step 3 (Entrevista Socrática / Dual-AI e Emissão de Certificados).