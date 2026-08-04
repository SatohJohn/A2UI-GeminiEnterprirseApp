# Drive Debug Agent — GE → Agent Engine OAuth 検証環境

Gemini Enterprise (GE) から A2A エージェントへのユーザー OAuth トークン受け渡しを
検証するための最小構成エージェント。**「A2A × Agent Engine ではユーザートークンは
エージェントに届かない」ことの実証環境**として保存している。

## 検証結果 (2026-07-29)

| 構成 | ユーザーの ya29 トークン | Drive 連携 |
|---|---|---|
| A2A × Agent Engine | API 層で消費され、コンテナには**プラットフォーム JWT**(`eyJ...` 724文字)に置換されて届く | ❌ 不可能 |
| A2A × Cloud Run | `Authorization: Bearer ya29...` が**そのまま届く** | ✅ 可能(本体で実証済み) |
| ADK 登録 × Agent Engine | `streamQuery` ボディ → セッション state に注入 | ✅ 可能(A2UI 拡張は不可) |

Agent Engine 上で観測された受信リクエスト(GE-DEBUG ログより):

- `Authorization` ヘッダー: プラットフォーム発行の RS256 JWT(ユーザーの ya29 ではない)
- `message.metadata`: なし / `call_context.state`: `headers` のみ / セッション state: 空

## 構成

- `debug_agent.py` — `save_text_to_drive` / `inspect_request` ツールを持つ LlmAgent と、
  受信ヘッダー・メタデータ・state を `GE-DEBUG` プレフィックスで全ログ出力(トークンはマスク)する
  `DebugHeaderExecutor`
- `debug_deploy.py` — Agent Engine へのデプロイ + GE 登録。
  `--register-only` で再デプロイなしの GE 登録のみ実行
- `create_debug_auth.py` — 認可リソース `drive-debug-auth` の作成
  (GE の認可リソースは1エージェントにつき1つしか紐づけられないため専用に作成)

## デプロイ済みリソース

- Agent Engine: `.env` の `DEBUG_REASONING_ENGINE_RESOURCE` を参照
- GE エージェント: 「Drive Debug Agent (A2A Agent Engine)」
- 認可リソース: `.env` の `DEBUG_AGENT_AUTHORIZATION` を参照
  (`debug/create_debug_auth.py` で作成)

## 使い方

```bash
uv run python debug/debug_deploy.py                 # デプロイ(+GE 登録)
uv run python debug/debug_deploy.py --register-only # GE 登録のみ

# ログ確認 ({ENGINE_ID} は DEBUG_REASONING_ENGINE_RESOURCE 末尾の数値)
gcloud logging read 'resource.type="aiplatform.googleapis.com/ReasoningEngine" \
  AND resource.labels.reasoning_engine_id="{ENGINE_ID}" \
  AND textPayload:"GE-DEBUG"' --project={PROJECT_ID} --freshness=1h
```

GE のチャットで「What headers did you receive?」と聞くと、受信ヘッダー等を
(マスクした上で)エージェント自身が回答する。
