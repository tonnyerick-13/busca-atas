# Busca Atas — Buscador de Atas de Registro de Preços (SRP)

Aplicação local e **100% gratuita** feita para ajudar órgãos federais (como universidades federais) a encontrar **Atas de Registro de Preços** com saldo, adesão permitida e boa chance de fornecimento, seguindo as regras da **Lei nº 14.133/2021**.

> **Aviso importante:** Este sistema é uma ferramenta de **apoio à decisão**. Ele nunca esconde falhas de consulta (exibe `BUSCA INCOMPLETA` e marca dados ausentes como `conferir`). A conferência final de vigência, saldo, esfera e condições da ata deve ser feita sempre nos sistemas oficiais (**Compras.gov.br** e **PNCP**).

---

## Como abrir e fechar o sistema

### Abrir no Windows — Versão Portátil (recomendado · sem instalar Python)
Ideal para quem quer **apenas usar** o Busca Atas (inclusive em computadores de órgãos públicos sem permissão de administrador):
1. Acesse a aba **Releases** deste repositório no GitHub e baixe o arquivo **`BuscaAtas-Windows-Portatil-vX.Y.Z.zip`** mais recente.
2. Clique com o botão direito no ZIP → **Extrair tudo** para uma pasta (ex.: Documentos ou um pendrive). **Não** abra direto de dentro do ZIP sem extrair.
3. Abra a pasta extraída (`BuscaAtas`) e dê um **clique duplo em `Abrir Busca Atas.bat`**.
   * Se o Windows exibir a tela azul do **SmartScreen**, clique em *Mais informações* → *Executar assim mesmo*.
   * O navegador abrirá automaticamente em `http://localhost:8501`.
   * **Para atualizar de uma versão anterior:** basta copiar **`data\cestas.db`** e a pasta **`config\`** da pasta antiga para a pasta nova (as instruções curtas também estão no arquivo `LEIA-ME-PORTATIL.txt` dentro do ZIP).

### Abrir no Windows — Pelo código-fonte (`iniciar.bat`)
1. Abra a pasta do projeto no Explorador de Arquivos.
2. Dê um **clique duplo em `iniciar.bat`**.
   * **Na primeira execução** (ou quando `requirements.txt` for atualizado), o script mostra o que será feito e pede sua confirmação (**`S`** para instalar ou **`N`** para cancelar sem alterar nada).
   * Se o Windows exibir a tela azul do **SmartScreen**, clique em *Mais informações* → *Executar assim mesmo*.
   * Se o Python 3.11+ ainda não estiver instalado, o próprio `iniciar.bat` oferece instalar via `winget` (pedindo outra confirmação **`S/N`**) ou mostra o link oficial de download.
   * **Nas execuções seguintes**, ele abre direto no navegador em `http://localhost:8501`, sem perguntar novamente.

### Abrir (Linux / macOS)
No terminal, dentro da pasta do projeto:
```bash
chmod +x iniciar.sh   # apenas na primeira vez
./iniciar.sh
```
O comportamento é o mesmo: pede confirmação **`S/N`** na primeira vez para criar o `.venv` e instalar as bibliotecas; depois abre direto.

**Alternativa manual pelo PowerShell** (dentro da pasta do projeto):
```powershell
.\.venv\Scripts\streamlit.exe run app.py --server.address 127.0.0.1
```
*(Por segurança, o sistema escuta apenas no próprio computador em `127.0.0.1` / `localhost`, impedindo que outras pessoas na mesma rede Wi-Fi ou cabeada acessem suas cestas.)*

### Fechar
* Feche a janela preta do terminal que abriu com o `iniciar.bat` **ou** clique nela e pressione `Ctrl + C`.
* Tudo que você salvou nas cestas, nos status e nos modelos de e-mail fica gravado no computador automaticamente.

---

## Passo a passo de uso

Ao abrir o sistema, ele sempre inicia em **`1 · Pesquisar`** com os **filtros limpos** e **sem nenhuma cesta vinculada** (`Nenhuma cesta vinculada · Pesquisa avulsa`). Assim, você pode começar uma pesquisa nova e criar/escolher a cesta somente na hora de enviar os itens, ou ir direto em **`MINHAS CESTAS`** / **`Gerenciar`** na barra lateral para continuar uma cesta existente.

