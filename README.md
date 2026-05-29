# A2UI + Google ADK サンプルアプリ: Japan Travel Planner

Google ADK と [A2UI (Agent-to-User Interface)](https://github.com/google/A2UI) を使用した、日本旅行プランニングエージェントのサンプルアプリケーションです。`adk web` 上で A2UI のリッチ UI（カード、リスト、ボタン等）がレンダリングされます。

## 機能

- **旅行スポット検索**: 都市名やカテゴリで日本の観光スポットを検索
- **スポット詳細表示**: 各スポットの詳細情報（営業時間、入場料など）を表示
- **リッチ UI レスポンス**: A2UI v0.8 によるカード、アイコン、ボタンなどの構造化 UI を `adk web` 上で直接レンダリング

## セットアップ

### 1. 依存関係のインストール

```bash
pip install -U google-adk a2ui-agent-sdk
# or
uv sync
```

### 2. 環境変数の設定

```bash
cp travel_planner/.env.example travel_planner/.env
```

`travel_planner/.env` を編集:

```bash
# AI Studio を使う場合
GOOGLE_API_KEY=your-gemini-api-key-here
GOOGLE_GENAI_USE_VERTEXAI=False

# Vertex AI を使う場合
# GOOGLE_CLOUD_PROJECT=your-project-id
# GOOGLE_CLOUD_LOCATION=global
# GOOGLE_GENAI_USE_VERTEXAI=True
```

## 実行方法

```bash
adk web --port 8080 --allow_origins "*" --reload_agents travel_planner
```

ブラウザで `http://localhost:8080` を開き、エージェントと対話してください。

## 使用例

```
Find temples in Kyoto
Show me landmarks in Tokyo
What nature spots are in Nara?
Tell me about Fushimi Inari Shrine
Does anything need my attention in Osaka?
```

## 仕組み

```
User → adk web → Gemini (A2UI JSON生成) → after_model_callback → adk web (A2UIレンダリング)
```

1. `A2uiSchemaManager` が A2UI v0.8 のスキーマとコンポーネントカタログを含むシステムプロンプトを生成
2. Gemini が A2UI JSON（`beginRendering`, `surfaceUpdate`, `dataModelUpdate`）を出力
3. `after_model_callback` が JSON を `<a2a_datapart_json>` タグで包んで `adk web` に渡す
4. `adk web` がリッチ UI コンポーネントとしてレンダリング

## プロジェクト構成

```
travel_planner/
├── __init__.py       # パッケージ初期化
├── agent.py          # エージェント定義 (root_agent + A2UI設定)
├── a2ui_utils.py     # after_model_callback (JSON → adk web レンダリング変換)
├── tools.py          # ツール定義 (search_spots, get_spot_detail)
├── spot_data.json    # サンプル観光スポットデータ
└── .env.example      # 環境変数テンプレート
```
