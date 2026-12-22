# Rogerinho — Robô de Mesa com Arduino Uno, Matriz de LED e IA

![Python](https://img.shields.io/badge/Python-3.10%2B-blue?logo=python&logoColor=white)
![Arduino](https://img.shields.io/badge/Arduino-Uno%20R3-00979D?logo=arduino&logoColor=white)
![Gemini](https://img.shields.io/badge/Google-Gemini%20Flash%20Lite-8E75B2?logo=google&logoColor=white)
![Stockfish](https://img.shields.io/badge/Xadrez-Stockfish%2019-2E7D32)
![License](https://img.shields.io/badge/Projeto-Open%20Source-orange)

Assistente físico de mesa construído com hardware minimalista e barato (**Arduino Uno R3 + Matriz de LED MAX7219 4-em-1**), backend em Python para Windows, **Google Gemini** (`gemini-3.5-flash-lite`), voz neural (`edge-tts` com fallback offline `pyttsx3`), escuta contínua (`Silero VAD` ONNX / RMS), interrupção de fala (*barge-in*), controle do Windows (Nível 1) e módulo de xadrez sob demanda com **Stockfish 19** + **Chess.com PubAPI**.

---

## Lista de peças e custo aproximado

O hardware é propositalmente simples e usa apenas **3 itens**:

| Item | Especificação | Custo médio (Brasil) |
| :--- | :--- | :---: |
| **Arduino Uno R3** (ou compatível) | ATmega328P, cabo USB | ~R$ 45 a R$ 80 |
| **Matriz de LED 4-em-1 MAX7219** | Módulo FC16, 32×8 pixels | ~R$ 25 a R$ 45 |
| **Cabos jumper macho-fêmea** | 5 fios | ~R$ 5 a R$ 15 |
| **Total estimado** | — | **~R$ 75 a R$ 140** |

> *Valores médios aproximados no Brasil, variando conforme loja e frete.*

### Esquema rápido de ligação (MAX7219 → Arduino Uno)

| Pino MAX7219 | Pino Arduino Uno |
| :---: | :---: |
| `VCC` | `5V` |
| `GND` | `GND` |
| `DIN` | `D11` |
| `CS` | `D10` |
| `CLK` | `D13` |

Comunicação Serial configurada em **`9600` baud** (padrão `COM5`).

---

## Principais funcionalidades

- **4 personalidades trocáveis ao vivo (por voz ou teclado) + skins de olhos automáticas:**
  - `rogerinho` *(padrão)* — skin `!0` — brincalhão, gente boa e parceiro de bancada.
  - `jarvis` — skin `!1` — formal, calmo, polido e perspicaz.
  - `hype` — skin `!2` — super animado, energético e extrovertido.
  - `zoeira` — skin `!3` — debochado e informal para conversar com amigos.
- **Variação automática de expressões:** evita repetir `[K]`, `[W]`, `[I]` ou a mesma carinha em turnos seguidos, alternando pelo pool de cada personalidade.
- **Escuta contínua (`Silero VAD` ONNX / fallback RMS) + *Barge-in*:**
  - Detecta fim de fala automaticamente (~`0.55s`, ajustável ao vivo com `/silencio`).
  - Permite interromper a fala do robô (*barge-in*) falando por cima para fazer correções imediatas, mantendo o histórico do chat e preservando o pré-roll de áudio.
  - Filtro de nome opcional (`/filtro`) e pausa por voz (`"para de ouvir"`, `"muta o microfone"`, etc.).
- **Voz neural (`edge-tts`) + fallback offline (`pyttsx3`):**
  - Velocidade padrão `1.25x` (`+25%`) e `pitch +0Hz` natural em todos os modos.
  - Pipeline de frases em memória (`io.BytesIO` + `pygame.mixer`) para começar a falar mais rápido.
  - Seleção e teste ao vivo de vozes `pt-BR` e `Multilingual` (`/voz lista`, `/voz testar`, `/voz set`).
- **Controle do Windows (Nível 1 via *Function Calling*):**
  - Abertura de aplicativos por **whitelist fechada** (sem `cmd`/`PowerShell` livre).
  - Sites seguros (apelidos ou `http://`/`https://`), pesquisas no Google e YouTube.
  - Volume (`pycaw`), mídia (`play_pause`, `proxima`, `anterior`, `parar`), print de tela em `prints/`, atalhos de janela (`Win+D`, `Alt+Tab`), status de CPU/RAM/Disco C: (com banner na matriz) e bloqueio de tela com **confirmação em 2 etapas**.
- **Xadrez sob demanda (`xadrez_tool.py` + `python-chess` + Stockfish 19 + Chess.com PubAPI):**
  - *Lazy loading*: o Stockfish só abre quando o modo xadrez é ativado (zero peso no chat normal).
  - Parser de lances em português (`"e quatro"`, `"cavalo f3"`, `"roque curto"`, `"bispo toma c4"`).
  - 4 níveis de dificuldade, análise de FEN/PGN, dicas, modo rápido (`/xadrez rapido on` + `/j <lance>` sem chamar a IA), animação `'0'` em xeques e consulta de perfil/última partida no Chess.com.
- **Matriz de LED com 37 comandos:**
  - Boca animada enquanto fala (`S`), estado ocioso vivo (`I`) com reações e auto-soneca (`Z`), Pac-Man, foguete, notas musicais, fantasma, ampulheta, xadrez (`XEQUE!`), chuva Matrix, equalizador, radar, banners prontos e `#TEXTO` customizado.
- **Logs `[PERF]`:** mede latência real de `Silencio+VAD`, `STT`, `LLM`, `TTS_1o_audio` e `Total_ate_falar` em cada turno.

---

## Instalação e uso

### Pré-requisitos
- Windows 10/11 com **Python 3.10+** e microfone.
- **Arduino IDE** com a biblioteca **`MD_MAX72XX`** (para subir o sketch na placa).
- Chave da API do Google Gemini (gratuita no [Google AI Studio](https://aistudio.google.com/apikey)).

### 1. Ambiente virtual e dependências
No PowerShell, dentro da pasta do projeto:
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
# VAD neural leve (ONNX, sem instalar PyTorch):
.\.venv\Scripts\python.exe -m pip install --no-deps silero-vad
```

### 2. Arquivo `.env`
Copie o `.env.example` para `.env` e preencha sua chave:
```powershell
Copy-Item .env.example .env
```
Conteúdo de `.env`:
```dotenv
GEMINI_API_KEY=sua_chave_aqui
GEMINI_MODEL=gemini-3.5-flash-lite
ARDUINO_PORT=COM5
```
*(O script também aceita `SERIAL_PORT` e `SERIAL_BAUD` caso prefira defini-los.)*

### 3. Stockfish 19 *(opcional — apenas para o modo xadrez)*
1. Baixe a release oficial mais recente em [official-stockfish/Stockfish Releases](https://github.com/official-stockfish/Stockfish/releases/latest) (ex.: `stockfish-windows-x86-64-universal.zip`).
2. Extraia e coloque o executável em `engine/stockfish.exe`.

### 4. Arduino e execução
1. Abra `arduino/rogerinho_matriz/rogerinho_matriz.ino` na Arduino IDE, cole seu sketch atual (se ainda não estiver salvo), selecione **Arduino Uno** e a porta **COM5**, e faça o upload.
2. Feche o Monitor Serial da Arduino IDE (para não bloquear a porta `COM5`).
3. Execute pelo atalho **`iniciar_rogerinho.bat`** ou diretamente no terminal:
```powershell
.\.venv\Scripts\python.exe robo_ia.py
```

---

## Comandos (voz e terminal)

### Comandos do terminal (`/`)
| Comando | Descrição |
| :--- | :--- |
| `/modo [rogerinho\|jarvis\|hype\|zoeira]` | Mostra ou troca a personalidade ao vivo (reinicia o chat e envia banner). |
| `/voz` | Mostra motor, voz, pitch e velocidade atuais. |
| `/voz lista` | Lista numerada das vozes `pt-BR` e `Multilingual` do `edge-tts`. |
| `/voz testar [num\|nome]` | Testa a voz atual ou outra sem alterar a configuração. |
| `/voz set <num\|nome>` | Define uma voz específica ao vivo. |
| `/voz masc \| fem \| online \| offline` | Alterna perfil ou força motor online (`edge-tts`) / offline (`pyttsx3`). |
| `/vel [0.8 a 2.0]` | Mostra ou ajusta a velocidade da fala (ex.: `/vel 1.25` ou `/vel 1,4`). |
| `/escuta [on\|off]` | Liga/desliga/alterna a escuta contínua (libera o microfone ao desligar). |
| `/bargein [on\|off]` | Liga/desliga a interrupção de fala (*barge-in*) durante `'S'`. |
| `/filtro [on\|off]` | Liga/desliga o filtro de nome (`rogerinho`, ou `jarvis` no modo Jarvis). |
| `/silencio [0.35 a 2.0]` | Ajusta o tempo de silêncio do VAD para encerrar frases (padrão `0.55s`). |
| `/pc [on\|off]` | Mostra status ou liga/desliga as ferramentas de controle do Windows. |
| `/xadrez [on\|off\|nova\|nivel\|fen\|pgn\|desfazer\|dica\|rapido\|perfil\|ultima]` | Controla o módulo de xadrez sob demanda e consultas Chess.com. |
| `/j <lance>` | Joga um lance direto em modo rápido (ex.: `/j e4` ou `/j cavalo f3`). |
| `/J` ou `/j` *(sem lance)* | Envia o comando **`J`** (**Pac-Man**) direto para a matriz de LED. |
| `/!0` `/!1` `/!2` `/!3` | Aplica manualmente a skin de olhos (`!0` Rogerinho, `!1` Jarvis, `!2` Hype, `!3` Zoeira). |
| `/#TEXTO` | Envia banner customizado (ASCII sem acentos, até 64 caracteres). |
| `/ajuda` | Exibe o resumo dos comandos no terminal. |
| `sair` | Encerra Stockfish, microfone, áudio, envia `I` e fecha a serial. |

### Atalhos de voz (interceptados localmente)
- **Modos:** `"modo rogerinho"` / `"volta pro rogerinho"` / `"modo padrão"`, `"modo jarvis"`, `"modo hype"`, `"modo zoeira"`.
- **Voz:** `"voz feminina"`, `"voz masculina"`, `"voz offline"`, `"voz online"`.
- **Velocidade:** `"fala mais rápido"` (`+0.15`), `"fala mais devagar"` (`-0.15`), `"velocidade normal"` (`1.0`), `"velocidade 1,4"`.
- **Escuta:** `"para de ouvir"`, `"rogerinho pausa"`, `"pausa o microfone"`, `"desativa escuta"`, `"muta o microfone"`.
- **Xadrez:** `"vamos jogar xadrez"`, `"modo xadrez"`, `"ativa xadrez"`, `"abrir xadrez"`, `"sair do xadrez"`, `"fecha xadrez"`, `"desativa xadrez"`.

### Comandos de voz da matriz de LED e brilho
Com frases explícitas de ação visual (ex.: *"mostra"*, *"coloca"*, *"bota"*, *"põe"*, *"ativa"*, *"liga"*, *"quero ver"*), o comando vai direto para o Arduino sem gastar chamada do Gemini. Perguntas comuns (ex.: *"o que é Pac-Man?"*) continuam indo normalmente para a IA.

| Efeito / Expressão | Exemplos falados | Comando Serial |
| :--- | :--- | :---: |
| **Pac-Man** | `"bota o pacman na tela"`, `"mostra pac man"` | `J` |
| **Foguete / Música / Fantasma / Ampulheta** | `"mostra foguete"`, `"coloca musica"`, `"bota fantasma"`, `"mostra ampulheta"` | `6` / `7` / `8` / `9` |
| **Xadrez na tela** | `"mostra xadrez na tela"`, `"bota xadrez"` *(sem conflitar com "vamos jogar xadrez")* | `0` |
| **Matrix / Equalizador / Radar / Bateria** | `"ativa chuva matrix"`, `"coloca festa"`, `"liga o radar"`, `"mostra bateria"` | `G` / `P` / `O` / `B` |
| **Fogo / Glitch / Coração / Óculos** | `"coloca fogo"`, `"ativa glitch"`, `"mostra coracao"`, `"bota oculos"` | `F` / `N` / `C` / `K` |
| **Emoções** | `"feliz"`, `"bravo"`, `"surpreso"`, `"triste"`, `"rindo"`, `"piscadinha"`, `"desconfiado"`, `"duvida"`, `"estrelinhas"` | `H` / `A` / `U` / `E` / `R` / `W` / `D` / `Q` / `Y` |
| **Dormir / Café / Check / Normal** | `"vai dormir"`, `"hora do cafe"`, `"mostra vitoria"`, `"volta ao normal"` | `Z` / `4` / `V` / `I` |
| **Brilho** | `"aumenta o brilho"` (`+`), `"brilho no maximo"` (`+`×7), `"diminui o brilho"` (`-`), `"brilho no minimo"` (`-`×7) | `+` / `-` |

### Skins de olhos por personalidade (troca automática)
| Personalidade | Comando de skin |
| :--- | :---: |
| `rogerinho` *(padrão)* | `!0` |
| `jarvis` | `!1` |
| `hype` | `!2` |
| `zoeira` | `!3` |

### Os 37 comandos da matriz de LED (`/` + caractere)
| Grupo | Comandos |
| :--- | :--- |
| **Estados principais** | `/I` (ocioso) · `/L` (ouvindo) · `/T` (pensando) · `/S` (falando/boca) |
| **Emoções (tags do Gemini)** | `/H` (feliz) · `/A` (bravo) · `/U` (surpreso) · `/E` (triste) · `/C` (carinhoso) · `/R` (rindo) · `/W` (piscadinha/sarcasmo) · `/D` (desconfiado) · `/K` (estiloso) · `/F` (hypado) · `/N` (bugado/glitch) · `/G` (hacker/código) · `/P` (festa/música) · `/Q` (dúvida `?`) · `/Y` (estrelinha) |
| **Efeitos & especiais** | `/X` (erro) · `/Z` (dormindo/Zzz) · `/O` (radar/varredura) · `/B` (equalizador/barra) · `/V` (onda/efeito) · `/J` (Pac-Man) · `/0` (xadrez + `XEQUE!`) |
| **Extras e brilho** | `/1` `/2` `/3` `/4` `/5` (efeitos/banners prontos) · `/6` (foguete) · `/7` (notas musicais) · `/8` (fantasminha) · `/9` (ampulheta) · `/+` (mais brilho) · `/-` (menos brilho) |

---

## Segurança e estrutura de pastas

- **Nunca compartilhe nem versione o `.env`** (ele contém sua `GEMINI_API_KEY`). O `.gitignore` já bloqueia `.env`, `.venv/`, `engine/`, `*.exe`, `prints/` e arquivos temporários.
- As ações de controle do Windows operam com **whitelist fechada** (sem execução arbitrária de `cmd`/`PowerShell`), URLs restritas a `http://`/`https://` e **confirmação explícita em 2 etapas** para bloquear a tela.

```text
OpenUltron/
├── arduino/
│   └── rogerinho_matriz/
│       └── rogerinho_matriz.ino   # Sketch Arduino (MAX7219 FC16 4-em-1)
├── engine/                        # Ignorado no Git (coloque stockfish.exe aqui)
├── prints/                        # Ignorado no Git (capturas de tela)
├── robo_ia.py                     # Backend principal (IA, voz, VAD, barge-in, PC, serial)
├── xadrez_tool.py                 # Módulo de xadrez (python-chess, Stockfish, Chess.com)
├── iniciar_rogerinho.bat          # Atalho de inicialização no Windows
├── requirements.txt               # Dependências Python
├── .env.example                   # Modelo seguro de variáveis de ambiente
├── .gitignore
└── README.md
```