Na **barra lateral esquerda**, você encontra:
* **FLUXO:** as 5 etapas lineares (`1 · Pesquisar`, `2 · Triagem`, `3 · Conferir`, `4 · Contatar`, `5 · Acompanhar`). Enquanto nenhuma cesta estiver vinculada, apenas `1 · Pesquisar` fica habilitada. Com uma cesta vinculada, cada etapa exibe um contador próprio (total em `Triagem`, pendentes em `Conferir`, `A consultar` em `Contatar` e aguardando retorno em `Acompanhar`).
* **MINHAS CESTAS:** clique em uma cesta para ativá-la e abrir direto na etapa em que parou, em **`Nova cesta`** para criar outra ou em **`Gerenciar`** para renomear, ativar, encerrar ou excluir cestas (as finalizadas ficam recolhidas em **`Arquivadas`**).
* **CONTEXTO:** informe sua **UASG** (com autopreenchimento automático da **UF** via botão **`Buscar UF`** ou ao confirmar) clicando em **`Alterar`**. Os dados ficam salvos neste computador para os próximos acessos e são usados para calcular distância real e preencher os rascunhos de e-mail.
* **Configurações:** ajusta os pesos do ranking de oportunidade, atualiza o **Catálogo PDM**, limpa o **Cache de consultas**, permite marcar **`Ignorar cache na próxima busca`** e configurar opcionalmente a seção **`IA para conferência técnica (opcional — Gemini)`** (botões **`Salvar chave IA`**, **`Testar chave`** e **`Remover chave`**).

Na **barra superior** (em todas as telas):
* Sem cesta vinculada: exibe **`Nenhuma cesta vinculada · Pesquisa avulsa`**, com atalhos **`Nova cesta`** e **`Gerenciar cestas`**.
* Com cesta vinculada: exibe o nome, quantidade de itens e valor estimado, além dos botões **`Encerrar cesta`** e **`Desvincular`** (volta para uma pesquisa avulsa sem apagar a cesta). Quando a cesta está arquivada, exibe **`Desarquivar`** e **`Fechar`**.

### 1 · Pesquisar
1. Escolha como quer buscar:
   * **`Por código CATMAT`**: digite um ou mais códigos separados por vírgula.
   * **`Por nome do produto (PDM)`**: pesquise no catálogo local (~15 mil grupos de materiais).
     * *Regra de velocidade:* apenas na busca por PDM, é obrigatório preencher pelo menos um **2º filtro** (ex.: palavras na descrição, preço máximo etc.) para evitar consultas lentas na API do governo.
     * Se o catálogo local ainda não estiver baixado, clique em **`Baixar catálogo oficial de PDMs`** na própria tela.
2. Ajuste os critérios desejados:
   * **Somente órgãos federais** (filtra pela esfera oficial `esferaId` do PNCP);
   * **Somente com adesão** (ignora itens sem previsão/permissão de adesão);
   * **Incluir atas a iniciar (30 d)** (separa em aba própria atas que começam a valer nos próximos 30 dias);
   * **Busca rápida** (ativada por padrão: traz os resultados mais rápido e deixa a conferência detalhada de saldo/esfera para os itens escolhidos em **`2 · Triagem`**).
3. Clique em **`Buscar atas`** e, se quiser ver mais informações na tabela, ative o botão **`Todas as colunas`**.
4. Você pode ordenar pela pontuação de oportunidade, preço, proximidade, saldo ou vigência.
5. **Marque os itens diretamente na tabela** para enviá-los:
   * sem cesta vinculada, clique em **`Enviar para uma cesta`** para **Criar nova cesta** ou **Usar cesta existente**;
   * com cesta vinculada, clique em **`Enviar à cesta`** (ou exporte o resultado em **`Excel`**).
6. Ao terminar uma pesquisa e quiser recomeçar do zero, clique em **`Nova busca`** — isso limpa filtros e resultados anteriores sem apagar sua UASG/UF nem suas cestas.

