import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Gtk, Adw, Gdk, Gio

from moss.core.chat_manager import chat_manager
from moss.core.mcp_manager import mcp_manager
from moss.core.config import load_config, save_config
from moss.services.async_runner import async_runner
from moss.ui.views.sidebar import SidebarView
from moss.ui.views.chat_view import ChatView
from moss.ui.dialogs.quick_chat import QuickChatDialog
from moss.ui.settings_window import SettingsWindow

class MainWindow(Adw.ApplicationWindow):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        
        self.set_default_size(950, 700)
        self.set_title("Moss")

        # Main Layout
        self.split_view = Adw.NavigationSplitView()
        self.split_view.set_min_sidebar_width(280)
        self.split_view.set_max_sidebar_width(340)
        self.split_view.set_sidebar_width_fraction(0.3)
        self.split_view.set_show_content(True)
        
        self.toast_overlay = Adw.ToastOverlay()
        self.toast_overlay.set_child(self.split_view)
        
        self.set_content(self.toast_overlay)

        # Views
        self.sidebar_view = SidebarView(self)
        self.sidebar_page = Adw.NavigationPage.new_with_tag(
            self.sidebar_view, "History", "History"
        )
        self.split_view.set_sidebar(self.sidebar_page)

        self.chat_view = ChatView(self)
        self.content_page = Adw.NavigationPage.new_with_tag(
            self.chat_view, "Chat", "Chat"
        )
        self.split_view.set_content(self.content_page)
        
        # Breakpoint
        breakpoint = Adw.Breakpoint.new(
            Adw.BreakpointCondition.parse("max-width: 600sp")
        )
        breakpoint.add_setter(self.split_view, "collapsed", True)
        self.add_breakpoint(breakpoint)
        
        # Initial Load
        self.refresh_sidebar()
        if not self.sidebar_view.history_listbox.get_selected_row():
             self.chat_view._refresh_suggestions()

        self._setup_actions()
        self._setup_shortcuts()
        
        # Connect MCP
        async_runner.run_coroutine(mcp_manager.connect_all())

    def add_toast(self, text, timeout=2):
        toast = Adw.Toast.new(text)
        toast.set_timeout(timeout)
        self.toast_overlay.add_toast(toast)

    def refresh_sidebar(self):
        self.sidebar_view.refresh_history()

    def select_chat(self, chat_id):
        self.sidebar_view.select_chat_id(chat_id)

    # --- Actions & Shortcuts ---

    def _setup_shortcuts(self):
        controller = Gtk.EventControllerKey()
        controller.set_propagation_phase(Gtk.PropagationPhase.BUBBLE)
        controller.connect("key-pressed", self._on_window_key_pressed)
        self.add_controller(controller)
        
    def _on_window_key_pressed(self, controller, keyval, keycode, state):
        ctrl = state & Gdk.ModifierType.CONTROL_MASK
        shift = state & Gdk.ModifierType.SHIFT_MASK
        
        if ctrl and keyval == Gdk.KEY_n:
            self.on_new_chat(None)
            return True
            
        if ctrl and keyval == Gdk.KEY_w:
            self._on_delete_chat(None, None)
            return True
            
        if ctrl and keyval == Gdk.KEY_comma:
            self._on_settings_clicked(None)
            return True
            
        if ctrl and shift and keyval in (Gdk.KEY_q, Gdk.KEY_Q):
            self._show_quick_chat()
            return True
            
        return False

    def _setup_actions(self):
        action_del = Gio.SimpleAction.new("delete_chat", None)
        action_del.connect("activate", self._on_delete_chat)
        self.add_action(action_del)
        
        action_ren = Gio.SimpleAction.new("rename_chat", None)
        action_ren.connect("activate", self._on_rename_chat)
        self.add_action(action_ren)
        
        action_clear = Gio.SimpleAction.new("clear_chat", None)
        action_clear.connect("activate", self._on_clear_chat)
        self.add_action(action_clear)
        
        action_export = Gio.SimpleAction.new("export_chat", None)
        action_export.connect("activate", self._on_export_chat)
        self.add_action(action_export)

        action_settings = Gio.SimpleAction.new("settings", None)
        action_settings.connect("activate", self._on_settings_local_action)
        self.add_action(action_settings)
        
        action_quick = Gio.SimpleAction.new("quick_chat", None)
        action_quick.connect("activate", lambda a, p: self._show_quick_chat())
        self.add_action(action_quick)

    # --- Event Handlers (Called by Sidebar/Shortcuts) ---

    def on_new_chat(self, btn):
        chat_manager.current_chat_id = None
        self.chat_view.loaded_chat_id = None
        
        self.sidebar_view.history_listbox.select_row(None)
        
        # Clear UI via ChatView
        while self.chat_view.msg_listbox.get_first_child():
             self.chat_view.msg_listbox.remove(self.chat_view.msg_listbox.get_first_child())
             
        self.chat_view._refresh_suggestions()
        self.chat_view.content_stack.set_visible_child_name("empty")
        
        self.split_view.set_show_content(True)
        self.chat_view.entry.grab_focus()

    def on_chat_selected(self, listbox, row):
        if not row:
            return
        chat_id = row._chat_id
        
        if self.chat_view.loaded_chat_id == chat_id:
            if self.split_view.get_collapsed():
                self.split_view.set_show_content(True)
            self.chat_view.entry.grab_focus()
            return

        conf = load_config()
        if conf.get("last_chat_id") != chat_id:
            conf["last_chat_id"] = chat_id
            save_config(conf)
            
        chat_manager.current_chat_id = chat_id
        self.chat_view.load_chat(chat_id)
        
        if self.split_view.get_collapsed():
            self.split_view.set_show_content(True)
            
        self.chat_view.entry.grab_focus()

    def trigger_rename(self, chat_id):
        chat_manager.current_chat_id = chat_id
        self._on_rename_chat(None, None)
        self.select_chat(chat_id)

    def trigger_delete(self, chat_id):
        chat_manager.current_chat_id = chat_id
        self.select_chat(chat_id)
        self._on_delete_chat(None, None)

    # --- Action Implementations ---

    def _on_delete_chat(self, action, param):
        cid = chat_manager.current_chat_id
        if not cid:
            return
            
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
                self.on_new_chat(None) # Reset UI
                self.refresh_sidebar()
                # Try to select first if exists
                if chat_manager.chats:
                    # Select first (logic handled by refresh usually if we wanted, but let's force)
                    # Actually Sidebar refresh logic might handle it if we passed a flag, but manual is safer
                    self.select_chat(chat_manager.chats[0]["id"])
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
                    self.refresh_sidebar() 
                    self.select_chat(cid)
            dialog.close()
            
        dialog.connect("response", response_cb)
        dialog.present()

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
                chat_manager.clear_chat_messages(cid)
                # Clear UI
                self.chat_view.load_chat(cid) # Reloads empty
            dialog.close()
            
        dialog.connect("response", response_cb)
        dialog.present()

    def _on_export_chat(self, action, param):
        cid = chat_manager.current_chat_id
        chat = chat_manager.get_chat(cid)
        if not chat:
            return
            
        def save_callback(file, result):
            try:
                gfile = file.save_finish(result)
                path = gfile.get_path()
                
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
            
        try:
            dialog = Gtk.FileDialog()
            dialog.set_initial_name(f"{chat['title']}.md")
            dialog.save(self, None, save_callback)
        except AttributeError:
            # Fallback
            native = Gtk.FileChooserNative(
                title="Export Chat",
                transient_for=self,
                action=Gtk.FileChooserAction.SAVE
            )
            native.set_current_name(f"{chat['title']}.md")
            
            def response_cb(d, response):
                if response == Gtk.ResponseType.ACCEPT:
                    path = d.get_file().get_path()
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

    def _on_settings_local_action(self, action, param):
        self._on_settings_clicked(None)

    def _on_settings_clicked(self, btn):
        win = SettingsWindow(self)
        win.present()

    def _show_quick_chat(self):
        dialog = QuickChatDialog(self)
        dialog.present(self)
