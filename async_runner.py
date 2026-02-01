import asyncio
import threading
from concurrent.futures import Future

class AsyncRunner:
    def __init__(self):
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self._run_loop, daemon=True)
        self.thread.start()

    def _run_loop(self):
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()

    def run_coroutine(self, coro):
        """Submit a coroutine to the loop. Returns a handle with .cancel() method."""
        # We need to create a Task inside the loop to be able to cancel it properly via asyncio logic
        # But run_coroutine_threadsafe calculates result.
        # If we just want fire-and-forget but with cancel capability:
        
        future = asyncio.run_coroutine_threadsafe(coro, self.loop)
        return future
        
        # NOTE: future.cancel() attempts to cancel.
        # However, for asyncio tasks compatible cancellation, we ideally want the Task object.
        # But run_coroutine_threadsafe wraps it. 
        # Actually, future.cancel() WILL call task.cancel() inside the loop.
        # Source: Python docs for run_coroutine_threadsafe.
        # "If the future is cancelled, the task is cancelled."
        # So we are good!


    def stop(self):
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join()

# Global instance
async_runner = AsyncRunner()
