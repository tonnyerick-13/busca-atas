---
description: Regras permanentes do projeto Busca Atas (manutenção do README, comunicação, APIs e testes)
---

## Documentação (obrigatório)

- Sempre que houver qualquer mudança no sistema (novas telas, botões, filtros, regras de negócio, scripts, arquivos de dados/backup ou dependências), atualize `README.md` na mesma entrega.
- Antes de citar nomes de botões, seções, filtros ou caminhos no `README.md`, confira os rótulos reais em `app.py` e nos arquivos do projeto — não invente nem mantenha textos desatualizados.
- Se uma fase ou funcionalidade mudar de status (ex.: Fase 4 iniciada ou alterada), atualize também a seção "Status das fases" do `README.md`.

## Diretrizes do projeto Busca Atas

- O dono do projeto não sabe programar: responda em português claro e explique passos de execução/instalação de forma simples.
- Entregue uma etapa/fase por vez e aguarde validação do usuário antes de avançar.
- Use apenas ferramentas gratuitas; avise antes de qualquer item que possa gerar custo.
- Não invente endpoints nem campos de API: teste a API real antes de programar.
- Nunca esconda erros de consulta: exiba `BUSCA INCOMPLETA` e marque dados ausentes como `conferir`.
- Para rodar os testes automatizados, use `.\.venv\Scripts\python.exe -m pytest -v` (evite `.\.venv\Scripts\pytest.exe`, que falha ao importar `src`).
