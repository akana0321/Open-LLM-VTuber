# Personal Companion 런타임 제어 브리지

이 문서는 Open-LLM-VTuber companion 브랜치에서 제공하는 로컬 전용 runtime control bridge 운영 기준을 설명한다.

## 목적과 경계

control bridge는 현재 Open-LLM-VTuber 화면에 표시 중인 backend-served UI WebSocket session에 character preset을 적용하기 위한 로컬 HTTP API다.

이 bridge는 Personal Companion의 profile, memory, room, fact, summary, DB를 직접 읽거나 변경하지 않는다. preset 안의 OpenAI-compatible 설정이 다음 대화 요청에서 어떤 Personal Companion profile로 연결될지는 Personal Companion adapter/profile resolver 책임이다.

## 설정

tracked YAML에는 non-secret 설정만 둔다.

```yaml
control_bridge:
  enabled: false
  allowed_origin: 'http://127.0.0.1:5173'
```

secret token은 로컬 환경변수에서만 읽는다.

```powershell
$env:CONTROL_BRIDGE_TOKEN='<local-control-token>'
```

주의사항:

- `control_bridge.enabled=true`일 때 실제 `system_config.host`는 `localhost`, `127.0.0.1`, `::1` 중 하나여야 한다.
- 이 bridge는 기존 Uvicorn 앱에 mount되므로 별도 listener를 만들지 않는다.
- `0.0.0.0` 같은 non-loopback host는 fail closed 된다.
- HTTP control API CORS는 `allowed_origin`과 정확히 일치하는 Control Center origin만 허용한다.
- `allowed_origin`은 VTuber UI WebSocket registration origin으로 사용하지 않는다.
- token, raw config, preset 내부 API key는 status/API 응답이나 로그에 남기지 않는다.

## UI session 등록

현재 checked-out frontend는 WebSocket metadata만으로 실제 backend-served VTuber UI session을 신뢰성 있게 구분할 수 없다. 그래서 `control_bridge.enabled=true`일 때 backend가 제공하는 root web UI `index.html`에 최소 handshake script를 주입한다.

handshake는 기존 `/client-ws` WebSocket context에서만 수행되며, 별도 WebSocket client나 polling channel을 만들지 않는다.
backend는 HTML 응답마다 registration nonce를 발급하고, 해당 `index.html` 요청의 실제 backend-served UI origin과 함께 저장한다. WebSocket 등록 메시지는 nonce와 WebSocket `Origin`이 모두 일치할 때만 target으로 등록된다.

injected root `index.html` 응답은 wildcard CORS를 상속하지 않는다. 이 HTML은 same-origin 문서로 제공되며, 다른 origin에서 fetch로 ticket을 읽을 수 있게 만들지 않는다.

지원 범위:

- backend-served root web UI

범위 밖:

- frontend dev server
- 별도 static hosting
- desktop client 자동 지원

handshake 실패 또는 미수신 시 target은 등록되지 않으며, preset 적용 요청은 `control_session_not_found`로 실패한다.

## API

모든 요청은 Bearer token을 사용한다.

```powershell
$headers = @{ Authorization = 'Bearer <local-control-token>' }
```

### 상태 조회

```powershell
Invoke-RestMethod `
  -Method Get `
  -Uri 'http://localhost:12393/api/control/runtime/status' `
  -Headers $headers
```

성공 예:

```json
{
  "target_state": "ready",
  "target_count": 1,
  "active_preset": "luna.yaml",
  "can_apply": true,
  "reason": null
}
```

### preset 목록

```powershell
Invoke-RestMethod `
  -Method Get `
  -Uri 'http://localhost:12393/api/control/runtime/presets' `
  -Headers $headers
```

응답은 `characters/` 아래의 안전한 metadata만 포함한다. raw YAML과 secret-bearing provider 설정은 반환하지 않는다.

### preset 적용

```powershell
Invoke-RestMethod `
  -Method Post `
  -Uri 'http://localhost:12393/api/control/runtime/apply-preset' `
  -Headers $headers `
  -ContentType 'application/json' `
  -Body '{"preset":"luna.yaml"}'
```

적용은 target session이 idle일 때만 가능하다. 대화 생성, speech output, 다른 preset apply가 진행 중이면 `control_session_busy`로 실패한다.

## Error Codes

| HTTP | code |
| ---: | --- |
| 401 | `invalid_control_token` |
| 500 | `control_bridge_config_error` |
| 409 | `control_session_not_found` |
| 409 | `control_session_ambiguous` |
| 409 | `control_session_busy` |
| 400 | `invalid_preset` |
| 502 | `control_apply_failed` |

`401` 응답은 `WWW-Authenticate: Bearer` 헤더를 포함한다.

## Preset 안전 규칙

- 요청값은 basename이어야 한다.
- `/`, `\`, `..`, NUL, hidden path, absolute path는 거부한다.
- `.yaml` 파일만 허용한다.
- canonical path가 `characters/` 밖으로 벗어나면 거부한다.
- invalid preset은 runtime state를 변경하지 않는다.
