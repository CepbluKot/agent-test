# simple_call_clickhouse_mcp_md.py
import asyncio
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

MCP_URL = "http://localhost:8000/mcp"  # поменяйте при необходимости

def _cell_to_md(val) -> str:
    """Преобразует значение в безопасную Markdown-ячейку."""
    if val is None:
        return ""
    s = str(val)
    # Заменяем переносы строк на <br> чтобы не ломать таблицу
    s = s.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "<br>")
    # Экранируем вертикальные черты
    s = s.replace("|", "\\|")
    return s

def to_markdown_table(cols, rows) -> str:
    """
    Превращает columns+rows в markdown-таблицу.
    cols: list of column names
    rows: list of row iterables
    """
    # Если нет колонок, попытаемся вывести нумерованные заголовки по размеру самой длинной строки
    if not cols:
        if rows:
            max_n = max(len(r) for r in rows)
            cols = [f"col{i+1}" for i in range(max_n)]
        else:
            cols = []

    header = "| " + " | ".join(_cell_to_md(c) for c in cols) + " |"
    sep = "| " + " | ".join(["---"] * len(cols)) + " |"
    lines = [header, sep] if cols else []

    for r in rows:
        # Если строка короче, дополним пустыми ячейками; если длиннее — отобразим всё
        row_list = list(r)
        if len(row_list) < len(cols):
            row_list = row_list + [""] * (len(cols) - len(row_list))
        lines.append("| " + " | ".join(_cell_to_md(x) for x in row_list) + " |")

    # Если не было колонок и строк — вернём пустую строку
    return "\n".join(lines)

async def run_query(mcp_url: str, sql: str):
    async with streamablehttp_client(mcp_url) as (read_stream, write_stream, _):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            result = await session.call_tool("run_select_query", {"query": sql})
            structured = getattr(result, "structuredContent", None)
            if structured and isinstance(structured, dict):
                cols = structured.get("columns", [])
                rows = structured.get("rows", [])
                md = to_markdown_table(cols, rows)
                if md:
                    print(md)
                else:
                    # пустая таблица
                    print("<!-- empty result -->")
            else:
                # fallback: просто печатаем то, что вернул сервер
                print(result)

if __name__ == "__main__":
    import sys
    sql = "SELECT * from system.tables limit 1"
    asyncio.run(run_query(MCP_URL, sql))
