# GARCH × GEX — Confluência V4

**Entrega de código revisado; homologação online pendente.** O aplicativo não contém cotações nem resultados históricos fabricados. Não há cache inicial. Os testes em `tests/` utilizam apenas entradas matemáticas e fixtures artificiais explicitamente isoladas; não alimentam o painel. Não confundir aprovação de testes com aprovação da fonte real.

## Uso (Python 3.11 ou 3.12 recomendado; execução integral ainda não homologada)

```bash
python -m pip install -r requirements.txt
streamlit run app.py
```

Abra o painel e clique **Preparar painel agora**. Depois, **Atualizar painel** para renovar B3, GARCH, GEX e eventos; **Atualizar somente cotações** para renovar a distância/posição sem recalcular bandas e Walls na mesma referência estrutural. Após novo fechamento diário, mudança de período ou base vencida, exige atualização integral. A validade da leitura é reavaliada por minuto quando a sessão Streamlit está ativa. Não é feed em tempo real. Sem dados válidos, o painel apresenta N/D/erros e não inventa resultados. A primeira execução precisa de internet e disco/RAM suficientes.

### Streamlit Community Cloud

Faça upload dos arquivos do projeto (não do ZIP interno); main file `app.py`; Python 3.12. O processamento usa subprocesso e lock; a sessão aguarda o cálculo e não há benchmark real do Cloud. Cache e snapshots em disco são locais e podem desaparecer com reinicializações. Para histórico durável, copie `.panel_cache/snapshots/` para armazenamento persistente. Não publique pickle recebido de terceiros: cache local confiável apenas.

### Google Colab / Windows

No Colab, descompacte o ZIP, entre no diretório e instale `requirements.txt`. Para validar sem interface, execute:

```bash
python validate_live.py --output .panel_cache/painel_v4.pkl
```

O mesmo comando funciona em terminal Windows com Python instalado (portabilidade não homologada neste ambiente). Para o painel local use `streamlit run app.py`. Não precisa carregar COTAHIST para a confluência.

### Testes e auditoria

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q tests
python validate_live.py --output .panel_cache/painel_v4.pkl
```

O último comando executa um pipeline real com novas fontes e falha com código não zero se não conseguir calcular; não gera série simulada. O resultado real ainda precisa ser revisado, inclusive o layout B3 e o multiplicador por série. `docs/AUDITORIA_V4.md` detalha decisões, limites e critérios de homologação. `docs/inventario_funcoes.csv` enumera funções, intervalos e hashes AST, e `docs/V3_para_V4.diff` registra cada alteração. `AUDITORIA_V4.json` contém hashes de arquivos e o estado efetivo dos testes.

## Metodologia preservada

- GARCH(2,2), retornos logarítmicos ajustados, períodos civis mensal/semestral/anual, ±1,5σ e ±2σ; bandas ancoradas antes do início do período. Ajuste exige convergência e variância estacionária/finita. BTC-USD apenas anual, em USD.
- GEX faixas DTE 1–30, 31–60, 61–90, 91–180; 60D não entra na confluência. Call W1/W2/W3 somente bandas superiores; Put W1/W2/W3 somente inferiores. Principal W1; secundária W2/W3. Seleção das Walls e fórmula de confluência preservadas; sem score composto ou sinal de compra/venda.
- Spot GEX, preço GARCH e cotação independente não são intercambiáveis. Confluência = |Wall − Banda|/Spot GEX × 100. Distância de mercado = distância do preço independente à zona, normalizada pelo próprio preço.
- Selic realizada BCB SGS 1178, taxa efetiva anual convertida em contínua `log1p(taxa/100)`, hipótese de curva plana, não curva DI. Sem taxa observada válida, atualização falha. Carry por paridade/mediana; q=0 somente hipótese identificada quando faltam pares. BSM proxy para exercício antecipado; GEX Calls−Puts não representa posição de dealers.
- Descoberta automática a partir das relações ativo/opção do cadastro B3 para tickers compatíveis com ativos à vista. Não inclui indiscriminadamente futuros, índices ou todos os derivativos. Moeda BRL, preço por unidade (PricFctr=1 no ativo e na opção), tipos/estilos reconhecidos, DTE/moneyness, OI positivo e dados válidos. OI retido mínimo de 50% do OI informado antes dos filtros por horizonte; não é limiar estatisticamente calibrado. Sem estimativa de OI ausente. A qualidade legada é dos sobreviventes, não a cobertura global.
- Eventos: split/grupamento no período invalida banda até reconciliação; dividendos são contabilizados no diagnóstico e as bandas permanecem nominais. Eventos intradiários ou inconsistências da fonte exigem verificação. Histórico diário precisa ter pregões completos e Adj Close; BVMF do exchange-calendars é aproximação de calendário publicado, não consulta oficial em tempo real.

## Backtest prospectivo

A cada atualização estrutural bem-sucedida, a primeira observação válida de cada dia com preço fresco e zona ainda não atingida é gravada em `.panel_cache/snapshots/`. Não se reconstrói a cadeia passada com dados de hoje. Para avaliar janelas reais após acumular snapshots:

```bash
python backtest_core.py --snapshots .panel_cache/snapshots --sessions 10 --out backtest_results.csv
```

Gera resultados por observação e resumos por bloco/camada e rank/lado/banda/faixa de confluência, com comparação pareada de toque da zona, banda e Wall. Só usa janelas completas e posteriores à publicação, exclui eventos/cotações faltantes, não presume trajetória intradiária. As taxas são descritivas, não probabilidade preditiva comprovada. Sem amostras não calcula taxas. A largura da zona e diferenças de distância afetam comparações; ainda faltam controle de dependência, comparação ajustada por distância e validação fora da amostra.
