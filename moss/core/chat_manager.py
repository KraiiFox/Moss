import json
import threading
import uuid
import time
from pathlib import Path
from moss.core.config import load_config

HISTORY_FILE = Path(load_config()['api_provider']) # Actually we store history in a fixed place
DATA_DIR = Path.home() / '.local/share/moss'
HISTORY_FILE = DATA_DIR / 'history.json'

class ChatManager:
    def __init__(self):
        self.chats = [] # List of dicts {id, title, messages}
        self.current_chat_id = None
        self.session_approvals = {} # chat_id -> set(tool_names)
        self._load_history()
        
    def approve_tool_for_session(self, chat_id, tool_name):
        if chat_id not in self.session_approvals:
            self.session_approvals[chat_id] = set()
        self.session_approvals[chat_id].add(tool_name)
        
    def is_tool_approved(self, chat_id, tool_name):
        if chat_id in self.session_approvals:
            return tool_name in self.session_approvals[chat_id]
        return False

    def _load_history(self):
        if not HISTORY_FILE.exists():
            return
        try:
            with open(HISTORY_FILE, 'r') as f:
                self.chats = json.load(f)
            
            # Filter out empty chats (0 messages)
            self.chats = [c for c in self.chats if len(c.get("messages", [])) > 0]
            
            # Sort by last message timestamp descending
            self.chats.sort(key=lambda c: c["messages"][-1]["timestamp"] if c["messages"] else 0, reverse=True)
            
            # Save back immediately if we removed anything
            if len(self.chats) != len(json.load(open(HISTORY_FILE, 'r')) if HISTORY_FILE.exists() else []):
                 self.save_history()

        except Exception as e:
            print(f"Error loading history: {e}")
            self.chats = []

    def save_history(self):
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        with open(HISTORY_FILE, 'w') as f:
            json.dump(self.chats, f, indent=2)

    def create_chat(self):
        # Check if current chat is empty, if so, just return it
        if self.current_chat_id:
            curr = self.get_chat(self.current_chat_id)
            if curr and len(curr["messages"]) == 0:
                return curr

        # Also check if the most recent chat is empty?
        if self.chats and len(self.chats[0]["messages"]) == 0:
            self.current_chat_id = self.chats[0]["id"]
            return self.chats[0]

        new_chat = {
            "id": str(uuid.uuid4()),
            "title": "New Chat",
            "messages": [],
            "resolved_system_prompt": None  # Will be set on first message
        }
        self.chats.insert(0, new_chat)
        self.current_chat_id = new_chat["id"]
        self.save_history()
        return new_chat

    def get_chat(self, chat_id):
        for chat in self.chats:
            if chat["id"] == chat_id:
                return chat
        return None

    def clear_chat_messages(self, chat_id):
        chat = self.get_chat(chat_id)
        if chat:
            chat["messages"] = []
            self.save_history()

    def update_chat_title(self, chat_id, title):
        chat = self.get_chat(chat_id)
        if chat:
            chat["title"] = title
            self.save_history()

    def add_message(self, chat_id, role, content, **kwargs):
        chat = self.get_chat(chat_id)
        if chat:
            msg = {
                "role": role,
                "content": content,
                "timestamp": time.time()
            }
            msg.update(kwargs)
            chat["messages"].append(msg)
            
            # Update title if it's the first user message
            if len(chat["messages"]) <= 2 and role == "user":
                chat["title"] = content[:30] + "..." if len(content) > 30 else content
            
            # Move to front (Last Updated)
            if self.chats[0]["id"] != chat_id:
                self.chats.remove(chat)
                self.chats.insert(0, chat)
                
            self.save_history()
            return chat
        return None

    def delete_chat(self, chat_id):
        self.chats = [c for c in self.chats if c["id"] != chat_id]
        if self.current_chat_id == chat_id:
            self.current_chat_id = None
        self.save_history()

    def delete_all_chats(self):
        self.chats = []
        self.current_chat_id = None
        self.save_history()

    def export_history(self, file_path):
        try:
            with open(file_path, 'w', encoding='utf-8') as f:
                json.dump(self.chats, f, indent=2, ensure_ascii=False)
            return True
        except Exception as e:
            print(f"Export failed: {e}")
            return False

chat_manager = ChatManager()
