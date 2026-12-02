# ODIN DISPLAY

Aplicação desktop independente para o futuro sistema de inspeção de displays.
Não depende do ODIN anterior nem importa seus módulos.
Interface em PyQt6 e Qt Multimedia.

## Etapa 1 — interface e câmera

- Abre diretamente em tela cheia, sem menu F3.
- Enumera dispositivos por identidade do sistema (Qt Multimedia), sem sondar índices OpenCV.
- Prioriza câmera externa reconhecida e não seleciona automaticamente câmeras reconhecidas como integradas ou virtuais.
- Em caso ambíguo, solicita a escolha explícita da câmera USB. A escolha fica gravada localmente por ID.
- Se desconectar a câmera, encerra a sessão e volta à espera; não troca para câmera integrada.
- Prévia em proporção original, sem sobreposição de inspeção; indicação de resolução real após o primeiro frame.
- Esc sai/retorna à tela cheia; F11 alterna tela cheia; botão Sair encerra e libera a câmera.

A identificação física depende dos metadados do driver. Uma câmera USB integrada também pode anunciar USB. Nomes genéricos não provam que ela é externa. Em Windows, a ausência de bateria é utilizada apenas como indício de desktop para uma única câmera com identificação USB; não é garantia de tipo de chassis. Em casos inconclusivos, use a seleção manual. Confirme que o dispositivo escolhido é realmente externo.

## Executar no Windows 10/11

Recomendação: Python 3.11 ou 3.12 de 64 bits. Não é necessário ativar o ambiente virtual (útil em computadores com PowerShell restrito).

```powershell
git clone https://github.com/carlosdaniel003/ODIN-DISPLAY.git
cd ODIN-DISPLAY
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

Se Python 3.11 não estiver instalado, use `py -3.12` na criação do ambiente.
Se a câmera estiver ocupada, feche o software que a utiliza e clique em Abrir câmera.
Por padrão, a resolução é escolhida pelo driver. É possível selecionar um formato anunciado pela câmera na barra de configurações.

## Etapa 2 — câmera, recorte e fotografia

- Configurações da câmera: escolha de formato (resolução, faixa de FPS e pixel format), foco automático/manual e compensação de exposição quando suportados. O formato solicitado é salvo por dispositivo; controles físicos de foco e exposição são da sessão atual. O FPS listado é anunciado, não medido.
- Girar −90° / +90°: orientação persistente por câmera, sem modificar o frame original. Ao girar ou trocar o formato, o recorte é redefinido para evitar deslocamento de coordenadas.
- Selecionar recorte: abre a imagem inteira, arraste um retângulo; soltar confirma e amplia a área. ESC, botão direito ou Cancelar recorte cancela. Imagem inteira redefine o zoom.
- Tirar foto: congela o último frame recente antes do diálogo de pasta. Salva PNG ORIGINAL (frame decodificado inteiro, sem rotação adicional) e PNG RECORTE (rotação e ROI aplicadas, resolução nativa). Nenhuma foto é enviada ao GitHub.
- O recorte é registrado em coordenadas normalizadas do frame orientado, por câmera. Uma mudança na resolução real invalida o recorte anterior. Não há julgamento OK/NG nesta etapa.

## Executar pelo VS Code

Instale as extensões Python e Python Debugger da Microsoft. Abra a pasta do repositório.
Use Python: Select Interpreter e selecione `.venv\\Scripts\\python.exe` (Windows).
O perfil ODIN DISPLAY em Run and Debug permite executar main.py com F5 ou Ctrl+F5.
A configuração assume que o ambiente virtual já foi criado e as dependências instaladas.
Se já tiver instalado a versão anterior baseada em PySide6, atualize as dependências com
`.\\.venv\\Scripts\\python.exe -m pip install -r requirements.txt`.
PyQt6 usa GPLv3 ou licença comercial; antes de distribuir o software proprietário, verifique as condições de licenciamento aplicáveis.

## Testes

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Validação física necessária: desktop com uma câmera USB; notebook com câmera interna e USB; notebook sem USB; desconectar/reconectar USB; duas câmeras externas; saída e reabertura. Medir tempo entre abertura do programa e primeiro frame no equipamento. Não há garantia de latência do driver.

## Escopo

Somente interface, vídeo, configurações de câmera, ROI e captura local manual. Sem CHECKS, máscaras, IA, OK/NG ou comunicação industrial. Próxima etapa somente após autorização do operador. Veja [arquitetura](docs/ARCHITECTURE.md) e [regras](AGENTS.md).
