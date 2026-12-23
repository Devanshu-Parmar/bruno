"""
BRUNO — Central Settings Loader
Loads from .env + YAML configs. Fully validated with Pydantic.
Single source of truth for all configuration.
"""

import os
import sys
from pathlib import Path
from typing import Optional, List, Dict, Any
from functools import lru_cache

import yaml
from pydantic import BaseModel, Field, validator
from pydantic_settings import BaseSettings
from dotenv import load_dotenv


# ─── PROJECT ROOT ───
PROJECT_ROOT = Path(__file__).parent.parent.resolve()
load_dotenv(PROJECT_ROOT / ".env", override=True)


# ════════════════════════════════════════════════════════════
# SUB-CONFIGURATION MODELS
# ════════════════════════════════════════════════════════════

class LLMConfig(BaseModel):
    """LLM backend configuration."""
    backend: str = "ollama"
    ollama_model: str = "llama3.1:8b"
    ollama_host: str = "http://localhost:11434"
    llamacpp_model_path: str = ""
    context_length: int = 8192
    temperature: float = 0.7
    max_tokens: int = 1024
    top_p: float = 0.9
    repeat_penalty: float = 1.1
    system_prompt: str = ""


class STTConfig(BaseModel):
    """Speech-to-Text configuration."""
    engine: str = "faster-whisper"
    whisper_model_size: str = "base"
    whisper_device: str = "cpu"
    whisper_compute_type: str = "int8"
    language: str = "en"
    vosk_model_path: str = ""


class TTSConfig(BaseModel):
    """Text-to-Speech configuration."""
    engine: str = "piper"
    piper_model: str = "en_US-lessac-medium"
    piper_model_path: str = ""
    piper_speaker_id: int = 0
    speed: float = 1.0
    coqui_model: str = "tts_models/en/ljspeech/tacotron2-DDC"


class WakeWordConfig(BaseModel):
    """Wake word detection configuration."""
    engine: str = "openwakeword"
    phrase: str = "hey_bruno"
    threshold: float = 0.5
    model_path: str = ""


class AudioConfig(BaseModel):
    """Audio hardware configuration."""
    sample_rate: int = 16000
    channels: int = 1
    chunk_size: int = 1024
    input_device: str = "default"
    output_device: str = "default"
    vad_aggressiveness: int = 2
    silence_timeout_ms: int = 1500
    max_recording_seconds: int = 30
    energy_threshold: float = 0.01


class VoiceConfig(BaseModel):
    """Combined voice pipeline configuration."""
    stt: STTConfig = STTConfig()
    tts: TTSConfig = TTSConfig()
    wake_word: WakeWordConfig = WakeWordConfig()
    audio: AudioConfig = AudioConfig()
    push_to_talk: bool = False
    always_listening: bool = True
    confirmation_sound: bool = True


class MemoryConfig(BaseModel):
    """Memory system configuration."""
    chroma_persist_dir: str = ""
    sqlite_db_path: str = ""
    embedding_model: str = "all-MiniLM-L6-v2"
    retrieval_top_k: int = 5
    conversation_summary_threshold: int = 10
    max_short_term_messages: int = 20
    max_long_term_results: int = 10
    similarity_threshold: float = 0.5
    auto_summarize: bool = True


class GoogleConfig(BaseModel):
    """Google OAuth configuration."""
    credentials_path: str = ""
    token_path: str = ""
    scopes: List[str] = [
        "https://www.googleapis.com/auth/gmail.modify",
        "https://www.googleapis.com/auth/calendar",
    ]


class SpotifyConfig(BaseModel):
    """Spotify configuration."""
    client_id: str = ""
    client_secret: str = ""
    redirect_uri: str = "http://localhost:8888/callback"


class WeatherConfig(BaseModel):
    """Weather configuration (Open-Meteo, no API key)."""
    default_city: str = "Mumbai"
    default_lat: float = 19.076
    default_lon: float = 72.8777


class NewsConfig(BaseModel):
    """News RSS feed configuration."""
    rss_feeds: List[str] = [
        "https://feeds.bbci.co.uk/news/rss.xml",
        "https://rss.nytimes.com/services/xml/rss/nyt/HomePage.xml",
    ]
    max_articles: int = 10


class ProactiveConfig(BaseModel):
    """Proactive engine configuration."""
    enabled: bool = True
    email_check_interval_minutes: int = 5
    calendar_check_interval_minutes: int = 10
    birthday_check_hour: int = 8
    reminder_check_interval_seconds: int = 30


class DashboardConfig(BaseModel):
    """Web dashboard configuration."""
    enabled: bool = True
    host: str = "0.0.0.0"
    port: int = 7860


