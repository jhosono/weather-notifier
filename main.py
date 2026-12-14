import json
import os
import sys
import asyncio
import discord
from discord.ext import commands, tasks
from discord import app_commands
from dotenv import load_dotenv
from weather_service import WeatherService
from notifier import DiscordNotifier
from datetime import datetime, timedelta, timezone
import threading
import uvicorn
from api_server import app

# バージョン情報
VERSION = "1.4.1"

# 環境変数の読み込み
load_dotenv()

# 設定ファイルのロード
CONFIG_PATH = os.getenv('WEATHER_CONFIG_PATH', os.path.join(os.path.dirname(__file__), 'config.json'))
HISTORY_PATH = os.getenv('WEATHER_HISTORY_PATH', os.path.join(os.path.dirname(__file__), 'history.json'))
USER_SETTINGS_PATH = os.getenv('WEATHER_USER_SETTINGS_PATH', os.path.join(os.path.dirname(__file__), 'user_settings.json'))
DEFAULT_CITY = os.getenv('WEATHER_DEFAULT_CITY', 'Tokyo,JP')

def load_config():
    with open(CONFIG_PATH, 'r') as f:
        config = json.load(f)
    config['city_name'] = os.getenv('WEATHER_DEFAULT_CITY', config.get('city_name', DEFAULT_CITY))
    return config

def save_config(config_data):
    try:
        with open(CONFIG_PATH, 'w', encoding='utf-8') as f:
            json.dump(config_data, f, ensure_ascii=False, indent=4)
    except Exception as e:
        print(f"Error saving config: {e}")

def load_history():
    if os.path.exists(HISTORY_PATH):
        try:
            with open(HISTORY_PATH, 'r') as f:
                return json.load(f)
        except Exception as e:
            print(f"Error loading history: {e}")
    return {}

def save_history(data):
    try:
        with open(HISTORY_PATH, 'w') as f:
            json.dump(data, f)
    except Exception as e:
        print(f"Error saving history: {e}")

