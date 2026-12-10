# Arquitetura — ODIN DISPLAY neural

## Fluxo ativo

main.py → MainWindow → CameraSession / LivePreview → recorte nativo → NeuralLiveController → ExpertRegistry → ExpertPredictor → NeuralResultPanel.

### Captura e interface

- main.py: aplicação Qt e ciclo de vida.
- window.py: composição, tela cheia, seleção de câmera, perfis QSettings, pausa/retomada neural e fotografia.
- camera_policy.py: identificação conservadora por metadados; sem índice OpenCV.
- camera.py: único proprietário de QCamera, QMediaCaptureSession e QVideoSink; mantém último QVideoFrame, ID monotônico e timestamp de recepção. Emissor antigo rejeitado, fechamento libera câmera.
- camera_settings.py, focus_policy.py, windows_focus.py: ajustes do dispositivo, preferência de foco e backend Windows KS pontual; sem nova captura. Formato e foco por dispositivo; exposição de sessão. Driver limita recursos; validar fisicamente.
- view_geometry.py: rotação, letterbox, seleção ROI e judgment_image nativo compartilhado pela captura e inferência.
- preview.py: pintura coalescida da última imagem, sem máscaras ou inferência no paintEvent; exibe recorte congelado quando NG, independente da captura.

### Neural

- neural_contract.py: contratos estruturais HiExpertV2, BtExpertV1, UsbExpertV1, FmExpertV1 e AuxExpertV1; pesos ativos HI V3, BT V2, USB V3, FM V2 e AUX V2, cada um com quatro classes, limiar de exibição comum de 90%.
- expert_registry.py: HI, BT, USB, FM e AUX registrados em ordem fixa; carregamento tardio. neural_sequence.py: confirmação visual temporal. board_cycle.py: política pura de avanço, OK e NG travado até OFF estável.
- neural_model.py: CNN compartilhada com treino, quatro convoluções, pooling adaptativo e saída de quatro classes. V=max(RGB)/255.
- neural_inference.py: checkpoint local experimental, weights_only, CPU, validação de arquitetura/classes/tamanho/pesos finitos; eval/inference_mode, sem redimensionar.
- neural_live.py: timer único de 100 ms, ThreadPoolExecutor de um trabalhador, no máximo um Future em trânsito. Copia QImage antes de enviar; câmera e widgets ficam na GUI. Enquanto ocupado não decodifica outro frame. Publica somente resultado recente (500 ms desde recepção) e da geração atual; pausa ou alteração de câmera/ROI/foco/formato invalida resultado. Carga bem-sucedida reaproveitada; frame pré-carga descartado. Fechar não cancela cálculo CPU já em andamento. Sem fila de imagens, segundo stream ou fallback.
- neural_result_panel.py: projeção Qt de classes, scores, estado e latência, sem captura ou decisão. Atualizações repetidas de estilo/barras evitadas.

### Offline

- neural_dataset.py: auditoria e rotulagem PNG, hash V, deduplicação, conflitos, dimensões; opção explícita para ignorar ORIGINAL na validação.
- train_hi.py: treinamento balanceado e relatório de reaplicação ao acervo, saída nova, pesos locais.
- validate_hi.py: regressão por hashes originais e fotos inéditas separadas; usa HiPredictor e valida equivalência de pixels Qt. Matriz 4×6 inclui INCERTO/ERRO. Reporta hash do modelo, não prova vínculo criptográfico retroativo ou independência física. Latência exclui captura/UI.

## Limites e manutenção

A classificação é exclusivamente visual e experimental. OFF não prova energia ou presença; há julgamento OK/NG visual da sequência e retorno a HI, sem aprovação funcional integral, comunicação industrial ou comprovação de troca de placa. Sem pesos/modelo compatível não classifica. Testes de software não substituem validação física.

