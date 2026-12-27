"""A separate loopback listener for each Claude Agent SDK step. Only the page has the key."""
import contextlib, http.client, http.server, json, re, secrets, ssl, threading
from makers.google import closed
from credit_book import Book, DOLLAR, MODELS, OUTPUT, Refused, TINY, may_use, tokens, worst

LOCAL = "127.0.0.1"
MESSAGES = "/v1/messages"
COUNT = MESSAGES + "/count_tokens"
MAX_BODY, MAX_REPLY = 4_000_000, 16_000_000
FAILED = "Claude credit could not be used. An unfinished answer counts at its highest cost."
NO_KEY = "No Claude key is set."
REFUSED = "Claude refused the request for credit."
FIELDS = set("model messages system max_tokens stream tools tool_choice metadata thinking output_config "
             "context_management cache_control stop_sequences temperature top_k top_p service_tier inference_geo speed".split())


def unique(pairs):
    d = dict(pairs)
    if len(d) != len(pairs):
        raise ValueError
    return d


def check(body, model, count):
    """No server tools, extra charges, model substitutions or unpriced options."""
    q = json.loads(body.decode(), object_pairs_hook=unique)
    if (not isinstance(q, dict) or set(q) - FIELDS or q.get("model") != model or
            not isinstance(q.get("messages"), list) or not q["messages"] or
            type(q.get("stream", False)) is not bool or q.get("speed", "standard") != "standard" or
            q.get("inference_geo", "global") != "global" or q.get("service_tier", "standard_only") != "standard_only"):
        raise ValueError
    if (not count or "max_tokens" in q) and (type(q.get("max_tokens")) is not int or not 1 <= q["max_tokens"] <= OUTPUT):
        raise ValueError
    for tool in q.get("tools", []):
        if tool.get("type", "custom") != "custom" or tool.get("name", "").lower() in ("websearch", "web_search"):
            raise ValueError
    for edit in q.get("context_management", {}).get("edits", []):
        if not edit["type"].startswith(("clear_thinking_", "clear_tool_uses_")):
            raise ValueError
    if set(q.get("output_config", {})) - {"effort", "format"}:
        raise ValueError
    return q


def plain(q):
    """Only text, and the calls, results and thoughts of a step that works with tools. Pictures, documents and
    every kind of block that is new here are not text, also inside a result."""
    kinds = {"text": {"text"}, "tool_use": {"id", "name", "input", "caller"}, "tool_result": {"tool_use_id", "content", "is_error"},
             "thinking": {"thinking", "signature"}, "redacted_thinking": {"data"}}

    def text(content):
        return isinstance(content, str) or isinstance(content, list) and all(
            isinstance(b, dict) and b.get("type") in kinds and not set(b) - {"type", "cache_control"} - kinds[b["type"]]
            and (b["type"] != "text" or isinstance(b.get("text"), str))
            and (b["type"] != "tool_result" or text(b.get("content") or "")) for b in content)

    return text(q.get("system", "")) and all(
        isinstance(m, dict) and not set(m) - {"role", "content", "output_config"} and text(m.get("content")) for m in q["messages"])


def upstream():
    # No proxies, redirects, TLS key log, retries or debug output.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    c = http.client.HTTPSConnection("api.anthropic.com", context=context, timeout=120)
    c.set_debuglevel(0)
    return c


def events(reply):
    """Read one bounded server-sent event at a time."""
    left, data = MAX_REPLY, []
    while left > 0:
        line = reply.readline(min(left, MAX_BODY) + 1)
        if not line or len(line) > min(left, MAX_BODY):
            break
        left -= len(line)
        line = line.rstrip(b"\r\n")
        if not line and data:
            yield b"\n".join(data)
            data = []
        elif line.startswith(b"data:"):
            data.append(line[5:].lstrip())
    raise ValueError  # ran out before message_stop


