"""Private channel from the page to rounds and clean-ups. No key leaves the page."""
import contextlib, json, select, socket, threading
from credit import Account, FAILED, Listener, Refused
from credit_book import may_use

# Only Trio's run, clean and night processes inherit this socket. Each question comes
# with a fresh return socket, so concurrent rounds cannot read one another's replies.
channel = None


def private(fd):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET, 0, fileno=fd)
    s.set_inheritable(False)
    return s


def inherit(fd):
    global channel
    channel = private(fd)


def child(link):
    return {"pass_fds": (link.fileno(),)} if link else {}


def args(link):
    return ["--credit-fd", str(link.fileno())] if link else []


def connected(link):
    """Ask the page to echo a ping. No key, credit decision or API request."""
    if link is None:
        return False
    try:
        mine, theirs = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        with mine, theirs:
            mine.settimeout(1)
            socket.send_fds(link, [b"ping"], [theirs.fileno()], socket.MSG_DONTWAIT)
            return mine.recvmsg(4)[0] == b"pong"
    except (OSError, ValueError):
        return False


@contextlib.contextmanager
def ask(kind, model, probe=False):
    mine, theirs = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
    with mine:
        mine.settimeout(5)
        try:
            with theirs:
                socket.send_fds(channel, [json.dumps([kind, model, probe]).encode()], [theirs.fileno()])
            reply = json.loads(mine.recv(2048))
        except (OSError, ValueError):
            raise Refused(FAILED) from None
        if reply.get("error"):
            raise Refused(reply["error"])

        def stopped():
            if select.select([mine], [], [], 0)[0]:
                raise Refused(mine.recv(512).decode() or FAILED)
        yield reply, stopped
        if "ticket" in reply:
            # The SDK's result can combine the two cache lifetimes. Ask the page
            # for the settled counts before closing this step's private socket.
            with contextlib.suppress(OSError, ValueError):
                # Losing this receipt must not repeat a finished step. The book
                # still has its counts and the worker has the SDK's own report.
                mine.send(b"usage")
                counts = json.loads(mine.recv(512))
                if isinstance(counts, list) and len(counts) == 5 and all(type(n) is int and n >= 0 for n in counts):
                    reply["counts"] = counts


class Page(Account):
    def __init__(self, home, handed):
        super().__init__(home, handed.pop("credit", ""))
        if pair := handed.get("channel"):
            self.inbox, self.link = map(private, pair)
        else:
            self.inbox, self.link = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        threading.Thread(target=self.listen, args=(self.inbox,), daemon=True).start()

    def reconnect(self):
        """Keep the account and any steps already in progress."""
        with self.guard:
            if not connected(self.link):
                self.disconnect()
                self.inbox, self.link = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
                threading.Thread(target=self.listen, args=(self.inbox,), daemon=True).start()

    def handover(self):
        with self.guard:
            key, self.key = self.key, ""  # no new reservations between the snapshot and exec
            for step in self.live:
                step.ended = True
                self.book.end(step.number)
            for s in (self.inbox, self.link):
                s.set_inheritable(True)
            return {"credit": key, "channel": [self.inbox.fileno(), self.link.fileno()]}

    def close(self):
        self.forget()
        self.disconnect()

    def disconnect(self):
        self.link.close()
        with contextlib.suppress(OSError):
            self.inbox.shutdown(socket.SHUT_RDWR)
        self.inbox.close()

    def listen(self, inbox):
        with contextlib.suppress(OSError):
            while True:
                data, fds, *_ = socket.recv_fds(inbox, 1024, 1)
                if not data:
                    return
                if fds and data == b"ping":
                    with private(fds[0]) as client, contextlib.suppress(OSError):
                        client.sendmsg([b"pong"])
                elif fds:
                    threading.Thread(target=self.serve, args=(data, private(fds[0])), daemon=True).start()

    def serve(self, data, client):
        with client, contextlib.suppress(OSError):
            try:
                kind, model, probe = json.loads(data)
                state = self.state() if self.book.path.exists() else {}
                if not may_use(kind, state.get("check"), state.get("research"), True):
                    client.send(b"{}")
                    return
                with self.step(kind, model, probe) as step:
                    if probe:
                        client.send(b'{"ready":true}')
                        return
                    with Listener(step) as listener:
                        client.send(json.dumps({"ticket": step.ticket, "port": listener.server_port, "model": step.model}).encode())
                        while not step.error and not step.ended:
                            ready = select.select([client, listener], [], [], .1)[0]
                            if client in ready:  # EOF also closes the step if the round was killed
                                if client.recv(32) != b"usage":
                                    return
                                break
                            if listener in ready:
                                listener.handle_request()
                        else:
                            client.send((step.error or FAILED).encode())
                            return
                # Release this hold before the next step can ask for its own.
                client.send(json.dumps(self.book.counts(step.number)).encode())
                return
            except Exception as e:
                error = str(e) if isinstance(e, Refused) else FAILED
            client.send(json.dumps({"error": error}).encode())