Na etapa 6 foram retirados os módulos de máscaras, CHECKS, suporte, receitas, alinhamento, diagnóstico óptico e diálogo manual, com testes exclusivamente associados. Código e documentação anteriores permanecem no histórico do Git, commit a92400b3d5bcaaeb3aa70bdceb1e67356036b54990116ac807c43430b4c91e21. Dados locais não foram migrados, apagados ou regravados. A limpeza não altera pesos, limiar, entrada, comportamento neural ou política de câmera. A extensão para novos especialistas exige autorização.

## Especialista BT V1 — treino offline

neural_contract.py define ExpertSpec imutável para HI_SPEC e BT_SPEC, com aliases HI preservados. neural_dataset.py recebe spec explícita (default HI), prioriza OFF, mantém todos os NG; scan usa os mesmos hashes V. DisplayExpert é a CNN compartilhada, HiExpert mantém a construção e chaves state_dict da HI V2. neural_training.py centraliza otimização, balanceamento, avaliação e persistência por spec; train_hi.py e train_bt.py são entradas finas. BT usa quatro classes BLUETOOTH/OUTRO_OK/DEFEITO/OFF, checkpoint BtExpertV1 em reports/bt_v2/bt_expert.pt e relatório separado. Falha da meta BT retorna 1, não aprova modelo; treino HI mantém semântica anterior. Treino compartilhado, integração descrita abaixo; validador HI inalterado.

## Integração BT V1

ExpertPredictor valida spec específica; HiPredictor/BtPredictor/UsbPredictor/FmPredictor/AuxPredictor preservam arquivos e classes independentes. NeuralSequence pura exige três frames distintos e 200 ms de evidência observada, lacuna <=500 ms. Controlador GUI mantém cache de modelos por CHECK, job único com geração e identidade do especialista. Avanço HI→BT→USB→FM→AUX invalida leitura e exige frame novo; carregamento não classifica frame anterior. Perda/pausa/F2 reinicia sequência. Painel reutiliza as quatro barras e troca rótulos do CHECK; OFF no BT indica display apagado, sem reinício ou confirmação. Após FM confirmado, AUX é o especialista ativo; AUX confirmada emite OK visual e retorna a HI. DEFEITO válido trava NG até OFF estável. Nenhuma segunda câmera, fila ou inferência simultânea dos especialistas.

## Especialista USB — treino offline e ativação V2

USB_SPEC em neural_contract.py declara alvo 01_OK_USB, classes USB/OUTRO_OK/DEFEITO/OFF, arquitetura UsbExpertV1 (schema odin-usb-expert-v1) e caminho ativo reports/usb_v3/usb_expert.pt. A V1 permanece em reports/usb_v1, sem fallback automático. O diretório ativo da V3 é também o default protegido de treino; futuras versões devem usar saída nova explícita. train_usb.py é entrada fina do motor compartilhado neural_training.py, com exclusão de _ORIGINAL e exigência da meta por pasta. Reutiliza o carregador e a CNN existentes sem alterações. Treinamento e pesos HI/BT permanecem inalterados. UsbPredictor e registro USB ativados na sequência HI → BT → USB → FM → AUX; validação física pendente.

## Especialista FM V1 — treino offline e integração

FM_SPEC em neural_contract.py define alvo 01_OK_FM, classes FM/OUTRO_OK/DEFEITO/OFF, arquitetura FmExpertV1, schema odin-fm-expert-v1 e saída ativa reports/fm_v2/fm_expert.pt. train_fm.py é entrada fina para neural_training.py, com exclusão de _ORIGINAL e exigência da meta por pasta. Reutiliza CNN e carregador existentes. FmPredictor usa o mesmo carregador, com validação específica de FM; registro inclui FM após USB. Painel reutiliza as quatro barras e progresso, controlador compartilhado inalterado. Sem alterações na câmera ou pesos HI/BT/USB. Validação física pendente.

## Especialista AUX V1 — treino offline e integração

