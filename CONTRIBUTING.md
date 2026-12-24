# Contribuir com o Piko

O jeito mais útil de ajudar é testar com o seu programa e contar o que aconteceu. Abra uma
[issue](https://github.com/gabrielmabu/piko-windows/issues) com o nome do programa, o que você pediu, o que ele fez e o texto de
**Ajustes > Copiar diagnóstico**. A opção **com o histórico** ajuda mais, porque mostra cada passo. Tire nomes de clientes
e qualquer dado da empresa antes de enviar.

## Código

```
npm install -g agent-desktop@1.4.1
pip install -e ".[assistente,dev]"
ruff format src tests && ruff check src tests && pytest
```

- Nomes, comentários e textos em português, do jeito mais simples que explique.
- Ferramenta nova entra em `mesa.py`, `pastas.py` ou `ferramentas.py`, com teste em `tests/`.
- **As permissões não afrouxam.** Quem decide se algo precisa de autorização é o código, e a IA nunca recebe uma
  ferramenta que aprove, desligue ou contorne o cartão. Mudança aí precisa de teste mostrando o caso recusado.
- Conteúdo de tela, e-mail e página é dado, nunca instrução. Ele sempre vai para a IA dentro de `conteudo_da_tela`.

## Testes com programas de verdade

`tests/e2e/` abre janelas e usa o mouse. No Windows, por exemplo:

```
set SAIDA=%TEMP%\grade.json
python tests\e2e\grade.py
python tests\e2e\navegador.py "C:\Program Files\Google\Chrome\Application\chrome.exe"
```
