import asyncio
import shutil
import sys
import os
import tempfile
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from contextlib import AsyncExitStack

from config import load_config

class MCPManager:
    def __init__(self):
        self.sessions = {} # name -> (session, exit_stack)
        self.tools_cache = []
        self.tools_map = {} # (name) -> (server_name, tool_name)

    async def connect_all(self):
        """Connects to all configured servers."""
        config = load_config()
        servers_config = config.get("mcp_servers", {})
        
        for name in servers_config:
            await self.connect_server(name)

    async def connect_server(self, name):
        """Connects to a single server by name."""
        if name in self.sessions:
            return

        config = load_config()
        servers_config = config.get("mcp_servers", {})
        data = servers_config.get(name)
        
        if not data:
            return
            
        # Check enabled status (default True)
        if isinstance(data, dict):
            if not data.get("enabled", True):
                return
                
        env = None
        if isinstance(data, str):
            command_line = data
        else:
            command_line = data.get("command", "")
            env = data.get("env", None)
        
        try:
            parts = command_line.split()
            if not parts:
                return
                
            cmd = parts[0]
            args = parts[1:]
            
            # Resolve executable
            executable = shutil.which(cmd)
            if not executable:
                print(f"Server {name}: Executable {cmd} not found.")
                return

            server_params = StdioServerParameters(
                command=executable,
                args=args,
                env=env 
            )
            
            stack = AsyncExitStack()
            # We need to keep the stack entered
            read, write = await stack.enter_async_context(stdio_client(server_params))
            session = await stack.enter_async_context(ClientSession(read, write))
            await session.initialize()
            
            self.sessions[name] = (session, stack)
            print(f"Connected to MCP server: {name}")
            
        except Exception as e:
            print(f"Failed to connect to MCP server {name}: {e}")

    async def disconnect_server(self, name):
        """Disconnects a server if connected."""
        if name in self.sessions:
            session, stack = self.sessions[name]
            await stack.aclose()
            del self.sessions[name]
            print(f"Disconnected MCP server: {name}")

    async def get_tools(self, server_name):
        """Returns raw tool objects for a connected server."""
        if server_name == "builtin":
            # Return dummy object compatible with settings.py expectation (name, description)
            class BuiltinTool:
                def __init__(self, name, description):
                    self.name = name
                    self.description = description
            return [BuiltinTool("python_execute", "Execute python code in a separate process.")]

        if server_name not in self.sessions:
            return []
        session, _ = self.sessions[server_name]
        try:
            result = await session.list_tools()
            return result.tools
        except Exception as e:
            print(f"Error getting tools from {server_name}: {e}")
            return []

    async def list_tools(self):
        """Returns a list of tools from all servers in OpenAI format."""
        config = load_config()
        all_tools = []
        self.tools_map = {} # (name) -> (server_name, tool_name)

        # Check disabled tools for builtin
        builtin_conf = config.get("mcp_servers", {}).get("builtin", {})
        builtin_disabled = []
        if isinstance(builtin_conf, dict):
            builtin_disabled = builtin_conf.get("disabled_tools", [])

        # Add built-in tools
        if "python_execute" not in builtin_disabled:
            all_tools.append({
                "type": "function",
                "function": {
                    "name": "python_execute",
                    "description": "Execute python code in a separate process and return the output. Use this for any calculations, data processing, or any task that requires accurate calculations or detailed output. Must include a print statement to output the result you want to return.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "code": {
                                "type": "string",
                                "description": "The python code to execute."
                            }
                        },
                        "required": ["code"]
                    }
                }
            })
            self.tools_map["python_execute"] = ("builtin", "python_execute")
        
        for name, (session, _) in self.sessions.items():
            try:
                # Check disabled tools
                server_conf = config.get("mcp_servers", {}).get(name, {})
                disabled_tools = []
                if isinstance(server_conf, dict):
                    disabled_tools = server_conf.get("disabled_tools", [])

                result = await session.list_tools()
                for tool in result.tools:
                    if tool.name in disabled_tools:
                        continue

                    openai_tool = {
                        "type": "function",
                        "function": {
                            "name": tool.name,
                            "description": tool.description,
                            "parameters": tool.inputSchema
                        }
                    }
                    all_tools.append(openai_tool)
                    self.tools_map[tool.name] = (name, tool.name)
            except Exception as e:
                print(f"Error listing tools from {name}: {e}")
                
        return all_tools

    async def call_tool(self, tool_name, arguments):
        if tool_name not in self.tools_map:
            raise ValueError(f"Tool {tool_name} not found.")
            
        server_name, actual_tool_name = self.tools_map[tool_name]
        
        if server_name == "builtin":
            if actual_tool_name == "python_execute":
                return await self._execute_python(arguments.get("code", ""))
            else:
                raise ValueError(f"Unknown builtin tool: {actual_tool_name}")

        session, _ = self.sessions[server_name]
        
        result = await session.call_tool(actual_tool_name, arguments)
        
        text_output = ""
        for content in result.content:
            if hasattr(content, "text"):
                text_output += content.text
            else:
                text_output += "[Binary/Image content not supported yet]"
                
        return text_output

    async def _execute_python(self, code):
        """Executes python code and returns output."""
        # Clean up markdown code blocks if present
        if code.startswith("```"):
            lines = code.splitlines()
            if lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].startswith("```"):
                lines = lines[:-1]
            code = "\n".join(lines)
            
        with tempfile.NamedTemporaryFile(suffix=".py", mode="w", delete=False) as f:
            f.write(code)
            temp_path = f.name
        
        try:
            process = await asyncio.create_subprocess_exec(
                sys.executable, temp_path,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            stdout, stderr = await process.communicate()
            output = stdout.decode().strip()
            error = stderr.decode().strip()
            
            result = output
            if error:
                if result:
                    result += "\n"
                result += f"Errors:\n{error}"
            return result or "No output. Please include print statements to see output if unexpected."
        except Exception as e:
            return f"Error executing python: {e}"
        finally:
            if os.path.exists(temp_path):
                try:
                    os.remove(temp_path)
                except:
                    pass

    async def disconnect_all(self):
        for name, (session, stack) in self.sessions.items():
            await stack.aclose()
        self.sessions.clear()

mcp_manager = MCPManager()
