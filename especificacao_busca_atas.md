# Buscador de Atas de Registro de Preços: especificação

Documento para o agente de desenvolvimento (Gemini no Antigravity). O dono do projeto **não sabe programar**.

## Como o agente deve trabalhar
- Responder em português e explicar cada passo, inclusive como instalar e executar.
- Entregar uma fase por vez e esperar o teste do usuário antes de seguir.
- Usar apenas ferramentas gratuitas. Avisar antes de qualquer item que possa gerar custo.
- Não inventar campos ou endpoints: testar a API e mostrar a resposta real antes de programar.
- Nunca esconder erro de consulta. Informar "busca incompleta" e, quando faltar dado, "conferir".
- Escrever testes para as regras de negócio, usando respostas da API salvas em arquivo.

## Problema
Universidade federal precisa aderir a atas no fim do ano orçamentário. Hoje a busca é manual. A aplicação deve achar itens com saldo, adesão permitida e boa chance de fornecimento. Demandas mais comuns: mobiliário e equipamentos de laboratório.

## Arquitetura sugerida
Python + Streamlit (tela) + SQLite (base local). Começar rodando no computador; publicar só depois, em hospedagem gratuita ou na TI da universidade.

## Fontes de dados (testadas em 23/12/2026)
Base: `https://dadosabertos.compras.gov.br`. A API teve instabilidade nesse dia: usar repetição com espera e cache.

| Consulta | Endpoint | Observações |
|---|---|---|
| Itens de ata | `/modulo-arp/2_consultarARPItem` | Obrigatórios: `dataVigenciaInicialMin`, `dataVigenciaInicialMax`. Filtros: `codigoItem` (CATMAT), `codigoPdm`, `codigoUnidadeGerenciadora`, `tipoItem`, `niFornecedor`. Paginação: `pagina`, `tamanhoPagina` (até 500). Resposta em `resultado`, `totalRegistros`, `paginasRestantes`. |
| Saldo de adesão | `/modulo-arp/3_consultarUnidadesItem` | `numeroAta`, `unidadeGerenciadora`, `numeroItem`. Campos: `saldoAdesoes` (o manual diz `saldoAdesao`; vale o plural), `qtdLimiteAdesao`, `aceitaAdesao`, `quantidadeRegistrada`. Uma linha por unidade participante. |
| UASG | `/modulo-uasg/1_consultarUasg?pagina=1&codigoUasg=X&statusUasg=true` | `siglaUf`, `nomeMunicipioIbge`, `codigoMunicipioIbge`, `cnpjCpfOrgao`. |
| Esfera do órgão | `https://pncp.gov.br/api/pncp/v1/orgaos/{cnpj}` | `esferaId`: "F" no órgão federal testado (os demais códigos precisam ser conferidos). |
| Fornecedor (reserva) | `https://pncp.gov.br/api/pncp/v1/orgaos/{cnpj}/compras/{ano}/{sequencial}/itens/{item}/resultados` | Usar quando `niFornecedor` vier nulo. CNPJ, sequencial e ano saem de `numeroControlePncpCompra` (`CNPJ-1-SEQUENCIAL/ANO`). |

Outros campos do item: `numeroAtaRegistroPreco`, `numeroItem`, `descricaoItem`, `valorUnitario`, `dataVigenciaFinal`, `maximoAdesao`, `quantidadeHomologadaItem`, `itemExcluido`, `numeroControlePncpAta`.

Exemplo para teste: CATMAT 630010, ata 00022/2025, UASG 153167, item 00039 (vence em 30/12/2026; depois disso não aparecerá como vigente).

## Regras de negócio
1. Universidade federal não adere a ata estadual, distrital ou municipal (Lei 14.133/2021, art. 86, § 8º). Usar `esferaId`, não o número da UASG.
2. Cada órgão: no máximo 50% do quantitativo de cada item (art. 86, § 4º). Há ainda o limite global de adesões (§ 5º: dobro do quantitativo). Mostrar o cálculo e o saldo da API; se divergirem, alertar.
3. A adesão exige justificativa de vantagem, preço compatível com o mercado e aceite do gerenciador e do fornecedor (art. 86, § 2º).
4. Ata precisa estar vigente. Alertar quando vencer em menos de 15 dias.
5. O sistema apoia a decisão; a conferência final é no sistema oficial.

## Funcionalidades por fase
**Fase 1 (mínimo útil):** busca por um ou vários CATMAT; filtros de preço, saldo, vigência, adesão e esfera; tabela ordenável; exportar para Excel.

