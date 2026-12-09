# Regras de desenvolvimento do ODIN DISPLAY

Leia este arquivo, README.md e todos os Markdown relevantes antes de analisar ou alterar código.
Confirme branch e HEAD. Preserve mudanças concorrentes e não use force push.
Trabalhe somente na etapa autorizada; análise/diagnóstico não autorizam alterações.
Separe UI, captura e política de seleção. Um único proprietário por sessão de câmera.
Não abrir dispositivos indiscriminadamente para descobri-los. Não assumir índice 0 ou 1 como USB.
Não selecionar câmera integrada/virtual conhecida; quando a origem for ambígua, pedir escolha.
Não fazer I/O pesado em loops de renderização. Não introduzir filas de frames ilimitadas, workers ou timers sem necessidade.
Preserve a proporção e o frame original para futuras análises. Não armazenar imagens industriais no Git.
Adicione testes para mudanças de comportamento; reporte limites de validação física.

CHECKS: todos os IDs devem ter estado esperado ON/OFF; não ignorar segmentos nem aprovar por maioria. Incerteza não é OK. Não inferir presença, energia ou fase exclusivamente de ausência de luz. Sem sincronização independente, NG requer confirmação supervisionada, exceto modo visual experimental autorizado com critérios conservadores descritos no README. Não considerar inferência visual prova independente de fase. Não liberar produção por testes sintéticos.

Persistência: máscaras, CHECKS, ordem, estados e estabilidade são receita permanente, nunca descartados por câmera, formato, resolução, foco, recorte ou rotação. Evidência óptica tem validade separada. Não apagar arquivos legados; backup antes de substituir a receita. Importação de debug não autoriza calibração.

Exclusão explícita do último CHECK reinicia integralmente a receita ativa (máscaras, referências, estados e contador). Salvar receita vazia impede remigração automática de receitas antigas. Backups permanecem inativos. Excluir CHECK intermediário não apaga máscaras compartilhadas.

Edição visual: geometria de máscaras é comum a todos os CHECKS; alteração de estado por clique é local ao CHECK. Não atribuir automaticamente estados de uma máscara nova aos CHECKS. Movimento invalida evidências ópticas da máscara em todos os CHECKS, sem modificar as expectativas; exclusão remove seus estados/evidências globalmente.

Diagnóstico visual: validação estruturada compartilhada entre editor e início da sequência, sem critérios paralelos. Cores de estado esperado não significam aprovação; mostrar bloqueios e avisos de referência separadamente.

Visualização principal: câmera limpa e desenho vetorial independente, ligado às máscaras por ID e geometria. Usar a fase pré-feed da última leitura no desenho, sem pintar observações sobre frames diferentes. Faixa de aprovação deriva exclusivamente dos resultados da Sequence. Sem leitura, segmentos neutros. Sem novo timer ou classificador.

CHECK intermitente: não reprovar pelo apagamento normal, confirmar mesmo candidato em duas janelas acesas separadas por OFF comprovado; preservar todas as proteções de identidade visual. Não acumular evidência após perda de frames ou alteração do candidato.

NG intermitente: incerteza alheia ao defeito pode ser tolerada exclusivamente para NG sob testemunhas positivas suficientes e dois pulsos; nunca para OK. Registrar amostras estritas, evidência de tolerância e histórico limitado; não alterar calibrações.

NG intermitente (revisão após vídeo): dois pulsos, cada um com três frames válidos e 200 ms de evidência do mesmo defeito; mínimo de dois terços dos demais ON confirmados, duas testemunhas ON novas comuns e distância mínima de dois bits confiáveis de cada fase alternativa. A estabilidade de OK permanece configurável e integral. Não usar vídeo comprimido como referência de calibração.

Uma leitura breve abaixo da cobertura mínima, ainda com o mesmo defeito, separação das fases alternativas e duas testemunhas ON comuns, pode ser pulada por até 300 ms. Não conta como frame válido, não atualiza o timestamp válido e não permite atravessar perda de frames, fase conflitante ou defeito diferente. O tempo é o intervalo entre as amostras válidas, não uma garantia de iluminação contínua.

Revisão temporal após vídeo: o período observado é ~600 ms ON/~400 ms OFF. Exigir três frames OFF distintos e intervalo observado de pelo menos 180 ms (não 350 ms); manter limite máximo 1,8 s, identidade do defeito/testemunhas e três leituras válidas por pulso. Diagnóstico registra contagem e duração OFF, motivo de reinício e entrada no segundo pulso. Os tempos medidos são da gravação da prévia, não timestamps nativos da câmera.

