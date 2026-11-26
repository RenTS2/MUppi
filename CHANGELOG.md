# Changelog

## 1.0.1

**Overlay**
- Capa girando de forma fluida: o ângulo passa a ser calculado pelo relógio (60 graus por segundo, quadros de 2 graus) em vez de 6 trocas por segundo, e um reflexo de vinil fixo reforça o movimento.
- Novo **visualizador de som**: matriz de pontinhos espelhada que acompanha a música, com cor da capa, âmbar, verde, ciano ou rosa. Modo real (analisa o áudio do PC só na memória) ou simulado.

**Letras e traduções (menos erros)**
- Corrigida a causa das letras erradas: antes o app aceitava qualquer resultado com duração até 40% diferente e esticava os tempos, e pegava o primeiro resultado sem conferir título e artista (ex.: "Levan Polkka" da Hatsune Miku recebia a letra da versão da Loituma).
- Agora cada resultado recebe uma pontuação por título, artista e duração, e só entra se passar do limite. Os tempos só são esticados para versões nightcore, sped up ou slowed declaradas.
- Na dúvida, não mostra letra. Letras com sincronia estimada ficam escondidas do overlay por padrão.
- Novo **Letra errada?** no karaokê: lista alternativas, permite escolher a certa, buscar de novo ou marcar "esta música não tem letra". A escolha fica salva só no PC.
- O karaokê mostra de onde veio a letra e qual a fonte da tradução.
- Legendas do YouTube: só usa o vídeo de mesma duração e o idioma cantado; legendas automáticas ignoradas.
- Tradução: idioma detectado uma vez para a letra toda, vocalizações ("la la la") não são traduzidas, tradução idêntica ao original não é exibida, e o Claude pode traduzir (opcional) com qualidade melhor.
- O cache de letras da versão 1.0.0 é descartado, para as letras antigas serem buscadas de novo com o novo critério.

**Outros**
- Configurações > Sobre agora credita Filippe Oliveira.
- Tudo continua local: nada é salvo em nuvem.

## 1.0.0
- Primeira versão.
