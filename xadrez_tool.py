import io
import os
from pathlib import Path
import re
import shutil
import threading
import time
from typing import Optional
import unicodedata

import chess
import chess.engine
import chess.pgn
import requests

ENGINE_THREADS = 1
ENGINE_HASH_MB = 16
ENGINE_MOVE_TIME_SECONDS = 0.25

CHESSCOM_USER_AGENT = "OpenUltron-Rogerinho/1.0 (+https://github.com/official-stockfish/Stockfish)"
CHESSCOM_TIMEOUT_SECONDS = 5.0
CHESSCOM_CACHE_TTL_SECONDS = 60.0

DIFFICULTY_PRESETS: dict[str, dict[str, object]] = {
    "facil": {"limit_strength": True, "elo": 1350, "skill": 3, "label": "Fácil (~1350)"},
    "medio": {"limit_strength": True, "elo": 1650, "skill": 10, "label": "Médio (~1650)"},
    "dificil": {"limit_strength": True, "elo": 2100, "skill": 16, "label": "Difícil (~2100)"},
    "maximo": {"limit_strength": False, "elo": None, "skill": 20, "label": "Máximo (Stockfish full)"},
}

SPOKEN_FILES: dict[str, str] = {
    "a": "a",
    "b": "b",
    "be": "b",
    "c": "c",
    "ce": "c",
    "d": "d",
    "de": "d",
    "e": "e",
    "f": "f",
    "efe": "f",
    "g": "g",
    "ge": "g",
    "h": "h",
    "aga": "h",
}

SPOKEN_RANKS: dict[str, str] = {
    "1": "1",
    "um": "1",
    "uma": "1",
    "2": "2",
    "dois": "2",
    "duas": "2",
    "3": "3",
    "tres": "3",
    "4": "4",
    "quatro": "4",
    "5": "5",
    "cinco": "5",
    "6": "6",
    "seis": "6",
    "meia": "6",
    "7": "7",
    "sete": "7",
    "8": "8",
    "oito": "8",
}

PIECE_WORDS: dict[str, str] = {
    "cavalo": "N",
    "cavalinho": "N",
    "bispo": "B",
    "torre": "R",
    "dama": "Q",
    "rainha": "Q",
    "rei": "K",
    "peao": "",
}

CAPTURE_WORDS = {"toma", "captura", "capturar", "por", "come", "pega", "x"}

NOISE_WORDS = {
    "eu",
    "jogo",
    "jogar",
    "jogue",
    "lance",
    "move",
    "movimento",
    "faz",
    "faco",
    "vai",
    "pra",
    "para",
    "em",
    "no",
    "na",
    "casa",
    "o",
    "a",
    "os",
    "as",
    "de",
    "do",
    "da",
    "e",
    "xeque",
    "check",
    "mate",
    "xequemate",
    "agora",
    "aqui",
    "meu",
    "minha",
    "com",
    "depois",
    "promove",
    "promocao",
    "vira",
}

PIECE_EN_TO_PT = {
    "N": "C",
    "B": "B",
    "R": "T",
    "Q": "D",
    "K": "R",
}

_PUBAPI_CACHE: dict[str, tuple[float, object]] = {}
_PUBAPI_LOCK = threading.Lock()


def _normalize_ascii(text: str) -> str:
    """Converte texto para minúsculas sem acentos (ASCII)."""
    norm = unicodedata.normalize("NFKD", text or "")
    ascii_text = norm.encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"\s+", " ", ascii_text).strip()


def find_stockfish_path(base_dir: Optional[Path] = None) -> Optional[Path]:
    """Detecta automaticamente o executável do Stockfish sem baixar nem instalar nada."""
    root = Path(base_dir) if base_dir is not None else Path(__file__).resolve().parent

    env_path = os.getenv("STOCKFISH_PATH", "").strip()
    if env_path:
        p = Path(env_path)
        if p.is_file():
            return p

    preferred = root / "engine" / "stockfish.exe"
    if preferred.is_file():
        return preferred

    for folder in (root / "engine", root):
        if folder.is_dir():
            matches = sorted(folder.glob("stockfish*.exe"))
            if matches:
                return matches[0]

    for cmd_name in ("stockfish.exe", "stockfish"):
        found = shutil.which(cmd_name)
        if found:
            return Path(found)
    return None


