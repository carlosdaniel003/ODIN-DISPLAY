# Arquitetura — etapa 1

- main.py: composição e ciclo de vida da aplicação PyQt6 (Qt 6).
- odin_display/camera_policy.py: classificação por metadados e escolha automática, sem dependência Qt.
- odin_display/camera.py: adaptação de QMediaDevices, QCamera e QMediaCaptureSession; único proprietário da captura. O Qt Multimedia via PyQt6 entrega vídeo diretamente ao QVideoWidget e notifica chegada de frames pelo QVideoSink. Não existe loop Python de leitura ou cópia de frames.
- odin_display/window.py: apresentação fullscreen e seleção explícita, estado da interface e preferências locais via QSettings.
- tests/: testes da política independente de hardware.

Fluxo: janela visível → enumeração → decisão por identidade → abertura de um dispositivo → primeiro frame → prévia. Mudanças da lista de dispositivos são sinalizadas por QMediaDevices. Fechamento/desconexão libera a sessão. Não se usa índice OpenCV nem se negocia resolução explicitamente antes de abrir.
A Qt pode reportar posição desconhecida e nomes genéricos; a seleção é conservadora e o operador pode confirmar um candidato ambíguo. O indício de desktop sem bateria não é prova absoluta. Não há detecção universal de USB externo pelo nome/VID/PID.
