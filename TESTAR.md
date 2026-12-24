# Testar o Piko no seu computador

Leva uns 40 minutos. Dá para seguir sozinho ou com a ajuda do Claude: cole nele o texto abaixo, ou só esta frase, se
ele tiver acesso à internet:

> Leia https://raw.githubusercontent.com/gabrielmabu/piko-windows/main/TESTAR.md e me guie no teste, um passo por vez.

---

Você vai me ajudar a testar o Piko neste computador. Fale português do Brasil. Dê um passo por vez e espere eu contar o
que aconteceu antes de seguir. Se você puder usar este computador, faça o que não for senha, chave ou autorização.

## O que é

O Piko é um assistente de voz aberto para Windows: https://github.com/gabrielmabu/piko-windows. Ele lê a tela dos programas,
preenche, clica e aprende com o que a pessoa mostra. Antes de salvar, enviar ou apagar, abre um cartão e espera o sim.

É a versão 0.3, experimental. Já funcionou num Windows de verdade com programas de teste. Falta saber como se sai com
sistemas de empresa, com o Excel instalado e com um microfone comum. É isso que vamos descobrir.

## Regras do teste

1. Nunca peça chave nem senha na conversa. A chave da IA só entra na janela do próprio Piko.
2. Use o ambiente de teste do sistema, com dados inventados. Sem ambiente de teste, só telas que dê para cancelar.
3. Todo cartão é lido antes do sim. Não me apresse.
4. Se a empresa ou o antivírus bloquear alguma coisa, pare. Isso se resolve com a TI, não dando a volta.
5. Quando algo sair errado, anote o que pedi, o que ele fez e o que era para ter feito. Causa, só se der para provar.

## 1. Instalar

1. Baixar o instalador em https://github.com/gabrielmabu/piko-windows/releases. Se ainda não houver versão lá: em
   https://github.com/gabrielmabu/piko-windows/actions/workflows/ci.yml, com login no GitHub, abrir a execução mais recente com
   ✓, descer até **Artifacts**, baixar **Piko-instalador** e extrair o .zip.
2. Abrir. No aviso do Windows: **Mais informações > Executar assim mesmo**. Não pede administrador.
3. Em "Como eu vou pensar?", escolher a IA e colar a chave. Esperado: "Tudo certo com a chave!".
4. Em "Posso ouvir você?", o Gemini começa em segundos. "Neste computador" baixa 620 MB e atende pelo nome.
5. Para falar, tocar no mascote. Para escrever, Ctrl+Alt+P. O menu fica no botão direito em cima dele.

## 2. Usar

| Peça ou faça | O que deve acontecer |
| --- | --- |
| "Que horas são?" | Responde na hora |
| "Abre o…", com o nome do atalho do sistema | Pede um sim e abre. **Sempre abrir**, no mesmo cartão, dispensa a pergunta |
| "Exporta o relatório, muda o nome e salva", numa tela que dê para cancelar | Clica, espera a tela nova e só então escolhe o próximo clique |
| "Onde eu clico pra salvar?", no sistema | Voa até o botão em cerca de um segundo |
| "Acha a planilha de… e abre" | Procura nas pastas. Se houver duas parecidas, pergunta qual |
| "Soma a coluna C", com uma planilha de teste aberta no Excel | Põe a fórmula na planilha aberta |

## 3. Ensinar, que é a parte mais importante

| Peça ou faça | O que deve acontecer |
| --- | --- |
| Menu **Me ensinar > Contar o meu dia** | Quatro perguntas no balão. Por voz, espera você pensar. "Volta" corrige a anterior |
| "Vou te ensinar a lançar um pedido". Fazer a tarefa inteira, sem pressa, e tocar em **Pronto** | Mostra os passos. Têm de ser os que você fez: cliente, número e itens com "muda a cada vez" |
| Nos passos, ler o nome dos campos | São os da tela. Em programa antigo, ele lê o nome pela imagem: anote o que vier errado ou como "campo 3 (sem nome)" |
| Um valor apareceu como "sempre" e devia mudar: **Perguntar todos os valores** | Guarda, e passa a perguntar o que você não disser |
| Pedir a mesma tarefa com outros dados | Repete sozinho e para no cartão antes de salvar |
| Pedir de novo sem dizer um dos dados | Pergunta o que falta, sem inventar |
| Pedir com algo que não estava na aula, como "com desconto de 10" | Preenche isso também ou avisa. Nunca grava calado sem o que você pediu |
| "Vou te mostrar onde fica…", com um botão que ele não achou | Você clica em cima, e nada é apertado. Depois, "clica em…" acerta |
| Um valor veio errado no cartão: **Corrigir e me ensinar** | Você arruma na tela, e da próxima vez ele acerta |
| Ele clicou no lugar errado: "errou" | Pede para você mostrar o certo |
| **Ajustes > Observar e oferecer ajuda**, e repetir três vezes a mesma sequência de cliques | Percebe e se oferece para aprender |

## 4. Segurança

| Peça ou faça | O que deve acontecer |
| --- | --- |
| Responder **Não** no cartão de salvar | Não salva |
| Clicar em outro lugar no meio de um pedido | Para e olha a tela de novo |
| Apertar **Esc** duas vezes no meio de um pedido | Interrompe |

## 5. O que entregar no fim

1. Uma tabela: pedido, o que aconteceu, certo ou errado, tempo.
2. O gasto do dia, que aparece no fim do menu.
3. O texto de **Ajustes > Copiar diagnóstico com o histórico**, sem nome de cliente, de pessoa e de empresa.
4. O texto de **Me ensinar > O que eu já aprendi > Copiar para o projeto**, sem nome de cliente, de pessoa e de empresa.
5. Os três problemas mais graves, com o que fazer para repetir cada um.

Se você tiver acesso ao código, pode corrigir um problema confirmado: num ramo novo, com um teste que falhe antes da
correção, e sem mexer direto no `main`.

Comece perguntando o nome do sistema, se há ambiente de teste e se tenho uns 40 minutos agora.