def san_to_ptbr_banner(san: str) -> str:
    """Converte SAN (ex.: 'Nf6+', 'Qxh4#') para texto curto em PT-BR ASCII para matriz."""
    s = (san or "").strip()
    if not s:
        return ""
    if s.endswith("#"):
        return "MATE!"
    if s in ("O-O", "O-O+"):
        return "XEQUE!" if s.endswith("+") else "O-O"
    if s in ("O-O-O", "O-O-O+"):
        return "XEQUE!" if s.endswith("+") else "O-O-O"
    if s.endswith("+"):
        return "XEQUE!"
    if s[0] in PIECE_EN_TO_PT:
        s = PIECE_EN_TO_PT[s[0]] + s[1:]
    s = re.sub(r"[^A-Za-z0-9=+\-!#]", "", s).upper()
    return s[:16]


def render_board_ascii(board: chess.Board, flipped: bool = False) -> str:
    """Renderiza o tabuleiro de xadrez de forma compacta em ASCII para o terminal."""
    ranks = range(8) if flipped else range(7, -1, -1)
    files = range(7, -1, -1) if flipped else range(8)
    lines = ["  +-----------------+"]
    for r in ranks:
        row_chars = []
        for f in files:
            piece = board.piece_at(chess.square(f, r))
            row_chars.append(piece.symbol() if piece else ".")
        lines.append(f"{r + 1} | {' '.join(row_chars)} |")
    lines.append("  +-----------------+")
    file_labels = "h g f e d c b a" if flipped else "a b c d e f g h"
    lines.append(f"    {file_labels}")
    return "\n".join(lines)


def format_eval_score(score: Optional[chess.engine.PovScore]) -> str:
    """Formata a avaliação do Stockfish (perspectiva das Brancas) em peões ou mate (ex.: +1.2, M3)."""
    if score is None:
        return "N/D"
    white_score = score.white()
    if white_score.is_mate():
        mate = white_score.mate()
        if mate is None:
            return "M?"
        return f"M{mate}" if mate > 0 else f"-M{abs(mate)}"
    cp = white_score.score()
    if cp is None:
        return "N/D"
    return f"{cp / 100.0:+.1f}"


def _build_game_outcome_banner(board: chess.Board, last_san: str) -> str:
    """Gera o banner ideal para a matriz de LED conforme o estado do tabuleiro."""
    if board.is_checkmate():
        return "MATE!"
    if board.is_stalemate() or board.is_insufficient_material() or board.is_repetition() or board.is_fifty_moves():
        return "EMPATE!"
    if board.is_check():
        return "XEQUE!"
    return san_to_ptbr_banner(last_san)


def _format_outcome_text(board: chess.Board) -> Optional[str]:
    """Descreve o término da partida em português, ou None se ainda estiver em andamento."""
    if board.is_checkmate():
        winner = "Pretas" if board.turn == chess.WHITE else "Brancas"
        return f"Xeque-mate! Vitória das {winner}."
    if board.is_stalemate():
        return "Empate por afogamento."
    if board.is_insufficient_material():
        return "Empate por material insuficiente."
    if board.is_repetition(3):
        return "Empate por repetição."
    if board.is_fifty_moves():
        return "Empate pela regra dos 50 lances."
    if board.is_game_over():
        return "Partida encerrada."
    return None


def _fuse_spoken_squares(tokens: list[str]) -> list[str]:
    """Funde pares falados de letra+número antes de remover palavras de ruído (ex.: 'e quatro' -> 'e4')."""
    out: list[str] = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        # Já é uma casa compacta (ex.: 'e4', 'c4')
        if re.fullmatch(r"[a-h][1-8]", tok):
            out.append(tok)
            i += 1
            continue
        # Par 'letra falada' + 'número falado'
        if i + 1 < len(tokens) and tok in SPOKEN_FILES and tokens[i + 1] in SPOKEN_RANKS:
            out.append(SPOKEN_FILES[tok] + SPOKEN_RANKS[tokens[i + 1]])
            i += 2
            continue
        # Forma colada com letra falada (ex.: 'efe3', 'ce4', 'de4', 'ge1', 'aga5')
        matched_fused = False
        for spoken_f, real_f in SPOKEN_FILES.items():
            if len(spoken_f) > 1 and tok.startswith(spoken_f):
                rest = tok[len(spoken_f) :]
                if rest in SPOKEN_RANKS:
                    out.append(real_f + SPOKEN_RANKS[rest])
                    matched_fused = True
                    break
        if matched_fused:
            i += 1
            continue
        out.append(tok)
        i += 1
    return out


