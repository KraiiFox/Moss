import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Gtk, Adw, Gdk

from moss.core.chat_manager import chat_manager
from moss.core.config import load_config
from moss.utils.utils import get_relative_time

class SidebarView(Adw.Bin):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.toolbar_view = Adw.ToolbarView()
        self.set_child(self.toolbar_view)
        self._setup_ui()
        
    def _setup_ui(self):
        # Header
        header = Adw.HeaderBar(show_end_title_buttons=False)
        header.add_css_class("flat") 
        self.toolbar_view.add_top_bar(header)
        
        # Search Button
        search_btn = Gtk.ToggleButton(icon_name="system-search-symbolic")
        search_btn.set_tooltip_text("Search Chats")
        search_btn.connect("toggled", self._on_search_toggled)
        header.pack_start(search_btn)
        
        # New Chat Button
        new_btn = Gtk.Button(icon_name="list-add-symbolic")
        new_btn.set_tooltip_text("New Chat")
        new_btn.connect("clicked", self.window.on_new_chat)
        header.pack_end(new_btn)
        
        # Search Entry
        self.search_bar = Gtk.SearchBar()
        self.search_entry = Gtk.SearchEntry()
        self.search_entry.connect("search-changed", self._on_search_changed)
        self.search_bar.set_child(self.search_entry)
        self.search_bar.set_key_capture_widget(self.window) 
        
        self.toolbar_view.add_top_bar(self.search_bar)
        
        # List of chats
        self.history_listbox = Gtk.ListBox()
        self.history_listbox.add_css_class("navigation-sidebar")
        self.history_listbox.connect("row-selected", self.window.on_chat_selected)

        scroll = Gtk.ScrolledWindow()
        scroll.set_child(self.history_listbox)
        scroll.set_vexpand(True)
        
        self.toolbar_view.set_content(scroll)

    def _on_search_toggled(self, btn):
        self.search_bar.set_search_mode(btn.get_active())
        if not btn.get_active():
            self.refresh_history() # Clear filter

    def _on_search_changed(self, entry):
        query = entry.get_text().lower()
        self.refresh_history(filter_text=query)

    def refresh_history(self, filter_text=None):
        conf = load_config()
        last_id = conf.get("last_chat_id")
        found_last = False
        
        # Clear existing without triggering recursive loads
        self.history_listbox.handler_block_by_func(self.window.on_chat_selected)
        
        while self.history_listbox.get_first_child():
             self.history_listbox.remove(self.history_listbox.get_first_child())
             
        for chat in chat_manager.chats:
            if filter_text:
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
            
        self.history_listbox.handler_unblock_by_func(self.window.on_chat_selected)

        # Auto-select logic
        if not filter_text:
            current_id = chat_manager.current_chat_id
            
            if current_id:
                 self.select_chat_id(current_id)
                 found_last = True
            
            elif last_id and not current_id:
                 pass

            if not found_last and last_id:
                 self.select_chat_id(last_id)
                 if self.history_listbox.get_selected_row():
                     found_last = True
                     chat_manager.current_chat_id = last_id 

    def select_chat_id(self, chat_id):
        i = 0
        while True:
            row = self.history_listbox.get_row_at_index(i)
            if not row:
                break
            if getattr(row, "_chat_id", None) == chat_id:
                self.history_listbox.select_row(row)
                break
            i += 1
            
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
        btn_ren.connect("clicked", lambda b: [popover.popdown(), self.window.trigger_rename(row._chat_id)])
        box.append(btn_ren)
        
        # Delete
        btn_del = Gtk.Button(label="Delete")
        btn_del.add_css_class("flat")
        btn_del.add_css_class("destructive-action")
        btn_del.connect("clicked", lambda b: [popover.popdown(), self.window.trigger_delete(row._chat_id)])
        box.append(btn_del)
        
        popover.set_child(box)
        
        rect = Gdk.Rectangle()
        rect.x = int(x)
        rect.y = int(y)
        rect.width = 1
        rect.height = 1
        popover.set_pointing_to(rect)
        
        popover.popup()