AUX_SPEC em neural_contract.py define alvo 01_OK_AUX, classes AUX/OUTRO_OK/DEFEITO/OFF, arquitetura AuxExpertV1, schema odin-aux-expert-v1 e saída ativa reports/aux_v2/aux_expert.pt. train_aux.py é entrada fina para neural_training.py, com exclusão de _ORIGINAL e exigência da meta por pasta. Reutiliza CNN e carregador existentes. AuxPredictor usa o carregador comum e contrato AUX; registro inclui AUX após FM. Painel reutiliza quatro barras e progresso; controlador, câmera e pesos HI/BT/USB/FM inalterados. Confirmações alimentam o julgamento visual da sequência, não homologação. Validação física e independente pendente, especialmente defeitos AUX.

## Política de ciclo visual

BoardCycle reutiliza NeuralSequence e uma segunda instância para evidência temporal de OFF (>=1s). NG imediato ao DEFEITO válido, mantém CHECK e progresso; no estado NG o mesmo especialista só contribui para liberar OFF. F2, pausa, falha e ausência de frame invalidam candidatos, não o NG. OK após cinco confirmações reinicia sequência a HI e preserva banner até novo avanço/NG ou reset. NeuralLiveController mantém a cópia exata do frame em trânsito até a conclusão; sinal Qt frozen_frame_changed entrega o recorte NG a MainWindow/LivePreview, sem bloquear CameraSession ou trocar fonte de _neural_snapshot. A UI exibe cartões e banner separados das pontuações; durante NG os scores são evidência congelada, não leituras do monitor OFF. Sem segundo worker, fila de imagens, gravação automática ou alterações de pesos.

## Auditoria geral offline

neural_evaluation.py centraliza evaluate, summarize e latency_stats, parametrizados por ExpertSpec com default HI; validate_hi.py conserva sua API e CLI por importação. audit_experts.py usa ExpertRegistry e os pesos ativos, valida cada dataset rotulado e executa preditores sequencialmente, sem câmera ou interface. Usa os recortes de todas as pastas e registra por imagem scores, INCERTO/ERRO, hashes e matriz de confusão 4×6. Ação por especialista: PRESERVAR somente com cobertura e 100% de acertos exibidos; RETREINAR por erro de classificação; VERIFICAR por erro técnico. Relatório novo exclusivamente; sem treinamento, ativação ou modificação da sequência. Métricas limitadas ao acervo corrente.

## Retreinamento seletivo em lote

retrain_experts.py valida o relatório de auditoria contra ExpertRegistry, hashes dos checkpoints ativos e identidade (caminho, hash V, classe) dos recortes atuais. Preflight de todos os especialistas antes de treinamento; reusa scan/validate_training, neural_training.train e ExpertPredictor/neural_evaluation.evaluate. Apenas RETREINAR gera candidato em diretório versionado novo; arquitetura e schema do checkpoint preservados. Avaliação pós-gravação exige todas as classes e todos os recortes corretos com limiar original. Verifica novamente dataset/pesos ativos ao final; resumo local exclusivo com hashes, métricas e estados. Sem alterações em câmera, registro, política de ciclo, pesos ativos ou treinamento dos preservados. Não é teste independente, não ativa automaticamente.

## Ativação do lote de 09/12/2026

Diretórios ativos são declarados em ExpertSpec; o registro deriva MODEL_NAMES desses diretórios e neural_inference deriva MODEL_LABELS do registro. Sem duplicar a versão em mensagens. Defaults de validate_hi seguem HI_SPEC; o schema permanece odin-hi-expert-v2 por compatibilidade estrutural. Os cinco contratos, CNN, sequência, política de ciclo e limiar permanecem inalterados. Pesos anteriores ficam locais, sem fallback. Relatório local indica 140/140 avaliações corretas; hashes e reauditoria devem ser conferidos no equipamento. Sem validação independente.

## Diagnóstico visual pós-NG

