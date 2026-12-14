# 天気通知 Bot

Open-Meteo の天気情報を Discord に通知します。Discord Bot として常駐させる方法と、Webhook だけで一度通知して終了する軽量モードがあります。

## Codex cloud / 一般的なクラウド環境での起動

Python 3 と pip を用意した作業ディレクトリで依存を導入します。

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
```

環境変数 `WEBHOOK_URL` に Discord Webhook URL を設定すると、Bot トークンなしで一度だけ通知できます。

```sh
python main.py --once
```

Bot として常駐させる場合は `DISCORD_BOT_TOKEN` を設定して次を実行します。

```sh
python main.py
```

外部公開が必要な環境ではポート設定も行ってください。常駐モードのみ API サーバーを起動します。

## 環境変数

値は環境変数または実行環境の Secret 管理に設定してください。認証情報を設定ファイルやログに出さないでください。

| 変数 | 用途 |
| --- | --- |
| `WEATHER_DEFAULT_CITY` | 通知対象都市。未設定時は設定ファイルの都市、さらに未指定なら東京 |
| `WEATHER_CONFIG_PATH` | 設定 JSON のパス。既定はリポジトリ内 `config.json` |
| `WEATHER_HISTORY_PATH` | 通知履歴 JSON のパス。既定はリポジトリ内 `history.json` |
| `WEATHER_USER_SETTINGS_PATH` | ユーザー設定 JSON のパス。既定はリポジトリ内 `user_settings.json` |
| `WEATHER_PORT` | 常駐時の API ポート。既定は 8080 |
| `WEBHOOK_URL` | Discord Webhook URL。単発実行に必要 |
| `DISCORD_BOT_TOKEN` | Discord Bot トークン。常駐 Bot モードに必要 |
| `DISCORD_CHANNEL_ID` | Bot の通知先チャンネル ID |

`user_settings.example.json` は個人設定の形式例です。実際の `user_settings.json` はローカルに作成し、Git 管理に含めないでください。

## ライセンス
コードは MIT。同梱の NotoSansCJKjp-Regular.otf は SIL Open Font License 1.1。