Ciclo do suporte: presença física independente dos segmentos. Na ausência de indicador de energia externo, use somente evidência positiva de segmento ON individualmente calibrado após início autorizado (armamento OFF manual ou presença física estável após suporte vazio no automático) como indicação histórica de atividade, nunca como medição de tensão. Não inferir desligamento por ausência de luz. Início após suporte vazio e presença estáveis; resultado ou interrupção bloqueia até retirada confirmada. Oclusão prolongada, perda de câmera e calibração inválida não liberam ciclo. Preservar todos os critérios CHECKS e referências; reutilizar timer e leituras existentes. Validação física supervisionada obrigatória.

Presença: usar contexto físico original da mesma captura, excluindo todo o recorte de julgamento; nunca modificar recorte ou máscaras CHECKS. Persistir capturas individuais em rascunho separado da calibração ativa, sem inventar evidência de outra região. Bloquear automação sem contraste físico suficiente; não exigir mudança do recorte.

Salvar configuração do suporte não ativa o modo automático: após salvar referências válidas, marque Ciclo automático na tela principal. A interface indica SUPORTE CONFIGURADO, CICLO AUTOMÁTICO ATIVO ou o motivo concreto do bloqueio. A opção desmarcada explica pré-requisitos ausentes ao clicar; a opção marcada permite sair do modo automático mesmo sem suporte vazio confirmado. A preferência previamente ativada é restaurada somente com referências válidas e câmera disponível. Copiar debug inclui estado do suporte e impedimentos também quando o modo estiver desativado. O intertravamento de retirada continua obrigatório para novos ciclos automáticos; sair do automático não simula retirada. Ao reativar, exigir novo suporte vazio observado. Preservar armamento OFF e critérios de inspeção manual.

Preservar diagnóstico de pausas por presença, histórico limitado de leituras e limites de segmentos. Não alterar critérios OK/NG.

Ciclo automático: primeira fase diretamente avaliável após nova presença confirmada; nunca aprovar por presença ou pular CHECK. Pausar sem julgamento por até 2 s de presença incerta, resetar estabilidade em cada pausa. Se recuperação durar 650 ms ou houver EMPTY transitório, recomeçar CHECK 1 e descartar aprovações parciais. Ao atingir 2 s, bloquear até retirada; perda de câmera continua bloqueando imediatamente. Manter armamento OFF manual e todos os critérios de segmentos.

Estado ocioso dos CHECKS: a mensagem usa a mesma carga e validação (incluindo híbrido) do início da sequência, atualizada em eventos de configuração/geometria e antes de iniciar. Limpar resultado ou retirar placa não apaga a informação validada nem acessa disco por frame. Erros reais exibem pendências específicas; uma mensagem de prontidão não aprova placa nem substitui nova validação no início. Nenhuma mudança de receita ou limites.

Alinhamento de máscaras — etapa 1 autorizada: somente diagnóstico offline e testes; não integrar ao julgamento nem modificar receita, recorte, referências, limiares, presença ou estabilidade. Transformação rígida global compartilhada, sem reposicionamento independente, escala ou cisalhamento; rejeitar falta de evidência, ambiguidade e extrapolação. A escolha explícita da foto de mesma fase é condição do experimento, não identificação automática de fase. Nunca publicar imagens industriais. Não confundir confiança geométrica com aprovação de placa. Validar referências nativas e defeitos reais antes de integração.

Alinhamento etapa 2: refinamento e validação offline autorizados. Correspondências recíprocas/subpixel e contexto OFF de baixa luminosidade não autorizam inferir presença, fase ou aprovação. Manter rejeição de ambiguidade e testar defeitos preservados. Não integrar ao runtime até confirmação da etapa 3.

Etapa 2 V3 autorizada: somente offline, permite escala global isotrópica limitada a ±2% quando evidência geométrica distribuída e validação por regiões sustentam o modelo. Nenhuma transformação individual, cisalhamento ou perspectiva. Contornos e intensidade podem propor correspondências; estados e quantis esperados nunca selecionam a transformação. Sem alteração do motor de julgamento ou receita. Não avançar para etapa 3 sem validação e confirmação explícitas.

Etapa 2 V4 autorizada exclusivamente offline: atlas de formas multirreferência, centros nominais fixos, estados ON rotulados somente na compilação das referências; nenhuma expectativa de fase atual na seleção geométrica. Preservar todos os IDs e uma única transformação global. Não usar ausência de componente como veredito nem reutilizar alinhamento sem evidência. Não integrar ao motor antes da próxima autorização.

Etapa 2 V5 autorizada exclusivamente offline: substituir extração luminosa experimental por contraste local, distância e watershed, sem sementes nas posições esperadas; preservar geometria global, critérios V4, ausência de veredito e recusa de ambiguidades. Não integrar ao runtime.

