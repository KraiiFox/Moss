import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')

from gi.repository import Gtk, Adw, Pango, Gdk, Gio, GLib, GObject
from markdown_renderer import render_markdown_to_widget

class MessageBubble(Gtk.Box):
    def __init__(self, role, content="", **kwargs):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.role = role
        
        # Main container for the row
        self.add_css_class("message-row")
        
        # Alignment wrapper
        if role == "user":
            self.set_halign(Gtk.Align.END)
        else:
            self.set_halign(Gtk.Align.START)
            
        # Inner Box for visuals (Avatar + Bubble)
        inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        inner.set_spacing(12) 
        self.append(inner)

        # Avatar
        self.avatar = Adw.Avatar(size=32, show_initials=True)
        if role == "user":
            self.avatar.set_text("User")
             
        else:
            self.avatar.set_text("Moss")
            inner.append(self.avatar)
            
        # Bubble Container (Overlay for Copy Button)
        self.overlay = Gtk.Overlay()
        
        self.bubble_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.bubble_box.add_css_class("message-bubble")
        if role == "user":
            self.bubble_box.add_css_class("user-message")
        else:
            self.bubble_box.add_css_class("ai-message")
            
        self.overlay.set_child(self.bubble_box)
        
        # Copy Button (Revealed on hover)
        self.copy_btn = Gtk.Button(icon_name="edit-copy-symbolic")
        self.copy_btn.add_css_class("flat")
        self.copy_btn.add_css_class("circular")
        self.copy_btn.add_css_class("message-action-button")
        self.copy_btn.set_valign(Gtk.Align.START)
        self.copy_btn.set_halign(Gtk.Align.END)
        self.copy_btn.set_margin_top(4)
        self.copy_btn.set_margin_end(4)
        self.copy_btn.set_opacity(0) # Hidden by default
        self.copy_btn.connect("clicked", self._on_copy_clicked)
        
        self.overlay.add_overlay(self.copy_btn)
        
        # Hover Controller
        ctrl = Gtk.EventControllerMotion()
        ctrl.connect("enter", self._on_hover_enter)
        ctrl.connect("leave", self._on_hover_leave)
        self.overlay.add_controller(ctrl)
        
        if role == "user":
             inner.append(self.overlay)
        else:
             inner.append(self.overlay)
             
        # Content Container (dynamic, typically at the bottom)
        self.sections = []

        # Context Menu (Right Click)
        gesture = Gtk.GestureClick()
        gesture.set_button(3) # Right mouse button
        gesture.connect("pressed", self._on_right_click)
        self.bubble_box.add_controller(gesture)
        
        # Initial Content
        if content:
            self.add_content(content)

    def _on_hover_enter(self, ctrl, x, y):
        self.copy_btn.set_opacity(1)
        
    def _on_hover_leave(self, ctrl):
        self.copy_btn.set_opacity(0)

    def _on_copy_clicked(self, btn):
        # Collect all text content
        text_parts = []
        for section in self.sections:
            if hasattr(section, "raw_content"):
                text_parts.append(section.raw_content)
            # Handle tool calls separately?
            elif isinstance(section, ToolItem):
                text_parts.append(f"Tool Used: {section.name}\nArgs: {section.args}\nResult: {section.result}")
        
        full_text = "\n\n".join(text_parts).strip()
        if not full_text:
            # Fallback
            full_text = " " 
            
        clipboard = Gdk.Display.get_default().get_clipboard()
        clipboard.set(full_text)
        
        root = self.get_root()
        if root and hasattr(root, "add_toast"):
            root.add_toast("Message copied")

    def _create_expander(self, title, icon_name):
        """Creates a collapsible section and returns (container_widget, content_box, update_fn)"""
        section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        section.add_css_class("collapsible-section")
        
        # Header
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        header.add_css_class("section-header")
        
        icon = Gtk.Image.new_from_icon_name(icon_name)
        icon.add_css_class("section-icon")
        header.append(icon)
        
        label = Gtk.Label(label=title, xalign=0)
        label.set_hexpand(True)
        label.add_css_class("section-title")
        header.append(label)
        
        chevron = Gtk.Image.new_from_icon_name("go-down-symbolic")
        chevron.add_css_class("section-chevron")
        header.append(chevron)
        
        toggle_btn = Gtk.Button()
        toggle_btn.set_child(header)
        toggle_btn.add_css_class("flat")
        toggle_btn.add_css_class("section-toggle")
        toggle_btn.set_halign(Gtk.Align.START) # Make it a pill
        toggle_btn.set_cursor(Gdk.Cursor.new_from_name("pointer"))
        
        # Revealer
        revealer = Gtk.Revealer()
        revealer.set_reveal_child(False)
        revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_DOWN)
        revealer.set_transition_duration(200)
        
        content_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        content_box.add_css_class("section-content")
        revealer.set_child(content_box)
        
        section.append(toggle_btn)
        section.append(revealer)
        
        def on_toggle(btn):
            current = revealer.get_reveal_child()
            revealer.set_reveal_child(not current)
            if not current: # Opening
                chevron.add_css_class("rotated")
            else:
                chevron.remove_css_class("rotated")
                 
        toggle_btn.connect("clicked", on_toggle)
        
        return section, content_box

    def add_reasoning(self, content=""):
        section, box = self._create_expander("Reasoning", "dialog-information-symbolic")
        section.add_css_class("reasoning-section")
        box.add_css_class("reasoning-content")
        self.bubble_box.append(section)
        
        item = ReasoningItem(section, box, content)
        item.update(content)
        self.sections.append(item)
        return item

    def add_tool_call(self, name, args="", result=None, tool_call_id=None, streaming=False):
        # Use different title when streaming vs complete
        title = f"Calling: {name}..." if streaming else f"Tool Used: {name}"
        section, box = self._create_expander(title, "applications-engineering-symbolic")
        section.add_css_class("thinking-section")
        box.add_css_class("thinking-content")
        self.bubble_box.append(section)
        
        item = ToolItem(section, box, name, args, result, tool_call_id, streaming=streaming)
        self.sections.append(item)
        return item

    def add_content(self, content=""):
        # Just a standard content box appended to the bubble
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.add_css_class("message-content")
        # Prevent vertical expansion that causes whitespace
        box.set_valign(Gtk.Align.START)
        box.set_vexpand(False)
        self.bubble_box.append(box)
        
        item = ContentItem(box, content)
        item.update(content)
        self.sections.append(item)
        return item
        
    def add_approval_request(self, tool_name, args, on_approve, on_reject, on_approve_session):
        # Create a special widget for approval
        widget = ToolApprovalWidget(tool_name, args, on_approve, on_reject, on_approve_session)
        self.bubble_box.append(widget)
        # We don't store this in sections necessarily, or we do to remove it later?
        # Ideally we remove it after decision.
        return widget

    def update_content(self, content, reasoning=None, streaming=False):
        pass
        
    def _on_right_click(self, gesture, n_press, x, y):
        popover = Gtk.PopoverMenu()
        popover.set_parent(gesture.get_widget())
        popover.set_has_arrow(False)
        
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        
        # Copy
        btn_copy = Gtk.Button(label="Copy All")
        btn_copy.add_css_class("flat")
        btn_copy.connect("clicked", lambda b: [popover.popdown(), self._on_copy_clicked(b)])
        box.append(btn_copy)
        
        popover.set_child(box)
        rect = Gdk.Rectangle()
        rect.x = int(x)
        rect.y = int(y)
        rect.width = 1
        rect.height = 1
        popover.set_pointing_to(rect)
        popover.popup()

