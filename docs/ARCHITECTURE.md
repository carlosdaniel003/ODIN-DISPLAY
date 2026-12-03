# Arquitetura — etapas 1 a 3

- main.py: composição e ciclo de vida da aplicação PyQt6 (Qt 6).
- odin_display/camera_policy.py: classificação por metadados e escolha automática, sem dependência Qt.
- odin_display/camera.py: adaptação de QMediaDevices, QCamera e QMediaCaptureSession; único proprietário da captura. Um QVideoSink por abertura (descartado ao fechar; emissor antigo não é aceito) entrega frames ao único CameraSession, que retém somente a última referência QVideoFrame. A prévia solicita a imagem mais recente em paintEvent; update() permite coalescer repaints. Não há loop de leitura, fila Python ou segunda câmera. A conversão/rotação em CPU na pintura deve ser medida no equipamento.
- odin_display/window.py: apresentação fullscreen e seleção explícita, estado da interface e preferências locais via QSettings.
- preview.py: desenho da imagem com proporção preservada e seleção do retângulo com mouse.
- view_geometry.py: transformação única de rotação/ROI, mapeamento de letterbox e recorte em pixels nativos. A mesma função judgment_image serve para captura e futuro julgamento.
- windows_focus.py: fallback Windows KS para foco, somente no caminho simbólico USB do dispositivo selecionado. Consultas e comandos pontuais via DeviceIoControl; nenhum pin/stream adicional, handle fechado após operação. GET define capacidades independentemente da faixa. BASICSUPPORT negocia tamanho e interpreta limites/intervalos; sem faixa conhecida, somente valor atual e passos adjacentes explícitos são permitidos. SET seguido de GET confirma modo/valor. A barra utiliza a faixa real, os botões −/+ permitem passos unitários quando ela não é reportada. Falha explícita, sem sondagem de outras câmeras. Validação em hardware pendente.
- camera_settings.py: diálogo de formatos e controles nativos suportados, prévia do recorte durante ajuste manual.
- focus_policy.py: preferência normalizada por dispositivo, inversão da rotação para ponto de foco e seleção baseada nas capacidades do driver. Flags de recursos são verificadas por seus valores numéricos para compatibilidade com Enum/Flag do PyQt6 6.8. CameraSession aplica uma vez após ativação (primeiro frame), descarta o frame anterior e atualiza o alvo apenas se o ROI muda. Sem novas threads ou timers.
- tests/: seleção de câmera, inicialização Qt e geometria de recorte.

Fluxo: janela visível → enumeração → decisão por identidade → abertura de um dispositivo → primeiro frame → prévia. Mudanças da lista de dispositivos são sinalizadas por QMediaDevices. Fechamento/desconexão libera a sessão. Não se usa índice OpenCV. O formato é automático por padrão ou explicitamente escolhido entre formatos anunciados pelo driver.
A Qt pode reportar posição desconhecida e nomes genéricos; a seleção é conservadora e o operador pode confirmar um candidato ambíguo. O indício de desktop sem bateria não é prova absoluta. Não há detecção universal de USB externo pelo nome/VID/PID.

Perfil por câmera: rotação, ROI normalizada, resolução observada, formato e preferência de foco, em QSettings. Rotação redefine ROI; mudança de formato/resolução conserva ROI normalizado e exige rever evidência óptica. Captura manual usa um frame recente congelado antes do diálogo e salva duas imagens PNG sem sobreposição. A renderização e a futura análise compartilham o mesmo sistema de coordenadas; sem classificação da prévia.

## CHECKS — etapa 3

- checks.py: modelo de configuração puro, calibração same-mask, validação estrita e máquina de estados única. A identificação do CHECK é limitada ao padrão esperado atual; não se presume presença/energia por imagem apagada.
- segment_reader.py: lê apenas a imagem de julgamento nativa. Amostra até 24×24 pixels por máscara (V=max RGB), quantis 10/90; intervalo OFF/ON baseado em referências rotuladas, faixa incerta conservadora. Não usa brilho global nem contagem majoritária.
- check_editor.py: editor de máscaras retangulares comuns, sequência ordenável, estados explícitos, referências CHECK e individuais. Salva rascunhos, sem aprovação implícita.
- check_progress.py e check_progress_widget.py: projeção somente leitura da máquina de estados e faixa horizontal rolável de indicadores individuais. Atualiza apenas quando o estado muda; nenhuma decisão, timer adicional ou acesso a frames.
- inspection_panel.py: único timer de amostragem (100 ms, somente durante inspeção) consome frame mais recente e seu ID monotônico, não uma fila. Estabilidade exige 3+ frames distintos e duração configurada; falta de frame cancela estabilidade/confirmação. Confirmação de fase vincula o padrão observado; mudança ou incerteza revoga a confirmação. UI bloqueia mudanças de geometria durante inspeção.
- recipe_store.py: receita permanente independente de geometria (recipe.zip); chave de geometria somente vincula validade da calibração. Migração não destrutiva de ZIPs/QSettings antigos, escolha explícita quando estruturas diferem, backup antes de cada substituição. Importação de debug recupera somente geometria das máscaras e configuração de CHECKS.
- reference_store.py: arquivo ZIP local atômico, manifesto JSON e PNGs endereçados por hash; O runtime carrega e verifica as fotos uma vez ao iniciar para compilar evidências; não acessa disco por frame. Somente imagens referenciadas entram no ZIP salvo. Fotos não vão ao Git.
- check_debug.py: relatório copiável das mesmas evidências usadas na validação, sem imagens, caminhos ou ID bruto do dispositivo. Calibração OFF coletiva é uma fonte explícita, não substitui ON nem afrouxa separação.

ARMAR_OFF → AGUARDANDO CHECK atual → OK de cada CHECK ou NG terminal confirmado. Não há aprovação parcial. NG depende da confirmação humana da fase, porque o padrão observado não fornece evidência independente da transição. OFF inicial é armamento, não comprovação de presença. Cancelamento e incerteza não geram OK. Não há controle da placa, temporização de protocolo ou rastreamento. Validação física supervisionada é obrigatória antes de qualquer uso produtivo.

### Evidência híbrida experimental

hybrid.py compila modelos OFF-only com fotos e medidas coerentes e doadores individualmente calibrados. Só máscaras sempre OFF, sem referência ON, entram neste caminho; par individual existente ou conflitante não é substituído. O árbitro em Sequence mantém todas as máscaras. Emissão coletiva forte fora do exemplar OFF pode produzir ON; coincidência espacial com exemplar OFF seguro e cobertura inferior à emissão coletiva pode produzir OFF; restante INCERTO. Exemplar OFF ambíguo bloqueia a aprovação daquela fase. Margens heurísticas não homologadas. O debug inclui cobertura, distância, fase e motivo sem publicar pixels. Nenhuma dependência nova.
