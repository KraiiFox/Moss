import gi
import json
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')

from gi.repository import Gtk, Adw, Gio, GLib
from moss.core.config import load_config, save_config, CONFIG_FILE
from moss.core.chat_manager import chat_manager
from moss.utils.utils import parse_placeholders, get_placeholder_data

class SettingsWindow(Adw.PreferencesWindow):
    def __init__(self, parent, **kwargs):
        super().__init__(modal=True, transient_for=parent, **kwargs)
        
        self.set_default_size(600, 700)
        self.config = load_config()
        self._setup_ui()
        
    def _setup_ui(self):
        # 1. Appearance Page
        page_appearance = Adw.PreferencesPage(title="Appearance", icon_name="video-display-symbolic")
        self.add(page_appearance)
        
        group_appearance = Adw.PreferencesGroup(title="Interface")
        page_appearance.add(group_appearance)
        
        # Theme Row
        row_theme = Adw.ComboRow(title="Theme")
        row_theme.set_model(Gtk.StringList.new(["System", "Light", "Dark"]))
        
        # Get current setting
        current_theme = self.config.get("theme", "System")
        if current_theme == "Light":
            row_theme.set_selected(1)
        elif current_theme == "Dark":
            row_theme.set_selected(2)
        else:
            row_theme.set_selected(0)
            
        row_theme.connect("notify::selected", self._on_theme_changed)
        group_appearance.add(row_theme)

        # AI Suggestions Toggle
        row_suggestions = Adw.SwitchRow(title="Smart Suggestions")
        row_suggestions.set_subtitle("Generate suggestions based on available tools")
        row_suggestions.set_active(self.config.get("enable_ai_suggestions", False))
        row_suggestions.connect("notify::active", self._on_ai_suggestions_changed)
        group_appearance.add(row_suggestions)

        # AI Titles Toggle
        row_titles = Adw.SwitchRow(title="Rename Chats with AI")
        row_titles.set_subtitle("Automatically rename chats with AI")
        row_titles.set_active(self.config.get("enable_ai_titles", True))
        row_titles.connect("notify::active", self._on_ai_titles_changed)
        group_appearance.add(row_titles)

        # 2. AI & Model Page
        page_ai = Adw.PreferencesPage(title="AI & Model", icon_name="utilities-terminal-symbolic")
        self.add(page_ai)
        
        # Provider Group
        group_provider = Adw.PreferencesGroup(title="Provider Configuration")
        page_ai.add(group_provider)
        
        # Base URL Row
        row_url = Adw.EntryRow(title="Base URL")
        row_url.set_text(self.config.get("api_base_url", "https://api.openai.com/v1"))
        row_url.connect("changed", self._on_url_changed)
        group_provider.add(row_url)

        # API Key Row
        row_key = Adw.PasswordEntryRow(title="API Key")
        row_key.set_text(self.config["api_key"])
        row_key.connect("changed", self._on_key_changed)
        group_provider.add(row_key)
        
        # Model Group
        group_model = Adw.PreferencesGroup(title="Model Selection")
        page_ai.add(group_model)
        
        # Model Row
        self.row_model = Adw.ComboRow(title="Model")
        self.row_model.set_model(Gtk.StringList.new(["gpt-4o", "gpt-3.5-turbo", "Custom..."]))
        self.row_model.connect("notify::selected-item", self._on_model_changed)
        group_model.add(self.row_model)
        
        # Custom Model Row (Hidden by default)
        self.row_custom_model = Adw.EntryRow(title="Custom Model Name")
        self.row_custom_model.set_text(self.config.get("model", ""))
        self.row_custom_model.set_visible(False)
        self.row_custom_model.connect("changed", self._on_custom_model_changed)
        group_model.add(self.row_custom_model)
        
        # Trigger explicit refresh
        self._refresh_models()
        
        # Generation Settings Group
        group_generation = Adw.PreferencesGroup(title="Generation Settings")
        page_ai.add(group_generation)
        
        # Streaming Toggle
        row_stream = Adw.SwitchRow(title="Stream Responses")
        row_stream.set_subtitle("Show response token by token")
        row_stream.set_active(self.config.get("stream_responses", True))
        row_stream.connect("notify::active", self._on_stream_changed)
        group_generation.add(row_stream)
        
        # Safe Mode Toggle
        row_safe = Adw.SwitchRow(title="Safe Mode")
        row_safe.set_subtitle("Require approval before executing tools")
        row_safe.set_active(self.config.get("safe_mode", True))
        row_safe.connect("notify::active", self._on_safe_mode_changed)
        group_generation.add(row_safe)

        # Max Turns Row
        row_max_turns = Adw.EntryRow(title="Maximum Tool Turns")
        row_max_turns.set_text(str(self.config.get("max_turns", 5)))
        row_max_turns.connect("changed", self._on_max_turns_changed)
        group_generation.add(row_max_turns)
        
        # 3. System Instructions Page
        page_system = Adw.PreferencesPage(title="Instructions", icon_name="dialog-scripts-symbolic")
        self.add(page_system)
        
        group_prompt = Adw.PreferencesGroup(title="System Persona")
        group_prompt.set_description("Define the behavior and persona of the AI.")
        page_system.add(group_prompt)
        
        # Templates Row
        self.PROMPT_TEMPLATES = {
            "Default": "You are a helpful assistant.",
            "Coder": "You are an expert software engineer. Follow best practices, write clean, efficient, and typed code. Prefer modern idioms.",
            "Concise": "Be extremely concise. Do not explain unless asked. Provide only the answer.",
            "Tutor": "You are a Socratic tutor. Guide the user to the answer with questions. Do not give the answer directly."
        }
        
        row_templates = Adw.ComboRow(title="Load Template")
        model = Gtk.StringList.new(list(self.PROMPT_TEMPLATES.keys()) + ["Custom"])
        row_templates.set_model(model)
        
        # Find matching template
        current_prompt = self.config["system_prompt"]
        selected_idx = len(self.PROMPT_TEMPLATES) # Default to Custom
        
        keys = list(self.PROMPT_TEMPLATES.keys())
        for i, key in enumerate(keys):
            if current_prompt == self.PROMPT_TEMPLATES[key]:
                selected_idx = i
                break
                
        row_templates.set_selected(selected_idx)
        row_templates.connect("notify::selected-item", self._on_template_selected)
        group_prompt.add(row_templates)
        
        # Multi-line Editor
        prompt_frame = Gtk.Frame()
        prompt_frame.add_css_class("view")
        
        prompt_scroll = Gtk.ScrolledWindow()
        prompt_scroll.set_min_content_height(120)
        prompt_scroll.set_max_content_height(300)
        prompt_scroll.set_propagate_natural_height(True)
        
        self.prompt_view = Gtk.TextView()
        self.prompt_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.prompt_view.set_top_margin(12)
        self.prompt_view.set_bottom_margin(12)
        self.prompt_view.set_left_margin(12)
        self.prompt_view.set_right_margin(12)
        self.prompt_view.get_buffer().set_text(self.config["system_prompt"])
        self.prompt_view.get_buffer().connect("changed", self._on_prompt_buffer_changed)
        
        prompt_scroll.set_child(self.prompt_view)
        prompt_frame.set_child(prompt_scroll)
        group_prompt.add(prompt_frame)

        # Placeholders (using FlowBox to handle wrapping and avoid window stretching)
        placeholder_flow = Gtk.FlowBox()
        placeholder_flow.set_valign(Gtk.Align.START)
        placeholder_flow.set_max_children_per_line(10)
        placeholder_flow.set_selection_mode(Gtk.SelectionMode.NONE)
        placeholder_flow.set_row_spacing(6)
        placeholder_flow.set_column_spacing(6)
        placeholder_flow.set_margin_top(12)
        placeholder_flow.set_margin_bottom(12)
        
        placeholders = list(get_placeholder_data().keys())
        for p in placeholders:
            btn = Gtk.Button(label=p)
            btn.add_css_class("flat")
            btn.add_css_class("pill") # libadwaita might not have pill by default, but generic
            btn.connect("clicked", self._on_placeholder_clicked, p)
            placeholder_flow.append(btn)
        
        # Wrap flowbox in a row-like container or just add to group
        group_prompt.add(placeholder_flow)

        # Preview Row
        self.preview_expander = Adw.ExpanderRow(title="Effective Prompt Preview")
        self.preview_expander.set_subtitle("What the AI actually sees")
        
        self.preview_label = Gtk.Label(xalign=0, yalign=0)
        self.preview_label.set_wrap(True)
        self.preview_label.set_margin_top(12)
        self.preview_label.set_margin_bottom(12)
        self.preview_label.set_margin_start(12)
        self.preview_label.set_margin_end(12)
        self.preview_label.add_css_class("dim-label")
        
        self.preview_expander.add_row(self.preview_label)
        group_prompt.add(self.preview_expander)
        
        # Initial preview update
        self._update_preview()

        # 4. MCP Page
        page_mcp = Adw.PreferencesPage(title="MCP Servers", icon_name="network-server-symbolic")
        self.add(page_mcp)
        
        group_servers = Adw.PreferencesGroup(title="Connected Servers")
        page_mcp.add(group_servers)
        
        self.servers_group = group_servers
        self.server_rows = []
        self._refresh_servers()
        
        # Add Server Action Group
        group_actions = Adw.PreferencesGroup()
        page_mcp.add(group_actions)
        
        add_btn_row = Adw.ActionRow(title="Add New Server")
        add_btn = Gtk.Button(icon_name="list-add-symbolic", valign=Gtk.Align.CENTER)
        add_btn.add_css_class("flat")
        add_btn.connect("clicked", self._on_add_server)
        add_btn_row.add_suffix(add_btn)
        group_actions.add(add_btn_row)

        # JSON Config Action
        json_btn_row = Adw.ActionRow(title="Edit Configuration (JSON)")
        json_btn = Gtk.Button(icon_name="document-edit-symbolic", valign=Gtk.Align.CENTER)
        json_btn.add_css_class("flat")
        json_btn.connect("clicked", self._on_edit_json_config)
        json_btn_row.add_suffix(json_btn)
        group_actions.add(json_btn_row)

        # 5. Data Page
        page_data = Adw.PreferencesPage(title="Data", icon_name="drive-harddisk-symbolic")
        self.add(page_data)
        
        group_history = Adw.PreferencesGroup(title="Chat History")
        page_data.add(group_history)
        
        # Export Row
        row_export = Adw.ActionRow(title="Export All History")
        row_export.set_subtitle("Save all chats to a JSON file")
        btn_export = Gtk.Button(icon_name="document-save-symbolic", valign=Gtk.Align.CENTER)
        btn_export.add_css_class("flat")
        btn_export.connect("clicked", self._on_export_history)
        row_export.add_suffix(btn_export)
        group_history.add(row_export)
        
        # Delete All Row
        row_delete = Adw.ActionRow(title="Delete All History")
        row_delete.set_subtitle("Permanently remove all chats")
        btn_delete = Gtk.Button(icon_name="user-trash-symbolic", valign=Gtk.Align.CENTER)
        btn_delete.add_css_class("destructive-action")
        btn_delete.connect("clicked", self._on_delete_history)
        row_delete.add_suffix(btn_delete)
        group_history.add(row_delete)

    def _refresh_servers(self):
        # Remove existing server rows
        for row in self.server_rows:
            self.servers_group.remove(row)
        self.server_rows = []
        
        # Add Built-in Tools Row
        builtin_row = Adw.ExpanderRow(title="Built-in Tools")
        builtin_row.set_subtitle("Core functionalities")
        self.servers_group.add(builtin_row)
        self.server_rows.append(builtin_row)
        
        # Get config for builtin
        builtin_conf = self.config.get("mcp_servers", {}).get("builtin", {})
        builtin_disabled = builtin_conf.get("disabled_tools", []) if isinstance(builtin_conf, dict) else []
        
        # Populate builtin tools
        self._populate_server_tools(builtin_row, "builtin", builtin_disabled)
        
        # Add current servers
        for name, data in self.config.get("mcp_servers", {}).items():
            if name == "builtin":
                continue

            # Normalize data
            if isinstance(data, str):
                cmd = data
                env = {}
                enabled = True
                disabled_tools = []
            else:
                cmd = data.get("command", "")
                env = data.get("env", {})
                enabled = data.get("enabled", True)
                disabled_tools = data.get("disabled_tools", [])
            
            # Expander Row
            row = Adw.ExpanderRow(title=name)
            subtitle = cmd
            if env:
                subtitle += f" ({len(env)} env vars)"
            row.set_subtitle(subtitle)

            # Edit Button (Suffix 0 - Left of Delete)
            edit_btn = Gtk.Button(icon_name="document-edit-symbolic")
            edit_btn.add_css_class("flat")
            edit_btn.set_valign(Gtk.Align.CENTER)
            edit_btn.connect("clicked", self._on_edit_server, name)
            row.add_suffix(edit_btn)
            
            # Delete Button (Suffix 1)
            del_btn = Gtk.Button(icon_name="user-trash-symbolic")
            del_btn.add_css_class("destructive-action")
            del_btn.add_css_class("flat")
            del_btn.set_valign(Gtk.Align.CENTER)
            del_btn.connect("clicked", self._on_remove_server, name)
            row.add_suffix(del_btn)

            # Enabled Switch (Suffix 2 - Rightmost)
            switch = Gtk.Switch()
            switch.set_active(enabled)
            switch.set_valign(Gtk.Align.CENTER)
            switch.connect("notify::active", self._on_server_enabled_toggled, name)
            row.add_suffix(switch)
            
            self.servers_group.add(row)
            self.server_rows.append(row)
            
            # If enabled, populate tools
            if enabled:
                self._populate_server_tools(row, name, disabled_tools)

    def _populate_server_tools(self, row, server_name, disabled_tools):
        # Add loading indicator
        loading_row = Adw.ActionRow(title="Loading tools...")
        row.add_row(loading_row)
        
        from moss.core.mcp_manager import mcp_manager
        from moss.services.async_runner import async_runner
        
        def callback(tools):
            GLib.idle_add(self._update_tool_rows, row, loading_row, server_name, tools, disabled_tools)
            
        async def fetch():
            tools = await mcp_manager.get_tools(server_name)
            callback(tools)
            
        async_runner.run_coroutine(fetch())

    def _update_tool_rows(self, expander, loading_row, server_name, tools, disabled_tools):
        expander.remove(loading_row)
        
        if not tools:
            no_tools = Adw.ActionRow(title="No tools found or server disconnected")
            expander.add_row(no_tools)
            return

        for tool in tools:
            t_row = Adw.ActionRow(title=tool.name)
            if tool.description:
                # Truncate description
                desc = tool.description.split('\n')[0][:80]
                t_row.set_subtitle(desc)
            
            t_switch = Gtk.Switch()
            t_switch.set_active(tool.name not in disabled_tools)
            t_switch.set_valign(Gtk.Align.CENTER)
            t_switch.connect("notify::active", self._on_tool_toggled, server_name, tool.name)
            
            t_row.add_suffix(t_switch)
            expander.add_row(t_row)

    def _on_server_enabled_toggled(self, switch, param, server_name):
        enabled = switch.get_active()
        
        # Update config
        if server_name in self.config["mcp_servers"]:
            data = self.config["mcp_servers"][server_name]
            # Ensure it's a dict
            if isinstance(data, str):
                data = {"command": data, "env": {}, "enabled": True}
                self.config["mcp_servers"][server_name] = data
            
            data["enabled"] = enabled
            save_config(self.config)
            
        # Trigger Connection/Disconnection
        from moss.core.mcp_manager import mcp_manager
        from moss.services.async_runner import async_runner
        
        async def toggle():
            if enabled:
                await mcp_manager.connect_server(server_name)
            else:
                await mcp_manager.disconnect_server(server_name)
            
            # Refresh UI to show/hide tools
            GLib.idle_add(self._refresh_servers)
            
        async_runner.run_coroutine(toggle())

    def _on_tool_toggled(self, switch, param, server_name, tool_name):
        active = switch.get_active()
        
        if "mcp_servers" not in self.config:
            self.config["mcp_servers"] = {}
            
        # Ensure builtin exists if needed
        if server_name == "builtin" and "builtin" not in self.config["mcp_servers"]:
            self.config["mcp_servers"]["builtin"] = {"disabled_tools": []}

        if server_name in self.config["mcp_servers"]:
            data = self.config["mcp_servers"][server_name]
            if isinstance(data, str):
                data = {"command": data, "env": {}, "enabled": True}
                self.config["mcp_servers"][server_name] = data
                
            disabled_list = data.get("disabled_tools", [])
            
            if not active:
                if tool_name not in disabled_list:
                    disabled_list.append(tool_name)
            else:
                if tool_name in disabled_list:
                    disabled_list.remove(tool_name)
            
            data["disabled_tools"] = disabled_list
            save_config(self.config)

    def _on_key_changed(self, entry):
        self.config["api_key"] = entry.get_text()
        save_config(self.config)
        self._refresh_models() # Refresh models when key changes
        
    def _on_url_changed(self, entry):
        self.config["api_base_url"] = entry.get_text()
        save_config(self.config)
        self._refresh_models() # Refresh models when URL changes
        
    def _on_model_changed(self, row, param):
        # ComboRow logic
        selected = row.get_selected_item()
        if selected:
            text = selected.get_string()
            if text == "Custom...":
                self.row_custom_model.set_visible(True)
                return
            else:
                self.row_custom_model.set_visible(False)
                self.config["model"] = text
                save_config(self.config)

    def _on_custom_model_changed(self, entry):
        self.config["model"] = entry.get_text()
        save_config(self.config)

    def _on_template_selected(self, row, param):
        selected = row.get_selected_item()
        if not selected:
            return
            
        key = selected.get_string()
        if key in self.PROMPT_TEMPLATES:
            text = self.PROMPT_TEMPLATES[key]
            self.prompt_view.get_buffer().set_text(text)
            # Saving is handled by buffer change signal

    def _on_prompt_buffer_changed(self, buffer):
        text = buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(), True)
        self.config["system_prompt"] = text
        save_config(self.config)
        self._update_preview()

    def _on_placeholder_clicked(self, btn, placeholder):
        buffer = self.prompt_view.get_buffer()
        buffer.insert_at_cursor(placeholder)
        self.prompt_view.grab_focus()

    def _update_preview(self):
        text = self.config.get("system_prompt", "")
        parsed = parse_placeholders(text)
        self.preview_label.set_text(parsed)

    def _on_stream_changed(self, row, param):
        self.config["stream_responses"] = row.get_active()
        save_config(self.config)
        self._refresh_models()

    def _on_max_turns_changed(self, row):
        try:
            max_turns = int(row.get_text())
        except ValueError:
            # If invalid integer, treat as default or min
            max_turns = 1

        if max_turns < 1:
            max_turns = 1
        elif max_turns > 20:
            max_turns = 20
            
        self.config["max_turns"] = max_turns
        save_config(self.config)
        # Update the value in the UI to reflect the change (if needed)
        if str(max_turns) != row.get_text():
            row.set_text(str(max_turns))

    def _on_safe_mode_changed(self, row, param):
        self.config["safe_mode"] = row.get_active()
        save_config(self.config)

    def _on_ai_suggestions_changed(self, row, param):
        self.config["enable_ai_suggestions"] = row.get_active()
        save_config(self.config)
        
    def _on_ai_titles_changed(self, row, param):
        self.config["enable_ai_titles"] = row.get_active()
        save_config(self.config)
        
    def _on_remove_server(self, btn, name):
        if name in self.config["mcp_servers"]:
            del self.config["mcp_servers"][name]
            save_config(self.config)
            self._refresh_servers()

    def _on_add_server(self, btn):
        # Dialog to add server
        dialog = Adw.MessageDialog(
            transient_for=self,
            heading="Add MCP Server",
            body="Enter details below."
        )
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("add", "Add")
        
        # Custom content for dialog
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        
        name_entry = Gtk.Entry(placeholder_text="Server Name (e.g. filesystem)")
        cmd_entry = Gtk.Entry(placeholder_text="Command (e.g. npx -y ...)")
        
        env_label = Gtk.Label(label="Environment Variables (KEY=VALUE per line)", xalign=0)
        env_label.add_css_class("dim-label")
        
        env_scroll = Gtk.ScrolledWindow()
        env_scroll.set_min_content_height(100)
        env_scroll.set_propagate_natural_height(True)
        
        env_view = Gtk.TextView()
        env_view.set_bottom_margin(10)
        env_view.set_top_margin(10)
        env_view.set_left_margin(10)
        env_view.set_right_margin(10)
        env_scroll.set_child(env_view)
        
        content.append(name_entry)
        content.append(cmd_entry)
        content.append(env_label)
        content.append(env_scroll)
        dialog.set_extra_child(content)
        
        def response_cb(dialog, response):
            if response == "add":
                name = name_entry.get_text()
                cmd = cmd_entry.get_text()
                
                # Parse Env
                buffer = env_view.get_buffer()
                start, end = buffer.get_bounds()
                env_text = buffer.get_text(start, end, True)
                env_vars = {}
                for line in env_text.splitlines():
                    if "=" in line:
                        k, v = line.split("=", 1)
                        env_vars[k.strip()] = v.strip()
                
                if name and cmd:
                    if "mcp_servers" not in self.config:
                        self.config["mcp_servers"] = {}
                        
                    # Save as object with defaults
                    self.config["mcp_servers"][name] = {
                        "command": cmd,
                        "env": env_vars,
                        "enabled": True,
                        "disabled_tools": []
                    }
                    save_config(self.config)
                    # Try to connect immediately
                    from moss.core.mcp_manager import mcp_manager
                    from moss.services.async_runner import async_runner
                    async_runner.run_coroutine(mcp_manager.connect_server(name))
                    self._refresh_servers()
            dialog.close()

        dialog.connect("response", response_cb)
        dialog.present()

    def _on_edit_server(self, btn, name):
        # Retrieve existing data
        if name not in self.config["mcp_servers"]:
            return

        data = self.config["mcp_servers"][name]
        # Normalize
        if isinstance(data, str):
            cmd = data
            env = {}
        else:
            cmd = data.get("command", "")
            env = data.get("env", {})

        # Dialog to edit server
        dialog = Adw.MessageDialog(
            transient_for=self,
            heading=f"Edit MCP Server: {name}",
            body="Modify details below."
        )
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("save", "Save")
        
        # Custom content for dialog
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        
        # Name is fixed for simplicity (or we can allow rename but it's a dict key)
        # Let's keep it fixed for now, or allow renaming by delete+add logic.
        # Fixed is safer.
        name_label = Gtk.Label(label=f"Server Name: {name}", xalign=0)
        name_label.add_css_class("heading")

        cmd_entry = Gtk.Entry(placeholder_text="Command (e.g. npx -y ...)")
        cmd_entry.set_text(cmd)
        
        env_label = Gtk.Label(label="Environment Variables (KEY=VALUE per line)", xalign=0)
        env_label.add_css_class("dim-label")
        
        env_scroll = Gtk.ScrolledWindow()
        env_scroll.set_min_content_height(100)
        env_scroll.set_propagate_natural_height(True)
        
        env_view = Gtk.TextView()
        env_view.set_bottom_margin(10)
        env_view.set_top_margin(10)
        env_view.set_left_margin(10)
        env_view.set_right_margin(10)
        
        # Populate Env
        env_text = ""
        for k, v in env.items():
            env_text += f"{k}={v}\n"
        env_view.get_buffer().set_text(env_text)
        
        env_scroll.set_child(env_view)
        
        content.append(name_label)
        content.append(cmd_entry)
        content.append(env_label)
        content.append(env_scroll)
        dialog.set_extra_child(content)
        
        def response_cb(dialog, response):
            if response == "save":
                new_cmd = cmd_entry.get_text()
                
                # Parse Env
                buffer = env_view.get_buffer()
                start, end = buffer.get_bounds()
                env_text = buffer.get_text(start, end, True)
                new_env_vars = {}
                for line in env_text.splitlines():
                    if "=" in line:
                        k, v = line.split("=", 1)
                        new_env_vars[k.strip()] = v.strip()
                
                if new_cmd:
                    # Update config while preserving other fields (enabled, disabled_tools)
                    current_data = self.config["mcp_servers"][name]
                    if isinstance(current_data, str):
                        current_data = {"enabled": True, "disabled_tools": []}
                    
                    current_data["command"] = new_cmd
                    current_data["env"] = new_env_vars
                    self.config["mcp_servers"][name] = current_data
                    
                    save_config(self.config)
                    
                    # Reconnect if enabled
                    if current_data.get("enabled", True):
                        from moss.core.mcp_manager import mcp_manager
                        from moss.services.async_runner import async_runner
                        async def reconnect():
                            await mcp_manager.disconnect_server(name)
                            await mcp_manager.connect_server(name)
                        async_runner.run_coroutine(reconnect())
                    
                    self._refresh_servers()
            dialog.close()

        dialog.connect("response", response_cb)
        dialog.present()

    def _on_edit_json_config(self, btn):
        # Create a new window for JSON editing
        win = Adw.Window(title="Edit Configuration (JSON)", transient_for=self, modal=True)
        win.set_default_size(700, 600)
        
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        win.set_content(box)
        
        # Header Bar
        header = Adw.HeaderBar()
        box.append(header)
        
        # Save Button
        save_btn = Gtk.Button(label="Save & Apply")
        save_btn.add_css_class("suggested-action")
        header.pack_end(save_btn)
        
        # Editor
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_vexpand(True)
        box.append(scrolled)
        
        text_view = Gtk.TextView()
        text_view.set_monospace(True)
        text_view.set_top_margin(12)
        text_view.set_bottom_margin(12)
        text_view.set_left_margin(12)
        text_view.set_right_margin(12)
        scrolled.set_child(text_view)
        
        # Load Config JSON
        try:
            # Load fresh from file to ensure we have everything
            with open(CONFIG_FILE, "r") as f:
                 # Just use the in-memory config but pretty formatted
                 # Actually, better to show the full config file content or the dict?
                 # self.config is a dict.
                 json_str = json.dumps(self.config, indent=4)
        except Exception:
             json_str = json.dumps(self.config, indent=4)
             
        text_view.get_buffer().set_text(json_str)
        
        def on_save(btn):
            buffer = text_view.get_buffer()
            start, end = buffer.get_bounds()
            text = buffer.get_text(start, end, True)
            
            try:
                new_config = json.loads(text)
                # Basic Validation
                if not isinstance(new_config, dict):
                    raise ValueError("Configuration must be a JSON object")
                
                # Update self.config and Save
                self.config = new_config
                save_config(self.config)
                
                # Close and Refresh
                win.close()
                self._setup_ui() # Full Re-render might be tricky, better to just update specific parts or restart. 
                # Ideally, we should update visible widgets. 
                # For now, let's refresh what we can easily.
                self._refresh_models()
                self._refresh_servers()
                # Update prompts
                self.prompt_view.get_buffer().set_text(self.config.get("system_prompt", ""))
                
                # Notify
                toast = Adw.Toast(title="Configuration Saved")
                self.add_toast(toast)
                
            except json.JSONDecodeError as e:
                # Show error dialog
                err_dlg = Adw.MessageDialog(
                    transient_for=win,
                    heading="Invalid JSON",
                    body=f"Error parsing JSON: {e}"
                )
                err_dlg.add_response("ok", "OK")
                err_dlg.present()
            except Exception as e:
                err_dlg = Adw.MessageDialog(
                    transient_for=win,
                    heading="Error",
                    body=f"Failed to save configuration: {e}"
                )
                err_dlg.add_response("ok", "OK")
                err_dlg.present()

        save_btn.connect("clicked", on_save)
        win.present()

    def _on_export_history(self, btn):
        def save_callback(file, result):
            try:
                gfile = file.save_finish(result)
                path = gfile.get_path()
                if chat_manager.export_history(path):
                     self.add_toast(Adw.Toast(title=f"Exported to {path}"))
                else:
                     self.add_toast(Adw.Toast(title="Export failed"))
            except Exception as e:
                self.add_toast(Adw.Toast(title=f"Error: {e}"))
                
        try:
            dialog = Gtk.FileDialog()
            dialog.set_initial_name("moss_history_export.json")
            dialog.save(self, None, save_callback)
        except AttributeError:
            native = Gtk.FileChooserNative(
                title="Export History",
                transient_for=self,
                action=Gtk.FileChooserAction.SAVE
            )
            native.set_current_name("moss_history_export.json")
            
            def response_cb(d, response):
                if response == Gtk.ResponseType.ACCEPT:
                    path = d.get_file().get_path()
                    if chat_manager.export_history(path):
                         self.add_toast(Adw.Toast(title=f"Exported to {path}"))
                    else:
                         self.add_toast(Adw.Toast(title="Export failed"))
                d.destroy()
                
            native.connect("response", response_cb)
            native.show()

    def _on_delete_history(self, btn):
        dialog = Adw.MessageDialog(
            transient_for=self,
            heading="Delete All History?",
            body="This will permanently delete all your chats. This action cannot be undone."
        )
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("delete", "Delete All")
        dialog.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)
        
        def response_cb(dialog, response):
            if response == "delete":
                chat_manager.delete_all_chats()
                self.add_toast(Adw.Toast(title="All history deleted"))
                
                # Refresh Main Window
                parent = self.get_transient_for()
                if parent and hasattr(parent, 'refresh_sidebar'):
                    parent.refresh_sidebar()
                if parent and hasattr(parent, 'on_new_chat'):
                    parent.on_new_chat(None)
                    
            dialog.close()
            
        dialog.connect("response", response_cb)
        dialog.present()

    def _on_theme_changed(self, row, param):
        idx = row.get_selected()
        theme_map = {0: "System", 1: "Light", 2: "Dark"}
        val = theme_map.get(idx, "System")
        
        self.config["theme"] = val
        save_config(self.config)
        
        # Apply immediately
        style_manager = Adw.StyleManager.get_default()
        if val == "Dark":
            style_manager.set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        elif val == "Light":
            style_manager.set_color_scheme(Adw.ColorScheme.FORCE_LIGHT)
        else:
            style_manager.set_color_scheme(Adw.ColorScheme.DEFAULT)

    def _refresh_models(self):
        from moss.services.api_client import APIClient
        from moss.services.async_runner import async_runner
        import asyncio
        
        # Show loading state
        # Create temporary list with "Loading..."
        sl = Gtk.StringList.new(["Loading..."])
        self.row_model.set_model(sl)
        self.row_model.set_sensitive(False)
        
        client = APIClient(self.config)
        
        def callback(models):
            GLib.idle_add(self._update_model_list, models)
            
        async def fetch():
            models = await client.get_models()
            callback(models)
            
        async_runner.run_coroutine(fetch())

    def _update_model_list(self, models):
        self.row_model.set_sensitive(True)
        # Update string list
        if not models:
             # Keep defaults or show error (fallback)
             models = ["gpt-4o", "gpt-4-turbo", "gpt-3.5-turbo"]
             
        # Add Custom option
        models.append("Custom...")
        
        # Create new string list
        sl = Gtk.StringList.new(models)
        self.row_model.set_model(sl)
        
        # Select current if invalid
        current = self.config.get("model", "gpt-4o")
        found = False
        for i, m in enumerate(models):
            if m == current:
                self.row_model.set_selected(i)
                self.row_custom_model.set_visible(False)
                found = True
                break
        
        if not found:
            # Select Custom
            self.row_model.set_selected(len(models) - 1)
            self.row_custom_model.set_visible(True)
            self.row_custom_model.set_text(current)