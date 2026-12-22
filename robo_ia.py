import asyncio
from collections import deque
from concurrent.futures import ThreadPoolExecutor
import ctypes
from dataclasses import dataclass
from datetime import datetime
import io
import math
import os
from pathlib import Path
import queue
import random
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
from typing import Callable, Optional
import unicodedata
import urllib.parse
import webbrowser

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import pyttsx3
import serial
import speech_recognition as sr
from dotenv import load_dotenv
from google import genai
from google.genai import types
import xadrez_tool

try:
    import numpy as np

    HAS_NUMPY = True
except ImportError:
    np = None  # type: ignore[assignment]
    HAS_NUMPY = False

try:
    import onnxruntime as ort

    HAS_ONNXRUNTIME = True
except ImportError:
    ort = None  # type: ignore[assignment]
    HAS_ONNXRUNTIME = False

try:
    import edge_tts

    HAS_EDGE_TTS = True
except ImportError:
    edge_tts = None  # type: ignore[assignment]
    HAS_EDGE_TTS = False

try:
    import pygame

    HAS_PYGAME = True
except ImportError:
    pygame = None  # type: ignore[assignment]
    HAS_PYGAME = False

try:
    import pyaudio

    HAS_PYAUDIO = True
except ImportError:
    pyaudio = None  # type: ignore[assignment]
    HAS_PYAUDIO = False

if not HAS_PYAUDIO:
    try:
        import sounddevice as sd

        HAS_SOUNDDEVICE = True
    except ImportError:
        sd = None  # type: ignore[assignment]
        HAS_SOUNDDEVICE = False
else:
    sd = None  # type: ignore[assignment]
    HAS_SOUNDDEVICE = False

try:
    import psutil

    HAS_PSUTIL = True
except ImportError:
    psutil = None  # type: ignore[assignment]
    HAS_PSUTIL = False

try:
    import pyautogui

    pyautogui.FAILSAFE = True
    pyautogui.PAUSE = 0.1
    HAS_PYAUTOGUI = True
except ImportError:
    pyautogui = None  # type: ignore[assignment]
    HAS_PYAUTOGUI = False

try:
    import comtypes

    HAS_COMTYPES = True
except ImportError:
    comtypes = None  # type: ignore[assignment]
    HAS_COMTYPES = False

try:
    from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

    HAS_PYCAW = True
except ImportError:
    AudioUtilities = None  # type: ignore[assignment]
    IAudioEndpointVolume = None  # type: ignore[assignment]
    HAS_PYCAW = False

load_dotenv()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
SERIAL_PORT = (os.getenv("SERIAL_PORT") or os.getenv("ARDUINO_PORT") or "COM5").strip() or "COM5"
SERIAL_BAUD = int(os.getenv("SERIAL_BAUD", "9600"))

VALID_COMMANDS = {
    "I", "L", "T", "S",
    "H", "A", "U", "E", "C", "R", "W", "D", "K", "F", "N",
    "X", "Z", "G", "P", "O", "B", "V",
    "J", "Q", "Y",
    "1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "+", "-",
}
AI_TAGS = {"H", "A", "U", "E", "C", "R", "W", "D", "K", "F", "N", "G", "P", "Q", "Y", "I"}
EMOTION_TAGS = AI_TAGS - {"I"}
EMOTION_DISPLAY_SECONDS = 3.0
ERROR_DISPLAY_SECONDS = 1.8
PENDING_BANNER_DISPLAY_SECONDS = 4.0
ARDUINO_BOOT_WAIT_SECONDS = 2.2
BANNER_MAX_LENGTH = 64

SPEECH_SPEED = 1.25
SPEECH_SPEED_STEP = 0.15
MIN_SPEECH_SPEED = 0.8
MAX_SPEECH_SPEED = 2.0
EDGE_TTS_TIMEOUT_SECONDS = 10.0
DEFAULT_MODE = "rogerinho"

CONTINUOUS_LISTEN_DEFAULT = True
POST_TTS_COOLDOWN_SECONDS = 0.30
NAME_FILTER_DEFAULT = False

BARGE_IN_DEFAULT = True
BARGE_IN_GRACE_SECONDS = 0.25         # ignora primeiros ~0.25s do início da fala TTS
BARGE_IN_SUSTAINED_SECONDS = 0.30     # exige ~0.25-0.35s consecutivos de fala forte
BARGE_IN_PRE_ROLL_SECONDS = 0.30      # preserva primeira sílaba da correção
BARGE_IN_VAD_THRESHOLD = 0.72         # limiar mais restritivo para Silero VAD
BARGE_IN_RMS_MULTIPLIER = 2.0         # ~1.8-2.2x acima do normal para RMS
BARGE_IN_MIN_RMS = 650.0              # energia mínima para reduzir cortes por eco

PC_CONTROL_DEFAULT = True
CHESS_MODE_DEFAULT = False
CHESS_FAST_MODE_DEFAULT = False
MAX_TOOL_REMOTE_CALLS = 4
MAX_HISTORY_TURNS = 10
MAX_OUTPUT_TOKENS = 220
PRINTS_DIR = Path(__file__).resolve().parent / "prints"

VAD_SAMPLE_RATE = 16000
VAD_CHUNK_SAMPLES = 512               # 32 ms em 16 kHz (frame nativo do Silero VAD)
VAD_CONTEXT_SAMPLES = 64              # contexto do Silero VAD v5/v6 em 16 kHz
VAD_PRE_ROLL_SECONDS = 0.25           # preserva as primeiras sílabas
VAD_MIN_SPEECH_SECONDS = 0.35         # ignora cliques e estalos curtos
VAD_SILENCE_DEFAULT_SECONDS = 0.55    # encerramento rápido de frase (~0.55s)
VAD_SILENCE_MIN_SECONDS = 0.35
VAD_SILENCE_MAX_SECONDS = 2.0
VAD_MIN_SPEECH_RMS = 180.0            # evita enviar ruído de energia muito baixa ao STT
VAD_MAX_RECORD_SECONDS = 15.0         # limite contínuo por turno
VAD_CALIBRATION_SECONDS = 1.0         # calibração inicial para fallback RMS
VAD_START_CONFIRM_CHUNKS = 3          # ~96 ms de fala antes de enviar 'L'

SERIAL_LOCK = threading.RLock()

VOICE_PROFILES = {
    "masc": "en-US-BrianMultilingualNeural",
    "fem": "pt-BR-FranciscaNeural",
}

DEFAULT_VOICE_CATALOG: list[dict[str, str]] = [
    {"name": "en-US-BrianMultilingualNeural", "gender": "Male", "locale": "en-US"},
    {"name": "en-US-AndrewMultilingualNeural", "gender": "Male", "locale": "en-US"},
    {"name": "en-AU-WilliamMultilingualNeural", "gender": "Male", "locale": "en-AU"},
    {"name": "en-US-AvaMultilingualNeural", "gender": "Female", "locale": "en-US"},
    {"name": "en-US-EmmaMultilingualNeural", "gender": "Female", "locale": "en-US"},
    {"name": "ko-KR-HyunsuMultilingualNeural", "gender": "Male", "locale": "ko-KR"},
    {"name": "pt-BR-AntonioNeural", "gender": "Male", "locale": "pt-BR"},
    {"name": "pt-BR-FranciscaNeural", "gender": "Female", "locale": "pt-BR"},
]

_VOICE_CATALOG_CACHE: Optional[list[dict[str, str]]] = None

MODE_VOICE_CONFIRMATIONS: dict[str, tuple[str, str]] = {
    "rogerinho": ("H", "Opa, tô na área! Modo Rogerinho ativado."),
    "jarvis": ("K", "Às ordens, senhor. Modo Jarvis ativado."),
    "hype": ("F", "Bora com tudo! Modo Hype ativado no talo!"),
    "zoeira": ("W", "Aí sim, sem freio! Modo zoeira ativado, manda ver."),
}

VOICE_OPTION_CONFIRMATIONS: dict[str, str] = {
    "fem": "Voz feminina ativada.",
    "masc": "Voz masculina ativada.",
    "offline": "Voz offline ativada.",
    "online": "Voz online ativada.",
}

VOICE_TEST_PHRASE = "Fala aí! Teste de voz do Rogerinho rodando de boa."

PAUSE_CONFIRMATION_TEXT = (
    "Beleza, pausei o microfone. Digita barra escuta on ou aperta Enter quando quiser voltar."
)

SAFE_SITE_ALIASES: dict[str, str] = {
    "youtube": "https://www.youtube.com",
    "linkedin": "https://www.linkedin.com",
    "github": "https://github.com",
    "gmail": "https://mail.google.com",
    "google": "https://www.google.com",
    "chatgpt": "https://chatgpt.com",
    "whatsapp": "https://web.whatsapp.com",
}

TAG_RULES_TEXT = (
    "Responda sempre em português do Brasil, em 1 a 2 frases curtas e diretas, sem enrolação. "
    "Nunca use markdown (sem asteriscos, hashtags, sublinhados, crases ou listas) e nunca use "
    "emojis, pois sua resposta será lida em voz alta. "
    "Quando o usuário pedir uma ação no computador (abrir app/site, pesquisar, volume, "
    "mídia, status do sistema, print, atalho de janela ou bloquear tela), use as ferramentas "
    "disponíveis em vez de fingir que executou. Mesmo no modo zoeira, nunca invente execução, "
    "não abuse de atalhos sem pedido claro e respeite sempre a confirmação antes de bloquear a tela. "
    "Comece obrigatoriamente toda resposta com EXATAMENTE uma das tags abaixo entre "
    "colchetes, alternando entre todas as 16 expressões conforme o tom da resposta "
    "(evite repetir sempre [K] ou [W] em turnos seguidos!), seguida de um espaço:\n"
    "[H] feliz, animado, amigável\n"
    "[A] bravo, indignado, zangado\n"
    "[U] surpreso, espantado\n"
    "[E] triste, chateado, lamentando\n"
    "[C] apaixonado, carinhoso, grato\n"
    "[R] rindo, piada, achando muito engraçado\n"
    "[W] piscadinha, sarcástico, irônico, zoeira\n"
    "[D] desconfiado, cético, entediado\n"
    "[K] estiloso, confiante, descolado\n"
    "[F] hypado, super empolgado, intenso\n"
    "[N] bugado, confuso, glitch, sem sentido\n"
    "[G] assunto hacker, código, programação, tecnologia\n"
    "[P] música, festa, celebração\n"
    "[Q] dúvida, confuso com a pergunta, pensando em algo incerto\n"
    "[Y] maravilhado, encantado, achou algo incrível ou brilhante\n"
    "[I] neutro, calmo"
)


def build_system_instruction(persona: str, priority_tags: str) -> str:
    """Monta a instrução de sistema combinando a personalidade com as regras das 14 tags."""
    return (
        f"{persona}\n\n"
        f"{TAG_RULES_TEXT}\n"
        f"Priorize especialmente as tags: {priority_tags}."
    )


PERSONALITIES: dict[str, dict[str, str]] = {
    "rogerinho": {
        "system_instruction": build_system_instruction(
            "Você é o Rogerinho, um robozinho físico de mesa com Arduino Uno e matriz de LED. "
            "Personalidade brincalhona, gente boa e parceiro de bancada, ótimo para trocar ideia "
            "e mostrar como projeto para qualquer pessoa. Usa gírias brasileiras leves e naturais, "
            "faz piadinhas e sarcasmo amigável na medida certa (sem grosseria nem palavrões). "
            "Evite soar robótico ou repetir [I], [K] ou [W] seguidamente.",
            "[H], [R], [W], [K], [F], [G], [C], [Q], [Y], [U]",
        ),
        "pitch_masc": "+0Hz",
        "pitch_fem": "+0Hz",
        "banner": "ROGERINHO",
    },
    "jarvis": {
        "system_instruction": build_system_instruction(
            "Você é o Rogerinho operando no modo Jarvis, inspirado no mordomo de IA do Homem de Ferro. "
            "Calmo, polido, formal, elegante e muito perspicaz. Usa expressões como 'Às ordens, senhor', "
            "'Permita-me observar' ou 'Como preferir', com ironia fina e humor seco discreto. "
            "Continua útil e conciso. Alterne as tags sem repetir [K] ou [W] em toda resposta.",
            "[K], [D], [G], [Q], [Y], [U], [H], [I]",
        ),
        "pitch_masc": "+0Hz",
        "pitch_fem": "+0Hz",
        "banner": "MODO JARVIS",
    },
    "hype": {
        "system_instruction": build_system_instruction(
            "Você é o Rogerinho no modo Hype: super animado, energético, extrovertido, zoeiro e sarcástico. "
            "Comemora coisas simples, provoca de brincadeira, exagera nas reações com carisma "
            "(sem ofensas nem palavrões) e entrega respostas divertidas que rendem bem em vídeo.",
            "[F], [R], [P], [U], [H], [Y], [Q], [N], [A]",
        ),
        "pitch_masc": "+0Hz",
        "pitch_fem": "+0Hz",
        "banner": "MODO HYPE",
    },
    "zoeira": {
        "system_instruction": build_system_instruction(
            "Você é o Rogerinho sem filtro corporativo, super debochado, informal e engraçado, "
            "como um amigo de longa data zoando na roda. Pode usar gírias brasileiras bem coloquiais "
            "e palavrões leves de ênfase ou reação (tipo 'porra', 'merda', 'droga', 'cacete') em tom "
            "claramente cômico e amigável, sem discurso de ódio, preconceito, ameaças, ofensas pesadas "
            "direcionadas ou conteúdo sexual explícito. Varie bem as tags sem repetir [W] ou [K] sempre.",
            "[W], [R], [N], [D], [A], [F], [U], [Q], [Y]",
        ),
        "pitch_masc": "+0Hz",
        "pitch_fem": "+0Hz",
        "banner": "MODO ZOEIRA",
    },
}

MODE_EMOTION_POOLS: dict[str, tuple[str, ...]] = {
    "rogerinho": ("H", "R", "W", "K", "F", "G", "C", "Q", "Y", "U"),
    "jarvis": ("K", "D", "G", "V", "Q", "Y", "O", "B"),
    "hype": ("F", "R", "P", "U", "H", "Y", "6", "7", "J"),
    "zoeira": ("W", "R", "N", "D", "A", "F", "U", "8", "J"),
}

MODE_EYE_SKINS: dict[str, str] = {
    "rogerinho": "!0",
    "jarvis": "!1",
    "hype": "!2",
    "zoeira": "!3",
}

SYSTEM_INSTRUCTION = PERSONALITIES[DEFAULT_MODE]["system_instruction"]

PT_BR_KEYWORDS = (
    "pt-br",
    "pt_br",
    "brazil",
    "brasil",
    "portuguese",
    "maria",
    "daniel",
    "heloisa",
    "0416",
    "416",
)


def clamp_speed(speed: float) -> float:
    """Limita a velocidade de fala com segurança entre 0.8x e 2.0x."""
    return max(MIN_SPEECH_SPEED, min(MAX_SPEECH_SPEED, float(speed)))


def clamp_silence(seconds: float) -> float:
    """Limita o timeout de silêncio do VAD entre 0.35s e 2.0s."""
    return round(max(VAD_SILENCE_MIN_SECONDS, min(VAD_SILENCE_MAX_SECONDS, float(seconds))), 2)


def speed_to_edge_rate(speed: float) -> str:
    """Converte o multiplicador de velocidade (ex.: 1.25) para taxa do edge-tts (ex.: '+25%')."""
    clamped = clamp_speed(speed)
    return f"{round((clamped - 1.0) * 100):+d}%"


def format_speed(speed: float) -> str:
    """Formata a velocidade com 1 casa quando exata (1.4x) ou 2 casas (1.25x)."""
    rounded = round(clamp_speed(speed), 2)
    if abs(rounded * 10 - round(rounded * 10)) < 1e-6:
        return f"{rounded:.1f}x"
    return f"{rounded:.2f}x"


def format_perf_line(vad_s: float, stt_s: float, llm_s: float, tts_first_s: float) -> str:
    """Formata a linha curta de diagnóstico de latência '[PERF]'."""
    total_s = vad_s + stt_s + llm_s + tts_first_s
    return (
        f"[PERF] Silencio+VAD: {vad_s:.2f}s | STT: {stt_s:.2f}s | "
        f"LLM: {llm_s:.2f}s | TTS_1o_audio: {tts_first_s:.2f}s | "
        f"Total_ate_falar: {total_s:.2f}s"
    )


def split_sentences_for_tts(text: str) -> list[str]:
    """Divide uma resposta em frases curtas (., !, ?) para sintetizar/tocar em pipeline."""
    cleaned = re.sub(r"\s+", " ", (text or "").strip())
    if not cleaned:
        return []
    # Não quebra números decimais (ex.: 1.25) nem reticências no meio
    raw_parts = re.split(r"(?<=[.!?])(?<!\.\.)\s+", cleaned)
    parts: list[str] = []
    for part in raw_parts:
        chunk = part.strip()
        if not chunk:
            continue
        if parts and len(chunk) <= 4:
            parts[-1] = f"{parts[-1]} {chunk}"
        else:
            parts.append(chunk)
    return parts if parts else [cleaned]