Correção de persistência autorizada independentemente do alinhamento offline: medidas ausentes de foto salva bloqueiam início; recuperar somente após confirmação visual dos estados e posicionamento atuais na própria foto, hash e tamanho compatíveis, sem substituir medidas válidas. Gravação atômica e backup existentes. Não recapturar a cada ciclo nem usar frames atuais como referência implícita. Não alterar classificador, estabilidade, presença ou limites.

Evidência espacial ON autorizada somente offline: comparar núcleo da mesma máscara em PNGs verificados, sem deslocamento local e sem usar expectativa atual para escolher candidato. Somente simular UNKNOWN→ON, registrar divergências inclusive OFF esperado, nunca emitir OK/NG ou alterar julgamento, estabilidade, receita e presença. Validar perdas parciais, defeitos reais e generalização antes de integrar.

Diagnóstico óptico combinado V1 autorizado exclusivamente offline: reutilizar atlas V5 e alinhamento físico OFF; medir intensidade, núcleo, extensão, contexto externo e proxy de nitidez em pixels nativos, antes e depois de uma transformação global aceita. Comparar referências e captura no mesmo sistema de coordenadas; nenhuma comparação registrada sem geometria válida, nenhum reposicionamento local, alteração de limiar, inferência de fase ou veredito. Não integrar ao runtime; validar com capturas independentes e defeitos reais.

Especialista HI V1 autorizado somente treinamento offline: classes HI (01_OK_HI), OUTRO_OK (demais 01_OK_), DEFEITO (02_NG_). Não versionar dataset/pesos/relatórios. Auditar dimensão única, duplicatas e conflitos; sem divisão independente com sessões não identificadas, métricas de treino não homologam. Nenhuma integração, alteração de receita ou veredito físico.

Teste neural HI ao vivo autorizado exclusivamente diagnóstico supervisionado: diálogo opt-in separado, sem chamada à Sequence, sem inspeção manual/automática concorrente iniciada pelo teste. Reutilizar câmera e RECORTE nativo; validar checkpoint e dimensão, pontuações sem veredito, descartar amostra vencida e duplicada. Timer limitado somente enquanto diálogo ativo, sem fila de frames. PyTorch opcional e carga sob demanda. Não modificar receita, presença, estabilidade, calibração ou pesos. Não homologar pelo treino.

HI V2 autorizada: classe visual OFF independente (01_OK_OFF), demais rótulos preservados. Treino exige quatro classes, checkpoint versionado, pesos V1 preservados; teste neural mostra PLACA DESLIGADA como hipótese visual, nunca confirmação elétrica, presença ou aprovação. V2 não carrega V1 implicitamente. Preservar motor de julgamento.

Migração neural — etapa 1 autorizada: main.py continua usando MainWindow, agora sem motor fotométrico, painel, receita, suporte ou desenho de máscaras no fluxo ativo. O CHECK fixo é HI; registro único de especialistas com carga sob demanda. Mantém temporariamente o diálogo de teste HI V2 já autorizado. Nenhum julgamento automático ou análise contínua na tela principal até etapas posteriores. Controles de configuração legada indisponíveis; preservar câmera, perfis, arquivos, módulos/testes históricos e pesos. Regras anteriores sobre o motor legado continuam válidas para seus módulos inativos, não devem reintroduzir dependência na janela principal. Não apagar nem regravar receita/calibração ou preferência do suporte. OFF não confirma energia/presença, não há aprovação integral. Próxima etapa exige OK.

Migração neural — etapa 2 autorizada: reorganizar tela principal em câmera limpa à esquerda e painel neural fixo HI à direita. Painel de apresentação compartilhado com diálogo experimental, sem captura, timer, I/O ou inferência próprios; nunca simular pontuações nem estado de modelo carregado. Manter botão de teste manual temporário fora dos controles de câmera até etapa 3. Não iniciar análise contínua nesta etapa; não alterar pesos, dataset, perfis, política de câmera ou legado inativo. Classes e limiar preservados, contrato leve compartilhado. Próxima etapa exige OK.

Migração neural — etapa 3 autorizada: HI V2 fixo em análise contínua experimental na janela principal, único caminho ativo de classificação, sem botão de teste nem fallback. Um controlador com timer 200 ms, carga única sob demanda após primeiro frame recente, sem fila, sem nova câmera; descartar amostra anterior à carga, duplicada ou vencida (500 ms). Limpar pontuações ao perder câmera, pausar ou alterar recorte/foco/formato, exigir frame novo ao retomar; recorte nativo com dimensões exatas do checkpoint, sem redimensionar. Falha bloqueia classificação, não câmera. Sem OK/NG final, sem prova de energia/presença, sem alteração dos pesos, receitas, dataset ou limiar. Diálogo e módulos antigos preservados inativos até limpeza autorizada. Otimização e homologação posteriores.