**Fase 2:** base local com atualização diária; busca por palavras na descrição (sem acento); UF e distância até o campus; ranking.

**Fase 3:** ficha do item com links; rascunho de e-mail ao gerenciador e ao fornecedor; acompanhamento (consultado, aceitou, recusou, empenhado).

**Fase 4:** comparação de preço com a pesquisa de preços oficial; anexar proposta e catálogo; relatório de instrução do processo; login.

## Ranking sugerido (ajustável pelo usuário)
Primeiro eliminar o que viola as regras. Depois pontuar: proximidade do fornecedor 35%, preço 35%, saldo suficiente 15%, prazo de vigência 15%. Histórico de aceite entra quando houver dados. A localização do fornecedor exige consulta por CNPJ, em fonte a validar.

## Limitações conhecidas
- Proposta e catálogo do produto não foram localizados na API: anexar manualmente.
- O aceite do fornecimento só se sabe consultando.
- A busca por descrição depende da base local.
- O mesmo tipo de móvel pode ter vários CATMAT.

## Prompts para usar no Antigravity
1. "Leia este documento. Não programe ainda: explique o plano, o que preciso instalar e suas dúvidas."
2. "Faça um script que consulte o CATMAT 630010 e me mostre a resposta real dos endpoints."
3. "Implemente a Fase 1 e me diga como executar e testar."
4. "Compare o resultado com estes casos que conferi no sistema oficial: [colar]."
5. "Implemente a próxima fase."

## Código de referência (Google Apps Script)
Lógica atual, com sintaxe verificada, mas **ainda não executada no Apps Script**. Usa o número da UASG como estimativa de esfera: na aplicação, substituir pela regra 1.