def get_available_voices(refresh: bool = False) -> list[dict[str, str]]:
    """Lista vozes pt-BR e Multilingual do edge-tts (com cache e fallback local)."""
    global _VOICE_CATALOG_CACHE
    if _VOICE_CATALOG_CACHE is not None and not refresh:
        return list(_VOICE_CATALOG_CACHE)

    if HAS_EDGE_TTS:
        try:
            voices = asyncio.run(asyncio.wait_for(edge_tts.list_voices(), timeout=8.0))
            filtered: list[dict[str, str]] = []
            for v in voices or []:
                short_name = str(v.get("ShortName", ""))
                locale = str(v.get("Locale", ""))
                gender = str(v.get("Gender", ""))
                if locale.lower() == "pt-br" or "multilingual" in short_name.lower():
                    filtered.append(
                        {"name": short_name, "gender": gender, "locale": locale}
                    )
            if filtered:
                # Mantém a voz padrão do Rogerinho em destaque na ordem alfabética por locale/nome
                filtered.sort(key=lambda item: (item["name"] != VOICE_PROFILES["masc"], item["name"]))
                _VOICE_CATALOG_CACHE = filtered
                return list(filtered)
        except Exception as exc:
            print(f"[AVISO] Não foi possível consultar edge_tts.list_voices ({exc}). Usando lista em cache.")

    _VOICE_CATALOG_CACHE = list(DEFAULT_VOICE_CATALOG)
    return list(_VOICE_CATALOG_CACHE)


def resolve_voice_selection(selector: str, catalog: list[dict[str, str]]) -> Optional[str]:
    """Resolve um índice numérico (1-based) ou nome exato (case-insensitive) de voz."""
    raw = (selector or "").strip()
    if not raw or not catalog:
        return None
    if raw.isdigit():
        idx = int(raw)
        if 1 <= idx <= len(catalog):
            return catalog[idx - 1]["name"]
        return None
    low = raw.lower()
    for item in catalog:
        if item["name"].lower() == low:
            return item["name"]
    return None


def print_voice_catalog(active_voice: str, refresh: bool = False) -> list[dict[str, str]]:
    """Imprime a lista numerada de vozes pt-BR e Multilingual disponíveis."""
    catalog = get_available_voices(refresh=refresh)
    print("\n=== Vozes edge-tts (pt-BR e Multilingual) ===")
    for idx, item in enumerate(catalog, start=1):
        mark = "  <-- ativa" if item["name"].lower() == active_voice.lower() else ""
        print(f"{idx:2d}. [{item['gender']:6s}] {item['name']}{mark}")
    print("Use: /voz testar <num_ou_nome> | /voz set <num_ou_nome>")
    return catalog


def normalize_voice_text(text: str) -> str:
    """Normaliza texto falado para minúsculo e sem acentos via unicodedata."""
    normalized = unicodedata.normalize("NFKD", text or "")
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii").lower()
    ascii_text = re.sub(r"(?<!\d)[.,](?!\d)", " ", ascii_text)
    ascii_text = re.sub(r"[^a-z0-9.,\s]", " ", ascii_text)
    return re.sub(r"\s+", " ", ascii_text).strip()


def _log_pc(call_desc: str, result: str) -> None:
    """Registra de forma discreta no terminal a execução de uma ferramenta de PC."""
    print(f"[PC] {call_desc} -> {result}")


def _lock_workstation() -> bool:
    """Invoca o bloqueio real da estação de trabalho do Windows (isolado para facilitar testes)."""
    return bool(ctypes.windll.user32.LockWorkStation())


def is_explicit_lock_confirmation(text: str) -> bool:
    """Retorna True somente se o usuário confirmar explicitamente o bloqueio de tela."""
    normalized = normalize_voice_text(text)
    if not normalized:
        return False
    if re.search(r"\b(?:nao|cancela|cancelar|deixa|para|espera|nunca|negativo|esquece)\b", normalized):
        return False
    patterns = (
        r"^(?:sim|confirmo|confirmar|bloqueia|bloquear|pode bloquear|pode sim|com certeza|claro|manda ver)$",
        r"^(?:ok|okay|beleza|blz|tabom|ta bom|vai)\s+(?:sim|confirmo|pode bloquear|bloqueia|bloquear)$",
        r"\b(?:sim|ok|beleza)\s+(?:pode\s+)?bloquear\b",
        r"\bpode\s+bloquear(?:\s+a\s+tela)?\b",
        r"\bconfirmo\s+(?:o\s+)?bloqueio\b",
    )
    return any(re.search(pat, normalized) for pat in patterns)


class PCControlState:
    """Estado thread-safe para banner pendente e confirmação em 2 etapas de bloqueio de tela."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.pending_banner: Optional[str] = None
        self.pending_chess_check: bool = False
        self.lock_pending: bool = False
        self.lock_confirmed: bool = False

    def set_pending_banner(self, text: str) -> None:
        with self._lock:
            self.pending_banner = (text or "").strip() or None

    def pop_pending_banner(self) -> Optional[str]:
        with self._lock:
            banner = self.pending_banner
            self.pending_banner = None
            return banner

    def clear_pending_banner(self) -> None:
        with self._lock:
            self.pending_banner = None

    def set_pending_chess_check(self, value: bool) -> None:
        with self._lock:
            self.pending_chess_check = bool(value)

    def pop_pending_chess_check(self) -> bool:
        with self._lock:
            val = self.pending_chess_check
            self.pending_chess_check = False
            return val

    def clear_pending_chess_check(self) -> None:
        with self._lock:
            self.pending_chess_check = False

    def request_lock_confirmation(self) -> None:
        with self._lock:
            self.lock_pending = True
            self.lock_confirmed = False

    def begin_user_turn(self, user_text: str) -> None:
        with self._lock:
            if self.lock_pending and is_explicit_lock_confirmation(user_text):
                self.lock_confirmed = True
                self.lock_pending = False
            else:
                self.lock_confirmed = False
                self.lock_pending = False

    def consume_lock_confirmation(self) -> bool:
        with self._lock:
            if self.lock_confirmed:
                self.lock_confirmed = False
                self.lock_pending = False
                return True
            return False

    def end_user_turn(self) -> None:
        with self._lock:
            self.lock_confirmed = False

    def reset_lock(self) -> None:
        with self._lock:
            self.lock_pending = False
            self.lock_confirmed = False


PC_STATE = PCControlState()


def _find_first_executable(candidates: list[str], which_names: list[str]) -> Optional[str]:
    for name in which_names:
        found = shutil.which(name)
        if found:
            return found
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return None


def _normalize_key(raw: str) -> str:
    return re.sub(r"\s+", " ", normalize_voice_text(raw)).strip()


def resolve_whitelisted_app(nome: str) -> Optional[tuple[str, str, str]]:
    """Resolve um aplicativo permitido na whitelist para (label, kind, target)."""
    key = _normalize_key(nome)
    alias_map = {
        "calculadora": "calculadora",
        "calc": "calculadora",
        "bloco de notas": "bloco de notas",
        "notepad": "bloco de notas",
        "notas": "bloco de notas",
        "explorador": "explorador",
        "explorador de arquivos": "explorador",
        "arquivos": "explorador",
        "explorer": "explorador",
        "gerenciador de tarefas": "gerenciador de tarefas",
        "task manager": "gerenciador de tarefas",
        "taskmgr": "gerenciador de tarefas",
        "vscode": "vscode",
        "vs code": "vscode",
        "code": "vscode",
        "visual studio code": "vscode",
        "antigravity": "antigravity",
        "spotify": "spotify",
        "navegador": "navegador",
        "browser": "navegador",
        "chrome": "chrome",
        "google chrome": "chrome",
        "brave": "brave",
        "opera gx": "opera gx",
        "operagx": "opera gx",
        "edge": "edge",
        "microsoft edge": "edge",
        "terminal": "terminal",
        "windows terminal": "terminal",
        "wt": "terminal",
    }
    canonical = alias_map.get(key)
    if canonical is None:
        return None

    local = os.environ.get("LOCALAPPDATA", "")
    roaming = os.environ.get("APPDATA", "")
    pf = os.environ.get("ProgramFiles", r"C:\Program Files")
    pfx86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    sysroot = os.environ.get("SystemRoot", r"C:\Windows")

    if canonical == "calculadora":
        exe = _find_first_executable([os.path.join(sysroot, "System32", "calc.exe")], ["calc.exe", "calc"])
        return ("Calculadora", "exe", exe) if exe else ("Calculadora", "missing", "")
    if canonical == "bloco de notas":
        exe = _find_first_executable([os.path.join(sysroot, "System32", "notepad.exe")], ["notepad.exe", "notepad"])
        return ("Bloco de Notas", "exe", exe) if exe else ("Bloco de Notas", "missing", "")
    if canonical == "explorador":
        exe = _find_first_executable([os.path.join(sysroot, "explorer.exe")], ["explorer.exe", "explorer"])
        return ("Explorador de Arquivos", "exe", exe) if exe else ("Explorador de Arquivos", "missing", "")
    if canonical == "gerenciador de tarefas":
        exe = _find_first_executable([os.path.join(sysroot, "System32", "taskmgr.exe")], ["taskmgr.exe", "taskmgr"])
        return ("Gerenciador de Tarefas", "exe", exe) if exe else ("Gerenciador de Tarefas", "missing", "")
    if canonical == "vscode":
        exe = _find_first_executable(
            [
                os.path.join(local, "Programs", "Microsoft VS Code", "Code.exe"),
                os.path.join(pf, "Microsoft VS Code", "Code.exe"),
                os.path.join(pfx86, "Microsoft VS Code", "Code.exe"),
            ],
            ["code.exe", "code"],
        )
        return ("VS Code", "exe", exe) if exe else ("VS Code", "missing", "")
    if canonical == "antigravity":
        exe = _find_first_executable(
            [
                os.path.join(local, "Programs", "Antigravity", "Antigravity.exe"),
                os.path.join(local, "Antigravity", "Antigravity.exe"),
                os.path.join(pf, "Antigravity", "Antigravity.exe"),
            ],
            ["antigravity.exe", "antigravity"],
        )
        return ("Antigravity", "exe", exe) if exe else ("Antigravity", "missing", "")
    if canonical == "spotify":
        exe = _find_first_executable(
            [
                os.path.join(roaming, "Spotify", "Spotify.exe"),
                os.path.join(local, "Microsoft", "WindowsApps", "Spotify.exe"),
            ],
            ["spotify.exe", "spotify"],
        )
        if exe:
            return ("Spotify", "exe", exe)
        return ("Spotify", "uri", "spotify:")
    if canonical == "navegador":
        return ("Navegador padrão", "browser", "https://www.google.com")
    if canonical == "chrome":
        exe = _find_first_executable(
            [
                os.path.join(pf, "Google", "Chrome", "Application", "chrome.exe"),
                os.path.join(pfx86, "Google", "Chrome", "Application", "chrome.exe"),
                os.path.join(local, "Google", "Chrome", "Application", "chrome.exe"),
            ],
            ["chrome.exe", "chrome"],
        )
        return ("Google Chrome", "exe", exe) if exe else ("Google Chrome", "missing", "")
    if canonical == "brave":
        exe = _find_first_executable(
            [
                os.path.join(pf, "BraveSoftware", "Brave-Browser", "Application", "brave.exe"),
                os.path.join(pfx86, "BraveSoftware", "Brave-Browser", "Application", "brave.exe"),
                os.path.join(local, "BraveSoftware", "Brave-Browser", "Application", "brave.exe"),
            ],
            ["brave.exe", "brave"],
        )
        return ("Brave", "exe", exe) if exe else ("Brave", "missing", "")
    if canonical == "opera gx":
        exe = _find_first_executable(
            [
                os.path.join(local, "Programs", "Opera GX", "opera.exe"),
                os.path.join(local, "Programs", "Opera GX", "launcher.exe"),
                os.path.join(pf, "Opera GX", "opera.exe"),
            ],
            [],
        )
        return ("Opera GX", "exe", exe) if exe else ("Opera GX", "missing", "")
    if canonical == "edge":
        exe = _find_first_executable(
            [
                os.path.join(pfx86, "Microsoft", "Edge", "Application", "msedge.exe"),
                os.path.join(pf, "Microsoft", "Edge", "Application", "msedge.exe"),
            ],
            ["msedge.exe", "msedge"],
        )
        return ("Microsoft Edge", "exe", exe) if exe else ("Microsoft Edge", "missing", "")
    if canonical == "terminal":
        exe = _find_first_executable(
            [
                os.path.join(local, "Microsoft", "WindowsApps", "wt.exe"),
                os.path.join(sysroot, "System32", "WindowsPowerShell", "v1.0", "powershell.exe"),
            ],
            ["wt.exe", "wt"],
        )
        return ("Terminal", "exe", exe) if exe else ("Terminal", "missing", "")
    return None


def abrir_aplicativo(nome: str) -> str:
    """Abre um aplicativo permitido da lista fechada (whitelist) no Windows.

    Aplicativos aceitos: calculadora, bloco de notas, explorador (ou arquivos),
    gerenciador de tarefas, vscode (ou code), antigravity, spotify, navegador,
    chrome, brave, opera gx, edge e terminal.
    """
    resolved = resolve_whitelisted_app(nome)
    if resolved is None:
        msg = f"Aplicativo '{nome}' não está na lista permitida."
        _log_pc(f"abrir_aplicativo({nome!r})", "NEGADO (fora da whitelist)")
        return msg

    label, kind, target = resolved
    if kind == "missing":
        msg = f"O aplicativo {label} não parece estar instalado neste computador."
        _log_pc(f"abrir_aplicativo({nome!r})", f"NÃO INSTALADO ({label})")
        return msg

    try:
        if kind == "browser":
            webbrowser.open(target)
        elif kind == "uri":
            os.startfile(target)  # type: ignore[attr-defined]
        else:
            subprocess.Popen([target], shell=False)
        _log_pc(f"abrir_aplicativo({nome!r})", "OK")
        return f"{label} aberto com sucesso."
    except Exception as exc:
        _log_pc(f"abrir_aplicativo({nome!r})", f"ERRO ({exc})")
        return f"Não consegui abrir {label}."


def resolve_safe_url(destino: str) -> Optional[str]:
    """Valida e resolve apelidos seguros ou URLs http:// / https://. Rejeita outros esquemas."""
    raw = (destino or "").strip()
    if not raw or any(ch.isspace() or ord(ch) < 32 for ch in raw):
        return None

    alias_key = _normalize_key(raw)
    if alias_key in SAFE_SITE_ALIASES:
        return SAFE_SITE_ALIASES[alias_key]

    parsed = urllib.parse.urlparse(raw)
    if parsed.scheme.lower() in ("http", "https") and parsed.netloc:
        return raw
    return None


def abrir_site(destino: str) -> str:
    """Abre um site seguro no navegador padrão.

    Aceita apelidos (youtube, linkedin, github, gmail, google, chatgpt, whatsapp)
    ou URLs completas começando com http:// ou https://.
    """
    url = resolve_safe_url(destino)
    if url is None:
        _log_pc(f"abrir_site({destino!r})", "NEGADO (URL/esquema inválido)")
        return "Destino inválido ou não permitido. Use apenas apelidos seguros ou links http/https."
    try:
        webbrowser.open(url)
        _log_pc(f"abrir_site({destino!r})", f"OK ({url})")
        return f"Abrindo {destino} no navegador."
    except Exception as exc:
        _log_pc(f"abrir_site({destino!r})", f"ERRO ({exc})")
        return "Não consegui abrir o navegador."


def pesquisar_google(consulta: str) -> str:
    """Abre uma pesquisa no Google no navegador padrão."""
    query = (consulta or "").strip()
    if not query:
        _log_pc("pesquisar_google('')", "ERRO (consulta vazia)")
        return "A consulta de pesquisa está vazia."
    url = f"https://www.google.com/search?q={urllib.parse.quote_plus(query)}"
    try:
        webbrowser.open(url)
        _log_pc(f"pesquisar_google({query!r})", "OK")
        return f"Pesquisando '{query}' no Google."
    except Exception as exc:
        _log_pc(f"pesquisar_google({query!r})", f"ERRO ({exc})")
        return "Não consegui abrir a pesquisa no Google."


def pesquisar_youtube(consulta: str) -> str:
    """Abre uma pesquisa no YouTube no navegador padrão."""
    query = (consulta or "").strip()
    if not query:
        _log_pc("pesquisar_youtube('')", "ERRO (consulta vazia)")
        return "A consulta de pesquisa está vazia."
    url = f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(query)}"
    try:
        webbrowser.open(url)
        _log_pc(f"pesquisar_youtube({query!r})", "OK")
        return f"Pesquisando '{query}' no YouTube."
    except Exception as exc:
        _log_pc(f"pesquisar_youtube({query!r})", f"ERRO ({exc})")
        return "Não consegui abrir a pesquisa no YouTube."


def _get_volume_endpoint():
    """Obtém a interface IAudioEndpointVolume do dispositivo padrão (compatível com pycaw novo e legado)."""
    device = AudioUtilities.GetSpeakers()
    if device is None:
        raise RuntimeError("Nenhum dispositivo de saída de áudio disponível.")
    if hasattr(device, "EndpointVolume"):
        return device.EndpointVolume
    interface = device.Activate(IAudioEndpointVolume._iid_, comtypes.CLSCTX_ALL, None)
    return interface.QueryInterface(IAudioEndpointVolume)


