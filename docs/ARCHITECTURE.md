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

defect_detail.py é um comparador óptico auxiliar, independente das redes e da política de ciclo, sem escrita no dataset. Usa V, segmentação adaptativa, diferenças direcionais com dilatação de tolerância, componentes conectados e recusa de ambiguidade entre referências próximas. Não é mapa de atenção da CNN nem segmentação supervisionada. defect_detail_controller.py recebe frozen_frame_changed pela MainWindow, executa uma única tarefa diagnóstica por NG em executor separado do trabalhador neural, sem fila ou análise contínua. Timer de 50 ms só durante tarefa; geração invalida resultados antigos. LivePreview desenha retângulos escalados sobre a evidência congelada; legenda separada. Nenhum I/O no paintEvent, nenhum resultado volta ao motor de julgamento. A tarefa adicional usa CPU apenas após NG; desempenho e precisão física precisam ser medidos. Limite de 128 referências e recorte de 1M pixels; ausência/ambiguidade não libera NG.

Revisão de localização: align_reference usa correlação de pixels acesos para translação de até 8 pixels quando melhora e não há pico concorrente forte; diferenças direcionais continuam usando tolerância de 2 pixels. Interseção das diferenças entre referências plausíveis substitui descarte integral por ambiguidade; regiões divergentes entre referências não são marcadas. LivePreview renderiza marcadores numerados e contornos de alto contraste sem modificar evidência. audit_defect_detail.py compartilha inspect_values para auditar os NG do dataset com coordenadas e motivos, sem inferência neural ou escrita no dataset. Limites originais de contraste, distância e quantidade de referências preservados.
