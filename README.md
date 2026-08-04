# A2UI × Gemini Enterprise App: Japan Travel Planner

Google ADK と [A2UI](https://a2ui.org/) を使った日本旅行プランニングエージェントです。
Gemini Enterprise App に **A2A エージェント**として登録すると、チャット内にカード・リスト・ボタンなどのリッチ UI がレンダリングされます。「プランに追加」ボタンからユーザー本人の Google Drive にドキュメントを保存する tool 連携も含みます。

ホスティングは **Cloud Run** と **Vertex AI Agent Engine (Agent Runtime)** の両方に対応しています。

## 機能

- **旅行スポット検索**: Google Maps grounding で日本の観光スポットを検索し、A2UI のリスト/カードで表示
- **アクション連携**: カードの「プランに追加」ボタン → `create_google_drive_doc` tool → ユーザーのマイドライブに Google ドキュメントを作成
- **A2UI v0.8 / v0.9.1**: Agent Card の extension で両バージョンを宣言

## プロジェクト構成

```
.
├── agent.py            # Agent 本体 + A2A executor/converter（両ホスティング共通）
├── drive_tools.py      # Google Drive 連携 tool（ユーザー OAuth トークンで書き込み）
├── prompt_builder.py   # UI 用プロンプト
├── main.py             # Cloud Run 用エントリポイント (to_a2a)
├── deploy.py           # Agent Runtime への deploy + Gemini Enterprise App 登録
├── deploy.sh           # Cloud Run への deploy + Gemini Enterprise App 登録
├── examples/           # A2UI の Few-Shot テンプレート (0.8 / 0.9.1)
├── debug/              # GE→Agent のトークン受け渡し検証環境（詳細は debug/README.md）
└── test/               # 統合テスト・E2E テスト
```

## セットアップ

```bash
uv sync
cp .env.example .env   # 値を自分の環境に合わせて設定
```

Gemini Enterprise App の OAuth 連携（Drive 連携に必要）には OAuth クライアントが必要です。
Web アプリケーション型の OAuth クライアントを作成し、リダイレクト URI に以下を登録して `client_secret.json` としてリポジトリ直下に保存してください（gitignore 済み）。

```
https://vertexaisearch.cloud.google.com/oauth-redirect
https://vertexaisearch.cloud.google.com/static/oauth/oauth.html
```

## デプロイ

### Cloud Run（推奨: Drive などユーザー代理 tool を使う場合）

```bash
# 認可リソースの作成（初回のみ）
GOOGLE_CLOUD_PROJECT_NUMBER=... uv run python debug/create_cloudrun_auth.py

bash deploy.sh
```

### Agent Runtime (Vertex AI Agent Engine)

```bash
AGENT_AUTHORIZATION=projects/{PROJECT_NUMBER}/locations/global/authorizations/{AUTH_ID} \
  uv run python deploy.py
```

## 重要: ホスティングによる認証の違い

Gemini Enterprise App はユーザーの OAuth トークンを A2A エージェントへ **HTTP の `Authorization` ヘッダーでのみ**渡します。

| 構成 | ユーザートークン | Drive 等のユーザー代理アクセス |
|---|---|---|
| A2A × Cloud Run | ヘッダーがそのまま届く | ◯ |
| A2A × Agent Runtime | API 層で消費され、プラットフォーム JWT に置換される | ☓ |

検証の詳細（シーケンス図・実測ログ）は [debug/auth-flow.md](debug/auth-flow.md) を参照してください。

## テスト

```bash
uv run pytest test/   # 環境変数 GOOGLE_CLOUD_PROJECT 等が必要（.env 参照）
```
