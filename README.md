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
- Prévia em proporção original; indicação de resolução real após o primeiro frame.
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

- Configurações da câmera: escolha de formato (resolução, faixa de FPS e pixel format), foco automático/manual e compensação de exposição quando suportados. O formato e a preferência de foco são salvos por dispositivo. Exposição é da sessão atual. O primeiro frame ativa a preferência de foco; em automático, o centro do recorte é solicitado ao driver quando suportado (coordenadas corrigidas pela rotação). O foco manual é restaurado a cada abertura. No Windows, quando Qt não oferece controle suficiente, tenta-se a interface KS de foco do exato dispositivo USB selecionado (sem segundo fluxo de vídeo). A faixa e o passo manual são consultados com negociação do tamanho e formatos de descrição do driver. O modo manual é disponibilizado se anunciado, mesmo sem faixa; nesse caso, a barra fica desabilitada e os botões −/+ aplicam passos unitários adjacentes ao valor lido, confirmados pelo driver. A faixa não é inventada; GET após SET confirma o modo/valor, não a nitidez. Pode falhar se o driver expõe apenas controle por nó, não aceita um handle de controle compartilhado ou não informa a faixa. A janela exibe backend, faixa e erro, com Copiar debug do foco. O controle KS de autofoco não permite definir o ponto de foco no recorte. A prévia no diálogo permite ajustar por barra deslizante (valores nativos quando conhecidos) e botões −/+; não há leitura confiável da distância escolhida pelo autofoco nem garantia de nitidez por software. Para placa fixa, ajuste manualmente e confirme a imagem. O FPS listado é anunciado, não medido.
- Girar −90° / +90°: orientação persistente por câmera, sem modificar o frame original. Ao girar, o recorte é redefinido para evitar deslocamento de coordenadas.
- Selecionar recorte: abre a imagem inteira, arraste um retângulo; soltar confirma e amplia a área. ESC, botão direito ou Cancelar recorte cancela. Imagem inteira redefine o zoom.
- Tirar foto: congela o último frame recente antes do diálogo de pasta. Salva PNG ORIGINAL (frame decodificado inteiro, sem rotação adicional) e PNG RECORTE (rotação e ROI aplicadas, resolução nativa). Nenhuma foto é enviada ao GitHub.
- O recorte é registrado em coordenadas normalizadas do frame orientado, por câmera. Mudanças de resolução ou formato preservam o recorte normalizado; a validade da calibração é reavaliada. Não há julgamento OK/NG nesta etapa.

## Etapa 3 — configuração de CHECKS e inspeção supervisionada