### 2 · Triagem
1. Mostra os itens selecionados na pesquisa, com cartões de progresso para **`Itens aptos`**, **`Saldo confirmado`**, **`Conferidos`** e **`Valor estimado`**.
2. Na tabela **`Triagem de atas`** (com etiquetas coloridas em **`Situação`**, **`Conferência`** e **`Alertas`**, além da coluna **`Qtd. desejada`**), marque linhas se quiser agir em parte da cesta — sem marcação, as ações valem para todos os itens.
3. Clique em **`Consultar saldo`** para atualizar/reconsultar saldo, esfera e fornecedor diretamente na API (essencial para itens vindos da `Busca rápida` ou marcados como `conferir`), em **`Conferir item`** (quando marcar exatamente 1 linha) para abrir direto aquele item em **`3 · Conferir`**, ou em **`Remover`** para retirar itens marcados.
4. Na seção **`Quantidades desejadas e limite legal (50%)`**, informe a **`Qtd. desejada`** de cada item apto. O sistema compara automaticamente com o limite legal de 50% (art. 86, § 4º) e com o saldo da API, exibindo a coluna **`Verificação`**, avisos em caso de excesso e atualizando imediatamente o **`Valor estimado`** da cesta.
5. Exporte a cesta completa em **Excel (`.xlsx`)** pelo botão **`Excel`**.
6. No rodapé, clique em **`Continuar para Conferir`** ou use o atalho **`Pular para Contatar`** quando se tratar de itens simples que não precisem de análise técnica detalhada.

### 3 · Conferir *(opcional)*
Tela dedicada à análise documental e técnica item a item (pode ser pulada direto de **`2 · Triagem`** para **`4 · Contatar`**):
1. Acompanhe os cartões **`Conferidos`**, **`Atende / Ressalvas`**, **`Não atende`** (fora de `Contatar`) e **`Documentos PNCP`** (os documentos consultados ficam salvos no banco local para não zerar ao reabrir o app).
2. Filtre a lista entre **`Todos`**, **`Pendentes`**, **`Atende / Ressalvas`** e **`Não atende`**, e clique em **`Buscar documentos PNCP`** para consultar os anexos oficiais e o link do **Compras.gov.br** dos itens exibidos.
3. Selecione cada item na lista lateral esquerda para abrir os links diretos (**`Ata no PNCP`**, **`Edital no PNCP`** e **`Compras.gov.br`** — ou **`Link Compras.gov.br`** sob demanda) e consultar duas abas:
   * **`Documentos PNCP`:** exibe valor estimado, unidade, critério de julgamento e links diretos dos anexos oficiais da Ata e do Edital/Termo de Referência.
   * **`Conferir equivalência`:** permite verificar tecnicamente se o item ofertado equivale ao solicitado pela sua UASG em 2 camadas:
     1. Informe a **`1 · Especificação desejada pela UASG`** (com botões **`Salvar especificação`** e **`Aplicar a toda a cesta`**).
     2. **Camada 1 (triagem rápida pela Ata):** clique em **`Ler item no PDF da Ata (PNCP)`** para o sistema baixar o PDF oficial da Ata e localizar automaticamente o trecho daquele item.
     3. **Camada 2 (proposta/catálogo da empresa):** abra o botão **`Compras.gov.br`**, baixe a proposta anexada pela empresa (`.pdf` ou `.zip`) e envie na área de upload. Quando for um `.zip`, o sistema descompacta automaticamente e desmarca certidões e documentos de habilitação por padrão, destacando propostas e catálogos.
     4. Em **`4 · Analisar equivalência (Modo Híbrido)`**, ajuste as regras em **`Ver / editar regras de comparação (Skill)`** (salvas em `config/regras_comparacao.md`) e escolha como analisar:
        * **Sem chave (100% gratuito):** clique em **`Gerar pacote de comparação`** para copiar o prompt pronto (para colar no **Gemini**, **ChatGPT** ou **NotebookLM**) ou baixar em **`Baixar pacote limpo (.zip) para NotebookLM / IA`**.
        * **Com chave gratuita do Google AI Studio (opcional):** cadastre sua chave em **`Configurações`** → **`IA para conferência técnica (opcional — Gemini)`** para liberar o botão **`Analisar com IA agora (1 clique)`**, que envia PDFs com texto em modo rápido (imagens e PDFs escaneados vão automaticamente em modo visual), oferece a opção **`Enviar PDFs também como imagem (leitura visual de fotos/tabelas — mais lento)`**, exibe o tempo da análise e já preenche o parecer e a situação técnica automaticamente (mantendo o pacote gratuito como plano B).
     5. Registre ou revise a conclusão em **`5 · Registrar resultado técnico na cesta`** (`Situação técnica do item`: `Não verificada`, `Atende`, `Ressalvas`, `Não atende`, `Conferir`), abra **`Visualizar parecer formatado`** ou baixe em **`Baixar parecer (.docx)`** (Word formatado com cabeçalho, metadados e tabelas) ou **`Baixar parecer (.md)`**, e clique em **`Salvar conferência técnica`**. O trecho da Ata, os arquivos anexados selecionados e o pacote de comparação ficam salvos no item para consultas futuras (com botões individuais para baixar ou remover cada anexo salvo).
   * Itens marcados como **`Não atende`** continuam salvos na cesta (preservando o parecer `.docx` para justificativa no processo), mas são **excluídos automaticamente** das consultas de CNPJ, dos rascunhos de e-mail e do valor ativo em **`5 · Acompanhar`**.