class ToolApprovalWidget(Gtk.Box):
    def __init__(self, tool_name, args, on_approve, on_reject, on_approve_session):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.add_css_class("approval-widget")
        self.add_css_class("card")
        
        # Header
        header = Gtk.Label(label=f"Permission Request: {tool_name}", xalign=0)
        header.add_css_class("title-4")
        self.append(header)
        
        # Args preview
        args_lbl = Gtk.Label(xalign=0, wrap=True)
        args_lbl.set_markup(f"<tt>{GLib.markup_escape_text(str(args))}</tt>")
        self.append(args_lbl)
        
        # Buttons
        btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        
        btn_approve = Gtk.Button(label="Approve")
        btn_approve.add_css_class("suggested-action")
        btn_approve.connect("clicked", lambda b: on_approve(self))
        btn_box.append(btn_approve)
        
        btn_session = Gtk.Button(label="Approve for Session")
        btn_session.connect("clicked", lambda b: on_approve_session(self))
        btn_box.append(btn_session)
        
        btn_reject = Gtk.Button(label="Reject")
        btn_reject.add_css_class("destructive-action")
        btn_reject.connect("clicked", lambda b: on_reject(self))
        btn_box.append(btn_reject)
        
        self.append(btn_box)

class ReasoningItem:
    def __init__(self, widget, content_box, content=""):
        self.widget = widget
        self.content_box = content_box
        self.raw_content = content
        
    def update(self, content, streaming=False):
        self.raw_content = content
        # clear
        while self.content_box.get_first_child():
            self.content_box.remove(self.content_box.get_first_child())
            
        try:
            # Render reasoning as markdown
            reasoning_widget = render_markdown_to_widget(content, streaming=streaming)
            self.content_box.append(reasoning_widget)
        except Exception:
            lbl = Gtk.Label(label=content, xalign=0, wrap=True)
            lbl.add_css_class("dim-label")
            self.content_box.append(lbl)