```javascript
// BUSCA DE ATAS - cole em Extensões > Apps Script, salve e execute "criarFiltros" uma vez.
const BASE = 'https://dadosabertos.compras.gov.br/';

function onOpen() {
  SpreadsheetApp.getUi().createMenu('Atas')
    .addItem('Criar aba de filtros', 'criarFiltros')
    .addItem('Buscar', 'buscar').addToUi();
}

function criarFiltros() {
  const p = SpreadsheetApp.getActive();
  if (p.getSheetByName('Filtros')) return;
  const a = p.insertSheet('Filtros');
  a.getRange(1, 1, 7, 2).setNumberFormat('@').setValues([
    ['CATMAT (separe por vírgula)', '630010'],
    ['Palavras na descrição (opcional)', ''],
    ['Preço unitário máximo (opcional)', ''],
    ['Quantidade mínima de saldo', '1'],
    ['Somente federais? (S/N)', 'S'],
    ['Somente com adesão? (S/N)', 'S'],
    ['Dias mínimos até vencer', '1']]);
  a.setColumnWidth(1, 260).setColumnWidth(2, 260);
}

function buscar() {
  const p = SpreadsheetApp.getActive();
  const aba = p.getSheetByName('Filtros');
  if (!aba) throw new Error('Execute criarFiltros primeiro.');
  const f = aba.getRange('B1:B7').getDisplayValues().map(l => l[0].trim());
  const codigos = f[0].split(/[,;\s]+/).filter(String);
  const palavras = normalizar(f[1]).split(/\s+/).filter(String);
  const precoMax = f[2] ? Number(f[2].replace(/\./g, '').replace(',', '.')) : Infinity;
  const saldoMin = Number(f[3] || 0);
  const soFederal = f[4].toUpperCase() === 'S';
  const soAdesao = f[5].toUpperCase() === 'S';
  const dias = Number(f[6] || 0);
  const hoje = new Date();
  const limite = new Date(hoje.getTime() + dias * 864e5);
  const linhas = [], erros = [], vistos = {};

  codigos.forEach(cod => {
    // Duas janelas de 1 ano: atas novas e atas possivelmente prorrogadas
    [[365, 0], [730, 366]].forEach(j => {
      let pag = 1, r;
      do {
        try {
          r = json(BASE + 'modulo-arp/2_consultarARPItem?tamanhoPagina=500&pagina=' + pag +
            '&codigoItem=' + cod +
            '&dataVigenciaInicialMin=' + data(j[0]) + '&dataVigenciaInicialMax=' + data(j[1]));
        } catch (e) { erros.push('CATMAT ' + cod + ': ' + e.message); return; }
        r.resultado.forEach(i => {
          const uasg = String(i.codigoUnidadeGerenciadora);
          const desc = i.descricaoItem || '';
          const fim = new Date(i.dataVigenciaFinal);
          const chave = [i.numeroAtaRegistroPreco, uasg, i.numeroItem, i.niFornecedor].join('|');
          if (vistos[chave] || i.itemExcluido || fim < limite) return;
          if (soFederal && uasg.charAt(0) === '9') return;  // estimativa: conferir a esfera
          if (soAdesao && !(i.maximoAdesao > 0)) return;
          if (i.valorUnitario > precoMax) return;
          if (!palavras.every(w => normalizar(desc).indexOf(w) >= 0)) return;
          vistos[chave] = true;

          const s = saldo(i);
          if (soAdesao && s.aceita === 'Não') return;
          if (s.saldo !== 'conferir' && s.saldo < saldoMin) return;
          const forn = fornecedor(i);
          linhas.push([cod, i.numeroAtaRegistroPreco, uasg, i.nomeUnidadeGerenciadora,
            i.numeroItem, desc, forn.nome, forn.cnpj, i.valorUnitario, fim,
            Math.ceil((fim - hoje) / 864e5), s.saldo, s.aceita,
            i.quantidadeHomologadaItem, i.numeroControlePncpAta]);
        });
        pag++;
      } while (r.paginasRestantes > 0);
    });
  });

  linhas.sort((a, b) => a[8] - b[8]);  // menor preço primeiro
  const cab = ['CATMAT','Ata','UASG','Órgão','Item','Descrição','Fornecedor','CNPJ',
    'Valor unit.','Fim vigência','Dias p/ vencer','Saldo adesão','Aceita adesão',
    'Qtd. registrada','Código PNCP'];
  const res = p.getSheetByName('Resultado') || p.insertSheet('Resultado');
  res.clear();
  const tabela = [cab].concat(linhas);
  res.getRange(1, 3, tabela.length, 1).setNumberFormat('@');
  res.getRange(1, 8, tabela.length, 1).setNumberFormat('@');
  res.getRange(1, 1, tabela.length, cab.length).setValues(tabela);
  res.getRange(1, 1, 1, cab.length).setFontWeight('bold');
  res.setFrozenRows(1);
  res.activate();
  SpreadsheetApp.getUi().alert(linhas.length + ' resultado(s).' +
    (erros.length ? '\nBUSCA INCOMPLETA:\n' + erros.join('\n') : ''));
}

function saldo(i) {
  try {
    const r = json(BASE + 'modulo-arp/3_consultarUnidadesItem?numeroAta=' +
      encodeURIComponent(i.numeroAtaRegistroPreco) +
      '&unidadeGerenciadora=' + i.codigoUnidadeGerenciadora + '&numeroItem=' + i.numeroItem);
    if (!r.resultado.length) return { saldo: 'conferir', aceita: 'conferir' };
    const a = r.resultado.map(x => x.aceitaAdesao);
    return {
      saldo: Math.max.apply(null, r.resultado.map(x => Number(x.saldoAdesoes) || 0)),
      aceita: a.indexOf(true) >= 0 ? 'Sim' : a.indexOf(false) >= 0 ? 'Não' : 'conferir'
    };
  } catch (e) { return { saldo: 'conferir', aceita: 'conferir' }; }
}

// Se a API de atas não trouxer o fornecedor, busca no PNCP
function fornecedor(i) {
  const forn = { nome: i.nomeRazaoSocialFornecedor || 'conferir', cnpj: i.niFornecedor || 'conferir' };
  if (i.niFornecedor) return forn;
  const m = String(i.numeroControlePncpCompra).match(/^(\d{14})-\d-(\d+)\/(\d{4})$/);
  if (!m) return forn;
  try {
    const r = json('https://pncp.gov.br/api/pncp/v1/orgaos/' + m[1] + '/compras/' + m[3] + '/' +
      Number(m[2]) + '/itens/' + Number(i.numeroItem) + '/resultados');
    // Só preenche quando há um único vencedor, para não atribuir a empresa errada
    if (r.length === 1) return { nome: r[0].nomeRazaoSocialFornecedor, cnpj: r[0].niFornecedor };
  } catch (e) {}
  return forn;
}

function json(url) {
  for (let t = 1; ; t++) {
    try {
      const txt = UrlFetchApp.fetch(url).getContentText();
      return JSON.parse(txt);
    } catch (e) {
      if (t === 3) throw e;
      Utilities.sleep(2000 * t);
    }
  }
}

function data(diasAtras) {
  return Utilities.formatDate(new Date(Date.now() - diasAtras * 864e5), 'America/Sao_Paulo', 'yyyy-MM-dd');
}

function normalizar(t) {
  return String(t).toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');
}
```
