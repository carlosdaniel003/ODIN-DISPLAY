# ODIN DISPLAY

Sistema desktop de inspeção neural experimental de displays, independente do ODIN anterior. PyQt6, Qt Multimedia, NumPy, OpenCV headless e PyTorch CPU. Sequência neural fixa HI V3 → BT V2 → USB V3 → FM V2 → AUX V2. Sem configuração de CHECKS, máscaras, receita fotométrica ou suporte. Julgamento visual experimental OK/NG da sequência.

## Executar no Windows

Em instalação existente, preserve a .venv e os pesos locais:

```powershell
git pull --ff-only origin main
.\.venv\Scripts\python.exe main.py
```

Em instalação nova (Python 3.11 ou 3.12 de 64 bits recomendado):

```powershell
git clone https://github.com/carlosdaniel003/ODIN-DISPLAY.git
cd ODIN-DISPLAY
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install -r requirements-neural.txt --index-url https://download.pytorch.org/whl/cpu
```

Copie os checkpoints validados AUX V2 para `reports/aux_v2/aux_expert.pt`, FM V2 para `reports/fm_v2/fm_expert.pt`, USB V3 para `reports/usb_v3/usb_expert.pt`, BT V2 para `reports/bt_v2/bt_expert.pt` e HI V3 para `reports/hi_v3/hi_expert.pt`, com o relatório HI em `reports/hi_v3/report.json`. Preserve as versões anteriores; não retreine para ativar pesos já existentes. Não copie pesos para o Git. No VS Code, selecione o interpretador .venv e use o perfil ODIN DISPLAY. PyQt6 usa GPLv3 ou licença comercial; verifique licenciamento antes de distribuir software proprietário.

## Operação

- Câmera USB externa selecionada por identidade Qt, sem sondar índices OpenCV. Dispositivo ambíguo exige escolha explícita em Configurações da câmera; câmera integrada/virtual conhecida não é selecionada. O indício de desktop sem bateria não comprova câmera externa.
- Configurações de câmera: formato anunciado pelo driver, foco e exposição quando suportados. Preferência de foco e formato persistem por dispositivo; exposição é da sessão atual. Foco Windows KS atua apenas no dispositivo selecionado, sem segundo stream; faixa/valor não são inventados. A prévia permite ajustar foco; confirme nitidez fisicamente.
- Rotação e ROI normalizada persistem por câmera; o ícone gira 90° no sentido horário e redefine ROI. Em Configurações da câmera, Selecionar recorte fecha o diálogo e usa imagem inteira; ESC ou botão direito cancela. Imagem inteira redefine recorte. Mantenha o recorte nativo exigido pelo checkpoint (660 × 200 no modelo atual).
- Tirar foto congela o mesmo frame e salva PNG ORIGINAL (inteiro sem rotação adicional) e RECORTE (orientado, nativo, sem sobreposição). ESC/F11 alterna tela cheia; fechar a janela (Alt+F4) libera câmera.
- A HI V3 inicia automaticamente após frame recente, fora da GUI, um trabalhador, timer de 100 ms, até 10 análises/s em condições favoráveis, sem fila. Ajustes de câmera/recorte/foto pausam análise; retoma com frame novo. Resultados com mais de 500 ms desde recepção ou de geração anterior não são publicados. Recorte incompatível, modelo ausente ou falha bloqueiam a classificação sem fallback. O processo pode aguardar tarefa CPU corrente ao sair.

| Classe | Mensagem |
| --- | --- |
| HI | HI IDENTIFICADO |
| BLUETOOTH | BLUETOOTH IDENTIFICADO |
| USB | USB IDENTIFICADO |
| FM | FM IDENTIFICADO |
| AUX | AUX IDENTIFICADO |
| OUTRO_OK | AGUARDANDO CHECK ATUAL |
| DEFEITO | INDÍCIO DE DEFEITO |
| OFF | PLACA DESLIGADA (HI) ou DISPLAY APAGADO — AGUARDANDO CHECK ATUAL (BT/USB/FM/AUX) |
| INCERTO (score máximo abaixo de 90%) | CLASSIFICAÇÃO INCERTA |

Scores Softmax não são confiança calibrada; OFF é aparência visual, não comprovação elétrica ou de presença. O OK/NG representa apenas o julgamento visual da sequência de CHECKS, não aprovação elétrica ou funcional integral. Defeitos inéditos e transições podem ser classificados incorretamente. Uso supervisionado experimental.

## Treinamento HI (contrato HiExpertV2)

Dataset local: somente PNG RECORTE de uma dimensão/orientação; não misture ORIGINAL.

| Pasta | Classe |
| --- | --- |
| dataset/01_OK_HI | HI |
| dataset/01_OK_OFF | OFF |
| demais dataset/01_OK_* | OUTRO_OK |
| dataset/02_NG_* | DEFEITO |

```powershell
.\.venv\Scripts\python.exe -m odin_display.train_hi --audit
.\.venv\Scripts\python.exe -m odin_display.train_hi --epochs 100 --output reports/hi_v4
```

O diretório de saída deve ser novo; os exemplos individuais usam uma versão futura, somente se autorizada e ainda inexistente. Nunca sobrescrever pesos existentes. CNN de quatro classes, V=max(RGB)/255, pequenas translações e brilho no treino, sem redimensionar. Deduplica pixels e recusa conflitos; exige todas as classes. Relatório por pasta/imagem e matriz de confusão; parada após cinco épocas perfeitas com score mínimo de 90% ou limite de épocas. Métricas de treino não são teste independente. HI V1 e V2 permanecem no histórico/pesos locais, não são carregadas pela V3.

## Validação e testes

```powershell
.\.venv\Scripts\python.exe -m compileall -q main.py odin_display tests
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m odin_display.validate_hi --report reports/hi_validation/regression_final.json
```

A auditoria compara hashes V do relatório de treinamento, avalia checkpoint real via Qt e HiPredictor, reporta faltantes, conflitos, adicionais, acertos e latência de pré-processamento/inferência (não câmera/UI). Para fotos inéditas, salve em reports/hi_validation/photos com os mesmos nomes de classes, em placas/sessões conhecidas; não adicione ao dataset antes da avaliação. Ignora _ORIGINAL e exclui hashes conhecidos e duplicatas exatas.