1. Fixe a câmera e a placa, selecione o recorte e ajuste foco/exposição antes de calibrar.
2. Abra Configurar CHECKS. Adicione primeiro um CHECK e desenhe retângulos no núcleo de todos os segmentos físicos (sem sobreposição). Cadastre os demais CHECKS na ordem real (ex.: HI, BLUE, USB, FM, AUX).
3. Defina ACESO/APAGADO clicando diretamente na máscara: verde = ACESO, vermelho = APAGADO, amarelo = não definido (primeiro clique define ACESO). Botão direito seleciona sem alterar; arraste a máscara para mover sem alternar; arraste uma área vazia para criar; Delete ou Excluir máscara remove a selecionada após confirmação. A geometria é compartilhada entre todos os CHECKS; clique altera somente o estado do CHECK atual. Máscaras novas exigem rotulagem explícita em todos os CHECKS, sem presumir OFF. Mover conserva os estados, mas invalida as amostras da máscara em todos os CHECKS e placa OFF; excluir remove seus estados e amostras globalmente. Confira o alinhamento e recapture evidências afetadas. Não existe IGNORAR. Configure a estabilidade (200–5000 ms; padrão 300 ms e mínimo de 3 frames distintos).
4. Em uma placa fisicamente correta, coloque cada CHECK e clique Capturar referência CHECK; confirme a condição antes da captura. Se faltar ON ou OFF de alguma máscara, selecione-a e capture a referência individual correspondente. As referências guardam a fotografia PNG do CHECK e estatísticas locais V (quantis 10/90); exigem separação mínima de 35 níveis entre OFF e ON. Não são redes neurais.
5. Use Capturar placa OFF com a placa posicionada e todos os segmentos apagados para preencher referências OFF de uma vez. Isso não inventa referências ON. O editor usa a mesma validação de início para indicar SEQUÊNCIA BLOQUEADA, CHECKS pendentes, contorno laranja tracejado e ! nas máscaras afetadas (sem alterar as cores de estado). Lista completa de pendências com ação corretiva e Localizar pendência seleciona a máscara e o CHECK aplicável sem alternar estado. Avisos híbridos ambíguos são separados de bloqueios; CONFIGURADO não significa aprovação física. Ao selecionar o CHECK, a última foto capturada aparece; Ver imagem ao vivo é apenas prévia. Capturas congelam antes da confirmação. Salve o rascunho. A inspeção só inicia com todos os estados e evidências válidos, padrões distintos e pelo menos um ON por CHECK. O modo híbrido experimental permite testar máscaras sempre OFF sem ON individual somente se houver fotos OFF e de todos os CHECKS, medidas consistentes com as fotos e pelo menos três máscaras doadoras ON/OFF calibradas. Referências ambíguas permanecem INCERTO; não são aprovadas.
6. Clique Iniciar sequência com placa desligada e posicionada. Aguarde o armamento OFF estável, ligue a placa e percorra as fases na ordem. O CHECK atual avança apenas com correspondência integral estável. Todos os CHECKS OK = placa OK. A faixa de progresso mostra cada CHECK individualmente: PENDENTE, ANALISANDO, OK, NG ou NÃO EXECUTADO; o contador mostra quantos foram aprovados e a etapa atual. Durante o armamento OFF todos ficam pendentes. Na câmera principal, a faixa superior mostra o CHECK atual e o último aprovado, ou a decisão final. A câmera ao vivo à esquerda permanece limpa, sem sobreposição. À direita, um display vetorial independente reproduz as posições, proporções e IDs das máscaras cadastradas, com formas chanfradas de segmentos: verde ACESO conforme, vermelho APAGADO conforme, laranja divergência/incerteza, cinza sem leitura. Passe o mouse no segmento para conferir ID, estado observado e esperado. O desenho representa a última leitura avaliada e a respectiva fase; a câmera pode estar exibindo um frame mais recente. Não se presume um layout fixo nem se inventa estado a partir de fotos. Ao concluir OK/NG, o último frame permanece explicitamente congelado até Voltar à câmera ao vivo ou nova inspeção/configuração. A prévia fora da inspeção não executa julgamento.
7. Quando a fase estiver fisicamente confirmada mas houver defeito, clique Confirmar fase atual. Depois de novas leituras estáveis do mesmo padrão observado e confirmado, qualquer divergência ON/OFF comprovada = NG terminal. Mudança do padrão ou falta de frame revoga a confirmação. NG automático visual experimental: habilitado por padrão no painel, desativável antes de iniciar. Exige um único segmento divergente com calibração individual, todas as leituras determinadas, dois segmentos ACESOS novos e individualmente calibrados em relação ao CHECK anterior, separação mínima de dois bits confiáveis de todas as outras fases e OFF (excluindo o defeito e máscaras híbridas), e mesmo padrão por pelo menos 1,2 s/5 frames ou estabilidade configurada se maior. Padrão de outra fase, OFF, ambiguidades e divergências múltiplas não provocam NG automático; confirmação manual permanece disponível. Não é sincronização independente: transições prolongadas indistinguíveis podem causar falso NG. Validar fisicamente sob supervisão.  CHECK intermitente: BLUE/BLUETOOTH por padrão nas receitas antigas, opção Intermitente no editor prevalece. NG visual exige dois pulsos com o mesmo candidato, cada um com pelo menos 200 ms e 3 frames distintos de evidência válida (tempo NG independente da estabilidade de OK), separados por apagamento opticamente confirmado durante 180–1800 ms (3+ frames, tolerância de borda incerta até 300 ms). OFF híbrido consulta a referência placa OFF. Falta de frame, outro padrão, defeito diferente ou intervalo excessivo reinicia a evidência. O OFF normal não é NG nem OK; a foto congelada é do segundo pulso aceso. O OK continua exigindo correspondência integral estável; não há mudança nas referências. No modo intermitente, a decisão NG tem evidência independente do OK: incerteza de outras máscaras não anula uma divergência individual se pelo menos dois terços dos restantes ON esperados forem confirmados por calibração individual, com mínimo de dois ON novos, e houver separação mínima de dois bits conhecidos de cada fase alternativa. Não aprova por maioria. Uma falta de ON no limite OFF pode ser candidata NG somente com Q10 próximo do OFF real e Q90 até 8 níveis (no máximo 4% do gap) além do limite OFF, confirmada nos dois pulsos. Não altera limites de OK nem o estado estrito no debug. A estabilidade é por ID/estado do defeito e pelo menos duas testemunhas comuns, não pelo vetor inteiro. O intervalo apagado pode ser comprovado pelas mesmas testemunhas OFF sem qualquer ON observado, mesmo com outras máscaras incertas. O debug inclui os últimos 120 frames intermitentes, amostras divergentes e razões; sem imagens. Tolerância ainda experimental. A duração aproximada de 1 s/1 s foi informada pelo operador e deve ser validada fisicamente. INCERTO nunca aprova. NG congela o frame julgado, contorna o defeito na foto e destaca o segmento em vermelho vivo com borda branca no desenho. A câmera ao vivo permanece limpa.

O botão Copiar debug no painel e no erro de início exibe relatório JSON com amostras, limites, fontes e motivo de cada máscara; não inclui fotos ou identificador bruto da câmera. Dados antigos numéricos são migrados na próxima gravação; fotos antigas não podem ser reconstruídas.

