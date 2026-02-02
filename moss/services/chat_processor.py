import asyncio
import json
from moss.services.api_client import APIClient
from moss.core.mcp_manager import mcp_manager
from moss.core.chat_manager import chat_manager
from moss.utils.utils import parse_placeholders

class ChatProcessor:
    def __init__(self, config, resolved_prompt=None):
        self.config = config
        self.api_client = APIClient(config)
        
        if resolved_prompt is not None:
            self.api_client.system_prompt = resolved_prompt
        else:
            raw_prompt = config.get("system_prompt", "")
            self.api_client.system_prompt = parse_placeholders(raw_prompt)
    
    @staticmethod
    def get_resolved_prompt(config):
        """Generate a resolved system prompt with placeholders replaced."""
        raw_prompt = config.get("system_prompt", "")
        return parse_placeholders(raw_prompt)

    async def generate_title(self, chat_id, messages):
        """Auto-generate a title for the chat using a cheap model call."""
        try:
            prompt = [
                {"role": "system", "content": "You are a smart title generator. Analyze the conversation and generate a concise, relevant title (3-6 words) that captures the user's core intent. Use Title Case. Output STRICTLY valid JSON with a 'title' key. No Markdown. No extra text."}
            ]
            
            # Add recent context (limit to first 3 messages)
            context = messages[:3]
            for m in context:
                prompt.append({"role": m["role"], "content": m.get("content", "")})
                
            prompt.append({"role": "user", "content": "Based on the conversation above, provide the JSON title."})

            # Use non-streaming call, specifying JSON mode if possible, or just prompting it
            response = await self.api_client.send_message(prompt, stream=False, json_only=True)
            
            print(response)

            # Parse JSON
            title = ""
            if isinstance(response, str):
                try:
                    data = json.loads(response)
                    title = data.get("title", "")
                except Exception:
                    title = response.strip('"')

            if title and len(title) < 50:
                 chat_manager.update_chat_title(chat_id, title)
        except Exception as e:
            print(f"Failed to auto-title: {e}")

    async def process_message(self, chat_id, user_message, callback):
        """
        Full processing loop:
        1. Connect MCP
        2. Get Tools
        3. Call LLM
        4. If tool call -> Execute -> Recurse
        5. Final Answer -> Callback
        """
        
        # 1. Connect MCP
        await mcp_manager.connect_all()
        tools = await mcp_manager.list_tools()
        
        # 2. Prepare Messages
        chat = chat_manager.get_chat(chat_id)
        


        messages = []
        for m in chat["messages"]:
            msg = {"role": m["role"], "content": m["content"]}
            if "tool_calls" in m:
                msg["tool_calls"] = m["tool_calls"]
            if "tool_call_id" in m:
                msg["tool_call_id"] = m["tool_call_id"]
            messages.append(msg)
        
        # Current turn loop (max turns to prevent infinite loops)
        MAX_TURNS = self.config.get("max_turns", 5)
        current_turn = 0
        
        while current_turn < MAX_TURNS:
            current_turn += 1
            
            # 3. Call LLM
            stream_enabled = self.config.get("stream_responses", True)
            
            # Use await because it's async now
            response_data = await self.api_client.send_message_with_tools(messages, json_only=False, tools=tools, stream=stream_enabled)
            
            content = ""
            reasoning_content = ""
            tool_calls = []
            notified_tool_indices = set()  # Track which tool calls we've notified about
            
            if stream_enabled:
                # Handle Streaming
                # response_data is an async generator
                async for chunk in response_data:
                    if "error" in chunk:
                         callback(chunk["error"], "content")
                         return

                    # Reasoning Content Delta (OpenAI o1/o3, llama.cpp, or Anthropic thinking)
                    if "reasoning_content" in chunk and chunk["reasoning_content"]:
                        delta = chunk["reasoning_content"]
                        reasoning_content += delta
                        callback(delta, "reasoning_delta")

                    # Content Delta
                    if "content" in chunk and chunk["content"]:
                        delta = chunk["content"]
                        content += delta
                        callback(delta, "content_delta")

                    # Tool Call Delta
                    if "tool_calls" in chunk:
                        for tc_chunk in chunk["tool_calls"]:
                            index = tc_chunk["index"]
                            
                            while len(tool_calls) <= index:
                                tool_calls.append({"id": "", "type": "function", "function": {"name": "", "arguments": ""}})
                                
                            tc = tool_calls[index]
                            
                            if "id" in tc_chunk:
                                tc["id"] += tc_chunk["id"]
                            
                            if "function" in tc_chunk:
                                fn = tc_chunk["function"]
                                if "name" in fn:
                                    tc["function"]["name"] += fn["name"]
                                if "arguments" in fn:
                                    tc["function"]["arguments"] += fn["arguments"]
                            
                            # Send tool_call_delta callback for streaming UI feedback
                            # Only notify once we have a name
                            if tc["function"]["name"]:
                                callback({
                                    "index": index,
                                    "name": tc["function"]["name"],
                                    "args": tc["function"]["arguments"],
                                    "is_new": index not in notified_tool_indices
                                }, "tool_call_delta")
                                notified_tool_indices.add(index)
                                    
            else:
                # Non-streaming
                if isinstance(response_data, str):
                    callback(response_data, "content")
                    return

                content = response_data.get("content")
                tool_calls = response_data.get("tool_calls")
            
            if content:
                if not stream_enabled:
                    callback(content, "content") 
                
            # Persist assistant message with reasoning if present
            chat_manager.add_message(
                chat_id, 
                "assistant", 
                content, 
                tool_calls=tool_calls,
                reasoning_content=reasoning_content if reasoning_content else None
            )
            
            if not tool_calls:
                break
                
            # Handle tool calls
            msgs_to_append = {
                "role": "assistant", 
                "content": content,
                "tool_calls": tool_calls
            }
            messages.append(msgs_to_append)
            
            # Execute tools
            for tool_call in tool_calls:
                fn_name = tool_call["function"]["name"]
                args_str = tool_call["function"]["arguments"]
                call_id = tool_call["id"]
                
                callback({"name": fn_name, "args": args_str}, "tool_start")
                
                # Check Safe Mode
                safe_mode = self.config.get("safe_mode", True)
                approval_granted = True
                
                # Use chat_manager for persistent session approvals
                if safe_mode and not chat_manager.is_tool_approved(chat_id, fn_name):
                    loop = asyncio.get_running_loop()
                    future = loop.create_future()
                    
                    callback({
                        "tool_name": fn_name,
                        "args": args_str,
                        "future": future
                    }, "tool_approval_request")
                    
                    try:
                        decision = await future
                        if decision == "reject":
                            approval_granted = False
                            result = "User rejected tool execution."
                        elif decision == "approve_session":
                            chat_manager.approve_tool_for_session(chat_id, fn_name)
                    except Exception as e:
                        approval_granted = False
                        result = f"Approval interrupted: {e}"

                if approval_granted:
                    try:
                        args = json.loads(args_str)
                        result = await mcp_manager.call_tool(fn_name, args)
                    except Exception as e:
                        result = f"Error executing tool: {e}"
                
                chat_manager.add_message(chat_id, "tool", str(result), tool_call_id=call_id)
                callback(str(result), "tool_result")
                
                messages.append({
                    "role": "tool",
                    "tool_call_id": call_id,
                    "content": str(result)
                })
        
        # Generate title after complete exchange
        current_chat = chat_manager.get_chat(chat_id)
        
        user_msgs = [m for m in current_chat["messages"] if m["role"] == "user"]
        asst_msgs = [m for m in current_chat["messages"] if m["role"] == "assistant"]
        
        needs_title = (
            current_chat["title"] == "New Chat" or 
            current_chat["title"].endswith("...") or
            (len(user_msgs) == 1 and len(asst_msgs) >= 1)
        )
        
        if needs_title and self.config.get("enable_ai_titles", True):
            # exclude tool calls/results
            filtered_messages = [
                m for m in current_chat["messages"] 
                if m["role"] in ["user", "assistant"] and m.get("content")
            ]
            
            async def generate_and_notify():
                await self.generate_title(chat_id, filtered_messages)
                callback(None, "title")
            asyncio.create_task(generate_and_notify())

