# Gemini Enterprise → A2A エージェントの認証・データフロー

2026-07-29 の検証で観測した、Gemini Enterprise (GE) から A2A エージェントへの
リクエストにおけるトークンの流れ。**Cloud Run では Drive 連携が動き、
Agent Engine (Agent Runtime) では動かない**理由はこの構造の違いにある。

## 前提: OAuth 同意フロー(両構成で共通)

GE エージェントに `authorizationConfig`(認可リソース)を設定すると、
チャット開始前に GE がユーザーの OAuth 同意を取り、ユーザーのアクセストークン
(`ya29.` / スコープ: `drive`, `cloud-platform` など認可リソースに定義したもの)を
取得・保持する。

```mermaid
sequenceDiagram
    autonumber
    actor U as ユーザー
    participant GE as Gemini Enterprise
    participant OA as Google OAuth<br>(accounts.google.com)

    U->>GE: エージェントとのチャット開始
    GE->>U: OAuth 同意ダイアログ表示<br>(認可リソースの scopes: drive, cloud-platform...)
    U->>OA: ログイン・承認
    OA-->>GE: authorization code → access token (ya29) + refresh token
    Note over GE: 以降、リクエストごとに<br>ユーザーの ya29 トークンを添付
```

## 構成A: A2A × Cloud Run — ✅ Drive 連携可能(実証済み)

ポイントは **2つの Authorization ヘッダーによる「インフラ認証」と
「ユーザー委任」の分離**。

- `X-Serverless-Authorization`: GE 側の ID トークン(JWT)。Cloud Run の IAM
  チェックはこちらが**優先的に**使われる(Cloud Run の仕様: このヘッダーが
  ある場合、`Authorization` ヘッダーは検査されずアプリへ素通しされる)
- `Authorization: Bearer ya29...`: ユーザーの OAuth アクセストークン。
  IAM に消費されず、**アプリ層までそのまま届く**

```mermaid
sequenceDiagram
    autonumber
    participant GE as Gemini Enterprise
    participant GFE as Cloud Run フロントエンド<br>(IAM チェック)
    participant APP as コンテナ: main.py<br>(A2A JSONRPC server)
    participant EX as HeaderCapturing<br>A2aExecutor
    participant T as create_google_drive_doc<br>(drive_tools.py)
    participant D as Google Drive API

    GE->>GFE: POST /a2a message:send
    Note right of GE: Authorization: Bearer ya29...(ユーザー)<br>X-Serverless-Authorization: Bearer JWT(GE側ID トークン)
    GFE->>GFE: IAM 認可チェック<br>(X-Serverless-Authorization を優先使用)
    GFE->>APP: 両ヘッダーをそのまま転送
    APP->>EX: DefaultCallContextBuilder が<br>headers を call_context.state['headers'] に格納
    EX->>EX: headers を contextvar<br>CURRENT_REQUEST_HEADERS にセット
    EX->>T: (LLM がツール呼び出しを決定)
    T->>T: contextvar から Authorization を読み<br>ya29. プレフィックスを検証
    T->>D: files.create<br>Authorization: Bearer ya29...(ユーザー本人として)
    D-->>T: 201 Created (webViewLink)
    T-->>GE: {status: success, web_view_link: ...}
    Note over GE: A2UI カードとして描画<br>ファイルはユーザーのマイドライブに作成される
```

観測ログ(Cloud Run):

```
A2A request headers captured: [... 'authorization', ... 'x-serverless-authorization']
  (authorization prefix='Bearer ya29.a0ARGnu')
✓ End-user OAuth token found in Authorization header.
✓ Google Drive doc created successfully on user's My Drive!
```

## 構成B: A2A × Agent Engine (Agent Runtime) — ❌ Drive 連携不可(実証済み)

Agent Engine の A2A エンドポイントは **Google API
(`us-central1-aiplatform.googleapis.com`)** である。Google API では
`Authorization` ヘッダーが **API 自体の認証・認可に消費される**ため、
ユーザーのトークンをアプリ層へ運ぶ場所が存在しない。コンテナに届く
`Authorization` ヘッダーは**プラットフォームが発行し直した JWT** に
置き換わっている。

