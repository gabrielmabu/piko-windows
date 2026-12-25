# Novidades

O Piko para celular tem as novidades dele em [outro repositório](https://github.com/gabrielmabu/piko/blob/main/CHANGELOG.md).

## 0.4.7

- **Exportar, dar o nome e salvar num pedido só,** pelo aplicativo do Claude. Cada passo era uma ida e volta até o Claude,
  de alguns segundos. Agora ele manda a sequência inteira, e o Piko espera a janela abrir e o arquivo baixar. As
  conferências e os cartões são os mesmos, e ele para no primeiro passo que não sair certo.
- **O que você ensinou vale também no aplicativo do Claude.** Diga o nome da tarefa, no pedido ou numa rotina agendada, e
  ele faz todos os passos de uma vez, sem voltar ao Claude a cada um. Antes de começar, um cartão pergunta. Com "sempre",
  não pergunta mais enquanto os passos forem os mesmos. Salvar e enviar continuam com o cartão deles.
- **Lê a tela de 2 a 10 vezes mais depressa,** e preenche, marca e escolhe sem ler tudo de novo a cada campo. Preencher um
  formulário de site caiu de quase 7 segundos para menos de 1, e escolher em quatro listas, de 5 para menos de 3.
- **Lê páginas compridas,** com milhares de linhas ou links. Antes, desistia delas.
- **Espera o programa ocupado.** Quando ele trava uns segundos calculando ou gerando um relatório, o Piko espera ele
  voltar e segue. Antes, dava erro, ou parecia que a janela tinha fechado.
- **Com o computador ocupado, nome nenhum sai cortado num site.** O Piko punha o cursor no campo seguinte antes de o
  navegador terminar de escrever: "Mercado São João" virava "Mer", e o resto caía no outro campo. Agora ele espera o
  texto aparecer inteiro, o que leva centésimos de segundo. E, antes de avisar que um campo não deu certo, olha de novo.
- **Formulário de site mais comprido que a tela** agora vai em um terço do tempo: nove campos caíram de 9 segundos para
  3. O Piko leva a página até cada campo. E o clique numa lista não cai mais na barra que fica parada no topo ou no
  rodapé do site, por cima dela: antes podia apertar o "Cancelar".
- **Preenche data, mês e hora de site,** aqueles campos com o desenho de um calendário ou de um relógio. Antes, a data
  entrava, mas o Piko dizia que não. O mês e a hora não entravam, e o calendário ficava aberto por cima do resto.
  Agora um formulário com sete deles leva 2 segundos. E um valor como 1.234,50, num campo que só aceita número, não some
  mais.
- **Ensinar uma tarefa ficou mais certeiro quando o site ou o computador demora.** O que a página já traz preenchido,
  como a data de hoje, não vira mais um passo seu. O clique numa página que acabou de abrir sai com o nome certo. E o
  arquivo que o Bloco de Notas mostra primeiro como "Sem título" é anotado com o nome dele.
- **O Firefox funciona como o Chrome e o Edge.** Antes, os botões do próprio navegador e das outras abas vinham misturados
  com os do site, e a opção escolhida numa lista aparecia na tela sem o site ficar sabendo.
- **Clica sem usar o mouse nem trazer a janela para a frente,** em sites no Chrome e no Edge e nos botões comuns do
  Windows. Você pode continuar em outra janela. Onde isso não vale, vai o mouse, como antes.
- **"Salvar como" ficou rápido e não se confunde.** O nome vai direto para o campo certo, sem ler a janela de novo a cada
  passo. Às vezes ele parava ali, dizendo que havia dois campos iguais.
- **Espera só o que a tela leva para mudar.** Ele acompanha por fotos, e lê uma vez, quando ela para. Antes esperava um
  tempo fixo, e podia ler a página pela metade.
- **O que ele não achou já volta com a tela de agora,** e o Claude acerta na tentativa seguinte sem pedir outra leitura.
- **Cola no fim da lista do Excel sem precisar procurar onde ela acaba.** O cartão mostra a célula exata.
- **A janela Executar do Windows pede o cartão com o comando,** como um terminal. Ela é do Explorador de Arquivos, e um
  "sempre" dado às pastas valia também para ela.
- **Mais terminais reconhecidos,** como o PowerShell ISE, o Git Bash, o WSL e o PuTTY. Neles, o que vai ser digitado sempre
  aparece antes, e "sempre" não vale.
- **O nome que você corrige ajuda a escuta.** Se ele pôs "Mercado Pradu" e você arrumou para "Mercado Prado" em
  **Corrigir e me ensinar**, o Gemini passa a esperar por esse nome já na próxima fala. Vale quando o Gemini ouve e
  também responde. Para tirar, apague a lição.

## 0.4.6

- **"Sempre" nos cartões de uma rotina do Excel.** Salvar, colar uma aba na outra, escrever no fim da lista, excluir as
  linhas do dia e trocar o arquivo que acabou de baixar podem pedir o cartão uma vez só. Cada "sempre" vale para aquele
  arquivo e aquele gesto: excluir, só com a data de hoje; colar, só no fim da aba e com os mesmos títulos. Fora disso, o
  cartão volta e diz por quê. Para tirar: Ajustes > Liberados com "sempre".
- **Salvar com "sempre" guarda antes uma cópia** em Documentos > Piko > Antes de salvar. Ficam as 3 últimas.
- **No aplicativo do Claude, o cartão espera por você.** Antes ele sumia em um minuto, e o Piko fechava junto. Agora fica
  10 minutos e, sem resposta, fecha sem fazer nada.
- **Atualiza a consulta que também alimenta o modelo de dados.** Antes respondia "não deu certo: AttributeError".
- **A tabela dinâmica atualiza com o cálculo em manual,** que volta como estava no fim.
- **Só diz que salvou se o arquivo mudou no disco,** e não abre cartão quando não há o que salvar.
- **O erro traz o que o Excel disse,** como o nome do arquivo que ele não achou.
- **"Sempre" vale em todos os Pikos abertos, e tirar também, na hora.** Antes, fechar o programa podia apagar o que você
  tinha liberado pelo aplicativo do Claude.
- **O menu diz quem responde.** "Usar no aplicativo do Claude" aparece marcado quando já está ligado, e o mascote que o
  Claude abre não mostra mais o modelo do programa.

## 0.4.5

- **Um mascote só na tela.** O aplicativo do Claude abre um Piko para cada conversa, e cada um mostrava o seu. Agora só
  aparece o que está trabalhando, e ele some depois de um minuto parado.
- **Lê e escreve em qualquer aba do Excel,** sem trocar a que você está vendo. "ultimas" traz as 10 últimas linhas.
- **Acento chega certo do aplicativo do Claude.** Uma aba como "LIQUIDAÇÕES" chegava como "LIQUIDAÃ‡Ã•ES", e ele não a
  achava. Valia também para o que ele digitava e para os nomes dos botões.
- **Rotina em planilha grande, direto no Excel e sem clique:** achar em que linhas está uma data; copiar um bloco de uma
  aba para outra, só os valores; colar um arquivo .csv ou .xlsx inteiro; atualizar as tabelas ligadas a arquivos e as
  dinâmicas; pôr o cálculo em manual e de volta em automático.
- **Apaga as linhas de um valor,** como tudo que tem a data de hoje. O cartão mostra quantas são e onde ficam.
- **Salva a planilha por cima,** sempre com cartão, e só diz que salvou se o Excel confirmar.
- **Atualização de vários minutos não trava a conversa:** ele diz que continua, e avisa quando terminou.
- **Ler a janela do Excel ficou curto.** As células não vêm mais repetidas junto com os botões.

## 0.4.4

- **Só com a NVIDIA, um reserva entra quando a fila enche.** O modelo principal dela chegou a levar um minuto por resposta.
  Agora, em até 8 segundos, passa para outro da NVIDIA, que é rápido e acerta menos, e avisa na tela. O principal volta
  quando responder depressa.
- **Toda fala sua entra no histórico na hora,** com ou sem resposta, e com os tempos: quanto levou para entender a fala,
  quanto esperou a IA e em que segundo fez cada coisa. O pedido que ainda está com a IA aparece com a espera até agora.
  Do que foi dito sem "Piko", fica só a conta, sem o texto.
- **As horas, o dia e abrir um programa não dependem mais da IA,** com outras palavras também: "abre o navegador Google
  Chrome para mim", "você pode abrir o Excel?", "sabe que horas são?". As horas, ele responde até no meio de outro pedido.
- **Atende com o nome no fim:** "que horas são, Piko?".
- **A tela conta a espera.** Depois de 8 segundos sem resposta da IA, aparece quem está demorando, há quanto tempo e como
  desistir.
- **Desistir solta na hora,** com o Gemini e a NVIDIA: um toque no mascote, ou Esc duas vezes, e o próximo pedido já vale.
  Antes, ele continuava preso até a resposta chegar, por até um minuto.
- **Diz de quem acabou o crédito,** do Gemini ou da NVIDIA, e já na hora de trocar de modelo. Antes dizia "Tudo certo", e o
  primeiro pedido falhava. Se a NVIDIA estiver cheia, também avisa ali.
- **NVIDIA e Gemini juntos não espera pela NVIDIA lenta.** O Gemini assume em 8 segundos, e ela só volta quando mostra que
  está rápida. E se o crédito do Gemini acabar, ela segue sozinha em vez de falhar.
- **Trocar de modelo no meio de um pedido** vale assim que ele acaba. Antes, a troca se perdia.
- **Falar com um cartão aberto** não cai mais no vazio: ele diz as horas, ou lembra que o cartão espera a sua resposta.
- **Página que veio vazia é lida de novo.** Na primeira leitura do navegador, ele às vezes respondia que não conseguia ler.
- **Entende "preenche Quantidade" e "grava no F10"** quando a IA diz o nome do campo ou confunde uma tecla com um botão.
- **Não confunde tamanho com quantidade.** Em "lança água de 20 litros", sem dizer quantas, a IA chegou a pôr 20. Agora ele
  não grava e pergunta.
- **Olha antes de dizer que não achou.** Se a IA responde isso sem ter lido nenhuma tela, ele manda ler e tentar de novo.
- **"Abre o sistema", com ele já aberto,** traz a janela para a frente, mesmo que o Menu Iniciar não conheça esse nome.

## 0.4.3

- **Lê a página que acabou de abrir.** Se ela ainda estava montando e mudava no meio da leitura, ele recebia um erro e
  gastava outra resposta da IA. Agora espera um segundo e lê de novo.

## 0.4.2

- **Escolhe nas listas que o site desenha.** Muito sistema na web não usa a lista do navegador, e o texto escrito nela
  não vale: só a opção escolhida. O Piko abre a lista, escolhe e confere no campo. Entende o nome aproximado: "vendas
  com imposto" acha "Vendas com impostos". Se a opção não existir, ele diz quais há, e o que estava escolhido fica.
- **Na aula, abrir a lista e escolher é um passo só,** com o nome do campo e a opção. Outro dia, dá para pedir outra.
- **Na aula, a linha clicada numa tabela pode ser sempre a mesma.** Ao ensinar "exportar a base de vendas", o relatório
  "59 - Relatório de vendas" entra como fixo. Já o cliente ou o pedido, ele pergunta. Dá para trocar na conferência.
- **Não diz mais que você está mexendo quando ninguém mexeu.** Um mouse ou teclado sem fio pode mandar sinal parado, e o
  Piko tomava isso por digitação e travava. Agora só conta clique, tecla ou o cursor andando. Se você clicar ou digitar,
  ele olha a tela de novo uma vez. No resto do pedido, a vez é dele: espera uma pausa curta e segue.
- **A atividade com nome aparece na tela.** Diga "vamos fazer uma tarefa chamada exportar base de vendas", e cada pedido
  vira uma etapa na lista, com o que ele fez e o que não deu. Ela continua de um pedido para o outro, e aparece também no
  celular. Toque no nome para trocar. "Mostra as etapas" traz a lista de volta, e "encerra a atividade" termina.
- **Clica na caixinha, e não na frase em cima dela,** quando o campo ou a lista do site tem o nome escrito ao lado.
- **Um clique seu no meio de uma tarefa ensinada** não para mais a tarefa: ele espera você terminar e faz o passo.
- **O clique em Salvar não se perde mais com o mascote em cima do botão.** Em programa lento, ele voltava a tapar o botão
  cedo demais.
- **Pergunta menos sobre produto e cliente:** nome que estava escrito numa tela, ou na aula, não é mais palpite da IA.

## 0.4.1

- **NVIDIA e Gemini juntos**, no menu Modelo. A NVIDIA faz de graça o que consegue. O Gemini econômico entra no resto:
  vários itens numa tabela, foto, correção, ou quando ela erra, demora ou sai do ar. O histórico diz quem atendeu e por
  quê, e o gasto do dia mostra quantos pedidos saíram de graça.
- **NVIDIA na primeira janela**, sozinha ou junto com o Gemini. "Onde eu clico?" agora aponta o botão também com ela.
- **"Pelo celular" na escolha de quem ouve.** Em computador sem microfone, é a opção que aparece.
- **A página do celular não diz mais que caiu** quando você sai dela e volta. Antes, o aviso ficava por 20 segundos.
- **Não diz que gravou sem ter gravado.** Se faltar um dado e a IA não perguntar, o próprio Piko pergunta.
- **Produto ou cliente que você não disse** aparece no cartão, como já acontecia com a quantidade. Num teste, não havia
  refrigerante na lista, e a IA pôs água.
- "No Painel de Vendas, clica em Filtrar" é feito na hora, sem IA, se essa janela estiver na frente.

## 0.4.0

- **Ensinar passo a passo, com a lista na tela.** Enquanto você faz a tarefa, cada coisa aparece com um número: abrir o
  Chrome, entrar no sistema, exportar, abrir o arquivo baixado, mudar a planilha, salvar. Dá para apagar o que saiu
  errado, trocar o nome, tocar em **Novo passo** ou dizer "segundo passo, abrir o sistema". Você confere antes de guardar.
- **Abre sozinho o que você abriu na aula:** o programa, o site no mesmo navegador e o arquivo baixado, mesmo com outro
  número no nome. Se o sistema pedir a senha, ele espera você entrar e continua. No Excel, responde ao aviso da extensão
  e habilita a edição, se for preciso. Ligar macro sempre pede o seu sim.
- **Datas que andam:** o primeiro dia do mês, ontem e hoje são guardados assim, e não com o dia em que você ensinou.
- **Parou no meio? Diga "continua".** Ele segue do passo em que parou. Se você já fez aquele, diga "próximo".
- **Apelidos.** Peça a tarefa com outras palavras, e ele pergunta uma vez se é a mesma. "Quando eu falar faturamento, é
  a base de vendas" vale para todos os pedidos. Fica em **O que eu sei de você**, onde dá para apagar.
- **Falar pelo celular.** Um QR code abre a página do Piko no celular, no mesmo Wi-Fi. Você dita pelo teclado dele, vê a
  resposta e a lista dos passos, e responde ao cartão. Não instala nada.
- **O que você muda no Excel** durante a aula vira um passo escrito: que coluna saiu, que fórmula entrou. Quem refaz é a
  IA, com a planilha do dia.
- **Menu de site feito de blocos,** que não dizem ser botões, agora tem nome e pode ser clicado.
- Sem microfone, ele avisa antes de baixar 620 MB para nada, e acha um que você ligou depois de abrir o programa.

## 0.3.1

- **Não clica mais no lugar de antes.** Depois de cada clique, ele espera a tela responder e olha de novo. O botão mudar
  de cor, o relógio da página ou a barra do navegador ainda não contam como resposta. Se a tela mudou desde a imagem em
  que a IA escolheu o ponto, ele não clica: mostra a tela nova e escolhe outra vez. Se a página ainda estava carregando,
  ele espera um segundo e confere o botão de novo. Em vídeo e animação, que mudam sem parar, o clique vale na segunda
  tentativa.
- **Avisa quando nada mudou** depois de um clique, em vez de seguir como se tivesse dado certo.
- **"Salvar como" e outras janelas que o programa abre por cima** são lidas na hora, também quando quem abre é um site.
  Enquanto uma delas está aberta, ele não clica na de trás. Se o relatório demora, ele espera e volta assim que ela
  abre, mesmo que tenha aberto enquanto a IA pensava. Antes, ficava dez segundos parado.
- **Troca o nome do arquivo** em "Salvar como" escrevendo no campo. Antes, procurava o nome novo na lista dos já usados.
  Numa pasta cheia, os arquivos contavam como campos e escondiam o do nome. Agora vão à parte, e só o nome deles.
- **Gasta menos com o Gemini.** A tela lida vai inteira uma vez. Das antigas, vai só o que já não está na nova. Um
  pedido novo leva o que foi dito, não as telas do anterior. A primeira resposta espera a cópia das instruções, que
  custa um décimo.
- **Dois jeitos de usar o Gemini**, no menu Modelo: econômico, com o 3.5 Flash-Lite, que agora é o padrão, e mais
  capaz, com o 3.6 e o 3.8 Flash de antes.
- **NVIDIA no menu Modelo**, com a chave grátis de teste deles. Esse modelo só recebe texto: usa o que está escrito na
  tela, e pede para você mostrar o que não achar. Não serve para dado sigiloso.
- **Limite de gasto por dia:** passou de US$ 1, ele pergunta antes de continuar, também no meio de um pedido. O valor
  muda em Ajustes.
- "Okay", "tá bom" e "obrigado" não vão mais para a IA. "Abre o…", com o nome exato de um atalho, também não.
- **Histórico dos pedidos:** o que você pediu, onde ele mexeu e o que respondeu. Fica no computador por uma semana, sem
  o que foi digitado, e vai junto do diagnóstico só se você escolher.
- **Menos cartões:** o sim para abrir um programa já vale para o mouse e o teclado nele, naquele pedido. A janela que
  ele abre por cima não pergunta de novo. Site ganhou "sempre". Salvar, enviar e apagar continuam com cartão próprio.
- **Nome parecido:** "Cloud Desktop" vira a pergunta "Abrir o programa Claude?".
- **"Contar o meu dia" por voz** espera quem parou para pensar, entende "só essas por enquanto" e volta com "volta". O
  que foi contado pode ser apagado em **O que eu sei de você**.
- A chave guardada vale na hora, sem fechar e abrir. O diagnóstico conta quando ela não foi guardada.
- Em programa que desenha os nomes dos campos, um nome que o leitor de imagem pula não deixa mais o campo sem nome.
- Quando o microfone está mudo, o aviso diz qual é ele e onde olhar.

## 0.3.0

- **Usa mouse, teclado e imagem** quando a tela não mostra os controles: clicar num ponto, arrastar, rolar, digitar.
- **WhatsApp, Instagram, e-mail e agenda:** abre a conversa, a mensagem ou o compromisso já escrito. Enviar espera o sim.
- **Sites:** lê só a página, sem os botões do navegador, e digita como gente, para o site perceber.
- **Abre pelo nome do atalho** da área de trabalho ou do menu Iniciar: "abre o sistema de pedidos".
- **Grade de itens de ERP:** digita a tabela célula por célula, ou cola de uma vez onde o programa aceita.
- **Excel aberto:** lê, escreve, seleciona e cria gráfico. Relatórios novos também saem com gráfico.
- **Arquivos do computador:** procura pelo jeito que você fala, navega nas pastas, abre, anexa na conversa e lê PDF,
  Word, PowerPoint, Excel, foto e nota fiscal.
- **Arruma pastas** depois de mostrar o plano, sem apagar nada, e desfaz quando você pedir.
- **Notas fiscais em XML** viram uma planilha com os totais, sem usar a IA.
- **Avisos:** numa hora, quando um texto aparecer ou sumir numa janela, ou quando um download terminar. O computador
  vigia sozinho.
- **Gemini como opção para ouvir:** começa em segundos, sem baixar 620 MB, e só ouve depois do toque.
- **Mostra na tela:** o mascote voa até o botão, circula e desenha para explicar.
- **Corrige o rumo:** fale ou escreva no meio do trabalho, sem começar de novo.
- **Comandos na hora, sem IA:** rolar, volume, pausar vídeo e música, lembrete simples, abrir programa, hora e data.
- **Instruções e anotações suas,** com tela para ver e apagar.
- Atalho Ctrl+Alt+P, Esc duas vezes para parar, estimativa de gasto do dia e diagnóstico para copiar.
- Instalador que não pede senha de administrador.
- O que foi lido numa janela não vai para um site sem um cartão mostrando o texto, a origem e o destino.

## 0.2.0

- Relatórios em Excel a partir de uma planilha, Gemini e modelos locais, uso pelo aplicativo do Claude.

## 0.1.0

- Mascote que ouve, preenche telas do Windows e pede autorização antes de salvar.