class SpeakerIDConfig(BaseModel):
    """Speaker identification configuration."""
    enabled: bool = False
    profiles_dir: str = ""
    min_confidence: float = 0.7


class ToolsConfig(BaseModel):
    """Which tools are enabled/disabled."""
    enabled_tools: Dict[str, bool] = {}

    def is_enabled(self, tool_name: str) -> bool:
        return self.enabled_tools.get(tool_name, True)


# ════════════════════════════════════════════════════════════
# MAIN SETTINGS CLASS
# ════════════════════════════════════════════════════════════

class Settings(BaseSettings):
    """
    BRUNO Master Configuration.
    
    Loads from:
    1. .env file (environment variables)
    2. YAML config files
    3. Defaults defined here
    
    Priority: ENV vars > YAML > Defaults
    """

    # ─── GENERAL ───
    BRUNO_NAME: str = "Bruno"
    BRUNO_USER_NAME: str = "Boss"
    BRUNO_LOG_LEVEL: str = "INFO"
    BRUNO_DATA_DIR: str = "./data"
    BRUNO_LANGUAGE: str = "en"
    BRUNO_VERSION: str = "1.0.0"

    # ─── SUB-CONFIGS (built from env + yaml) ───
    llm: LLMConfig = LLMConfig()
    voice: VoiceConfig = VoiceConfig()
    memory: MemoryConfig = MemoryConfig()
    google: GoogleConfig = GoogleConfig()
    spotify: SpotifyConfig = SpotifyConfig()
    weather: WeatherConfig = WeatherConfig()
    news: NewsConfig = NewsConfig()
    proactive: ProactiveConfig = ProactiveConfig()
    dashboard: DashboardConfig = DashboardConfig()
    speaker_id: SpeakerIDConfig = SpeakerIDConfig()
    tools_config: ToolsConfig = ToolsConfig()

    # ─── PATHS (resolved at load time) ───
    project_root: Path = PROJECT_ROOT
    models_dir: Path = PROJECT_ROOT / "models"
    logs_dir: Path = PROJECT_ROOT / "logs"
    tmp_dir: Path = PROJECT_ROOT / "tmp"

    class Config:
        env_file = str(PROJECT_ROOT / ".env")
        env_file_encoding = "utf-8"
        extra = "ignore"

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._load_from_env()
        self._load_yaml_configs()
        self._resolve_paths()
        self._ensure_directories()

    def _load_from_env(self):
        """Map flat .env variables into nested config objects."""

        # ─── LLM ───
        self.llm.backend = os.getenv("LLM_BACKEND", self.llm.backend)
        self.llm.ollama_model = os.getenv("OLLAMA_MODEL", self.llm.ollama_model)
        self.llm.ollama_host = os.getenv("OLLAMA_HOST", self.llm.ollama_host)
        self.llm.llamacpp_model_path = os.getenv(
            "LLAMACPP_MODEL_PATH", self.llm.llamacpp_model_path
        )
        self.llm.context_length = int(
            os.getenv("LLM_CONTEXT_LENGTH", self.llm.context_length)
        )
        self.llm.temperature = float(
            os.getenv("LLM_TEMPERATURE", self.llm.temperature)
        )
        self.llm.max_tokens = int(
            os.getenv("LLM_MAX_TOKENS", self.llm.max_tokens)
        )

        # ─── STT ───
        self.voice.stt.engine = os.getenv("STT_ENGINE", self.voice.stt.engine)
        self.voice.stt.whisper_model_size = os.getenv(
            "WHISPER_MODEL_SIZE", self.voice.stt.whisper_model_size
        )
        self.voice.stt.whisper_device = os.getenv(
            "WHISPER_DEVICE", self.voice.stt.whisper_device
        )
        self.voice.stt.whisper_compute_type = os.getenv(
            "WHISPER_COMPUTE_TYPE", self.voice.stt.whisper_compute_type
        )
        self.voice.stt.language = os.getenv(
            "WHISPER_LANGUAGE", self.voice.stt.language
        )

        # ─── TTS ───
        self.voice.tts.engine = os.getenv("TTS_ENGINE", self.voice.tts.engine)
        self.voice.tts.piper_model = os.getenv(
            "PIPER_MODEL", self.voice.tts.piper_model
        )
        self.voice.tts.piper_speaker_id = int(
            os.getenv("PIPER_SPEAKER_ID", self.voice.tts.piper_speaker_id)
        )
        self.voice.tts.speed = float(
            os.getenv("TTS_SPEED", self.voice.tts.speed)
        )

        # ─── WAKE WORD ───
        self.voice.wake_word.engine = os.getenv(
            "WAKE_WORD_ENGINE", self.voice.wake_word.engine
        )
        self.voice.wake_word.phrase = os.getenv(
            "WAKE_WORD_PHRASE", self.voice.wake_word.phrase
        )
        self.voice.wake_word.threshold = float(
            os.getenv("WAKE_WORD_THRESHOLD", self.voice.wake_word.threshold)
        )

        # ─── AUDIO ───
        self.voice.audio.sample_rate = int(
            os.getenv("AUDIO_SAMPLE_RATE", self.voice.audio.sample_rate)
        )
        self.voice.audio.channels = int(
            os.getenv("AUDIO_CHANNELS", self.voice.audio.channels)
        )
        self.voice.audio.chunk_size = int(
            os.getenv("AUDIO_CHUNK_SIZE", self.voice.audio.chunk_size)
        )
        self.voice.audio.input_device = os.getenv(
            "AUDIO_INPUT_DEVICE", self.voice.audio.input_device
        )
        self.voice.audio.output_device = os.getenv(
            "AUDIO_OUTPUT_DEVICE", self.voice.audio.output_device
        )
        self.voice.audio.vad_aggressiveness = int(
            os.getenv("VAD_AGGRESSIVENESS", self.voice.audio.vad_aggressiveness)
        )
        self.voice.audio.silence_timeout_ms = int(
            os.getenv("SILENCE_TIMEOUT_MS", self.voice.audio.silence_timeout_ms)
        )

        # ─── MEMORY ───
        self.memory.chroma_persist_dir = os.getenv(
            "CHROMA_PERSIST_DIR", self.memory.chroma_persist_dir
        )
        self.memory.sqlite_db_path = os.getenv(
            "SQLITE_DB_PATH", self.memory.sqlite_db_path
        )
        self.memory.embedding_model = os.getenv(
            "EMBEDDING_MODEL", self.memory.embedding_model
        )
        self.memory.retrieval_top_k = int(
            os.getenv("MEMORY_RETRIEVAL_TOP_K", self.memory.retrieval_top_k)
        )
        self.memory.conversation_summary_threshold = int(
            os.getenv(
                "CONVERSATION_SUMMARY_THRESHOLD",
                self.memory.conversation_summary_threshold,
            )
        )
        self.memory.max_short_term_messages = int(
            os.getenv(
                "MAX_SHORT_TERM_MESSAGES",
                self.memory.max_short_term_messages,
            )
        )

        # ─── GOOGLE ───
        self.google.credentials_path = os.getenv(
            "GOOGLE_CREDENTIALS_PATH", self.google.credentials_path
        )
        self.google.token_path = os.getenv(
            "GOOGLE_TOKEN_PATH", self.google.token_path
        )
        scopes_str = os.getenv("GOOGLE_SCOPES", "")
        if scopes_str:
            self.google.scopes = [s.strip() for s in scopes_str.split(",")]

        # ─── SPOTIFY ───
        self.spotify.client_id = os.getenv(
            "SPOTIFY_CLIENT_ID", self.spotify.client_id
        )
        self.spotify.client_secret = os.getenv(
            "SPOTIFY_CLIENT_SECRET", self.spotify.client_secret
        )
        self.spotify.redirect_uri = os.getenv(
            "SPOTIFY_REDIRECT_URI", self.spotify.redirect_uri
        )

        # ─── WEATHER ───
        self.weather.default_city = os.getenv(
            "WEATHER_DEFAULT_CITY", self.weather.default_city
        )
        self.weather.default_lat = float(
            os.getenv("WEATHER_DEFAULT_LAT", self.weather.default_lat)
        )
        self.weather.default_lon = float(
            os.getenv("WEATHER_DEFAULT_LON", self.weather.default_lon)
        )

        # ─── NEWS ───
        feeds_str = os.getenv("NEWS_RSS_FEEDS", "")
        if feeds_str:
            self.news.rss_feeds = [f.strip() for f in feeds_str.split(",")]

        # ─── PROACTIVE ───
        self.proactive.enabled = os.getenv(
            "PROACTIVE_ENABLED", str(self.proactive.enabled)
        ).lower() in ("true", "1", "yes")
        self.proactive.email_check_interval_minutes = int(
            os.getenv(
                "EMAIL_CHECK_INTERVAL_MINUTES",
                self.proactive.email_check_interval_minutes,
            )
        )
        self.proactive.calendar_check_interval_minutes = int(
            os.getenv(
                "CALENDAR_CHECK_INTERVAL_MINUTES",
                self.proactive.calendar_check_interval_minutes,
            )
        )
        self.proactive.birthday_check_hour = int(
            os.getenv(
                "BIRTHDAY_CHECK_HOUR",
                self.proactive.birthday_check_hour,
            )
        )

        # ─── DASHBOARD ───
        self.dashboard.enabled = os.getenv(
            "DASHBOARD_ENABLED", str(self.dashboard.enabled)
        ).lower() in ("true", "1", "yes")
        self.dashboard.host = os.getenv(
            "DASHBOARD_HOST", self.dashboard.host
        )
        self.dashboard.port = int(
            os.getenv("DASHBOARD_PORT", self.dashboard.port)
        )

        # ─── SPEAKER ID ───
        self.speaker_id.enabled = os.getenv(
            "SPEAKER_ID_ENABLED", str(self.speaker_id.enabled)
        ).lower() in ("true", "1", "yes")
        self.speaker_id.profiles_dir = os.getenv(
            "SPEAKER_PROFILES_DIR", self.speaker_id.profiles_dir
        )

    def _load_yaml_configs(self):
        """Load YAML configuration files and merge."""
        config_dir = PROJECT_ROOT / "config"

        # ─── models.yaml ───
        models_yaml = config_dir / "models.yaml"
        if models_yaml.exists():
            with open(models_yaml, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f) or {}

            llm_data = data.get("llm", {})
            stt_data = data.get("stt", {})
            tts_data = data.get("tts", {})
            wake_data = data.get("wake_word", {})

            # Only override if not set by env
            for key, value in llm_data.items():
                if not os.getenv(key.upper()):
                    if hasattr(self.llm, key):
                        setattr(self.llm, key, value)

            for key, value in stt_data.items():
                if hasattr(self.voice.stt, key):
                    current = getattr(self.voice.stt, key)
                    env_key = f"WHISPER_{key.upper()}" if "whisper" in key else key.upper()
                    if not os.getenv(env_key):
                        setattr(self.voice.stt, key, value)

            for key, value in tts_data.items():
                if hasattr(self.voice.tts, key):
                    if not os.getenv(f"PIPER_{key.upper()}") and not os.getenv(f"TTS_{key.upper()}"):
                        setattr(self.voice.tts, key, value)

            for key, value in wake_data.items():
                if hasattr(self.voice.wake_word, key):
                    if not os.getenv(f"WAKE_WORD_{key.upper()}"):
                        setattr(self.voice.wake_word, key, value)

        # ─── tools.yaml ───
        tools_yaml = config_dir / "tools.yaml"
        if tools_yaml.exists():
            with open(tools_yaml, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f) or {}
            tools_enabled = data.get("tools", {})
            self.tools_config.enabled_tools = tools_enabled

        # ─── prompts.yaml → load system prompt ───
        prompts_yaml = config_dir / "prompts.yaml"
        if prompts_yaml.exists():
            with open(prompts_yaml, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f) or {}
            system_prompt = data.get("system_prompt", "")
            if system_prompt and not self.llm.system_prompt:
                self.llm.system_prompt = system_prompt

        # ─── voice_config.yaml ───
        voice_yaml = config_dir / "voice_config.yaml"
        if voice_yaml.exists():
            with open(voice_yaml, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f) or {}

            audio_data = data.get("audio", {})
            for key, value in audio_data.items():
                if hasattr(self.voice.audio, key):
                    if not os.getenv(key.upper()):
                        setattr(self.voice.audio, key, value)

            pipeline_data = data.get("pipeline", {})
            if "push_to_talk" in pipeline_data:
                self.voice.push_to_talk = pipeline_data["push_to_talk"]
            if "always_listening" in pipeline_data:
                self.voice.always_listening = pipeline_data["always_listening"]
            if "confirmation_sound" in pipeline_data:
                self.voice.confirmation_sound = pipeline_data["confirmation_sound"]

    def _resolve_paths(self):
        """Resolve all relative paths to absolute."""
        if not Path(self.memory.chroma_persist_dir).is_absolute():
            if self.memory.chroma_persist_dir:
                self.memory.chroma_persist_dir = str(
                    PROJECT_ROOT / self.memory.chroma_persist_dir
                )
            else:
                self.memory.chroma_persist_dir = str(
                    PROJECT_ROOT / "memory" / "db" / "chroma"
                )

        if not Path(self.memory.sqlite_db_path).is_absolute():
            if self.memory.sqlite_db_path:
                self.memory.sqlite_db_path = str(
                    PROJECT_ROOT / self.memory.sqlite_db_path
                )
            else:
                self.memory.sqlite_db_path = str(
                    PROJECT_ROOT / "memory" / "db" / "sqlite" / "bruno.db"
                )

        if self.google.credentials_path and not Path(self.google.credentials_path).is_absolute():
            self.google.credentials_path = str(
                PROJECT_ROOT / self.google.credentials_path
            )

        if self.google.token_path and not Path(self.google.token_path).is_absolute():
            self.google.token_path = str(
                PROJECT_ROOT / self.google.token_path
            )

        if self.llm.llamacpp_model_path and not Path(self.llm.llamacpp_model_path).is_absolute():
            self.llm.llamacpp_model_path = str(
                PROJECT_ROOT / self.llm.llamacpp_model_path
            )

        if self.speaker_id.profiles_dir and not Path(self.speaker_id.profiles_dir).is_absolute():
            self.speaker_id.profiles_dir = str(
                PROJECT_ROOT / self.speaker_id.profiles_dir
            )
        elif not self.speaker_id.profiles_dir:
            self.speaker_id.profiles_dir = str(
                PROJECT_ROOT / "memory" / "db" / "profiles"
            )

        # Resolve TTS model path
        if not self.voice.tts.piper_model_path:
            self.voice.tts.piper_model_path = str(
                PROJECT_ROOT / "models" / "tts" / f"{self.voice.tts.piper_model}.onnx"
            )

        # Resolve Vosk model path
        if not self.voice.stt.vosk_model_path:
            self.voice.stt.vosk_model_path = str(
                PROJECT_ROOT / "models" / "stt" / "vosk-model-small-en-us-0.15"
            )

    def _ensure_directories(self):
        """Create required directories if they don't exist."""
        dirs_to_create = [
            self.memory.chroma_persist_dir,
            Path(self.memory.sqlite_db_path).parent,
            self.speaker_id.profiles_dir,
            self.logs_dir,
            self.tmp_dir,
            self.models_dir / "llm",
            self.models_dir / "stt",
            self.models_dir / "tts",
            self.models_dir / "wake_word",
            self.models_dir / "sentiment",
            PROJECT_ROOT / "data",
        ]

        for dir_path in dirs_to_create:
            Path(dir_path).mkdir(parents=True, exist_ok=True)

    def get_tool_status(self) -> Dict[str, bool]:
        """Return status of all tools."""
        return self.tools_config.enabled_tools

    def is_tool_enabled(self, tool_name: str) -> bool:
        """Check if a specific tool is enabled."""
        return self.tools_config.is_enabled(tool_name)

    def print_summary(self):
        """Print a readable summary of current configuration."""
        from rich.console import Console
        from rich.table import Table

        console = Console()

        table = Table(title="🤖 BRUNO Configuration", show_header=True)
        table.add_column("Setting", style="cyan", width=30)
        table.add_column("Value", style="green")

        table.add_row("Name", self.BRUNO_NAME)
        table.add_row("User", self.BRUNO_USER_NAME)
        table.add_row("Language", self.BRUNO_LANGUAGE)
        table.add_row("Log Level", self.BRUNO_LOG_LEVEL)
        table.add_row("", "")
        table.add_row("LLM Backend", self.llm.backend)
        table.add_row("LLM Model", self.llm.ollama_model)
        table.add_row("LLM Host", self.llm.ollama_host)
        table.add_row("Context Length", str(self.llm.context_length))
        table.add_row("Temperature", str(self.llm.temperature))
        table.add_row("", "")
        table.add_row("STT Engine", self.voice.stt.engine)
        table.add_row("Whisper Model", self.voice.stt.whisper_model_size)
        table.add_row("Whisper Device", self.voice.stt.whisper_device)
        table.add_row("", "")
        table.add_row("TTS Engine", self.voice.tts.engine)
        table.add_row("TTS Model", self.voice.tts.piper_model)
        table.add_row("", "")
        table.add_row("Wake Word", self.voice.wake_word.phrase)
        table.add_row("Wake Threshold", str(self.voice.wake_word.threshold))
        table.add_row("", "")
        table.add_row("Memory DB", self.memory.chroma_persist_dir)
        table.add_row("SQLite DB", self.memory.sqlite_db_path)
        table.add_row("Embedding Model", self.memory.embedding_model)
        table.add_row("", "")
        table.add_row("Proactive Engine", str(self.proactive.enabled))
        table.add_row("Dashboard", str(self.dashboard.enabled))
        table.add_row("Speaker ID", str(self.speaker_id.enabled))

        console.print(table)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """
    Get the singleton Settings instance.
    Uses lru_cache so it's only created once.
    """
    return Settings()


def reload_settings() -> Settings:
    """Force reload settings (clears cache)."""
    get_settings.cache_clear()
    return get_settings()