def load_user_settings():
    if os.path.exists(USER_SETTINGS_PATH):
        try:
            with open(USER_SETTINGS_PATH, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            print(f"Error loading user settings: {e}")
    return {}

def save_user_settings(data):
    try:
        with open(USER_SETTINGS_PATH, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=4)
    except Exception as e:
        print(f"Error saving user settings: {e}")

def cleanup_history(history, max_days=7):
    """古い履歴データを削除して最大保持数(日数)を維持する"""
    if not history:
        return history
    
    dates = sorted([k for k in history.keys() if isinstance(history[k], dict)])
    if len(dates) > max_days:
        for old_date in dates[:-max_days]:
            del history[old_date]
    return history

def get_alert_level_message(diff):
    abs_diff = abs(diff)
    direction = "低下" if diff < 0 else "上昇"
    
    if abs_diff >= 8.0:
        return f"⛔ **【気圧変動:危険】急激な気圧の乱高下({abs_diff}hPa{direction})が予測されます。無理をせず安静を心がけてください。**\n"
    elif abs_diff >= 5.0:
        return f"🚨 **【気圧変動:警戒】気圧が大きく変動({abs_diff}hPa{direction})します。体調の変化に警戒してください。**\n"
    elif abs_diff >= 3.0:
        return f"⚠️ **【気圧変動:注意】数時間で気圧が変化({abs_diff}hPa{direction})します。軽い気圧性頭痛に備えてください。**\n"
    return ""

def format_weather_message(weather_info, history):
    # 前日比の計算と履歴保存ロジック（既存踏襲）
    now = datetime.now(timezone(timedelta(hours=9)))
    today_date = now.strftime('%Y-%m-%d')
    today_time = now.strftime('%H:%M')
    yesterday_date = (now - timedelta(days=1)).strftime('%Y-%m-%d')
    
    last_temp = None
    if yesterday_date in history and isinstance(history[yesterday_date], dict):
        yesterday_data = history[yesterday_date]
        if yesterday_data:
            def time_diff_minutes(t1_str, t2_str):
                t1_h, t1_m = map(int, t1_str.split(':'))
                t2_h, t2_m = map(int, t2_str.split(':'))
                return abs((t1_h * 60 + t1_m) - (t2_h * 60 + t2_m))
            closest_time = min(yesterday_data.keys(), key=lambda t: time_diff_minutes(t, today_time))
            last_temp = yesterday_data[closest_time]
    
    temp_diff_str = ""
    if last_temp is not None:
        diff = round(weather_info['temperature'] - last_temp, 1)
        sign = "+" if diff > 0 else ""
        temp_diff_str = f" (前日比: {sign}{diff:.1f}℃)"
    
    if today_date not in history or not isinstance(history[today_date], dict):
        history[today_date] = {}
    history[today_date][today_time] = weather_info['temperature']
    
    emoji = weather_info.get('weather_emoji', '')
    
    message = (
        f"**{emoji}【天気通知】** ({weather_info['data_time']} 取得時点)\n"
        f"都市: {weather_info['city']}\n"
        f"天気: {emoji} {weather_info['description']}\n"
        f"気温: {weather_info['temperature']:.1f}°C{temp_diff_str} (最高 {weather_info['temp_max']:.1f}°C / 最低 {weather_info['temp_min']:.1f}°C)\n"
        f"気圧: {weather_info['pressure']:.1f} hPa"
    )
    
    p_diff_today = weather_info.get('pressure_diff_today')
    p_diff_3h = weather_info.get('next_3h_pressure_diff')
    
    pressure_notes = []
    if p_diff_today is not None:
         pressure_notes.append(f"本日変動幅: {p_diff_today:.1f} hPa")
    if p_diff_3h is not None:
         sign = "+" if p_diff_3h > 0 else ""
         pressure_notes.append(f"今後3時間の変化: {sign}{p_diff_3h:.1f} hPa")
         
    if pressure_notes:
        message += f" ({' / '.join(pressure_notes)})\n"
    else:
        message += "\n"
         
    message += f"湿度: {weather_info['humidity']}%\n"
    
    if weather_info['pressure'] < 1000:
        message += "\n⚠️ **気圧が低めです。頭痛などに注意してください。**"
        
    # アラートレベルメッセージの付与
    if p_diff_3h is not None:
        alert_msg = get_alert_level_message(p_diff_3h)
        if alert_msg:
            message += f"\n{alert_msg}"
            
    # 寒暖差アラート (案12)
    temp_max_yesterday = weather_info.get('temp_max_yesterday')
    temp_max_today = weather_info.get('temp_max')
    temp_min_today = weather_info.get('temp_min')
    
    if temp_max_today is not None and temp_min_today is not None:
        if temp_max_today - temp_min_today >= 10.0:
            message += f"\n⚠️ **【寒暖差アラート】本日の昼夜の寒暖差が大きく({temp_max_today - temp_min_today:.1f}℃)なります。体調管理や服装にご注意ください。**\n"
    
    if temp_max_today is not None and temp_max_yesterday is not None:
        diff_from_yesterday = temp_max_today - temp_max_yesterday
        if diff_from_yesterday >= 8.0:
            message += f"\n⚠️ **【寒暖差アラート】前日より大幅に暑く({diff_from_yesterday:.1f}℃上昇)なります。熱中症や寒暖差疲労に注意してください。**\n"
        elif diff_from_yesterday <= -8.0:
            message += f"\n⚠️ **【寒暖差アラート】前日より大幅に寒く({abs(diff_from_yesterday):.1f}℃低下)なります。服装の調整に気をつけてください。**\n"
            
    # 本日の気圧変動幅に対する警告 (急変動ではないが、1日の差が極端に大きい場合)
    if p_diff_today is not None and p_diff_today >= 8.0:
        message += f"\n⚠️ **【気圧変動:注意】本日の気圧変動幅が {p_diff_today:.1f}hPa と大きくなっています。体調管理にお気をつけください。**\n"

    return message, history


class WeatherBot(commands.Bot):
    def __init__(self, config, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.config = config
        self.weather_service = WeatherService()
        self.notifier = None
        # 前回のアラート送信時間を記録して連続スパムを防ぐ
        self.last_alert_time = None
        
    async def setup_hook(self):
        # 起動時にタスクを開始
        self.scheduled_notification.start()
        self.casual_alert_monitor.start()
        self.update_status.start()
        # スラッシュコマンドの同期
        await self.tree.sync()
        
        # APIサーバー（FastAPI）のバックグラウンドタスク起動 (uvicorn)
        config = uvicorn.Config(app, host="0.0.0.0", port=int(os.getenv('WEATHER_PORT', '8080')), log_level="info")
        server = uvicorn.Server(config)
        self.loop.create_task(server.serve())

    async def on_ready(self):
        print(f'Weather Bot v{VERSION}')
        print(f'Logged in as {self.user} (ID: {self.user.id})')
        print(f'Connected guilds: {[g.name for g in self.guilds]}')
        channel_id_str = os.getenv('DISCORD_CHANNEL_ID', self.config.get('discord_channel_id'))
        if channel_id_str:
            try:
                channel_id = int(channel_id_str)
                channel = self.get_channel(channel_id)
                if channel is None:
                    # キャッシュにない場合はfetchで取得を試みる
                    print(f"Channel {channel_id} not in cache. Attempting fetch...")
                    try:
                        channel = await self.fetch_channel(channel_id)
                    except Exception as e:
                        print(f"Failed to fetch channel {channel_id}: {e}")
                        channel = None
                
                if channel:
                    self.notifier = DiscordNotifier(bot_channel=channel)
                    print(f"Bot channel set to: #{channel.name} ({channel_id})")
                    # テストメッセージを送信してDiscord側で疎通確認
                    # await channel.send("🤖 Weather Bot がオンラインになりました！")
                    # 初期ステータスの設定
                    await self._update_bot_status()
                else:
                    print(f"ERROR: Channel {channel_id} could not be found. Check DISCORD_CHANNEL_ID and bot permissions.")
            except ValueError:
                print("Invalid Channel ID format.")
        else:
            # Webhookフォールバック
            webhook_url = os.getenv('WEBHOOK_URL', self.config.get('discord_webhook_url'))
            self.notifier = DiscordNotifier(webhook_url=webhook_url)
            print("Using Webhook for notifications.")

    @tasks.loop(minutes=1)
    async def scheduled_notification(self):
        """定期通知タスク（例: 08:00, 20:00）"""
        now_time = datetime.now(timezone(timedelta(hours=9))).strftime('%H:%M')
        notification_hours = self.config.get("notification_hours", ["08:00", "20:00"])
        
        if now_time in notification_hours:
            city = self.config.get("city_name", "Tokyo,JP")
            weather_info = self.weather_service.get_formatted_weather_info(city)
            if weather_info and self.notifier:
                history = load_history()
                message, updated_history = format_weather_message(weather_info, history)
                
                updated_history = cleanup_history(updated_history)
                save_history(updated_history)
                
                # 朝の時間帯（04:00〜10:00）の通知にはグラフを添付する
                graph_file = None
                current_hour = int(now_time.split(':')[0])
                if 4 <= current_hour <= 10:
                    graph_buf = self.weather_service.generate_pressure_graph(weather_info)
                    if graph_buf:
                        graph_file = discord.File(graph_buf, filename="pressure_graph.png")
                
                # 通知送信（グラフがある場合は引数で渡すように notifier.py も修正が必要かもしくは main.py 側で直接送る。
                # 現在の DiscordNotifier は引数に file を持たないため修正が必要。
                # 一旦は notifier 側の send_async に file=graph_file を渡せるように後で対応する前提で書く）
                await self.notifier.send_async(message, file=graph_file)
                
                # 同一分内の複数回実行を防ぐため長めにスリープ
                await asyncio.sleep(60)

    @tasks.loop(minutes=30)
    async def casual_alert_monitor(self):
        """随時監視タスク（30分おきに気圧・降水状態をチェックし、閾値を超えればアラート）"""
        city = self.config.get("city_name", "Tokyo,JP")
        weather_info = self.weather_service.get_formatted_weather_info(city)
        if not weather_info or not self.notifier:
            return

        now = datetime.now(timezone(timedelta(hours=9)))
        alerts = []

        p_diff_3h = weather_info.get('next_3h_pressure_diff')
        if p_diff_3h is not None:
            alert_msg = get_alert_level_message(p_diff_3h)
            if alert_msg:
                alerts.append(alert_msg)
                
        # 降水アラート (案9)
        max_precip_prob = weather_info.get('max_precip_prob_3h')
        max_precip_mm = weather_info.get('max_precip_mm_3h')
        
        if max_precip_prob is not None and max_precip_prob >= 50:
            alerts.append(f"☔ **【降水アラート】今後3時間以内に雨が降る可能性が高いです (最大降水確率: {max_precip_prob}%, 最大降水量: {max_precip_mm:.1f}mm)。**\n")
        elif max_precip_mm is not None and max_precip_mm >= 1.0:
            alerts.append(f"☔ **【降水アラート】今後3時間以内に雨雲が接近します (最大降水量: {max_precip_mm:.1f}mm)。**\n")

        if alerts:
            # 既に直近3時間以内にアラートを出している場合は抑制
            if self.last_alert_time is None or (now - self.last_alert_time) > timedelta(hours=3):
                full_msg = f"【随時アラート】\n{''.join(alerts)}\n現在の気圧: {weather_info['pressure']:.1f} hPa"
                await self.notifier.send_async(full_msg)
                self.last_alert_time = now

    async def _update_bot_status(self):
        """Botのステータスを現在の天気情報で更新する"""
        try:
            city = self.config.get("city_name", "Tokyo,JP")
            weather_info = self.weather_service.get_formatted_weather_info(city)
            if weather_info:
                emoji = weather_info.get('weather_emoji', '🌡️')
                temp = weather_info['temperature']
                pressure = weather_info['pressure']
                status_text = f"{emoji} {temp}°C | {pressure}hPa"
                activity = discord.CustomActivity(name=status_text)
                await self.change_presence(activity=activity)
                print(f"Bot status updated: {status_text}")
        except Exception as e:
            print(f"Error updating bot status: {e}")

    @tasks.loop(minutes=10)
    async def update_status(self):
        """10分おきにBotのステータスを最新の天気で更新する"""
        await self._update_bot_status()

    @scheduled_notification.before_loop
    @casual_alert_monitor.before_loop
    @update_status.before_loop
    async def before_tasks(self):
        await self.wait_until_ready()

import argparse

def main():
    parser = argparse.ArgumentParser(description='Weather Notifier Bot')
    parser.add_argument('--once', '--now', dest='once', action='store_true', help='Send one notification using the Discord webhook, then exit')
    args = parser.parse_args()

    print(f"Starting Weather Notifier Bot v{VERSION}...")
    config = load_config()

    # 即時実行オプション（Bot稼働前なのでWebhookによるレガシー動作）
    if args.once:
        print("Running immediate notification...")
        webhook_url = os.getenv('WEBHOOK_URL', config.get('discord_webhook_url'))
        if webhook_url:
            weather_service = WeatherService()
            notifier = DiscordNotifier(webhook_url=webhook_url)
            weather_info = weather_service.get_formatted_weather_info(config.get("city_name", DEFAULT_CITY))
            if weather_info:
                history = load_history()
                message, history = format_weather_message(weather_info, history)
                history = cleanup_history(history)
                save_history(history)
                
                # --nowテスト時にもグラフ画像を添付する（朝に限らず無条件で添付してテスト）
                graph_file = None
                graph_buf = weather_service.generate_pressure_graph(weather_info)
                if graph_buf:
                    graph_file = discord.File(graph_buf, filename="pressure_graph.png")
                
                notifier.send(message, file=graph_file)
                print("Immediate notification complete. Exiting.")
            else:
                print("Failed to fetch weather data.")
        else:
            print("Webhook URL not found for immediate run.")
        sys.exit(0)

    # Discord Botの起動
    bot_token = os.getenv('DISCORD_BOT_TOKEN', config.get('discord_bot_token'))
    if not bot_token or bot_token == "YOUR_BOT_TOKEN_HERE":
        print("Please set your DISCORD_BOT_TOKEN in .env or config.json")
        return

    # Intentsの設定（メンションやメッセージ取得に必要）
    intents = discord.Intents.default()
    intents.message_content = True

    bot = WeatherBot(command_prefix="!", intents=intents, config=config)

    # メンション検知イベント（既存互換）
    @bot.event
    async def on_message(message):
        if message.author.bot:
            return
            
        # Botへのメンションが含まれているかチェック
        if bot.user in message.mentions:
            # メンション部分を除去して、残りのテキストを都市名として扱う
            content = message.content
            for mention in message.mentions:
                content = content.replace(f'<@{mention.id}>', '').replace(f'<@!{mention.id}>', '')
            query = content.strip()
            
            if query:
                city = query  # ユーザーが指定した都市名で検索
            else:
                city = config.get("city_name", "Tokyo,JP")  # デフォルト
            
            async with message.channel.typing():
                weather_info = bot.weather_service.get_formatted_weather_info(city)
                if weather_info:
                    history = load_history()
                    reply_msg, history = format_weather_message(weather_info, history)
                    history = cleanup_history(history)
                    save_history(history)
                    await message.reply(reply_msg)
                else:
                    await message.reply(f"「{city}」の天気データを取得できませんでした。都市名を確認してください。")
                    
    # スラッシュコマンド用のオートコンプリート関数
    async def city_autocomplete(interaction: discord.Interaction, current: str):
        settings = load_user_settings()
        user_id = str(interaction.user.id)
        user_data = settings.get(user_id, {})
        watchlist = user_data.get("watchlist", [])
        
        # 入力文字にマッチするウォッチリスト内の都市を返す
        choices = [
            app_commands.Choice(name=city, value=city)
            for city in watchlist if current.lower() in city.lower()
        ]
        
        # ウォッチリストが空、もしくはマッチしない場合はデフォルトのサジェストを数個出す
        if not choices and not current:
            default_cities = ["東京", "大阪", "名古屋", "福岡", "札幌"]
            choices = [app_commands.Choice(name=c, value=c) for c in default_cities]
            
        return choices[:25] # Discordの仕様で最大25個まで

    # スラッシュコマンド: /weather
    @bot.tree.command(name="weather", description="現在とこれからの天気・気圧情報を取得します")
    @app_commands.describe(city="調べたい都市名 (例: 東京, 大阪, Sapporo) ※省略時はあなたのデフォルト都市")
    @app_commands.autocomplete(city=city_autocomplete)
    async def weather(interaction: discord.Interaction, city: str = None):
        # 応答に時間がかかる可能性があるため、先に処理中ステータス(Ephemeral)を返す
        await interaction.response.defer(ephemeral=True)
        
        settings = load_user_settings()
        user_id = str(interaction.user.id)
        user_data = settings.get(user_id, {})
        
        target_city = city
        if not target_city:
            target_city = user_data.get("default_city")
            if not target_city:
                target_city = config.get("city_name", "Tokyo,JP")
        
        weather_info = bot.weather_service.get_formatted_weather_info(target_city)
        if weather_info:
            history = load_history()
            reply_msg, history = format_weather_message(weather_info, history)
            history = cleanup_history(history)
            save_history(history)
            await interaction.followup.send(reply_msg, ephemeral=True)
        else:
            await interaction.followup.send(f"「{target_city}」の天気データを取得できませんでした。都市名を確認してください。", ephemeral=True)

    # スラッシュコマンド: /pressure
    @bot.tree.command(name="pressure", description="現在の都市の気圧推移グラフを表示します")
    @app_commands.describe(city="調べたい都市名 (省略時はあなたのデフォルト都市)")
    @app_commands.autocomplete(city=city_autocomplete)
    async def pressure(interaction: discord.Interaction, city: str = None):
        await interaction.response.defer(ephemeral=False)
        
        settings = load_user_settings()
        user_id = str(interaction.user.id)
        user_data = settings.get(user_id, {})
        
        target_city = city
        if not target_city:
            target_city = user_data.get("default_city")
            if not target_city:
                target_city = config.get("city_name", "Tokyo,JP")
                
        weather_info = bot.weather_service.get_formatted_weather_info(target_city)
        if weather_info:
            graph_buf = bot.weather_service.generate_pressure_graph(weather_info)
            if graph_buf:
                graph_file = discord.File(graph_buf, filename="pressure_graph.png")
                await interaction.followup.send(content=f"📊 **{target_city}** の気圧推移グラフ", file=graph_file)
            else:
                await interaction.followup.send("グラフの生成に失敗しました。")
        else:
            await interaction.followup.send(f"「{target_city}」の天気データを取得できませんでした。")
            
    # スラッシュコマンド: /tomorrow (案1)
    @bot.tree.command(name="tomorrow", description="明日の天気・気圧予報と推移グラフを表示します")
    @app_commands.describe(city="調べたい都市名 (省略時はあなたのデフォルト都市)")
    @app_commands.autocomplete(city=city_autocomplete)
    async def tomorrow(interaction: discord.Interaction, city: str = None):
        await interaction.response.defer(ephemeral=False)
        
        settings = load_user_settings()
        user_id = str(interaction.user.id)
        user_data = settings.get(user_id, {})
        
        target_city = city
        if not target_city:
            target_city = user_data.get("default_city")
            if not target_city:
                target_city = config.get("city_name", "Tokyo,JP")
                
        tomorrow_info = bot.weather_service.get_tomorrow_weather_info(target_city)
        if tomorrow_info:
            date_str = tomorrow_info['date']
            msg = f"**{tomorrow_info['weather_emoji']} 【明日の予報】 ({target_city}) - {date_str}**\n"
            msg += f"天気: {tomorrow_info['weather_emoji']} {tomorrow_info['description']}\n"
            msg += f"気温: 最高 {tomorrow_info['temp_max']}°C / 最低 {tomorrow_info['temp_min']}°C\n"
            
            p_diff = tomorrow_info.get('pressure_diff')
            if p_diff is not None:
                msg += f"気圧変動幅: {p_diff} hPa\n"
                if p_diff >= 8.0:
                    msg += "⚠️ **明日は気圧変動が大きくなる予測です。事前の対策をおすすめします！**\n"
            
            graph_buf = bot.weather_service.generate_pressure_graph(tomorrow_info)
            if graph_buf:
                graph_file = discord.File(graph_buf, filename="tomorrow_pressure_graph.png")
                await interaction.followup.send(content=msg, file=graph_file)
            else:
                await interaction.followup.send(content=msg)
        else:
            await interaction.followup.send(f"「{target_city}」の明日予報データを取得できませんでした。")
            
    # スラッシュコマンド: /set_default
    @bot.tree.command(name="set_default", description="あなたのデフォルト都市を設定します")
    @app_commands.describe(city="デフォルトに設定したい都市名 (例: 東京, 大阪, Sapporo)")
    async def set_default(interaction: discord.Interaction, city: str):
        settings = load_user_settings()
        user_id = str(interaction.user.id)
        
        if user_id not in settings:
            settings[user_id] = {"watchlist": []}
            
        settings[user_id]["default_city"] = city
        save_user_settings(settings)
        
        await interaction.response.send_message(f"✅ デフォルト都市を「**{city}**」に設定しました。\n今後は `/weather` と打つだけでこの都市の天気が表示されます。", ephemeral=True)

    # スラッシュコマンド: /set_global_city (管理者向け/Bot全体設定)
    @bot.tree.command(name="set_global_city", description="Bot全体の基本都市(定期通知先など)を永続的に変更します")
    @app_commands.describe(city="新しい基本都市名 (例: 東京, 大阪, Sapporo)")
    async def set_global_city(interaction: discord.Interaction, city: str):
        # 応答に時間がかかる可能性があるためdefer
        await interaction.response.defer(ephemeral=False)
        
        # 都市名が有効かテスト
        weather_info = bot.weather_service.get_formatted_weather_info(city)
        if not weather_info:
            await interaction.followup.send(f"❌ 「{city}」の天気データが取得できませんでした。都市名が正しいか確認してください。設定は変更されません。")
            return
            
        # config.json の保存
        bot.config["city_name"] = city
        save_config(bot.config)
        
        # ステータスの即時更新
        await bot._update_bot_status()
        
        await interaction.followup.send(f"🌍 **システム設定変更完了**\nBot全体の基準都市(毎日の定期通知・アラート先)を「**{city}**」に変更しました！")

    # ウォッチリストグループコマンド
    watchlist_group = app_commands.Group(name="watchlist", description="よく見る都市のリストを管理します")

    @watchlist_group.command(name="add", description="ウォッチリストに都市を追加します")
    @app_commands.describe(city="追加したい都市名")
    async def watchlist_add(interaction: discord.Interaction, city: str):
        settings = load_user_settings()
        user_id = str(interaction.user.id)
        
        if user_id not in settings:
            settings[user_id] = {"watchlist": []}
            
        user_data = settings[user_id]
        if "watchlist" not in user_data:
            user_data["watchlist"] = []
            
        watchlist = user_data["watchlist"]
        
        if city in watchlist:
            await interaction.response.send_message(f"⚠️ 「{city}」は既に登録されています。", ephemeral=True)
            return
            
        if len(watchlist) >= 10:
            await interaction.response.send_message("❌ ウォッチリストは最大10件までです。不要な都市を削除してください。", ephemeral=True)
            return
            
        watchlist.append(city)
        save_user_settings(settings)
        await interaction.response.send_message(f"✅ 「**{city}**」をウォッチリストに追加しました！", ephemeral=True)

    @watchlist_group.command(name="remove", description="ウォッチリストから都市を削除します")
    @app_commands.describe(city="削除したい都市名")
    @app_commands.autocomplete(city=city_autocomplete)
    async def watchlist_remove(interaction: discord.Interaction, city: str):
        settings = load_user_settings()
        user_id = str(interaction.user.id)
        
        if user_id not in settings or "watchlist" not in settings[user_id]:
            await interaction.response.send_message(f"⚠️ 指定された都市「{city}」は登録されていません。", ephemeral=True)
            return
            
        watchlist = settings[user_id]["watchlist"]
        if city not in watchlist:
            await interaction.response.send_message(f"⚠️ 指定された都市「{city}」は登録されていません。", ephemeral=True)
            return
            
        watchlist.remove(city)
        settings[user_id]["watchlist"] = watchlist
        save_user_settings(settings)
        await interaction.response.send_message(f"🗑️ 「**{city}**」をウォッチリストから削除しました。", ephemeral=True)

    @watchlist_group.command(name="list", description="現在のウォッチリストを確認します")
    async def watchlist_list(interaction: discord.Interaction):
        settings = load_user_settings()
        user_id = str(interaction.user.id)
        
        if user_id not in settings or not settings[user_id].get("watchlist"):
            await interaction.response.send_message("📝 ウォッチリストは空です。\n`/watchlist add [都市名]` で追加できます。", ephemeral=True)
            return
            
        watchlist = settings[user_id]["watchlist"]
        default_city = settings[user_id].get("default_city", "未設定")
        
        msg = f"**★ あなたのデフォルト都市:** {default_city}\n\n"
        msg += "**📝 登録済みのウォッチリスト:**\n"
        for i, city in enumerate(watchlist, 1):
            msg += f"{i}. {city}\n"
            
        await interaction.response.send_message(msg, ephemeral=True)

    # グループをツリーに登録
    bot.tree.add_command(watchlist_group)
    
    bot.run(bot_token)

if __name__ == "__main__":
    main()