def answer(reply, key, model, stream, write):
    """Keep usage from message_start and the last cumulative delta. Never pass on an error."""
    tail = ""

    def read(raw):
        nonlocal tail
        event = json.loads(raw, object_pairs_hook=unique)
        delta = event.get("delta") or {}
        if event.get("model", model) != model or delta.get("model", model) != model:
            raise ValueError
        blocks = [*event.get("content", []), event.get("content_block", {}), delta]
        tail += "".join(v for b in blocks for k, v in b.items() if isinstance(v, str) and k != "type")
        if key in raw.decode() or key in json.dumps(event) or key in tail:
            raise ValueError
        tail = tail[-len(key):]
        return event

    if not stream:
        raw = reply.read(MAX_REPLY + 1)
        if len(raw) > MAX_REPLY:
            raise ValueError
        message = read(raw)
        if message.get("type") != "message" or message["model"] != model or not message.get("stop_reason"):
            raise ValueError
        return tokens(message["usage"]), raw

    usage, done = None, False
    for raw in events(reply):
        event = read(raw)
        kind = event["type"]
        if kind == "message_start" and usage is None:
            message = event["message"]
            if message["model"] != model:
                raise ValueError
            usage = message["usage"]
        elif kind == "message_delta" and usage is not None:
            usage.update(event["usage"])
            done = "output_tokens" in event["usage"] and bool(event["delta"].get("stop_reason"))
        elif kind == "message_stop" and done:
            return tokens(usage), b'event: message_stop\ndata: {"type":"message_stop"}\n\n'
        elif kind not in ("content_block_start", "content_block_delta", "content_block_stop", "ping"):
            raise ValueError
        write(b"event: " + kind.encode() + b"\ndata: " + json.dumps(event).encode() + b"\n\n")


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_error(self, *args, **kwargs):
        self.close_connection = True
        self.send_response_only(403)
        self.send_header("x-should-retry", "false")
        self.end_headers()

    def write(self, data):
        if not self.started:
            self.send_response_only(200)
            self.send_header("Content-Type", "text/event-stream" if self.stream else "application/json")
            self.end_headers()
            self.started = True
        self.wfile.write(data)

    def do_POST(self):
        self.started, self.close_connection = False, True
        try:
            def one(name, default=""):
                values = self.headers.get_all(name, [])
                if len(values) > 1:
                    raise ValueError
                return values[0] if values else default
            path = self.path.removesuffix("?beta=true")
            size = int(one("Content-Length"))
            step = self.server.step
            if (self.requestline.split()[1] != self.path or path not in (MESSAGES, COUNT) or
                    one("Host") != f"{LOCAL}:{self.server.server_port}" or not 0 < size <= MAX_BODY or
                    "Transfer-Encoding" in self.headers or "Content-Encoding" in self.headers or
                    self.headers.get_content_type() != "application/json" or "x-api-key" in self.headers or
                    not secrets.compare_digest(one("Authorization"), "Bearer " + step.ticket)):
                raise ValueError
            headers = {}
            for name in ("anthropic-beta", "anthropic-version", "user-agent", "x-app", "x-claude-code-session-id"):
                if value := one(name):
                    if not re.fullmatch(r"[ -~]{1,4096}", value) or step.ticket in value:
                        raise ValueError
                    headers[name] = value
            if (headers.get("anthropic-version", "2023-06-01") != "2023-06-01" or
                    re.search("fast|speed|batch|fallback|web-search|priority|premium|oauth", headers.get("anthropic-beta", ""), re.I)):
                raise ValueError
            body = self.rfile.read(size)
            if len(body) != size:
                raise ValueError
            q = check(body, step.model, path == COUNT)
            self.stream = q.get("stream", False)
            step.send(self.path, q, headers, self.write)
            return
        except Exception:
            if not self.started:
                self.send_error()


class Listener(http.server.ThreadingHTTPServer):
    def __init__(self, step):
        self.step = step
        super().__init__((LOCAL, 0), Handler)
        self.timeout = .1

    def server_bind(self):
        self.socket.bind(self.server_address)
        self.server_address = self.socket.getsockname()
        self.server_name, self.server_port = self.server_address

    def get_request(self):
        c, who = super().get_request()
        c.settimeout(15)
        return c, who

    def handle_error(self, *args):
        pass