class ToolItem:
    def __init__(self, widget, content_box, name, args, result=None, tool_call_id=None, streaming=False):
        self.widget = widget
        self.content_box = content_box
        self.name = name
        self.args = args
        self.result = result
        self.tool_call_id = tool_call_id
        self.streaming = streaming
        self.spinner = None
        
        # Find the header to add spinner if streaming
        if streaming:
            self._add_spinner()
        
        self._render()
    
    def _add_spinner(self):
        """Add a streaming indicator to the header, replacing the icon."""
        toggle_btn = self.widget.get_first_child()
        if toggle_btn:
            header = toggle_btn.get_child()
            if header and isinstance(header, Gtk.Box):
                # Hide the icon (first child)
                icon = header.get_first_child()
                if icon:
                    icon.set_visible(False)
                
                # Create a spinner to take its place
                self.spinner = Adw.Spinner()
                self.spinner.set_size_request(16, 16)
                self.spinner.add_css_class("streaming-spinner")
                
                # Insert at the start (where icon is)
                header.prepend(self.spinner)
        
    def update_args(self, args):
        self.args = args
        self._render()

    def set_result(self, result):
        self.result = result
        self.set_complete()
        self._render()
    
    def set_complete(self):
        """Mark the tool call as complete."""
        self.streaming = False
        if self.spinner:
            parent = self.spinner.get_parent()
            if parent:
                # Show the icon again
                # The icon is likely the next sibling of the spinner now (or was first)
                # But safer to find the icon: it's the child that ISN'T the spinner
                # and is an Image.
                child = parent.get_first_child()
                while child:
                     if child != self.spinner and isinstance(child, Gtk.Image):
                         child.set_visible(True)
                         break
                     child = child.get_next_sibling()
                
                parent.remove(self.spinner)
            self.spinner = None
        
        # Update title from "Calling: X..." to "Tool Used: X"
        toggle_btn = self.widget.get_first_child()
        if toggle_btn:
            header = toggle_btn.get_child()
            if header and isinstance(header, Gtk.Box):
                # Find the label
                child = header.get_first_child()
                while child:
                    if isinstance(child, Gtk.Label):
                        child.set_label(f"Tool Used: {self.name}")
                        break
                    child = child.get_next_sibling()
        
    def _render(self):
        while self.content_box.get_first_child():
            self.content_box.remove(self.content_box.get_first_child())
            
        # Args
        if self.args:
            arg_lbl = Gtk.Label(xalign=0, wrap=True)
            arg_lbl.set_wrap_mode(Pango.WrapMode.WORD_CHAR) # Force wrap even if no spaces
            arg_lbl.set_markup(f"<tt>{GLib.markup_escape_text(self.args)}</tt>")
            arg_lbl.add_css_class("tool-args")
            self.content_box.append(arg_lbl)
        elif self.streaming:
            # Show placeholder while streaming
            placeholder = Gtk.Label(label="Arguments streaming...", xalign=0)
            placeholder.add_css_class("dim-label")
            self.content_box.append(placeholder)
            
        # Result (Divider + Result)
        if self.result:
            sep = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
            sep.set_margin_top(4)
            sep.set_margin_bottom(4)
            self.content_box.append(sep)
            
            res_header = Gtk.Label(label="Result:", xalign=0)
            res_header.add_css_class("dim-label")
            self.content_box.append(res_header)
            
            # Truncate large results?
            res_txt = str(self.result)
            if len(res_txt) > 500:
                 res_txt = res_txt[:500] + "..."
            
            res_lbl = Gtk.Label(label=res_txt, xalign=0, wrap=True)
            res_lbl.set_wrap_mode(Pango.WrapMode.WORD_CHAR) # Force wrap
            res_lbl.set_selectable(True)
            self.content_box.append(res_lbl)

class ContentItem:
    def __init__(self, box, content=""):
        self.box = box
        self.raw_content = content
        
    def update(self, content, streaming=False):
        self.raw_content = content
        while self.box.get_first_child():
            self.box.remove(self.box.get_first_child())
            
        try:
            widget_tree = render_markdown_to_widget(content, streaming=streaming)
            self.box.append(widget_tree)
        except Exception:
            lbl = Gtk.Label(label=content, xalign=0, wrap=True)
            self.box.append(lbl)