### 4 · Contatar
Considera apenas os itens aptos (excluindo automaticamente os marcados como **`Não atende`**) e exibe alertas caso algum item apto ainda esteja sem conferência finalizada ou acima de 50%/saldo. No topo da tela, o filtro **`Filtrar por conferência técnica`** permite alternar entre **`Todos os aptos`**, **`Atende / Ressalvas`** e **`Somente Atende`**, filtrando ao mesmo tempo as duas abas:
1. **`1 · Contatos`:** acompanhe a faixa de **`Cota gratuita agora`** (com os 3 indicadores de uso por minuto), veja a coluna **`Conferência`** de cada fornecedor e clique em **`Buscar contatos dos fornecedores`**.
   * Os dados vêm de consulta pública gratuita (`publica.cnpj.ws`, com alternativa `BrasilAPI`) e ficam salvos em cache por **30 dias**.
   * Há uma **trava automática de segurança** de até **3 consultas novas a cada ~65 segundos** para respeitar o limite da API gratuita e evitar bloqueio.
2. **`2 · Rascunhos de e-mail`:** escolha entre **`Fornecedor · aceite e proposta`** ou **`Órgão gerenciador · anuência`**.
   * Use **`Apenas 'A consultar'`** para ocultar rascunhos de itens que você já marcou como consultados.
   * A opção **`Agrupar itens do mesmo fornecedor`** consolida vários itens do mesmo fornecedor (ou do mesmo órgão gerenciador) em uma única mensagem com tabela de itens e quantidades.
   * Clique em **`Editar modelo`** para personalizar e salvar seus próprios textos (em `config/modelos_email.json`) ou restaurar o texto padrão.
   * Use **`Abrir no meu e-mail`** e, após enviar, clique em **`Marcar como Consultado`** (ou **`Marcar N item(ns) como Consultado`**).

### 5 · Acompanhar
1. Visualize o funil colorido por status (**`A consultar`**, **`Consultado`**, **`Aceitou`**, **`Empenhado`** e **`Recusou`**) com os totais financeiros e o percentual confirmado apenas dos itens aptos da cesta.
2. Confira eventuais **`Pontos de atenção`** (atas vencidas, vencimento em menos de 15 dias ou quantidade acima de 50%).
3. Filtre pelo status com **`Filtrar por status`** e edite diretamente **`Status`**, **`Qtd. desejada`** e **`Observações`** na tabela (tudo é salvo automaticamente neste computador; a coluna **`Conferência`** fica visível para referência).
4. Se houver itens marcados como **`Não atende`**, eles ficam recolhidos em **`Itens reprovados na conferência técnica — fora do funil`**, sem somar no valor estimado nem interferir no encerramento da cesta.
5. Consulte o **`Histórico de fornecedores`** consolidado entre todas as cestas e exporte o acompanhamento em **Excel (`.xlsx`)** pelo botão **`Excel`**.
6. A qualquer momento (em qualquer etapa), clique em **`Encerrar cesta`** na barra superior para arquivá-la como **`Concluída`** ou **`Cancelada`** (com motivo obrigatório e opção de gerar rascunhos de e-mail de desistência aos fornecedores já consultados). Cestas arquivadas ficam recolhidas na pasta **`Arquivadas`** do menu lateral, abrem em modo somente consulta e podem ser reativadas pelo botão **`Desarquivar`**.

---

## Regras de negócio e alertas (Lei nº 14.133/2021)