class Step:
    """One ticket, model and reservation. A failed transfer burns the ticket."""
    def __init__(self, account, number, model, tiny):
        self.account, self.number, self.model, self.tiny = account, number, model, tiny
        self.ticket = secrets.token_urlsafe(32)
        self.serial, self.error, self.ended = threading.Lock(), "", False

    def send(self, path, q, headers, write):
        with self.serial:
            try:
                return self.forward(path, q, headers, write)
            except Refused as e:
                self.error = str(e)
            except Exception:
                self.error = FAILED
        raise Refused(self.error)

    def forward(self, path, q, headers, write):
        endpoint = path.removesuffix("?beta=true")
        if endpoint not in (MESSAGES, COUNT) or q.get("model") != self.model:
            raise Refused(REFUSED)
        count = endpoint == COUNT
        if not count:
            # An omitted geography could inherit a more expensive workspace default.
            q = q | {"inference_geo": "global", "service_tier": "standard_only"}
        body = json.dumps(q, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
        if len(body) > MAX_BODY:
            raise Refused(REFUSED)
        book = self.account.book
        with self.account.guard:
            if self.error or self.ended or not self.account.key:
                raise Refused(self.error or NO_KEY)
            if not count:
                # A thought can come back shorter than it was, but it was paid as output before.
                size = len(body) + book.counts(self.number)[-1] if plain(q) else None
                book.debit(self.number, worst(self.model, q["max_tokens"], self.tiny, text_bytes=size))
            elif book.state()["expired"]:
                raise Refused("Claude credit has expired.")
            key = self.account.key
        with contextlib.closing(upstream()) as c:
            c.request("POST", path, body, {"Content-Type": "application/json", "anthropic-version": "2023-06-01",
                                           **headers, "x-api-key": key})
            with c.getresponse() as r:
                if r.status != 200:
                    if r.status in (400, 401, 402, 403, 404, 413, 429):
                        if not count:
                            book.settle(self.number, self.model, (0,) * 5)
                        raise Refused(REFUSED)
                    raise ValueError
                if count:
                    n = json.loads(r.read(4096))["input_tokens"]
                    if type(n) is not int or not 0 <= n <= 1 << 20:
                        raise ValueError
                    write(json.dumps({"input_tokens": n}).encode())
                    return
                counts, last = answer(r, key, self.model, q.get("stream"), write)
                if counts[-1] > q["max_tokens"]:
                    raise ValueError
                cost = book.settle(self.number, self.model, counts)
                write(last)
                return cost


class Account:
    """Owned by the page. No key in the book or in a round."""
    def __init__(self, home, key=""):
        self.book, self.guard, self.live = Book(home / "credit.sqlite3"), threading.RLock(), set()
        self.key = key if key and closed() else ""

    def state(self):
        with self.guard:
            return self.book.state() | {"on": bool(self.key)}

    def change(self, q):
        with self.guard:
            key = q.get("key", "")
            if key and (not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{20,300}", key)):
                raise Refused("Copy your Claude API key again.")
            if key and not closed():
                raise Refused("Trio cannot protect the key on this computer.")
            self.book.change(q)
            if key:
                self.forget()
                self.key = key

    def forget(self):
        with self.guard:
            self.key = ""
            for step in self.live:
                step.ended = True

    @contextlib.contextmanager
    def step(self, kind, name, probe=False):
        model = MODELS.get(name, name)
        with self.guard:
            if not self.key:
                raise Refused(NO_KEY)
            n = self.book.begin(kind, model, probe)
            if n:
                step = Step(self, n, model, kind == "test")
                self.live.add(step)
        try:
            yield step if n else None
        finally:
            if n:
                with self.guard:
                    step.ended = True
                    self.live.remove(step)
                    self.book.end(n)

    def tiny(self):
        q = {"model": TINY, "messages": [{"role": "user", "content": "What is 2 + 2?"}], "max_tokens": 50}
        with self.step("test", TINY) as step:
            return step.send(MESSAGES, q, {}, lambda _: None) / DOLLAR
