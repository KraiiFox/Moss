import httpx
import json

class APIClient:
    def __init__(self, config):
        self.config = config
        self.api_key = config.get("api_key", "")
        self.base_url = config.get("api_base_url", "https://api.openai.com/v1").rstrip("/")
        self.model = config.get("model", "gpt-4o")
        self.system_prompt = "" # Set by caller (not in api)

    async def send_message_with_tools(self, messages, json_only, tools=None, stream=False):
        if stream:
            return self._stream_request(messages, json_only, tools)
        return await self._send_request(messages, json_only, tools)
            
    async def send_message(self, messages, stream=False, json_only=False):
        # Legacy/Simple wrapper
        resp = await self.send_message_with_tools(messages, stream=stream, json_only=json_only)
        if stream:
             # If streaming, return the generator
             return resp
             
        if isinstance(resp, dict):
            return resp.get("content", "")
        return resp

    async def _send_request(self, messages, json_only, tools=None):
        if not self.api_key:
            pass

        url = f"{self.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }
        
        msgs = []
        if self.system_prompt and (not messages or messages[0]["role"] != "system"):
            msgs.append({"role": "system", "content": self.system_prompt})
        msgs.extend(messages)
        
        payload = {
            "model": self.model,
            "messages": msgs
        }

        if json_only:
            payload["response_format"] = {"type": "json_object"}
        
        if tools:
            payload["tools"] = tools
        
        try:
            async with httpx.AsyncClient(timeout=60.0) as client:
                resp = await client.post(url, headers=headers, json=payload)
                resp.raise_for_status()
                data = resp.json()
                
                choice = data["choices"][0]
                msg = choice["message"]
                return {
                    "content": msg.get("content"),
                    "tool_calls": msg.get("tool_calls")
                }
        except Exception as e:
            return f"Error contacting API: {e}"

    async def _stream_request(self, messages, json_only, tools=None):
        url = f"{self.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }
        
        msgs = []
        if self.system_prompt and (not messages or messages[0]["role"] != "system"):
            msgs.append({"role": "system", "content": self.system_prompt})
        msgs.extend(messages)
        
        payload = {
            "model": self.model,
            "messages": msgs,
            "stream": True
        }

        if json_only:
            payload["response_format"] = {"type": "json_object"}
        
        if tools:
            payload["tools"] = tools

        try:
            async with httpx.AsyncClient(timeout=60.0) as client:
                async with client.stream("POST", url, headers=headers, json=payload) as response:
                    response.raise_for_status()
                    async for line in response.aiter_lines():
                        if not line:
                            continue
                        
                        # Handle Server-Sent Events format
                        if line.startswith("event: "):
                            # Skip event type lines (Anthropic format)
                            continue
                        
                        if line.startswith("data: "):
                            data = line[6:]
                            if data == "[DONE]":
                                break
                            try:
                                chunk = json.loads(data)
                                
                                # Handle Anthropic format (content_block_delta with thinking_delta)
                                if chunk.get("type") == "content_block_delta":
                                    delta_obj = chunk.get("delta", {})
                                    if delta_obj.get("type") == "thinking_delta":
                                        # Yield reasoning content with a special marker
                                        yield {
                                            "reasoning_content": delta_obj.get("thinking", "")
                                        }
                                        continue
                                    elif delta_obj.get("type") == "text_delta":
                                        # Regular text content from Anthropic
                                        yield {
                                            "content": delta_obj.get("text", "")
                                        }
                                        continue
                                
                                # Handle OpenAI/llama.cpp format
                                if "choices" in chunk and chunk["choices"]:
                                    delta = chunk["choices"][0]["delta"]
                                    
                                    # Check for reasoning_content (OpenAI o1/o3, llama.cpp with DeepSeek format)
                                    if "reasoning_content" in delta and delta["reasoning_content"]:
                                        # Yield reasoning separately
                                        yield {
                                            "reasoning_content": delta["reasoning_content"]
                                        }
                                    
                                    # Also yield regular content if present
                                    if "content" in delta or "tool_calls" in delta:
                                        yield delta
                                        
                            except Exception:
                                continue
        except Exception as e:
            yield {"error": str(e)}

    async def get_models(self):
        url = f"{self.base_url}/models"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(url, headers=headers)
                resp.raise_for_status()
                data = resp.json()
                return [m["id"] for m in data.get("data", [])]
        except Exception as e:
            print(f"Failed to fetch models: {e}")
            return []

