import gi
from datetime import datetime
import platform
import os
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')

from gi.repository import Gtk, Adw, GLib, Pango, Gio, Gdk
from chat_manager import chat_manager
from settings import SettingsWindow
from mcp_manager import mcp_manager
from async_runner import async_runner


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
        from api_client import APIClient
        from config import load_config
        from async_runner import async_runner
        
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


class MainWindow(Adw.ApplicationWindow):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.loaded_chat_id = None

        self.set_default_size(950, 700)
        self.set_title("Moss")

        # Main Layout
        self.split_view = Adw.NavigationSplitView()
        
        # Configure adaptive split view sizing
        self.split_view.set_min_sidebar_width(280)
        self.split_view.set_max_sidebar_width(340)
        self.split_view.set_sidebar_width_fraction(0.3)
        self.split_view.set_show_content(True)
        
        # Toast Overlay
        self.toast_overlay = Adw.ToastOverlay()
        self.toast_overlay.set_child(self.split_view)
        
        self.set_content(self.toast_overlay)

        # Sidebar
        self.sidebar_page = Adw.NavigationPage.new_with_tag(
            self._create_sidebar(), "History", "History"
        )
        self.split_view.set_sidebar(self.sidebar_page)

        # Content (Chat Area)
        self.content_page = Adw.NavigationPage.new_with_tag(
            self._create_content(), "Chat", "Chat"
        )
        self.split_view.set_content(self.content_page)
        
        # Create breakpoint for narrow widths (mobile-style adaptive layout)
        breakpoint = Adw.Breakpoint.new(
            Adw.BreakpointCondition.parse("max-width: 600sp")
        )
        breakpoint.add_setter(self.split_view, "collapsed", True)
        self.add_breakpoint(breakpoint)
        
        # Load initial data
        self._refresh_history()
        if not self.history_listbox.get_selected_row():
             self._refresh_suggestions()

        # Actions
        self._setup_actions()
        self._setup_shortcuts()
        
        # Connect MCP Servers
        async_runner.run_coroutine(mcp_manager.connect_all())

    def _scroll_to_bottom(self, force=False):
        if self.is_at_bottom or force:
            vadj = self.scroll.get_vadjustment()
            vadj.set_value(vadj.get_upper())
        return False

    def _on_scroll_changed(self, adj):
        # Show button if not at bottom
        upper = adj.get_upper()
        page_size = adj.get_page_size()
        value = adj.get_value()
        
        # Threshold: 50px from bottom
        distance_from_bottom = upper - value - page_size
        
        if distance_from_bottom < 50:
            self.is_at_bottom = True
        else:
            self.is_at_bottom = False
        
        # Use opacity for smooth fade animation
        if distance_from_bottom > 150:
            self.scroll_btn.set_opacity(1)
            self.scroll_btn.set_sensitive(True)
        else:
            self.scroll_btn.set_opacity(0)
            self.scroll_btn.set_sensitive(False)

    def _setup_shortcuts(self):
        controller = Gtk.EventControllerKey()
        controller.set_propagation_phase(Gtk.PropagationPhase.BUBBLE)
        controller.connect("key-pressed", self._on_window_key_pressed)
        self.add_controller(controller)
        
    def _on_window_key_pressed(self, controller, keyval, keycode, state):
        ctrl = state & Gdk.ModifierType.CONTROL_MASK
        shift = state & Gdk.ModifierType.SHIFT_MASK
        
        # Ctrl+N : New Chat
        if ctrl and keyval == Gdk.KEY_n:
            self._on_new_chat(None)
            return True
            
        # Ctrl+W : Delete Chat (standard close behavior)
        if ctrl and keyval == Gdk.KEY_w:
            # Maybe ask confirm via delete action?
            self._on_delete_chat(None, None)
            return True
            
        # Ctrl+, : Settings
        if ctrl and keyval == Gdk.KEY_comma:
            self._on_settings_clicked(None)
            return True
            
        # Ctrl+Shift+Q : Quick Chat Popup
        if ctrl and shift and keyval in (Gdk.KEY_q, Gdk.KEY_Q):
            self._show_quick_chat()
            return True
            
        return False

    def _setup_actions(self):
        # Delete Action
        action_del = Gio.SimpleAction.new("delete_chat", None)
        action_del.connect("activate", self._on_delete_chat)
        self.add_action(action_del)
        
        # Rename Action
        action_ren = Gio.SimpleAction.new("rename_chat", None)
        action_ren.connect("activate", self._on_rename_chat)
        self.add_action(action_ren)
        
        # Clear Action
        action_clear = Gio.SimpleAction.new("clear_chat", None)
        action_clear.connect("activate", self._on_clear_chat)
        self.add_action(action_clear)
        
        # Export Action
        action_export = Gio.SimpleAction.new("export_chat", None)
        action_export.connect("activate", self._on_export_chat)
        self.add_action(action_export)

        # Settings Action
        action_settings = Gio.SimpleAction.new("settings", None)
        action_settings.connect("activate", self._on_settings_local_action)
        self.add_action(action_settings)
        
        # Regenerate Action
        action_regen = Gio.SimpleAction.new("regenerate", None)
        action_regen.connect("activate", self._on_regenerate)
        self.add_action(action_regen)
        
        # Quick Chat Action
        action_quick = Gio.SimpleAction.new("quick_chat", None)
        action_quick.connect("activate", lambda a, p: self._show_quick_chat())
        self.add_action(action_quick)

    def _on_regenerate(self, action, param):
        cid = chat_manager.current_chat_id
        chat = chat_manager.get_chat(cid)
        if not chat or not chat["messages"]:
            return
            
        # Check if last message is assistant
        last_msg = chat["messages"][-1]
        
        target_message = None
        if last_msg["role"] == "assistant":
            chat["messages"].pop()
            chat_manager.save_history()
            last_row = self.msg_listbox.get_last_child()
            if last_row:
                self.msg_listbox.remove(last_row)
            
            # Now find the last user message to resend
            if chat["messages"] and chat["messages"][-1]["role"] == "user":
                 target_message = chat["messages"][-1]["content"]
        
        elif last_msg["role"] == "user":
            # Just resend this one
            target_message = last_msg["content"]
            
        if target_message:
            # Resend
            self._send_message_thread()
            pass

    def edit_message_at_index(self, index, content):
        # 1. Put content in entry
        self.entry.get_buffer().set_text(content, -1)
        self.entry.grab_focus()
        
        # 2. Truncate history
        cid = chat_manager.current_chat_id
        chat = chat_manager.get_chat(cid)
        if not chat:
            return

        new_msgs = chat["messages"][:index]
        chat["messages"] = new_msgs
        chat_manager.save_history()
        
        # 3. Refresh UI
        self._load_chat_view(cid)
        
        # Move cursor to end of text
        self.entry.set_position(-1)


    def _on_delete_chat(self, action, param):
        cid = chat_manager.current_chat_id
        if not cid:
            return
            
        # Confirmation
        dialog = Adw.MessageDialog(
            transient_for=self,
            heading="Delete Chat?",
            body="This action cannot be undone."
        )
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("delete", "Delete")
        dialog.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)
        
        def response_cb(dialog, response):
            if response == "delete":
                chat_manager.delete_chat(cid)
                # clear UI
                while self.msg_listbox.get_first_child():
                    self.msg_listbox.remove(self.msg_listbox.get_first_child())
                self._refresh_history()
                # If deleted, go to empty state?
                # or select first
                if chat_manager.chats:
                    self._on_chat_selected(None, self.history_listbox.get_row_at_index(0))
                else:
                    self.split_view.set_content(self.content_page) # Ensure content visible?
                    # TODO: Show status page
            dialog.close()
            
        dialog.connect("response", response_cb)
        dialog.present()

    def _on_rename_chat(self, action, param):
        cid = chat_manager.current_chat_id
        chat = chat_manager.get_chat(cid)
        if not chat:
            return

        dialog = Adw.MessageDialog(
            transient_for=self,
            heading="Rename Chat",
        )
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("rename", "Rename")
        
        entry = Gtk.Entry(text=chat["title"])
        dialog.set_extra_child(entry)
        
        def response_cb(dialog, response):
            if response == "rename":
                new_title = entry.get_text()
                if new_title:
                    chat["title"] = new_title
                    chat_manager.save_history()
                    self._refresh_history() 
                    # Reselect current to keep highlight? 
                    # refresh_history wipes list, so we lose selection
                    # Need to re-select cid
                    self._select_chat_id(cid)
            dialog.close()
            
        dialog.connect("response", response_cb)
        dialog.present()
        
    def _select_chat_id(self, chat_id):
        # find row with chat_id and select
        # This iterates rows
        # GtkListBox doesn't easily expose children by data
        i = 0
        while True:
            row = self.history_listbox.get_row_at_index(i)
            if not row:
                break
            if getattr(row, "_chat_id", None) == chat_id:
                self.history_listbox.select_row(row)
                break
            i += 1


    def _on_clear_chat(self, action, param):
        cid = chat_manager.current_chat_id
        if not cid:
            return
            
        dialog = Adw.MessageDialog(
            transient_for=self,
            heading="Clear Chat?",
            body="This will remove all messages from this chat. This cannot be undone."
        )
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("clear", "Clear")
        dialog.set_response_appearance("clear", Adw.ResponseAppearance.DESTRUCTIVE)
        
        def response_cb(dialog, response):
            if response == "clear":
                # Clear from memory/disk
                chat_manager.clear_chat_messages(cid)
                # Clear UI
                while self.msg_listbox.get_first_child():
                    self.msg_listbox.remove(self.msg_listbox.get_first_child())
            dialog.close()
            
        dialog.connect("response", response_cb)
        dialog.present()

    def _on_settings_local_action(self, action, param):
        self._on_settings_clicked(None)



    def _on_export_chat(self, action, param):
        cid = chat_manager.current_chat_id
        chat = chat_manager.get_chat(cid)
        if not chat:
            return
            
        def save_callback(file, result):
            try:
                gfile = file.save_finish(result)
                path = gfile.get_path()
                
                # Create Markdown content
                content = f"# {chat['title']}\n\n"
                for msg in chat["messages"]:
                    role = msg["role"].upper()
                    text = msg["content"]
                    content += f"**{role}**:\n{text}\n\n---\n\n"
                    
                with open(path, "w", encoding="utf-8") as f:
                    f.write(content)
                    
                self.add_toast(f"Exported to {path}")
            except Exception as e:
                self.add_toast(f"Export failed: {e}")
            
        # Gtk.FileDialog (GTK 4.10+) or FileChooserNative
        # Assuming GTK 4.10+ avail, else fallback
        try:
            dialog = Gtk.FileDialog()
            dialog.set_initial_name(f"{chat['title']}.md")
            dialog.save(self, None, save_callback)
        except AttributeError:
            # Fallback for older GTK4
            native = Gtk.FileChooserNative(
                title="Export Chat",
                transient_for=self,
                action=Gtk.FileChooserAction.SAVE
            )
            native.set_current_name(f"{chat['title']}.md")
            
            def response_cb(d, response):
                if response == Gtk.ResponseType.ACCEPT:
                    path = d.get_file().get_path()
                     # Create Markdown content
                    content = f"# {chat['title']}\n\n"
                    for msg in chat["messages"]:
                        role = msg["role"].upper()
                        text = msg["content"]
                        content += f"**{role}**:\n{text}\n\n---\n\n"
                        
                    with open(path, "w", encoding="utf-8") as f:
                        f.write(content)
                    self.add_toast("Exported")
                d.destroy()
                
            native.connect("response", response_cb)
            native.show()

    def _create_sidebar(self):
        # Use ToolbarView for modern sidebar layout
        toolbar_view = Adw.ToolbarView()
        
        # Header
        header = Adw.HeaderBar(show_end_title_buttons=False)
        header.add_css_class("flat") # Make it blend with toolbarview if needed
        toolbar_view.add_top_bar(header)
        
        # Search Button
        search_btn = Gtk.ToggleButton(icon_name="system-search-symbolic")
        search_btn.set_tooltip_text("Search Chats")
        search_btn.connect("toggled", self._on_search_toggled)
        header.pack_start(search_btn)
        
        # New Chat Button
        new_btn = Gtk.Button(icon_name="list-add-symbolic")
        new_btn.set_tooltip_text("New Chat")
        new_btn.connect("clicked", self._on_new_chat)
        header.pack_end(new_btn)
        
        # Search Entry (Hidden by default, shown in a Bar or Reveal)
        self.search_bar = Gtk.SearchBar()
        self.search_entry = Gtk.SearchEntry()
        self.search_entry.connect("search-changed", self._on_search_changed)
        self.search_bar.set_child(self.search_entry)
        self.search_bar.set_key_capture_widget(self) # Capture types
        
        toolbar_view.add_top_bar(self.search_bar)
        
        # connect toggle
        self.search_btn = search_btn

        # List of chats
        self.history_listbox = Gtk.ListBox()
        self.history_listbox.add_css_class("navigation-sidebar")
        self.history_listbox.connect("row-selected", self._on_chat_selected)

        scroll = Gtk.ScrolledWindow()
        scroll.set_child(self.history_listbox)
        scroll.set_vexpand(True)
        
        toolbar_view.set_content(scroll)
        
        return toolbar_view

    def _create_content(self):
        # Use ToolbarView for the main chat area
        toolbar_view = Adw.ToolbarView()
        
        # Header (show_back_button enables navigation when sidebar is collapsed)
        header = Adw.HeaderBar()
        header.set_show_back_button(True)
        self.content_header = header
        
        # Model Selector (Title Widget)
        # We use a Box to center it or just set it as title_widget
        model_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        model_box.add_css_class("linked")
        
        self.model_combo = Gtk.ComboBoxText.new_with_entry()
        self.model_combo.set_entry_text_column(0)
        
        # Initial model list (placeholder) + fetch
        self._refresh_window_models()
            
        # Set current from config
        from config import load_config
        config = load_config()
        current_model = config.get("model", "gpt-4o")
        self.model_combo.get_child().set_text(current_model)
        
        self.model_combo.connect("changed", self._on_model_combo_changed)
        self.model_combo.set_tooltip_text("Select or Type Model Name")
        self.model_combo.set_size_request(200, -1) # Width
        
        header.set_title_widget(self.model_combo)
        
        toolbar_view.add_top_bar(header)
        
        # Chat Actions Menu
        menu = Gio.Menu()
        menu.append("Rename Chat", "win.rename_chat")
        menu.append("Export Chat", "win.export_chat")
        menu.append("Clear Chat", "win.clear_chat")
        menu.append("Delete Chat", "win.delete_chat")
        
        # Separator? Gio.Menu doesn't do separators easily without sections, but that's fine.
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
        # self.msg_listbox.add_css_class("boxed-list") # specific style? No, we want transparent
        self.msg_listbox.set_margin_top(10)
        self.msg_listbox.set_margin_bottom(10)
        
        # Using a Clamp for better readability width
        # Increased to 1000 for better full-screen experience
        # Tightening threshold starts shrinking margins at 800px
        clamp = Adw.Clamp(maximum_size=1000, tightening_threshold=600)
        clamp.set_child(self.msg_listbox)
        self.scroll.set_child(clamp)
        
        # Main content stack (Chat vs Empty State) - actually just switch content of toolbarview?
        # Or better: keep scroll as content, and handle visibility?
        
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
        self.suggestions_box.set_max_children_per_line(3) # Initial guess, FlowBox handles wrapping but this helps limits
        self.suggestions_box.set_selection_mode(Gtk.SelectionMode.NONE)
        self.suggestions_box.set_halign(Gtk.Align.CENTER)
        self.suggestions_box.set_column_spacing(10)
        self.suggestions_box.set_row_spacing(10)
        self.suggestions_box.set_margin_top(20)
        # FlowBox needs a constrained width to wrap, StatusPage should provide it.
        
        # Pool of suggestions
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
        
        self.status_page.set_child(self.suggestions_box)
        
        self.status_page.set_child(self.suggestions_box)
        
        # Initial population deferred to ensure we don't generate if loading history
        # self._refresh_suggestions() 
        
        # Start with empty state if no chat? Handled by logic
        
        # Stack for Content
        self.content_stack = Gtk.Stack()
        self.content_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        
        # Overlay for Scroll Button
        self.chat_overlay = Gtk.Overlay()
        self.chat_overlay.set_child(self.scroll)
        
        # Scroll to Bottom Button
        self.scroll_btn = Gtk.Button(icon_name="go-down-symbolic")
        self.scroll_btn.add_css_class("circular")
        self.scroll_btn.add_css_class("osd") # On Screen Display style
        self.scroll_btn.set_valign(Gtk.Align.END)
        self.scroll_btn.set_halign(Gtk.Align.END)
        self.scroll_btn.set_margin_bottom(20)
        self.scroll_btn.set_margin_end(20)
        self.scroll_btn.set_opacity(0)  # Start hidden with opacity for smooth fade
        self.scroll_btn.set_sensitive(False)
        self.scroll_btn.connect("clicked", lambda b: self._scroll_to_bottom(force=True))
        
        self.chat_overlay.add_overlay(self.scroll_btn)
        
        # Add pages to stack
        self.content_stack.add_named(self.status_page, "empty")
        self.content_stack.add_named(self.chat_overlay, "chat")
        
        # Scroll State
        self.is_at_bottom = True
        
        # Connect scroll event to toggle button visibility
        vadjustment = self.scroll.get_vadjustment()
        vadjustment.connect("value-changed", self._on_scroll_changed)

        toolbar_view.set_content(self.content_stack) 

        # Input Area (Bottom Bar)
        input_container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        input_container.add_css_class("chat-input-area")
        
        input_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        input_row.add_css_class("chat-input-row")
        
        # ScrolledWindow for the TextView
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scrolled.set_max_content_height(150) # Limit height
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
        
        # Key controller for Enter vs Shift+Enter
        key_controller = Gtk.EventControllerKey()
        key_controller.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        key_controller.connect("key-pressed", self._on_entry_key_pressed)
        self.entry.add_controller(key_controller)


        scrolled.set_child(self.entry)
        input_row.append(scrolled)
        
        self.send_btn = Gtk.Button(icon_name="mail-send-symbolic")
        self.send_btn.add_css_class("send-button")
        self.send_btn.add_css_class("suggested-action")
        self.send_btn.set_valign(Gtk.Align.END) # Align to bottom if multiline
        self.send_btn.set_margin_bottom(6) # adjust alignment
        self.send_btn.connect("clicked", self._on_send_clicked)
        input_row.append(self.send_btn)
        
        # Stop Button (Hidden by default)
        self.stop_btn = Gtk.Button(icon_name="process-stop-symbolic")
        self.stop_btn.add_css_class("destructive-action")
        self.stop_btn.set_valign(Gtk.Align.END)
        self.stop_btn.set_margin_bottom(6)
        self.stop_btn.set_visible(False)
        self.stop_btn.connect("clicked", self._on_stop_clicked)
        input_row.append(self.stop_btn)
        
        input_container.append(input_row)
        
        toolbar_view.add_bottom_bar(input_container)

        return toolbar_view

    def _refresh_window_models(self):
        from api_client import APIClient
        from async_runner import async_runner
        from config import load_config
        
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
            models = ["gpt-4o", "gpt-3.5-turbo"] # Fallback
            
        for m in models:
            self.model_combo.append_text(m)
            
        # Restore current selection if possible, otherwise keep entry text
        entry = self.model_combo.get_child()
        current_text = entry.get_text()
        
        # If current text is in models, set active.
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
            # Update config
            from config import load_config, save_config
            config = load_config()
            if config.get("model") != text:
                config["model"] = text
                save_config(config)

    def add_toast(self, text, timeout=2):
        toast = Adw.Toast.new(text)
        toast.set_timeout(timeout)
        self.toast_overlay.add_toast(toast)
        
    def _on_entry_key_pressed(self, controller, keyval, keycode, state):
        
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            if not (state & (Gdk.ModifierType.SHIFT_MASK | Gdk.ModifierType.CONTROL_MASK)):
                self._on_send_clicked(None)
                return True # Stop propagation
        
        if keyval == Gdk.KEY_Up:
            buf = self.entry.get_buffer()
            start, end = buf.get_bounds()
            text = buf.get_text(start, end, True).strip()
            
            if not text:
                cid = chat_manager.current_chat_id
                if cid:
                    chat = chat_manager.get_chat(cid)
                    if chat and chat["messages"]:
                        # Iterate backwards
                        for msg in reversed(chat["messages"]):
                            if msg["role"] == "user":
                                buf.set_text(msg["content"], -1)
                                self.entry.set_position(-1) # Cursor at end
                                return True
        
        return False

    def _on_history_right_click(self, gesture, n_press, x, y, row):
        
        popover = Gtk.Popover()
        popover.set_parent(row)
        
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.set_margin_top(6)
        box.set_margin_bottom(6)
        box.set_margin_start(6)
        box.set_margin_end(6)
        
        # Rename
        btn_ren = Gtk.Button(label="Rename")
        btn_ren.add_css_class("flat")
        btn_ren.connect("clicked", lambda b: [popover.popdown(), self._trigger_rename(row._chat_id)])
        box.append(btn_ren)
        
        # Delete
        btn_del = Gtk.Button(label="Delete")
        btn_del.add_css_class("flat")
        btn_del.add_css_class("destructive-action")
        btn_del.connect("clicked", lambda b: [popover.popdown(), self._trigger_delete(row._chat_id)])
        box.append(btn_del)
        
        popover.set_child(box)
        
        # Point to click
        rect = Gdk.Rectangle()
        rect.x = int(x)
        rect.y = int(y)
        rect.width = 1
        rect.height = 1
        popover.set_pointing_to(rect)
        
        popover.popup()
    
    def _trigger_rename(self, chat_id):
        chat_manager.current_chat_id = chat_id
        self._on_rename_chat(None, None)

        self._select_chat_id(chat_id)

    def _trigger_delete(self, chat_id):
        # Switch to it then delete
        chat_manager.current_chat_id = chat_id
        self._select_chat_id(chat_id) # Ensure UI matches
        self._on_delete_chat(None, None)

    def _on_new_chat(self, btn):
        # Draft Mode: Don't create chat yet.
        chat_manager.current_chat_id = None
        self.loaded_chat_id = None
        
        # Deselect sidebar
        self.history_listbox.select_row(None)
        
        # Clear Message UI
        while self.msg_listbox.get_first_child():
             self.msg_listbox.remove(self.msg_listbox.get_first_child())
             
        # Refresh and Show Empty State
        self._refresh_suggestions()
        self.content_stack.set_visible_child_name("empty")
        
        # Ensure content is visible (for mobile/compact mode)
        self.split_view.set_show_content(True)
        
        self.entry.grab_focus()
        
        # Reset model combo to default?
        # self._refresh_window_models() # keep current selection

    def _on_chat_selected(self, listbox, row):
        if not row:
            return
        chat_id = row._chat_id
        
        # Avoid reloading the same chat if it's already rendered in the UI
        if self.loaded_chat_id == chat_id:
            # In collapsed mode, still navigate to content
            if self.split_view.get_collapsed():
                self.split_view.set_show_content(True)
            # Still grab focus to ensure input entry is ready
            self.entry.grab_focus()
            return

        # Update config with last active chat
        from config import load_config, save_config
        conf = load_config()
        if conf.get("last_chat_id") != chat_id:
            conf["last_chat_id"] = chat_id
            save_config(conf)
            
        chat_manager.current_chat_id = chat_id
        self._load_chat_view(chat_id)
        
        # In collapsed mode, navigate to the content view
        if self.split_view.get_collapsed():
            self.split_view.set_show_content(True)
            
        self.entry.grab_focus()

    def _load_chat_view(self, chat_id):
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
        # Ensure chat view is visible
        if self.content_stack.get_visible_child_name() != "chat":
            self.content_stack.set_visible_child_name("chat")

        from widgets import MessageBubble
        bubble = MessageBubble(role, content)
        self.msg_listbox.append(bubble)
        
        if role == "assistant":
            self.last_ai_bubble = bubble
        else:
            self.last_ai_bubble = None


    def _on_suggestion_clicked(self, prompt):
        import re
        
        # We don't need to force new chat here; if ID is None (Draft Mode), 
        # it will be created on send.
             
        # Check for placeholder syntax [...]
        match = re.search(r"\[(.*?)\]", prompt)
        
        buffer = self.entry.get_buffer()
        
        if match:
            # Clean text: remove brackets but keep content
            placeholder = match.group(1)
            start_offset = match.start()
            end_offset = start_offset + len(placeholder)
            
            clean_text = prompt[:match.start()] + placeholder + prompt[match.end():]
            
            buffer.set_text(clean_text, -1)
            
            # Select the placeholder
            start_iter = buffer.get_iter_at_offset(start_offset)
            end_iter = buffer.get_iter_at_offset(end_offset)
            buffer.select_range(start_iter, end_iter)
        else:
            buffer.set_text(prompt, -1)
            # Move cursor to end
            end_iter = buffer.get_end_iter()
            buffer.place_cursor(end_iter)
            
        self.entry.grab_focus()


    def _on_stop_clicked(self, btn):
        if self.current_task:
            self.current_task.cancel()
            self.current_task = None
            self.add_toast("Generation stopped")
            # UI Update
            self._on_update_ui(None, "done")

    def _on_send_clicked(self, btn):
        buf = self.entry.get_buffer()
        start, end = buf.get_bounds()
        text = buf.get_text(start, end, True).strip()
        
        if not text:
            return
            
        if not text:
            return
            
        cid = chat_manager.current_chat_id
        if not cid:
            # Create a chat NOW
            chat = chat_manager.create_chat()
            cid = chat["id"]
            # Refresh history so it appears in list
            self._refresh_history()
            # Select it? 
            self._select_chat_id(cid)

        # Add message to history
        chat_manager.add_message(cid, "user", text)
        self._refresh_history()
        
        # UI
        self._append_message_ui("user", text)
        buf.set_text("", -1)
        
        # Start processing
        self._send_message_thread()

    def _send_message_thread(self):
        from chat_processor import ChatProcessor
        from config import load_config
        from async_runner import async_runner
        
        config = load_config()
        
        # Get or create a resolved system prompt for this chat
        # This ensures the prompt (including time placeholders) stays consistent
        chat = chat_manager.get_chat(chat_manager.current_chat_id)
        resolved_prompt = None
        if chat:
            resolved_prompt = chat.get("resolved_system_prompt")
            if resolved_prompt is None:
                # First message in this chat - resolve now and cache
                resolved_prompt = ChatProcessor.get_resolved_prompt(config)
                chat["resolved_system_prompt"] = resolved_prompt
                chat_manager.save_history()
        
        processor = ChatProcessor(config, resolved_prompt=resolved_prompt)
        
        # Reset tracker
        self.current_streaming_bubble = None
        self.current_streaming_item = None # The specific item (Reasoning/Content) we are appending to
        self.stream_accumulator = ""
        self.streaming_tool_items = {}  # Track streaming tool calls by index 
        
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
                # Ensure UI resets
                GLib.idle_add(self._on_update_ui, None, "done")
            
        # Submit to background async loop and store task
        self.current_task = async_runner.run_coroutine(task_wrapper())

    def _tick_stream_update(self):
        # Update current streaming item with accumulated content
        if self.stream_accumulator and self.current_streaming_item:
            current = getattr(self.current_streaming_item, "raw_content", "")
            new_text = current + self.stream_accumulator
            self.current_streaming_item.update(new_text, streaming=True)
            self.stream_accumulator = ""
            
        # Continue if task is running, otherwise stop
        if self.current_task:
            return True # call again
        else:
            self.stream_timer_id = None
            return False # stop

    def _on_search_toggled(self, btn):
        self.search_bar.set_search_mode(btn.get_active())
        if not btn.get_active():
            self._refresh_history() # Clear filter

    def _on_search_changed(self, entry):
        query = entry.get_text().lower()
        self._refresh_history(filter_text=query)

    def _refresh_history(self, filter_text=None):
        from utils import get_relative_time
        from config import load_config
        
        conf = load_config()
        last_id = conf.get("last_chat_id")
        found_last = False
        
        # Clear existing without triggering recursive loads
        self.history_listbox.handler_block_by_func(self._on_chat_selected)
        
        while self.history_listbox.get_first_child():
             self.history_listbox.remove(self.history_listbox.get_first_child())
             
        for chat in chat_manager.chats:
            if filter_text:
                # Fuzzy match title
                if filter_text not in chat["title"].lower():
                    continue
                    
            row = Adw.ActionRow(title=chat["title"])
            
            # Subtitle: Relative Time
            timestamp = 0
            if chat["messages"]:
                timestamp = chat["messages"][-1].get("timestamp", 0)
            
            time_str = get_relative_time(timestamp) if timestamp > 0 else ""
            row.set_subtitle(time_str)
            row._chat_id = chat["id"]
            
            # Context Menu
            gesture = Gtk.GestureClick()
            gesture.set_button(3) # Right Click
            gesture.connect("pressed", self._on_history_right_click, row)
            row.add_controller(gesture)
            
            self.history_listbox.append(row)
            
        self.history_listbox.handler_unblock_by_func(self._on_chat_selected)

        # Auto-select logic (after unblocking so it triggers view load)
        if not filter_text:
            # 1. Try last_chat_id (ONLY if we are not in draft mode or explicitly asking for it)
            # Actually, if we are in draft mode (current_chat_id is None), we shouldn't auto-select anything
            # unless this refresh was caused by creating the chat.
            
            current_id = chat_manager.current_chat_id
            
            if current_id:
                # Try to select the current active chat
                 self._select_chat_id(current_id)
                 found_last = True
            
            elif last_id and not current_id:
                 pass

            
            if not found_last and last_id:
                 self._select_chat_id(last_id)
                 if self.history_listbox.get_selected_row():
                     found_last = True
                     chat_manager.current_chat_id = last_id # Restore state


    def _on_update_ui(self, content, type):
        if not self.current_streaming_bubble:
            if type in ["content", "content_delta", "reasoning_delta", "tool_start", "tool_call_delta"]:
                self._append_message_ui("assistant", "")
                self.current_streaming_bubble = self.last_ai_bubble

        if type == "title":
            # Chat title updated, refresh sidebar
            self._refresh_history()
            return
            
        elif type == "tool_approval_request":
            # Content is dict {tool_name, args, future}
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
            self._scroll_to_bottom()

        elif type == "done":
             self.current_task = None
             self.stop_btn.set_visible(False)
             self.send_btn.set_visible(True)
             self.send_btn.set_sensitive(True)
             
             # Flush any pending stream
             self._tick_stream_update()
             
             # Re-render final item with formatting (streaming=False)
             if self.current_streaming_item:
                 txt = getattr(self.current_streaming_item, "raw_content", "")
                 self.current_streaming_item.update(txt, streaming=False)
                 
             self._refresh_history()
             return

        # Handle Stream Types
        if type == "reasoning_delta":
            from widgets import ReasoningItem
            if not isinstance(self.current_streaming_item, ReasoningItem):
                 self.current_streaming_item = self.current_streaming_bubble.add_reasoning("")
            
            self.stream_accumulator += content

        elif type == "content_delta":
            from widgets import ContentItem
            if not isinstance(self.current_streaming_item, ContentItem):
                self.current_streaming_item = self.current_streaming_bubble.add_content("")
            
            self.stream_accumulator += content
            
        elif type == "content":
            # Non-streaming full content update (usually final answer if streaming off)
            # Create content item and set text
            self.current_streaming_item = self.current_streaming_bubble.add_content(content)
            self._refresh_history()
            
        elif type == "tool_call_delta":
            # Streaming tool call update - content is {index, name, args, is_new}
            index = content["index"]
            name = content["name"]
            args = content["args"]
            is_new = content["is_new"]
            
            if is_new:
                # Create a new streaming tool call
                self._tick_stream_update()  # Flush any pending content
                item = self.current_streaming_bubble.add_tool_call(name, args=args, streaming=True)
                self.streaming_tool_items[index] = item
                self.current_streaming_item = None
            elif index in self.streaming_tool_items:
                # Update existing streaming tool call with new args
                item = self.streaming_tool_items[index]
                item.update_args(args)
        
        elif type == "tool_start":
            name = content["name"]
            
            # Find the streaming tool item for this name and mark it complete
            for idx, item in list(self.streaming_tool_items.items()):
                if item.name == name:
                    item.set_complete()
                    self.last_tool_item = item
                    # Remove from streaming items now that it's executing
                    del self.streaming_tool_items[idx]
                    break
            else:
                item = self.current_streaming_bubble.add_tool_call(name, args=content["args"])
                self.last_tool_item = item
            
            self.current_streaming_item = None

        elif type == "tool_result":
             # Tool execution complete - show result
             if hasattr(self, 'last_tool_item') and self.last_tool_item:
                 self.last_tool_item.set_result(content)

        self._scroll_to_bottom()

    def _on_settings_clicked(self, btn):
        from settings import SettingsWindow
        win = SettingsWindow(self)
        win.present()

    def _show_quick_chat(self):
        """Show the quick chat popup dialog."""
        dialog = QuickChatDialog(self)
        dialog.present(self)

    def _refresh_suggestions(self):
        from config import load_config
        config = load_config()
        
        # Clear existing
        while self.suggestions_box.get_first_child():
             self.suggestions_box.remove(self.suggestions_box.get_first_child())
             
        if config.get("enable_ai_suggestions", False):
                        
            loading_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            spinner = Adw.Spinner()
            #spinner.start()
            loading_box.append(spinner)
            lbl = Gtk.Label(label="Generating suggestions...")
            lbl.add_css_class("dim-label")
            loading_box.append(lbl)
            
            self.suggestions_box.append(loading_box)
            
            self._generate_custom_suggestions()
        else:
            # Standard Fallback
            self._show_fallback_suggestions()

    def _show_fallback_suggestions(self):
        import random
        # Clear again to be safe (if switching from loading)
        while self.suggestions_box.get_first_child():
             self.suggestions_box.remove(self.suggestions_box.get_first_child())

        # Pick 3 random
        picks = random.sample(self.all_suggestions, 3)
        
        for label, prompt in picks:
            btn = Gtk.Button(label=label)
            btn.add_css_class("pill")
            # Capture prompt in closure
            btn.connect("clicked", lambda b, p=prompt: self._on_suggestion_clicked(p))
            self.suggestions_box.append(btn)
            
    def _generate_custom_suggestions(self):
        from api_client import APIClient
        from mcp_manager import mcp_manager
        from async_runner import async_runner
        from config import load_config
        import json
        
        config = load_config()
        client = APIClient(config)
        
        def callback(content):
            GLib.idle_add(self._on_suggestions_generated, content)
            
        async def generate():
            # Get tools summary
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
            
            # Simple approach: one-shot chat completion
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
                # Use standardized client method
                content = await client.send_message(messages, stream=False, json_only=True)
                callback(content)
            except Exception as e:
                print(f"Error calling API for suggestions: {e}")
                callback(None) # Signal error

        async_runner.run_coroutine(generate())

    def _on_suggestions_generated(self, content):
        import json
        
        if not content:
             self._show_fallback_suggestions()
             return

        # Parse JSON
        try:
            content = content.replace("```json", "").replace("```", "").strip()
            data = json.loads(content)
            
            if isinstance(data, dict):
                # Try to find a list in the values
                if "suggestions" in data:
                    data = data["suggestions"]
                else:
                    # Fallback: look for any list value
                    found = False
                    for v in data.values():
                        if isinstance(v, list):
                            data = v
                            found = True
                            break
                    if not found:
                         raise ValueError("No list found in JSON object")

            # Validate list
            if not isinstance(data, list):
                raise ValueError("Not a list")
                
            # Clear loading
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