* **Esfera do órgão gerenciador (art. 86, § 8º):** universidades federais não podem aderir a atas estaduais, distritais ou municipais. O sistema consulta `esferaId` diretamente no PNCP (não usa o número da UASG como palpite).
* **Limite individual de 50% (art. 86, § 4º) e limite global de 200% (art. 86, § 5º):** calcula os limites legais a partir do quantitativo registrado e compara com o saldo retornado pela API (`saldoAdesoes`). Se houver divergência, exibe alerta.
* **Prazo de vigência:** separa itens cuja vigência ainda vai iniciar (próximos 30 dias) e alerta quando a ata vence em **menos de 15 dias**.
* **Transparência em erros:** se alguma API falhar ou ficar lenta, o sistema exibe **`BUSCA INCOMPLETA`** e marca o campo faltante como **`conferir`** — nunca oculta itens com falha nem finge que a busca está completa.
* **Pontuação de oportunidade (0 a 100):** elimina o que viola as regras e pontua com pesos ajustáveis em **`Configurações`**:
  * **Proximidade (35%):** distância real por municípios do IBGE (combina 60% sede do fornecedor + 40% órgão gerenciador; se não achar o município, usa a capital do estado).
  * **Preço (35%)**
  * **Saldo disponível (15%)**
  * **Prazo de vigência (15%)**

---

## Onde ficam seus dados e como fazer backup

| Arquivo / Pasta | O que guarda | Precisa fazer backup? |
|---|---|---|
| `data/cestas.db` | Sua UASG/UF salva, todas as cestas, quantidades desejadas, especificações/conferências técnicas, arquivos anexados, pacotes de comparação, status e observações | **Sim (essencial)** |
| `config/modelos_email.json` | Seus modelos personalizados de e-mail (criado ao editar um modelo) | **Sim (essencial)** |
| `config/regras_comparacao.md` | Suas regras personalizadas de conferência técnica (criado ao editar em `Ver / editar regras de comparação (Skill)`) | Sim (se personalizou) |
| `config/ia_config.json` | Chave opcional da API Gemini e modelo selecionado (criado ao salvar em `Configurações`) | **Não compartilhar nem publicar no GitHub** (já bloqueado no `.gitignore`) |
| `data/catalogo_pdm.db` | Catálogo local com ~15 mil grupos PDM (atualizável em `Configurações` → `Catálogo PDM` → `Atualizar`) | Opcional (pode ser baixado de novo) |
| `data/municipios_ibge.csv` | Base de 5.571 municípios brasileiros com coordenadas para cálculo de distância | Opcional (pode ser baixado de novo) |
| `cache/api_cache.db` | Cache temporário de respostas das APIs e controle de limite de consultas de CNPJ | Não (apenas cache; pode ser limpo em `Configurações`) |

Para fazer backup manual, basta copiar **`data/cestas.db`** e **`config/modelos_email.json`** para uma pasta segura (nuvem pessoal, pendrive ou pasta de rede).

> **Observação de segurança para GitHub:** Os bancos `.db` (incluindo arquivos temporários `.db-wal`, `.db-shm` e `.db-journal`), as pastas `cache/` e `config/`, planilhas `.xlsx`/`.docx` e arquivos de credenciais (`.env` e `.streamlit/secrets.toml`) estão bloqueados no `.gitignore`. Ao publicar no GitHub, use sempre o **GitHub Desktop** ou comandos **Git** (nunca arraste a pasta inteira no botão *"Upload files"* do navegador, pois o site ignora o `.gitignore`).

---

## Instalação em outro computador (do zero)

1. Baixe ou clone o repositório do **Busca Atas** no novo computador.
2. **Windows:** dê clique duplo em **`iniciar.bat`** (ou, no **Linux/macOS**, rode `./iniciar.sh`).
3. Na primeira execução, leia o resumo exibido no terminal e digite **`S`** para confirmar a instalação automática (cria `.venv`, instala as bibliotecas gratuitas e tenta sincronizar o Catálogo PDM — se a API do governo estiver instável, o app abre mesmo assim).
4. *(Opcional)* Se quiser trazer seus dados antigos, copie **`data/cestas.db`** e **`config/modelos_email.json`** para o mesmo local.

**Alternativa manual (avançada):**
```powershell
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
.\.venv\Scripts\python.exe scripts\preparar_dados_fase2.py
.\.venv\Scripts\python.exe scripts\setup_inicial.py --marcar-pronto
```

---

## Solução de problemas frequentes

