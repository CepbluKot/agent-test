# mcp_agent_with_md_auto_fixed.py
from smolagents import ToolCallingAgent, LiteLLMModel, tool
from typing import Optional, Any, Dict
import asyncio
import json
import re
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

# --- Конфигурация ---
DEFAULT_MCP_URL = "http://localhost:8000/mcp"

# Инициализация LLM-модели (подставьте свои параметры)
model = LiteLLMModel(
    model_id="ollama_chat/qwen3:0.6b",
    api_base="http://127.0.0.1:11434",
)

# --- Вспомогательные функции для работы с MCP (async) ---
async def _mcp_call_async(tool_name: str, params: Dict[str, Any], timeout: Optional[float] = None) -> Any:
    """
    Вызвать инструмент на mcp-сервере асинхронно через streamablehttp_client + ClientSession.
    """
    async with streamablehttp_client(DEFAULT_MCP_URL) as (read_stream, write_stream, _):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            result = await session.call_tool(tool_name, params)
            return result

def _mcp_call(tool_name: str, params: Dict[str, Any], timeout: Optional[float] = None) -> Any:
    """
    Синхронная-обёртка над _mcp_call_async.
    """
    try:
        return asyncio.run(_mcp_call_async(tool_name, params, timeout=timeout))
    except Exception as e:
        return {"error": str(e)}

# --- Markdown-форматирование таблиц ---
def _cell_to_md(val) -> str:
    """Преобразует значение в безопасную Markdown-ячейку."""
    if val is None:
        return ""
    s = str(val)
    # Нормализуем переводы строк и заменим их на <br>
    s = s.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "<br>")
    # Экранируем вертикальную черту
    s = s.replace("|", "\\|")
    return s

def to_markdown_table(cols, rows) -> str:
    """Преобразует columns+rows в markdown-таблицу."""
    if not cols:
        if rows:
            max_n = max(len(r) for r in rows)
            cols = [f"col{i+1}" for i in range(max_n)]
        else:
            cols = []

    if not cols:
        return ""

    header = "| " + " | ".join(_cell_to_md(c) for c in cols) + " |"
    sep = "| " + " | ".join(["---"] * len(cols)) + " |"
    lines = [header, sep]

    for r in rows:
        row_list = list(r)
        if len(row_list) < len(cols):
            row_list = row_list + [""] * (len(cols) - len(row_list))
        lines.append("| " + " | ".join(_cell_to_md(x) for x in row_list) + " |")

    return "\n".join(lines)

def _format_select_result(result: Any) -> str:
    """
    Преобразует результат, возвращённый MCP для select-запроса, в Markdown-таблицу.
    Ожидаемая структура: result.structuredContent = {columns: [...], rows: [[...], ...]}
    """
    structured = getattr(result, "structuredContent", None) if result is not None else None
    if structured and isinstance(structured, dict):
        cols = structured.get("columns", [])
        rows = structured.get("rows", [])
        try:
            md = to_markdown_table(cols, rows)
            if md:
                return md
            else:
                return "<!-- empty result -->"
        except Exception:
            try:
                return json.dumps(result, ensure_ascii=False, default=str)
            except Exception:
                return str(result)

    # fallback — вернём JSON-представление
    try:
        return json.dumps(result, ensure_ascii=False, default=str)
    except Exception:
        return str(result)

# --- Инструменты для агента ---
@tool
def mcp_select(sql: str = "", limit: Optional[int] = None) -> str:
    """
    Выполнить SELECT-запрос на MCP и вернуть результат (markdown для таблиц или JSON).

    Args:
        sql: SQL SELECT запрос.
        limit: при необходимости добавит LIMIT.
    Returns:
        Результат запроса в виде Markdown-таблицы или JSON-строки при ошибке.
    """
    if not sql:
        return "Ошибка: пустой SQL-запрос."
    q = sql.strip()
    if limit is not None and "limit" not in q.lower():
        q = q.rstrip(";") + f" LIMIT {int(limit)}"
    result = _mcp_call("run_select_query", {"query": q})
    return _format_select_result(result)