segment_geometry.py contém somente geometria diagnóstica calibrada em 660x200 e leitura ternária de 28 segmentos e dois indicadores. Busca translacional limitada por integrais de pixels brilhantes sobre núcleos, sem redimensionamento; estima aceso por ocupação luminosa e apagado por baixa ocupação/mediana. defect_detail.py seleciona padrões de referências OK pela distância de estados observáveis, rejeita modos ambíguos e não força localização em estados incertos. FM compara numerais válidos e consenso de alternativas quando o numeral é inválido. Os retângulos são derivados da geometria registrada, não de componentes de diferença de pixels. Não há mapa de atenção CNN, máscaras de julgamento ou fallback. O controlador de diagnóstico continua isolado, um trabalho por NG; resultados antigos descartados. LivePreview apenas pinta marcadores com nome físico; imagem original congelada, BoardCycle, NeuralLiveController, pesos e captura permanecem inalterados. audit_defect_detail.py usa inspect_values e relatório v2. Calibração em fotos reais, não teste independente; outros layouts, poses, frequências e iluminação podem exigir novas referências ou calibração. Arquivos de fotos permanecem locais.

defer_bt_variation atua somente após seleção não ambígua do modo BT, no vetor esperado para marcação. Quando segundo glifo esperado DEF e observado BCDEFG, abstém-se de atribuir defeito aos três extras simultâneos, conforme confirmação do operador. Preserva 4D e demais comparações, inversões isoladas e outros modos; não altera distância bruta nem política de ciclo. Exceção diagnóstica contextual, não prova de que a variante é sempre válida. Teste físico do recorte nativo inédito pendente.

## Generalização — etapa 1 offline

synthetic_defects.py propõe perturbações semânticas sobre estados da geometria existente, compõe PNG V com regiões locais suavizadas, reconstrução de fundo ou doador aceso na mesma posição, e relê os estados para rejeitar edições não conformes. Não participa do runtime. generate_defects.py orquestra scan somente leitura, deduplicação por hash V, geração determinística, diretório de saída separado e manifesto exclusivo. Não importa candidatos, não altera pesos ou especificações nem avalia os especialistas. Estados sintéticos são hipóteses de defeito que exigem revisão; a exclusão de padrões conhecidos não prova que todas as demais combinações sejam inválidas. Testes futuros devem separar fotos/placas e doadores por grupo de origem antes de gerar amostras.

## Generalização — etapa 2 offline

audit_resilience.py valida manifesto v1 e consistência do lote isolado em relação ao dataset real por scan e hashes V; confere estados declarados, doadores, caminhos e contagens. Reusa ExpertRegistry e neural_evaluation.evaluate, sem modificar inferência ou exigir cobertura das quatro classes em lote exclusivamente NG. Agrega detecções por modo, tipo, origem, segmento e casos prioritários HI sem I; distingue classe-alvo incorreta de OUTRO_OK, OFF, INCERTO e ERRO. Registra hashes dos pesos e manifesto, revalida integridade ao final e grava relatório novo. Sem treinamento, ativação, alterações de dataset ou runtime. Candidatos sintéticos não validados fisicamente; não representam teste independente ou ciclo temporal.

## Generalização — etapa 3 offline

resilience_training_data.py valida revisão vinculada ao manifesto e particiona candidatos por hashes de origem e doador; candidatos cruzados são excluídos. train_resilience.py confere auditoria de resistência, regressão anterior, pesos e imagens reais, planeja especialistas com falhas em candidatos aceitos, cria acervo temporário separado por pasta/rótulo e reusa neural_training.train com balanced=True (amostragem uniforme por classe, sem pesos inversos adicionais). Default histórico de train permanece full_unique_weighted. Seleção de época somente pelo treino, não pela reserva. Validação pós-gravação usa ExpertPredictor e neural_evaluation.evaluate em quatro conjuntos, inclui todas as fotos reais anteriores e as reservadas separadamente, sintéticos treino e reserva. Não usa quatro-classes como requisito do conjunto exclusivamente NG. Relatório novo inclui split, hashes, métricas e estados; dados/pesos ativos revalidados ao final. Nenhuma mudança de runtime, arquitetura, limiar, checkpoint ativo ou política de ciclo. Reserva por hash no lote existente não demonstra independência física; grupo por placa/sessão e novas fotos necessários. Não avançar etapa 4.