```powershell
.\.venv\Scripts\python.exe -m odin_display.validate_hi --fresh reports/hi_validation/photos --report reports/hi_validation/fresh_final.json
```

Relatório deve ser novo. Código 1 indica meta não atingida, 2 erro. INCERTO e ERRO contam como falha. Quatro classes necessárias para meta; hash diferente não garante independência física. Teste OFF, HI, outros CHECKS, defeitos conhecidos, novas placas/posições, transições, retirada, desconexão/reconexão e ajustes de câmera. Verifique latência e responsividade no equipamento. Sem homologação automática.

## Histórico da migração

Etapas 1–6: isolamento do motor antigo, interface simplificada, HI V2 contínua, trabalhador neural, ferramentas de validação e limpeza de código legado. A versão anterior à limpeza permanece no commit [a92400b](https://github.com/carlosdaniel003/ODIN-DISPLAY/commit/a92400b3d5bcaaeb3aa70bdceb1e67356036b54990116ac807c43430b4c91e21). Receitas, fotos e calibrações locais não são acessadas ou excluídas pela limpeza. Novos especialistas requerem autorização. Veja [arquitetura](docs/ARCHITECTURE.md) e [regras](AGENTS.md).

## Treinamento BT (offline)

Reutilize dataset existente, exclusivamente RECORTES PNG; arquivos com sufixo _ORIGINAL são ignorados no comando BT. Classes independentes: 01_OK_BT = BLUETOOTH; 01_OK_OFF = OFF; demais 01_OK_* = OUTRO_OK; todas 02_NG_* = DEFEITO. A arquitetura CNN e o motor de treinamento são compartilhados, mas pesos, rótulos e checkpoint são separados. Não retreinar HI.

```powershell
.\.venv\Scripts\python.exe -m odin_display.train_bt --audit
.\.venv\Scripts\python.exe -m odin_display.train_bt --epochs 100 --output reports/bt_v3
```

Saída ativa reports/bt_v2/bt_expert.pt (BtExpertV1) e report.json. Alvo: 100% das imagens de cada pasta com classe correta e score máximo >=90%, cinco épocas consecutivas para parada antecipada; limite 100 épocas por padrão. Se não atingir a meta, salva melhor checkpoint e relatório experimental e retorna 1; erro de execução retorna 2. Nunca sobrescrever pesos. Auditar as quatro classes e dimensões; 100% no treino não comprova generalização ou reconhecimento de defeito inédito. BT é carregado somente ao avançar de HI para BT; o validador HI continua exclusivo de HI.

## Sequência neural HI → BT → USB → FM → AUX

HI, BT, USB, FM e AUX exigem três leituras consecutivas distintas da classe esperada, com intervalo observado mínimo de 200 ms e lacuna máxima de 500 ms. Após HI confirmado, somente BT analisa frames novos. OFF em BT aparece DISPLAY APAGADO — AGUARDANDO BT (piscada pode ser normal); outros estados não confirmam. Quando BT confirma, somente USB passa a analisar frames novos. OFF em USB também é hipótese visual de display apagado, não prova elétrica. Quando USB confirma, somente FM passa a analisar frames novos. OFF em FM indica aparência de display apagado. Quando FM confirma, somente AUX passa a analisar frames novos. OFF em AUX é aparência de display apagado, não confirmação. Após AUX confirmada, sinaliza PLACA APROVADA — OK (5/5 CHECKS) e aguarda OFF visual estável antes de retornar a HI. F2 reinicia em HI, exceto durante OK/NG aguardando OFF; ajustes/perda de frames invalidam evidência parcial, mas não liberam NG. OFF não comprova retirada ou alimentação. Pesos carregados sob demanda e reutilizados; falta de qualquer modelo bloqueia o CHECK, sem fallback. Validação física de piscadas, transições e defeitos ainda necessária.

## Treinamento USB (offline)

Reutilize o dataset de recortes PNG. O especialista USB possui quatro classes: 01_OK_USB = USB; 01_OK_OFF = OFF; demais 01_OK_* = OUTRO_OK; todas 02_NG_* = DEFEITO, inclusive 02_NG_USB. Ignora PNGs _ORIGINAL e usa a mesma CNN e motor de treinamento de HI/BT, com pesos independentes.

```powershell
.\.venv\Scripts\python.exe -m odin_display.train_usb --audit
.\.venv\Scripts\python.exe -m odin_display.train_usb --epochs 100 --output reports/usb_v4
```

Saída ativa V3: reports/usb_v3/usb_expert.pt (contrato UsbExpertV1) e report.json. A V3 é ativa; preserve V1 e V2 em reports/usb_v1 e reports/usb_v2. O identificador de arquitetura e schema do relatório permanecem os mesmos porque as camadas não mudaram. Para um treino futuro autorizado, use outro diretório novo (por exemplo reports/usb_v4), não sobrescreva a V3. Falta de V3 bloqueia USB sem fallback. Meta: 100% das imagens de cada pasta classificadas corretamente com score >=90%; parada após cinco épocas consecutivas cumprindo a meta. Se não atingir, salva o melhor checkpoint experimental e retorna 1; erro de execução retorna 2. Não sobrescreve arquivos. A avaliação é reaplicação ao acervo, não teste independente. USB está integrado após BT; não é necessário retreinar o checkpoint existente.

## Treinamento FM (offline)

Reutilize o dataset de recortes PNG. Classes: 01_OK_FM = FM; 01_OK_OFF = OFF; demais 01_OK_* = OUTRO_OK; todas 02_NG_* = DEFEITO, inclusive 02_NG_FM. Ignora PNGs _ORIGINAL. Mesma CNN e motor de treinamento, com pesos independentes.

```powershell
.\.venv\Scripts\python.exe -m odin_display.train_fm --audit
.\.venv\Scripts\python.exe -m odin_display.train_fm --epochs 100 --output reports/fm_v3
```

Saída ativa: reports/fm_v2/fm_expert.pt (FmExpertV1) e report.json. Meta de 100% por pasta com score >=90%, cinco épocas consecutivas para parada antecipada. Se não atingir, salva o melhor checkpoint experimental e retorna 1; erro retorna 2. Não sobrescreve pesos. A avaliação é reaplicação ao acervo, não teste independente. FM V2 está integrado após USB V3; use o checkpoint existente, sem retreinar. Valide diferentes frequências e capturas inéditas.

## Treinamento AUX (offline)

Reutilize o dataset de recortes PNG. Classes: 01_OK_AUX = AUX; 01_OK_OFF = OFF; demais 01_OK_* = OUTRO_OK; todas 02_NG_* = DEFEITO, inclusive eventual 02_NG_AUX. Ignora PNGs _ORIGINAL. Mesma CNN e motor de treinamento, pesos independentes.

```powershell
.\.venv\Scripts\python.exe -m odin_display.train_aux --audit
.\.venv\Scripts\python.exe -m odin_display.train_aux --epochs 100 --output reports/aux_v3
```

Saída ativa: reports/aux_v2/aux_expert.pt (AuxExpertV1) e report.json. Meta de 100% por pasta com score >=90%, cinco épocas consecutivas para parada antecipada. Se não atingir, salva melhor checkpoint experimental e retorna 1; erro retorna 2. Não sobrescreve pesos. Avaliação por reaplicação ao acervo, não teste independente. AUX V2 está integrado após FM V2; utilize o checkpoint existente, sem retreinar. Ausência de defeitos AUX específicos no dataset limita a validação desse tipo de defeito.

## Ciclo visual OK/NG

Cartões dos cinco CHECKS: amarelo ATUAL, verde APROVADO, cinza PENDENTE e vermelho REPROVADO. Mensagem persistente de avanço acima dos cartões. Após AUX confirmada, banner OK 5/5 e espera por OFF estável, monitorado pelo AUX. O banner e os cartões permanecem até liberação por OFF. DEFEITO válido em qualquer CHECK, com limiar existente >=90%, trava NG após três frames distintos consecutivos, intervalo observado >=200 ms e lacuna <=500 ms; a prévia exibe o exato recorte inferido e mantém os scores desse frame. A câmera continua adquirindo imagens; somente o especialista que reprovou monitora OFF. Liberação NG: ao menos três frames distintos consecutivos OFF cobrindo >=1s, lacuna <=500ms. Piscadas breves, INCERTO, OUTRO_OK, perda de câmera ou F2 não liberam. Ajustes de geometria, foto e troca de dispositivo bloqueados durante NG; reconexão do mesmo dispositivo pode retomar o monitoramento. A captura de nova placa retorna a HI após OFF. O julgamento existe na sessão, não é persistido nem comunicado a equipamento externo. A liberação por OFF visual não prova troca física da placa. Validação em produção ainda necessária.

## Auditoria geral dos cinco especialistas

Feche o ODIN antes de auditar para evitar concorrência de CPU. Depois de acrescentar fotografias rotuladas ao dataset, execute:

```powershell
.\.venv\Scripts\python.exe -m odin_display.audit_experts --report "reports/auditoria_geral/audit_$(Get-Date -Format yyyyMMdd_HHmmss).json"
```

O comando usa as versões ativas do registro, carrega uma rede por vez e avalia todos os recortes PNG rotulados, ignorando _ORIGINAL. Mesma decodificação Qt, contrato e limiar de 90% da inspeção. PRESERVAR = todas as imagens corretas; RETREINAR = classificação incorreta ou incerta; VERIFICAR = problema técnico, pesos ausentes/incompatíveis ou dataset inválido. O relatório JSON registra hash dos pesos, auditoria do dataset, acertos por pasta/classe, matriz de confusão, scores e caminhos dos erros. Retorno 0: todas preservadas; 1: retreinamento indicado; 2: erro técnico (tem prioridade). Não altera fotos, pesos, versões ativas ou relatórios existentes. Sem retreinamento automático. Não comprova desempenho independente ou cobertura de imagens anteriormente removidas do acervo.

## Retreinamento seletivo em lote (offline)

Feche o ODIN. Use o relatório de auditoria gerado após a última atualização do dataset:

```powershell
.\.venv\Scripts\python.exe -m odin_display.retrain_experts --audit "reports/auditoria_geral/audit_20261209_130852.json" --epochs 100 --report "reports/retreinamento/lote_$(Get-Date -Format yyyyMMdd_HHmmss).json"
```

Substitua o caminho de auditoria pelo relatório atual em lotes futuros. O comando confere todos os hashes dos pesos ativos e a identidade dos recortes/rótulos contra a auditoria; se houve mudança ou recomendação VERIFICAR, resolva a causa e audite novamente. Treina somente RETREINAR, um por vez, sobre o acervo inteiro, com seed 42, batch 8, mesma CNN e meta de 100% com score >=90%. Ignora _ORIGINAL. Usa a próxima versão após a maior encontrada em reports/<check>_vN; não sobrescreve nem ativa pesos. Valida os checkpoints gravados com o mesmo preditor da interface e registra resultados, hashes e caminhos no resumo. CANDIDATO_VALIDADO significa aprovação no acervo de treino, não homologação; META_NAO_ATINGIDA ou ERRO não autorizam ativação. Retorno 0: todos preservados ou candidatos validados; 1: meta não atingida; 2: erro técnico. Envie o resumo e os report.json e checkpoints candidatos para revisão antes de ativar. Não altere o dataset durante o lote.

## Versões ativas após o lote de 09/12/2026

| CHECK | Pesos ativos | Backup anterior |
| --- | --- | --- |
| HI | reports/hi_v3/hi_expert.pt | reports/hi_v2 |
| BT | reports/bt_v2/bt_expert.pt | reports/bt_v1 |
| USB | reports/usb_v3/usb_expert.pt | reports/usb_v2 |
| FM | reports/fm_v2/fm_expert.pt | reports/fm_v1 |
| AUX | reports/aux_v2/aux_expert.pt | reports/aux_v1 |

Ativação autorizada com base em lote_20261209_131440.json (28/28 por especialista, 140/140 no conjunto de avaliações). Os arquivos já treinados continuam locais. Compare SHA256 com candidate_sha256 do resumo e execute auditoria geral após atualizar o código. Não há fallback automático. Contratos estruturais e schemas não mudaram; validação no acervo não representa aprovação de produção. Testes de imagens inéditas e defeitos específicos AUX pendentes.

## Destaque visual após NG — segmentos físicos

Após julgamento NG, o diagnóstico isolado localiza os quatro caracteres A–G (28 segmentos) e os indicadores FM e ponto, usando geometria calibrada para recorte nativo 660 × 200. Compensa translação de até 20 pixels, mede núcleos dos segmentos e distingue estados aceso, apagado e indeterminado. Compara com referências OK locais (até 128 PNGs, sem ORIGINAL), sem presumir o CHECK atual como modo físico. Não destaca estados incertos ou padrões ambíguos. Em FM, numerais válidos diferentes não são defeitos por si só; diferenças em numeral inválido exigem consenso das alternativas mais próximas. Frequências ou padrões muito diferentes podem ficar sem localização. Amarelo FALTA indica que o segmento deveria estar aceso; vermelho EXTRA indica que deveria estar apagado. Os rótulos identificam a posição e letra (ex.: 4D), ou indicador FM/PONTO. Nenhum resultado altera julgamento, pesos ou liberação OFF. Sem retreinamento. Geometria específica do display e pose calibrada; não garante localização de defeitos inéditos, especialmente quando formam outro caractere válido. O diagnóstico é auxiliar e experimental.

Auditoria offline, mesma função utilizada na prévia congelada:

```powershell
.\.venv\Scripts\python.exe -m odin_display.audit_defect_detail --report "reports/diagnostico_ng/audit_$(Get-Date -Format yyyyMMdd_HHmmss).json"
```

O relatório v2 inclui nome, tipo e coordenadas de cada segmento sugerido. A distância representa divergência de estados conhecidos dividida por 30, não confiança. Calibração sobre 28 imagens reais: 4D localizado em todos os nove NG; uma foto FM também tem indicador FM apagado em relação ao OK, hipótese que precisa de confirmação. Não confundir cobertura com validação independente.

Correção BT: quando a referência do segundo caractere é DEF (L) e a leitura completa é BCDEFG, os três segmentos adicionais B/C/G são considerados indeterminados para o destaque, conforme retorno do operador sobre falsos marcadores. A regra só se aplica após identificação não ambígua de BT; não desativa segmentos individualmente e não muda julgamento ou a métrica de divergência bruta. A mesma combinação, caso seja defeito real em outra placa, não pode ser distinguida por essa regra auxiliar. Recortes OK nativos dessa variação ainda são necessários para validação física.

## Generalização — etapa 1: candidatos de defeitos sintéticos

Com ODIN fechado, gere um lote isolado a partir das referências OK atuais:

```powershell
.\.venv\Scripts\python.exe -m odin_display.generate_defects --output "reports/synthetic_defects/lote_$(Get-Date -Format yyyyMMdd_HHmmss)"
```

Gera recortes PNG de luminosidade V nativa 660x200 separados do dataset, em pastas 02_NG por modo. Simula faltas individuais, segmentos extras usando uma referência doadora na mesma posição, redução de brilho, caracteres inteiros faltando e pares de faltas. Usa a geometria calibrada, verifica estados após a edição, descarta padrões OK conhecidos, OFF, frequências plausíveis, variante BT ambígua e alterações não pretendidas. Não gera todos os defeitos possíveis; quando não há doador ou leitura confiável, descarta a tentativa. O manifesto registra origens, doadores, hashes V, estados, segmentos, descartes e quantidades. Todos os resultados são candidatos para revisão, não defeitos reais confirmados. Não copie para o dataset nesta etapa. Não altera o julgamento, pesos, fotos ou parâmetros da câmera; não executa treino ou auditoria de resistência. Não use variantes da mesma foto (incluindo fontes doadoras) para demonstrar independência. A aparência do halo, reflexos e fundo reconstruído pode diferir de defeitos físicos; revisão visual e fotos reais inéditas continuam necessárias.

Teste da etapa:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_synthetic_defects.py" -v
```

## Generalização — etapa 2: auditoria de resistência neural

Feche o ODIN e use o lote gerado na etapa 1:

```powershell
.\.venv\Scripts\python.exe -m odin_display.audit_resilience --batch "reports/synthetic_defects/lote_20261209_141856" --report "reports/resilience/audit_$(Get-Date -Format yyyyMMdd_HHmmss).json"
```

Substitua o caminho em futuros lotes. Confere manifesto, arquivos, hashes V dos candidatos, origens e doadores, estados e contagens; rejeita lote adulterado ou incompatível. Usa os cinco pesos ativos, um por vez, pela mesma avaliação Qt do ODIN, limiar 90%. DEFEITO = detecção do candidato; CHECK_INCORRETO = classe-alvo indevida, risco de avanço; OUTRO_OK = não detectado, sem avanço; OFF = risco de liberação indevida; INCERTO = não confirma CHECK; ERRO = falha técnica. O relatório registra cada inferência, scores, latências, métricas por modo/tipo/segmento/origem e casos HI sem I. Segmentos de falhas múltiplas participam de mais de um grupo, sem somar esses grupos como total de imagens. Saída 0: todos candidatos detectados; 1: falha de detecção; 2: erro técnico. Não altera nenhum arquivo de origem, peso ou julgamento, nem treina. Resultados de stress em candidatos sujeitos a revisão, sem independência física ou avaliação temporal. A etapa seguinte precisa de autorização.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_neural_resilience.py" -v
```

## Generalização — etapa 3: retreinamento automático com reserva por origem

Não é necessário revisar manualmente as imagens. Sem --review, o treinamento faz triagem estrutural automática dos recortes e registra exclusões e human_reviewed=false. A opção --review permanece disponível para revisão voluntária. Com ODIN fechado:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_neural_resilience_training.py" -v
.\.venv\Scripts\python.exe -m odin_display.train_resilience --audit "reports/resilience/audit_20261209_142606.json" --baseline "reports/retreinamento/lote_20261209_131440.json" --batch "reports/synthetic_defects/lote_20261209_141856" --epochs 100 --report "reports/resilience_training/lote_$(Get-Date -Format yyyyMMdd_HHmmss).json"
```

O treino exige triagem dos candidatos, hashes ativos/manifesto compatíveis e preservação de todas as fotos da regressão anterior. Reserva uma origem por modo (seed 42), exclui variantes que cruzem partições por doador, e não treina nas referências reais reservadas. Para o lote de 390, se todos passarem na triagem, são 227 sintéticos treino, 75 reserva e 88 excluídos por cruzamento; 23 fotos reais treino e 5 reserva (28 avaliadas na regressão). Se a triagem eliminar cobertura de modo ou caso prioritário HI sem I, o comando bloqueia e requer novas referências. Amostragem balanceada por classe e avaliação de todo treino por época; arquitetura, limiar e contrato de checkpoint inalterados. Treina somente especialistas com falhas nos candidatos aceitos, em próxima versão nova; as versões atuais não são modificadas. Avalia quatro conjuntos separados pelo mesmo preditor Qt, sem escolher a melhor época pela reserva. Retorno 0: metas atingidas/preservados, 1: meta não atingida, 2: erro técnico. Nenhuma ativação; enviar resumo para análise. Reserva por hash de foto e doador em lote já gerado, não teste independente por placa/sessão. Validação física inédita indispensável; não iniciar etapa 4 sem autorização.

## Aprendizado por segmentos — etapa 1: interface de anotação

A janela de anotação é independente do ODIN ao vivo e é aberta pela CLI, sem botão na interface principal. Preferir executar com inspeção fechada:

```powershell
.\.venv\Scripts\python.exe -m odin_display.segment_annotation_dialog
```

Lista recortes PNG rotulados do dataset real, sem ORIGINAL, em resolução 660×200. Selecione ID e estado e arraste um retângulo na foto; clique numa marca existente para selecionar, use Aplicar estado para manter suas coordenadas. Sugestões do localizador são tracejadas até confirmação. Estados normal aceso, normal apagado, NG faltando, NG extra, observado aceso/apagado sem expectativa conhecida e indeterminado são distintos. Nenhum segmento aceso indica observação sem inferir OFF normal; OFF normal é uma ação explícita separada. Desfazer, navegar, ocultar caixas apagadas e confirmar revisão opcional. A etapa 1 era temporária; a etapa 2 abaixo habilita persistência. Não há treinamento, alterações de dataset, pesos ou julgamento. A próxima etapa exige OK.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_segment_annotation.py" -v
```

## Aprendizado por segmentos — etapa 2: geração e armazenamento automático

Abra o anotador pela CLI acima e clique **Gerar anotações de todo o dataset**. Nenhuma confirmação individual é necessária. Gera e salva todos os recortes rotulados compatíveis em reports/segment_annotations/annotations.sqlite3, recupera ao reabrir e preserva correções existentes ao repetir a geração. Fotos novas/substituídas recebem identidade própria; fotos originais não são alteradas. Marcações incertas permanecem desconhecidas, e OFF automático só recebe estados apagados se for foto rotulada OFF inteiramente escura (V máximo <=130), sem considerar as posições nominais como registradas. Estado SALVA não equivale a revisão humana; REV é confirmação explícita opcional. Correções e desfazer são gravados como novas revisões, sem apagar histórico. Relatório generation_*.json na mesma pasta informa contagens e erros. Alternativamente, com ODIN fechado:

```powershell
.\.venv\Scripts\python.exe -m odin_display.segment_annotation_store
````

Testes:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_segment_annotation*.py" -v
```

O banco não é versionado. Não há treino ou mudança no julgamento; etiquetas automáticas dependem da geometria e referências atuais, não comprovam correção física. A próxima etapa exige OK.

## Aprendizado por segmentos — etapa 3: ODIN SEGMENT V1

Com ODIN e anotador fechados, após gerar anotações de todo o dataset:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_segment_training.py" -v
.\.venv\Scripts\python.exe -m odin_display.train_segments --epochs 150 --output reports/segment_v1
```

Não exige anotação/revisão manual. Abre banco SQLite somente leitura, valida cada recorte e revisão atual, recusa anotações ausentes/desatualizadas e conflitos, deduplica V. Treina CNN local compartilhada sobre janelas nativas 64×64 em posições nominais, com 30 logits independentes (Sigmoid), BCE mascarada e balanceamento de estados conhecidos. Não utiliza a pasta, modo, CHECK, estados esperados ou leitura geométrica como entrada neural. Preserva coordenadas anotadas no banco para futura etapa de localização; V1 aprende estados, não contornos ou novas posições físicas. CPU, seed 42, batch 4, limite de 150 épocas ou cinco perfeitas nos rótulos conhecidos. Métricas de reaplicação ao treino, com limiar experimental >=90% aceso, <=10% apagado e intermediário INCERTO. Reporta suporte aceso/apagado por segmento e estado ausente (sem inferir capacidade comprovada). Retorno 0: todos os estados conhecidos corretos e cobertura dos dois estados em cada segmento; 1: meta ou cobertura não atingida, candidato salvo; 2: erro técnico. Saída nova reports/segment_v1/segment_model.pt e report.json; para repetir, use outro diretório novo reports/segment_v2 etc. A versão de arquitetura continua OdinSegmentV1. Nenhum peso anterior é sobrescrito ou ativado. Sem auditoria independente nesta etapa, sem modificação dos cinco especialistas, câmera ou julgamento. Envie report.json antes de autorizar etapa 4.

## Aprendizado por segmentos — etapa 4: auditoria do checkpoint

Com ODIN e anotador fechados:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_segment_audit.py" -v
.\.venv\Scripts\python.exe -m odin_display.audit_segments --model-dir reports/segment_v1 --report "reports/segment_audit/audit_$(Get-Date -Format yyyyMMdd_HHmmss).json"
```

Audita checkpoint e relatório originais, hashes, metadados e revisões do banco; recusa fotos/revisões alteradas. Carrega weights_only CPU com contrato estrito; reproduz as previsões individuais com batch 1, cinco aquecimentos e três repetições (84 inferências medidas no acervo de 28 fotos). Registra latência de tensor V em memória + inferência + sigmoid e extração dos scores, excluindo captura, PNG, Qt e interface. Relata divergências numéricas com tolerância 1e-4, mudanças de estado, estados incertos, pontuações próximas do limiar e métricas por segmento/pasta. Pares observado/esperado conhecidos são analisados apenas para conferir os estados faltantes/extras anotados; não há julgamento do modo. Retorno 0: meta completa; 1: alguma meta/cobertura não atingida (incluindo ausência de exemplos acesos de 1A/1B), relatório salvo; 2: falha técnica. Nenhuma revisão manual ou retreinamento; não sobrescreve pesos, dados ou relatórios. Regressão do treino, não validação independente. Envie relatório antes de autorizar etapa 5.

## Aprendizado por segmentos — etapa 5: teste de resistência sintético

Com ODIN e anotador fechados, use o lote existente e a auditoria real da etapa 4:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_segment_resilience.py" -v
.\.venv\Scripts\python.exe -m odin_display.audit_segment_resilience --batch "reports/synthetic_defects/lote_20261209_141856" --audit "reports/segment_audit/audit_20261210_071457.json" --model-dir reports/segment_v1 --report "reports/segment_resilience/audit_$(Get-Date -Format yyyyMMdd_HHmmss).json"
```

Verifica manifesto, hashes V e origens/doadores, triagem estrutural automática, checkpoint e regressão real antes do lote. Não exige goal_met da etapa 4 por ausência de exemplos acesos de 1A/1B, mas exige todos os estados conhecidos corretos e estabilidade. Avalia 390 candidatos se todos passarem, 30 estados por imagem. Separar alterados/preservados, resultados por tipo/modo/segmento/origem, casos HI sem I, falsa previsão totalmente apagada e comparação experimental com padrão original fornecido pelo manifesto. Estados de referência nulos (dim) não pontuam; reportar distribuição de previsões e redução de score sem tratar como detector de luminosidade. Conhecidos incertos são falhas. Cobertura de alterações e dois estados por segmento reportada separadamente, inclusive exemplos ausentes. Retorno 0: meta completa experimental, 1: falhas/cobertura incompleta/referências alteradas indeterminadas, relatório salvo; 2: erro técnico. Não treina nem altera qualquer modelo, fotos, banco ou inspeção. Sintéticos derivados das fotos de treino não comprovam generalização física nem julgamento temporal. Envie o JSON antes de decidir próximos passos.

## Aprendizado por segmentos — etapa 5.1: ODIN SEGMENT V2

Com ODIN e anotador fechados:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_segment_refinement.py" -v
.\.venv\Scripts\python.exe -m odin_display.train_segment_v2 --batch "reports/synthetic_defects/lote_20261209_141856" --audit "reports/segment_resilience/audit_20261210_072214.json" --epochs 300 --output reports/segment_v2
```

V2 nasce com pesos novos e janelas nativas 48x32 (verticais transpostas) para reduzir contexto vizinho. Valida dados e relatório V1 e aplica triagem automática; divisão por origem/doador fixa seed 42, 227 treino/75 reserva/88 cruzados no lote anterior, 23 reais treino/5 reserva; números são verificados no relatório. BCE mascarada balanceada, peso adicional de faltas/extras/reais e erros online de treino; nenhuma seleção pela reserva. Até 300 épocas, batch 8, parada após cinco épocas perfeitas no treino. Reabre candidato salvo e avalia real completo e reservado, sintéticos separados e completos, comparação V1 por subconjunto e latência. Dim desconhecido não vira apagado. Retorno 0: metas e cobertura completa, 1: candidato salvo com metas ou cobertura pendentes, 2: erro técnico. Saída reports/segment_v2/segment_model.pt e report.json, diretório novo obrigatório. Reserva por hash já observada na V1, não teste cego/físico. Preservar V1, cinco especialistas e julgamento. Envie report.json antes de avançar.

## Aprendizado por segmentos — etapa 5.2: refinamento ODIN SEGMENT V3

Com ODIN e anotador fechados, preserve reports/segment_v2 integralmente:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_segment_final_refinement.py" -v
.\.venv\Scripts\python.exe -m odin_display.train_segment_v3 --batch "reports/synthetic_defects/lote_20261209_141856" --audit "reports/segment_resilience/audit_20261210_072214.json" --epochs 100 --output reports/segment_v3
```

Valida hashes/relatórios, snapshot e partição V2; inicia dos pesos V2 (arquitetura OdinSegmentV2). Mesma reserva e cruzados excluídos. Reforça vizinhos apagados de extras e PONTO no treino, acrescenta margem e taxa menor, testa duas perturbações moderadas fixas apenas do treino para seleção. Época 0 pode vencer; não usar resultados da reserva ou cruzados na escolha. Até 100 épocas por padrão; parada após cinco perfeitas canônicas/de estresse e pelo menos 30 épocas. Saída nova, relatório schema odin-segment-refinement-v3 compara V1/V2 nos mesmos conjuntos. Meta adicional 100% de estados sintéticos conhecidos; cobertura 1A/1B e dim continua separada. Retorno 0 metas e cobertura, 1 candidato salvo com pendências, 2 erro. Reserva já observada não é teste cego, sem homologação. Não ativa; envie report.json e segment_model.pt antes da próxima etapa.

## Aprendizado por segmentos — etapa 5.3: comparação física V2 × V3

Colete novos recortes PNG reais 660×200 sem marcações, usando a captura existente do ODIN. Não acrescente ao dataset. Crie reports/segment_physical/lote_01/photos e organize por 01_OK_HI, 01_OK_BT, 01_OK_USB, 01_OK_FM, 01_OK_AUX, 01_OK_OFF e 02_NG_HI/BT/USB/FM/AUX conforme o modo físico/condição conhecidos. Dentro de cada pasta, use uma subpasta placa_sessao (ex. P01_S01), o mesmo ID para todas as fotos dessa placa/sessão. Use placas/sessões realmente novas, diferentes frequências FM, variações BT, OFF e defeitos físicos, se disponíveis. Não copie sintéticos, não provoque defeitos na placa. Arquivos _ORIGINAL ignorados. Exemplo photos/01_OK_HI/P01_S01/1.png. Feche ODIN antes da comparação.

```powershell
.\.venv\Scripts\python.exe -m odin_display.audit_segment_physical --lot reports/segment_physical/lote_01 --prepare
.\.venv\Scripts\python.exe -m odin_display.audit_segment_physical --lot reports/segment_physical/lote_01 --review
.\.venv\Scripts\python.exe -m odin_display.audit_segment_physical --lot reports/segment_physical/lote_01
```

--prepare gera anotações automáticas em SQLite exclusivo do lote; --review opcional abre anotador sem scores para confirmar/corrigir referências, não modifica pesos; terceiro comando compara as mesmas capturas inéditas nos dois modelos, cinco aquecimentos e três repetições alternadas por modelo. Hashes históricos reais/sintéticos e duplicatas excluídos; divergências e referências desconhecidas explícitas. Relatório comparison_*.json no lote, com métricas por segmento/pasta/placa_sessao, referências revisadas separadas das automáticas e latência CPU. Sem seleção automática, treino, integração ou homologação. Hash inédito não prova independência física; pseudo-rótulos não comprovam precisão física. Se não houver revisão, resultados são diagnósticos provisórios. Envie relatório para análise antes da próxima etapa. Teste: python -m unittest discover -s tests -p test_segment_physical.py -v.

## Integração experimental — ODIN SEGMENT V3 no diagnóstico pós-NG

A coleta física da etapa 5.3 permanece opcional neste momento. Após NG, o trabalhador de diagnóstico existente carrega sob demanda reports/segment_v3/segment_model.pt e report.json (hash V3 autorizado), lê 30 estados do recorte congelado e referências OK do dataset já existente. Usa a geometria somente para posicionar retângulos; a comparação conservadora de padrões e tratamento BT/FM são preservados. Não há fallback óptico ao vivo. Estados incertos ou sem suporte são indeterminados; modelo ausente/incompatível ou padrão ambíguo deixa localização indisponível, sem mudar NG. Nenhuma nova foto, anotação ou treino necessários para iniciar. Os cinco especialistas e regras OK/NG/OFF permanecem inalterados. O leitor óptico permanece para geração de anotações e auditoria histórica. Para testar o mesmo diagnóstico V3 offline com as fotos existentes:

```powershell
.\.venv\Scripts\python.exe -m odin_display.audit_defect_detail --neural-v3 --report "reports/diagnostico_ng/audit_v3_$(Get-Date -Format yyyyMMdd_HHmmss).json"
```

A auditoria contabiliza localizações, não comprova acerto físico, e erro técnico retorna 2. Latência de ~1.67ms anterior era somente uma inferência; diagnóstico inclui leitura das referências, registro e carga inicial. V3 é auxiliar experimental, não homologada; observar novas ocorrências reais e resposta da interface. Não versionar pesos/relatórios. Sem alteração de dataset ou julgamento.

## Correção HI — dupla validação neural antes do avanço

HI V3 sozinha aprovou H sem I em operação. Agora cada candidato HI é avaliado também pela SEGMENT V3 no mesmo recorte, no trabalhador existente. Padrão esperado completo: 2B/C/E/F/G e 3B/C acesos, demais apagados. Somente concordância dos 30 estados conhecidos permite confirmar HI nos três frames existentes. Divergência completa repetida com mesma assinatura por três frames distintos e >=200ms (lacuna <=500ms) trava NG e congela o último recorte; incerteza, falta de suporte ou leitura totalmente apagada impedem avanço sem reprovar. Falha de carga/inferência V3 bloqueia HI, sem fallback. Scores HI originais permanecem nas barras, motivo SEGMENT V3 separado, tempo inclui ambas inferências. DEFEITO original passa a usar confirmação temporal conforme seção mais recente; OFF estável para liberar NG inalterado; BT/USB/FM/AUX sem guarda adicional. Não retreinar. Com ODIN fechado, execute compileall e unittest discover -s tests -v; depois teste HI íntegro, H sem I, piscada/posição incerta e liberação OFF supervisionada. Não é prova de desempenho físico independente; screenshot não equivale ao recorte nativo inferido.

## Dupla validação dos cinco CHECKS e localização de caractere ausente

A guarda SEGMENT V3 agora atua em candidatos de HI, BT, USB, FM e AUX, sempre no mesmo frame e trabalhador do especialista atual. HI/BT/USB/AUX usam padrões completos calibrados; BT aceita a combinação B/C/G conjunta relatada pelo operador somente com demais estados corretos e BT concordante. FM usa numerais válidos (três dígitos, primeiro vazio ou 1), FM/PONTO acesos, sem fixar a frequência. Estado sem suporte ON 1A/1B não é presumido; FM com primeiro dígito 1 pode ficar bloqueado até cobertura física. Divergência conhecida consensual repetida em 3 frames/200 ms reprova; incerteza/ambiguidade impede avanço. Não garante detectar falha que forma outro numeral válido. DEFEITO original passa a usar confirmação temporal conforme seção mais recente; OFF estável mantido. Não treina nem altera pesos. Diagnóstico pós-NG permite registro esparso dos dois núcleos restantes, ex. apenas I; distância >4 apenas quando glifos inteiros faltam e demais estados correspondem inequivocamente a um modo. Sem marcação se posição ou modo não confiáveis. Testar suíte completa, auditoria --neural-v3 e todos os modos fisicamente, inclusive FM variável e BT; não é homologação.

## Visão neural completa dos segmentos

Abaixo da câmera, o painel VISÃO NEURAL — ODIN SEGMENT V3 mostra os 30 estados reais do último frame analisado pela segunda rede: verde aceso, cinza apagado, laranja incerto, amarelo falta, vermelho extra. Contagens aceso/apagado/incerto somam 30 quando há leitura. O ID do frame identifica a amostra, não implica sincronismo com cada frame da prévia ao vivo. Reutiliza a leitura da guarda existente: OUTRO_OK/OFF/INCERTO do especialista não acionam V3, então aparece SEM LEITURA V3 VÁLIDA, sem inferência adicional. NG mantém a leitura do recorte congelado; NG do especialista aguarda diagnóstico, que fornece estados e marcações do mesmo recorte. Se não houver leitura possível, não inventa estados. Limpa ao mudar CHECK, perder frescor, pausar sem NG ou liberar por OFF. Nenhum peso/limiar/ciclo alterado; sem retreinamento. Testar compileall e suíte completa, confirmar espaço disponível na tela e legibilidade.

## Interface responsiva — identidade ODIN AOI

Tema compartilhado escuro/amarelo dourado com cabeçalho, barra de operação, painéis de câmera, visão neural e resultado. Em largura lógica inferior a 940 px, os painéis passam a ser empilhados; abaixo de 820 px de altura, os espaçamentos e a visão esquemática ficam compactos. Rolagem de segurança no workspace quando o conteúdo não couber; nenhum CHECK é truncado intencionalmente. A imagem mantém sua proporção e os recortes nativos não são alterados. Verificar 1366×768, 1920×1080 e escala de DPI do Windows, inclusive NG com diagnóstico longo.

Refinamento visual: cabeçalho com emblema inspirado na referência e trilhas estáticas, bordas finas, estados OK/NG mais suaves. Configurações da câmera se limitam à área útil inicial do monitor, têm conteúdo rolável e botão Salvar foco e fechar fora da rolagem; ações de geometria empilham abaixo de 500 px. F11/ESC saem da tela cheia inicial para maximizado; após alternância a partir de janela normal, restauram sua geometria anterior. ESC durante seleção continua cancelando recorte. Validar no Windows com DPI e múltiplos monitores.

Paleta visual amarela/dourada inspirada em Tron Legacy: emblema, trilhas, molduras, botões, barras e seleção do recorte passam a dourado sobre fundos escuros. Mantidos os estados OK verdes, NG rosados/vermelhos, incerteza laranja e as cores diagnósticas dos segmentos. Nenhuma mudança no layout ou comportamento.

O emblema do cabeçalho usa a geometria original do ODIN AOI (test_rede_neural, branch feature/odin-ng-wall, commit 2a83ad2c62115def814c8e4dd9eef31e68e2c5e8, src/ui/odin_theme.py (odin_icon mark), correspondente a src/monitor/odin-mark.svg), com a cor dourada do DISPLAY. Dimensões e demais elementos permanecem inalterados.

## Ícone e atalho ODIN - DISPLAY (Windows)

Com o programa fechado, na raiz do projeto e com .venv existente, execute uma vez:

```powershell
.\.venv\Scripts\python.exe -m odin_display.ui_identity --install-shortcut
```

Cria ou atualiza somente ODIN - DISPLAY.lnk na área de trabalho do usuário, apontando ao pythonw.exe do ambiente atual, main.py absoluto e diretório de trabalho do projeto. ICO dourado local .odin-display/odin-display.ico (sete resoluções), sem console ao abrir pelo atalho. A aplicação usa identidade ODIN.Display.Inspection, ícone Qt e propriedades de relançamento do Shell Windows. Para fixar, abra pelo atalho e use Fixar na barra de tarefas; ícones antigos podem precisar ser desafixados. Sem privilégios de administrador, sem alterar o AOI. O arquivo assets/odin-mark.svg está pronto para favicon, mas o DISPLAY ainda não oferece uma interface web. Validar no Windows real.

A instalação do atalho usa a API nativa IShellLinkW/IPersistFile, sem executar PowerShell. O local da área de trabalho é obtido por QStandardPaths, inclusive quando redirecionado. Se a criação for impedida por políticas ou permissões, o comando retorna código 1 e mostra destino, diretório de trabalho e ícone para criação manual autorizada pelo Explorer. Não exige nem altera o modo de linguagem do PowerShell.

## Tela de inicialização ODIN DISPLAY

Ao abrir pelo atalho existente ou main.py, o HUD dourado centralizado mostra as etapas Bibliotecas (NumPy/OpenCV), CHECKS (registro HI/BT/USB/FM/AUX), Segmentos (importação dos módulos V3) Interface (construção da janela) e Câmera (abertura e primeiro frame aceito). A barra segmentada marca conclusão de etapas, não estimativa de tempo. Os pesos continuam sob demanda no worker de inspeção; a janela é construída oculta e inicia a câmera pela mesma política e perfil de sempre. O primeiro frame aceito após o ajuste inicial de foco inicia a preparação neural, mantendo o mesmo stream; sem câmera, seleção ambígua ou falha, a interface abre para permitir configuração. A espera da splash pela câmera é limitada a 10 s, sem modificar o timeout de recuperação normal. HI V3 e guarda SEGMENT V3 são preparados no worker existente e a primeira leitura real recente é exibida ao abrir. Essa leitura não conta para julgamento; a inspeção começa com frames novos. A espera neural é limitada a 15s; falha ou timeout libera a janela. Não há espera artificial. O HUD usa o mesmo desenho vetorial da splash AOI, com a marca dourada DISPLAY e escala conforme monitor. Em erro fatal de importação/construção, mensagem explícita. Nenhum novo atalho é necessário.

## Proteção contra frames de transição

Os cinco especialistas exigem três resultados DEFEITO válidos consecutivos, distintos, cobrindo >=200 ms (lacuna <=500 ms) antes de NG. Um indício isolado não congela nem reprova; outro rótulo ou interrupção limpa a evidência. A aprovação existente e a confirmação independente do SEGMENT V3 não mudam, sem empilhar duas janelas. Scores originais permanecem visíveis, e somente o frame de confirmação é congelado. Amostragem 100 ms e liberação OFF >=1s preservadas. 200 ms é mínimo observado, não delay nem garantia de latência total. Validar fisicamente funções de 1s e defeitos breves/persistentes; eventos que não persistirem podem não gerar NG. Sem homologação.

Após OK, o CHECK visual indicado é OFF; AUX continua como especialista do monitor. OFF estável por >=1s libera os cartões e retorna a HI. Não reclassifica uma placa já aprovada durante a espera. Na inicialização a splash prepara HI e SEGMENT V3 e primeira leitura sem reiniciar controlador na abertura normal; demais especialistas permanecem sob demanda. A indicação de espera só é omitida quando houve leitura recente válida; erros e timeout não simulam prontidão. Validar tempo real de boot e ciclo físico.