@tool
def mcp_clickhouse_call_tool(tool_name: str = "run_select_query", params_json: str = "{}") -> str:
    """
    Универсальный вызов инструмента на MCP, возвращает результат как markdown/json.

    Args:
        tool_name: имя инструмента на MCP-сервере (например "run_select_query").
        params_json: строка JSON с параметрами инструмента или уже распарсенный объект.
    Returns:
        Результат выполнения инструмента в markdown/json.
    """
    try:
        params = json.loads(params_json) if isinstance(params_json, str) else params_json
    except Exception as e:
        return f"Ошибка разбора params_json: {e}"
    result = _mcp_call(tool_name, params)
    return _format_select_result(result)

@tool
def mcp_clickhouse_select_md(sql: str = "", limit: Optional[int] = None) -> str:
    """
    Явно вернуть SELECT-результат в Markdown-таблице.

    Args:
        sql: SQL SELECT запрос.
        limit: при необходимости добавит LIMIT.
    Returns:
        Markdown-таблица (строка) или сообщение об ошибке.
    """
    if not sql:
        return "Ошибка: пустой SQL-запрос."
    q = sql.strip()
    if limit is not None and "limit" not in q.lower():
        q = q.rstrip(";") + f" LIMIT {int(limit)}"
    result = _mcp_call("run_select_query", {"query": q})
    return _format_select_result(result)

# Создаём агента

agent = ToolCallingAgent(tools=[mcp_clickhouse_select_md, mcp_clickhouse_call_tool], model=model)

# --- Автоматическое определение запросов таблиц и wrapper ---
_TABLE_KEYWORDS = re.compile(
    r"\b(table|tables|таблица|таблицы|select|show|list|list\s+tables|system\.tables|explain)\b",
    flags=re.IGNORECASE,
)

def is_table_request(text: str) -> bool:
    """Простая эвристика: если в тексте есть слова-ключи, считаем, что нужна таблица."""
    if not text:
        return False
    return bool(_TABLE_KEYWORDS.search(text))

def extract_sql_from_text(text: str) -> Optional[str]:
    """
    Попытка извлечь SQL-запрос из текста пользователя.
    Если не найден, возвращает None.
    """
    if not text:
        return None
    # Ищем подстроку, начинающуюся с SELECT и идущую до конца или знака вопроса/новой строки
    m = re.search(r"(select\b[\s\S]+?)(?:[\?\n]|$)", text, flags=re.IGNORECASE)
    if m:
        return m.group(1).strip()
    # если упоминается system.tables и нет явного SELECT — сформируем дефолтный запрос
    if "system.tables" in text.lower():
        return "SELECT * FROM system.tables LIMIT 3"
    return None

def handle_user_query(query: str) -> str:
    # """
    # Основная точка вызова: если запрос похоже просит таблицу — выполняем mcp_select_md и возвращаем Markdown.
    # Иначе — делегируем LLM-агенту (agent.run).
    # """
    # if is_table_request(query):
    #     sql = extract_sql_from_text(query)
    #     if not sql:
    #         sql = "SELECT * FROM system.tables LIMIT 3"
    #     try:
    #         return mcp_select_md(sql=sql)
    #     except Exception as e:
    #         return f"Ошибка выполнения запроса к MCP: {e}"
    #
    #  else:
    return agent.run(query)

# --- Пример использования ---
if __name__ == "__main__":
    # q1 = "Show me 3 tables from system.tables and explain their engines."
    # print("Query:", q1)
    # print("Result:\n", handle_user_query(q1))




    q1 = "опиши таблицу system.tables."
    print("Query:", q1)
    print("Result:\n", handle_user_query(q1))


    # q2 = "What is the weather in Tokyo?"
    # print("\nQuery:", q2)
    # print("Result:\n", handle_user_query(q2))