Ajuste etapa 3: seleção automática padrão quando --review ausente. screen_candidates relê os estados dos recortes, verifica registro, extensão do tipo de falha, doador, contraste de atenuação e padrões válidos conhecidos antes de particionar. Registra selection_method, human_reviewed e rejected_candidates; review_sha256 nulo sem revisão. Nenhuma alegação de aprovação humana ou fidelidade física. Preflight, divisão e regras de treinamento/validação preservados.

## Aprendizado por segmentos — interface experimental

segment_annotation.py mantém catálogo de recortes reais e rascunhos por foto em memória, retângulos nativos, estado observado/esperado ternário e origem da sugestão. Reusa geometria e diagnóstico exclusivamente como sugestões editáveis. segment_annotation_canvas.py projeta coordenadas em letterbox e emite seleção/desenho; segment_annotation_dialog.py coordena edição, navegação e confirmação temporária. O módulo offline é aberto pela CLI em processo separado, sem acessar câmera/pesos da inspeção. A etapa 1 era exclusivamente em memória; persistência autorizada na etapa 2 abaixo. Sem treinamento ou integração.

## Aprendizado por segmentos — persistência local e geração automática

segment_annotation_store.py decodifica PNG nativo, registra hashes dos bytes e V, serializa estados e retângulos com versão de schema; AnnotationStore mantém revisões append-only por dataset/caminho/hash com transação SQLite e controle otimista de concorrência. generate_all percorre o catálogo, preserva identidades já anotadas e registra erros por foto. OFF rotulado inteiramente escuro admite estados apagados, mas sem registro geométrico. O diálogo usa BatchWorker em QThread única, desabilita edição durante lote e recupera revisões; edições opcionais são gravadas antes de atualizar a UI. Confirmação manual é distinta da geração automática. Resumo JSON exclusivo, dados locais em reports. Nenhuma dependência do julgamento, peso ativo ou treinamento.

## Aprendizado por segmentos — treinamento experimental V1

segment_training_data.py carrega snapshot somente leitura de revisões atuais, vinculando caminho, SHA256 dos bytes e V, metadados e estados observados; deduplica por V e recusa conflitos. segment_model.py implementa CNN compartilhada por 30 janelas locais nativas de 64×64, centradas em posições nominais, com codificação do tipo físico (horizontal/vertical/FM/PONTO); cabeça compartilhada produz 30 logits. Sem limiar fotométrico, entrada de modo ou regra de julgamento. A localização física continua nominal; não é detector de contornos. label_tensor representa desconhecidos por NaN, masked_bce zera contribuição/gradiente, balanceia cada estado presente. train_segments.py usa tensor V compartilhado e augmentação conservadora, AdamW e cosine schedule; todas as imagens únicas com rótulos por época, seleção e parada por métricas de reaplicação ao treino. Salva checkpoint experimental OdinSegmentV1 e relatório novo com suporte, scores, identidades e hash, após conferir snapshot novamente. Esperado e coordenadas não são alvos de treino; ausência de ambos estados é reportada, não prova generalização. Sem alteração do registro de especialistas, execução ao vivo ou pesos ativos. Auditoria independente e integração são etapas futuras autorizadas separadamente.

## Aprendizado por segmentos — auditoria offline V1

segment_inference.py carrega checkpoint em memória somente leitura após hash, valida contrato e pesos finitos, executa CNN CPU em batch 1 com tensor V existente e retorna 30 scores sigmoid. audit_segments.py vincula snapshot atual ao relatório de treino, recomputa métricas de referência com summarize, verifica cobertura e parâmetros, executa cinco aquecimentos e repetições por foto, compara estados e scores, agrega latência com latency_stats e diferenças por segmento/pasta. Revalida dados e hashes ao final. Comparação de esperado/observado é pós-inferência, apenas pares conhecidos, sem decisão de modo ou ciclo. Relatório exclusivo, sem escrita no banco, alteração de fotos/pesos, retreinamento, sintéticos ou runtime. Regressão experimental não comprova generalização. Etapa 5 exige autorização.

## Aprendizado por segmentos — teste de resistência offline V1