def parse_ptbr_move(raw_text: str, board: chess.Board) -> tuple[Optional[chess.Move], Optional[str]]:
    """Converte um lance em PT-BR, SAN ou UCI para um chess.Move legal no tabuleiro atual."""
    text = (raw_text or "").strip()
    if not text:
        return None, "Nenhum lance informado."

    # 1. Tentativa direta em SAN exato
    san_candidate = text.rstrip("!?.,;").strip()
    try:
        return board.parse_san(san_candidate), None
    except ValueError:
        pass

    # 2. Tentativa direta em UCI exato (ex.: e2e4, g1f3, e7e8q)
    uci_candidate = re.sub(r"\s+", "", san_candidate).lower()
    if re.fullmatch(r"[a-h][1-8][a-h][1-8][qrbn]?", uci_candidate):
        try:
            mv = chess.Move.from_uci(uci_candidate)
            if mv in board.legal_moves:
                return mv, None
            return None, f"Lance ilegal na posição atual: {uci_candidate}."
        except ValueError:
            pass

    norm = _normalize_ascii(text)
    norm = re.sub(r"[^a-z0-9\-\s]", " ", norm)
    norm = re.sub(r"\s+", " ", norm).strip()
    if not norm:
        return None, "Não entendi o lance."

    # 3. Roques em PT-BR ou notação com zeros/letras
    if re.search(r"\broque\s+(?:grande|longo)\b", norm) or re.fullmatch(r"[o0]\s*-\s*[o0]\s*-\s*[o0]", norm):
        try:
            return board.parse_san("O-O-O"), None
        except ValueError:
            return None, "Roque grande não é legal nesta posição."
    if re.search(r"\broque\s+(?:curto|pequeno)\b", norm) or re.fullmatch(r"[o0]\s*-\s*[o0]", norm):
        try:
            return board.parse_san("O-O"), None
        except ValueError:
            return None, "Roque curto não é legal nesta posição."

    # 4. Tokenização + fusão de casas faladas ANTES de remover palavras de ruído
    raw_tokens = norm.split()
    tokens = _fuse_spoken_squares(raw_tokens)

    piece_letter: Optional[str] = None
    is_capture = False
    squares: list[str] = []
    promo_piece: Optional[str] = None
    saw_piece_word = False

    # Caso "e toma d5" ou "d4 x e5" ou "c por d4": guarda arquivo isolado antes de captura
    origin_file_hint: Optional[str] = None

    for idx, tok in enumerate(tokens):
        if re.fullmatch(r"[a-h][1-8]", tok):
            squares.append(tok)
            continue
        if tok in CAPTURE_WORDS:
            is_capture = True
            if idx > 0 and tokens[idx - 1] in SPOKEN_FILES and piece_letter is None:
                origin_file_hint = SPOKEN_FILES[tokens[idx - 1]]
            continue
        if tok in PIECE_WORDS:
            mapped = PIECE_WORDS[tok]
            if len(squares) >= 1 and mapped in ("Q", "R", "B", "N"):
                # Promoção após a casa de destino (ex.: "e8 dama")
                promo_piece = mapped
            elif not saw_piece_word:
                piece_letter = mapped
                saw_piece_word = True
            continue
        if tok in NOISE_WORDS:
            continue
        # Letra isolada de coluna (para desambiguação tipo "cavalo b d2" ou "e toma d5")
        if tok in SPOKEN_FILES and len(squares) == 0:
            origin_file_hint = SPOKEN_FILES[tok]
            continue

    if not squares:
        return None, f"Não consegui identificar a casa de destino em '{text}'."

    # Caso duas casas: origem -> destino (ex.: "e2 e4")
    if len(squares) >= 2:
        from_sq = chess.parse_square(squares[0])
        to_sq = chess.parse_square(squares[1])
        promo_type = (
            {"Q": chess.QUEEN, "R": chess.ROOK, "B": chess.BISHOP, "N": chess.KNIGHT}.get(promo_piece)
            if promo_piece
            else None
        )
        matches = [
            mv
            for mv in board.legal_moves
            if mv.from_square == from_sq
            and mv.to_square == to_sq
            and (promo_type is None or mv.promotion == promo_type)
        ]
        if len(matches) == 1:
            return matches[0], None
        if len(matches) > 1:
            return None, f"Lance ambíguo de {squares[0]} para {squares[1]}. Especifique a peça de promoção."
        return None, f"Lance ilegal: {squares[0]} para {squares[1]}."

    dest_str = squares[0]
    dest_sq = chess.parse_square(dest_str)

    # Tentativa via construção SAN direta
    if piece_letter is not None:
        san_try = f"{piece_letter}{origin_file_hint or ''}{'x' if is_capture else ''}{dest_str}"
        if promo_piece:
            san_try += f"={promo_piece}"
        try:
            return board.parse_san(san_try), None
        except ValueError:
            pass
    else:
        san_try = f"{origin_file_hint or ''}{'x' if is_capture else ''}{dest_str}"
        if promo_piece:
            san_try += f"={promo_piece}"
        try:
            return board.parse_san(san_try), None
        except ValueError:
            pass

    # Fallback semântico contra legal_moves (aceita omissão de "toma" ou excesso de ruído)
    target_piece_type = {
        "": chess.PAWN,
        "N": chess.KNIGHT,
        "B": chess.BISHOP,
        "R": chess.ROOK,
        "Q": chess.QUEEN,
        "K": chess.KING,
    }.get(piece_letter if piece_letter is not None else "")

    promo_type = (
        {"Q": chess.QUEEN, "R": chess.ROOK, "B": chess.BISHOP, "N": chess.KNIGHT}.get(promo_piece)
        if promo_piece
        else None
    )

    candidates: list[chess.Move] = []
    for mv in board.legal_moves:
        if mv.to_square != dest_sq:
            continue
        p = board.piece_at(mv.from_square)
        if p is None:
            continue
        if p.piece_type != target_piece_type:
            continue
        if origin_file_hint and chess.square_name(mv.from_square)[0] != origin_file_hint:
            continue
        if promo_type is not None and mv.promotion != promo_type:
            continue
        if is_capture and not board.is_capture(mv):
            continue
        candidates.append(mv)

    # Se o usuário não mencionou peça e não achou peão, não força peça aleatória para evitar falso positivo
    if len(candidates) == 1:
        return candidates[0], None
    if len(candidates) > 1:
        opts = ", ".join(board.san(m) for m in candidates[:5])
        return None, f"Lance ambíguo para {dest_str}. Opções legais: {opts}."

    return None, f"Lance ilegal ou não encontrado nesta posição: '{text}'."


