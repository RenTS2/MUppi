<p align="center"><img src="assets/muppi_logo.png" width="140" alt="MUppi"></p>

# MUppi

Sua biblioteca musical pessoal para Windows, com um overlay bonito por cima dos jogos.
O MUppi observa o que toca no seu PC (YouTube no navegador, Spotify e outros), guarda tudo **no seu computador** e mostra estatísticas, letras sincronizadas e playlists.

> **Feito com ajuda do [Claude](https://claude.ai) (Anthropic), em modo *vibe coding*.** Veja o aviso na seção [Créditos](#créditos).

## Instalação

1. Baixe o `MUppi-Setup-x.y.z.exe` na página de **[Releases](../../releases)**.
2. Execute o instalador. Ele instala só para o seu usuário, sem pedir senha de administrador, e cria um desinstalador normal (Configurações do Windows > Aplicativos).
3. Abra o MUppi pelo menu Iniciar.

> O instalador não é assinado digitalmente, então o Windows SmartScreen pode avisar na primeira execução (*Mais informações > Executar assim mesmo*).

## O que ele faz

- **Biblioteca e histórico** de tudo que você ouviu, com capa, vezes ouvidas e tempo total. Dá para apagar itens do histórico.
- **Música ou vídeo comum?** Identifica gameplays, vlogs e podcasts e os separa das músicas. Você corrige quando errar e ele aprende (inclusive por canal).
- **Categorias**: gênero (Pop, Rock, Lo-fi...) e origem (Ocidental, Asiática, Brasileira...), com filtros. Você pode trocar a categoria de qualquer música.
- **Playlists** salvas no seu PC, com exportação/importação em arquivo. **Sugestões de playlists** geradas a partir dos seus hábitos.
- **Resumo e insights semanais**, por exemplo: *"Esta semana você ouviu 38 min a mais de Rock do que de Pop, em comparação com a semana passada."*
- **Karaokê**: clique em uma música para ver a letra sincronizada (com tradução para português quando existir).
- **Overlay**: janelinha com capa redonda que gira, letra sincronizada e tradução, por cima de jogos em modo janela ou janela sem bordas.
- **Controles clicáveis** de pausar, próxima, anterior e avançar na faixa.
- **Atalhos globais configuráveis**, tema claro/escuro/automático e backup automático diário.

## De onde vêm os dados (privacidade)

Tudo fica em `%APPDATA%\MUppi` (banco SQLite, capas, cache de letras e backups). Nada é enviado para uma conta ou servidor do MUppi. Para recursos específicos, o app consulta serviços externos **apenas com título e artista**:

| Recurso | Serviço | Observação |
|---|---|---|
| Letras sincronizadas | [LRCLIB](https://lrclib.net), legendas do YouTube, lyrics.ovh | Letras pertencem aos seus detentores; o app só guarda um cache local |
| Tradução | Legendas traduzidas do YouTube ou endpoint não oficial do Google Tradutor | Pode mudar ou limitar sem aviso |
| Categorias | [Deezer](https://developers.deezer.com) (opcional, desligável) | Sem chave de API |
| IA opcional | API do Claude (Anthropic) | **Desligada por padrão.** Exige sua própria chave, gera custo e envia títulos e canais |

Os insights semanais e as sugestões locais são calculados no seu PC, sem IA externa.

## Atalhos padrão

Todos mudam em **Configurações > Atalhos do teclado**.

| Ação | Atalho | Ação | Atalho |
|---|---|---|---|
| Esconder/mostrar overlay | `Ctrl+Alt+M` | Pausar/continuar | `Ctrl+Alt+P` |
| Mover/fixar overlay | `Ctrl+Alt+X` | Próxima / Anterior | `Ctrl+Alt+N` / `B` |
| Trocar de canto | `Ctrl+Alt+G` | Abrir a janela | `Ctrl+Alt+H` |
| Letra / Tradução | `Ctrl+Alt+L` / `T` | Encerrar o MUppi | `Ctrl+Alt+Q` |
| Adiantar / Atrasar letra | `Ctrl+Alt+A` / `D` | | |

## Limitações conhecidas

- Só Windows 10/11. O overlay não aparece em jogos em **tela cheia exclusiva**; use modo janela ou janela sem bordas.
- O Windows não informa o link do vídeo; o MUppi o descobre buscando pelo título e conferindo canal e duração. Pode falhar.
- A identificação de música/vídeo e de gênero é uma estimativa. A correção manual sempre vence.
- Músicas sem letra sincronizada podem usar uma sincronia **estimada** (marcada no overlay).

## Para desenvolvedores

```bash
python -m pip install -r requirements.txt
python run_muppi.py                 # roda direto do código
python tests/test_backend.py        # testes do backend (rodam em qualquer SO, com stubs do que é só do Windows)
```

Estrutura: `muppi/` (backend: rastreador, banco, API local, letras, IA, overlay Tkinter), `muppi/ui/index.html` (interface, servida em `127.0.0.1` com token), `installer/muppi.iss` (Inno Setup), `.github/workflows/release.yml`.

### Publicar uma versão

1. Troque `SEU NOME AQUI` no `LICENSE` e o link no `UA_APP` de `muppi/lyrics.py` pelo endereço do seu repositório.
2. `git tag v1.0.0 && git push --tags`.
3. O GitHub Actions gera o `MUppi.exe`, monta o instalador e anexa o `MUppi-Setup-1.0.0.exe` à release.

## Créditos

Este projeto foi criado em *vibe coding* com a ajuda do **Claude**, assistente de IA da **Anthropic**. O código foi gerado e revisado em conversa, e testado com testes automatizados, mas o overlay, os atalhos e o instalador dependem do Windows e merecem teste real. Contribuições e relatos de bugs são bem-vindos.

Licença: [MIT](LICENSE).