segment_stress_metrics.py separa pontuação dos estados alterados e preservados, referências conhecidas e nulas, métricas por segmento e atenuações; comparação com padrão original é apenas proxy de localização. audit_segment_resilience.py reutiliza load_batch, screen_candidates, SegmentPredictor, check_baseline e summarize; vincula auditoria anterior a checkpoint, relatório e snapshot, repete regressão antes dos candidatos, mede inferência N=1 e agrega por modo/tipo/segmento/origem e prioridade HI sem I. Revalida arquivos/manifesto/revisões ao final, grava somente JSON novo. Sem alterações de treino, modelo ativo, política temporal ou dados industriais. Sem independência física; cobertura sintética não homologada. Etapa 6 exige autorização.

## Aprendizado por segmentos — refinamento V2 offline

segment_refinement_data.py vincula snapshot, manifesto, checkpoint e relatório de resistência V1, reusa triagem/partition; exclui origens reservadas e doadores cruzados. segment_model_v2.py reduz as janelas para 48x32 orientadas, CNN compartilhada, pesos novos; segment_inference.py aceita arquitetura V2 somente por opção explícita, default V1 preservado. train_segment_v2.py usa BCE mascarada existente, balanceamento e foco online nos erros de treino, seleção por pior grupo do treino, sem consulta à reserva. Reabre candidato e avalia os conjuntos separados, compara V1 e mede latência, revalida fontes; relatório local exclusivo. Cobertura de segmentos e metas conhecidas separadas. Sem detector de brilho reduzido, validação física, mudança de pesos ativos, câmera ou julgamento.

## Aprendizado por segmentos — refinamento final V3 offline

segment_final_refinement.py valida linhagem V2, partição, snapshots, contratos/hashes, consistência das métricas e reprodução do treino; fornece cópia destacada do estado, pesos para vizinhos apagados de extras/PONTO, margem mascarada e vistas fixas de estresse do treino. train_segment_v2.py reutiliza motor com parent_state opcional (caminho V2 original preservado), menor LR, margem, seleção canônica e robustez somente no treino, época 0 elegível. train_segment_v3.py é CLI fina, salva arquitetura OdinSegmentV2 com relatório V3 e comparações V1/V2 no pós-treino; revalida referências. Sem alterar preditor ao vivo, arquitetura, limiar, fotos, banco ou pesos existentes. Reserva reutilizada, sem teste físico independente.

## Aprendizado por segmentos — comparação física offline

segment_physical_data.py valida estrutura de captura isolada, identidade V/bytes, linhagem V2/V3, partição e hashes históricos; exclui repetidos e conflitos. audit_segment_physical.py usa banco separado por lote, geração/anotador existentes por ação explícita, SegmentPredictor CPU em ordem alternada e summarize/evaluate_expected/latency_stats. Compara estados pareados, separa referências revisadas/automáticas, agrega por modo e placa_sessao declarada, revalida entradas, grava JSON exclusivo. Nenhum julgamento, câmera, pesos ativos, dataset/banco de treino ou seleção automática. Sem inferir independência física por hash ou acurácia física por pseudo-rótulos.

## Diagnóstico pós-NG neural V3 (ativo experimentalmente)

segment_defect_detail.py possui SegmentDefectDetail, serviço preguiçoso do worker isolado existente, valida checkpoint autorizado e report.json, usa SegmentPredictor e estado ternário com suporte de treinamento. segment_geometry.register_segments fornece deslocamento apenas para desenho; read_segments permanece para anotação/auditoria histórica. defect_detail.compare_states centraliza consenso, distância, FM e exceção BT, e reference_images centraliza leitura limitada de PNGs OK. A V3 infere recorte congelado e referências; sem fallback óptico. DefectDetailController mantém executor, geração e descarte de resultados antigos; falha não afeta ciclo. audit_defect_detail --neural-v3 usa o mesmo serviço; default histórico mantido. Nenhuma mudança de captura, fluxo de julgamento, pesos dos especialistas ou política OFF. Validação física e custo completo do diagnóstico pendentes.

## Dupla validação HI

