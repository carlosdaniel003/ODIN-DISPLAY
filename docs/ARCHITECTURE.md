# Arquitetura — ODIN DISPLAY neural

## Fluxo ativo

main.py → MainWindow → CameraSession / LivePreview → recorte nativo → NeuralLiveController → ExpertRegistry → HiPredictor → NeuralResultPanel.

### Captura e interface

- main.py: aplicação Qt e ciclo de vida.
- window.py: composição, tela cheia, seleção de câmera, perfis QSettings, pausa/retomada neural e fotografia.
- camera_policy.py: identificação conservadora por metadados; sem índice OpenCV.
- camera.py: único proprietário de QCamera, QMediaCaptureSession e QVideoSink; mantém último QVideoFrame, ID monotônico e timestamp de recepção. Emissor antigo rejeitado, fechamento libera câmera.
- camera_settings.py, focus_policy.py, windows_focus.py: ajustes do dispositivo, preferência de foco e backend Windows KS pontual; sem nova captura. Formato e foco por dispositivo; exposição de sessão. Driver limita recursos; validar fisicamente.
- view_geometry.py: rotação, letterbox, seleção ROI e judgment_image nativo compartilhado pela captura e inferência.
- preview.py: pintura coalescida da última imagem, sem desenho de máscaras, congelamento de julgamento ou inferência no paintEvent.

### Neural

- neural_contract.py: classes HI, OUTRO_OK, DEFEITO, OFF, arquitetura HiExpertV2 e limiar de exibição 90%.
- expert_registry.py: somente HI registrado, carregamento tardio; ponto de extensão para especialistas futuros.
- neural_model.py: CNN compartilhada com treino, quatro convoluções, pooling adaptativo e saída de quatro classes. V=max(RGB)/255.
- neural_inference.py: checkpoint local experimental, weights_only, CPU, validação de arquitetura/classes/tamanho/pesos finitos; eval/inference_mode, sem redimensionar.
- neural_live.py: timer único de 100 ms, ThreadPoolExecutor de um trabalhador, no máximo um Future em trânsito. Copia QImage antes de enviar; câmera e widgets ficam na GUI. Enquanto ocupado não decodifica outro frame. Publica somente resultado recente (500 ms desde recepção) e da geração atual; pausa ou alteração de câmera/ROI/foco/formato invalida resultado. Carga bem-sucedida reaproveitada; frame pré-carga descartado. Fechar não cancela cálculo CPU já em andamento. Sem fila de imagens, segundo stream ou fallback.
- neural_result_panel.py: projeção Qt de classes, scores, estado e latência, sem captura ou decisão. Atualizações repetidas de estilo/barras evitadas.

### Offline

- neural_dataset.py: auditoria e rotulagem PNG, hash V, deduplicação, conflitos, dimensões; opção explícita para ignorar ORIGINAL na validação.
- train_hi.py: treinamento balanceado e relatório de reaplicação ao acervo, saída nova, pesos locais.
- validate_hi.py: regressão por hashes originais e fotos inéditas separadas; usa HiPredictor e valida equivalência de pixels Qt. Matriz 4×6 inclui INCERTO/ERRO. Reporta hash do modelo, não prova vínculo criptográfico retroativo ou independência física. Latência exclui captura/UI.

## Limites e manutenção

A classificação é exclusivamente visual e experimental. OFF não prova energia ou presença; não há aprovação integral, NG terminal, comunicação industrial ou sequência automática. Sem pesos/modelo compatível não classifica. Testes de software não substituem validação física.

Na etapa 6 foram retirados os módulos de máscaras, CHECKS, suporte, receitas, alinhamento, diagnóstico óptico e diálogo manual, com testes exclusivamente associados. Código e documentação anteriores permanecem no histórico do Git, commit a92400b3d5bcaaeb3aa70bdceb1e67356036b54990116ac807c43430b4c91e21. Dados locais não foram migrados, apagados ou regravados. A limpeza não altera pesos, limiar, entrada, comportamento neural ou política de câmera. A extensão para novos especialistas exige autorização.

## Especialista BT V1 — treino offline

neural_contract.py define ExpertSpec imutável para HI_SPEC e BT_SPEC, com aliases HI preservados. neural_dataset.py recebe spec explícita (default HI), prioriza OFF, mantém todos os NG; scan usa os mesmos hashes V. DisplayExpert é a CNN compartilhada, HiExpert mantém a construção e chaves state_dict da HI V2. neural_training.py centraliza otimização, balanceamento, avaliação e persistência por spec; train_hi.py e train_bt.py são entradas finas. BT usa quatro classes BLUETOOTH/OUTRO_OK/DEFEITO/OFF, checkpoint BtExpertV1 em reports/bt_v1/bt_expert.pt e relatório separado. Falha da meta BT retorna 1, não aprova modelo; treino HI mantém semântica anterior. Não há alterações ao registro ativo, controlador, câmera, painel ou validador HI. BT exclusivamente offline até autorização.