* **Apareceu `BUSCA INCOMPLETA` ou vários campos `conferir`:** normalmente é instabilidade temporária nas APIs do governo (`dadosabertos.compras.gov.br` ou `pncp.gov.br`). Aguarde alguns instantes e clique para reconsultar os itens dentro da etapa **`2 · Triagem`**.
* **A consulta de contato (CNPJ) parou ou pediu para esperar:** é o limite gratuito do serviço `publica.cnpj.ws` (3 consultas novas a cada ~65 segundos). O sistema mostra o tempo restante e reaproveita o que já está em cache por 30 dias.
* **Erro com comandos cortados ao abrir `iniciar.bat` (ex.: `'Caminho'`, `'xist'`, `'et'` não reconhecido):** acontece quando o `iniciar.bat` foi baixado de um ZIP antigo com quebras de linha no padrão Linux (`LF`). Baixe a versão atualizada do repositório (que já inclui `.gitattributes` para preservar o formato Windows `CRLF`) ou, na pasta atual, abra o PowerShell e rode `python scripts\setup_inicial.py` seguido de `.\.venv\Scripts\streamlit.exe run app.py --server.address 127.0.0.1`.
* **O navegador não abriu ao clicar em `iniciar.bat`:** copie o endereço `http://localhost:8501` exibido na janela preta e cole no navegador. Se aparecer aviso de porta em uso, feche outra janela do `iniciar.bat` que já esteja aberta.
* **Resultados parecem desatualizados:** abra **`Configurações`** na barra lateral e ative **`Ignorar cache na próxima busca`** (ou clique em **`Limpar`** no item *Cache de consultas*).

---

## Estrutura do projeto

```text
busca-atas/
├── .gitattributes              # Garante formato Windows (CRLF) no iniciar.bat ao baixar o ZIP do GitHub
├── .github/
│   └── workflows/
│       └── release-portatil-windows.yml  # Gera e publica o ZIP portátil Windows em Releases
├── .streamlit/
│   └── config.toml             # Tema visual nativo e trava de acesso local (127.0.0.1)
├── app.py                      # Interface principal (Streamlit)
├── iniciar.bat                 # Atalho para instalar (S/N) e abrir no Windows
├── iniciar.sh                  # Atalho para instalar (S/N) e abrir no Linux/macOS
├── LICENSE                     # Licença MIT
├── requirements.txt            # Bibliotecas Python gratuitas utilizadas
├── especificacao_busca_atas.md # Especificação original do projeto
├── AGENTS.md                   # Regras permanentes para agentes neste projeto
├── README.md                   # Este guia de uso e manutenção
├── src/                        # Regras de negócio e integrações
│   ├── api_client.py           # Consultas às APIs Compras.gov.br e PNCP
│   ├── busca.py                # Pipeline paralelo, Busca rápida e reconsultas
│   ├── cache.py                # Cache local SQLite e controle de limite de chamadas
│   ├── catalogo_pdm.py         # Catálogo local e busca de PDMs sem acento
│   ├── cestas.py               # Persistência das cestas, status e histórico
│   ├── contatos.py             # Consulta de CNPJ (cnpj.ws + fallback BrasilAPI)
│   ├── equivalencia.py         # Leitura de PDF/ZIP, regras de comparação e pacote assistido
│   ├── exportacao.py           # Exportação formatada para Excel (.xlsx)
│   ├── geografia.py            # Distância real (Haversine) via base IBGE
│   ├── ia_equivalencia.py      # Cliente Gemini opcional e desacoplado (análise em 1 clique)
│   ├── modelos_email.py        # Modelos editáveis e agrupamento de e-mails
│   ├── parecer_docx.py         # Exportação formatada do parecer técnico em Word (.docx)
│   └── regras.py               # Regras da Lei 14.133/2021, filtros e ranking
├── scripts/                    # Scripts auxiliares (setup S/N, portátil, carga, testes e segurança)
│   ├── avaliacao_seguranca.py  # Auditoria gratuita de segurança pré-publicação no GitHub
│   ├── gerar_pacote_portatil.py # Monta, testa e audita o ZIP portátil Windows (Python 3.12 embutido)
│   ├── setup_inicial.py        # Instalador guiado (apenas stdlib, confirmação S/N)
│   └── preparar_dados_fase2.py # Download de municípios IBGE e catálogo PDM
├── data/                       # Base IBGE, catálogo PDM e banco de cestas
├── config/                     # Modelos de e-mail salvos pelo usuário (criado sob demanda)
├── cache/                      # Cache SQLite temporário (criado automaticamente)
└── tests/                      # Testes automatizados com respostas reais da API
```

