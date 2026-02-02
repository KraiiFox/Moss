import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')

from gi.repository import Gtk, Adw, GLib, Pango

class QuickChatDialog(Adw.Dialog):
    """Quick popup dialog for rapid chat interactions.
    
    Presents as a floating dialog on desktop or bottom sheet on mobile.
    Uses a temporary session - messages are not saved to chat history.
    """
    
    def __init__(self, parent_window):
        super().__init__()
        self.parent_window = parent_window
        self.set_title("Quick Chat")
        self.set_content_width(500)
        self.set_content_height(450)
        
        # Temporary message history for this session
        self.temp_messages = []
        self.current_task = None
        
        self._build_ui()
        
    def _build_ui(self):
        # Main toolbar view
        toolbar_view = Adw.ToolbarView()
        
        # Header bar
        header = Adw.HeaderBar()
        header.set_show_end_title_buttons(True)
        
        # Clear button
        clear_btn = Gtk.Button(icon_name="edit-clear-symbolic")
        clear_btn.set_tooltip_text("Clear conversation")
        clear_btn.connect("clicked", self._on_clear)
        header.pack_start(clear_btn)
        
        toolbar_view.add_top_bar(header)
        
        # Content area
        content_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        
        # Response area (scrollable)
        scroll = Gtk.ScrolledWindow()
        scroll.set_vexpand(True)
        scroll.add_css_class("quick-chat-scroll")
        
        # Message list
        self.msg_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.msg_box.set_margin_top(12)
        self.msg_box.set_margin_bottom(12)
        self.msg_box.set_margin_start(12)
        self.msg_box.set_margin_end(12)
        
        scroll.set_child(self.msg_box)
        content_box.append(scroll)
        
        # Input area
        input_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        input_box.set_margin_top(8)
        input_box.set_margin_bottom(12)
        input_box.set_margin_start(12)
        input_box.set_margin_end(12)
        input_box.add_css_class("quick-chat-input")
        
        self.entry = Gtk.Entry()
        self.entry.set_hexpand(True)
        self.entry.set_placeholder_text("Ask a quick question...")
        self.entry.add_css_class("quick-chat-entry")
        self.entry.connect("activate", self._on_send)
        input_box.append(self.entry)
        
        self.send_btn = Gtk.Button(icon_name="mail-send-symbolic")
        self.send_btn.add_css_class("suggested-action")
        self.send_btn.add_css_class("circular")
        self.send_btn.connect("clicked", self._on_send)
        input_box.append(self.send_btn)
        
        # Spinner for loading state
        self.spinner = Gtk.Spinner()
        self.spinner.set_visible(False)
        input_box.append(self.spinner)
        
        content_box.append(input_box)
        toolbar_view.set_content(content_box)
        
        self.set_child(toolbar_view)
        
    def _on_clear(self, btn):
        """Clear the conversation."""
        self.temp_messages = []
        while self.msg_box.get_first_child():
            self.msg_box.remove(self.msg_box.get_first_child())
        self.entry.grab_focus()
        
    def _add_message_bubble(self, role, content):
        """Add a message bubble to the dialog."""
        bubble = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        bubble.add_css_class("quick-chat-bubble")
        
        if role == "user":
            bubble.add_css_class("quick-chat-user")
            bubble.set_halign(Gtk.Align.END)
        else:
            bubble.add_css_class("quick-chat-assistant")
            bubble.set_halign(Gtk.Align.START)
        
        label = Gtk.Label()
        label.set_markup(content if role == "assistant" else GLib.markup_escape_text(content))
        label.set_wrap(True)
        label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        label.set_xalign(0)
        label.set_selectable(True)
        label.set_max_width_chars(50)
        bubble.append(label)
        
        self.msg_box.append(bubble)
        return bubble
        
    def _on_send(self, widget):
        """Send a quick message."""
        text = self.entry.get_text().strip()
        if not text:
            return
            
        # Add user message
        self.temp_messages.append({"role": "user", "content": text})
        self._add_message_bubble("user", text)
        self.entry.set_text("")
        
        # Show loading state
        self.send_btn.set_visible(False)
        self.spinner.set_visible(True)
        self.spinner.start()
        self.entry.set_sensitive(False)
        
        # Send to API
        self._process_message()
        
    def _process_message(self):
        """Process the message through the API."""
        from moss.services.api_client import APIClient
        from moss.core.config import load_config
        from moss.services.async_runner import async_runner
        
        config = load_config()
        client = APIClient(config)
        
        # Build messages with system prompt
        system_prompt = config.get("system_prompt", "You are a helpful assistant.")
        messages = [{"role": "system", "content": system_prompt}] + self.temp_messages
        
        def on_response(content):
            GLib.idle_add(self._on_response_received, content)
            
        async def send():
            try:
                response = await client.send_message(messages, stream=False)
                on_response(response)
            except Exception as e:
                on_response(f"Error: {str(e)}")
                
        self.current_task = async_runner.run_coroutine(send())
        
    def _on_response_received(self, content):
        """Handle received response."""
        # Hide loading state
        self.spinner.stop()
        self.spinner.set_visible(False)
        self.send_btn.set_visible(True)
        self.entry.set_sensitive(True)
        
        # Add assistant response
        self.temp_messages.append({"role": "assistant", "content": content})
        self._add_message_bubble("assistant", content)
        
        self.entry.grab_focus()
        self.current_task = None
