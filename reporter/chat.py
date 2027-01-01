"""Session-only local conversation. No capture or game access."""
from queue import SimpleQueue
from secrets import token_urlsafe
from threading import Event, Thread

from local_inference import ContextFull, configuration, read_stream, request, server

SYSTEM = """You are a peer engineer discussing Captain of Industry with the player.
You can only see this conversation. You have no game data, screenshots or tools.
Use player observations and respect deliberate choices. Distinguish plans, construction
and operation. Separate evidence, calculations and hypotheses. Island inventory does
not establish delivery. Challenge assumptions when justified and ask targeted questions
only when missing information matters. Stay concise and preserve the player's agency.
Return only your finished answer. Omit drafting notes, internal checks and reasoning traces.
The chat renders Markdown directly. Use normal Markdown with blank lines between blocks.
Only use code fences for actual code or when the player explicitly requests raw source."""


class LocalModel:
    """The owner can unload even when the HTTP reader is blocked."""
    def __init__(self):
        self.events = SimpleQueue()
        self.stop = Event()
        self.key = token_urlsafe(32)
        self.port = None
        self.owner = Thread(target=self._serve, daemon=True)
        self.owner.start()

    def _serve(self):
        error = None
        try:
            exe, model, projector, device = configuration()
            with server(exe, model, projector, 32768, device, stop=self.stop, key=self.key) as session:
                self.port = session.port
                self.events.put(("ready", model.name))
                while not self.stop.wait(0.25):
                    code = session.process.poll()
                    if code is not None:
                        error = f"Local server exited unexpectedly (code {code}). Send again to reload."
                        break
        except Exception as exc:
            if not self.stop.is_set():
                error = str(exc)
        finally:
            self.events.put(("closed", error))

    def send(self, messages):
        Thread(target=self._stream, args=(messages,), daemon=True).start()

    def _stream(self, messages):
        try:
            payload = dict(messages=[{"role": "system", "content": SYSTEM}, *messages],
                           chat_template_kwargs={"enable_thinking": False},
                           stream=True, stream_options={"include_usage": True}, max_tokens=2048)
            if self.stop.is_set():
                return
            with request(self.port, "/v1/chat/completions", payload, key=self.key) as response:
                result = read_stream(response, lambda text: self.events.put(("text", text)))
            if result.truncated:
                self.events.put(("retry", "Token limit reached. Try a narrower question."))
                return
            self.events.put(("done", result.answer))
        except ContextFull as exc:
            self.events.put(("retry", str(exc)))
        except Exception as exc:
            self.events.put(("error", str(exc)))

    def unload(self):
        self.stop.set()
