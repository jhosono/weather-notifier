import json
import os
import sys
from dotenv import load_dotenv
from weather_service import WeatherService
from notifier import DiscordNotifier

# .envファイルのロード
load_dotenv()

# 設定ファイルのロード
CONFIG_PATH = os.path.join(os.path.dirname(__file__), 'config.json')

def load_config():
    if not os.path.exists(CONFIG_PATH):
        print(f"Error: {CONFIG_PATH} not found.")
        return None
    with open(CONFIG_PATH, 'r') as f:
        config = json.load(f)

    # 環境変数または.envから設定を上書き
    config['openweathermap_api_key'] = os.getenv('OPENWEATHER_API_KEY', config.get('openweathermap_api_key'))
    config['discord_webhook_url'] = os.getenv('WEBHOOK_URL', config.get('discord_webhook_url'))
    
    return config

def run_verification():
    print("--- Setup Verification ---")
    config = load_config()
    if not config:
        return

    api_key = config.get("openweathermap_api_key")
    webhook_url = config.get("discord_webhook_url")
    city = config.get("city_name", "Tokyo,JP")

    # API Key check
    if api_key == "YOUR_API_KEY_HERE":
        print("[KR] API Key is not set. Please edit config.json.")
    else:
        print("[OK] API Key detected.")
        print(f"Testing weather fetch for {city}...")
        ws = WeatherService(api_key)
        weather_info = ws.get_formatted_weather_info(city)
        if weather_info:
            print(f"  Result: {weather_info['city']} - {weather_info['description']}, {weather_info['temperature']}°C")
        else:
            print("[KR] Failed to fetch weather. Check API Key or City name.")

    # Discord Webhook check
    if webhook_url == "YOUR_WEBHOOK_URL_HERE":
        print("[KR] Discord Webhook URL is not set. Please edit config.json.")
    else:
        print("[OK] Webhook URL detected.")
        print("Testing Discord notification...")
        notifier = DiscordNotifier(webhook_url)
        try:
            notifier.send("[OK] Weather Notifier: Setup verification test message.")
            print("  Check your Discord channel for the test message.")
        except Exception as e:
            print(f"[KR] Failed to send Discord notification: {e}")

    print("--------------------------")

if __name__ == "__main__":
    run_verification()
