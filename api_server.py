from fastapi import FastAPI, Query, HTTPException
from weather_service import WeatherService
from pydantic import BaseModel

app = FastAPI(title="Meyser Weather API", version="1.4.0")
weather_service = WeatherService()

@app.get("/health")
async def health_check():
    """APIサーバーの生存確認用"""
    return {"status": "ok"}

def _clean_weather_info(info: dict) -> dict:
    """内部で使用するDataFrameや不要なフィールドを削除してAPIレスポンス用に整形する"""
    cleaned = info.copy()
    if "hourly_dataframe" in cleaned:
        del cleaned["hourly_dataframe"]
    return cleaned

@app.get("/weather/current")
async def get_current_weather(city: str = Query(..., description="都市名 (例: 東京, Osaka)")):
    """指定した都市の現在の天気、気温、気圧、湿度などを取得する"""
    info = weather_service.get_formatted_weather_info(city)
    if not info:
        raise HTTPException(status_code=404, detail=f"Weather data not found for city: {city}")
    return _clean_weather_info(info)

@app.get("/weather/today")
async def get_today_weather(city: str = Query(..., description="都市名 (例: 東京, Osaka)")):
    """指定した都市の今日の天気予報（最高/最低気温、気圧変動など）を取得する"""
    info = weather_service.get_formatted_weather_info(city)
    if not info:
        raise HTTPException(status_code=404, detail=f"Weather data not found for city: {city}")
    return _clean_weather_info(info)

@app.get("/weather/tomorrow")
async def get_tomorrow_weather(city: str = Query(..., description="都市名 (例: 東京, Osaka)")):
    """指定した都市の明日の天気予報（最高/最低気温、気圧変動など）を取得する"""
    info = weather_service.get_tomorrow_weather_info(city)
    if not info:
        raise HTTPException(status_code=404, detail=f"Weather data not found for city: {city}")
    return _clean_weather_info(info)
