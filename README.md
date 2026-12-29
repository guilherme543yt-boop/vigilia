# Vigília

Conector MCP em Python para uma IA ajudar em jogos no Windows.

> ⚠️ **Risco de banimento.** Automação em jogos online costuma ser proibida. Leia [TERMOS.md](TERMOS.md).

**Status:** versão inicial, ainda não testada em um PC com jogo.

## Instalar
    pip install -r requirements.txt
    python aceitar.py

## Conectar
Adicione na configuração de servidores MCP do seu programa (no Claude Desktop: Configurações > Desenvolvedor > Editar configuração), ajustando o caminho:

    {"mcpServers": {"vigilia": {
      "command": "python",
      "args": ["C:\\caminho\\vigilia\\servidor.py"],
      "env": {"LIMITE_MINUTOS": "480"}
    }}}

No Muse Code, siga a documentação dele para servidores MCP locais (o formato pode mudar).

## Usar
Abra o jogo em modo janela e peça: "liste as janelas, escolha o jogo X e faça Y. Antes, pesquise um tutorial atual".

**Parar:** jogue o mouse num canto da tela.

## Ainda falta
Envio de vídeo, outras IAs e versão de celular.

## Aplicativo (agendamento)
    python app.py

Configure antes o conector no Muse Code, com o nome `vigilia`, e faça `muse login`. O app roda `muse exec` no horário marcado. **Ainda não testado**: confirme se o Muse Code funciona no seu Windows e se libera as ferramentas do conector nesse modo. O PC precisa ficar ligado e desbloqueado.