### Rodar os testes automatizados
Para confirmar que as regras de negócio continuam funcionando após qualquer alteração:
```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

### Rodar a avaliação de segurança (antes de publicar no GitHub)
Para verificar se há chaves expostas, dados locais desprotegidos ou brechas de configuração/código:
```powershell
.\.venv\Scripts\python.exe scripts\avaliacao_seguranca.py
```

---

## Status das fases

* **Fase 1 (concluída):** busca por CATMAT, filtros de preço/saldo/vigência/adesão/esfera, regras da Lei 14.133/2021, alertas e exportação Excel.
* **Fase 2 (concluída):** catálogo local leve de ~15 mil PDMs, busca por nome do produto com 2º filtro obrigatório, distância real por municípios IBGE, ranking de oportunidade e otimização de velocidade.
* **Fase 3 (concluída):** cestas persistentes com fluxo linear (atualizado para 5 etapas), links oficiais no PNCP, consulta de contatos por CNPJ com controle de limite, rascunhos de e-mail agrupados e acompanhamento de status.
* **Fase 4 (em andamento — Etapas 1 e 2 concluídas + navegação em 5 etapas):** conferência técnica de equivalência em 2 camadas em tela dedicada e opcional **`3 · Conferir`** em **Modo Híbrido** — link direto para o **Compras.gov.br**, leitura automática do item no PDF da Ata no PNCP, persistência dos documentos PNCP obtidos, descompactação e triagem de `.zip`/`.pdf` de propostas ignorando habilitação, regras editáveis em `config/regras_comparacao.md`, pacote assistido gratuito para IA/NotebookLM, **análise opcional em 1 clique via API gratuita Gemini** (`src/ia_equivalencia.py`, modo rápido inteligente para PDFs textuais + leitura visual automática para imagens/escaneados ou opcional, tempo de análise e filtro de modelos), visualização formatada e download do parecer em **Word (`.docx`, `src/parecer_docx.py`)** e **Markdown (`.md`)**, exclusão automática de itens `Não atende` em `4 · Contatar` e `5 · Acompanhar` (mantendo o parecer salvo), **`Quantidades`** antecipada para `2 · Triagem` e filtro **`Apenas 'A consultar'`** nos rascunhos.

---

## Roadmap (próximas etapas e melhorias planejadas)

1. **Fase 4 · Etapa 2 (concluída):** análise de equivalência por IA em 1 clique (Modo Híbrido com chave opcional gratuita Gemini em `src/ia_equivalencia.py`).
2. **Navegação em 5 etapas (concluída):** fluxo `1 · Pesquisar` → `2 · Triagem` → `3 · Conferir` (opcional) → `4 · Contatar` → `5 · Acompanhar`, com quantidades em `Triagem`, persistência dos documentos PNCP e exclusão automática de `Não atende` fora do funil.
3. **Separação do analisador técnico para licitações próprias:**
   * Reaproveitar o motor desacoplado (`src/equivalencia.py` + módulo de IA) como ferramenta própria para a equipe técnica que analisa propostas de itens em licitações (com perfil de regras voltado ao julgamento de propostas / parecer ao pregoeiro).
4. **Alerta de instabilidade nos servidores/APIs do PNCP e Compras.gov.br:**
   * Exibir indicador/alerta de instabilidade dos serviços públicos de compras (com referência ao monitoramento de [statuslicitacoes.com.br](https://statuslicitacoes.com.br/), após verificar fonte/consulta viável).
5. **Demais itens opcionais da Fase 4:**
   * Comparação com a Pesquisa de Preços oficial, geração de relatório consolidado de instrução processual em Word (`.docx`) para toda a cesta *(o parecer técnico individual por item já está disponível em `.docx`)* e login opcional (para eventual hospedagem compartilhada).

---

## Regra de manutenção

**Sempre que houver qualquer alteração no sistema** (novas telas, botões, filtros, regras de negócio, arquivos de dados ou dependências), **este `README.md` deve ser atualizado na mesma entrega** para permanecer fiel ao aplicativo em uso.