Receita permanente local independente da câmera: IDs, coordenadas das máscaras, ordem e nomes dos CHECKS, estados esperados e estabilidade em recipe.zip. A chave da geometria vincula somente a validade das evidências ópticas. Mudança de geometria mantém a estrutura e exige conferir alinhamento e recapturar referências; o arquivo anterior permanece até salvar. Alterar foco/exposição invalida somente calibrações, com backup. Ao migrar, receitas legadas idênticas são recuperadas automaticamente; receitas diferentes exigem seleção explícita. Arquivos antigos não são excluídos. Cada substituição de recipe.zip cria backup em recipe_backups. Excluir o último CHECK limpa toda a receita ativa, incluindo máscaras, referências e contador de IDs; ao salvar, o backup anterior fica preservado e não é carregado automaticamente. Excluir um CHECK quando outros permanecem mantém as máscaras compartilhadas. Não é possível desenhar máscaras sem um CHECK. Recuperar receita pelo debug importa máscaras e estados de um relatório JSON anterior, sem inventar fotos. Somente abrir e fechar o diálogo de câmera não invalida calibrações. Câmera fixa, placa imóvel e operação supervisionada obrigatórias. Não há presença, energia independente, rastreamento, identificação independente da fase ou sincronização elétrica. Um defeito que imite exatamente outro padrão pode ser indistinguível por visão dos segmentos. Não homologado para produção automática. A câmera integrada conhecida segue bloqueada.

O híbrido utiliza quantis V, cobertura brilhante e distância absoluta média da imagem amostrada na máscara, com referência do CHECK atual. Não estima uma referência ON individual inexistente. Margens experimentais: 15 pontos percentuais de cobertura, MAE máximo 12 e diferença mínima de Q10 de 35. O comportamento em defeitos reais e iluminação variável ainda não foi homologado; uso apenas supervisionado. A classificação individual válida permanece prioritária; conflito com par ON/OFF real não aciona fallback.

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

Interface, câmera, ROI, captura manual, configuração de CHECKS e inspeção fotométrica supervisionada. Sem IA, rastreamento ou comunicação industrial. Próxima etapa somente após autorização do operador. Veja [arquitetura](docs/ARCHITECTURE.md) e [regras](AGENTS.md).

Uma leitura breve abaixo da cobertura mínima, ainda com o mesmo defeito, separação das fases alternativas e duas testemunhas ON comuns, pode ser pulada por até 300 ms. Não conta como frame válido, não atualiza o timestamp válido e não permite atravessar perda de frames, fase conflitante ou defeito diferente. O tempo é o intervalo entre as amostras válidas, não uma garantia de iluminação contínua.

Revisão temporal após vídeo: o período observado é ~600 ms ON/~400 ms OFF. Exigir três frames OFF distintos e intervalo observado de pelo menos 180 ms (não 350 ms); manter limite máximo 1,8 s, identidade do defeito/testemunhas e três leituras válidas por pulso. Diagnóstico registra contagem e duração OFF, motivo de reinício e entrada no segundo pulso. Os tempos medidos são da gravação da prévia, não timestamps nativos da câmera.

## Ciclo automático experimental do suporte

Configure suporte usando automaticamente o mesmo recorte da câmera utilizado pelos CHECKS, sem desenhar outra região. Capture suporte vazio, placa desligada e placa com HI aceso. O modelo amostra RGB 32×32, exclui células que tocam máscaras dos segmentos com margem de meia célula, e seleciona apenas detalhes com contraste entre suporte e placa e baixa variação entre OFF e HI. Exige pelo menos 16 células distribuídas, distância média compatível e concordância local de 85% para presença/ausência; ambiguidade não libera o ciclo. A terceira captura não é calibração elétrica. Se o recorte não mostrar detalhes físicos distinguíveis, bloqueia a ativação e orienta ampliar o recorte. Configuração v3 vinculada à geometria da câmera e das máscaras; referências antigas de regiões distintas não são reaproveitadas, pois não correspondem ao recorte inteiro. Mudanças de geometria das máscaras exigem recaptura do suporte, mas não mudanças de estados esperados. Ajuste de foco/exposição também invalida a calibração. Não altera referências CHECKS.

O ciclo exige suporte vazio confirmado e nova presença estável antes de iniciar Sequence. O motor existente arma com todos os segmentos OFF estáveis; aguarde o armamento antes de energizar. Depois, a primeira leitura ON individualmente calibrada indica atividade óptica, mantendo essa indicação durante toda a inspeção, inclusive piscadas. Não é medição de tensão: ausência de luz não prova desligamento, e sem sinal independente não é possível detectar com certeza perda de alimentação ou distinguir uma placa energizada com display completamente defeituoso de uma desligada. Sem evidência não há aprovação nem NG por tempo. Se necessário, cancelar, retirar e repetir.

OK/NG congela a evidência e bloqueia novo início até retirada física confirmada (300 ms/3+ frames). Retirada durante inspeção cancela sem aprovação; perda de câmera ou presença incerta prolongada bloqueia até retirada. Reinício exige suporte vazio novamente. Desativação normal com suporte vazio confirmado. Configuração do suporte não altera receita CHECKS. Reutiliza o timer existente e as leituras de segmentos. Bloqueio lógico, não mecânico ou elétrico. Validação física supervisionada obrigatória; não homologado para produção automática.