segment_v3_reader.py centraliza o carregamento lazy verificado e os estados ternários da V3, compartilhando implementação (não instância entre threads) com SegmentDefectDetail e HiSegmentGuard. hi_segment_guard.py compara somente estados neurais com o padrão HI confirmado nas referências, mantém HiFaultEvidence com NeuralSequence para divergência estável. neural_live.py executa guarda somente para candidatos HI antes de NG no mesmo job e frame; após checagem de geração/frescor converte resultado em rótulo efetivo de ciclo, sem modificar scores originais. Aprovação exige concordância, incerteza interrompe, divergência estável reprova. Falha técnica bloqueia; OFF durante NG e DEFEITO do especialista passam intactos. NeuralResultPanel recebe mensagem auxiliar e latência conjunta; nenhuma mudança nos outros CHECKS, BoardCycle, captura, congelamento, pesos ou diagnóstico pós-NG. Validação física pendente.

## Validação dupla de todos os modos

display_patterns.py reúne padrões semânticos fixos e numerais FM; check_segment_guard.py substitui hi_segment_guard.py, reutiliza SegmentV3Reader e evidência temporal genérica. NeuralLiveController executa segunda inferência apenas para classe-alvo antes de NG, mantém scores reais e OFF original, sem fila ou I/O de dataset por frame. FM compara alternativas válidas por glifo, não força frequência do treino; desconhecidos e divergências sem consenso bloqueiam. BT variante conjunta aceita apenas com padrão restante e especialista concordantes. SegmentDefectDetail permite register_segments com núcleos neurais restantes (mínimo dois, cobertura mínima geométrica) e compare_states allow_whole_character para caso completo ausente inequívoco, sem relaxar comparação óptica histórica. Sem fallback óptico de estados, câmera ou pesos alterados; validação física pendente.

## Visão neural dos segmentos (apresentação)

SegmentValidation carrega o vetor observado já inferido. SegmentView é snapshot imutável de token/estados/NG e divergências; NeuralLiveController emite somente após validação de geração e frescor, limpa junto à leitura e preserva NG durante monitoramento OFF. SegmentViewPanel pinta esquema compacto abaixo da câmera sem inferência, exibe contagens e token, distingue ausência de leitura de estado incerto. Detail.observed opcional transporta leitura V3 já feita do recorte congelado mesmo se registro posterior falhar; MainWindow aplica somente diagnóstico vigente ao snapshot congelado. Relatório óptico v2 preserva contrato. Nenhum novo trabalho neural, alteração de política ou novos dados. Prévia ao vivo pode estar à frente do último frame analisado; token explícito.

## Simplificação visual da barra de operação

MainWindow mantém configuração, rotação horária de 90° e fotografia. CameraSettingsDialog encaminha ações de recorte/imagem inteira e troca explícita de câmera após fechar; sem câmera ativa, a configuração oferece seleção dos candidatos da política existente. A seleção automática e reconexão continuam em refresh. Não permite troca de dispositivo ou geometria durante NG. Anotação permanece via CLI offline; fechamento normal/Alt+F4 mantém closeEvent.

## Tema e layout responsivo

ui_theme.py concentra o tema Qt; MainWindow adapta apenas a direção do QBoxLayout e espaçamentos pelo tamanho lógico da janela. QScrollArea preserva acesso aos painéis em janelas reduzidas; NeuralResultPanel reserva altura para duas linhas nos cartões e SegmentViewPanel ajusta apenas a altura do esquema. Nenhuma reconstrução de sessão, worker ou snapshot durante resize. Geometria da prévia e coordenadas de inspeção inalteradas.

ui_header.py desenha apenas emblema e trilhas estáticas; ui_theme.py centraliza estilos. MainWindow guarda modo/geometria pré-tela cheia e evita reaplicar estilo responsivo a cada resize dentro do mesmo modo. CameraSettingsDialog usa área útil da tela do pai, conteúdo em QScrollArea e ação de fechamento externa; layout de ações muda direção sem recriar controles nem sessão. Nenhuma alteração de inferência ou configuração de hardware.

