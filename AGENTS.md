# Regras de desenvolvimento do ODIN DISPLAY

Leia AGENTS.md, README.md e todos os Markdown relevantes antes de analisar, planejar ou modificar código. Confirme branch e HEAD; preserve mudanças concorrentes, não use force push. Execute somente a etapa autorizada; análise/diagnóstico não autorizam alterações.

## Arquitetura ativa
- Inspeção neural experimental exclusivamente, CHECK HI fixo e especialista HI V2. Novos especialistas exigem autorização e devem ser integrados pelo registro de especialistas, com contratos e pesos versionados. Não reintroduzir máscaras, receitas, suporte ou fallback fotométrico.
- Separar UI, captura, geometria, inferência, política e treinamento. Um único proprietário por sessão de câmera; sem sondar dispositivos por índice. Não escolher câmera integrada/virtual conhecida; origem ambígua exige seleção explícita.
- Preservar proporção, recorte nativo, frame original, perfil por dispositivo e controles de foco. Sem redimensionar entrada para ocultar incompatibilidade com checkpoint.
- Um trabalhador CPU, um Future em trânsito, timer único de classificação de 100 ms; sem fila de imagens. Carga/inferência fora da GUI, cópia QImage para o trabalhador, câmera/widgets na GUI. Sem I/O pesado na pintura. Descartar resultados anteriores à pausa/alteração de geometria, duplicados e frames vencidos (500 ms desde recepção); limpar scores inválidos.
- Carregar pesos locais sob demanda com weights_only, validar arquitetura/classes/dimensões, preservar pesos anteriores. Sem mudança de limiar de 90% ou treinamento sem autorização. INCERTO não é acerto. Não inferir energia/presença de ausência de luz. OFF é hipótese visual; não emitir aprovação integral ou NG terminal. Não homologar produção por treinamento ou testes sintéticos.

## Dados e validação
- Não versionar fotos industriais, dataset, pesos ou relatórios. Não apagar nem regravar arquivos locais de calibração, receitas antigas, preferências ou backups. Limpeza de código legado não autoriza exclusão desses dados.
- Treino HI V2 usa PNGs RECORTE nativos, quatro classes (01_OK_HI = HI; 01_OK_OFF = OFF; demais 01_OK_* = OUTRO_OK; 02_NG_* = DEFEITO). Deduplicar pixels V, rejeitar conflito de rótulos/dimensões e ausência de classes. Sem divisão independente identificada, reportar métricas de treino como reaplicação ao acervo.
- Auditoria somente leitura via validate_hi.py, hashes V, regressão e fotos inéditas separadas; INCERTO/ERRO não são acertos. Não confundir hash distinto com independência física. Sem sobrescrever relatórios/pesos.
- Adicionar testes de regressão, verificar dependências locais, executar compileall e suíte completa; declarar limitações de testes e desempenho físico.
- Etapa 6 autorizada: retirar módulos e testes exclusivamente legados, inclusive diálogo de teste manual e desenho de revisão inativo; preservar câmera, treinamento, auditoria e classificação atuais. Histórico anterior permanece no Git (commit a92400b3d5bcaaeb3aa70bdceb1e67356036b54990116ac807c43430b4c91e21). Nenhuma homologação implícita. Novas redes e alterações funcionais exigem autorização.

BT V1 autorizado somente treinamento offline: contrato independente BtExpertV1, classes BLUETOOTH (01_OK_BT), OUTRO_OK (demais 01_OK_* exceto OFF), DEFEITO (todas 02_NG_*), OFF (01_OK_OFF). Compartilhar arquitetura, leitura, treinamento e relatório com HI V2, mantendo contrato/CLI HI compatíveis e pesos independentes. BT ignora arquivos _ORIGINAL; exige quatro classes e dimensão única, 100% por pasta após limiar de 90%, não score literal 1.0. Não ativar BT no registro/runtime nem retreinar/substituir HI. Não homologar pelo acervo; próxima integração exige autorização.