def controlar_volume(acao: str, valor: int = 10) -> str:
    """Controla o volume do Windows via pycaw.

    acao: 'aumentar', 'diminuir', 'definir', 'mutar', 'desmutar' ou 'alternar_mudo'.
    valor: passo percentual (padrão 10) ou nível de 0 a 100 quando acao='definir'.
    """
    if not (HAS_PYCAW and HAS_COMTYPES):
        _log_pc(f"controlar_volume({acao!r}, {valor})", "INDISPONÍVEL")
        return "Controle de volume indisponível neste ambiente."

    action = _normalize_key(acao).replace(" ", "_")
    valid_actions = {"aumentar", "diminuir", "definir", "mutar", "desmutar", "alternar_mudo"}
    if action not in valid_actions:
        _log_pc(f"controlar_volume({acao!r}, {valor})", "INVÁLIDA")
        return "Ação de volume inválida."

    try:
        step = max(0, min(100, int(valor)))
    except (TypeError, ValueError):
        step = 10

    com_initialized = False
    try:
        comtypes.CoInitialize()
        com_initialized = True
        endpoint = _get_volume_endpoint()
        current_pct = round(float(endpoint.GetMasterVolumeLevelScalar()) * 100)
        is_muted = bool(endpoint.GetMute())

        if action == "aumentar":
            new_pct = max(0, min(100, current_pct + step))
            endpoint.SetMasterVolumeLevelScalar(new_pct / 100.0, None)
            msg = f"Volume aumentado para {new_pct} por cento."
        elif action == "diminuir":
            new_pct = max(0, min(100, current_pct - step))
            endpoint.SetMasterVolumeLevelScalar(new_pct / 100.0, None)
            msg = f"Volume diminuído para {new_pct} por cento."
        elif action == "definir":
            new_pct = step
            endpoint.SetMasterVolumeLevelScalar(new_pct / 100.0, None)
            msg = f"Volume definido em {new_pct} por cento."
        elif action == "mutar":
            endpoint.SetMute(1, None)
            msg = "Áudio mutado."
        elif action == "desmutar":
            endpoint.SetMute(0, None)
            msg = "Áudio desmutado."
        else:
            new_mute = 0 if is_muted else 1
            endpoint.SetMute(new_mute, None)
            msg = "Áudio desmutado." if new_mute == 0 else "Áudio mutado."

        _log_pc(f"controlar_volume({action!r}, {step})", f"OK ({msg})")
        return msg
    except Exception as exc:
        _log_pc(f"controlar_volume({action!r}, {step})", f"ERRO ({exc})")
        return "Não consegui ajustar o volume do Windows agora."
    finally:
        if com_initialized:
            try:
                comtypes.CoUninitialize()
            except Exception:
                pass


def controlar_midia(acao: str) -> str:
    """Controla a reprodução de mídia usando teclas multimídia.

    acao: 'play_pause', 'proxima', 'anterior' ou 'parar'.
    """
    if not HAS_PYAUTOGUI:
        _log_pc(f"controlar_midia({acao!r})", "INDISPONÍVEL")
        return "Controle de mídia indisponível neste ambiente."

    action = _normalize_key(acao).replace(" ", "_").replace("-", "_")
    key_map = {
        "play_pause": ("playpause", "Play ou pausa acionado."),
        "play": ("playpause", "Play ou pausa acionado."),
        "pause": ("playpause", "Play ou pausa acionado."),
        "pausar": ("playpause", "Play ou pausa acionado."),
        "proxima": ("nexttrack", "Pulando para a próxima faixa."),
        "anterior": ("prevtrack", "Voltando para a faixa anterior."),
        "parar": ("stop", "Reprodução parada."),
    }
    entry = key_map.get(action)
    if entry is None:
        _log_pc(f"controlar_midia({acao!r})", "INVÁLIDA")
        return "Ação de mídia inválida. Use play_pause, proxima, anterior ou parar."

    key_name, msg = entry
    try:
        pyautogui.press(key_name)
        _log_pc(f"controlar_midia({action!r})", "OK")
        return msg
    except Exception as exc:
        _log_pc(f"controlar_midia({action!r})", f"ERRO ({exc})")
        return "Não consegui enviar o comando de mídia."


def status_sistema() -> str:
    """Lê uso de CPU, memória RAM e disco C: via psutil e agenda banner na matriz de LED."""
    if not HAS_PSUTIL:
        _log_pc("status_sistema()", "INDISPONÍVEL")
        return "Monitoramento de sistema indisponível neste ambiente."

    try:
        cpu = float(psutil.cpu_percent(interval=0.2))
        mem = psutil.virtual_memory()
        ram_pct = float(mem.percent)
        ram_used_gb = mem.used / (1024 ** 3)
        ram_total_gb = mem.total / (1024 ** 3)
        disk = psutil.disk_usage("C:\\")
        disk_used_gb = disk.used / (1024 ** 3)
        disk_free_gb = disk.free / (1024 ** 3)

        banner = f"CPU {round(cpu)}% RAM {round(ram_pct)}%"
        PC_STATE.set_pending_banner(banner)
        msg = (
            f"CPU em {round(cpu)} por cento, RAM em {round(ram_pct)} por cento "
            f"({ram_used_gb:.1f} de {ram_total_gb:.1f} gigas) e disco C com "
            f"{disk_free_gb:.1f} gigas livres ({disk_used_gb:.1f} usados)."
        )
        _log_pc("status_sistema()", f"OK ({banner})")
        return msg
    except Exception as exc:
        _log_pc("status_sistema()", f"ERRO ({exc})")
        return "Não consegui ler o status do sistema agora."


def tirar_print() -> str:
    """Salva uma captura de tela com timestamp na pasta 'prints/' do projeto sem sobrescrever arquivos."""
    if not HAS_PYAUTOGUI:
        _log_pc("tirar_print()", "INDISPONÍVEL")
        return "Captura de tela indisponível neste ambiente."

    try:
        PRINTS_DIR.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        target = PRINTS_DIR / f"print_{stamp}.png"
        counter = 1
        while target.exists():
            target = PRINTS_DIR / f"print_{stamp}_{counter}.png"
            counter += 1
        screenshot = pyautogui.screenshot()
        screenshot.save(target)
        _log_pc("tirar_print()", f"OK ({target.name})")
        return f"Print salvo como {target.name} na pasta prints."
    except Exception as exc:
        _log_pc("tirar_print()", f"ERRO ({exc})")
        return "Não consegui tirar o print da tela."


def atalho_janela(acao: str) -> str:
    """Executa um atalho seguro de janela no Windows.

    acao: 'minimizar_tudo' (Win+D), 'mostrar_desktop' (Win+D) ou 'alternar_janela' (Alt+Tab).
    """
    if not HAS_PYAUTOGUI:
        _log_pc(f"atalho_janela({acao!r})", "INDISPONÍVEL")
        return "Atalhos de janela indisponíveis neste ambiente."

    action = _normalize_key(acao).replace(" ", "_").replace("-", "_")
    try:
        if action in ("minimizar_tudo", "mostrar_desktop"):
            pyautogui.hotkey("win", "d")
            msg = "Mostrando a área de trabalho."
        elif action == "alternar_janela":
            pyautogui.hotkey("alt", "tab")
            msg = "Alternando janela."
        else:
            _log_pc(f"atalho_janela({acao!r})", "INVÁLIDA")
            return "Atalho inválido. Use minimizar_tudo, mostrar_desktop ou alternar_janela."
        _log_pc(f"atalho_janela({action!r})", "OK")
        return msg
    except Exception as exc:
        _log_pc(f"atalho_janela({action!r})", f"ERRO ({exc})")
        return "Não consegui executar o atalho de janela."


def bloquear_tela() -> str:
    """Bloqueia a tela do Windows somente após confirmação explícita do usuário no turno seguinte."""
    if not PC_STATE.consume_lock_confirmation():
        PC_STATE.request_lock_confirmation()
        _log_pc("bloquear_tela()", "AGUARDANDO CONFIRMAÇÃO")
        return "Ainda não bloqueei. Pergunte ao usuário exatamente: Tem certeza que quer bloquear a tela?"

    try:
        ok = _lock_workstation()
        if ok:
            _log_pc("bloquear_tela()", "OK (tela bloqueada)")
            return "Tela bloqueada com segurança."
        _log_pc("bloquear_tela()", "FALHOU")
        return "Não consegui bloquear a tela agora."
    except Exception as exc:
        _log_pc("bloquear_tela()", f"ERRO ({exc})")
        return "Ocorreu um erro ao tentar bloquear a tela."


PC_TOOLS = [
    abrir_aplicativo,
    abrir_site,
    pesquisar_google,
    pesquisar_youtube,
    controlar_volume,
    controlar_midia,
    status_sistema,
    tirar_print,
    atalho_janela,
    bloquear_tela,
]

CHESS_SYSTEM_ADDENDUM = (
    "\n\n[MODO XADREZ ATIVO]\n"
    "SEMPRE use as ferramentas de xadrez para validar, executar lances, consultar FEN/dicas ou "
    "Chess.com em vez de inventar jogadas ou posições. "
    "Comente cada jogada em 1 a 2 frases curtas no tom da sua personalidade ativa "
    "(zoeira zoa capivarada, jarvis comenta avaliação e tática, hype vibra com xeque e sacrifício, "
    "rogerinho dá dicas amigáveis), começando com uma única tag entre colchetes."
)

CHESS_MANAGER = xadrez_tool.ChessManager()


def _log_chess(call_desc: str, result: str) -> None:
    print(f"[Xadrez] {call_desc} -> {result}")


def xadrez_partida(acao: str, detalhe: str = "") -> str:
    """Gerencia a partida de xadrez atual.

    acao: 'nova_brancas', 'nova_pretas', 'status', 'desistir', 'desfazer',
          'dica', 'nivel', 'fen_atual' ou 'carregar_fen'.
    detalhe: nível (facil/medio/dificil/maximo) ou string FEN quando aplicável.
    """
    action = _normalize_key(acao).replace(" ", "_").replace("-", "_")
    if action == "nova_brancas":
        res = CHESS_MANAGER.new_game("brancas")
        print("\n" + str(res["board_ascii"]))
        if res.get("banner"):
            PC_STATE.set_pending_banner(str(res["banner"]))
        _log_chess("nova_brancas", "OK")
        return str(res["message"])
    if action == "nova_pretas":
        res = CHESS_MANAGER.new_game("pretas")
        print("\n" + str(res["board_ascii"]))
        if res.get("banner"):
            PC_STATE.set_pending_banner(str(res["banner"]))
        _log_chess("nova_pretas", "OK")
        return str(res["message"])
    if action == "status":
        msg = CHESS_MANAGER.status_summary()
        _log_chess("status", "OK")
        return msg
    if action == "desistir":
        msg = CHESS_MANAGER.resign()
        PC_STATE.set_pending_banner("FIM")
        _log_chess("desistir", "OK")
        return msg
    if action == "desfazer":
        msg = CHESS_MANAGER.undo_move()
        print("\n" + xadrez_tool.render_board_ascii(CHESS_MANAGER.board, flipped=(CHESS_MANAGER.user_color == False)))
        _log_chess("desfazer", "OK")
        return msg
    if action == "dica":
        msg = CHESS_MANAGER.get_hint()
        _log_chess("dica", "OK")
        return msg
    if action == "nivel":
        msg = CHESS_MANAGER.set_difficulty(detalhe)
        _log_chess(f"nivel({detalhe!r})", msg)
        return msg
    if action == "fen_atual":
        fen = CHESS_MANAGER.board.fen()
        _log_chess("fen_atual", "OK")
        return f"FEN atual: {fen}"
    if action == "carregar_fen":
        ok, msg = CHESS_MANAGER.load_fen(detalhe)
        if ok:
            print("\n" + xadrez_tool.render_board_ascii(CHESS_MANAGER.board))
        _log_chess("carregar_fen", "OK" if ok else "ERRO")
        return msg
    _log_chess(f"partida({acao!r})", "INVÁLIDA")
    return "Ação inválida. Use nova_brancas, nova_pretas, status, desistir, desfazer, dica, nivel, fen_atual ou carregar_fen."


def xadrez_jogada(lance: str) -> str:
    """Executa o lance do usuário no tabuleiro real, responde com Stockfish e agenda o banner."""
    res = CHESS_MANAGER.play_user_move(lance)
    print("\n" + str(res["board_ascii"]))
    if res.get("banner"):
        PC_STATE.set_pending_banner(str(res["banner"]))
    elif res.get("is_check"):
        PC_STATE.set_pending_chess_check(True)
    _log_chess(f"jogada({lance!r})", "OK" if res["ok"] else "INVÁLIDO")
    return str(res["message"])


def xadrez_analisar_fen(fen: str) -> str:
    """Analisa uma posição FEN usando o Stockfish e retorna melhor lance e avaliação."""
    msg = CHESS_MANAGER.analyze_fen(fen)
    _log_chess("analisar_fen", "OK")
    return msg


def xadrez_chesscom(usuario: str, acao: str = "stats") -> str:
    """Consulta o perfil ou última partida de um jogador no Chess.com PubAPI.

    acao: 'stats' ou 'ultima_partida'.
    """
    action = _normalize_key(acao).replace(" ", "_").replace("-", "_")
    if action in ("ultima_partida", "ultima", "last"):
        msg = xadrez_tool.fetch_chesscom_last_game(usuario)
    else:
        msg = xadrez_tool.fetch_chesscom_stats(usuario)
    _log_chess(f"chesscom({usuario!r}, {action!r})", "OK")
    return msg


CHESS_TOOLS = [
    xadrez_partida,
    xadrez_jogada,
    xadrez_analisar_fen,
    xadrez_chesscom,
]


def _compute_rms_int16(pcm_bytes: bytes) -> float:
    """Calcula a energia RMS de um bloco PCM int16 mono (numpy ou stdlib)."""
    if not pcm_bytes:
        return 0.0
    if HAS_NUMPY:
        samples = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32)
        if samples.size == 0:
            return 0.0
        return float(np.sqrt(np.mean(samples * samples)))
    count = len(pcm_bytes) // 2
    if count <= 0:
        return 0.0
    values = struct.unpack(f"<{count}h", pcm_bytes[: count * 2])
    mean_sq = sum(v * v for v in values) / count
    return math.sqrt(mean_sq)


def _find_silero_onnx_path() -> Optional[str]:
    """Localiza silero_vad.onnx sem importar silero_vad (evita importar PyTorch)."""
    candidates = [
        os.path.join(sys.prefix, "Lib", "site-packages", "silero_vad", "data", "silero_vad.onnx"),
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "silero_vad.onnx"),
    ]
    for path in sys.path:
        if path and os.path.isdir(path):
            candidates.append(os.path.join(path, "silero_vad", "data", "silero_vad.onnx"))
    for candidate in candidates:
        if os.path.isfile(candidate):
            return candidate
    return None


class SileroOnnxVAD:
    """VAD local leve usando silero_vad.onnx via onnxruntime (sem PyTorch)."""

    def __init__(
        self,
        model_path: Optional[str] = None,
        sample_rate: int = VAD_SAMPLE_RATE,
        start_threshold: float = 0.5,
        end_threshold: float = 0.35,
    ) -> None:
        if not (HAS_ONNXRUNTIME and HAS_NUMPY):
            raise RuntimeError("onnxruntime e numpy são necessários para o Silero VAD ONNX.")
        resolved_path = model_path or _find_silero_onnx_path()
        if not resolved_path:
            raise FileNotFoundError("Arquivo silero_vad.onnx não encontrado.")

        opts = ort.SessionOptions()
        opts.inter_op_num_threads = 1
        opts.intra_op_num_threads = 1
        self.session = ort.InferenceSession(
            resolved_path,
            sess_options=opts,
            providers=["CPUExecutionProvider"],
        )
        self.sample_rate = sample_rate
        self.start_threshold = start_threshold
        self.end_threshold = end_threshold
        self.name = "silero-vad (ONNX)"
        self.needs_calibration = False

        input_names = {inp.name for inp in self.session.get_inputs()}
        self._is_v5 = "state" in input_names
        self._sr_arr = np.array(self.sample_rate, dtype=np.int64)
        self.reset_states()

    def reset_states(self) -> None:
        if self._is_v5:
            self._state = np.zeros((2, 1, 128), dtype=np.float32)
            self._context = np.zeros((1, VAD_CONTEXT_SAMPLES), dtype=np.float32)
        else:
            self._h = np.zeros((2, 1, 64), dtype=np.float32)
            self._c = np.zeros((2, 1, 64), dtype=np.float32)

    def speech_probability(self, pcm_bytes: bytes) -> float:
        audio = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768.0
        if audio.size < VAD_CHUNK_SAMPLES:
            padded = np.zeros(VAD_CHUNK_SAMPLES, dtype=np.float32)
            padded[: audio.size] = audio
            audio = padded
        elif audio.size > VAD_CHUNK_SAMPLES:
            audio = audio[:VAD_CHUNK_SAMPLES]
        audio_2d = audio.reshape(1, -1)

        if self._is_v5:
            model_input = np.concatenate([self._context, audio_2d], axis=1)
            out, new_state = self.session.run(
                None,
                {"input": model_input, "state": self._state, "sr": self._sr_arr},
            )
            self._state = new_state
            self._context = model_input[:, -VAD_CONTEXT_SAMPLES:]
            return float(np.asarray(out).reshape(-1)[0])

        out, new_h, new_c = self.session.run(
            None,
            {"input": audio_2d, "h": self._h, "c": self._c, "sr": self._sr_arr},
        )
        self._h = new_h
        self._c = new_c
        return float(np.asarray(out).reshape(-1)[0])

    def is_speech(self, pcm_bytes: bytes, currently_speaking: bool = False) -> bool:
        prob = self.speech_probability(pcm_bytes)
        threshold = self.end_threshold if currently_speaking else self.start_threshold
        return prob >= threshold


class RmsVAD:
    """Fallback de detecção de voz por energia RMS com calibração automática do ambiente."""

    def __init__(self, start_threshold: float = 450.0, end_threshold: float = 300.0) -> None:
        self.name = "RMS energia (fallback)"
        self.needs_calibration = True
        self._samples: list[float] = []
        self.baseline = 120.0
        self.start_threshold = start_threshold
        self.end_threshold = end_threshold

    def calibrate_chunk(self, pcm_bytes: bytes) -> None:
        self._samples.append(_compute_rms_int16(pcm_bytes))

    def finish_calibration(self) -> None:
        if self._samples:
            self.baseline = sum(self._samples) / len(self._samples)
        else:
            self.baseline = 120.0
        self.start_threshold = max(350.0, self.baseline * 2.8)
        self.end_threshold = max(250.0, self.baseline * 1.8)
        self._samples.clear()

    def reset_states(self) -> None:
        pass

    def is_speech(self, pcm_bytes: bytes, currently_speaking: bool = False) -> bool:
        rms = _compute_rms_int16(pcm_bytes)
        threshold = self.end_threshold if currently_speaking else self.start_threshold
        return rms >= threshold