def _pubapi_get_json(url: str) -> dict:
    """Faz GET na Chess.com PubAPI com User-Agent customizado, timeout curto e cache em memória."""
    now = time.monotonic()
    with _PUBAPI_LOCK:
        cached = _PUBAPI_CACHE.get(url)
        if cached and (now - cached[0]) < CHESSCOM_CACHE_TTL_SECONDS:
            return cached[1]  # type: ignore[return-value]

    resp = requests.get(
        url,
        headers={"User-Agent": CHESSCOM_USER_AGENT},
        timeout=CHESSCOM_TIMEOUT_SECONDS,
    )
    if resp.status_code == 404:
        raise FileNotFoundError("Usuário não encontrado no Chess.com.")
    if resp.status_code == 429:
        raise RuntimeError("Limite temporário da API do Chess.com atingido. Tente em instantes.")
    resp.raise_for_status()
    data = resp.json()

    with _PUBAPI_LOCK:
        _PUBAPI_CACHE[url] = (now, data)
    return data


def _extract_rating(stats: dict, key: str) -> Optional[int]:
    section = stats.get(key)
    if isinstance(section, dict):
        last = section.get("last")
        if isinstance(last, dict) and isinstance(last.get("rating"), (int, float)):
            return int(last["rating"])
    return None


