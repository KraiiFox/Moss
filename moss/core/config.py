import json
import os
from pathlib import Path

CONFIG_DIR = Path(os.environ.get('XDG_CONFIG_HOME', Path.home() / '.config')) / 'moss'
CONFIG_FILE = CONFIG_DIR / 'config.json'

DEFAULT_CONFIG = {
    "api_provider": "openai",
    "api_key": "",
    "api_base_url": "https://api.openai.com/v1",
    "model": "gpt-4o", "max_turns": 5,
    "system_prompt": "You are a helpful assistant.",
    "stream_responses": True,
    "enable_ai_suggestions": False,
    "enable_ai_titles": True,
    "safe_mode": True,
    "last_chat_id": None,
    "mcp_servers": {}
}

def load_config():
    if not CONFIG_FILE.exists():
        return DEFAULT_CONFIG.copy()
    try:
        with open(CONFIG_FILE, 'r') as f:
            return {**DEFAULT_CONFIG, **json.load(f)}
    except Exception:
        return DEFAULT_CONFIG.copy()

def save_config(config):
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    with open(CONFIG_FILE, 'w') as f:
        json.dump(config, f, indent=4)