```mermaid
sequenceDiagram
    autonumber
    participant GE as Gemini Enterprise
    participant API as Vertex AI API フロントエンド<br>(aiplatform.googleapis.com)
    participant APP as Agent Engine コンテナ<br>(A2A RESTAdapter)
    participant T as ツール

    GE->>API: POST /v1beta1/.../reasoningEngines/N/a2a/v1/message:send
    Note right of GE: Authorization: Bearer ya29...(ユーザー)<br>※認可リソースに cloud-platform スコープが<br>必須なのはこの API 認証のため
    API->>API: ya29 トークンを検証・IAM 認可<br>【ここでトークンは消費される】
    API->>APP: 内部プロキシ転送
    Note right of API: Authorization: Bearer eyJ...(RS256 JWT, 724文字)<br>= プラットフォーム発行トークンに置換<br>ユーザーの ya29 は転送されない
    APP->>T: message.metadata: なし<br>セッション state: 空<br>headers: プラットフォーム JWT のみ
    T--xT: ユーザーの OAuth トークンが<br>どこにも存在しない → Drive アクセス不可
    Note over T: JWT を Drive API に送っても 401<br>(アクセストークンではないため)
```

観測ログ(Agent Engine / debug_agent の GE-DEBUG 出力):

```
GE-DEBUG http headers (masked): {..., 'authorization': 'Bearer eyJhbGciO...(len=731)', ...}
GE-DEBUG call_context.state keys: ['headers']
GE-DEBUG session state (masked): {}
GE-DEBUG token discovery: found=True source=http_header:authorization (non-ya29)
```

## 参考: ADK 登録 × Agent Engine — トークンはボディで運ばれる

同じ Agent Engine でも `adkAgentDefinition` で登録した場合は、GE がトークンを
**HTTP ヘッダーではなく `streamQuery` のリクエストボディ**に入れるため届く。
ヘッダーが API 認証に消費される制約を、ボディ経由で回避している構造。
(ただし A2UI 拡張は A2A エージェントカードで宣言する仕組みのため、
この経路では A2UI レンダリングが使えない。)

```mermaid
sequenceDiagram
    autonumber
    participant GE as Gemini Enterprise
    participant API as Vertex AI API フロントエンド
    participant APP as Agent Engine コンテナ<br>(AdkApp テンプレート)
    participant T as ツール

    GE->>API: POST :streamQuery<br>Authorization: Bearer ya29...(API 認証用)
    Note right of GE: request_json.authorizations = {<br>  "auth-id_NNN": { "access_token": "ya29..." }<br>}  ← ボディに同梱
    API->>APP: ボディはそのまま転送
    APP->>APP: AdkApp がトークンを<br>セッション state に注入
    APP->>T: tool_context.state["auth-id_NNN"] から取得
    T->>T: ユーザー代理の API アクセス可能
```

## まとめ

| | A2A × Cloud Run | A2A × Agent Engine | ADK × Agent Engine |
|---|---|---|---|
| エンドポイント | 自前の HTTP サーバー | Google API (aiplatform) | Google API (aiplatform) |
| インフラ認証 | `X-Serverless-Authorization`(GE の ID トークン) | `Authorization`(ユーザーの ya29 を消費) | 同左 |
| ユーザートークンの経路 | `Authorization` ヘッダーが素通し | **なし**(JWT に置換) | リクエストボディ → セッション state |
| Drive 等のユーザー代理アクセス | ✅ | ❌ | ✅ |
| A2UI 拡張 | ✅(エージェントカードで宣言) | ✅ | ❌ |

**結論**: 「ユーザー代理の Google API アクセス」と「A2UI レンダリング」を
両立できるのは、現状 **A2A × Cloud Run** のみ。

### 未検証・推測の箇所

- `X-Serverless-Authorization` の JWT がどのプリンシパル(Discovery Engine
  サービスエージェント等)かはデコードしていないため未確認。サービス単体の
  IAM ポリシーが空でも通過したことから、**プロジェクトレベルの権限で
  `run.invoker` 相当が付与されているプリンシパル**と推定される。
- Cloud Run が IAM チェック後に `X-Serverless-Authorization` を剥がすという
  記述がドキュメントにあるが、実測ではコンテナまで届いていた(マスク済みで
  ログに記録)。