def fetch_chesscom_stats(usuario: str) -> str:
    """Consulta os ratings principais de um jogador na Chess.com PubAPI (sem chave)."""
    user = re.sub(r"[^a-zA-Z0-9_\-]", "", (usuario or "").strip()).lower()
    if not user:
        return "Nome de usuário inválido para o Chess.com."

    url = f"https://api.chess.com/pub/player/{user}/stats"
    try:
        stats = _pubapi_get_json(url)
    except FileNotFoundError as exc:
        return str(exc)
    except requests.Timeout:
        return f"Tempo esgotado ao consultar o Chess.com para '{user}'."
    except Exception as exc:
        return f"Não consegui consultar o Chess.com agora ({exc})."

    parts = []
    for key, label in (
        ("chess_rapid", "Rápidas"),
        ("chess_blitz", "Blitz"),
        ("chess_bullet", "Bullet"),
        ("chess_daily", "Diário"),
    ):
        rating = _extract_rating(stats, key)
        if rating is not None:
            parts.append(f"{label} {rating}")

    if not parts:
        return f"Usuário {user} encontrado, mas sem ratings publicados nas modalidades principais."
    return f"Stats de {user} no Chess.com: {', '.join(parts)}."


def fetch_chesscom_last_game(usuario: str) -> str:
    """Consulta a última partida jogada por um usuário no Chess.com e resume o PGN."""
    user = re.sub(r"[^a-zA-Z0-9_\-]", "", (usuario or "").strip()).lower()
    if not user:
        return "Nome de usuário inválido para o Chess.com."

    archives_url = f"https://api.chess.com/pub/player/{user}/games/archives"
    try:
        arch_data = _pubapi_get_json(archives_url)
        archives = arch_data.get("archives") or []
        if not archives:
            return f"Nenhuma partida recente encontrada para '{user}'."
        last_archive_url = str(archives[-1])
        month_data = _pubapi_get_json(last_archive_url)
        games = month_data.get("games") or []
        if not games:
            return f"Nenhuma partida encontrada no último arquivo de '{user}'."
        last_game = games[-1]
    except FileNotFoundError as exc:
        return str(exc)
    except requests.Timeout:
        return f"Tempo esgotado ao consultar as partidas de '{user}' no Chess.com."
    except Exception as exc:
        return f"Não consegui consultar a última partida no Chess.com ({exc})."

    white_info = last_game.get("white") or {}
    black_info = last_game.get("black") or {}
    white_name = str(white_info.get("username", "Brancas"))
    black_name = str(black_info.get("username", "Pretas"))
    white_res = str(white_info.get("result", ""))
    black_res = str(black_info.get("result", ""))
    time_class = str(last_game.get("time_class", "desconhecido"))
    pgn_text = str(last_game.get("pgn") or "")

    opening_name = ""
    move_count = 0
    final_fen = ""
    if pgn_text:
        try:
            game = chess.pgn.read_game(io.StringIO(pgn_text))
            if game is not None:
                eco_url = game.headers.get("ECOUrl", "")
                if eco_url:
                    opening_name = eco_url.rstrip("/").split("/")[-1].replace("-", " ")
                board = game.board()
                for mv in game.mainline_moves():
                    board.push(mv)
                    move_count += 1
                final_fen = board.fen()
        except Exception:
            pass

    if white_res == "win":
        outcome = f"vitória de {white_name}"
    elif black_res == "win":
        outcome = f"vitória de {black_name}"
    else:
        outcome = f"empate ou resultado {white_res}/{black_res}"

    full_moves = (move_count + 1) // 2
    details = [f"Última partida de {user} ({time_class}): {white_name} vs {black_name}, {outcome}."]
    if opening_name:
        details.append(f"Abertura: {opening_name}.")
    if full_moves:
        details.append(f"Total: {full_moves} lances.")
    if final_fen:
        details.append(f"FEN final: {final_fen}")
    return " ".join(details)


