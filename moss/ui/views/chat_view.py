import gi
import platform
import os
from datetime import datetime
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Gtk, Adw, Gdk, Gio, GLib, Pango

from moss.core.chat_manager import chat_manager
from moss.core.config import load_config, save_config
from moss.services.api_client import APIClient
from moss.services.async_runner import async_runner
from moss.services.chat_processor import ChatProcessor
from moss.core.mcp_manager import mcp_manager
from moss.ui.widgets.message_bubble import MessageBubble, ReasoningItem, ContentItem

class ChatView(Adw.Bin):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.toolbar_view = Adw.ToolbarView()
        self.set_child(self.toolbar_view)
        
        self.loaded_chat_id = None
        self.current_task = None
        
        # State
        self.is_at_bottom = True
        self.last_ai_bubble = None
        self.active_tool_items = {} 
        self.current_streaming_bubble = None
        self.current_streaming_item = None
        self.stream_accumulator = ""
        self.streaming_tool_items = {} 
        self.stream_timer_id = None
        
        self.all_suggestions = [
            ("Brainstorm Ideas", "Give me 5 creative ideas for [a birthday party]"),
            ("Write Code", "Write a Python script to [scrape a website]"),
            ("Explain Concept", "Explain [quantum computing] like I'm 5"),
            ("Plan Trip", "Plan a 3-day itinerary for [Tokyo]"),
            ("Draft Email", "Draft a professional email to [reschedule a meeting]"),
            ("Debug Code", "Help me find the bug in [this function]"),
            ("Linux Help", "What is the command to [find large files]?"),
            ("Git Help", "How do I [undo the last commit]?"),
            ("Write Story", "Write a short story about [a robot who loves gardening]"),
            ("Recipe Ideas", "Give me a recipe for [a vegan lasagna]"),
            ("Regex Help", "Write a regex to match [email addresses]"),
            ("Convert Data", "Convert this [JSON] to CSV")
        ]

        self._setup_ui()
        
    def _setup_ui(self):
        # Header (show_back_button enables navigation when sidebar is collapsed)
        header = Adw.HeaderBar()
        header.set_show_back_button(True)
        self.content_header = header
        
        # Model Selector (Title Widget)
        self.model_combo = Gtk.ComboBoxText.new_with_entry()
        self.model_combo.set_entry_text_column(0)
        
        # Initial model list (placeholder) + fetch
        self._refresh_window_models()
            
        # Set current from config
        config = load_config()
        current_model = config.get("model", "gpt-4o")
        self.model_combo.get_child().set_text(current_model)
        
        self.model_combo.connect("changed", self._on_model_combo_changed)
        self.model_combo.set_tooltip_text("Select or Type Model Name")
        self.model_combo.set_size_request(200, -1) 
        
        header.set_title_widget(self.model_combo)
        
        self.toolbar_view.add_top_bar(header)
        
        # Chat Actions Menu
        menu = Gio.Menu()
        menu.append("Rename Chat", "win.rename_chat")
        menu.append("Export Chat", "win.export_chat")
        menu.append("Clear Chat", "win.clear_chat")
        menu.append("Delete Chat", "win.delete_chat")
        
        section = Gio.Menu()
        section.append("Settings", "win.settings")
        menu.append_section(None, section)
        
        menu_btn = Gtk.MenuButton()
        menu_btn.set_icon_name("view-more-symbolic")
        menu_btn.set_menu_model(menu)
        menu_btn.set_tooltip_text("Chat Options")
        
        header.pack_end(menu_btn)
        
        # Chat Area
        self.scroll = Gtk.ScrolledWindow()
        self.scroll.set_vexpand(True)
        
        self.msg_listbox = Gtk.ListBox()
        self.msg_listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        self.msg_listbox.set_margin_top(10)
        self.msg_listbox.set_margin_bottom(10)
        
        clamp = Adw.Clamp(maximum_size=1000, tightening_threshold=600)
        clamp.set_child(self.msg_listbox)
        self.scroll.set_child(clamp)
        
        # Empty State
        self.status_page = Adw.StatusPage(
            icon_name="dialog-information-symbolic",
            title="Welcome to Moss",
            description="Start a new chat or choose a suggestion."
        )
        self.status_page.set_vexpand(True)
        
        # Suggestions Box
        self.suggestions_box = Gtk.FlowBox()
        self.suggestions_box.set_valign(Gtk.Align.START)
        self.suggestions_box.set_max_children_per_line(3)
        self.suggestions_box.set_selection_mode(Gtk.SelectionMode.NONE)
        self.suggestions_box.set_halign(Gtk.Align.CENTER)
        self.suggestions_box.set_column_spacing(10)
        self.suggestions_box.set_row_spacing(10)
        self.suggestions_box.set_margin_top(20)
        
        self.status_page.set_child(self.suggestions_box)
        
        # Stack for Content
        self.content_stack = Gtk.Stack()
        self.content_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        
        # Overlay for Scroll Button
        self.chat_overlay = Gtk.Overlay()
        self.chat_overlay.set_child(self.scroll)
        
        # Scroll to Bottom Button
        self.scroll_btn = Gtk.Button(icon_name="go-down-symbolic")
        self.scroll_btn.add_css_class("circular")
        self.scroll_btn.add_css_class("osd") 
        self.scroll_btn.set_valign(Gtk.Align.END)
        self.scroll_btn.set_halign(Gtk.Align.END)
        self.scroll_btn.set_margin_bottom(20)
        self.scroll_btn.set_margin_end(20)
        self.scroll_btn.set_opacity(0)  
        self.scroll_btn.set_sensitive(False)
        self.scroll_btn.connect("clicked", lambda b: self._scroll_to_bottom(force=True))
        
        self.chat_overlay.add_overlay(self.scroll_btn)
        
        # Add pages to stack
        self.content_stack.add_named(self.status_page, "empty")
        self.content_stack.add_named(self.chat_overlay, "chat")
        
        # Connect scroll event
        vadjustment = self.scroll.get_vadjustment()
        vadjustment.connect("value-changed", self._on_scroll_changed)
        vadjustment.connect("changed", self._on_adjustment_changed)

        self.toolbar_view.set_content(self.content_stack) 

        # Input Area (Bottom Bar)
        input_container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        input_container.add_css_class("chat-input-area")
        
        input_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        input_row.add_css_class("chat-input-row")
        
        # ScrolledWindow for the TextView
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scrolled.set_max_content_height(150)
        scrolled.set_propagate_natural_height(True)
        scrolled.set_hexpand(True)
        scrolled.set_valign(Gtk.Align.CENTER)
        scrolled.add_css_class("transparent-scroll")
        
        self.entry = Gtk.TextView()
        self.entry.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.entry.set_left_margin(10)
        self.entry.set_right_margin(10)
        self.entry.set_top_margin(8)
        self.entry.set_bottom_margin(8)
        self.entry.add_css_class("message-input") 
        
        key_controller = Gtk.EventControllerKey()
        key_controller.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        key_controller.connect("key-pressed", self._on_entry_key_pressed)
        self.entry.add_controller(key_controller)

        scrolled.set_child(self.entry)
        input_row.append(scrolled)
        
        self.send_btn = Gtk.Button(icon_name="mail-send-symbolic")
        self.send_btn.add_css_class("send-button")
        self.send_btn.add_css_class("suggested-action")
        self.send_btn.set_valign(Gtk.Align.END)
        self.send_btn.set_margin_bottom(6)
        self.send_btn.connect("clicked", self._on_send_clicked)
        input_row.append(self.send_btn)
        
        self.stop_btn = Gtk.Button(icon_name="process-stop-symbolic")
        self.stop_btn.add_css_class("destructive-action")
        self.stop_btn.set_valign(Gtk.Align.END)
        self.stop_btn.set_margin_bottom(6)
        self.stop_btn.set_visible(False)
        self.stop_btn.connect("clicked", self._on_stop_clicked)
        input_row.append(self.stop_btn)
        
        input_container.append(input_row)
        
        self.toolbar_view.add_bottom_bar(input_container)

    def load_chat(self, chat_id):
        self.loaded_chat_id = chat_id
        chat = chat_manager.get_chat(chat_id)
        if not chat:
            return
        
        # Clear messages
        while self.msg_listbox.get_first_child():
            self.msg_listbox.remove(self.msg_listbox.get_first_child())
        
        self.last_ai_bubble = None
        self.active_tool_items = {} 

        if not chat["messages"]:
            self._refresh_suggestions()
            self.content_stack.set_visible_child_name("empty")
        else:
            self.content_stack.set_visible_child_name("chat")

        for msg in chat["messages"]:
            role = msg["role"]
            content = msg["content"]
            
            if role == "user":
                self._append_message_ui(role, content)
                self.last_ai_bubble = None
                self.active_tool_items = {} 
                
            elif role == "assistant":
                if not self.last_ai_bubble:
                    self._append_message_ui(role, "")
                
                bubble = self.last_ai_bubble
                
                if msg.get("reasoning_content"):
                    bubble.add_reasoning(msg["reasoning_content"])

                if content:
                    bubble.add_content(content)
                    
                if msg.get("tool_calls"):
                    for tc in msg["tool_calls"]:
                        fn = tc.get("function", {})
                        name = fn.get("name", "Unknown")
                        args = fn.get("arguments", "")
                        tid = tc.get("id")
                        
                        item = bubble.add_tool_call(name, args, tool_call_id=tid)
                        if tid:
                            self.active_tool_items[tid] = item
                    
            elif role == "tool":
                tid = msg.get("tool_call_id")
                if tid and tid in self.active_tool_items:
                    self.active_tool_items[tid].set_result(content)
                else:
                    if self.last_ai_bubble:
                        self.last_ai_bubble.add_content(f"**Tool Result:**\n{content}")

        GLib.timeout_add(100, self._scroll_to_bottom)

    def _append_message_ui(self, role, content, msg_obj=None):
        if self.content_stack.get_visible_child_name() != "chat":
            self.content_stack.set_visible_child_name("chat")

        bubble = MessageBubble(role, content)
        self.msg_listbox.append(bubble)
        
        if role == "assistant":
            self.last_ai_bubble = bubble
        else:
            self.last_ai_bubble = None
            
        # Force scroll to bottom for new messages
        GLib.idle_add(lambda: self._scroll_to_bottom(force=True))

    def _scroll_to_bottom(self, force=False):
        vadj = self.scroll.get_vadjustment()
        # Ensure we calculate the correct max value
        max_value = vadj.get_upper() - vadj.get_page_size()
        
        # Sanity check
        if max_value < 0:
            max_value = 0
            
        if self.is_at_bottom or force:
            # Only set if we are not already there (tolerance 1.0)
            if abs(vadj.get_value() - max_value) > 1.0:
                vadj.set_value(max_value)
        return False

    def _on_adjustment_changed(self, adj):
        if self.is_at_bottom:
            # Queue scroll to ensure layout is complete and upper is fresh
            GLib.idle_add(lambda: self._scroll_to_bottom(force=True))

    def _on_scroll_changed(self, adj):
        upper = adj.get_upper()
        page_size = adj.get_page_size()
        value = adj.get_value()
        
        distance_from_bottom = upper - value - page_size
        
        if distance_from_bottom < 50:
            self.is_at_bottom = True
        else:
            self.is_at_bottom = False
        
        if distance_from_bottom > 150:
            self.scroll_btn.set_opacity(1)
            self.scroll_btn.set_sensitive(True)
        else:
            self.scroll_btn.set_opacity(0)
            self.scroll_btn.set_sensitive(False)

    def _refresh_window_models(self):
        config = load_config()
        client = APIClient(config)
        
        def callback(models):
            GLib.idle_add(self._update_window_model_list, models)
            
        async def fetch():
            models = await client.get_models()
            callback(models)
            
        async_runner.run_coroutine(fetch())

    def _update_window_model_list(self, models):
        self.model_combo.remove_all()
        if not models:
            models = ["gpt-4o", "gpt-3.5-turbo"]
            
        for m in models:
            self.model_combo.append_text(m)
            
        entry = self.model_combo.get_child()
        current_text = entry.get_text()
        
        found = False
        for i, m in enumerate(models):
             if m == current_text:
                 self.model_combo.set_active(i)
                 found = True
                 break
        
        if not found and current_text:
             entry.set_text(current_text)

    def _on_model_combo_changed(self, combo):
        text = combo.get_child().get_text()
        if text:
            config = load_config()
            if config.get("model") != text:
                config["model"] = text
                save_config(config)

    def _on_entry_key_pressed(self, controller, keyval, keycode, state):
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            if not (state & (Gdk.ModifierType.SHIFT_MASK | Gdk.ModifierType.CONTROL_MASK)):
                self._on_send_clicked(None)
                return True
        
        if keyval == Gdk.KEY_Up:
            buf = self.entry.get_buffer()
            start, end = buf.get_bounds()
            text = buf.get_text(start, end, True).strip()
            
            if not text:
                cid = chat_manager.current_chat_id
                if cid:
                    chat = chat_manager.get_chat(cid)
                    if chat and chat["messages"]:
                        for msg in reversed(chat["messages"]):
                            if msg["role"] == "user":
                                buf.set_text(msg["content"], -1)
                                self.entry.set_position(-1) 
                                return True
        return False

    def _on_stop_clicked(self, btn):
        if self.current_task:
            self.current_task.cancel()
            self.current_task = None
            self.window.add_toast("Generation stopped")
            self._on_update_ui(None, "done")

    def _on_send_clicked(self, btn):
        buf = self.entry.get_buffer()
        start, end = buf.get_bounds()
        text = buf.get_text(start, end, True).strip()
        
        if not text:
            return
            
        cid = chat_manager.current_chat_id
        if not cid:
            chat = chat_manager.create_chat()
            cid = chat["id"]
            self.window.refresh_sidebar()
            self.window.select_chat(cid)

        chat_manager.add_message(cid, "user", text)
        self.window.refresh_sidebar()
        
        self._append_message_ui("user", text)
        buf.set_text("", -1)
        
        self._send_message_thread()

    def _send_message_thread(self):
        config = load_config()
        
        chat = chat_manager.get_chat(chat_manager.current_chat_id)
        resolved_prompt = None
        if chat:
            resolved_prompt = chat.get("resolved_system_prompt")
            if resolved_prompt is None:
                resolved_prompt = ChatProcessor.get_resolved_prompt(config)
                chat["resolved_system_prompt"] = resolved_prompt
                chat_manager.save_history()
        
        processor = ChatProcessor(config, resolved_prompt=resolved_prompt)
        
        self.current_streaming_bubble = None
        self.current_streaming_item = None
        self.stream_accumulator = ""
        self.streaming_tool_items = {} 
        
        self.stream_timer_id = GLib.timeout_add(50, self._tick_stream_update)
        
        self.send_btn.set_visible(False)
        self.stop_btn.set_visible(True)
        
        def callback(content, type="content"):
            GLib.idle_add(self._on_update_ui, content, type)
            
        import asyncio
        async def task_wrapper():
            try:
                await processor.process_message(
                    chat_manager.current_chat_id,
                    None, 
                    callback
                )
            except asyncio.CancelledError:
                pass
            finally:
                GLib.idle_add(self._on_update_ui, None, "done")
            
        self.current_task = async_runner.run_coroutine(task_wrapper())

    def _tick_stream_update(self):
        if self.stream_accumulator and self.current_streaming_item:
            current = getattr(self.current_streaming_item, "raw_content", "")
            new_text = current + self.stream_accumulator
            self.current_streaming_item.update(new_text, streaming=True)
            self.stream_accumulator = ""
            
        if self.current_task:
            return True 
        else:
            self.stream_timer_id = None
            return False 

    def _on_update_ui(self, content, type):
        if not self.current_streaming_bubble:
            if type in ["content", "content_delta", "reasoning_delta", "tool_start", "tool_call_delta"]:
                self._append_message_ui("assistant", "")
                self.current_streaming_bubble = self.last_ai_bubble

        if type == "title":
            self.window.refresh_sidebar()
            return
            
        elif type == "tool_approval_request":
            # If we were reasoning, mark it complete
            if isinstance(self.current_streaming_item, ReasoningItem):
                self.current_streaming_item.set_complete()
                self.current_streaming_item = None

            tool_name = content["tool_name"]
            args = content["args"]
            future = content["future"]
            
            def on_approve(widget):
                loop = future.get_loop()
                loop.call_soon_threadsafe(future.set_result, "approve")
                widget.get_parent().remove(widget)
                
            def on_reject(widget):
                loop = future.get_loop()
                loop.call_soon_threadsafe(future.set_result, "reject")
                widget.get_parent().remove(widget)
                
            def on_approve_session(widget):
                loop = future.get_loop()
                loop.call_soon_threadsafe(future.set_result, "approve_session")
                widget.get_parent().remove(widget)
            
            if self.current_streaming_bubble:
                self.current_streaming_bubble.add_approval_request(
                    tool_name, args, on_approve, on_reject, on_approve_session
                )
            
            # Force scroll to bottom to ensure the approval request is visible
            GLib.idle_add(lambda: self._scroll_to_bottom(force=True))

        elif type == "done":
             self.current_task = None
             self.stop_btn.set_visible(False)
             self.send_btn.set_visible(True)
             self.send_btn.set_sensitive(True)
             
             self._tick_stream_update()
             
             if self.current_streaming_item:
                 txt = getattr(self.current_streaming_item, "raw_content", "")
                 self.current_streaming_item.update(txt, streaming=False)
                 
             self.window.refresh_sidebar()
             return

        if type == "reasoning_delta":
            if not isinstance(self.current_streaming_item, ReasoningItem):
                 # If we were streaming something else, finalize it? 
                 # Usually reasoning comes first.
                 self.current_streaming_item = self.current_streaming_bubble.add_reasoning("", streaming=True)
            
            self.stream_accumulator += content

        elif type == "content_delta":
            # If we were reasoning, mark it complete before switching
            if isinstance(self.current_streaming_item, ReasoningItem):
                self.current_streaming_item.set_complete()
                # Also flush any pending accumulator to the reasoning item before switching?
                if self.stream_accumulator:
                    current = getattr(self.current_streaming_item, "raw_content", "")
                    self.current_streaming_item.update(current + self.stream_accumulator, streaming=False)
                    self.stream_accumulator = ""
                self.current_streaming_item = None

            if not isinstance(self.current_streaming_item, ContentItem):
                self.current_streaming_item = self.current_streaming_bubble.add_content("")
            
            self.stream_accumulator += content
            
        elif type == "content":
            # If we were reasoning, mark it complete
            if isinstance(self.current_streaming_item, ReasoningItem):
                self.current_streaming_item.set_complete()
                
            self.current_streaming_item = self.current_streaming_bubble.add_content(content)
            self.window.refresh_sidebar()
            
        elif type == "tool_call_delta":
            # If we were reasoning, mark it complete
            if isinstance(self.current_streaming_item, ReasoningItem):
                self.current_streaming_item.set_complete()
                self.current_streaming_item = None
                
            index = content["index"]
            name = content["name"]
            args = content["args"]
            is_new = content["is_new"]
            
            if is_new:
                self._tick_stream_update() 
                item = self.current_streaming_bubble.add_tool_call(name, args=args, streaming=True)
                self.streaming_tool_items[index] = item
                self.current_streaming_item = None
            elif index in self.streaming_tool_items:
                item = self.streaming_tool_items[index]
                item.update_args(args)
        
        elif type == "tool_start":
            # If we were reasoning, mark it complete (for non-streaming or delayed cases)
            if isinstance(self.current_streaming_item, ReasoningItem):
                self.current_streaming_item.set_complete()
                self.current_streaming_item = None
                
            name = content["name"]
            
            for idx, item in list(self.streaming_tool_items.items()):
                if item.name == name:
                    item.set_complete()
                    self.last_tool_item = item
                    del self.streaming_tool_items[idx]
                    break
            else:
                item = self.current_streaming_bubble.add_tool_call(name, args=content["args"])
                self.last_tool_item = item
            
            self.current_streaming_item = None

        elif type == "tool_result":
             if hasattr(self, 'last_tool_item') and self.last_tool_item:
                 self.last_tool_item.set_result(content)

        self._scroll_to_bottom()

    def _refresh_suggestions(self):
        config = load_config()
        
        while self.suggestions_box.get_first_child():
             self.suggestions_box.remove(self.suggestions_box.get_first_child())
             
        if config.get("enable_ai_suggestions", False):
            loading_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            spinner = Adw.Spinner()
            loading_box.append(spinner)
            lbl = Gtk.Label(label="Generating suggestions...")
            lbl.add_css_class("dim-label")
            loading_box.append(lbl)
            
            self.suggestions_box.append(loading_box)
            self._generate_custom_suggestions()
        else:
            self._show_fallback_suggestions()

    def _show_fallback_suggestions(self):
        import random
        while self.suggestions_box.get_first_child():
             self.suggestions_box.remove(self.suggestions_box.get_first_child())

        picks = random.sample(self.all_suggestions, 3)
        
        for label, prompt in picks:
            btn = Gtk.Button(label=label)
            btn.add_css_class("pill")
            btn.connect("clicked", lambda b, p=prompt: self._on_suggestion_clicked(p))
            self.suggestions_box.append(btn)
            
    def _generate_custom_suggestions(self):
        import json
        config = load_config()
        client = APIClient(config)
        
        def callback(content):
            GLib.idle_add(self._on_suggestions_generated, content)
            
        async def generate():
            tools = await mcp_manager.list_tools()
            tool_desc = []
            for t in tools:
                tool_desc.append(f"- {t['function']['name']}: {t['function'].get('description', '')}")
            
            tool_str = "\n".join(tool_desc) if tool_desc else "No external tools enabled."
            
            prompt = """
            You are an expert suggestions generator.
            You generate unique and helpful suggestions for the user based on the available tools and the current context.
            CRITICAL: The suggestions must be completely natural language requests that a user would type. 
            Do NOT mention tool names, parameter names, or technical details in the prompt text.
            Do NOT say "Use the search tool to...", instead say "Search for..." or "Find out...".
            Make them sound like human queries.
            """
            
            messages = [{"role": "system", "content": prompt}, {"role": "user", "content": f"""
            Current Date: {datetime.now().strftime('%Y-%m-%d')}
            OS: {platform.system()}
            Distro: {platform.freedesktop_os_release().get('PRETTY_NAME', 'Unknown')}
            Desktop Environment: {os.environ.get('XDG_CURRENT_DESKTOP', 'Unknown')}
            Username: {os.environ.get('USER', 'Unknown')}

            Available Tools:
            {tool_str}
            
            Generate 3 creative, distinct user prompts that effectively demonstrate these tools (or general capabilities if no tools).
            Focus on practical or interesting use cases.
            Make use of multiple tools at once if possible, make it a multi-step request.
            Use [bracketed text] for placeholders that the user might want to change.

            
            Output strictly in this JSON format:
            {{
                "suggestions": [
                    {{"label": "Short Title", "prompt": "The natural language prompt with [placeholders]"}},
                    ...
                ]
            }}"""}]
            
            try:
                content = await client.send_message(messages, stream=False, json_only=True)
                callback(content)
            except Exception as e:
                print(f"Error calling API for suggestions: {e}")
                callback(None) 

        async_runner.run_coroutine(generate())

    def _on_suggestions_generated(self, content):
        import json
        if not content:
             self._show_fallback_suggestions()
             return

        try:
            content = content.replace("```json", "").replace("```", "").strip()
            data = json.loads(content)
            
            if isinstance(data, dict):
                if "suggestions" in data:
                    data = data["suggestions"]
                else:
                    found = False
                    for v in data.values():
                        if isinstance(v, list):
                            data = v
                            found = True
                            break
                    if not found:
                         raise ValueError("No list found in JSON object")

            if not isinstance(data, list):
                raise ValueError("Not a list")
                
            while self.suggestions_box.get_first_child():
                 self.suggestions_box.remove(self.suggestions_box.get_first_child())
                 
            for item in data:
                label = item.get("label", "Suggestion")
                prompt = item.get("prompt", "")
                
                btn = Gtk.Button(label=label)
                btn.add_css_class("pill")
                btn.connect("clicked", lambda b, p=prompt: self._on_suggestion_clicked(p))
                self.suggestions_box.append(btn)
                
        except Exception as e:
            print(f"Error generating suggestions: {e}")
            self._show_fallback_suggestions()

    def _on_suggestion_clicked(self, prompt):
        import re
        
        match = re.search(r"\s*\[(.*?)\]", prompt)
        buffer = self.entry.get_buffer()
        
        if match:
            placeholder = match.group(1)
            start_offset = match.start()
            end_offset = start_offset + len(placeholder)
            
            clean_text = prompt[:match.start()] + placeholder + prompt[match.end():]
            
            buffer.set_text(clean_text, -1)
            
            start_iter = buffer.get_iter_at_offset(start_offset)
            end_iter = buffer.get_iter_at_offset(end_offset)
            buffer.select_range(start_iter, end_iter)
        else:
            buffer.set_text(prompt, -1)
            end_iter = buffer.get_end_iter()
            buffer.place_cursor(end_iter)
            
        self.entry.grab_focus()