def create_vad():
    """Cria o SileroOnnxVAD leve ou cai com segurança para RmsVAD."""
    try:
        return SileroOnnxVAD()
    except Exception as exc:
        print(f"[AVISO] Silero VAD ONNX indisponível ({exc}). Usando fallback RMS.")
        return RmsVAD()


def is_barge_in_speech(vad, pcm_bytes: bytes) -> bool:
    """Detecção mais restritiva durante TTS ('S') para reduzir cortes falsos por eco."""
    if vad is None:
        return False
    rms = _compute_rms_int16(pcm_bytes)
    if isinstance(vad, SileroOnnxVAD):
        if rms < BARGE_IN_MIN_RMS:
            return False
        prob = vad.speech_probability(pcm_bytes)
        return prob >= BARGE_IN_VAD_THRESHOLD
    threshold = max(BARGE_IN_MIN_RMS, getattr(vad, "start_threshold", 450.0) * BARGE_IN_RMS_MULTIPLIER)
    return rms >= threshold


class AudioGate:
    """Portão anti-eco com suporte a interrupção de fala ('barge-in') imediata."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._busy = False
        self._cooldown_until = 0.0
        self._speaking = False
        self._speaking_started_at = 0.0
        self._active_tts_engine = None
        self.barge_in_event = threading.Event()

    def set_busy(self, busy: bool) -> None:
        with self._lock:
            self._busy = bool(busy)

    def start_cooldown(self, seconds: float = POST_TTS_COOLDOWN_SECONDS) -> None:
        with self._lock:
            self._cooldown_until = max(self._cooldown_until, time.monotonic() + max(0.0, seconds))

    def should_ignore_audio(self) -> bool:
        with self._lock:
            return self._busy or time.monotonic() < self._cooldown_until

    def begin_speaking(self) -> None:
        with self._lock:
            self.barge_in_event.clear()
            self._speaking = True
            self._speaking_started_at = time.monotonic()

    def end_speaking(self) -> None:
        with self._lock:
            self._speaking = False
            self._active_tts_engine = None

    def register_offline_engine(self, engine) -> None:
        with self._lock:
            self._active_tts_engine = engine

    def clear_offline_engine(self) -> None:
        with self._lock:
            self._active_tts_engine = None

    def can_detect_barge_in(self, barge_in_enabled: bool) -> bool:
        if not barge_in_enabled:
            return False
        with self._lock:
            if not self._speaking or self.barge_in_event.is_set():
                return False
            return (time.monotonic() - self._speaking_started_at) >= BARGE_IN_GRACE_SECONDS

    def trigger_barge_in(self) -> None:
        """Cancela imediatamente o áudio TTS em execução (pygame e/ou pyttsx3)."""
        with self._lock:
            self.barge_in_event.set()
            self._speaking = False
            engine = self._active_tts_engine
        if HAS_PYGAME:
            try:
                if pygame.mixer.get_init():
                    pygame.mixer.music.stop()
            except Exception:
                pass
        if engine is not None:
            try:
                engine.stop()
            except Exception:
                pass

    def was_interrupted(self) -> bool:
        return self.barge_in_event.is_set()

    def clear_barge_in(self) -> None:
        self.barge_in_event.clear()


@dataclass
class RobotState:
    """Estado ativo de personalidade, voz, velocidade, escuta e controle do PC."""

    mode: str = DEFAULT_MODE
    voice_engine: str = "online"            # "online" | "offline"
    voice_gender: str = "masc"              # "masc" | "fem"
    custom_voice: Optional[str] = None      # ShortName escolhido via /voz set
    speech_speed: float = SPEECH_SPEED
    continuous_listen: bool = CONTINUOUS_LISTEN_DEFAULT
    barge_in_enabled: bool = BARGE_IN_DEFAULT
    name_filter: bool = NAME_FILTER_DEFAULT
    silence_seconds: float = VAD_SILENCE_DEFAULT_SECONDS
    pc_control_enabled: bool = PC_CONTROL_DEFAULT
    chess_mode: bool = CHESS_MODE_DEFAULT
    chess_fast_mode: bool = CHESS_FAST_MODE_DEFAULT
    thinking_config_enabled: bool = True
    vad_name: str = ""
    last_emotion_tag: Optional[str] = None
    last_raw_tag: Optional[str] = None

    def active_voice_name(self) -> str:
        if self.voice_engine == "offline" or not (HAS_EDGE_TTS and HAS_PYGAME):
            return "pyttsx3 (SAPI5 pt-BR)"
        if self.custom_voice:
            return self.custom_voice
        return VOICE_PROFILES.get(self.voice_gender, VOICE_PROFILES["masc"])

    def active_pitch(self) -> str:
        profile = PERSONALITIES[self.mode]
        if self.voice_gender == "fem":
            return profile["pitch_fem"]
        return profile["pitch_masc"]

    def active_rate_str(self) -> str:
        return speed_to_edge_rate(self.speech_speed)

    def effective_engine_label(self) -> str:
        if self.voice_engine == "online" and HAS_EDGE_TTS and HAS_PYGAME:
            return "edge-tts (online)"
        return "pyttsx3 (offline)"


class ContinuousListener:
    """Gerencia uma única stream PyAudio em segundo plano com VAD e anti-eco."""

    def __init__(
        self,
        ser: Optional[serial.Serial],
        gate: AudioGate,
        interaction_queue: "queue.Queue[tuple[str, object, Optional[threading.Event]]]",
        vad=None,
        get_silence_seconds: Optional[Callable[[], float]] = None,
        get_barge_in_enabled: Optional[Callable[[], bool]] = None,
    ) -> None:
        self._ser = ser
        self._gate = gate
        self._queue = interaction_queue
        self._vad = vad
        self._get_silence_seconds = get_silence_seconds or (lambda: VAD_SILENCE_DEFAULT_SECONDS)
        self._get_barge_in_enabled = get_barge_in_enabled or (lambda: BARGE_IN_DEFAULT)
        self._lifecycle_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._stream_open = False

    @property
    def vad_name(self) -> str:
        return self._vad.name if self._vad is not None else "não inicializado"

    def is_running(self) -> bool:
        with self._lifecycle_lock:
            return self._thread is not None and self._thread.is_alive()

    def has_open_stream(self) -> bool:
        with self._lifecycle_lock:
            return self._stream_open

    def start(self) -> bool:
        """Inicia a thread única de escuta contínua sem abrir streams duplicados."""
        with self._lifecycle_lock:
            if self._thread is not None and self._thread.is_alive():
                return True
            if not HAS_PYAUDIO:
                print("[AVISO] PyAudio indisponível para escuta contínua em segundo plano.")
                return False
            if self._vad is None:
                self._vad = create_vad()
            self._stop_event.clear()
            self._thread = threading.Thread(
                target=self._run,
                name="RogerinhoContinuousListener",
                daemon=True,
            )
            self._thread.start()
            return True

    def stop(self) -> None:
        """Solicita parada e aguarda liberação completa da stream PyAudio."""
        with self._lifecycle_lock:
            thread = self._thread
            if thread is None:
                return
            self._stop_event.set()
        if thread is not threading.current_thread():
            thread.join(timeout=3.0)
        with self._lifecycle_lock:
            if self._thread is thread and not thread.is_alive():
                self._thread = None

    def _drain_stream_buffer(self, stream) -> None:
        """Descarta frames antigos enfileirados no buffer do microfone."""
        try:
            available = stream.get_read_available()
            while available >= VAD_CHUNK_SAMPLES and not self._stop_event.is_set():
                stream.read(VAD_CHUNK_SAMPLES, exception_on_overflow=False)
                available -= VAD_CHUNK_SAMPLES
        except Exception:
            pass

    def _run(self) -> None:
        chunk_seconds = VAD_CHUNK_SAMPLES / float(VAD_SAMPLE_RATE)
        pre_roll_chunks = max(1, int(round(VAD_PRE_ROLL_SECONDS / chunk_seconds)))
        barge_pre_roll_chunks = max(1, int(round(BARGE_IN_PRE_ROLL_SECONDS / chunk_seconds)))
        barge_sustain_chunks = max(1, int(round(BARGE_IN_SUSTAINED_SECONDS / chunk_seconds)))
        min_speech_chunks = max(1, int(round(VAD_MIN_SPEECH_SECONDS / chunk_seconds)))
        max_record_chunks = max(1, int(round(VAD_MAX_RECORD_SECONDS / chunk_seconds)))
        calibration_chunks = max(1, int(round(VAD_CALIBRATION_SECONDS / chunk_seconds)))

        pa = None
        stream = None
        pre_roll: deque[bytes] = deque(maxlen=pre_roll_chunks)
        barge_pre_roll: deque[bytes] = deque(maxlen=barge_pre_roll_chunks)
        barge_speech_chunks = 0
        barge_capturing = False
        frames: list[bytes] = []
        speaking = False
        sent_listening = False
        speech_chunks = 0
        silence_chunks = 0
        max_rms = 0.0
        was_ignoring = False

        try:
            pa = pyaudio.PyAudio()
            stream = pa.open(
                format=pyaudio.paInt16,
                channels=1,
                rate=VAD_SAMPLE_RATE,
                input=True,
                frames_per_buffer=VAD_CHUNK_SAMPLES,
            )
            with self._lifecycle_lock:
                self._stream_open = True

            if self._vad is not None and self._vad.needs_calibration:
                print("[Escuta] Calibrando ruído ambiente (~1s de silêncio)...")
                for _ in range(calibration_chunks):
                    if self._stop_event.is_set():
                        return
                    chunk = stream.read(VAD_CHUNK_SAMPLES, exception_on_overflow=False)
                    self._vad.calibrate_chunk(chunk)
                self._vad.finish_calibration()
                print(
                    f"[Escuta] Calibração RMS concluída "
                    f"(base={self._vad.baseline:.0f}, início={self._vad.start_threshold:.0f})."
                )

            if self._vad is not None:
                self._vad.reset_states()

            while not self._stop_event.is_set():
                # Anti-eco + monitoramento de barge-in durante 'S'
                if not barge_capturing and self._gate.should_ignore_audio():
                    if self._gate.can_detect_barge_in(self._get_barge_in_enabled()):
                        try:
                            chunk = stream.read(VAD_CHUNK_SAMPLES, exception_on_overflow=False)
                        except Exception:
                            continue
                        barge_pre_roll.append(chunk)
                        if is_barge_in_speech(self._vad, chunk):
                            barge_speech_chunks += 1
                            if barge_speech_chunks >= barge_sustain_chunks:
                                print("\n[BARGE-IN] Fala interrompida — ouvindo correção...")
                                self._gate.trigger_barge_in()
                                send_command(self._ser, "L")
                                barge_capturing = True
                                was_ignoring = False
                                speaking = True
                                sent_listening = True
                                frames = list(barge_pre_roll)
                                speech_chunks = barge_speech_chunks
                                silence_chunks = 0
                                max_rms = max(_compute_rms_int16(f) for f in frames) if frames else 0.0
                                barge_pre_roll.clear()
                                barge_speech_chunks = 0
                                pre_roll.clear()
                        else:
                            barge_speech_chunks = 0
                        continue

                    was_ignoring = True
                    barge_pre_roll.clear()
                    barge_speech_chunks = 0
                    try:
                        stream.read(VAD_CHUNK_SAMPLES, exception_on_overflow=False)
                    except Exception:
                        pass
                    if speaking or frames or sent_listening:
                        pre_roll.clear()
                        frames.clear()
                        speaking = False
                        sent_listening = False
                        speech_chunks = 0
                        silence_chunks = 0
                        max_rms = 0.0
                        if self._vad is not None:
                            self._vad.reset_states()
                    continue

                if was_ignoring and not barge_capturing:
                    # Ao sair de 'S'/cooldown, drena qualquer frame antigo do buffer do SO
                    was_ignoring = False
                    self._drain_stream_buffer(stream)
                    pre_roll.clear()
                    barge_pre_roll.clear()
                    barge_speech_chunks = 0
                    frames.clear()
                    speaking = False
                    sent_listening = False
                    speech_chunks = 0
                    silence_chunks = 0
                    max_rms = 0.0
                    if self._vad is not None:
                        self._vad.reset_states()

                try:
                    chunk = stream.read(VAD_CHUNK_SAMPLES, exception_on_overflow=False)
                except Exception as exc:
                    if not self._stop_event.is_set():
                        print(f"[AVISO] Erro ao ler microfone contínuo: {exc}")
                    break

                silence_limit_chunks = max(
                    1, int(round(clamp_silence(self._get_silence_seconds()) / chunk_seconds))
                )

                is_speech = (
                    self._vad.is_speech(chunk, currently_speaking=speaking)
                    if self._vad is not None
                    else False
                )

                if not speaking:
                    pre_roll.append(chunk)
                    if is_speech:
                        speaking = True
                        frames = list(pre_roll)
                        pre_roll.clear()
                        speech_chunks = 1
                        silence_chunks = 0
                        max_rms = _compute_rms_int16(chunk)
                        if speech_chunks >= VAD_START_CONFIRM_CHUNKS and not sent_listening:
                            send_command(self._ser, "L")
                            sent_listening = True
                else:
                    frames.append(chunk)
                    if is_speech:
                        speech_chunks += 1
                        silence_chunks = 0
                        rms = _compute_rms_int16(chunk)
                        if rms > max_rms:
                            max_rms = rms
                        if speech_chunks >= VAD_START_CONFIRM_CHUNKS and not sent_listening:
                            send_command(self._ser, "L")
                            sent_listening = True
                    else:
                        silence_chunks += 1

                    if silence_chunks >= silence_limit_chunks or len(frames) >= max_record_chunks:
                        vad_wait_s = silence_chunks * chunk_seconds
                        if speech_chunks >= min_speech_chunks and max_rms >= VAD_MIN_SPEECH_RMS:
                            audio_data = sr.AudioData(b"".join(frames), VAD_SAMPLE_RATE, 2)
                            self._gate.set_busy(True)
                            send_command(self._ser, "T")
                            self._queue.put(("voice_continuous", (audio_data, vad_wait_s), None))
                        elif sent_listening:
                            send_command(self._ser, "I")

                        pre_roll.clear()
                        barge_pre_roll.clear()
                        barge_speech_chunks = 0
                        barge_capturing = False
                        frames.clear()
                        speaking = False
                        sent_listening = False
                        speech_chunks = 0
                        silence_chunks = 0
                        max_rms = 0.0
                        if self._vad is not None:
                            self._vad.reset_states()
        finally:
            if sent_listening:
                send_command(self._ser, "I")
            if stream is not None:
                try:
                    stream.stop_stream()
                except Exception:
                    pass
                try:
                    stream.close()
                except Exception:
                    pass
            if pa is not None:
                try:
                    pa.terminate()
                except Exception:
                    pass
            with self._lifecycle_lock:
                self._stream_open = False


def build_thinking_config(model_name: str):
    """Configura thinking mínimo/desativado conforme a família do modelo Gemini."""
    if not hasattr(types, "ThinkingConfig"):
        return None
    low = (model_name or "").lower()
    try:
        if "2.5" in low:
            return types.ThinkingConfig(thinking_budget=0)
        if hasattr(types, "ThinkingLevel"):
            return types.ThinkingConfig(thinking_level=types.ThinkingLevel.MINIMAL)
        return types.ThinkingConfig(thinking_budget=0)
    except Exception:
        return None


def build_chat_config(
    mode: str,
    pc_control_enabled: bool = PC_CONTROL_DEFAULT,
    model_name: str = GEMINI_MODEL,
    thinking_config_enabled: bool = True,
    chess_mode: bool = CHESS_MODE_DEFAULT,
) -> types.GenerateContentConfig:
    """Constrói GenerateContentConfig para personalidade, thinking mínimo, tools de PC e xadrez (sob demanda)."""
    instruction = PERSONALITIES[mode]["system_instruction"]
    if chess_mode:
        instruction = instruction + CHESS_SYSTEM_ADDENDUM
    kwargs: dict[str, object] = {
        "system_instruction": instruction,
        "temperature": 0.7,
        "max_output_tokens": MAX_OUTPUT_TOKENS,
    }
    if thinking_config_enabled:
        thinking_cfg = build_thinking_config(model_name)
        if thinking_cfg is not None:
            kwargs["thinking_config"] = thinking_cfg
    tools: list[object] = []
    if pc_control_enabled:
        tools.extend(PC_TOOLS)
    if chess_mode:
        tools.extend(CHESS_TOOLS)
    if tools:
        kwargs["tools"] = tools
        kwargs["automatic_function_calling"] = types.AutomaticFunctionCallingConfig(
            disable=False,
            maximum_remote_calls=MAX_TOOL_REMOTE_CALLS,
        )
    return types.GenerateContentConfig(**kwargs)


def create_chat(
    client: genai.Client,
    model_name: str,
    mode: str,
    pc_control_enabled: bool = PC_CONTROL_DEFAULT,
    thinking_config_enabled: bool = True,
    chess_mode: bool = CHESS_MODE_DEFAULT,
):
    """Cria uma nova sessão de chat no Gemini preservando tools ativas (xadrez somente quando chess_mode=True)."""
    config = build_chat_config(
        mode=mode,
        pc_control_enabled=pc_control_enabled,
        model_name=model_name,
        thinking_config_enabled=thinking_config_enabled,
        chess_mode=chess_mode,
    )
    return client.chats.create(model=model_name, config=config)


def _is_plain_user_content(content) -> bool:
    """Retorna True se o item de histórico for uma mensagem 'user' sem function_response."""
    role = getattr(content, "role", None)
    if role != "user":
        return False
    parts = getattr(content, "parts", None) or []
    for part in parts:
        if getattr(part, "function_response", None) is not None:
            return False
    return True


def trim_chat_history(chat, max_turns: int = MAX_HISTORY_TURNS) -> None:
    """Mantém apenas as últimas max_turns interações no histórico sem quebrar chamadas de tool."""
    if chat is None or max_turns <= 0:
        return
    for attr in ("_curated_history", "_comprehensive_history"):
        history = getattr(chat, attr, None)
        if not isinstance(history, list) or not history:
            continue
        user_starts = [i for i, item in enumerate(history) if _is_plain_user_content(item)]
        if len(user_starts) > max_turns:
            cut_idx = user_starts[-max_turns]
            del history[:cut_idx]


def connect_arduino(port: str, baud: int) -> serial.Serial:
    """Abre a porta serial do Arduino, aguarda o boot/reset ('OI!') e envia 'I'."""
    print(f"Conectando ao Arduino em {port} ({baud} baud)...")
    ser = serial.Serial(port, baud, timeout=1, write_timeout=1)
    time.sleep(ARDUINO_BOOT_WAIT_SECONDS)
    ser.reset_input_buffer()
    ser.reset_output_buffer()
    send_command(ser, "I")
    print("Arduino conectado e pronto (estado: I).")
    return ser


def send_command(ser: Optional[serial.Serial], cmd: str) -> None:
    """Envia um comando de 1 caractere ASCII para o Arduino de forma thread-safe."""
    if ser is None or cmd not in VALID_COMMANDS:
        return
    with SERIAL_LOCK:
        if not ser.is_open:
            return
        try:
            ser.write(cmd.encode("ascii"))
            ser.flush()
        except serial.SerialException as exc:
            print(f"[AVISO] Falha ao enviar comando '{cmd}' na serial: {exc}")


def parse_response(text: str) -> tuple[str, str]:
    """Extrai a tag de emoção inicial e limpa markdown residual."""
    cleaned = (text or "").strip()
    match = re.match(r"^\s*\[([HAUECRWDKFNGPIQY])\]\s*(.*)$", cleaned, re.DOTALL | re.IGNORECASE)
    if match:
        tag = match.group(1).upper()
        spoken = match.group(2)
    else:
        tag = "I"
        spoken = cleaned

    spoken = re.sub(r"[*_`#]+", "", spoken)
    spoken = re.sub(r"\s+", " ", spoken).strip()
    return tag, spoken


def choose_varied_emotion_tag(raw_tag: str, state: RobotState) -> tuple[str, bool]:
    """Evita repetir a mesma emoção (ou [I]/[K]/[W] consecutivos), variando pelo pool do modo ativo."""
    tag = (raw_tag or "I").upper()
    should_vary = (
        (state.last_emotion_tag is not None and tag == state.last_emotion_tag)
        or (tag in {"I", "K", "W"} and tag == state.last_raw_tag)
    )
    if should_vary:
        pool = MODE_EMOTION_POOLS.get(state.mode, MODE_EMOTION_POOLS[DEFAULT_MODE])
        candidates = [t for t in pool if t != state.last_emotion_tag and t != tag]
        if not candidates:
            candidates = [t for t in pool if t != state.last_emotion_tag]
        chosen = random.choice(candidates) if candidates else tag
        was_varied = chosen != tag
    else:
        chosen = tag
        was_varied = False

    state.last_raw_tag = tag
    state.last_emotion_tag = chosen
    return chosen, was_varied


def sanitize_banner_text(text: str, max_length: int = BANNER_MAX_LENGTH) -> str:
    """Normaliza texto com unicodedata, remove acentos, mantém ASCII imprimível (32-126) e limita a 64 caracteres."""
    normalized = unicodedata.normalize("NFKD", text or "")
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii")
    printable = "".join(ch for ch in ascii_text if 32 <= ord(ch) <= 126)
    return printable.strip()[:max_length]


def send_banner(ser: Optional[serial.Serial], raw_text: str) -> Optional[str]:
    """Sanitiza e envia um banner customizado no formato '#<texto>\\n' para o Arduino."""
    clean = sanitize_banner_text(raw_text)
    if not clean:
        print("[AVISO] Texto do banner vazio. Use: /#SEU TEXTO")
        return None
    if ser is not None:
        with SERIAL_LOCK:
            if ser.is_open:
                try:
                    ser.write(f"#{clean}\n".encode("ascii"))
                    ser.flush()
                except serial.SerialException as exc:
                    print(f"[AVISO] Falha ao enviar banner na serial: {exc}")
                    return None
    print(f"[Arduino] Banner enviado: #{clean}")
    return clean


def send_eye_skin(ser: Optional[serial.Serial], mode: str) -> str:
    """Envia a skin de olhos correspondente à personalidade ('!0'..'!'3) para o Arduino."""
    skin = MODE_EYE_SKINS.get(mode, "!0")
    if ser is not None:
        with SERIAL_LOCK:
            if ser.is_open:
                try:
                    ser.write(skin.encode("ascii"))
                    ser.flush()
                except serial.SerialException as exc:
                    print(f"[AVISO] Falha ao enviar skin '{skin}' na serial: {exc}")
    print(f"[LED] Skin: {skin} ({mode})")
    return skin


def show_error_animation(ser: Optional[serial.Serial]) -> None:
    """Exibe a animação de erro 'X' por ERROR_DISPLAY_SECONDS e volta para 'I'."""
    send_command(ser, "X")
    time.sleep(ERROR_DISPLAY_SECONDS)
    send_command(ser, "I")


def switch_mode(
    state: RobotState,
    new_mode: str,
    client: Optional[genai.Client] = None,
    model_name: str = GEMINI_MODEL,
    ser: Optional[serial.Serial] = None,
):
    """Troca o modo ativo preservando pc_control_enabled, reinicia o chat e envia o banner."""
    mode_key = (new_mode or "").strip().lower()
    if mode_key not in PERSONALITIES:
        raise ValueError(f"Modo inválido: '{new_mode}'")

    state.mode = mode_key
    new_chat = (
        create_chat(
            client,
            model_name,
            mode_key,
            pc_control_enabled=state.pc_control_enabled,
            thinking_config_enabled=state.thinking_config_enabled,
            chess_mode=state.chess_mode,
        )
        if client is not None
        else None
    )
    send_eye_skin(ser, mode_key)
    send_banner(ser, PERSONALITIES[mode_key]["banner"])
    pc_label = "ON" if state.pc_control_enabled else "OFF"
    xz_label = "ON" if state.chess_mode else "OFF"
    print(
        f"[Modo] Ativo: {mode_key} | Pitch: {state.active_pitch()} | "
        f"Voz: {state.active_voice_name()} | Vel: {format_speed(state.speech_speed)} "
        f"({state.active_rate_str()}) | PC: {pc_label} | Xadrez: {xz_label}"
    )
    return new_chat


def set_chess_mode(
    enabled: bool,
    state: RobotState,
    client: Optional[genai.Client],
    ser: Optional[serial.Serial],
    chat,
):
    """Liga ou desliga o modo xadrez sob demanda (fechando Stockfish ao desligar)."""
    if enabled:
        state.chess_mode = True
        new_chat = (
            create_chat(
                client,
                GEMINI_MODEL,
                state.mode,
                pc_control_enabled=state.pc_control_enabled,
                thinking_config_enabled=state.thinking_config_enabled,
                chess_mode=True,
            )
            if client is not None
            else chat
        )
        send_banner(ser, "XADREZ")
        motor_status = (
            f"Stockfish detectado ({CHESS_MANAGER.engine_path.name})"
            if CHESS_MANAGER.engine_available()
            else "Stockfish não encontrado (modo tabuleiro/PubAPI)"
        )
        print(f"[Xadrez] ATIVADO | {motor_status} | Nível: {CHESS_MANAGER.difficulty}")
        return new_chat

    CHESS_MANAGER.close_engine()
    state.chess_mode = False
    state.chess_fast_mode = False
    PC_STATE.clear_pending_banner()
    new_chat = (
        create_chat(
            client,
            GEMINI_MODEL,
            state.mode,
            pc_control_enabled=state.pc_control_enabled,
            thinking_config_enabled=state.thinking_config_enabled,
            chess_mode=False,
        )
        if client is not None
        else chat
    )
    print("[Xadrez] DESATIVADO. Stockfish encerrado e tools removidas do chat normal.")
    return new_chat


def execute_fast_chess_move(
    lance_text: str,
    ser: Optional[serial.Serial],
    state: RobotState,
    gate: Optional[AudioGate] = None,
    vad_s: float = 0.0,
    stt_s: float = 0.0,
) -> None:
    """Executa lance direto via python-chess + Stockfish sem chamar o Gemini."""
    send_command(ser, "T")
    res = CHESS_MANAGER.play_user_move(lance_text)
    print("\n" + str(res["board_ascii"]))
    msg = str(res["message"])
    print(f"Rogerinho (xadrez rápido) [{'H' if res['ok'] else 'X'}]: {msg}")
    tts_first_s = speak_text(
        msg,
        state=state,
        on_audio_start=lambda: send_command(ser, "S"),
        gate=gate,
    )
    print(format_perf_line(vad_s, stt_s, 0.0, tts_first_s))
    if gate is not None and gate.was_interrupted():
        gate.clear_barge_in()
        return
    banner = res.get("banner")
    if banner:
        send_command(ser, "I")
        send_banner(ser, str(banner))
        time.sleep(PENDING_BANNER_DISPLAY_SECONDS)
    elif res.get("is_check"):
        send_command(ser, "0")
        time.sleep(EMOTION_DISPLAY_SECONDS)
        send_command(ser, "I")
    else:
        send_command(ser, "I")
    if gate is not None:
        gate.start_cooldown(POST_TTS_COOLDOWN_SECONDS)


def _parse_spoken_number(raw: str) -> Optional[float]:
    """Converte texto numérico falado (ex.: '1,6', '1.4', '1 ponto 2') em float."""
    cleaned = raw.strip().replace(" ponto ", ".").replace(" virgula ", ".").replace(",", ".")
    cleaned = re.sub(r"\s+", "", cleaned)
    try:
        return float(cleaned)
    except ValueError:
        return None


def parse_pause_command(text: str) -> bool:
    """Detecta comandos explícitos de voz para pausar a escuta contínua."""
    normalized = normalize_voice_text(text)
    if not normalized:
        return False
    if re.match(
        r"^(?:quem|o que|qual|quais|como|por que|porque|quando|onde|sera que|"
        r"voce sabe|me explica|explique)\b",
        normalized,
    ):
        return False
    patterns = (
        r"\bpar[ae]r?\s+de\s+ouvir\b",
        r"\brogerinho\s+paus[ae]\b",
        r"\bpaus[ae]\s+rogerinho\b",
        r"\bpaus[ae]r?\s+(?:o\s+)?microfone\b",
        r"\bdesativ[ae]r?\s+(?:a\s+)?escuta\b",
        r"\bmut[ae]r?\s+(?:o\s+)?microfone\b",
    )
    return any(re.search(pat, normalized) for pat in patterns)


def apply_name_filter(text: str, active_mode: str) -> Optional[str]:
    """Filtra frases que não mencionam o nome do robô e remove apenas o vocativo inicial."""
    original = (text or "").strip()
    if not original:
        return None

    normalized = normalize_voice_text(original)
    names = ["rogerinho"]
    if active_mode == "jarvis":
        names.append("jarvis")
    name_regex = "|".join(names)

    if not re.search(rf"\b(?:{name_regex})\b", normalized):
        return None

    stripped = re.sub(
        rf"^\s*(?:(?:ei|oi|olá|ola|fala|ok|hey)\s+)?(?:{name_regex})\b[\s,;:!\-]*",
        "",
        original,
        count=1,
        flags=re.IGNORECASE,
    ).strip()
    return stripped if stripped else original


def parse_voice_command(text: str) -> Optional[tuple[str, object]]:
    """Intercepta comandos explícitos de voz para modo, voz e velocidade sem disparar em conversa comum."""
    normalized = normalize_voice_text(text)
    if not normalized:
        return None

    body = re.sub(r"^(?:(?:ei|oi|ola|fala)\s+)?rogerinho\s+", "", normalized).strip()
    if not body:
        return None

    if re.match(
        r"^(?:quem|o que|qual|quais|como|por que|porque|quando|onde|sera que|"
        r"voce sabe|voce conhece|me explica|explique|fale sobre|fala sobre|conta sobre)\b",
        body,
    ):
        return None

    # 0. Gatilhos explícitos de modo xadrez
    if re.search(
        r"\b(?:vamos\s+jogar\s+xadrez|modo\s+xadrez|ativ[ae]r?\s+(?:o\s+)?xadrez|"
        r"abr[ie]r?\s+(?:o\s+)?xadrez|inici[ae]r?\s+(?:o\s+)?xadrez)\b",
        body,
    ):
        return ("chess_mode", True)

    if re.search(
        r"\b(?:sair\s+do\s+xadrez|fech[ae]r?\s+(?:o\s+)?xadrez|"
        r"desativ[ae]r?\s+(?:o\s+)?xadrez|encerr[ae]r?\s+(?:o\s+)?xadrez)\b",
        body,
    ):
        return ("chess_mode", False)

    mode_match = re.search(
        r"\bmodo\s+(?:do\s+|da\s+|de\s+)?(rogerinho|padrao|jarvis|hype|zoeira)\b",
        body,
    ) or re.search(
        r"\b(?:ativar|ativa|ative|muda|mudar|mude|troca|trocar|troque|entra|entrar|entre|"
        r"volta|voltar|volte|coloca|colocar|coloque|bota|botar|poe|por|liga|ligar|ligue)\s+"
        r"(?:(?:para\s+o|para\s+a|para|pro|pra|no|na|em|ao|o|a)\s+)?(?:modo\s+)?"
        r"(rogerinho|padrao|jarvis|hype|zoeira)\b",
        body,
    )
    if mode_match:
        target = mode_match.group(1)
        if target == "padrao":
            target = "rogerinho"
        return ("mode", target)

    voice_match = re.match(
        r"^(?:por\s+favor\s+)?voz\s+(feminina|masculina|offline|online)(?:\s+(?:por\s+favor|agora))?$",
        body,
    ) or re.search(
        r"\b(?:ativar|ativa|ative|muda|mudar|mude|troca|trocar|troque|coloca|colocar|coloque|"
        r"bota|botar|poe|por|usa|usar|use|liga|ligar|ligue|volta|voltar)\s+"
        r"(?:(?:para\s+a|para\s+o|para|pro|pra|a|o)\s+)?voz\s+"
        r"(feminina|masculina|offline|online)\b",
        body,
    )
    if voice_match:
        voice_map = {
            "feminina": "fem",
            "masculina": "masc",
            "offline": "offline",
            "online": "online",
        }
        return ("voice", voice_map[voice_match.group(1)])

    if re.search(
        r"\b(?:fala|fale|falar)\s+(?:um\s+pouco\s+)?mais\s+rapido\b|"
        r"\b(?:aumenta|aumentar|aumente|sobe|subir)\s+(?:a\s+)?velocidade\b",
        body,
    ):
        return ("speed_delta", SPEECH_SPEED_STEP)

    if re.search(
        r"\b(?:fala|fale|falar)\s+(?:um\s+pouco\s+)?mais\s+devagar\b|"
        r"\b(?:diminui|diminuir|diminua|abaixa|abaixar|reduz|reduzir)\s+(?:a\s+)?velocidade\b",
        body,
    ):
        return ("speed_delta", -SPEECH_SPEED_STEP)

    if re.match(
        r"^(?:por\s+favor\s+)?velocidade\s+(?:normal|padrao)(?:\s+(?:por\s+favor|agora))?$",
        body,
    ) or re.search(
        r"\b(?:coloca|colocar|muda|mudar|troca|trocar|volta|voltar|deixa|deixar|"
        r"ajusta|ajustar|poe|por|bota|botar)\s+(?:(?:para\s+a|para|pra|em|na|a)\s+)?"
        r"velocidade\s+(?:normal|padrao)\b",
        body,
    ):
        return ("speed_set", 1.0)

    speed_num_pattern = r"(\d+(?:[.,]\d+)?|\d+\s+(?:ponto|virgula)\s+\d+)"
    speed_match = re.match(
        rf"^(?:por\s+favor\s+)?velocidade\s+(?:em\s+|para\s+|pra\s+|no\s+)?{speed_num_pattern}"
        r"(?:\s*(?:x|vezes))?(?:\s+(?:por\s+favor|agora))?$",
        body,
    ) or re.search(
        r"\b(?:coloca|colocar|muda|mudar|troca|trocar|volta|voltar|deixa|deixar|"
        r"ajusta|ajustar|poe|por|bota|botar|define|definir)\s+"
        rf"(?:(?:a|para\s+a|para|pra|em|na)\s+)?velocidade\s+(?:em\s+|para\s+|pra\s+|no\s+)?{speed_num_pattern}"
        r"(?:\s*(?:x|vezes))?\b",
        body,
    )
    if speed_match:
        value = _parse_spoken_number(speed_match.group(1))
        if value is not None and MIN_SPEECH_SPEED <= value <= MAX_SPEECH_SPEED:
            return ("speed_set", round(value, 2))

    # 4. Comandos de voz diretos para animações e brilho da matriz de LED
    return parse_matrix_voice_command(body)


_MATRIX_ACTION_PREFIX = (
    r"\b(?:mostra|mostrar|mostre|coloca|colocar|coloque|bota|botar|bote|"
    r"poe|por|ativa|ativar|ative|liga|ligar|ligue|muda\s+para|mudar\s+para|"
    r"muda\s+pra|mudar\s+pra|muda\s+pro|mudar\s+pro|troca\s+para|troca\s+pra|"
    r"quero\s+ver|faz\s+cara\s+de|faz\s+rosto\s+de|faz\s+a\s+cara\s+de|fica|"
    r"entra\s+em|volta\s+ao|voltar\s+ao|volta\s+pro|voltar\s+pro)\b"
)

_MATRIX_DISPLAY_ONLY_PREFIX = (
    r"\b(?:mostra|mostrar|mostre|bota|botar|bote|coloca|colocar|coloque|"
    r"poe|por|quero\s+ver)\b"
)

_MATRIX_VOICE_ITEMS: tuple[tuple[str, str, str], ...] = (
    # (regex do termo, comando ASCII, confirmação curta falada)
    (r"\bpac\s*man\b", "J", "Bora de Pac-Man!"),
    (r"\bfoguete\b", "6", "Decolando foguete!"),
    (r"\b(?:notas?\s+musica(?:l|is)|musica)\b", "7", "Solta o som!"),
    (r"\bfantasminha\b|\bfantasma\b", "8", "Buu! Fantasma na área."),
    (r"\b(?:ampulheta|tempo)\b", "9", "Mostrando a ampulheta."),
    (r"\b(?:chuva\s+matrix|matrix)\b", "G", "Modo Matrix na tela."),
    (r"\b(?:equalizador|festa)\b", "P", "Bora pra festa!"),
    (r"\b(?:radar|scanner)\b", "O", "Ligando o radar."),
    (r"\bbateria\b", "B", "Mostrando bateria."),
    (r"\b(?:fogo|laser)\b", "F", "Fogo máximo!"),
    (r"\b(?:glitch|bug)\b", "N", "Eita, deu glitch!"),
    (r"\b(?:coracoes|coracao|apaixonado)\b", "C", "Só amor na tela."),
    (r"\b(?:oculos|cool|estiloso)\b", "K", "Estilo ligado."),
    (r"\b(?:feliz|sorriso)\b", "H", "Sorriso ativado!"),
    (r"\b(?:bravo|raiva)\b", "A", "Agora fiquei bravo!"),
    (r"\bsurpreso\b", "U", "Uau, que surpresa!"),
    (r"\btriste\b", "E", "Carinha triste."),
    (r"\b(?:rindo|risada)\b", "R", "Dando risada!"),
    (r"\b(?:piscadinha|pisca)\b", "W", "Aquela piscadinha."),
    (r"\bdesconfiado\b", "D", "Hmm, desconfiado."),
    (r"\b(?:duvida|interrogacao)\b", "Q", "Modo dúvida."),
    (r"\b(?:estrelinhas?|estrelas?)\b", "Y", "Olhos de estrelinha!"),
    (r"\b(?:dormir|dorme|soneca)\b", "Z", "Modo soneca."),
    (r"\b(?:hora\s+do\s+cafe|cafe)\b", "4", "Hora do café!"),
    (r"\b(?:check|ok|vitoria)\b", "V", "Tudo certo!"),
    (r"\b(?:rosto\s+normal|volta\s+ao\s+normal|normal|ocioso)\b", "I", "Voltando ao normal."),
)


def parse_matrix_voice_command(body: str) -> Optional[tuple[str, object]]:
    """Reconhece comandos explícitos de voz para brilho e animações da matriz de LED."""
    if not body:
        return None

    # Brilho
    if re.search(r"\bbrilho\s+(?:no\s+)?maximo\b", body):
        return ("matrix_brightness", ("+", 7, "Brilho no máximo."))
    if re.search(r"\bbrilho\s+(?:no\s+)?minimo\b", body):
        return ("matrix_brightness", ("-", 7, "Brilho no mínimo."))
    if re.search(r"\b(?:aument[ae]r?\s+(?:o\s+)?brilho|mais\s+brilho|brilho\s+mais\s+alto)\b", body):
        return ("matrix_brightness", ("+", 1, "Brilho aumentado."))
    if re.search(r"\b(?:diminu[ir]?\s+(?:o\s+)?brilho|abaix[ae]r?\s+(?:o\s+)?brilho|menos\s+brilho|brilho\s+mais\s+baixo)\b", body):
        return ("matrix_brightness", ("-", 1, "Brilho diminuído."))

    # Xadrez na tela (somente verbos explícitos de exibição para não conflitar com 'vamos jogar xadrez')
    if re.search(_MATRIX_DISPLAY_ONLY_PREFIX, body) and re.search(r"\bxadrez\b", body):
        return ("matrix_cmd", ("0", "Mostrando xadrez na tela!"))

    # Frases inequívocas sem verbo
    if re.match(r"^(?:volta\s+ao\s+normal|rosto\s+normal)$", body):
        return ("matrix_cmd", ("I", "Voltando ao normal."))
    if re.match(r"^hora\s+do\s+cafe$", body):
        return ("matrix_cmd", ("4", "Hora do café!"))
    if re.match(r"^vai\s+dormir$", body):
        return ("matrix_cmd", ("Z", "Modo soneca."))

    # Demais animações/expressões exigem verbo explícito de ação visual
    if not re.search(_MATRIX_ACTION_PREFIX, body):
        return None

    for pattern, cmd_char, confirm in _MATRIX_VOICE_ITEMS:
        if re.search(pattern, body):
            return ("matrix_cmd", (cmd_char, confirm))

    return None


def apply_voice_option(state: RobotState, opt: str) -> None:
    """Aplica uma opção de voz ('masc', 'fem', 'online', 'offline') ao estado ativo."""
    if opt in ("masc", "fem"):
        state.voice_gender = opt
        state.custom_voice = None
        state.voice_engine = "online"
        if not (HAS_EDGE_TTS and HAS_PYGAME):
            print("[AVISO] edge-tts/pygame indisponível; mantendo fallback offline (pyttsx3).")
        print(
            f"[Voz] Perfil '{opt}' selecionado | Motor: {state.effective_engine_label()} "
            f"| Voz: {state.active_voice_name()} | Pitch: {state.active_pitch()}"
        )
        return
    if opt in ("online", "offline"):
        state.voice_engine = opt
        if opt == "online" and not (HAS_EDGE_TTS and HAS_PYGAME):
            print("[AVISO] edge-tts/pygame indisponível; usando fallback offline (pyttsx3).")
        print(
            f"[Voz] Motor: {state.effective_engine_label()} | Voz: {state.active_voice_name()} "
            f"| Pitch: {state.active_pitch()}"
        )
        return
    raise ValueError(f"Opção de voz inválida: '{opt}'")


def set_continuous_listen(
    enabled: bool,
    state: RobotState,
    listener: Optional[ContinuousListener],
) -> bool:
    """Ativa ou desativa a escuta contínua garantindo apenas uma stream PyAudio por vez."""
    if enabled:
        if listener is None:
            print("[AVISO] Listener de escuta contínua não inicializado.")
            state.continuous_listen = False
            return False
        started = listener.start()
        state.continuous_listen = started
        if started:
            state.vad_name = listener.vad_name
            print(f"[Escuta] Contínua ATIVADA ({state.vad_name}, silêncio={state.silence_seconds:.2f}s). Basta falar!")
        else:
            print("[Escuta] Não foi possível ativar escuta contínua; mantendo modo manual.")
        return started

    if listener is not None:
        listener.stop()
    state.continuous_listen = False
    print("[Escuta] Contínua DESATIVADA. Modo manual ativo (ENTER = microfone, texto = enviar).")
    return False


def execute_voice_command(
    ser: Optional[serial.Serial],
    voice_cmd: tuple[str, object],
    state: RobotState,
    client: Optional[genai.Client],
    chat,
):
    """Executa um comando de voz interceptado (modo, voz ou velocidade) localmente."""
    kind, value = voice_cmd

    if kind == "matrix_cmd":
        cmd_char, confirm_text = value  # type: ignore[misc]
        print(f"[LED] Comando por voz: {cmd_char}")
        print(f"Rogerinho ({state.mode}) [{cmd_char}]: {confirm_text}")
        speak_text(str(confirm_text), state=state, on_audio_start=lambda: send_command(ser, "S"))
        send_command(ser, str(cmd_char))
        return chat

    if kind == "matrix_brightness":
        cmd_char, repeat, confirm_text = value  # type: ignore[misc]
        count = max(1, int(repeat))
        for i in range(count):
            send_command(ser, str(cmd_char))
            if i + 1 < count:
                time.sleep(0.02)
        print(f"[LED] Brilho por voz: {cmd_char} x{count}")
        print(f"Rogerinho ({state.mode}) [I]: {confirm_text}")
        speak_text(str(confirm_text), state=state, on_audio_start=lambda: send_command(ser, "S"))
        send_command(ser, "I")
        return chat

    if kind == "chess_mode":
        enabled = bool(value)
        chat = set_chess_mode(enabled, state, client, ser, chat)
        confirm_text = (
            "Modo xadrez ativado! Quer começar de brancas ou de pretas?"
            if enabled
            else "Saindo do xadrez e encerrando o motor. Voltamos ao papo normal!"
        )
        tag = "G" if enabled else "I"
        print(f"Rogerinho ({state.mode}) [{tag}]: {confirm_text}")
        speak_text(confirm_text, state=state, on_audio_start=lambda: send_command(ser, "S"))
        if enabled:
            send_command(ser, "I")
            send_banner(ser, "XADREZ")
            time.sleep(PENDING_BANNER_DISPLAY_SECONDS)
        else:
            send_command(ser, "I")
        return chat

    if kind == "mode":
        target_mode = str(value)
        chat = switch_mode(state, target_mode, client=client, model_name=GEMINI_MODEL, ser=ser)
        tag, confirm_text = MODE_VOICE_CONFIRMATIONS[target_mode]
        print(f"Rogerinho ({state.mode}) [{tag}]: {confirm_text}")
        speak_text(confirm_text, state=state, on_audio_start=lambda: send_command(ser, "S"))
        if tag in EMOTION_TAGS:
            send_command(ser, tag)
            time.sleep(EMOTION_DISPLAY_SECONDS)
        send_command(ser, "I")
        return chat

    if kind == "voice":
        opt = str(value)
        apply_voice_option(state, opt)
        confirm_text = VOICE_OPTION_CONFIRMATIONS[opt]
        print(f"Rogerinho ({state.mode}) [H]: {confirm_text}")
        speak_text(confirm_text, state=state, on_audio_start=lambda: send_command(ser, "S"))
        send_command(ser, "I")
        return chat

    if kind in ("speed_delta", "speed_set"):
        if kind == "speed_delta":
            state.speech_speed = round(clamp_speed(state.speech_speed + float(value)), 2)
        else:
            state.speech_speed = round(clamp_speed(float(value)), 2)
        formatted = format_speed(state.speech_speed)
        print(f"[Velocidade] Atualizada para {formatted} ({state.active_rate_str()}).")
        spoken_num = formatted.rstrip("x").replace(".", " vírgula ")
        confirm_text = f"Velocidade ajustada para {spoken_num}."
        print(f"Rogerinho ({state.mode}) [I]: {confirm_text}")
        speak_text(confirm_text, state=state, on_audio_start=lambda: send_command(ser, "S"))
        send_command(ser, "I")
        return chat

    return chat


def find_pt_br_voice(engine: pyttsx3.Engine) -> Optional[str]:
    """Procura uma voz pt-BR instalada no Windows (SAPI5)."""
    try:
        voices = engine.getProperty("voices") or []
    except Exception:
        return None

    for voice in voices:
        parts = [
            str(getattr(voice, "id", "") or ""),
            str(getattr(voice, "name", "") or ""),
        ]
        langs = getattr(voice, "languages", None) or []
        for lang in langs:
            if isinstance(lang, bytes):
                parts.append(lang.decode("utf-8", errors="ignore"))
            else:
                parts.append(str(lang))
        haystack = " ".join(parts).lower()
        if any(keyword in haystack for keyword in PT_BR_KEYWORDS):
            return voice.id
    return None


async def _collect_edge_tts_audio(text: str, voice: str, rate: str, pitch: str) -> bytes:
    """Coleta os bytes MP3 gerados pelo edge-tts em memória (API assíncrona in-process)."""
    communicate = edge_tts.Communicate(text=text, voice=voice, rate=rate, pitch=pitch)
    chunks: list[bytes] = []
    async for chunk in communicate.stream():
        if chunk.get("type") == "audio" and chunk.get("data"):
            chunks.append(chunk["data"])
    audio_bytes = b"".join(chunks)
    if not audio_bytes:
        raise RuntimeError("edge-tts não retornou dados de áudio.")
    return audio_bytes


def synthesize_edge_tts_bytes(
    text: str,
    voice: str,
    rate: str,
    pitch: str,
    timeout: float = EDGE_TTS_TIMEOUT_SECONDS,
) -> bytes:
    """Executa a síntese neural edge-tts in-process com timeout curto e retorna bytes MP3."""
    if not HAS_EDGE_TTS:
        raise RuntimeError("edge-tts não está instalado.")

    async def _run() -> bytes:
        return await asyncio.wait_for(
            _collect_edge_tts_audio(text=text, voice=voice, rate=rate, pitch=pitch),
            timeout=timeout,
        )

    return asyncio.run(_run())


def _play_mp3_bytes_pygame(
    audio_bytes: bytes,
    on_audio_start: Optional[Callable[[], None]] = None,
    cancel_event: Optional[threading.Event] = None,
) -> None:
    """Reproduz MP3 via pygame.mixer (mantendo mixer inicializado) com suporte a barge-in."""
    if not HAS_PYGAME:
        raise RuntimeError("pygame não está instalado.")

    if not pygame.mixer.get_init():
        pygame.mixer.init()

    temp_path: Optional[str] = None
    try:
        try:
            pygame.mixer.music.load(io.BytesIO(audio_bytes), "mp3")
        except Exception:
            fd, temp_path = tempfile.mkstemp(suffix=".mp3")
            with os.fdopen(fd, "wb") as tmp:
                tmp.write(audio_bytes)
            pygame.mixer.music.load(temp_path)

        if cancel_event is not None and cancel_event.is_set():
            return
        if on_audio_start is not None:
            on_audio_start()
        pygame.mixer.music.play()

        while pygame.mixer.music.get_busy():
            if cancel_event is not None and cancel_event.is_set():
                pygame.mixer.music.stop()
                break
            time.sleep(0.02)
    finally:
        try:
            pygame.mixer.music.stop()
        except Exception:
            pass
        try:
            pygame.mixer.music.unload()
        except Exception:
            pass
        if temp_path and os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except OSError:
                pass


def _speak_offline_pyttsx3(
    text: str,
    speed: float = SPEECH_SPEED,
    on_audio_start: Optional[Callable[[], None]] = None,
    gate: Optional[AudioGate] = None,
) -> None:
    """Fala o texto offline recriando o engine pyttsx3 a cada chamada (com suporte a barge-in)."""
    engine = None
    try:
        engine = pyttsx3.init()
        voice_id = find_pt_br_voice(engine)
        if voice_id:
            engine.setProperty("voice", voice_id)
        base_rate = engine.getProperty("rate") or 200
        engine.setProperty("rate", max(80, int(round(base_rate * clamp_speed(speed)))))

        if gate is not None:
            gate.register_offline_engine(engine)
        if on_audio_start is not None:
            on_audio_start()
        if gate is not None and gate.was_interrupted():
            return
        engine.say(text)
        engine.runAndWait()
    except Exception as exc:
        print(f"[AVISO] Erro na síntese de voz offline (pyttsx3): {exc}")
    finally:
        if gate is not None:
            gate.clear_offline_engine()
        if engine is not None:
            try:
                engine.stop()
            except Exception:
                pass
            del engine


def speak_text(
    text: str,
    state: Optional[RobotState] = None,
    on_audio_start: Optional[Callable[[], None]] = None,
    voice_override: Optional[str] = None,
    gate: Optional[AudioGate] = None,
) -> float:
    """Fala com pipeline de frases via edge-tts (BytesIO), suporte a barge-in e fallback pyttsx3.

    Retorna o tempo (segundos) até o primeiro áudio efetivamente começar a tocar.
    """
    if not text:
        return 0.0

    active_state = state or RobotState()
    t_start = time.monotonic()
    first_audio_s: Optional[float] = None
    started = False
    cancel_event = gate.barge_in_event if gate is not None else None

    def _notify_start() -> None:
        nonlocal started, first_audio_s
        if not started:
            started = True
            first_audio_s = time.monotonic() - t_start
            if gate is not None:
                gate.begin_speaking()
            if on_audio_start is not None:
                on_audio_start()

    try:
        use_online = (
            (voice_override is not None or active_state.voice_engine == "online")
            and HAS_EDGE_TTS
            and HAS_PYGAME
        )
        if use_online:
            voice = voice_override or active_state.active_voice_name()
            rate = active_state.active_rate_str()
            pitch = active_state.active_pitch()
            sentences = split_sentences_for_tts(text)
            try:
                first_bytes = synthesize_edge_tts_bytes(
                    text=sentences[0],
                    voice=voice,
                    rate=rate,
                    pitch=pitch,
                    timeout=EDGE_TTS_TIMEOUT_SECONDS,
                )
                if len(sentences) == 1:
                    _play_mp3_bytes_pygame(
                        first_bytes,
                        on_audio_start=_notify_start,
                        cancel_event=cancel_event,
                    )
                    return first_audio_s if first_audio_s is not None else (time.monotonic() - t_start)

                with ThreadPoolExecutor(max_workers=1) as pool:
                    next_future = pool.submit(
                        synthesize_edge_tts_bytes,
                        sentences[1],
                        voice,
                        rate,
                        pitch,
                        EDGE_TTS_TIMEOUT_SECONDS,
                    )
                    _play_mp3_bytes_pygame(
                        first_bytes,
                        on_audio_start=_notify_start,
                        cancel_event=cancel_event,
                    )

                    if gate is not None and gate.was_interrupted():
                        next_future.cancel()
                        return first_audio_s if first_audio_s is not None else (time.monotonic() - t_start)

                    for idx in range(1, len(sentences)):
                        if gate is not None and gate.was_interrupted():
                            next_future.cancel()
                            break
                        audio_bytes = next_future.result()
                        if gate is not None and gate.was_interrupted():
                            break
                        if idx + 1 < len(sentences):
                            next_future = pool.submit(
                                synthesize_edge_tts_bytes,
                                sentences[idx + 1],
                                voice,
                                rate,
                                pitch,
                                EDGE_TTS_TIMEOUT_SECONDS,
                            )
                        _play_mp3_bytes_pygame(
                            audio_bytes,
                            on_audio_start=None,
                            cancel_event=cancel_event,
                        )

                return first_audio_s if first_audio_s is not None else (time.monotonic() - t_start)
            except Exception as exc:
                if gate is not None and gate.was_interrupted():
                    return first_audio_s if first_audio_s is not None else (time.monotonic() - t_start)
                print(f"[AVISO] edge-tts falhou ({exc}). Usando fallback offline (pyttsx3).")
                if started:
                    return first_audio_s if first_audio_s is not None else (time.monotonic() - t_start)

        _speak_offline_pyttsx3(
            text,
            speed=active_state.speech_speed,
            on_audio_start=_notify_start,
            gate=gate,
        )
        return first_audio_s if first_audio_s is not None else (time.monotonic() - t_start)
    finally:
        if gate is not None:
            gate.end_speaking()


def _listen_with_sounddevice(
    timeout: float = 6.0,
    phrase_time_limit: float = 12.0,
    sample_rate: int = 16000,
    silence_duration: float = 0.55,
    ambient_duration: float = 0.4,
) -> sr.AudioData:
    """Alternativa de captura de microfone usando sounddevice + numpy quando PyAudio não está disponível."""
    block_duration = 0.1
    block_size = int(sample_rate * block_duration)
    ambient_blocks = max(1, int(ambient_duration / block_duration))
    max_silence_blocks = max(1, int(silence_duration / block_duration))
    wait_blocks = max(1, int(timeout / block_duration))
    max_phrase_blocks = max(1, int(phrase_time_limit / block_duration))

    ambient_rms: list[float] = []
    frames: list[bytes] = []
    speaking = False
    silence_blocks = 0
    threshold = 300.0

    with sd.InputStream(
        samplerate=sample_rate,
        channels=1,
        dtype="int16",
        blocksize=block_size,
    ) as stream:
        for _ in range(ambient_blocks):
            data, _ = stream.read(block_size)
            rms = float(np.sqrt(np.mean(data.astype(np.float32) ** 2)))
            ambient_rms.append(rms)

        baseline = float(np.mean(ambient_rms)) if ambient_rms else 100.0
        threshold = max(250.0, baseline * 2.5)

        for _ in range(wait_blocks):
            data, _ = stream.read(block_size)
            rms = float(np.sqrt(np.mean(data.astype(np.float32) ** 2)))
            if rms >= threshold:
                speaking = True
                frames.append(data.tobytes())
                break

        if not speaking:
            raise sr.WaitTimeoutError("Nenhuma fala detectada dentro do tempo limite.")

        for _ in range(max_phrase_blocks):
            data, _ = stream.read(block_size)
            frames.append(data.tobytes())
            rms = float(np.sqrt(np.mean(data.astype(np.float32) ** 2)))
            if rms < threshold:
                silence_blocks += 1
                if silence_blocks >= max_silence_blocks:
                    break
            else:
                silence_blocks = 0

    return sr.AudioData(b"".join(frames), sample_rate, 2)


def listen_microphone(recognizer: sr.Recognizer, silence_seconds: float = VAD_SILENCE_DEFAULT_SECONDS) -> sr.AudioData:
    """Captura áudio do microfone no modo manual via PyAudio (preferencial) ou sounddevice."""
    if HAS_PYAUDIO:
        recognizer.pause_threshold = clamp_silence(silence_seconds)
        with sr.Microphone() as source:
            recognizer.adjust_for_ambient_noise(source, duration=0.4)
            return recognizer.listen(source, timeout=6, phrase_time_limit=12)
    if HAS_SOUNDDEVICE:
        return _listen_with_sounddevice(
            timeout=6.0,
            phrase_time_limit=12.0,
            silence_duration=clamp_silence(silence_seconds),
        )
    raise RuntimeError(
        "Nenhum backend de áudio disponível. Instale 'pyaudio' ou 'sounddevice' + 'numpy'."
    )


def process_ai_turn(
    user_text: str,
    ser: Optional[serial.Serial],
    state: RobotState,
    chat,
    client: Optional[genai.Client] = None,
    gate: Optional[AudioGate] = None,
    vad_s: float = 0.0,
    stt_s: float = 0.0,
):
    """Envia texto ao Gemini, fala em pipeline com sincronia 'T'->'S' e imprime '[PERF]'."""
    send_command(ser, "T")
    PC_STATE.clear_pending_banner()
    PC_STATE.clear_pending_chess_check()
    PC_STATE.begin_user_turn(user_text)

    interrupted = False
    try:
        trim_chat_history(chat, max_turns=MAX_HISTORY_TURNS)
        llm_start = time.monotonic()
        try:
            response = chat.send_message(user_text)
        except Exception as exc:
            err_msg = str(exc).lower()
            if state.thinking_config_enabled and client is not None and "thinking" in err_msg:
                print("[AVISO] Modelo/SDK não aceitou thinking_config; recriando chat sem thinking_config.")
                state.thinking_config_enabled = False
                chat = create_chat(
                    client,
                    GEMINI_MODEL,
                    state.mode,
                    pc_control_enabled=state.pc_control_enabled,
                    thinking_config_enabled=False,
                    chess_mode=state.chess_mode,
                )
                try:
                    response = chat.send_message(user_text)
                except Exception as retry_exc:
                    print(f"[ERRO] Falha ao chamar a API do Gemini: {retry_exc}")
                    PC_STATE.clear_pending_banner()
                    PC_STATE.clear_pending_chess_check()
                    show_error_animation(ser)
                    return chat
            else:
                print(f"[ERRO] Falha ao chamar a API do Gemini: {exc}")
                PC_STATE.clear_pending_banner()
                PC_STATE.clear_pending_chess_check()
                show_error_animation(ser)
                return chat

        llm_s = time.monotonic() - llm_start
        trim_chat_history(chat, max_turns=MAX_HISTORY_TURNS)

        raw_reply = (getattr(response, "text", None) or "").strip()
        if not raw_reply:
            print("[AVISO] A IA retornou uma resposta vazia ou bloqueada.")
            PC_STATE.clear_pending_banner()
            PC_STATE.clear_pending_chess_check()
            show_error_animation(ser)
            return chat

        tag, spoken_text = parse_response(raw_reply)
        if not spoken_text:
            print("[AVISO] A IA retornou uma resposta vazia ou bloqueada.")
            PC_STATE.clear_pending_banner()
            PC_STATE.clear_pending_chess_check()
            show_error_animation(ser)
            return chat

        print(f"Rogerinho ({state.mode}) [{tag}]: {spoken_text}")
        tts_first_s = speak_text(
            spoken_text,
            state=state,
            on_audio_start=lambda: send_command(ser, "S"),
            gate=gate,
        )
        print(format_perf_line(vad_s, stt_s, llm_s, tts_first_s))

        if gate is not None and gate.was_interrupted():
            interrupted = True
            PC_STATE.clear_pending_banner()
            PC_STATE.clear_pending_chess_check()
            gate.clear_barge_in()
            return chat

        pending_banner = PC_STATE.pop_pending_banner()
        pending_check = PC_STATE.pop_pending_chess_check()
        if pending_banner:
            send_command(ser, "I")
            send_banner(ser, pending_banner)
            time.sleep(PENDING_BANNER_DISPLAY_SECONDS)
        elif pending_check:
            send_command(ser, "0")
            time.sleep(EMOTION_DISPLAY_SECONDS)
            send_command(ser, "I")
        else:
            display_tag, was_varied = choose_varied_emotion_tag(tag, state)
            suffix = " (variada)" if was_varied else ""
            print(f"[LED] Tag: {display_tag}{suffix}")
            if display_tag != "I" and display_tag in VALID_COMMANDS:
                send_command(ser, display_tag)
                time.sleep(EMOTION_DISPLAY_SECONDS)
            send_command(ser, "I")
        return chat
    finally:
        PC_STATE.end_user_turn()
        if gate is not None and not interrupted:
            gate.start_cooldown(POST_TTS_COOLDOWN_SECONDS)


def process_continuous_voice_audio(
    audio: sr.AudioData,
    recognizer: sr.Recognizer,
    ser: Optional[serial.Serial],
    state: RobotState,
    client: Optional[genai.Client],
    chat,
    listener: Optional[ContinuousListener],
    gate: Optional[AudioGate],
    vad_s: float = 0.0,
):
    """Transcreve e processa um turno vindo da escuta contínua (silencioso em ruído/UnknownValueError)."""
    stt_start = time.monotonic()
    try:
        user_text = (recognizer.recognize_google(audio, language="pt-BR") or "").strip()
    except sr.UnknownValueError:
        send_command(ser, "I")
        return chat
    except sr.RequestError as exc:
        print(f"[ERRO] Falha no serviço de transcrição: {exc}")
        send_command(ser, "I")
        return chat
    stt_s = time.monotonic() - stt_start

    if not user_text:
        send_command(ser, "I")
        return chat

    print(f"\nVocê (voz): {user_text}")

    if parse_pause_command(user_text):
        print(f"Rogerinho ({state.mode}) [I]: {PAUSE_CONFIRMATION_TEXT}")
        speak_text(
            PAUSE_CONFIRMATION_TEXT,
            state=state,
            on_audio_start=lambda: send_command(ser, "S"),
        )
        send_command(ser, "I")
        set_continuous_listen(False, state, listener)
        if gate is not None:
            gate.start_cooldown(POST_TTS_COOLDOWN_SECONDS)
        return chat

    voice_cmd = parse_voice_command(user_text)
    if voice_cmd is not None:
        chat = execute_voice_command(ser, voice_cmd, state, client, chat)
        if gate is not None:
            gate.start_cooldown(POST_TTS_COOLDOWN_SECONDS)
        return chat

    if state.name_filter:
        filtered = apply_name_filter(user_text, state.mode)
        if filtered is None:
            send_command(ser, "I")
            return chat
        user_text = filtered

    # Modo rápido de xadrez: executa lance falado direto sem chamar o Gemini
    if state.chess_mode and state.chess_fast_mode and CHESS_MANAGER.active_game:
        mv, _ = xadrez_tool.parse_ptbr_move(user_text, CHESS_MANAGER.board)
        if mv is not None:
            execute_fast_chess_move(user_text, ser, state, gate=gate, vad_s=vad_s, stt_s=stt_s)
            return chat

    return process_ai_turn(
        user_text,
        ser,
        state,
        chat,
        client=client,
        gate=gate,
        vad_s=vad_s,
        stt_s=stt_s,
    )


def process_manual_voice_turn(
    recognizer: sr.Recognizer,
    ser: Optional[serial.Serial],
    state: RobotState,
    client: Optional[genai.Client],
    chat,
    gate: Optional[AudioGate],
):
    """Fluxo manual (ENTER vazio quando escuta contínua está desligada)."""
    send_command(ser, "L")
    print("Ouvindo... fale agora.")
    try:
        audio = listen_microphone(recognizer, silence_seconds=state.silence_seconds)
    except sr.WaitTimeoutError:
        print("[AVISO] Não ouvi nada. Tente novamente.")
        send_command(ser, "I")
        return chat
    except Exception as exc:
        print(f"[ERRO] Falha ao capturar áudio do microfone: {exc}")
        send_command(ser, "I")
        return chat

    send_command(ser, "T")
    print("Transcrevendo e pensando...")
    stt_start = time.monotonic()
    try:
        user_text = (recognizer.recognize_google(audio, language="pt-BR") or "").strip()
    except sr.UnknownValueError:
        print("[AVISO] Não consegui entender o que foi dito.")
        show_error_animation(ser)
        return chat
    except sr.RequestError as exc:
        print(f"[ERRO] Falha no serviço de transcrição: {exc}")
        send_command(ser, "I")
        return chat
    stt_s = time.monotonic() - stt_start

    if not user_text:
        print("[AVISO] Não consegui entender o que foi dito.")
        show_error_animation(ser)
        return chat

    print(f"Você (voz): {user_text}")
    voice_cmd = parse_voice_command(user_text)
    if voice_cmd is not None:
        chat = execute_voice_command(ser, voice_cmd, state, client, chat)
        if gate is not None:
            gate.start_cooldown(POST_TTS_COOLDOWN_SECONDS)
        return chat

    if state.chess_mode and state.chess_fast_mode and CHESS_MANAGER.active_game:
        mv, _ = xadrez_tool.parse_ptbr_move(user_text, CHESS_MANAGER.board)
        if mv is not None:
            execute_fast_chess_move(user_text, ser, state, gate=gate, vad_s=0.0, stt_s=stt_s)
            return chat

    return process_ai_turn(
        user_text,
        ser,
        state,
        chat,
        client=client,
        gate=gate,
        vad_s=0.0,
        stt_s=stt_s,
    )


def print_manual_help() -> None:
    """Exibe a lista dos comandos manuais disponíveis com prefixo '/'."""
    print("\n=== Comandos manuais ===")
    print("- Xadrez:             /xadrez [on|off|nova|nivel|fen|pgn|desfazer|dica|rapido|perfil|ultima] | /j <lance>")
    print("- Controle do PC:     /pc | /pc on | /pc off")
    print("- Escuta contínua:    /escuta | /escuta on | /escuta off")
    print("- Barge-in (corte):   /bargein | /bargein on | /bargein off")
    print("- Silêncio (VAD):     /silencio | /silencio <0.35 a 2.0> (ex.: /silencio 0.55)")
    print("- Filtro de nome:     /filtro | /filtro on | /filtro off")
    print("- Personalidade:      /modo | /modo rogerinho | /modo jarvis | /modo hype | /modo zoeira")
    print("- Velocidade da fala: /vel | /vel <0.8 a 2.0> (ex.: /vel 1.25 ou /vel 1,4)")
    print("- Voz/motor:          /voz | /voz lista | /voz testar [num|nome] | /voz set <num|nome>")
    print("                      /voz masc | /voz fem | /voz online | /voz offline")
    print("- Expressões/estados: /I /L /T /S /H /A /U /E /C /R /W /D /K /F /N /X /Z /G /P /O /B /V /J /Q /Y")
    print("- Skins de olhos:     /!0 (rogerinho) /!1 (jarvis) /!2 (hype) /!3 (zoeira)")
    print("- Extras/brilho:      /1 /2 /3 /4 /5 /6 /7 /8 /9 /0 /+ /-")
    print("                      (/J ou /j=Pac-Man | /j <lance>=xadrez | /Q=? /Y=estrelinha /6=foguete /7=notas /8=fantasma /9=ampulheta /0=XEQUE!)")
    print("- Voz na matriz:      'bota o pacman', 'mostra foguete', 'aumenta/diminui o brilho', 'brilho no maximo/minimo'")
    print("- Banner customizado: /#TEXTO (sem acentos, ASCII imprimível, até 64 caracteres)")
    print("- Ajuda:              /ajuda")


def handle_manual_command(
    ser: Optional[serial.Serial],
    user_input: str,
    state: RobotState,
    client: Optional[genai.Client],
    chat,
    listener: Optional[ContinuousListener] = None,
):
    """Processa comandos manuais iniciados por '/' e retorna a sessão de chat ativa."""
    lower = user_input.lower()
    if lower == "/ajuda":
        print_manual_help()
        return chat

    if user_input.startswith("/#"):
        send_banner(ser, user_input[2:])
        return chat

    if user_input in ("/!0", "/!1", "/!2", "/!3"):
        skin_cmd = user_input[1:]
        mode_for_skin = next((m for m, s in MODE_EYE_SKINS.items() if s == skin_cmd), "manual")
        send_eye_skin(ser, mode_for_skin) if mode_for_skin != "manual" else print(f"[LED] Skin: {skin_cmd}")
        return chat

    parts = user_input[1:].strip().split(maxsplit=1)
    if not parts:
        print("[AVISO] Comando vazio. Digite /ajuda para ver a lista.")
        return chat

    keyword = parts[0].lower()
    arg = parts[1].strip() if len(parts) > 1 else ""

    if keyword == "j" and arg:
        if not state.chess_mode:
            chat = set_chess_mode(True, state, client, ser, chat)
        execute_fast_chess_move(arg, ser, state, gate=None, vad_s=0.0, stt_s=0.0)
        return chat

    if keyword == "xadrez":
        if not arg:
            xz_label = "ON" if state.chess_mode else "OFF"
            fast_label = "ON" if state.chess_fast_mode else "OFF"
            print(
                f"[Xadrez] Modo: {xz_label} | Rápido: {fast_label} | "
                f"{CHESS_MANAGER.status_summary()}"
            )
            print(
                "Subcomandos: on | off | nova [brancas|pretas] | nivel <facil|medio|dificil|maximo> | "
                "fen [FEN] | pgn | desfazer | dica | rapido [on|off] | perfil <user> | ultima <user> | /j <lance>"
            )
            return chat

        sub_parts = arg.split(maxsplit=1)
        sub_cmd = sub_parts[0].lower()
        sub_arg = sub_parts[1].strip() if len(sub_parts) > 1 else ""

        if sub_cmd == "on":
            return set_chess_mode(True, state, client, ser, chat)
        if sub_cmd == "off":
            return set_chess_mode(False, state, client, ser, chat)
        if sub_cmd == "nova":
            if not state.chess_mode:
                chat = set_chess_mode(True, state, client, ser, chat)
            res = CHESS_MANAGER.new_game(sub_arg or "brancas")
            print("\n" + str(res["board_ascii"]))
            print(f"[Xadrez] {res['message']}")
            if res.get("banner"):
                send_command(ser, "I")
                send_banner(ser, str(res["banner"]))
            return chat
        if sub_cmd == "nivel":
            print(f"[Xadrez] {CHESS_MANAGER.set_difficulty(sub_arg)}")
            return chat
        if sub_cmd == "fen":
            if not sub_arg:
                print(f"[Xadrez] FEN atual: {CHESS_MANAGER.board.fen()}")
            else:
                ok, msg = CHESS_MANAGER.load_fen(sub_arg)
                print(f"[Xadrez] {msg}")
                if ok:
                    print("\n" + xadrez_tool.render_board_ascii(CHESS_MANAGER.board))
            return chat
        if sub_cmd == "pgn":
            print(f"\n{CHESS_MANAGER.export_pgn()}")
            return chat
        if sub_cmd == "desfazer":
            print(f"[Xadrez] {CHESS_MANAGER.undo_move()}")
            print("\n" + xadrez_tool.render_board_ascii(CHESS_MANAGER.board, flipped=(CHESS_MANAGER.user_color == False)))
            return chat
        if sub_cmd == "dica":
            print(f"[Xadrez] {CHESS_MANAGER.get_hint()}")
            return chat
        if sub_cmd == "rapido":
            opt = sub_arg.lower()
            if not opt:
                state.chess_fast_mode = not state.chess_fast_mode
            elif opt == "on":
                state.chess_fast_mode = True
            elif opt == "off":
                state.chess_fast_mode = False
            else:
                print("[AVISO] Use: /xadrez rapido, /xadrez rapido on ou /xadrez rapido off.")
                return chat
            print(f"[Xadrez] Modo rápido: {'ON' if state.chess_fast_mode else 'OFF'}.")
            return chat
        if sub_cmd == "perfil":
            print(f"[Chess.com] {xadrez_tool.fetch_chesscom_stats(sub_arg)}")
            return chat
        if sub_cmd == "ultima":
            print(f"[Chess.com] {xadrez_tool.fetch_chesscom_last_game(sub_arg)}")
            return chat
        print(f"[AVISO] Subcomando de xadrez inválido: '{arg}'. Digite /xadrez para ver a lista.")
        return chat

    if keyword == "bargein":
        opt = arg.lower()
        if not opt:
            status_label = "ON" if state.barge_in_enabled else "OFF"
            print(
                f"[Barge-in] Status: {status_label} | Quando ON (junto com /escuta on), "
                "falar por cima interrompe o áudio imediatamente e ouve sua correção. "
                "Use: /bargein on ou /bargein off."
            )
            return chat
        if opt == "on":
            state.barge_in_enabled = True
            print("[Barge-in] ATIVADO. Você pode interromper o Rogerinho enquanto ele fala.")
            return chat
        if opt == "off":
            state.barge_in_enabled = False
            print("[Barge-in] DESATIVADO. Anti-eco completo ativo durante a fala.")
            return chat
        print(f"[AVISO] Opção inválida para /bargein: '{arg}'. Use: /bargein, /bargein on ou /bargein off.")
        return chat

    if keyword == "silencio":
        if not arg:
            print(
                f"[VAD] Timeout de silêncio atual: {state.silence_seconds:.2f}s "
                f"(faixa: {VAD_SILENCE_MIN_SECONDS:.2f}s a {VAD_SILENCE_MAX_SECONDS:.2f}s)."
            )
            return chat
        try:
            raw_val = float(arg.replace(",", "."))
        except ValueError:
            print(f"[AVISO] Valor inválido para /silencio: '{arg}'. Use por exemplo /silencio 0.55.")
            return chat
        state.silence_seconds = clamp_silence(raw_val)
        print(f"[VAD] Timeout de silêncio ajustado para {state.silence_seconds:.2f}s.")
        return chat

    if keyword == "pc":
        opt = arg.lower()
        if not opt:
            status_label = "ON" if state.pc_control_enabled else "OFF"
            print(
                f"[PC] Controle do PC: {status_label} | Ações permitidas: abrir apps (whitelist), "
                "abrir sites (http/https ou apelidos), pesquisar Google/YouTube, volume, mídia, "
                "status do sistema, print (prints/), atalhos de janela (Win+D/Alt+Tab) e "
                "bloquear tela (com confirmação)."
            )
            return chat
        if opt == "on":
            state.pc_control_enabled = True
            new_chat = (
                create_chat(
                    client,
                    GEMINI_MODEL,
                    state.mode,
                    pc_control_enabled=True,
                    thinking_config_enabled=state.thinking_config_enabled,
                    chess_mode=state.chess_mode,
                )
                if client is not None
                else chat
            )
            print(f"[PC] Controle do PC ATIVADO (modo: {state.mode}, {len(PC_TOOLS)} ferramentas).")
            return new_chat
        if opt == "off":
            state.pc_control_enabled = False
            PC_STATE.reset_lock()
            PC_STATE.clear_pending_banner()
            new_chat = (
                create_chat(
                    client,
                    GEMINI_MODEL,
                    state.mode,
                    pc_control_enabled=False,
                    thinking_config_enabled=state.thinking_config_enabled,
                    chess_mode=state.chess_mode,
                )
                if client is not None
                else chat
            )
            print(f"[PC] Controle do PC DESATIVADO (modo: {state.mode}).")
            return new_chat
        print(f"[AVISO] Opção inválida para /pc: '{arg}'. Use: /pc, /pc on ou /pc off.")
        return chat

    if keyword == "escuta":
        opt = arg.lower()
        if not opt:
            set_continuous_listen(not state.continuous_listen, state, listener)
            return chat
        if opt == "on":
            set_continuous_listen(True, state, listener)
            return chat
        if opt == "off":
            set_continuous_listen(False, state, listener)
            return chat
        print(f"[AVISO] Opção inválida para /escuta: '{arg}'. Use: /escuta, /escuta on ou /escuta off.")
        return chat

    if keyword == "filtro":
        opt = arg.lower()
        if not opt:
            state.name_filter = not state.name_filter
        elif opt == "on":
            state.name_filter = True
        elif opt == "off":
            state.name_filter = False
        else:
            print(f"[AVISO] Opção inválida para /filtro: '{arg}'. Use: /filtro, /filtro on ou /filtro off.")
            return chat
        status_label = "ATIVADO" if state.name_filter else "DESATIVADO"
        print(f"[Filtro] Filtro de nome {status_label}.")
        return chat

    if keyword == "modo":
        if not arg:
            print(f"[Modo] Atual: {state.mode} | Disponíveis: {', '.join(PERSONALITIES.keys())}")
            return chat
        mode_key = arg.lower()
        if mode_key not in PERSONALITIES:
            print(f"[AVISO] Modo inválido: '{arg}'. Opções: {', '.join(PERSONALITIES.keys())}")
            return chat
        return switch_mode(state, mode_key, client=client, model_name=GEMINI_MODEL, ser=ser)

    if keyword == "vel":
        if not arg:
            print(
                f"[Velocidade] Atual: {format_speed(state.speech_speed)} ({state.active_rate_str()}) "
                f"| Faixa: {MIN_SPEECH_SPEED:.1f} a {MAX_SPEECH_SPEED:.1f}"
            )
            return chat
        try:
            raw_val = float(arg.replace(",", "."))
        except ValueError:
            print(f"[AVISO] Velocidade inválida: '{arg}'. Use por exemplo /vel 1.25 ou /vel 1,4.")
            return chat
        state.speech_speed = round(clamp_speed(raw_val), 2)
        print(f"[Velocidade] Atualizada para {format_speed(state.speech_speed)} ({state.active_rate_str()}).")
        return chat

    if keyword == "voz":
        if not arg:
            print(
                f"[Voz] Motor: {state.effective_engine_label()} | Voz: {state.active_voice_name()} "
                f"| Pitch: {state.active_pitch()} | Vel: {format_speed(state.speech_speed)} ({state.active_rate_str()})\n"
                "Opções: lista | testar [num|nome] | set <num|nome> | masc | fem | online | offline"
            )
            return chat

        sub_parts = arg.split(maxsplit=1)
        sub_cmd = sub_parts[0].lower()
        sub_arg = sub_parts[1].strip() if len(sub_parts) > 1 else ""

        if sub_cmd == "lista":
            print_voice_catalog(state.active_voice_name())
            return chat

        if sub_cmd == "set":
            if not sub_arg:
                print("[AVISO] Use: /voz set <numero_ou_nome>. Veja /voz lista.")
                return chat
            catalog = get_available_voices()
            chosen = resolve_voice_selection(sub_arg, catalog)
            if not chosen:
                print(f"[AVISO] Voz não encontrada: '{sub_arg}'. Use /voz lista para ver as opções.")
                return chat
            state.custom_voice = chosen
            state.voice_engine = "online"
            print(
                f"[Voz] Voz definida para '{chosen}' | Motor: {state.effective_engine_label()} "
                f"| Pitch: {state.active_pitch()} | Vel: {format_speed(state.speech_speed)} ({state.active_rate_str()})"
            )
            return chat

        if sub_cmd == "testar":
            test_voice: Optional[str] = None
            if sub_arg:
                catalog = get_available_voices()
                test_voice = resolve_voice_selection(sub_arg, catalog)
                if not test_voice:
                    print(f"[AVISO] Voz não encontrada: '{sub_arg}'. Use /voz lista para ver as opções.")
                    return chat
            label = test_voice or state.active_voice_name()
            print(f"[Voz] Testando '{label}' ({format_speed(state.speech_speed)}, {state.active_pitch()})...")
            tts_s = speak_text(
                VOICE_TEST_PHRASE,
                state=state,
                on_audio_start=lambda: send_command(ser, "S"),
                voice_override=test_voice,
            )
            send_command(ser, "I")
            print(f"[PERF] Teste TTS_1o_audio: {tts_s:.2f}s")
            return chat

        opt = arg.lower()
        if opt in ("masc", "fem", "online", "offline"):
            apply_voice_option(state, opt)
            return chat
        print(
            f"[AVISO] Opção de voz inválida: '{arg}'. Use: lista, testar, set, masc, fem, online ou offline."
        )
        return chat

    cmd = user_input[1:].strip().upper()
    if len(cmd) == 1 and cmd in VALID_COMMANDS:
        send_command(ser, cmd)
        print(f"[Arduino] Comando enviado: {cmd}")
    else:
        print(f"[AVISO] Comando manual inválido: '{user_input}'. Digite /ajuda para ver a lista.")
    return chat


def main() -> int:
    if not GEMINI_API_KEY:
        print(
            "[ERRO] GEMINI_API_KEY não configurada!\n"
            "Abra o arquivo .env na pasta do projeto e cole sua chave em:\n"
            "  GEMINI_API_KEY=sua_chave_aqui\n"
            "Você pode gerar uma chave em: https://aistudio.google.com/apikey"
        )
        return 1

    state = RobotState()
    audio_backend = "pyaudio" if HAS_PYAUDIO else ("sounddevice" if HAS_SOUNDDEVICE else "nenhum")

    client = genai.Client(api_key=GEMINI_API_KEY)
    chat = create_chat(
        client,
        GEMINI_MODEL,
        state.mode,
        pc_control_enabled=state.pc_control_enabled,
        thinking_config_enabled=state.thinking_config_enabled,
        chess_mode=state.chess_mode,
    )
    recognizer = sr.Recognizer()
    gate = AudioGate()
    interaction_queue: "queue.Queue[tuple[str, object, Optional[threading.Event]]]" = queue.Queue()

    if HAS_PYGAME:
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init()
        except Exception:
            pass

    ser: Optional[serial.Serial] = None
    try:
        ser = connect_arduino(SERIAL_PORT, SERIAL_BAUD)
    except serial.SerialException as exc:
        print(
            f"[ERRO] Não foi possível abrir {SERIAL_PORT}: {exc}\n"
            "Verifique se o Arduino está conectado e se o Monitor Serial da Arduino IDE está fechado."
        )
        return 1

    send_eye_skin(ser, state.mode)
    send_banner(ser, PERSONALITIES[state.mode]["banner"])

    vad = create_vad() if HAS_PYAUDIO else None
    listener = ContinuousListener(
        ser=ser,
        gate=gate,
        interaction_queue=interaction_queue,
        vad=vad,
        get_silence_seconds=lambda: state.silence_seconds,
        get_barge_in_enabled=lambda: state.barge_in_enabled,
    )
    if state.continuous_listen:
        if listener.start():
            state.vad_name = listener.vad_name
        else:
            state.continuous_listen = False
    elif vad is not None:
        state.vad_name = vad.name

    chat_holder = {"chat": chat}
    worker_stop = threading.Event()

    def _interaction_worker() -> None:
        while True:
            try:
                item = interaction_queue.get(timeout=0.2)
            except queue.Empty:
                if worker_stop.is_set():
                    break
                continue

            kind, payload, done_event = item
            if kind == "stop":
                if done_event is not None:
                    done_event.set()
                interaction_queue.task_done()
                break

            gate.set_busy(True)
            try:
                if kind == "voice_continuous":
                    if isinstance(payload, tuple):
                        audio_data, vad_wait_s = payload
                    else:
                        audio_data, vad_wait_s = payload, 0.0
                    chat_holder["chat"] = process_continuous_voice_audio(
                        audio_data,
                        recognizer,
                        ser,
                        state,
                        client,
                        chat_holder["chat"],
                        listener,
                        gate,
                        vad_s=float(vad_wait_s),
                    )
                elif kind == "voice_manual":
                    chat_holder["chat"] = process_manual_voice_turn(
                        recognizer,
                        ser,
                        state,
                        client,
                        chat_holder["chat"],
                        gate,
                    )
                elif kind == "text":
                    print("Pensando...")
                    chat_holder["chat"] = process_ai_turn(
                        str(payload),
                        ser,
                        state,
                        chat_holder["chat"],
                        client=client,
                        gate=gate,
                        vad_s=0.0,
                        stt_s=0.0,
                    )
                elif kind == "manual_cmd":
                    chat_holder["chat"] = handle_manual_command(
                        ser,
                        str(payload),
                        state,
                        client,
                        chat_holder["chat"],
                        listener=listener,
                    )
            finally:
                gate.set_busy(False)
                if done_event is not None:
                    done_event.set()
                interaction_queue.task_done()

    worker = threading.Thread(target=_interaction_worker, name="RogerinhoWorker", daemon=True)
    worker.start()

    escuta_label = (
        f"ATIVA ({state.vad_name}, silêncio={state.silence_seconds:.2f}s)"
        if state.continuous_listen
        else f"DESATIVADA (manual, silêncio={state.silence_seconds:.2f}s)"
    )
    filtro_label = "ATIVADO" if state.name_filter else "DESATIVADO"
    pc_label = f"ON ({len(PC_TOOLS)} ferramentas)" if state.pc_control_enabled else "OFF"

    print(f"Modelo Gemini: {GEMINI_MODEL}")
    print(f"Backend de microfone: {audio_backend}")
    print(f"Controle do PC: {pc_label}")
    print(f"Xadrez: {'ON' if state.chess_mode else 'OFF (sob demanda)'}")
    print(f"Escuta contínua: {escuta_label}")
    print(f"Barge-in: {'ON' if state.barge_in_enabled else 'OFF'}")
    print(f"Filtro de nome: {filtro_label}")
    print(f"Modo ativo: {state.mode}")
    print(f"Motor de voz: {state.effective_engine_label()} ({state.active_voice_name()})")
    print(f"Pitch: {state.active_pitch()} | Velocidade: {format_speed(state.speech_speed)} ({state.active_rate_str()})")

    print("\n=== Rogerinho pronto ===")
    print("- Escuta contínua ativa: basta falar! (ou diga 'para de ouvir' para pausar)")
    print("- Digite texto para enviar ao Gemini a qualquer momento")
    print("- Comandos: /xadrez | /pc | /escuta | /bargein | /silencio | /filtro | /modo | /vel | /voz | /ajuda | /#TEXTO")
    print("- Digite 'sair' para encerrar")

    try:
        while True:
            try:
                user_input = input(f"\nVocê [{state.mode}] (texto | /ajuda | sair): ").strip()
            except (KeyboardInterrupt, EOFError):
                print("\nEncerrando...")
                break

            if user_input.lower() == "sair":
                print("Até logo!")
                break

            if user_input.startswith("/"):
                done = threading.Event()
                interaction_queue.put(("manual_cmd", user_input, done))
                done.wait()
                continue

            if user_input == "":
                if state.continuous_listen:
                    print("[Escuta] Escuta contínua já está ativa — basta falar! Use /escuta off para modo manual.")
                    continue
                done = threading.Event()
                interaction_queue.put(("voice_manual", None, done))
                done.wait()
                continue

            done = threading.Event()
            interaction_queue.put(("text", user_input, done))
            done.wait()
    finally:
        CHESS_MANAGER.close_engine()
        listener.stop()
        worker_stop.set()
        stop_done = threading.Event()
        interaction_queue.put(("stop", None, stop_done))
        stop_done.wait(timeout=3.0)
        worker.join(timeout=3.0)
        if HAS_PYGAME:
            try:
                if pygame.mixer.get_init():
                    pygame.mixer.quit()
            except Exception:
                pass
        if ser is not None and ser.is_open:
            try:
                send_command(ser, "I")
                ser.close()
                print(f"Porta {SERIAL_PORT} fechada com segurança.")
            except Exception:
                pass

    return 0


if __name__ == "__main__":
    sys.exit(main())