class ChessManager:
    """Gerencia tabuleiro python-chess e Stockfish sob demanda (lazy loading)."""

    def __init__(self, base_dir: Optional[Path] = None) -> None:
        self._lock = threading.RLock()
        self.engine_path: Optional[Path] = find_stockfish_path(base_dir)
        self._engine: Optional[chess.engine.SimpleEngine] = None
        self.board: chess.Board = chess.Board()
        self.user_color: chess.Color = chess.WHITE
        self.difficulty: str = "medio"
        self.active_game: bool = False
        self.last_banner: Optional[str] = None

    def engine_available(self) -> bool:
        return self.engine_path is not None and self.engine_path.is_file()

    def is_engine_running(self) -> bool:
        with self._lock:
            return self._engine is not None

    def _apply_difficulty_options(self, engine: chess.engine.SimpleEngine) -> None:
        preset = DIFFICULTY_PRESETS.get(self.difficulty, DIFFICULTY_PRESETS["medio"])
        opts = engine.options
        config: dict[str, object] = {}

        if "Threads" in opts:
            config["Threads"] = ENGINE_THREADS
        if "Hash" in opts:
            max_hash = opts["Hash"].max or ENGINE_HASH_MB
            config["Hash"] = min(ENGINE_HASH_MB, max_hash)

        limit_strength = bool(preset["limit_strength"])
        elo = preset["elo"]
        skill = int(preset["skill"])

        if limit_strength and "UCI_LimitStrength" in opts and "UCI_Elo" in opts and elo is not None:
            min_elo = opts["UCI_Elo"].min or 1320
            max_elo = opts["UCI_Elo"].max or 3190
            config["UCI_LimitStrength"] = True
            config["UCI_Elo"] = max(min_elo, min(max_elo, int(elo)))
        else:
            if "UCI_LimitStrength" in opts:
                config["UCI_LimitStrength"] = False
            if "Skill Level" in opts:
                min_skill = opts["Skill Level"].min or 0
                max_skill = opts["Skill Level"].max or 20
                config["Skill Level"] = max(min_skill, min(max_skill, skill))

        if config:
            engine.configure(config)

    def _ensure_engine(self) -> Optional[chess.engine.SimpleEngine]:
        with self._lock:
            if self._engine is not None:
                return self._engine
            if not self.engine_available():
                return None
            try:
                engine = chess.engine.SimpleEngine.popen_uci(str(self.engine_path))
                self._apply_difficulty_options(engine)
                self._engine = engine
                return engine
            except Exception as exc:
                print(f"[Xadrez] Falha ao iniciar Stockfish: {exc}")
                return None

    def close_engine(self) -> None:
        """Encerra o processo Stockfish com segurança sem deixar processos zumbis."""
        with self._lock:
            engine = self._engine
            self._engine = None
        if engine is not None:
            try:
                engine.quit()
            except Exception:
                try:
                    engine.close()
                except Exception:
                    pass

    def set_difficulty(self, level: str) -> str:
        key = _normalize_ascii(level).replace(" ", "")
        aliases = {
            "facil": "facil",
            "easy": "facil",
            "medio": "medio",
            "medium": "medio",
            "normal": "medio",
            "dificil": "dificil",
            "hard": "dificil",
            "maximo": "maximo",
            "max": "maximo",
            "forte": "maximo",
            "full": "maximo",
        }
        canonical = aliases.get(key)
        if canonical is None:
            return "Nível inválido. Use: facil, medio, dificil ou maximo."

        with self._lock:
            self.difficulty = canonical
            if self._engine is not None:
                try:
                    self._apply_difficulty_options(self._engine)
                except Exception:
                    pass
        return f"Dificuldade ajustada para {DIFFICULTY_PRESETS[canonical]['label']}."

    def _engine_play(self) -> tuple[Optional[chess.Move], str]:
        engine = self._ensure_engine()
        if engine is None:
            return None, "N/D"
        try:
            res = engine.play(self.board, chess.engine.Limit(time=ENGINE_MOVE_TIME_SECONDS))
            info = engine.analyse(self.board, chess.engine.Limit(time=0.05))
            return res.move, format_eval_score(info.get("score"))
        except Exception:
            self.close_engine()
            return None, "N/D"

    def _engine_analyse_board(self, board: chess.Board, time_limit: float = ENGINE_MOVE_TIME_SECONDS) -> tuple[Optional[chess.Move], str]:
        engine = self._ensure_engine()
        if engine is None:
            return None, "N/D"
        try:
            info = engine.analyse(board, chess.engine.Limit(time=time_limit))
            pv = info.get("pv") or []
            best_move = pv[0] if pv else None
            return best_move, format_eval_score(info.get("score"))
        except Exception:
            self.close_engine()
            return None, "N/D"

    def new_game(self, color: str = "brancas") -> dict[str, object]:
        col_norm = _normalize_ascii(color)
        is_black = col_norm in ("pretas", "preto", "negras", "black", "b", "p")
        with self._lock:
            self.board = chess.Board()
            self.user_color = chess.BLACK if is_black else chess.WHITE
            self.active_game = True
            self.last_banner = "XADREZ"

            engine_san = None
            eval_str = "0.0"
            if self.user_color == chess.BLACK:
                mv, eval_str = self._engine_play()
                if mv is not None and mv in self.board.legal_moves:
                    engine_san = self.board.san(mv)
                    self.board.push(mv)
                    self.last_banner = _build_game_outcome_banner(self.board, f"1.{engine_san}")

            board_ascii = render_board_ascii(self.board, flipped=(self.user_color == chess.BLACK))

        if self.user_color == chess.BLACK:
            if engine_san:
                msg = f"Partida nova! Você joga de Pretas. Eu abri com {engine_san}. Avaliação {eval_str}."
            else:
                msg = "Partida nova de Pretas iniciada (Stockfish indisponível no momento)."
        else:
            msg = f"Partida nova! Você joga de Brancas (nível {self.difficulty}). Pode mandar seu primeiro lance."

        return {
            "ok": True,
            "message": msg,
            "board_ascii": board_ascii,
            "banner": self.last_banner,
            "eval": eval_str,
        }

    def play_user_move(self, lance: str) -> dict[str, object]:
        with self._lock:
            if not self.active_game:
                self.board = chess.Board()
                self.user_color = chess.WHITE
                self.active_game = True

            if self.board.is_game_over():
                return {
                    "ok": False,
                    "message": _format_outcome_text(self.board) or "A partida já terminou.",
                    "board_ascii": render_board_ascii(self.board, flipped=(self.user_color == chess.BLACK)),
                    "banner": _build_game_outcome_banner(self.board, ""),
                    "eval": "N/D",
                    "is_check": False,
                }

            move, err = parse_ptbr_move(lance, self.board)
            if move is None:
                return {
                    "ok": False,
                    "message": err or "Lance inválido.",
                    "board_ascii": render_board_ascii(self.board, flipped=(self.user_color == chess.BLACK)),
                    "banner": None,
                    "eval": "N/D",
                    "is_check": False,
                }

            move_num = self.board.fullmove_number
            user_san = self.board.san(move)
            self.board.push(move)

            outcome = _format_outcome_text(self.board)
            if outcome:
                self.active_game = False
                banner = _build_game_outcome_banner(self.board, user_san)
                self.last_banner = banner
                return {
                    "ok": True,
                    "message": f"Você jogou {user_san}. {outcome}",
                    "board_ascii": render_board_ascii(self.board, flipped=(self.user_color == chess.BLACK)),
                    "banner": banner,
                    "eval": "FIM",
                    "game_over": True,
                    "is_check": False,
                }

            # Resposta do Stockfish
            engine_san = None
            eval_str = "N/D"
            if self.engine_available():
                mv, eval_str = self._engine_play()
                if mv is not None and mv in self.board.legal_moves:
                    engine_san = self.board.san(mv)
                    self.board.push(mv)

            outcome_after = _format_outcome_text(self.board)
            is_check_only = bool(self.board.is_check() and not self.board.is_checkmate())
            if outcome_after:
                self.active_game = False
                banner = _build_game_outcome_banner(self.board, engine_san or user_san)
                self.last_banner = banner
                msg = f"Você jogou {user_san}. Eu respondi {engine_san}. {outcome_after}"
            elif engine_san:
                if is_check_only:
                    banner = None
                    self.last_banner = "XEQUE!"
                else:
                    pair_banner = f"{move_num}.{san_to_ptbr_banner(user_san)} {san_to_ptbr_banner(engine_san)}"
                    banner = _build_game_outcome_banner(self.board, pair_banner)
                    if banner not in ("XEQUE!", "MATE!", "EMPATE!"):
                        banner = pair_banner[:16]
                    self.last_banner = banner
                check_note = " Xeque!" if is_check_only else ""
                msg = f"Você jogou {user_san}. Eu respondi {engine_san}.{check_note} Avaliação {eval_str}."
            else:
                if is_check_only:
                    banner = None
                    self.last_banner = "XEQUE!"
                else:
                    banner = _build_game_outcome_banner(self.board, user_san)
                    self.last_banner = banner
                msg = f"Você jogou {user_san}. (Motor Stockfish indisponível para responder.)"

            return {
                "ok": True,
                "message": msg,
                "board_ascii": render_board_ascii(self.board, flipped=(self.user_color == chess.BLACK)),
                "banner": banner,
                "eval": eval_str,
                "game_over": bool(outcome_after),
                "is_check": is_check_only,
            }

    def undo_move(self) -> str:
        with self._lock:
            if not self.board.move_stack:
                return "Não há lances para desfazer."
            # Se for a vez do usuário e houver 2 lances, desfaz o par (resposta do motor + lance do usuário)
            if self.board.turn == self.user_color and len(self.board.move_stack) >= 2:
                self.board.pop()
                self.board.pop()
            else:
                self.board.pop()
            self.active_game = True
            return "Último lance desfeito. Sua vez novamente."

    def get_hint(self) -> str:
        with self._lock:
            if self.board.is_game_over():
                return _format_outcome_text(self.board) or "A partida já terminou."
            mv, eval_str = self._engine_analyse_board(self.board)
            if mv is None:
                return "Stockfish indisponível para gerar dica agora."
            san = self.board.san(mv)
            return f"Dica: {san}. Avaliação atual {eval_str}."

    def analyze_fen(self, fen: str) -> str:
        raw_fen = (fen or "").strip()
        if not raw_fen:
            return "Informe uma string FEN válida."
        try:
            temp_board = chess.Board(raw_fen)
        except ValueError as exc:
            return f"FEN inválido: {exc}"
        if temp_board.is_game_over():
            return f"Posição final: {_format_outcome_text(temp_board)}"
        mv, eval_str = self._engine_analyse_board(temp_board)
        if mv is None:
            return "FEN válido, mas Stockfish indisponível para analisar."
        san = temp_board.san(mv)
        turn_label = "Brancas" if temp_board.turn == chess.WHITE else "Pretas"
        return f"Melhor lance para {turn_label}: {san}. Avaliação {eval_str}."

    def load_fen(self, fen: str) -> tuple[bool, str]:
        raw_fen = (fen or "").strip()
        try:
            new_board = chess.Board(raw_fen)
        except ValueError as exc:
            return False, f"FEN inválido: {exc}"
        with self._lock:
            self.board = new_board
            self.active_game = not new_board.is_game_over()
            self.user_color = new_board.turn
        return True, f"FEN carregado. Vez das {'Brancas' if new_board.turn == chess.WHITE else 'Pretas'}."

    def export_pgn(self) -> str:
        with self._lock:
            game = chess.pgn.Game.from_board(self.board)
            game.headers["Event"] = "OpenUltron Rogerinho"
            game.headers["White"] = "Jogador" if self.user_color == chess.WHITE else "Rogerinho"
            game.headers["Black"] = "Rogerinho" if self.user_color == chess.WHITE else "Jogador"
            return str(game)

    def resign(self) -> str:
        with self._lock:
            if not self.active_game:
                return "Não há partida em andamento."
            self.active_game = False
            self.last_banner = "FIM"
        return "Partida encerrada por desistência. Quando quiser, começamos outra!"

    def status_summary(self) -> str:
        with self._lock:
            turn = "Brancas" if self.board.turn == chess.WHITE else "Pretas"
            estado = "em andamento" if self.active_game else "sem partida ativa"
            lances = self.board.fullmove_number
            motor = str(self.engine_path.name) if self.engine_available() else "não encontrado"
            running = "aberto" if self._engine is not None else "fechado (lazy)"
        return (
            f"Partida: {estado} | Vez: {turn} | Lance: {lances} | "
            f"Nível: {self.difficulty} | Motor: {motor} ({running})."
        )