Paleta dourada de apresentação no ui_theme.py e superfícies Qt relacionadas; estados diagnósticos de segmentos e lógica de inspeção permanecem inalterados. O anotador offline recebe apenas recoloração equivalente.

A marca em ui_header.py reproduz a geometria original AOI em coordenadas de 24 unidades, com traço 1.7, extremidades e junções arredondadas, escalada para o espaço existente de 34 px. A cor vem do token CYAN do tema dourado; não há dependência do repositório AOI em execução.

## Identidade nativa DISPLAY

ui_identity.py reutiliza paint_odin_mark para ícones Qt e ICO multirresolução local; configura AppUserModelID antes de QApplication e exporta atalho somente por CLI explícita, via windows_shortcut.py (IShellLinkW/IPersistFile, sem PowerShell). windows_taskbar.py adapta o IPropertyStore do AOI para o ID próprio e caminho de main.py do DISPLAY; falhas do Shell preservam ícone Qt. assets/odin-mark.svg guarda a mesma marca dourada para favicon futuro, sem servidor HTTP. Não modifica captura, inferência ou persistência operacional.

windows_shortcut.py isola a criação nativa de .lnk, usa HRESULT e libera as interfaces COM; não eleva privilégios, não altera políticas. A CLI usa QStandardPaths e informa falhas sem traceback para erros esperados. Teste real Windows usa somente diretório temporário.

## Inicialização visual

boot_splash.py contém apenas arte Qt adaptada da splash AOI e reutiliza mark_image para a logo dourada. startup.py importa dependências já utilizadas pelo programa e prepara o registro/módulos em QThread temporária, sem instanciar câmera, widgets ou modelos. A GUI recebe progresso por sinal; MainWindow é construída exclusivamente na thread principal e exibida em tela cheia antes de ocultar o HUD. O timer decorativo é parado ao concluir/falhar, sem atrasos artificiais. main.py mantém QSettings e identidade do atalho. Pesos, regras de frescor, câmera e ciclo não mudam.

StartupSequence agora aguarda sinal único startup_camera_ready de MainWindow oculta, depois de iniciar refresh explicitamente. MainWindow conserva a mesma CameraSession, _load_profile, _start, _show_frame e timeout existentes. Ausência/erro sem sessão emite resultado negativo; deadline da splash de 10 s não recria nem força dispositivo. A transição é enfileirada na GUI; após mostrar janela, finish_startup_camera libera snapshots e retoma inspeção com frame novo. Nenhuma carga de pesos antecipada, segunda sessão ou sondagem de dispositivos adicional.

## Confirmação temporal do especialista

BoardCycle usa NeuralSequence independente para DEFEITO primário, com a mesma política temporal da aprovação (3 frames distintos/200 ms/lacuna <=500 ms). Candidatos DEFEITO invalidam aprovação; outro rótulo invalida defeito. interrupt/reset limpam a evidência sem liberar NG. NeuralLiveController encaminha confirmed_segment_fault apenas quando SegmentFaultEvidence já confirmou assinatura, evitando uma segunda janela; não mistura fontes. Scores reais e frame final preservados, indicação provisória não trava NG. Sem novos jobs, timers, esperas, limiares ou pesos. OFF permanece único liberador.

BoardCycle mantém OK e sequência completa até evidência OFF estável no AUX; waiting_off compartilha política de liberação com NG sem congelar imagem OK. NeuralLiveController não executa guarda durante monitoramento OFF, não muda veredito por outros rótulos. StartupSequence aguarda sinal da primeira leitura (até 15s após câmera pronta); MainWindow permite snapshot inicial enquanto oculta exclusivamente nesse modo. O worker existente prepara HI e guarda V3; primeira leitura não alimenta BoardCycle nem evidência de segmento, pausa timer até transição e retoma sem reset ou reabertura. Timeout permite concluir o trabalho em andamento e seguir com leitura normal; erros bloqueiam conforme política existente. Outros pesos lazy. Nenhuma alteração de limiar ou treinamento.
