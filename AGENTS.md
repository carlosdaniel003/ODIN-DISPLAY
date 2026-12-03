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

Ciclo do suporte: presença física independente dos segmentos. Na ausência de indicador de energia externo, use somente evidência positiva de segmento ON individualmente calibrado após armamento OFF como indicação histórica de atividade, nunca como medição de tensão. Não inferir desligamento por ausência de luz. Início após suporte vazio e presença estáveis; resultado ou interrupção bloqueia até retirada confirmada. Oclusão prolongada, perda de câmera e calibração inválida não liberam ciclo. Preservar todos os critérios CHECKS e referências; reutilizar timer e leituras existentes. Validação física supervisionada obrigatória.

Presença: reutilizar exatamente o recorte de julgamento, sem ROI adicional. Excluir automaticamente máscaras luminosas, selecionar detalhes físicos estáveis e bloquear calibração sem contraste suficiente. Não reutilizar amostras de outra região; revalidar geometria das máscaras antes de ativar. Não confundir concordância da presença com aprovação dos CHECKS.

Salvar configuração do suporte não ativa o modo automático: após salvar referências válidas, marque Ciclo automático na tela principal. A interface indica SUPORTE CONFIGURADO, CICLO AUTOMÁTICO ATIVO ou o motivo concreto do bloqueio. A opção desmarcada explica pré-requisitos ausentes ao clicar; a opção marcada fica bloqueada para desativação enquanto não houver suporte vazio confirmado. A preferência previamente ativada é restaurada somente com referências válidas e câmera disponível. Copiar debug inclui estado do suporte e impedimentos também quando o modo estiver desativado. Não afrouxar intertravamento para corrigir controles de UI.

Presença multiformato: ao carregar/calibrar o suporte, fotos CHECK e placa OFF da mesma geometria são amostradas uma vez. Elas somente vetam células que variam com outras funções ou se parecem com suporte vazio; nunca são adicionadas como modelos positivos de presença. Os três exemplares do suporte, contraste, concordância de 85%, tempos e intertravamento permanecem inalterados. Sem células suficientes, não ativar. A UI distingue pausa por presença incerta de incerteza de segmento; Copiar debug inclui os últimos 160 eventos de leitura, com amostras/limites e estados dos segmentos, ou motivo de pausa e distâncias do suporte, inclusive durante HI. Não altera o classificador de segmentos nem critérios OK/NG.
