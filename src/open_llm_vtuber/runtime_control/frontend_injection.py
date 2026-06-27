"""backend-served web UI에 최소 control target handshake를 주입한다."""

from __future__ import annotations

from html.parser import HTMLParser

HANDSHAKE_SCRIPT_TEMPLATE = r"""
<script>
(function () {
  if (window.__olvtControlBridgeInstalled) {
    return;
  }
  window.__olvtControlBridgeInstalled = true;
  const RealWebSocket = window.WebSocket;
  const controlSessionId = "__CONTROL_SESSION_ID__";
  const registrationToken = "__REGISTRATION_TOKEN__";
  const randomId = function () {
    if (window.crypto && window.crypto.randomUUID) {
      return window.crypto.randomUUID();
    }
    return String(Date.now()) + "-" + Math.random().toString(16).slice(2);
  };
  const isClientWebSocket = function (url) {
    try {
      const parsed = new URL(url, window.location.href);
      return (parsed.protocol === "ws:" || parsed.protocol === "wss:") &&
        parsed.pathname === "/client-ws";
    } catch (_) {
      return false;
    }
  };
  function WrappedWebSocket(url, protocols) {
    const socket = protocols === undefined
      ? new RealWebSocket(url)
      : new RealWebSocket(url, protocols);
    if (isClientWebSocket(url)) {
      const generation = randomId();
      const register = function () {
        try {
          socket.send(JSON.stringify({
            type: "register-runtime-control-target",
            control_session_id: controlSessionId,
            generation: generation,
            registration_token: registrationToken
          }));
        } catch (_) {
          // Handshake 실패는 서버 target 미등록으로 처리되며, control API가 fail closed 한다.
        }
      };
      if (socket.readyState === RealWebSocket.OPEN) {
        register();
      } else {
        socket.addEventListener("open", register, { once: true });
      }
    }
    return socket;
  }
  WrappedWebSocket.prototype = RealWebSocket.prototype;
  Object.setPrototypeOf(WrappedWebSocket, RealWebSocket);
  window.WebSocket = WrappedWebSocket;
})();
</script>
""".strip()


class RuntimeControlHandshakeInjector(HTMLParser):
    """HTML parser를 사용해 root web UI의 `<head>` 시작 태그 뒤에만 script를 넣는다."""

    def __init__(self, script: str) -> None:
        super().__init__(convert_charrefs=False)
        self._script = script
        self._parts: list[str] = []
        self.injected = False

    def handle_decl(self, decl: str) -> None:
        self._parts.append(f"<!{decl}>")

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._parts.append(self.get_starttag_text())
        if tag.lower() == "head" and not self.injected:
            self._parts.append("\n")
            self._parts.append(self._script)
            self._parts.append("\n")
            self.injected = True

    def handle_startendtag(
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> None:
        self._parts.append(self.get_starttag_text())

    def handle_endtag(self, tag: str) -> None:
        self._parts.append(f"</{tag}>")

    def handle_data(self, data: str) -> None:
        self._parts.append(data)

    def handle_comment(self, data: str) -> None:
        self._parts.append(f"<!--{data}-->")

    def handle_entityref(self, name: str) -> None:
        self._parts.append(f"&{name};")

    def handle_charref(self, name: str) -> None:
        self._parts.append(f"&#{name};")

    def get_html(self) -> str:
        """주입이 성공한 경우 재구성된 HTML을 반환한다."""
        return "".join(self._parts)


def build_runtime_control_handshake_script(
    *,
    session_id: str,
    registration_token: str,
) -> str:
    """server-issued opaque 값을 포함한 target registration script를 만든다."""
    return HANDSHAKE_SCRIPT_TEMPLATE.replace(
        "__CONTROL_SESSION_ID__",
        _escape_js_string(session_id),
    ).replace(
        "__REGISTRATION_TOKEN__",
        _escape_js_string(registration_token),
    )


def inject_runtime_control_handshake(
    html: str,
    *,
    session_id: str,
    registration_token: str,
) -> str | None:
    """`<head>`가 있는 HTML에만 handshake script를 삽입하고, 실패 시 None을 반환한다."""
    parser = RuntimeControlHandshakeInjector(
        build_runtime_control_handshake_script(
            session_id=session_id,
            registration_token=registration_token,
        )
    )
    try:
        parser.feed(html)
        parser.close()
    except Exception:
        return None
    if not parser.injected:
        return None
    return parser.get_html()


def _escape_js_string(value: str) -> str:
    """발급값이 script literal 경계를 깨지 않도록 최소 escaping을 적용한다."""
    return value.replace("\\", "\\\\").replace('"', '\\"')
