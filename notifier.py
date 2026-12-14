import requests
import json
import asyncio

class Notifier:
    """
    通知機能の基底クラス
    """
    def send(self, message, file=None):
        pass
        
    async def send_async(self, message, file=None):
        pass

class DiscordNotifier(Notifier):
    """
    Discordを利用した通知クラス
    """
    def __init__(self, webhook_url=None, bot_channel=None):
        self.webhook_url = webhook_url
        self.bot_channel = bot_channel

    def send(self, message, file=None):
        """同期通知用（レガシーなWebhook送信機能）"""
        if not self.webhook_url or self.webhook_url == "YOUR_WEBHOOK_URL_HERE":
            print("Discord Webhook URL is not configured.")
            return

        payload = {
            "content": message
        }
        
        try:
            if file:
                # discord.File 객체에서 bytes 추출
                files = {
                    "file": (file.filename, file.fp.read(), "image/png")
                }
                # When using files, requests expects multipart/form-data. We pass payload in 'payload_json'
                response = requests.post(
                    self.webhook_url,
                    data={"payload_json": json.dumps(payload)},
                    files=files
                )
            else:
                response = requests.post(
                    self.webhook_url,
                    data=json.dumps(payload),
                    headers={'Content-Type': 'application/json'}
                )
            response.raise_for_status()
            print("Notification sent to Discord (Webhook) successfully.")
        except requests.exceptions.RequestException:
            print("Error sending notification to Discord.")

    async def send_async(self, message, file=None):
        """非同期通知用（Discord Bot等から呼ばれることを想定）"""
        if self.bot_channel:
            try:
                if file:
                    await self.bot_channel.send(message, file=file)
                else:
                    await self.bot_channel.send(message)
                print("Notification sent to Discord (Bot Channel) successfully.")
            except Exception as e:
                print(f"Error sending async notification: {e}")
        else:
            # Bot Channelが設定されていない場合はWebhookにフォールバック
            self.send(message)

# 将来的なGoogle Homeの実装予定地
class GoogleHomeNotifier(Notifier):
    def __init__(self):
        pass

    def send(self, message):
        pass
