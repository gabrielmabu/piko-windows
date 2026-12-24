<p align="center"><img src="docs/imagens/icone.png" width="120" alt=""></p>
<h1 align="center">Piko</h1>
<p align="center">Fale o que precisa. Ele usa o computador.<br>Assistente de voz aberto e em português para Windows.</p>
<p align="center"><a href="https://github.com/gabrielmabu/piko-windows/releases/latest"><b>Baixar para Windows</b></a></p>

![O Piko ouve um pedido, preenche a tela de vendas, mostra o cartão de autorização e salva](docs/imagens/demo.gif)

*Gravado num Windows de verdade. O pedido falado e as respostas da IA foram simulados; a leitura da tela, o
preenchimento e os cliques são reais.*

O Piko é um mascote que mora na sua tela. Você fala, e ele abre, lê, preenche, clica e escreve nos programas que já
estão no computador. Antes de salvar, enviar, comprar ou apagar, ele mostra um cartão e espera o seu sim.

> **Versão experimental (0.4).** Comece por um ambiente de teste do seu sistema, com dados que possam ser corrigidos.

**No celular:** há um [Piko para Android](https://github.com/gabrielmabu/piko), em outro repositório, também experimental, que abre o banco e prepara o Pix,
escreve no WhatsApp, tira foto e apaga arquivo. Ele não mexe no computador: para isso, veja
[Falar pelo celular](#falar-pelo-celular).

## O que dá para pedir

| Onde | Exemplo |
| --- | --- |
| Sistema da empresa, instalado ou no navegador | "Piko, lança 50 galões pro Mercado São João, entrega amanhã" |
| Grade de itens do pedido | "Digita esses três produtos na tabela" |
| Programas, pelo nome do atalho | "Abre o sistema de pedidos" |
| Excel aberto | "Soma a coluna C e faz um gráfico por mês", "Atualiza as tabelas dinâmicas e salva" |
| Relatório a partir de uma planilha | "Faz um relatório de vendas por vendedor, com gráfico" |
| Arquivos e pastas | "Acha o contrato da Ana e abre", "Organiza a pasta Downloads" |
| PDF, foto e nota fiscal | "Lê esses três recibos e monta uma planilha", "Junta as notas em XML de novembro" |
| WhatsApp e Instagram | "Responde pra Ana que a entrega é às nove" |
| E-mail e agenda | "Escreve um e-mail pro Paulo confirmando a visita de sexta" |
| Qualquer tela | "O que é isto aqui?", "Onde eu clico pra emitir a nota?" |
| Avisos | "Me avisa quando aparecer Autorizada", "Me avisa quando o download terminar" |
| Sem usar a IA | "Rola pra baixo", "Pausa o vídeo", "Me lembra em 10 minutos de ligar pra Ana" |

Ele também guarda preferências ("lembra que o Mercado Bom é o cliente 1050") e aceita correção no meio do trabalho.

## Ensinar

Ele não nasce sabendo usar o seu sistema. Quando errar ou não achar, mostre uma vez:

| Situação | O que fazer |
| --- | --- |
| Não achou um botão, ou clicou no lugar errado | Diga "errou" ou "deixa eu te mostrar onde fica a baixa" e clique em cima. Nada é apertado |
| Tarefa do seu sistema | "Vou te ensinar a exportar a base de vendas". Você faz uma vez, e ele repete |
| Valor errado no cartão | **Corrigir e me ensinar**: você arruma na tela, e da próxima vez ele acerta |
| Regra da empresa | "Lembra que cliente novo é sempre à vista" |

Enquanto você ensina uma tarefa, os passos aparecem numa lista, já com nome:

1. **Comece do começo:** abra o Chrome, entre no sistema, exporte, abra o arquivo, mude, salve. Ele anota cada um.
2. **Corrija na hora:** o × apaga, um toque no nome troca o nome. Com o microfone ligado, diga "próximo passo, escolher o
   relatório", "apaga esse passo" ou "pronto".
3. **Confira antes de guardar.** Toque em **Perguntar** no valor que muda a cada vez, e em **Fixar** no que é sempre o
   mesmo. Datas como hoje, ontem e o começo do mês andam sozinhas.

Depois é só pedir. A mesma lista mostra em que passo ele está. Se parar no meio, arrume o que falta e diga "continua", ou
"próximo", se você já fez aquele passo. A senha do sistema ele não guarda: espera você entrar e segue.

No aplicativo do Claude, também: diga o nome da tarefa, no pedido ou numa rotina agendada. Ele faz todos os passos de uma
vez, sem voltar ao Claude a cada um.

Pode pedir com outras palavras. Se "exportar relatório do sistema" parecer a tarefa que você chamou de "exportar a base
de vendas", ele pergunta uma vez e aprende o apelido. Para o resto, diga "quando eu falar faturamento, é a base de vendas".

Cada lição é um arquivo de texto em `%APPDATA%\piko\licoes`, e quem segue os passos é o programa, não a IA. Salvar,
enviar e apagar continuam com o cartão. Uma lição que serve para mais gente pode
[entrar no código](src/piko/licoes_prontas/LEIA-ME.md).

No menu **Me ensinar**, "Contar o meu dia" faz quatro perguntas sobre a sua função, os seus programas e as tarefas que
você repete. Diga "volta" para corrigir a resposta anterior. E, se você ligar **Observar e oferecer ajuda**, ele percebe
quando uma sequência de cliques se repete e se oferece para aprender.

O que muda a cada vez ele não decora, e o cartão mostra o que entendeu. Se ele achar que um valor é sempre igual e não
for, toque em **Perguntar todos os valores**. Numa tabela, aprende que ali entram os itens do pedido. Se você escrever
num lugar que ele não consegue ler, o cartão avisa. Ainda não aprende o que é feito com o botão direito ou arrastando,
nem menu que só abre com o mouse parado em cima.

## Instalar

1. Baixe o **Piko-instalador.exe** em [Releases](https://github.com/gabrielmabu/piko-windows/releases/latest) e abra.
   O programa ainda não é assinado, então o Windows avisa: **Mais informações > Executar assim mesmo**. Não pede senha
   de administrador.
2. Escolha a IA e cole a sua chave na janela que abre. Ela fica no cofre do Windows.
3. Toque no mascote e escolha quem vai transformar a sua fala em texto (tabela abaixo).
4. Diga **"Piko"** e o pedido. Com o Gemini ouvindo, toque nele e fale. O atalho **Ctrl+Alt+P** serve para os dois:
   fale sem dizer o nome, ou escreva na caixa que abre.

Precisa de Windows 10 ou 11 de 64 bits.

### Quem ouve

| Opção | Como funciona | Baixa | Memória |
| --- | --- | --- | --- |
| Neste computador | ouve o tempo todo e atende pelo nome; o som não sai daqui | 620 MB | 1,3 GB |
| Gemini, com chave da API | só ouve depois que você toca no mascote ou usa o atalho; esse som vai para o Google | 124 MB, enquanto você já usa | 500 MB |
| Celular | você fala numa página, e quem transforma em texto é o teclado do celular | nada | nenhuma |

Com o Gemini, o microfone fecha poucos segundos depois do pedido e só reabre sozinho quando ele faz uma pergunta. Com a
escuta no computador, você tem 12 segundos depois da resposta para continuar sem repetir o nome.

### Falar pelo celular

Para o computador sem microfone, ou para falar de longe da mesa. No menu, **Falar pelo celular…** mostra um QR code:

1. Deixe o celular no mesmo Wi-Fi do computador e aponte a câmera dele para o desenho.
2. Na página que abre, toque no campo, depois no microfone do teclado, e fale. Não precisa dizer "Piko".
3. A resposta aparece ali, com o cartão de autorização e a lista dos passos quando houver.

O endereço continua valendo nos outros dias: guarde a página na tela inicial do celular. **Desligar o celular**, na mesma
janela, cancela o acesso. Na primeira vez, o Windows pergunta se o Piko pode usar a rede: permita. Se a página não abrir,
confira se o Wi-Fi é o mesmo, toque em **Outro endereço** ou libere o Piko em Segurança do Windows > Firewall. Rede de
visitantes e algumas redes de empresa não deixam um aparelho falar com o outro.

### Qual IA escolher

| Opção | Custo | Observação |
| --- | --- | --- |
| Claude, com chave da API | por uso | padrão; [platform.claude.com](https://platform.claude.com) |
| Gemini, com chave da API | grátis com limite, ou por uso | no grátis, o Google pode usar e ler os dados |
| Aplicativo do Claude | incluído no seu plano | o pedido é feito no aplicativo, e o Piko executa |
| NVIDIA, com chave de [build.nvidia.com](https://build.nvidia.com) | grátis para testar | só texto, não olha a tela; não mande dado sigiloso |
| NVIDIA e Gemini juntos | grátis no que a NVIDIA resolve, por uso no resto | precisa das duas chaves; não mande dado sigiloso |
| Modelo no próprio computador (Ollama) | grátis | precisa de um computador potente e de um modelo que use ferramentas |

Com o Gemini, o Piko escolhe o modelo pela tarefa. No menu **Modelo**, você decide entre gastar menos e acertar mais:

| Tarefa | Gemini, econômico (padrão) | Gemini, mais capaz |
| --- | --- | --- |
| Lançar, preencher, clicar, abrir, achar arquivo | 3.5 Flash-Lite | 3.6 Flash |
| Relatório, comparação, conta e explicação | 3.5 Flash-Lite, com mais raciocínio | 3.8 Flash |
| "Onde eu clico?" e "clica em…" | Decision 2, que só escolhe entre os botões da tela | o mesmo |
| Transcrever a fala | Transcribe 1 | o mesmo |

O econômico custa menos da metade do outro, e um quinto a partir de janeiro de 2027, quando o Google dobra o preço do
3.6 e do 3.8. Ele ainda não foi medido com o Piko: se errar muito, passe para o mais capaz. Se um modelo estiver cheio,
demorar ou não existir na sua conta, o Piko tenta outro.

Só com a **NVIDIA**, quem atende é o Nemotron 3 Ultra. O serviço é grátis, e a fila dele às vezes enche: numa manhã de
dezembro de 2026, cada resposta levou de 15 segundos a mais de um minuto. Quando isso acontece, o Piko passa em até 8
segundos para um reserva, o Nemotron 3.5 Super VL, que é rápido e acerta menos, e avisa na tela. O Ultra volta quando
responder depressa. O histórico diz quem atendeu.

Com **NVIDIA e Gemini juntos**, a NVIDIA atende primeiro, de graça. O Gemini econômico assume quando o pedido:

- tem vários itens para uma tabela, como "50 de Água 20L e 10 de Água 500ml";
- depende de uma imagem: "o que é isso aqui?", uma foto, uma nota digitalizada;
- corrige o anterior: "errou, não era esse cliente";
- não anda com a NVIDIA: ela erra duas vezes, dá voltas, desiste ou demora. São 8 segundos para a primeira resposta e 15
  para as outras. Quem demorou só volta a atender quando mostra que está rápida.

Se o crédito do Gemini acabar, a NVIDIA segue sozinha, com o reserva dela, e o Piko avisa.

A resposta que não serve é descartada antes de agir na tela, e o Gemini recebe o que já foi feito, para não repetir. O
histórico diz quem atendeu cada pedido e por quê. O texto do pedido e das telas vai para a NVIDIA, e o que ela não
resolve vai também para o Google.

Em dezembro de 2026, com telas de verdade, o 3.6 e o 3.8 Flash, cada pedido custou cerca de US$ 0,08 na versão 0.3.0. A
0.3.1 manda bem menos coisa em cada resposta, mas ainda falta medir com uso real. O gasto do seu dia aparece no fim do
menu. Quando ele passa de US$ 1, o Piko pergunta antes de continuar, e você escolhe outro valor em Ajustes. É uma
estimativa: para um limite que não falha, defina também um teto na página de cobrança da sua chave.

O Piko não entra com o login do Claude por conta própria: a Anthropic não permite isso em programas de terceiros. Para
usar o seu plano, feche o aplicativo do Claude por completo, escolha essa opção no Piko e abra o Claude de novo.

## Quem manda é você

- O cartão de autorização é decidido pelo código, não pela IA. Ela não tem como aprovar a si mesma, e nada escrito
  numa tela ou num e-mail muda essa regra. Vale para botão, para tecla que grava, como F10, e para o clique que fecha
  uma tarefa ensinada, mesmo num desenho sem nome.
- Em cada programa, ele pede licença para usar o mouse e o teclado. Responda "sempre" para não perguntar de novo. O sim
  para abrir um programa já vale como licença na janela que abriu, só naquele pedido.
- Numa rotina do Excel, os cartões de salvar, colar uma aba na outra, escrever, excluir linhas e trocar o arquivo do dia
  têm o botão "Sempre". Ele vale para aquele arquivo e aquele gesto: excluir, só as linhas com a data do dia; colar e
  escrever, só no fim da aba; salvar, guardando antes uma cópia em Documentos > Piko. Fora disso, o cartão volta. Para
  tirar: botão direito nele > Ajustes > Liberados com "sempre".
- Pelo aplicativo do Claude, uma tarefa ensinada pede o cartão antes de começar. "Sempre" vale enquanto os passos dela
  forem os mesmos, e salvar e enviar continuam com o cartão deles.
- O que ele leu numa janela não vai para um site sem você ver: um cartão mostra o texto, de onde sai e para onde vai.
- Arquivos: ele mostra o plano antes de mover ou renomear, nunca apaga nem grava por cima, e "desfaz a arrumação"
  devolve tudo ao lugar. Para ler o conteúdo de um arquivo, pede licença para a pasta.
- Apagar, pagar e usar o terminal só aceitam clique. Para enviar por voz, diga "pode enviar": um "sim" solto, que
  pode ser de outra conversa, não basta.
- Se você clicar ou digitar no meio, ele olha a tela de novo antes de seguir. Isso acontece uma vez por pedido: depois,
  ele só espera uma pausa sua e continua, também numa tarefa ensinada.
- Para interromper: toque no mascote, aperte **Esc** duas vezes ou, com a escuta no computador, diga "para".
- Senhas, gerenciadores de senha e sites de banco ficam fora do alcance.
- Pelo celular, só entra quem leu o QR code. As mensagens vão cifradas com a chave que está nele, e o "sim" vale só para
  o cartão que estava na página. Quem tem essa chave manda no computador: não mostre o desenho nem passe o endereço.

### O que sai do computador

| Fica aqui | Vai para a IA que você escolheu |
| --- | --- |
| O som do microfone, que não é gravado. Se você escolher o Gemini para ouvir, o que falar depois do toque vai para o Google | O texto do pedido |
| O que for dito sem chamar o Piko | O texto das janelas que ele ler para atender, inclusive o desenhado, que é lido aqui da foto, e os títulos das abertas. Em "lança", "preenche" e "cadastra", a janela da frente já vai junto do pedido |
| A chave, no cofre do Windows | Uma imagem da janela, só se você autorizar |
| O conteúdo das notas em XML: as contas são feitas aqui | Nome, pasta e data dos arquivos que ele procurar. O conteúdo, só se você autorizar |
| O que os avisos vigiam | O que você contou no tour e as anotações, no começo de cada conversa |
| Os cliques que ele observa para oferecer ajuda, só na memória | O nome das tarefas ensinadas parecidas com o pedido e os valores que nelas são sempre iguais. Para o aplicativo do Claude, que é quem sabe o pedido, vão os de todas |
| As lições, com a aparência dos botões sem nome | Com o Gemini, as instruções do Piko e a lista de ferramentas ficam guardadas no Google por até 30 minutos, para cada resposta custar menos. Nada da tela nem do pedido entra nessa cópia |
| As teclas que você usa enquanto ensina: ele sabe que você escreveu, não o quê, e depois lê o campo | |
| O que você manda pelo celular, que vai dele direto para este computador. Já a sua voz, quem transforma em texto é o teclado do celular, e ele pode usar o Google ou a Apple para isso | |
| O histórico dos pedidos, por uma semana: o que você pediu, os botões e campos que ele usou, o que respondeu e quanto demorou, sem o que foi digitado. Do que foi dito sem "Piko", só quantas vezes. Dá para desligar em Ajustes | |

Numa empresa, combine antes com a TI e avise quem trabalha perto do microfone.

## Como funciona

A maior parte do trabalho não usa imagem. O Piko lê os botões e campos pela acessibilidade do Windows, a mesma usada
por leitores de tela, com o [agent-desktop](https://github.com/vercel-labs/agent-desktop). A IA escolhe o que fazer
entre 40 ferramentas, e o código confere data, número, CPF e CNPJ, escreve e relê cada campo.

Programa antigo costuma desenhar o nome dos campos em vez de contar à acessibilidade. Nele, o Piko fotografa a janela e
lê as letras com o leitor de texto que já vem no Windows, sem mandar a foto para fora. Se nem assim der, ele pede para
a IA olhar a imagem, e você autoriza.

```
src/piko/                 leitura da tela, preenchimento, Excel, planilhas
src/piko/assistente/      mascote, voz, conversa com a IA, permissões
tests/e2e/                testes com programas de verdade, no Windows e no Linux
```

### Piko e Skydive

O [Skydive](https://openai.com), da OpenAI, acompanha a tela como vídeo ao vivo e conversa quase sem intervalo. O Piko
não chega a isso. Em troca, o código é aberto, a voz pode ser processada no seu computador, você escolhe a IA, não há
limite de horas por semana e dá para adaptar aos programas da sua empresa.

## Lançar uma planilha inteira

Com um perfil do programa, a IA nem é usada. O código lança linha por linha, confere e guarda um diário, para não
repetir pedido se a luz cair no meio. No terminal, com o `piko-terminal.exe` da pasta do programa:

```
piko-terminal diagnostico
piko-terminal novo pedidos --janela "Pedido de Venda"
piko-terminal planilha pedidos pedidos.xlsx
```

- **Campos sem nome:** `piko-terminal mapear pedidos` numera os campos numa foto, e você dá nome a eles uma vez.
- **Só calcula ao sair do campo:** troque `modo = "direto"` por `modo = "teclado"` no perfil.

## O que já foi testado

A cada mudança, o GitHub roda o Piko num Windows de verdade: formulário e grade de Windows Forms, Bloco de Notas, pastas
e arquivos, avisos, Chrome, Edge e Firefox com uma página que imita ERP, conversa e planilha, janela de confirmação,
tela em 150%, programas no estilo dos antigos, com menu do Windows, campos sem nome, grade de itens e número gerado pelo
sistema, uma pessoa de mentira ensinando tarefas, também num computador lento, uma tarefa inteira do Chrome ao arquivo
salvo, repetida com outro nome e com a sessão vencida, a página do celular, o tour, a oferta de ajuda e o instalador. As
respostas da IA, a transcrição do Gemini e o Excel são simulados nesses testes. Com o Gemini e a NVIDIA de verdade, a
medição é à parte, só quando alguém manda (`tests/e2e/ia_real.py`), e usa a chave de quem mandou.

As ferramentas de rotina do Excel já rodaram, acompanhadas, numa planilha de verdade com 264 mil linhas. Ainda não foi
testado com contas reais de WhatsApp, Instagram, Gmail e Outlook nem com ERPs do mercado. Quer ajudar? O [roteiro de
teste](TESTAR.md) leva uns 40 minutos. Depois, [conte como foi](https://github.com/gabrielmabu/piko-windows/issues).

## Limites de hoje

- Programa que desenha a própria tela ou roda por acesso remoto depende do que dá para ler na imagem, e fica mais lento.
- Se o sistema roda como administrador, o Piko precisa rodar também.
- A voz às vezes troca uma palavra. Confira nomes e números no cartão.
- O celular só alcança o computador na mesma rede, e com o Windows desbloqueado.
- Este programa é só para Windows. No Linux, ele serve para desenvolver. O [Piko para Android](https://github.com/gabrielmabu/piko) é outro,
  e usa os aplicativos do próprio celular.

## Desenvolver

Precisa de Python 3.11 ou mais novo e de Node.js.

```
npm install -g agent-desktop@1.4.1
pip install -e ".[assistente,dev]"
piko
pytest
```

Ideias e correções são bem-vindas. Leia [CONTRIBUTING.md](CONTRIBUTING.md). Falha de segurança vai por
[SECURITY.md](SECURITY.md).

Código sob licença [MIT](LICENSE). Componentes em [LICENCAS.md](LICENCAS.md). Projeto independente, sem vínculo com
Anthropic, Google ou OpenAI.
