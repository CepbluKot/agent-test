from smolagents import ToolCallingAgent, LiteLLMModel, tool
from typing import Optional
from datetime import datetime, timedelta
import random

model = LiteLLMModel(
    model_id="ollama_chat/qwen3:0.6b",
    api_base="http://127.0.0.1:11434",
)

# Маппинг weathercode -> текст (по документации Open-Meteo, оставил ваш перевод)
_WEATHER_CODE = {
    0: "ясно",
    1: "малооблачно",
    2: "облачно с прояснениями",
    3: "пасмурно",
    45: "туман",
    48: "микрочастицы (изморозь/инверсия)",
    51: "морось — слабая",
    53: "морось — умеренная",
    55: "морось — сильная",
    56: "ледяная морось — слабая",
    57: "ледяная морось — сильная",
    61: "дождь — слабый",
    63: "дождь — умеренный",
    65: "дождь — сильный",
    66: "ледяной дождь — слабый",
    67: "ледяной дождь — сильный",
    71: "слабый снег",
    73: "снег — умеренно",
    75: "снег — сильный",
    77: "снежные зерна",
    80: "ливни — слабые",
    81: "ливни — умеренные",
    82: "ливни — сильные",
    85: "слабый снегопад",
    86: "сильный снегопад",
    95: "гроза",
    96: "гроза с градом — слабая",
    99: "гроза с градом — сильная",
}

def _c_to_f(c):
    return c * 9.0 / 5.0 + 32.0


@tool
def get_weather(location: str, celsius: Optional[bool] = False, seed: Optional[int] = None) -> str:
    """
    Генерирует псевдо-прогноз на ближайшие 3 дня локально (без интернета).

    Args:
        location (str): Текстовое название места, например "Tokyo" или "Moscow, RU".
            Используется в заголовке ответа и (частично) как источник детерминированности
            для генерации одинаковых результатов для одинаковых названий.
        celsius (Optional[bool]): Если True — возвращать температуры в °C. Если False — в °F.
            По умолчанию False (возвращает °F).
        seed (Optional[int]): Необязательный целочисленный seed для воспроизводимости.
            Если указан, генерация случайных чисел будет фиксирована и результат воспроизводим.

    Returns:
        str: Текстовый прогноз на 3 дня, готовый для вывода (многострочная строка).
    """
    # Опционально фиксируем seed для воспроизводимости
    if seed is not None:
        random.seed(seed)
    else:
        # частично детерминируем от строки location, чтобы при одинаковом name получать похожие результаты
        random.seed(hash(location) & 0xFFFFFFFF)

    # Простая генерация "места" и координат
    place_name = location.strip() or "Unknown"
    fake_countries = ["RU", "US", "JP", "DE", "FR", "BR", "IN", "CN", "CA", "AU"]
    country = random.choice(fake_countries)
    place_name_full = f"{place_name}, {country}"

    lat = random.uniform(-90.0, 90.0)
    lon = random.uniform(-180.0, 180.0)

    today = datetime.now().date()
    days = [today + timedelta(days=i) for i in range(3)]

    base_temp = 30.0 - (abs(lat) / 90.0) * 60.0  # от ~30 до ~-30

    lines = [f"Псевдо-прогноз (сгенерирован локально) для {place_name_full} (на {len(days)} дня):"]
    for d in days:
        wc = random.choice(list(_WEATHER_CODE.keys()))

        hi = base_temp + random.uniform(-3.0, 10.0) + random.uniform(-5.0, 5.0)
        lo = base_temp - random.uniform(0.0, 10.0) + random.uniform(-5.0, 3.0)
        if lo > hi:
            lo, hi = hi, lo

        if not celsius:
            hi_out = round(_c_to_f(hi), 1)
            lo_out = round(_c_to_f(lo), 1)
            unit = "°F"
        else:
            hi_out = round(hi, 1)
            lo_out = round(lo, 1)
            unit = "°C"

        pretty_date = d.strftime("%a, %d %b %Y")
        desc = _WEATHER_CODE.get(int(wc), f"code {wc}")
        lines.append(f"{pretty_date}: {desc}. {hi_out}{unit} / {lo_out}{unit}")

    lines.append(f"\nКоординаты (сгенерированы): {lat:.4f}, {lon:.4f}. Источник: локальная генерация.")
    if seed is not None:
        lines.append(f"(seed={seed})")
    return "\n".join(lines)



# Создаём агента с инструментом (как раньше)
agent = ToolCallingAgent(tools=[get_weather], model=model)

# Пример использования
if __name__ == "__main__":
    # без seed — каждый раз будет новый результат
    print(agent.run("What is the weather in Tokyo?"))

    # с seed — результат воспроизводим
    # print(agent.run("What is the weather in Tokyo?"))  # можно вызывать с параметром seed внутри вызова агента, если он поддерживает передачу аргументов
